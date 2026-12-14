"""Check the road geometry in the Curve Report against IRC:SP:84 and Schedule D."""
import re
from dataclasses import dataclass

from ..extract.pdf import number
from ..model import Evidence, Project
from .common import RULES, ch, check, col_letter, ev_cell, ev_row, ev_text, finding, num, stretches
from .structures import from_schedule

IRC = RULES["irc_geometry"]
CODE = "IRC:SP:84-2019"


def _value(v) -> float | None:
    m = re.search(r"-?\d+(\.\d+)?", str(v).replace(",", "")) if v is not None else None
    return float(m[0]) if m else None


def _at(v) -> float | None:
    m = re.search(r"(\d+)\s*\+\s*(\d+(?:\.\d+)?)", str(v))
    return int(m[1]) * 1000 + float(m[2]) if m else None


def _columns(sheet, wanted: dict) -> tuple[int, dict]:
    """Header row, and the column of each wanted heading. The first three headings are required."""
    for i, row in enumerate(sheet.rows[:12]):
        heads = [re.sub(r"\s+", " ", str(v or "")).strip().lower() for v in row]
        cols = {k: next((c for c, h in enumerate(heads) if re.search(p, h)), None) for k, p in wanted.items()}
        if all(cols[k] is not None for k in list(wanted)[:3]):
            return i, cols
    return -1, {}


def _records(book, wanted):
    for s in book.sheets.values() if book else []:
        head, cols = _columns(s, wanted) if s.visible else (-1, {})
        if head >= 0:
            for i, row in enumerate(s.rows[head + 1:], head + 2):
                yield s.name, i, cols, {k: row[c] if c is not None and c < len(row) else None for k, c in cols.items()}


@dataclass
class Curve:
    """One element of the horizontal alignment. Straight lines have no radius."""
    book: object
    sheet: str
    row: int
    cols: dict
    start: float
    end: float
    radius: float | None
    speed: float | None
    tilt: float | None
    widening: float | None

    def evidence(self, what="radius") -> Evidence:
        col = self.cols["radius"] if self.cols.get(what) is None else self.cols[what]
        bits = [f"{ch(self.start)} to {ch(self.end)}"]
        bits += [f"radius {num(self.radius)} m"] if self.radius else []
        bits += [f"{num(self.speed)} km/h"] if self.speed else []
        bits += [f"superelevation {num(self.tilt)}%"] if self.tilt else []
        return ev_cell(self.book, self.sheet, self.row, col_letter(col), " | ".join(bits))


def curves(book) -> list[Curve]:
    out = []
    wanted = {"radius": r"^radius", "start": r"^(start|from).*(station|ch)", "end": r"^(end|to)\b.*(station|ch)", "speed": r"design speed",
              "tilt": r"super\s*elev", "wide": r"widening"}
    for name, i, cols, r in _records(book, wanted):
        a, b = _at(r["start"]), _at(r["end"])
        if a is not None and b is not None and b > a:
            out.append(Curve(book, name, i, cols, a, b, *(_value(r[k]) for k in ("radius", "speed", "tilt", "wide"))))
    return out


@dataclass
class Grade:
    """A point where the gradient changes. Gradients are fractions."""
    book: object
    sheet: str
    row: int
    cols: dict
    at: float
    before: float | None
    after: float | None
    shape: str
    speed: float | None
    length: float | None

    def evidence(self, what="after") -> Evidence:
        col = self.cols["at"] if self.cols.get(what) is None else self.cols[what]
        text = f"gradient changes at {ch(self.at)}" + (f" to {num(100 * self.after)}%" if self.after is not None else "")
        return ev_cell(self.book, self.sheet, self.row, col_letter(col), text)


def grades(book) -> list[Grade]:
    def slope(v):
        value = _value(v)
        return value / 100 if value is not None and "%" in str(v) else value

    out = []
    wanted = {"at": r"pvi station", "before": r"grade in", "after": r"grade out", "shape": r"crest|sag|curve type",
              "speed": r"design speed", "length": r"curve length|length"}
    for name, i, cols, r in _records(book, wanted):
        if (a := _at(r["at"])) is not None:
            out.append(Grade(book, name, i, cols, a, slope(r["before"]), slope(r["after"]), str(r["shape"] or ""),
                             _value(r["speed"]), _value(r["length"])))
    return out


