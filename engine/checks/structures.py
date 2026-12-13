"""Cross-document checks on bridges, underpasses and culverts."""
import math
import re
from dataclasses import dataclass

from ..extract.pdf import chainages, number
from ..model import Evidence, Project
from .common import RULES, ch, chainage_column, check, col_letter, ev_cell, ev_row, ev_text, finding, num, sheet

TYPES = [   # first match wins; order matters (LVUP before VUP)
    ("Canal Syphon", r"canal syphon"), ("Major Bridge", r"major bridge"), ("Minor Bridge", r"minor bridge"),
    ("LVUP", r"\blvup\b"), ("SVUP", r"\bsvup\b"), ("PUP", r"\bpup\b"), ("VUP", r"\bvup\b"),
    ("FOB", r"\bfob\b|foot over"), ("Flyover", r"flyover"), ("Pipe Culvert", r"pipe culvert"),
    ("Box Culvert", r"box culvert|existing culverts"),
]


def type_of(text: str) -> str:
    return next((name for name, pat in TYPES if re.search(pat, text, re.I)), "")


def spans(text: str) -> list[tuple[int, float]]:
    return [(int(a), float(b)) for a, b in re.findall(r"(\d+)\s*x\s*(\d+(?:\.\d+)?)", text, re.I)]


def span_parts(cells: list[str]) -> list[tuple[int, float]]:
    """Spans from the first cell that has them; some tables split '1 x 3.0' over cells."""
    if "x" in (c.lower() for c in cells):
        i = [c.lower() for c in cells].index("x")
        if i and (found := spans(" ".join(cells[i - 1: i + 2]))):
            return found
    for c in cells:
        if found := spans(c):
            return found
    return spans(" ".join(cells))[:1]


def opening(parts) -> float:
    return sum(n * s for n, s in parts)


def show(parts) -> str:
    return " + ".join(f"{n} x {s:g}" for n, s in parts)


@dataclass
class Structure:
    type: str
    at: int
    parts: list
    evidence: Evidence
    area: float | None = None
    width: float | None = None
    skew: float = 0.0       # degrees
    existing: bool = False


def from_schedule(pdf) -> list[Structure]:
    """Proposed structures from Schedule B or the Main Report tables."""
    out = []
    for t in pdf.tables:
        if re.search(r"footpath|junction|intersection|summary|traffic|widening|utility|key features|improvement", t.title, re.I):
            continue
        kind = type_of(t.title)
        if "deck slab" in t.header:
            kind = "Flyover"
        if "culvert" in t.header and not kind:
            kind = "Box Culvert"
        if "fob type" in t.header:
            kind = "FOB"
        if not kind:
            continue
        for row in t.rows:
            joined = " ".join(row.cells)
            # a band such as "Minor Bridges (Main Carriageway)" inside a joined table changes the type
            if not chainages(joined):
                kind = type_of(joined) or kind
                continue
            if not row.cells[0].rstrip(".").split()[0].isdigit():
                continue
            own = type_of(" ".join(row.cells[:3])) or kind
            out.append(Structure(own, chainages(joined)[0], span_parts(row.cells[1:]), ev_row(t, row),
                                 existing="existing ch" in joined.lower()))
    return out


def from_estimate(book) -> list[Structure]:
    out = []
    for name in ("Bridge", "Grade Separator", "Culvert"):
        s = sheet(book, name)
        at_col = None
        for i, r in enumerate(s.rows if s else [], 1):
            head = chainage_column(r)
            at_col = at_col if head is None else head
            kind = type_of(" ".join(str(v) for v in r if isinstance(v, str)))
            if at_col is None or not kind or not isinstance(r[at_col], (int, float)) or r[at_col] < 1000:
                continue
            parts = span_parts([str(v) for v in r[at_col + 1:] if v is not None])
            shown = " | ".join(str(round(v, 2) if isinstance(v, float) else v) for v in r[:14] if v is not None)
            width, area = (r[8], r[9]) if name == "Bridge" else (None, None)
            if not (isinstance(width, (int, float)) and isinstance(area, (int, float))):
                width = area = None
            skew = r[3] if name == "Bridge" and isinstance(r[3], (int, float)) and 0 < r[3] < 80 else 0
            out.append(Structure(kind, int(r[at_col]), parts,
                                 ev_cell(book, s.name, i, col_letter(at_col), shown[:220]), area, width, skew))
    return out


