"""Checks on cross sections, pavement and design references."""
import re

import pymupdf

from ..extract.pdf import CHAINAGE
from ..model import Evidence, Project
from .common import RULES, ch, check, col_letter, doc_label, ev_cell, ev_row, ev_text, finding, locate, num, sheet, short_title, stretches

TCS = re.compile(r"TCS-\d+[A-Z]?")


def tcs_rows(pdf):
    out = []
    for t in pdf.tables if pdf else []:
        if "tcs no" not in t.header and pdf.kind != "tcs_schedule":
            continue
        for s in stretches(t):
            code = next((c for c in s.row.cells if TCS.fullmatch(c)), None)
            if code:
                out.append((s, code, t))
    return out


@check
def tcs_between_documents(project: Project):
    """Cross sections in Schedule B must equal the separate TCS schedule."""
    a, b = tcs_rows(project.pdf("schedule_b")), tcs_rows(project.pdf("tcs_schedule"))
    if not a or not b:
        return
    other = {(s.start, s.end): (s, code, t) for s, code, t in b}
    for s, code, t in a:
        match = other.pop((s.start, s.end), None)
        if not match:
            yield finding("TCS_MATCH", "Major", f"Stretch {ch(s.start)} to {ch(s.end)} is not in the TCS Schedule",
                          f"Schedule B assigns {code}; the TCS Schedule has no stretch with these chainages.",
                          "Align both documents.", [ev_row(t, s.row)],
                          [("Schedule B", code), ("TCS Schedule", "Not found")])
        elif match[1] != code:
            yield finding("TCS_MATCH", "Major", f"Different cross section at Ch. {ch(s.start)} to {ch(s.end)}",
                          f"Schedule B assigns {code}; the TCS Schedule assigns {match[1]}.",
                          "Confirm the correct cross section.", [ev_row(t, s.row), ev_row(match[2], match[0].row)],
                          [("Schedule B", code), ("TCS Schedule", match[1])])


@check
def tcs_vs_estimate(project: Project):
    """Length per cross section in the estimate must equal the schedule."""
    rows, lane = tcs_rows(project.pdf("schedule_b")), sheet(project.book(), "Lane Configuration")
    if not rows or not lane:
        return
    total, sample = {}, {}
    for s, code, t in rows:
        total[code] = total.get(code, 0) + s.span
        sample.setdefault(code, (t, s))
    for i, r in enumerate(lane.rows, 1):
        code = r[1] if isinstance(r[1], str) else ""
        if code in total and isinstance(r[2], (int, float)) and abs(r[2] - total[code]) > 1:
            t, s = sample[code]
            yield finding("TCS_MATCH", "Major", f"{code}: length in the estimate differs from Schedule B",
                          f"Schedule B stretches add up to {num(total[code])} m; the estimate uses {num(r[2])} m.",
                          "Use one length for quantities and schedule.",
                          [ev_row(t, s.row, f"{code}: sum of stretches = {num(total[code])} m"),
                           ev_cell(project.book(), lane.name, i, "C", r[2])],
                          [("Schedule B", f"{num(total[code])} m"), ("Cost Estimate", f"{num(r[2])} m")])


@check
def table_tcs_label(project: Project):
    """The cross section named in drain and road tables must match the TCS table."""
    pdf = project.pdf("schedule_b")
    rows = tcs_rows(pdf)
    if not rows:
        return
    for t in pdf.tables:
        if "tcs no" in t.header:
            continue
        for s in stretches(t):
            named = s.row.cells[-1]
            if not TCS.fullmatch(named) or s.span <= 0:
                continue
            cover = {}
            for x, code, _ in rows:
                part = min(x.end, s.end) - max(x.start, s.start)
                if part > 0:
                    cover[code] = cover.get(code, 0) + part
            hit = sum(v for c, v in cover.items() if c == named or c.rstrip("ABC") == named)
            if cover and hit < s.span - 10:
                wrong = {c: v for c, v in cover.items() if c != named and c.rstrip("ABC") != named}
                if not wrong:
                    continue
                main = max(wrong, key=wrong.get)
                ref = next((x, tt) for x, code, tt in rows
                           if code == main and min(x.end, s.end) > max(x.start, s.start))
                yield finding("TCS_MATCH", "Minor",
                              f"{named} named for Ch. {ch(s.start)} to {ch(s.end)}, but part of it is {main}",
                              f"{short_title(t)}: stretch {ch(s.start)} to {ch(s.end)} is labelled {named}. "
                              f"The cross section table assigns {named} to only {num(hit)} m of it and {main} to {num(wrong[main])} m.",
                              "Correct the cross section label or the chainage.",
                              [ev_row(t, s.row), ev_row(ref[1], ref[0].row)],
                              [("This table", f"{named} for {num(s.span)} m"), ("TCS table", f"{named} for {num(hit)} m")])