def _terrain(project) -> Evidence | None:
    """Where the documents call the terrain plain and rolling. The limits below hold only for that terrain."""
    for kind in ("schedule_b", "schedule_a", "main_report"):
        pdf = project.pdf(kind)
        for n, text in enumerate(pdf.pages if pdf else [], 1):
            if m := re.search(r"plain\s*(and|&|/)\s*rolling[\]\s]*terrain", text, re.I):
                return ev_text(pdf, n, re.sub(r"\s+", " ", m[0]), "terrain of the project")
    return None


@check
def speed_deviations(project: Project):
    """Stretches designed below the ruling speed must be listed in Schedule D."""
    pdf = project.pdf("schedule_d")
    table = next((t for t in pdf.tables if "speed" in t.header), None) if pdf else None
    line = [c for c in curves(project.book("curve_report")) if c.speed]
    if not table or not line:
        return
    listed = sorted((s.start, s.end) for s in stretches(table))
    slow = []
    for c in line:
        if c.speed < IRC["ruling_speed_kmph"]:
            if slow and slow[-1][1] == c.start:
                slow[-1][1] = c.end
                slow[-1][2].append(c)
            else:
                slow.append([c.start, c.end, [c]])
    left = []
    for a, b, parts in slow:
        at = a
        for x, y in listed + [(b, b)]:
            if y > at and x <= b:
                if x - at > 20:
                    left.append((at, x, next(c for c in parts if c.end > at)))
                at = max(at, y)
    if not left:
        return
    total = num(round(sum(y - x for x, y, _ in left)))
    yield finding("SPEED_DEVIATION", "Major",
                  f"{total} m designed below {IRC['ruling_speed_kmph']} km/h is not listed in Schedule D",
                  "The Curve Report uses a lower design speed on " + "; ".join(
                      f"{ch(x)} to {ch(y)} ({num(round(y - x))} m, {num(c.speed)} km/h)" for x, y, c in left)
                  + f". Schedule D lists {len(listed)} stretches with reduced speed, and none of them covers this length.",
                  "Add the stretches to the design speed table of Schedule D, or design them for the ruling speed.",
                  [c.evidence("speed") for _, _, c in left[:5]] + [ev_row(table, table.rows[-1])],
                  [("Curve Report, not listed", f"{total} m"), ("Schedule D", f"{len(listed)} stretches")])


@check
def horizontal_curves(project: Project):
    """Radius, superelevation and widening of curves against IRC:SP:84."""
    arcs = [c for c in curves(project.book("curve_report")) if c.radius]
    terrain = _terrain(project) if arcs else None
    if not terrain:
        return
    low, wish = IRC["absolute_min_radius_m"], IRC["desirable_min_radius_m"]
    below = [c for c in arcs if c.radius < low]
    if below:
        yield finding("IRC_RADIUS", "Critical",
                      f"{len(below)} curve{'s are' if len(below) > 1 else ' is'} sharper than the absolute minimum radius of {low} m",
                      "; ".join(f"{ch(c.start)} to {ch(c.end)}: radius {num(c.radius)} m" for c in below)
                      + f". For plain and rolling terrain the manual sets {low} m as the absolute minimum, also on restricted sections.",
                      "Increase the radius, or get a deviation approved and state it in the schedules.",
                      [c.evidence() for c in below[:5]] + [terrain],
                      [("Curve Report, smallest", f"{num(min(c.radius for c in below))} m"), (CODE, f"{low} m")])
    tight = [c for c in arcs if low <= c.radius < wish]
    sched = project.pdf("schedule_b")
    if tight and sched and not any(re.search(r"minimum radi|radi(us|i) of (horizontal )?curve|curve radi", p, re.I) for p in sched.pages):
        yield finding("IRC_RADIUS", "Major",
                      f"{len(tight)} curve{'s' if len(tight) > 1 else ''} below the desirable radius of {wish} m not indicated in Schedule B",
                      f"Radius of at least {low} m but below {wish} m at " + "; ".join(f"{ch(c.start)} ({num(c.radius)} m)" for c in tight)
                      + ". The manual allows this only on sections indicated in Schedule B, and Schedule B does not mention curve radius.",
                      "Indicate these sections in Schedule B, or increase the radius.", [c.evidence() for c in tight[:5]],
                      [("Curves below the desirable radius", len(tight)), ("Indicated in Schedule B", 0)])
    for c in arcs:
        limit = IRC["max_superelevation_small_radius_pct"] if c.radius < wish else IRC["max_superelevation_pct"]
        if c.tilt and c.tilt > limit + 0.05:
            yield finding("IRC_SUPERELEVATION", "Major", f"Curve at Ch. {ch(c.start)}: superelevation {num(c.tilt)}% is above {limit}%",
                          f"Radius {num(c.radius)} m. The manual limits superelevation to {limit} percent for this radius.",
                          "Reduce the superelevation or revise the curve.", [c.evidence("tilt")],
                          [("Curve Report", f"{num(c.tilt)}%"), (CODE, f"{limit}%")])
        if c.cols.get("wide") is not None and c.radius <= IRC["widening_up_to_radius_m"] and not c.widening:
            yield finding("IRC_WIDENING", "Major", f"Curve at Ch. {ch(c.start)}: no extra width is given for radius {num(c.radius)} m",
                          "The manual asks for a wider carriageway on curves up to 300 m radius. The widening column is empty for this curve.",
                          "Give the extra width of the manual for this curve.", [c.evidence("wide")],
                          [("Curve Report", "0 m"), (CODE, "extra width needed")])


