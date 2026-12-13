"""Checks that apply to any From-To table in any schedule or report."""
import re
from dataclasses import replace

from ..model import Project
from .common import RULES, ch, check, ev_row, finding, is_total, num, short_title, stretches
from ..extract.pdf import number


def _tables(project: Project):
    for pdf in project.pdfs:
        if pdf.kind in ("schedule_a", "schedule_b", "schedule_c", "schedule_d",
                        "main_report", "tcs_schedule", "pavement_report"):
            for t in pdf.tables:
                yield pdf, t


@check
def row_length(project: Project):
    """Length printed in a row must equal To - From."""
    tol = RULES["length_tolerance_m"]
    for _, t in _tables(project):
        if "kv" in t.header or "speed" in t.header and "length" not in t.header:
            continue            # utility lines are not continuous along the chainage
        for s in stretches(t):
            lengths = {v for v in (s.lhs, s.rhs, s.length) if v}
            if len(lengths) != 1 or s.span <= 0:
                continue
            got = lengths.pop()
            diff = got - s.span
            if abs(diff) <= tol:
                continue
            severity = "Major" if abs(diff) >= RULES["major_length_diff_m"] else "Minor"
            yield finding(
                "ROW_LENGTH", severity,
                f"Length does not match chainage at Ch. {ch(s.start)} to {ch(s.end)}",
                f"{short_title(t)}: chainages {ch(s.start)} to {ch(s.end)} give {num(s.span)} m, "
                f"but the row states {num(got)} m (difference {num(diff)} m).",
                "Confirm the correct chainage or length and revise the row, its total and the priced quantity.",
                [ev_row(t, s.row)], [("Chainages give", f"{num(s.span)} m"), ("Row states", f"{num(got)} m")])


@check
def row_total(project: Project):
    """Total printed in a row must equal LHS + RHS."""
    for _, t in _tables(project):
        for s in stretches(t):
            if s.total is None or (s.lhs is None and s.rhs is None):
                continue
            want = (s.lhs or 0) + (s.rhs or 0)
            if abs(want - s.total) > RULES["length_tolerance_m"]:
                yield finding(
                    "ROW_TOTAL", "Minor",
                    f"Row total is wrong at Ch. {ch(s.start)} to {ch(s.end)}",
                    f"{short_title(t)}: LHS {num(s.lhs or 0)} m + RHS {num(s.rhs or 0)} m = {num(want)} m, "
                    f"but the row total is {num(s.total)} m.",
                    "Correct the row total and re-check the table total.",
                    [ev_row(t, s.row)], [("LHS + RHS", f"{num(want)} m"), ("Row total", f"{num(s.total)} m")])


@check
def table_total(project: Project):
    """Total row must equal the sum of the rows above it."""
    for _, t in _tables(project):
        if "kv" in t.header:
            continue
        rows = stretches(t)
        totals = [r for r in t.rows if is_total(r) and not re.search(r"each side", r.cells[0], re.I)]
        if len(rows) < 2 or not totals:
            continue
        last = totals[-1]
        stated = next((number(c) for c in reversed(last.cells) if number(c) is not None), None)
        if stated is None:
            continue
        parts = []
        for s in rows:
            if s.total is not None:
                parts.append(s.total)
            elif s.lhs is not None or s.rhs is not None:
                parts.append((s.lhs or 0) + (s.rhs or 0))
            else:
                parts.append(s.length)
        if any(p is None for p in parts):
            continue
        if "nos. of" in t.header:       # the total row counts items, not metres
            counts = [number(s.row.cells[-1]) for s in rows]
            if any(c is None for c in counts):
                continue
            parts = counts
            rows = [replace(s, lhs=None, rhs=None) for s in rows]
        printed = sum(parts)
        by_side = sum((s.lhs or 0) + (s.rhs or 0) if (s.lhs is not None or s.rhs is not None) else p
                      for s, p in zip(rows, parts))
        if "km" in last.cells[0].lower():
            printed, by_side = printed / 1000, by_side / 1000
        if min(abs(printed - stated), abs(by_side - stated)) <= max(1, stated * 1e-4):
            continue
        gap = abs(printed - stated)
        severity = "Major" if gap > stated * 0.05 else "Minor" if gap > max(10, stated * 2e-4) else "Advisory"
        yield finding(
            "TABLE_TOTAL", severity, f"Table total is wrong: {short_title(t)}",
            f"The {len(rows)} rows add up to {num(printed)}, but the table states {num(stated)} "
            f"(difference {num(stated - printed)}).",
            "Re-add the table and correct either the rows or the total.",
            [ev_row(t, last), ev_row(t, rows[0].row, f"First of {len(rows)} rows; sum of rows = {num(printed)}")],
            [("Rows add up to", num(printed)), ("Table states", num(stated))])


