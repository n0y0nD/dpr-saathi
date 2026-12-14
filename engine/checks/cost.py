"""Checks inside the cost estimate, and between the estimate and the reports."""
import re

from ..extract.pdf import number
from ..model import Evidence, Project
from .common import (RULES, chainage_column, check, ch, col_letter, doc_label, ev_cell, ev_row, ev_text, finding, num, sheet, short_title, stretches)
from .structures import type_of

UNITS = {"cum": "cum", "sqm": "sqm", "sqmt": "sqm", "sq.m.": "sqm", "rmt": "m", "kg": "kg", "mt": "mt", "nos": "no",
         "no": "no", "hectare": "ha", "km": "km"}


def unit(v) -> str:
    return UNITS.get(str(v).strip().lower(), "")


def abstracts(book):
    """Abstract sheets with their column positions, located from the header row."""
    for s in book.sheets.values():
        if not s.visible or not re.match(r"abs", s.name, re.I):
            continue
        for h, r in enumerate(s.rows[:8]):
            names = [str(v).strip().lower().rstrip(".") if v is not None else "" for v in r]
            if "rate" in names and "amount" in names and ("quantity" in names or "qty" in names):
                q = names.index("quantity") if "quantity" in names else names.index("qty")
                desc = next((i for i, n in enumerate(names) if n.startswith("descr")), None)
                yield s, h, {"q": q, "unit": names.index("unit") if "unit" in names else None,
                             "rate": names.index("rate"), "amt": names.index("amount"), "desc": desc}
                break


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


@check
def arithmetic(project: Project):
    """amount = quantity x rate, sheet total = sum of amounts, no negative quantities."""
    book = project.book()
    if not book:
        return
    for s, h, c in abstracts(book):
        total = 0.0
        for i, r in enumerate(s.rows[h + 1:], h + 2):
            q, rate, amt = r[c["q"]], r[c["rate"]], r[c["amt"]]
            label = str(r[c["desc"]] or "")[:90] if c["desc"] is not None else ""
            if is_num(q) and is_num(rate) and is_num(amt) and [q, rate, amt] != [c["q"] + 1, c["rate"] + 1, c["amt"] + 1]:
                total += amt
                if abs(q * rate - amt) > max(RULES["amount_tolerance_rs"], abs(amt) * 1e-5):
                    yield finding("BOQ_ARITHMETIC", "Major", f"Amount is not quantity x rate in sheet {s.name}, row {i}",
                                  f"{label}: {num(q)} x {num(rate)} = {num(q * rate)}, but the sheet shows {num(amt)}.",
                                  "Correct the quantity, rate or formula.", [ev_cell(book, s.name, i, col_letter(c["amt"]), num(amt))],
                                  [("Quantity x rate", num(q * rate)), ("Sheet shows", num(amt))])
                if q < 0:
                    yield finding("BOQ_NEGATIVE", "Major", f"Negative quantity reduces the cost in sheet {s.name}",
                                  f"{label}: quantity is {num(q)} {r[c['unit']] if c['unit'] is not None else ''} "
                                  f"and takes Rs. {abs(amt) / 1e7:.2f} crore off the estimate.",
                                  "Correct the earthwork balance. Surplus cut material should be shown separately, not as a negative item.",
                                  [ev_cell(book, s.name, i, col_letter(c["q"]), num(q)),
                                   ev_cell(book, s.name, i, col_letter(c["amt"]), f"Rs. {num(amt)}")])
            label = " ".join(str(v) for v in r if isinstance(v, str)).strip().lower()
            if re.match(r"total\s*(rs|amount|cost|:|$)", label) and not is_num(rate) and is_num(amt) and total:
                if abs(amt - total) > max(RULES["amount_tolerance_rs"], total * 1e-5):
                    yield finding("BOQ_ARITHMETIC", "Major", f"Sheet total is wrong in {s.name}",
                                  f"Items add up to Rs. {num(total)}, the sheet shows Rs. {num(amt)}.",
                                  "Check the range of the SUM formula.", [ev_cell(book, s.name, i, col_letter(c["amt"]), num(amt))],
                                  [("Items add up to", f"Rs. {num(total)}"), ("Sheet shows", f"Rs. {num(amt)}")])
                break