def needed_length(speed: float, change: float, kind: str) -> float | None:
    """Minimum vertical curve length of IRC:SP:23. `change` is the change of gradient as a fraction."""
    key = str(int(speed))
    if key not in IRC["intermediate_sight_m"] or not change:
        return None
    if kind == "crest":     # intermediate sight distance, eye and object 1.2 m high
        s, c = IRC["intermediate_sight_m"][key], 9.6
    else:                   # headlight distance = stopping sight distance
        s = IRC["stopping_sight_m"][key]
        c = 1.5 + 0.035 * s
    length = change * s * s / c
    return length if length > s else 2 * s - c / change


@check
def vertical_alignment(project: Project):
    """Gradients and vertical curves against IRC:SP:84 and IRC:SP:23."""
    points = grades(project.book("curve_report"))
    terrain = _terrain(project) if len(points) > 1 else None
    if not terrain:
        return
    runs = [(a, b, abs(100 * a.after)) for a, b in zip(points, points[1:]) if a.after is not None]
    limit, ruling, slack = IRC["limiting_gradient_pct"], IRC["ruling_gradient_pct"], IRC["gradient_rounding_pct"]
    for a, b, g in runs:
        if g > limit + slack:
            yield finding("IRC_GRADIENT", "Major", f"Gradient of {num(g)}% from Ch. {ch(a.at)} to {ch(b.at)} is above the limit of {limit}%",
                          f"The limiting gradient for plain and rolling terrain is {limit} percent.", "Flatten the profile in this length.",
                          [a.evidence(), terrain], [("Curve Report", f"{num(g)}%"), (CODE, f"{limit}%")])
    steep = [x for x in runs if ruling + slack < x[2] <= limit + slack]
    if steep:
        length = sum(b.at - a.at for a, b, _ in steep)
        longest = sorted(steep, key=lambda x: x[0].at - x[1].at)[:5]
        yield finding("IRC_GRADIENT", "Advisory",
                      f"{length / 1000:.1f} km of the road is steeper than the ruling gradient of {ruling}%",
                      f"{len(steep)} stretches lie between the ruling ({ruling}%) and the limiting gradient ({limit}%), measured between the points "
                      "where the gradient changes. Longest: "
                      + "; ".join(f"{ch(a.at)} to {ch(b.at)} ({num(round(b.at - a.at))} m, {num(g)}%)" for a, b, g in longest)
                      + ". The manual keeps the limiting gradient for difficult situations and short lengths.",
                      "Record the reason for the steeper gradient on the long stretches.", [a.evidence() for a, _, _ in longest],
                      [("Length above the ruling gradient", f"{num(round(length))} m"), ("Ruling gradient", f"{ruling}%")])
    space = IRC["min_grade_change_spacing_m"]
    for a, b in zip(points[1:-1], points[2:-1]):        # the first and last points are the ends of the project
        if b.at - a.at < space:
            yield finding("IRC_GRADE_CHANGE", "Minor", f"Gradient changes twice within {num(b.at - a.at)} m at Ch. {ch(a.at)}",
                          f"Changes at {ch(a.at)} and {ch(b.at)}. The manual does not allow a grade change within {space} m.",
                          "Merge the two changes.", [a.evidence("at"), b.evidence("at")],
                          [("Curve Report", f"{num(b.at - a.at)} m"), (CODE, f"{space} m")])
    for g in points:
        kind = "crest" if re.search("crest|summit|hog", g.shape, re.I) else "sag" if re.search("sag|valley", g.shape, re.I) else ""
        if not kind or not g.length or not g.speed or g.before is None or g.after is None:
            continue
        change = abs(g.after - g.before)
        need = needed_length(g.speed, change, kind)
        if need and g.length < need - 1:
            yield finding("IRC_SIGHT", "Major", f"Vertical curve at Ch. {ch(g.at)} is too short for the sight distance",
                          f"{kind.capitalize()} curve, {num(g.speed)} km/h, change of gradient {num(100 * change)}%. Length given "
                          f"{num(g.length)} m, length needed {num(round(need, 1))} m.", "Lengthen the vertical curve.", [g.evidence("length")],
                          [("Curve Report", f"{num(g.length)} m"), ("Needed", f"{num(round(need, 1))} m")])