def _layer(name: str) -> str:
    n = name.lower()
    if "pqc" in n:
        return "PQC"
    if "dlc" in n:
        return "DLC"
    if "wmm" in n:
        return "WMM"
    return next((x for x in ("DBM", "BC", "GSB") if x == name.strip()), "")


def pavement_layers(project: Project):
    """(section, layer) -> [(mm, evidence)] for the main carriageway, from every document."""
    out: dict = {}

    def add(section, layer, value, ev):
        if layer and value:
            out.setdefault((section, layer), []).append((value, ev))

    pdf = project.pdf("schedule_b")
    for page, text in enumerate(pdf.pages if pdf else [], 1):
        start = re.search(r"5\.3\.1\s+Main carriageway", text, re.I)
        if not start:
            continue
        end = text.find("5.3.2", start.end())
        flat = re.sub(r"\s+", " ", text[start.start(): end if end > 0 else None])
        flexible, _, rigid = flat.partition("rigid pavement")
        for section, body in (("flexible", flexible), ("rigid", rigid)):
            for m in re.finditer(r"\b(BC|DBM|Reinforced WMM|WMM|GSB|DLC|PQC)\)? (\d{2,3})\b", body):
                add(section, _layer(m[1]), int(m[2]),
                    Evidence(pdf.name, f"page {page}, clause 5.3.1, {section} pavement", f"{m[1]} {m[2]} mm", page=page,
                             bbox=locate(pdf, page, m[1].split()[-1], m[2])))

    pdf = project.pdf("main_report")
    for page, text in enumerate(pdf.pages if pdf else [], 1):
        flat = re.sub(r"\s+", " ", text)
        for m0 in re.finditer(r"Proposed Pavement Composition for MCW[^.]{0,80}", flat):
            if ".." in flat[m0.start():m0.end() + 30]:
                continue        # table of contents
            section = "rigid" if "Rigid" in m0[0] else "flexible"
            following = flat.find("Proposed Pavement Composition", m0.end())
            body = flat[m0.start(): following if following > 0 else None]
            done = set()
            for m in re.finditer(r"\b(BC|DBM|Reinforced WMM|WMM|GSB|PQC|DLC)\)?(?: \(M-\d+\))? (\d{2,3}) mm", body):
                if _layer(m[1]) not in done:
                    done.add(_layer(m[1]))
                    add(section, _layer(m[1]), int(m[2]),
                        Evidence(pdf.name, f"page {page}, pavement composition table ({section})", f"{m[1]} {m[2]} mm", page=page,
                                 bbox=locate(pdf, page, m[1].split()[-1], m[2])))

    pdf = project.pdf("pavement_report")
    heads = (("flexible", r"Flexible Crust Composition for Main Carriageway.{0,400}?1\. [\d.]+% \d+ (\d+) (\d+) (\d+) (\d+)",
              ("BC", "DBM", "WMM", "GSB")),
             ("rigid", r"Rigid Crust Composition for Main Carriageway.{0,400}?1\. [\d.]+% \d+ (\d+) (\d+) (\d+)",
              ("PQC", "DLC", "GSB")))
    for page, text in enumerate(pdf.pages if pdf else [], 1):
        flat = re.sub(r"\s+", " ", text)
        for section, pattern, layers in heads:
            if m := re.search(pattern, flat):
                for layer, v in zip(layers, m.groups()):
                    add(section, layer, int(v),
                        Evidence(pdf.name, f"page {page}, {section} crust composition table", f"{layer} {v} mm", page=page,
                                 bbox=locate(pdf, page, *m.groups())))

    # Cost estimate: thickness implied by volume / area in the abstract
    book = project.book()
    s = sheet(book, "Abs-MCW(RE)")
    if s:
        rows = [(i, r) for i, r in enumerate(s.rows, 1) if len(r) > 7 and isinstance(r[1], (int, float)) and r[4]]
        for (i0, a), (i1, b) in zip(rows, rows[1:]):
            if "tack coat" in str(a[4]).lower() and str(b[2]).lower() == "cum" and a[1] \
                    and str(b[4]).startswith("Bituminous Concrete"):
                mm = round(b[1] / a[1] * 1000)
                add("flexible", "BC", mm, ev_cell(book, s.name, i1, "B",
                    f"{num(b[1])} cum over {num(a[1])} sqm (cell B{i0}) = {mm} mm"))
    lane = sheet(book, "Lane Configuration")
    if lane:
        names = {str(v).strip(): c for r in lane.rows[:8] for c, v in enumerate(r)
                 if str(v).strip() in ("GSB", "WMM", "DBM", "BC")}
        first = next(((i, r) for i, r in enumerate(lane.rows, 1) if r[1] == "TCS-1"), None)
        for layer in names if first else ():
            v = first[1][names[layer]]
            if isinstance(v, (int, float)) and 0 < v < 1:
                add("flexible", layer, round(v * 1000),
                    ev_cell(book, lane.name, first[0], col_letter(names[layer]), f"{layer} {round(v * 1000)} mm"))
    return out