@check
def continuity(project: Project):
    """Full-length stretch tables must not leave gaps or overlap."""
    for _, t in _tables(project):
        rows = stretches(t)
        if len(rows) < 10 or not re.search(r"tcs|erow|right of|land use", t.header):
            continue
        if sum(s.span for s in rows) < 30000:
            continue
        for a, b in zip(rows, rows[1:]):
            if a.end != b.start:
                kind = "Gap" if b.start > a.end else "Overlap"
                yield finding(
                    "CHAINAGE_CONTINUITY", "Major",
                    f"{kind} of {abs(b.start - a.end)} m at Ch. {ch(a.end)}",
                    f"{short_title(t)}: one stretch ends at {ch(a.end)} and the next starts at {ch(b.start)}.",
                    "Correct the chainages so that the full length is covered once.",
                    [ev_row(t, a.row), ev_row(t, b.row)],
                    [("One stretch ends", ch(a.end)), ("Next one starts", ch(b.start))])


@check
def wall_overlap(project: Project):
    """Walls listed twice on the same side are double-counted."""
    for _, t in _tables(project):
        if not re.search(r"wall", t.title, re.I) or "side" not in t.header:
            continue
        rows = [s for s in stretches(t) if s.side in ("LHS", "RHS")]
        for side in ("LHS", "RHS"):
            ordered = sorted((s for s in rows if s.side == side), key=lambda s: (s.start, s.end))
            for a, b in zip(ordered, ordered[1:]):
                common = min(a.end, b.end) - b.start
                if common > 10:
                    yield finding(
                        "CHAINAGE_CONTINUITY", "Major" if common >= 100 else "Minor",
                        f"{side} walls overlap for {common} m at Ch. {ch(b.start)}",
                        f"{short_title(t)}: {ch(a.start)} to {ch(a.end)} and {ch(b.start)} to {ch(b.end)} "
                        f"are both listed on the {side}, so {common} m is counted twice in the total.",
                        "Confirm whether two walls are intended. If not, delete the duplicate length.",
                        [ev_row(t, a.row), ev_row(t, b.row)],
                        [(f"Row {x.row.cells[0]}", f"{ch(x.start)} to {ch(x.end)}") for x in (a, b)])


@check
def width_range(project: Project):
    """A road width outside any realistic range is a typing error."""
    for _, t in _tables(project):
        for s in stretches(t):
            if s.width and s.width > RULES["max_road_width_m"]:
                same = [x.width for x in stretches(t) if x.width and x.width <= RULES["max_road_width_m"]]
                yield finding(
                    "VALUE_RANGE", "Major", f"Impossible width of {num(s.width)} m at Ch. {ch(s.start)}",
                    f"{short_title(t)}: the width column states {num(s.width)} m. Other rows of the table "
                    f"range from {num(min(same))} to {num(max(same))} m.",
                    "Enter the correct carriageway width for this stretch.", [ev_row(t, s.row)],
                    [("This row", f"{num(s.width)} m"), ("Other rows", f"{num(min(same))} to {num(max(same))} m")])


@check
def one_side_rule(project: Project):
    """A one-side cross section cannot carry a length on both sides."""
    sched = project.pdf("schedule_b") or project.pdf("tcs_schedule")
    if not sched:
        return
    one_side = {r.cells[4] for t in sched.tables for r in t.rows
                if len(r.cells) > 5 and "tcs no" in t.header and "one side" in r.cells[5].lower()}
    for _, t in _tables(project):
        for s in stretches(t):
            tcs = s.row.cells[-1]
            if tcs in one_side and s.lhs and s.rhs:
                yield finding(
                    "SIDE_RULE", "Major", f"{tcs} is one-sided but both sides are counted at Ch. {ch(s.start)}",
                    f"{short_title(t)}: {tcs} has a service road on one side only, but the row counts "
                    f"{num(s.lhs)} m on the LHS and {num(s.rhs)} m on the RHS.",
                    "Keep the length only on the side that has the service road and correct the total.",
                    [ev_row(t, s.row)], [(tcs, "One side only"), ("Row counts", "Both sides")])