@check
def underpass_clearance(project: Project):
    """Height and width of underpasses in Schedule B against IRC:SP:84."""
    pdf = project.pdf("schedule_b")
    low = []
    for s in from_schedule(pdf) if pdf else []:
        if s.type not in ("VUP", "LVUP", "SVUP", "PUP") or not s.parts:
            continue
        table, row = next(((t, r) for t in pdf.tables for r in t.rows
                           if r.page == s.evidence.page and r.bbox == s.evidence.bbox), (None, None))
        i = next((i for i, c in enumerate(row.cells) if re.search(r"\d\s*x\s*\d", c, re.I)), None) if row else None
        if i is None or "vertical" not in table.header or i + 1 >= len(row.cells):
            continue
        high, width = number(row.cells[i + 1]), max(w for _, w in s.parts)
        if not high:
            continue
        tall, wide = IRC["underpass_m"]["SVUP" if s.type == "PUP" else s.type]
        if s.type == "PUP":
            if high < tall:
                low.append((s, high))
        elif high < tall or width < wide:
            yield finding("IRC_UNDERPASS", "Major", f"{s.type} at Ch. {ch(s.at)} is smaller than the manual allows",
                          f"Schedule B: {num(width)} m wide, {num(high)} m high. Manual: {num(wide)} m wide, {num(tall)} m high.",
                          "Increase the opening or state the deviation in Schedule D.", [s.evidence],
                          [("Schedule B", f"{num(width)} x {num(high)} m"), (CODE, f"{num(wide)} x {num(tall)} m")])
    if low:
        least = num(IRC["underpass_m"]["SVUP"][0])
        yield finding("IRC_UNDERPASS", "Advisory",
                      f"{len(low)} pedestrian underpasses are {num(low[0][1])} m high; the lowest underpass type in the manual is {least} m",
                      f"{CODE} does not list a pedestrian underpass (PUP). Its smallest type is the SVUP, 7 m wide and {least} m high. "
                      "Schedule B gives: " + "; ".join(f"{ch(s.at)} ({num(h)} m)" for s, h in low) + ".",
                      "Confirm that the lower height is intended and covered by the deviations in Schedule D.", [s.evidence for s, _ in low[:4]],
                      [("Schedule B, PUP", f"{num(low[0][1])} m high"), (f"{CODE}, SVUP", f"{least} m high")])


@check
def scanned_pages(project: Project):
    """Pages that are only pictures must be pointed out to the officer."""
    for pdf in project.pdfs:
        used = [p for p in pdf.scanned if len(re.findall(r"\d+", pdf.pages[p - 1])) >= 10]
        if used:
            yield finding("SCANNED_PAGE", "Advisory", f"{len(used)} scanned page{'s' if len(used) > 1 else ''} read with OCR in {pdf.name}",
                          f"Page {', '.join(map(str, used[:20]))}: the page is a picture. Its text was read on this computer with OCR, "
                          "which can misread a digit.", "Compare the values of these pages with the original before using them.",
                          [Evidence(pdf.name, f"page {p}, scanned page", f"{len(pdf.pages[p - 1].split())} words read", page=p) for p in used[:4]])
        if pdf.unread:
            yield finding("SCANNED_PAGE", "Major",
                          f"{len(pdf.unread)} scanned page{'s' if len(pdf.unread) > 1 else ''} could not be read in {pdf.name}",
                          f"Page {', '.join(map(str, pdf.unread[:20]))}: the page is a picture and the OCR part is not installed, "
                          "so it was not checked.", "Install the OCR part, or check these pages by hand.",
                          [Evidence(pdf.name, f"page {p}, scanned page", "not read", page=p) for p in pdf.unread[:4]])