@check
def pavement_consistency(project: Project):
    """Pavement layer thickness must agree in every document that states it."""
    sched = project.pdf("schedule_b")
    if not sched:
        return
    for (section, layer), items in pavement_layers(project).items():
        base = next(((v, e) for v, e in items if e.doc == sched.name), None)
        others = [(v, e) for v, e in items if base and v != base[0]]
        if not others:
            continue
        cost = ""
        s = sheet(project.book(), "Abs-MCW(RE)")
        paid = next((v for v, e in others if s and e.sheet == s.name), None)
        if paid and layer == "BC":
            row = next(r for r in s.rows if isinstance(r[4], str) and r[4].startswith("Bituminous Concrete"))
            extra = row[7] / paid * (base[0] - paid)
            cost = (f" At the estimate's own rate, {base[0]} mm instead of {paid} mm changes this item "
                    f"by about Rs. {extra / 1e7:.2f} crore (main carriageway only, before taxes).")
        yield finding("PAVEMENT_LAYER", "Critical" if any(v < base[0] for v, _ in others) else "Major",
                      f"{layer} thickness on the main carriageway ({section}) is not the same in all documents",
                      f"Schedule B requires {base[0]} mm. "
                      + "; ".join(dict.fromkeys(f"{doc_label(e.doc)}: {v} mm" for v, e in others)) + "." + cost,
                      "Decide the approved thickness, then correct the design report, estimate and Schedule B together.",
                      [base[1]] + [e for _, e in others],
                      dict.fromkeys([("Schedule B", f"{base[0]} mm")] + [(doc_label(e.doc), f"{v} mm") for v, e in others]))


@check
def manual_reference(project: Project):
    """A four-lane project must refer to the four-laning manual."""
    pdf, sched = project.pdf("schedule_d"), project.pdf("schedule_b")
    if not pdf or not sched or not re.search(r"four[\s-]*lan", " ".join(sched.pages[:4]), re.I):
        return
    for page, text in enumerate(pdf.pages, 1):
        flat = re.sub(r"\s+", " ", text)
        m = re.search(r"Manual of [^.]{0,60}?Two[\s-]*Laning.{0,90}?IRC: ?SP: ?73\W*\d{4}", flat, re.I)
        if not m:
            continue
        ev = [Evidence(pdf.name, f"page {page}", m[0], page=page, bbox=ev_text(pdf, page, "Two Laning").bbox)]
        for p, x in enumerate(pdf.pages, 1):
            if q := re.search(r"IRC: ?SP: ?84[^\s,;)]*", x):
                ev.append(ev_text(pdf, p, q[0]))
                break
        yield finding("MANUAL_REFERENCE", "Critical", "Schedule D cites the two-laning manual for a four-lane project",
                      "One clause names the two-laning manual IRC:SP:73 as the governing manual, while the project is "
                      "four-laning" + (f" and page {ev[1].page} of the same document refers to {ev[1].value}" if len(ev) > 1 else "")
                      + ". Two governing manuals create a contract dispute risk.",
                      "Replace the reference with the four-laning manual IRC:SP:84.", ev,
                      [(f"Page {page}", "IRC:SP:73, two-lane"), (f"Page {ev[-1].page}", "IRC:SP:84, four-lane")] if len(ev) > 1 else ())


STATES = ["Assam", "Bihar", "Kerala", "Punjab", "Haryana", "Rajasthan", "Odisha", "Jharkhand", "Telangana", "Karnataka",
          "Tamil Nadu", "Uttar Pradesh", "Madhya Pradesh", "West Bengal", "Chhattisgarh", "Uttarakhand", "Himachal Pradesh",
          "Gujarat", "Maharashtra", "Andhra Pradesh", "Goa"]