@check
def estimate_vs_schedule(project: Project):
    """Every scheduled structure must be priced, at the same place and span."""
    sched, book = project.pdf("schedule_b"), project.book()
    if not sched or not book:
        return
    planned, priced = from_schedule(sched), from_estimate(book)
    if not priced:
        return
    tol = RULES["structure_match_tolerance_m"]
    family = {"Canal Syphon": "Box Culvert"}    # the estimate prices syphons as box culverts

    def fam(kind):
        return family.get(kind, kind)

    # closest pairs first, so that neighbours do not steal each other's match
    pairs = sorted((abs(q.at - p.at), a, b) for a, p in enumerate(planned) for b, q in enumerate(priced)
                   if fam(p.type) == fam(q.type) and abs(q.at - p.at) <= tol)
    match, used = {}, set()
    for _, a, b in pairs:
        if a not in match and b not in used:
            match[a] = b
            used.add(b)
    kinds = {fam(q.type) for q in priced}
    for a, p in enumerate(planned):
        if fam(p.type) not in kinds:
            continue
        if a not in match:
            other = next((b for b, q in enumerate(priced) if fam(q.type) == fam(p.type) and b not in used
                          and abs(q.at - p.at) <= 5 * tol), None)
            if other is not None:
                used.add(other)
                q = priced[other]
                yield finding("STRUCTURE_MATCH", "Major",
                              f"{p.type} at Ch. {ch(p.at)}: chainage differs by {abs(q.at - p.at)} m in the estimate",
                              f"Schedule B places it at {ch(p.at)}, the Cost Estimate at {ch(q.at)}. "
                              f"No other unmatched {p.type} is nearby, so these are taken as the same structure.",
                              "Confirm the location and use one chainage in all documents.", [p.evidence, q.evidence],
                              [("Schedule B", ch(p.at)), ("Cost Estimate", ch(q.at))])
                continue
            near = min((q for b, q in enumerate(priced) if fam(q.type) == fam(p.type) and b not in used),
                       key=lambda q: abs(q.at - p.at), default=None)
            extra = f" Nearest unmatched {p.type} in the estimate is at {ch(near.at)}." if near else ""
            yield finding("STRUCTURE_MATCH", "Major",
                          f"{p.type} at Ch. {ch(p.at)} is not priced in the Cost Estimate",
                          f"Schedule B lists a {p.type} at {ch(p.at)}; no matching item was found within {tol} m." + extra,
                          "Add the structure to the estimate, correct its chainage, or delete it from Schedule B if dropped.",
                          [p.evidence] + ([near.evidence] if near else []),
                          [("Schedule B", ch(p.at)), ("Cost Estimate", "Not found")])
            continue
        q = priced[match[a]]
        gap = abs(q.at - p.at)
        if p.parts and q.parts:
            x, y = opening(p.parts), opening(q.parts)
            along_skew = y / math.cos(math.radians(q.skew))
            if abs(x - y) > RULES["span_tolerance_m"] and q.skew and abs(x - along_skew) <= 0.01 * x:
                yield finding("STRUCTURE_MATCH", "Advisory",
                              f"{p.type} at Ch. {ch(p.at)}: spans are stated on a different basis",
                              f"Schedule B: {show(p.parts)} m (total {num(x)} m). Cost Estimate: {show(q.parts)} m "
                              f"(total {num(y)} m) at {num(q.skew)} degree skew. {num(y)} / cos {num(q.skew)} = "
                              f"{num(along_skew)} m, so both describe the same bridge: Schedule B appears to give the skew length "
                              f"and the estimate the square length.",
                              "State in Schedule B whether the span is measured square or along the skew.",
                              [p.evidence, q.evidence],
                              [("Schedule B, along skew", f"{num(x)} m"), ("Cost Estimate, square", f"{num(y)} m")])
            elif abs(x - y) > RULES["span_tolerance_m"]:
                note = ""
                if q.area and q.width:
                    length = q.area / q.width * math.cos(math.radians(q.skew))
                    note = (f" The priced slab area ({num(q.area)} sqm, deck width {num(q.width)} m) corresponds to {num(length)} m"
                            + (", so the amount follows the estimate's span." if abs(length - y) < abs(length - x) else "."))
                yield finding("STRUCTURE_MATCH", "Major",
                              f"{p.type} at Ch. {ch(p.at)}: span differs between Schedule B and the estimate",
                              f"Schedule B: {show(p.parts)} m (total {num(x)} m). "
                              f"Cost Estimate: {show(q.parts)} m (total {num(y)} m).{note}",
                              "Confirm the span from the GAD, then align Schedule B and the estimate.",
                              [p.evidence, q.evidence],
                              [("Schedule B", f"{show(p.parts)} m"), ("Cost Estimate", f"{show(q.parts)} m")])
            elif sorted(p.parts) != sorted(q.parts) and p.type != "Flyover":
                yield finding("STRUCTURE_MATCH", "Minor",
                              f"{p.type} at Ch. {ch(p.at)}: span arrangement differs, total length is the same",
                              f"Schedule B: {show(p.parts)} m. Cost Estimate: {show(q.parts)} m.",
                              "Confirm the number of spans from the GAD. It changes piers and foundations.",
                              [p.evidence, q.evidence],
                              [("Schedule B", f"{show(p.parts)} m"), ("Cost Estimate", f"{show(q.parts)} m")])
        if gap > 10 and not p.existing:
            yield finding("STRUCTURE_MATCH", "Minor",
                          f"{p.type} at Ch. {ch(p.at)}: chainage differs by {gap} m in the estimate",
                          f"Schedule B places it at {ch(p.at)}, the Cost Estimate at {ch(q.at)}.",
                          "Use one chainage in all documents.", [p.evidence, q.evidence],
                          [("Schedule B", ch(p.at)), ("Cost Estimate", ch(q.at))])
    for b, q in enumerate(priced):
        if b not in used:
            yield finding("STRUCTURE_MATCH", "Major",
                          f"{q.type} at Ch. {ch(q.at)} is priced but not in Schedule B",
                          f"The Cost Estimate prices a {q.type} at {ch(q.at)}; Schedule B has none within {tol} m.",
                          "Add it to Schedule B if required, otherwise remove it from the estimate.", [q.evidence],
                          [("Cost Estimate", ch(q.at)), ("Schedule B", "Not found")])