@check
def units(project: Project):
    """Unit in the abstract must match the unit in which the quantity was measured."""
    book = project.book()
    if not book:
        return
    for s, h, c in abstracts(book):
        if c["unit"] is None:
            continue
        mes = next((m for n, m in book.sheets.items() if m.visible and n.lower().startswith("mes")
                    and re.sub(r"\W", "", n[3:]).lower() == re.sub(r"\W", "", s.name[3:]).lower()), None)
        if not mes:
            continue
        for i, r in enumerate(s.rows[h + 1:], h + 2):
            q, u = r[c["q"]], unit(r[c["unit"]])
            if not is_num(q) or not q or not u:
                continue
            for j, m in enumerate(mes.rows, 1):
                for k, v in enumerate(m[:-1]):
                    if is_num(v) and v == q and unit(m[k + 1]) and "say" in " ".join(str(x) for x in m if isinstance(x, str)).lower():
                        mu = unit(m[k + 1])
                        if mu != u:
                            yield finding("BOQ_UNIT", "Major", f"Unit is {r[c['unit']]} in {s.name} but {m[k + 1]} in {mes.name}",
                                          f"{str(r[c['desc']])[:80]}: {num(q)} is measured in {m[k + 1]} but the abstract prints "
                                          f"{r[c['unit']]} at a rate of Rs. {num(r[c['rate']])}. Read literally, the rate is per {r[c['unit']]}.",
                                          f"Change the printed unit to {m[k + 1]}.",
                                          [ev_cell(book, s.name, i, col_letter(c["unit"]), f"{num(q)} {r[c['unit']]} @ {num(r[c['rate']])}"),
                                           ev_cell(book, mes.name, j, col_letter(k + 1), f"{num(v)} {m[k + 1]}")],
                                          [("Measurement sheet", f"{num(v)} {m[k + 1]}"), ("Abstract sheet", f"{num(q)} {r[c['unit']]}")])


@check
def formula_errors(project: Project):
    """#REF!, #N/A and similar in visible sheets."""
    book = project.book()
    for s in book.sheets.values() if book else []:
        hits = [(i, k, v) for i, r in enumerate(s.rows, 1) for k, v in enumerate(r)
                if isinstance(v, str) and re.match(r"#(REF|N/A|VALUE|DIV/0|NAME|NUM)", v)]
        if hits:
            cells = ", ".join(f"{col_letter(k)}{i}" for i, k, _ in hits[:8])
            yield finding("BOQ_FORMULA_ERROR", "Minor", f"Broken formulas in sheet {s.name}",
                          f"{len(hits)} cell(s) show an error: {cells}. A source cell was deleted or a lookup failed.",
                          "Repair the links and confirm that no total depends on them.",
                          [ev_cell(book, s.name, i, col_letter(k), v) for i, k, v in hits[:3]])


@check
def duplicate_items(project: Project):
    """The same structure listed twice in the estimate."""
    book = project.book()
    for name in ("Bridge", "Grade Separator", "Culvert"):
        s = sheet(book, name)
        seen, col = {}, None
        for i, r in enumerate(s.rows if s else [], 1):
            head = chainage_column(r)
            col = col if head is None else head
            at = r[col] if col is not None else None
            kind = type_of(" ".join(str(v) for v in r if isinstance(v, str)))
            if is_num(at) and at >= 1000 and kind:
                if (kind, at) in seen:
                    yield finding("BOQ_ARITHMETIC", "Major", f"{kind} at Ch. {ch(at)} is priced twice",
                                  f"Rows {seen[kind, at]} and {i} of sheet {name} carry the same structure and chainage.",
                                  "Delete the duplicate.", [ev_cell(book, s.name, seen[kind, at], col_letter(col), at), ev_cell(book, s.name, i, col_letter(col), at)])
                seen[kind, at] = i


@check
def recap_label(project: Project):
    """The recap label '(A+ii+iii+iv)' must describe what is added."""
    book = project.book()
    s = sheet(book, "RECAP (HAM)")
    if not s:
        return
    val = {}
    for i, r in enumerate(s.rows, 1):
        key = str(r[0]).strip("() ") if r[0] is not None else ""
        if is_num(r[2]):
            val.setdefault(key, (r[2], i, str(r[1])))
            m = re.search(r"\(([A-Z](?:\+[ivx]+)+)\)", str(r[1]))
            if m and all(k in val for k in m[1].split("+")):
                parts = m[1].split("+")
                want = sum(val[k][0] for k in parts)
                if abs(want - r[2]) > 100:
                    base = next((k for k in val if len(k) == 1 and k.isupper() and k not in (parts[0], key)
                                 and abs(val[k][0] + want - val[parts[0]][0] - r[2]) < 100), None)
                    yield finding("BOQ_SUMMARY_LABEL", "Minor", f"Recap line ({key}) does not match its own formula label",
                                  f"'{r[1]}' gives Rs. {want / 1e7:.2f} crore by its label, the sheet shows Rs. {r[2] / 1e7:.2f} crore."
                                  + (f" The value is right if the label starts with {base} instead of {parts[0]}." if base else ""),
                                  "Correct the label so that the total can be followed.", [ev_cell(book, s.name, i, "C", f"Rs. {num(r[2])}")],
                                  [("Label gives", f"Rs. {want / 1e7:.2f} crore"), ("Sheet shows", f"Rs. {r[2] / 1e7:.2f} crore")])