@check
def foreign_content(project: Project):
    """Text left over from another project: other states, chainages outside the road."""
    main = project.pdf("main_report")
    if main:
        opening_text = " ".join(main.pages[:15])
        for state in (s for s in STATES if s not in opening_text):
            for page, text in enumerate(main.pages, 1):
                flat = re.sub(r"\s+", " ", text)
                for m in re.finditer(rf"[^.]*(?:vehicles|traffic|state|roads?) (?:of|in) {state}\b[^.]*", flat):
                    yield finding("FOREIGN_CONTENT", "Major", f"Main Report uses data of another state ({state})",
                                  f"The sentence refers to {state}, which the report's introduction never mentions: "
                                  f"\"{m[0].strip()[:230]}\"",
                                  "Confirm which state's data was used and correct the text or the analysis.",
                                  [ev_text(main, page, state)])
    known = [x for s, _, _ in tcs_rows(project.pdf("schedule_b")) for x in (s.start, s.end)]
    if not known:
        return
    for pdf in project.pdfs:
        if pdf.kind == "tcs_drawings":
            continue
        for page, text in enumerate(pdf.pages, 1):
            for m in CHAINAGE.finditer(text):
                at = int(m[1]) * 1000 + int(m[2])
                if at > max(known) + 50000:
                    around = re.sub(r"\s+", " ", text[max(0, m.start() - 110): m.end() + 60])
                    yield finding("FOREIGN_CONTENT", "Major", f"Chainage {m[0]} is outside this project",
                                  f"The project runs from {ch(min(known))} to {ch(max(known))}. Text: \"...{around}...\"",
                                  "Check whether this passage was copied from another report and verify the data around it.",
                                  [ev_text(pdf, page, m[0])],
                                  [("Project", f"{ch(min(known))} to {ch(max(known))}"), ("Text says", m[0])])


@check
def supplied_material(project: Project):
    """Appendices that carry a heading but no content."""
    for pdf in project.pdfs:
        if not pdf.kind.startswith("schedule_"):
            continue
        with pymupdf.open(pdf.path) as doc:
            for page, text in enumerate(pdf.pages, 1):
                m = re.search(r"(Appendix|Annex\w*)\s*[-–]?\s*[A-Z\d-]*[IVX\d]+[^\n]*\n\s*([^\n]+)", text)
                p = doc[page - 1]
                if m and len(re.sub(r"\s+", " ", text)) < 420 and not p.get_images() and len(p.get_drawings()) < 20:
                    yield finding("COMPLETENESS", "Advisory", f"Annexure has a heading but no content: {re.sub(r'.*:-', '', m[2]).strip()[:60]}",
                                  f"Page {page} carries only the heading \"{re.sub(r'\s+', ' ', m[0]).strip()[:150]}\". "
                                  "The drawings may have been issued as a separate volume.",
                                  "Attach the content, or name the separate volume and its revision here.", [ev_text(pdf, page, m[2].strip()[:60])])


@check
def tolling_method(project: Project):
    """Barrier-free tolling and a conventional toll plaza should not be specified together."""
    pdf, spec = project.pdf("schedule_c"), project.pdf("schedule_d")
    if not pdf or not spec:
        return
    free = next(((p, m) for p, t in enumerate(spec.pages, 1)
                 if (m := re.search(r"Multi-Lane Free Flow|barrier-\s*free", t, re.I))), None)
    for page, text in enumerate(pdf.pages, 1):
        if free and re.search(r"MLFF", text) and (m := re.search(r"Toll\s+Booth", text, re.I)):
            yield finding("COMPLETENESS", "Major", "Schedule C asks for a toll plaza although tolling is barrier-free",
                          f"Page {page} says MLFF shall be implemented but also requires toll lanes and a toll booth complex. "
                          f"{spec.name} page {free[0]} describes MLFF as tolling without conventional plazas.",
                          "State which toll plaza items still apply with MLFF and delete the others.",
                          [ev_text(pdf, page, "MLFF toll system shall be implemented" if "MLFF toll system shall be implemented" in text else "MLFF"),
                           ev_text(pdf, page, m[0].split()[0] + " Booth"), ev_text(spec, free[0], free[1][0])],
                          reference="TOLLING")


@check
def project_length(project: Project):
    """Project length must be the same in the report and the schedules."""
    rows, report = tcs_rows(project.pdf("schedule_b")), project.pdf("main_report")
    if not rows or not report:
        return
    total = sum(s.span for s, _, _ in rows)
    for t in report.tables:
        for r in t.rows:
            m = re.match(r"road length", r.cells[1], re.I) if len(r.cells) > 2 else None
            v = re.match(r"([\d.]+) ?km", r.cells[2]) if m else None
            if v and abs(float(v[1]) * 1000 - total) >= 1:
                last = rows[-1]
                yield finding("CHAINAGE_CONTINUITY", "Advisory", "Project length differs between Main Report and Schedule B",
                              f"Main Report: {v[1]} km. Schedule B cross section table: {total / 1000:.3f} km, ending at {ch(last[0].end)}.",
                              "Use one length and one end chainage in all documents.", [ev_row(t, r), ev_row(last[2], last[0].row)],
                              [("Main Report", f"{v[1]} km"), ("Schedule B", f"{total / 1000:.3f} km")])