@check
def report_vs_schedule(project: Project):
    """Structure locations in the Main Report must match Schedule B."""
    sched, report = project.pdf("schedule_b"), project.pdf("main_report")
    if not sched or not report:
        return
    a, b = from_schedule(sched), from_schedule(report)
    for kind in sorted({x.type for x in b}):
        left = [x for x in a if x.type == kind]
        right = [x for x in b if x.type == kind]
        if len(right) < 2:
            continue
        for p in left:
            near = min(right, key=lambda q: abs(q.at - p.at))
            if abs(near.at - p.at) > RULES["structure_match_tolerance_m"]:
                yield finding("STRUCTURE_MATCH", "Major",
                              f"{kind} at Ch. {ch(p.at)} is missing from the Main Report",
                              f"Schedule B lists it; the nearest {kind} in the Main Report is at {ch(near.at)}.",
                              "Align the Main Report with Schedule B.", [p.evidence, near.evidence],
                              [("Schedule B", ch(p.at)), ("Main Report", "Not found")])
            elif p.parts and near.parts and abs(opening(p.parts) - opening(near.parts)) > RULES["span_tolerance_m"]:
                yield finding("STRUCTURE_MATCH", "Major",
                              f"{kind} at Ch. {ch(p.at)}: span differs between Schedule B and the Main Report",
                              f"Schedule B: {show(p.parts)} m. Main Report: {show(near.parts)} m.",
                              "Confirm the span from the GAD and correct the wrong document.",
                              [p.evidence, near.evidence],
                              [("Schedule B", f"{show(p.parts)} m"), ("Main Report", f"{show(near.parts)} m")])
            elif abs(near.at - p.at) > 10:
                yield finding("STRUCTURE_MATCH", "Minor",
                              f"{kind} at Ch. {ch(p.at)}: chainage differs in the Main Report",
                              f"Schedule B: {ch(p.at)}. Main Report: {ch(near.at)}.",
                              "Use one chainage in all documents.", [p.evidence, near.evidence],
                              [("Schedule B", ch(p.at)), ("Main Report", ch(near.at))])