@check
def main_report_cost(project: Project):
    """Cost table in the Main Report must equal the estimate recap."""
    pdf, book = project.pdf("main_report"), project.book()
    s = sheet(book, "RECAP (HAM)")
    if not pdf or not s:
        return

    def key(text):
        m = re.search(r"Sub Estimate No\.?\s*(\d+[A-Z]?)", text)
        return m[1] if m else re.sub(r"[^a-z]", "", re.sub(r"\(.*", "", text).lower())[:40]

    recap = {key(str(r[1])): (r[2], i) for i, r in enumerate(s.rows, 1) if len(r) > 2 and is_num(r[2]) and r[1]}
    diffs = []
    for t in pdf.tables:
        if "cost" not in t.title.lower() or "amount" not in t.header:
            continue
        for r in t.rows:
            amount = re.search(r"Rs\.\s*([\d,]+)$", r.cells[-1])
            if not amount or len(r.cells) < 2:
                continue
            label, value = r.cells[-2], number(amount[1])
            if key(label) in recap:
                est, i = recap[key(label)]
                if abs(est - value) > max(1000, est * 1e-5):
                    diffs.append((label, value, est, ev_row(t, r), i))
    def crore(v, other):
        # small differences vanish in crore, so show rupees instead
        return f"Rs. {v / 1e7:,.3f} crore" if abs(v - other) >= 1e5 else f"Rs. {num(v)}"

    for label, value, est, ev, i in diffs:
        if "Sub Estimate" not in label and not re.match(r"Total (Civil Cost:|Project)", label):
            continue        # sub-totals only repeat the same differences
        severity = "Major" if abs(est - value) > est * RULES["major_cost_diff_pct"] / 100 else "Minor"
        yield finding("COST_MATCH", severity, f"Cost differs between Main Report and estimate: {re.sub('Sub Estimate No. ', 'Item ', label)[:60].rstrip(' :').replace(' :', ':')}",
                      f"Main Report: Rs. {num(value)}. Cost Estimate: Rs. {num(est)}. Difference Rs. {num(est - value)}.",
                      "Update the Main Report from the final revision of the estimate.", [ev, ev_cell(book, s.name, i, "C", f"Rs. {num(est)}")],
                      [("Main Report", crore(value, est)), ("Cost Estimate", crore(est, value))])


@check
def report_total_cost(project: Project):
    """Total project cost must be the same wherever the Main Report states it."""
    pdf = project.pdf("main_report")
    table = None
    for t in pdf.tables if pdf else []:
        for r in t.rows:
            m = re.search(r"Rs\. ?([\d,]{9,})$", r.cells[-1])
            if m and re.match(r"total project cost", r.cells[-2] if len(r.cells) > 1 else "", re.I):
                table = number(m[1]) / 1e7, ev_row(t, r)
    if not table:
        return
    for page, text in enumerate(pdf.pages, 1):
        for m in re.finditer(r"Total Project Cost[^\d]{0,30}([\d,]+\.\d+) ?Cr", re.sub(r"\s+", " ", text), re.I):
            if abs(number(m[1]) - table[0]) >= 0.02:
                yield finding("COST_MATCH", "Minor", f"Main Report states two total project costs (pages {table[1].page} and {page})",
                              f"The cost table gives Rs. {table[0]:.2f} crore; page {page} gives Rs. {m[1]} crore.",
                              "Use the final figure throughout the report.",
                              [table[1], ev_text(pdf, page, m[1], "project summary")],
                              [(f"Page {table[1].page}", f"Rs. {table[0]:.2f} crore"), (f"Page {page}", f"Rs. {m[1]} crore")],
                              reference="ONE_TOTAL")


def _sum(pdf, pattern):
    """Sum of the lengths in the schedule table whose title matches."""
    t = next((t for t in pdf.tables if re.search(pattern, t.title, re.I)), None)
    if not t:
        return None
    rows = stretches(t)
    total = sum(((s.lhs or 0) + (s.rhs or 0)) if (s.lhs is not None or s.rhs is not None) else (s.length or 0) for s in rows)
    return total, ev_row(t, rows[-1].row, f"Sum of {len(rows)} rows = {num(total)} m")


def _cell(book, name, test):
    s = sheet(book, name)
    for i, r in enumerate(s.rows if s else [], 1):
        for k, v in enumerate(r):
            if test(r, k, v):
                return v, ev_cell(book, s.name, i, col_letter(k), " | ".join(str(x)[:60] for x in r if x is not None)[:200])
    return None


@check
def quantities(project: Project):
    """Headline quantities in the schedules against what the estimate prices."""
    b, c, book = project.pdf("schedule_b"), project.pdf("schedule_c"), project.book()
    if not book:
        return
    pairs = []
    if b:
        pairs += [
            ("Reinforced soil wall length", "m", _sum(b, r"reinforced soil wall"),
             _cell(book, "Mes-RE Wall", lambda r, k, v: k > 3 and is_num(v) and v > 1000 and r[k - 1] == 1)),
            ("Breast wall length", "m", _sum(b, r"breast wall"),
             _cell(book, "MES Breast Wall", lambda r, k, v: is_num(v) and v > 100 and r[k - 1] == 1)),
            ("Double-faced concrete median barrier", "m", _sum(b, r"double-faced barrier"),
             _cell(book, "Abs-Misc", lambda r, k, v: k == 1 and is_num(v) and "new jersey" in str(r[4]).lower())),
            ("Pedestrian guard rail", "m", _sum(b, r"pedestrian guard rail"),
             _cell(book, "Abs-Misc", lambda r, k, v: k == 1 and is_num(v) and "tubular steel railing" in str(r[4]).lower())),
        ]
    if c:
        def stated(label, pattern):
            for t in c.tables:
                for r in t.rows:
                    if re.search(pattern, " ".join(r.cells[:3]), re.I):
                        v = next((number(x) for x in r.cells[1:] if number(x) is not None), None)
                        if v:
                            return v, ev_row(t, r)
            return None

        def furniture(word):
            return _cell(book, "Abs-Furniture", lambda r, k, v: k == 1 and is_num(v) and str(r[3]).lower().startswith(word))

        studs = None
        for t in c.tables:
            vals = [(number(next((x for x in r.cells if number(x) and number(x) > 100), "")), r) for r in t.rows
                    if re.search(r"one coloured", " ".join(r.cells), re.I)]
            vals = [(v, r) for v, r in vals if v]
            if len(vals) >= 3:
                studs = sum(v for v, _ in vals), ev_row(t, vals[0][1], "Road studs: " + " + ".join(num(v) for v, _ in vals))
        shelters = None
        for t in c.tables:
            if "side" in t.header and "nos" in t.header and re.search(r"shelter|bus|plan|attached", t.title, re.I):
                rows = [r for r in t.rows if re.search(r"\d+\+\d+", " ".join(r.cells))]
                if len(rows) > 5:
                    shelters = len(rows), ev_row(t, rows[-1], f"Bus shelter list has {len(rows)} entries")
        pairs += [
            ("Kilometre stones", "nos", stated("km", r"^1 kilomet"), furniture("kilo metre stone")),
            ("Hectometre stones", "nos", stated("hm", r"^2 hectomet"), furniture("hecto metre stone")),
            ("5th kilometre stones", "nos", stated("5km", r"^3 5th kilomet"), furniture("5th kilomet")),
            ("Reflective road studs", "nos", studs, furniture("providing and fixing of reflective pavement")),
            ("Delineators / roadway indicators", "nos", stated("del", r"^1 roadway indicator"),
             furniture("supplying and installation of delineator")),
            ("Solar blinkers", "nos", stated("blink", r"^\d+ solar blinker"),
             _cell(book, "Abs-Furniture", lambda r, k, v: k == 1 and is_num(v) and re.search(r"polycarbonate body sola", str(r[3]).lower()))),
            ("Bus shelters", "nos", shelters,
             _cell(book, "Abs-Bus Bay", lambda r, k, v: k == 1 and is_num(v) and "bus shelter with marking" in str(r[3]).lower())),
        ]
    for name, u, left, right in pairs:
        if not left or not right:
            continue
        a, e1 = left
        q, e2 = right
        exact = u == "nos"
        if a == q or (not exact and abs(a - q) <= 1):
            continue
        pct = abs(a - q) / a * 100
        severity = "Minor" if pct <= RULES["quantity_tolerance_pct"] else "Major"
        yield finding("QUANTITY_MATCH", severity, f"{name}: schedule and estimate do not agree",
                      f"The schedule requires {num(a)} {u}; the estimate prices {num(q)} {u} ({pct:.0f}% difference).",
                      "Confirm the quantity and correct the schedule or the estimate.", [e1, e2],
                      [(doc_label(e1.doc), f"{num(a)} {u}"), ("Cost Estimate", f"{num(q)} {u}")])