@check
def schedule_a_counts(project: Project):
    """Schedule A summary of structures must equal its own itemised tables."""
    pdf = project.pdf("schedule_a")
    for page, text in enumerate(pdf.pages if pdf else [], 1):
        flat = re.sub(r"\s+", " ", text)
        for label, stated in re.findall(r"No\. of (Minor Bridges|Major Bridges)\s+(\d+)", flat):
            table = next((t for t in pdf.tables if label.lower() in t.title.lower()), None)
            if not table:
                continue
            rows = [r for r in table.rows if chainages(" ".join(r.cells))]
            if len(rows) != int(stated):
                yield finding("STRUCTURE_COUNT", "Major",
                              f"Schedule A summary says {int(stated)} {label.lower()}, its own table lists {len(rows)}",
                              f"The summary on page {page} states {int(stated)}; the itemised table has {len(rows)} entries.",
                              "Correct the summary, or the table if an entry is wrong.",
                              [ev_text(pdf, page, f"No. of {label}", f"summary value {stated}"),
                               ev_row(table, rows[-1], f"Last of {len(rows)} entries: " + " | ".join(rows[-1].cells))],
                              [("Summary states", int(stated)), ("Table lists", len(rows))])


WORDS = {"flyover": "Flyover", "major bridge": "Major Bridge", "minor bridge": "Minor Bridge", "lvup": "LVUP",
         "light vehicular underpas": "LVUP", "pup": "PUP", "vup": "VUP", "vehicular underpas": "VUP",
         "box culvert": "Box Culvert", "pipe culvert": "Pipe Culvert", "fob": "FOB", "foot over bridge": "FOB"}


def _label(text: str) -> str:
    key = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", text.lower())).strip()
    if "pedestrian" in key and "under" in key:
        return "PUP"
    return WORDS.get(re.sub(r"(es|s)$", "", key), "")


@check
def proposed_counts(project: Project):
    """The number of proposed structures must be the same everywhere it is stated."""
    sched, report = project.pdf("schedule_b"), project.pdf("main_report")
    if not sched:
        return
    items = from_schedule(sched)
    stated = []
    for pdf in filter(None, (sched, report)):
        for t in pdf.tables:
            if not re.search(r"summary of culverts|key features of the proposed|proposed improvement to structures", t.title, re.I):
                continue
            improvement = "improvement" in t.title.lower()
            for r in t.rows:
                kind = _label(r.cells[1]) if len(r.cells) > 2 else ""
                cells = r.cells[2:]
                counts = [int(m[1]) for c in cells if (m := re.match(r"(\d+)(\s*Nos\.?)?$", c.split("(")[0].strip(), re.I))]
                if not kind or not counts:
                    continue
                value = counts[-1]
                if improvement and len(cells) >= 5 and cells[0] != "-":
                    value -= counts[0]      # retained structures are not new work
                stated.append((kind, value, ev_row(t, r)))
    for kind, value, ev in stated:
        have = [s for s in items if s.type == kind]
        if have and len(have) != value:
            syphons = [s for s in items if s.type == "Canal Syphon"]
            explained = kind == "Box Culvert" and syphons and value == len(have) + len(syphons)
            note = (f" The difference equals the {len(syphons)} canal syphons that Schedule B lists separately, "
                    "so they may be counted as box culverts here.") if explained else ""
            src = "Schedule B summary" if ev.doc == sched.name else f"Main Report p. {ev.page}"
            yield finding("STRUCTURE_COUNT", "Advisory" if explained else "Major",
                          f"{kind}: {value} stated in {src}, {len(have)} itemised in Schedule B",
                          f"{ev.where} gives {value} proposed; the Schedule B tables list {len(have)}." + note,
                          "Reconcile the count and use the same number in every document.",
                          [ev, have[-1].evidence], [(src, value), ("Schedule B tables", len(have))])
