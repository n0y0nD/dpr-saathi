"""Compare the drawings with the schedules and the curve report."""
from ..model import Evidence, Project
from .common import RULES, ch, check, doc_label, finding, num
from .geometry import curves
from .structures import from_schedule, opening, show

DRAWINGS = ("plan_profile", "furniture_drawing")


def ev_label(pdf, label) -> Evidence:
    place = "box on the profile" if label.source == "profile" else "box on the plan"
    return Evidence(pdf.name, f"page {label.page}, {place}", label.text[:220], page=label.page, bbox=label.bbox)


def _drawn(project):
    for kind in DRAWINGS:
        pdf = project.pdf(kind)
        boxes = [x for x in pdf.labels if x.kind == "structure" and x.data["type"]] if pdf else []
        if boxes:
            yield pdf, boxes


def _pair(planned, boxes, tol):
    """Closest pairs first. Plan and profile of one drawing set may both show the same structure."""
    match = {}
    for source in ("profile", "plan"):
        here = [(b, x) for b, x in enumerate(boxes) if x.source == source]
        used = set()
        for _, a, b in sorted((abs(x.at - p.at), a, b) for a, p in enumerate(planned) for b, x in here
                              if x.data["type"] == p.type and abs(x.at - p.at) <= tol):
            if b not in used and (a, source) not in match:
                match[a, source] = b
                used.add(b)
    return match


@check
def drawings_vs_schedule(project: Project):
    """Structures on the drawings must match Schedule B."""
    sched = project.pdf("schedule_b")
    if not sched:
        return
    planned = [p for p in from_schedule(sched) if not p.existing]     # retained bridges carry the old chainage
    tol = RULES["structure_match_tolerance_m"]
    spans, shifted = {}, {}
    for pdf, boxes in _drawn(project):
        label = doc_label(pdf.name)
        match = _pair(planned, boxes, tol)
        kinds = {x.data["type"] for x in boxes}
        free = [x for b, x in enumerate(boxes) if b not in match.values()]
        missing = []
        for a, p in enumerate(planned):
            found = [boxes[match[a, s]] for s in ("profile", "plan") if (a, s) in match]
            if not found:
                if p.type not in kinds:
                    continue
                far = next((x for x in sorted(free, key=lambda x: abs(x.at - p.at))
                            if x.data["type"] == p.type and abs(x.at - p.at) <= 300), None)
                if not far:
                    missing.append(p)
                    continue
                free = [x for x in free if abs(x.at - far.at) > 1 or x.data["type"] != far.data["type"]]
                yield finding("DRAWING_MATCH", "Major",
                              f"{p.type} at Ch. {ch(p.at)} is drawn {num(abs(far.at - p.at))} m away on the {label}",
                              f"Schedule B places it at {ch(p.at)}. The {label} shows the only unmatched {p.type} nearby at {ch(far.at)}.",
                              "Confirm the location and use one chainage in the schedule and on every drawing.",
                              [p.evidence, ev_label(pdf, far)], [("Schedule B", ch(p.at)), (label, ch(far.at))])
                continue
            for x in found:
                if p.parts and x.data["parts"] and abs(opening(x.data["parts"]) - opening(p.parts)) > RULES["span_tolerance_m"]:
                    spans.setdefault(a, []).append((pdf, label, x))
                    break
            off = max(found, key=lambda x: abs(x.at - p.at))
            if abs(off.at - p.at) > 10:
                yield finding("DRAWING_MATCH", "Minor",
                              f"{p.type} at Ch. {ch(p.at)}: chainage differs by {num(abs(off.at - p.at))} m on the {label}",
                              f"Schedule B: {ch(p.at)}. {label}: {ch(off.at)}.", "Use one chainage in all documents.",
                              [p.evidence, ev_label(pdf, off)], [("Schedule B", ch(p.at)), (label, ch(off.at))])
            elif abs(off.at - p.at) >= 1:
                shifted.setdefault(a, (pdf, off))
        if missing:
            names = ", ".join(f"{p.type} {ch(p.at)}" for p in missing)
            yield finding("DRAWING_MATCH", "Minor",
                          f"{len(missing)} structure{'s' if len(missing) > 1 else ''} of Schedule B not marked on the {label}",
                          f"No structure box was found on the {label} for: {names}. "
                          f"The other {len(planned) - len(missing)} structures were looked up and found.",
                          f"Mark them on the {label}, or delete them from Schedule B if dropped.",
                          [p.evidence for p in missing[:6]], [("Schedule B", len(planned)), (label, len(planned) - len(missing))])
        seen = set()
        for x in free:
            if (x.data["type"], x.at) in seen:
                continue
            seen.add((x.data["type"], x.at))
            yield finding("DRAWING_MATCH", "Major",
                          f"{x.data['type']} at Ch. {ch(x.at)} is drawn on the {label} but not in Schedule B",
                          f"The {label} shows a {x.data['type']} at {ch(x.at)}; Schedule B has none within {tol} m.",
                          "Add it to Schedule B if required, otherwise remove it from the drawing.", [ev_label(pdf, x)],
                          [(label, ch(x.at)), ("Schedule B", "Not found")])
    for a, hits in spans.items():
        p = planned[a]
        other = " ".join(f"{label}: {show(x.data['parts'])} m (total {num(opening(x.data['parts']))} m)." for _, label, x in hits)
        yield finding("DRAWING_MATCH", "Major",
                      f"{p.type} at Ch. {ch(p.at)}: span differs between Schedule B and the drawing",
                      f"Schedule B: {show(p.parts)} m (total {num(opening(p.parts))} m). {other}",
                      "Confirm the span from the GAD, then correct the schedule or the drawing.",
                      [p.evidence] + [ev_label(pdf, x) for pdf, _, x in hits],
                      [("Schedule B", f"{show(p.parts)} m")] + [(label, f"{show(x.data['parts'])} m") for _, label, x in hits])
    if shifted:
        rows = [(planned[a], *v) for a, v in sorted(shifted.items())]
        yield finding("DRAWING_MATCH", "Advisory",
                      f"{len(rows)} structure{'s are' if len(rows) > 1 else ' is'} drawn up to 10 m away from the Schedule B chainage",
                      "Schedule B / drawing: " + "; ".join(f"{p.type} {ch(p.at)} / {ch(x.at)}" for p, _, x in rows) + ".",
                      "Use the same chainage in the schedule and on the drawings.",
                      [e for p, pdf, x in rows[:4] for e in (p.evidence, ev_label(pdf, x))])


@check
def drawings_vs_curve_report(project: Project):
    """Curve boxes on the drawing must match the Curve Report."""
    pdf = project.pdf("plan_profile") or project.pdf("furniture_drawing")
    arcs = [c for c in curves(project.book("curve_report")) if c.radius]
    boxes = [x for x in pdf.labels if x.kind == "curve" and x.data["radius"]] if pdf else []
    if not arcs or not boxes:
        return
    label, tilt = doc_label(pdf.name), []
    for x in boxes:
        c = next((c for c in arcs if c.start - 5 <= x.at <= c.end + 5), None) or \
            next((c for c in arcs if abs((c.start + c.end) / 2 - x.at) < 40), None)
        if not c:
            continue
        for name, what, drawn, listed, unit in (("radius", "radius", x.data["radius"], c.radius, "m"),
                                                ("design speed", "speed", x.data["speed"], c.speed, "km/h")):
            if drawn and listed and abs(drawn - listed) > 1:
                yield finding("CURVE_MATCH", "Major", f"Curve at Ch. {ch(x.at)}: {name} differs between the drawing and the Curve Report",
                              f"{label}: {num(drawn)} {unit}. Curve Report: {num(listed)} {unit}.",
                              "Confirm the design value and correct the other document.", [ev_label(pdf, x), c.evidence(what)],
                              [(label, f"{num(drawn)} {unit}"), ("Curve Report", f"{num(listed)} {unit}")])
        if x.data["tilt"] and c.tilt and abs(x.data["tilt"] - c.tilt) > 0.05:
            tilt.append((x, c))
    if tilt:
        x, c = min(tilt, key=lambda t: t[1].radius)
        need = ""
        if c.speed:
            pull = c.speed ** 2 / (127 * c.radius)
            need = (f" On the sharpest of them (radius {num(c.radius)} m, {num(c.speed)} km/h) the side friction needed is "
                    f"{pull - c.tilt / 100:.2f} at {num(c.tilt)}% and {pull - x.data['tilt'] / 100:.2f} at {num(x.data['tilt'])}%.")
        yield finding("CURVE_MATCH", "Major",
                      f"Superelevation differs on {len(tilt)} curve{'s' if len(tilt) > 1 else ''} between the drawing and the Curve Report",
                      f"{label} / Curve Report: " + "; ".join(
                          f"{ch(x.at)} (radius {num(c.radius)} m) {num(x.data['tilt'])}% / {num(c.tilt)}%" for x, c in tilt) + "." + need,
                      "Confirm the superelevation of each curve, then correct the drawing or the Curve Report.",
                      [e for x, c in tilt[:4] for e in (ev_label(pdf, x), c.evidence("tilt"))],
                      [(label, ", ".join(sorted({f"{num(x.data['tilt'])}%" for x, _ in tilt}))),
                       ("Curve Report", ", ".join(sorted({f"{num(c.tilt)}%" for _, c in tilt})))])


@check
def ground_levels_on_profile(project: Project):
    """Ground level and finished road level under the profile must be different rows."""
    pdf = project.pdf("plan_profile")
    bad = []
    for sheet in pdf.levels if pdf else []:
        road = [r for r in sheet["rows"] if "FRL" in r["name"]]
        for ground in (r for r in sheet["rows"] if r["name"].startswith("EGL")):
            for r in road:
                both = [(r["values"][k], v) for k, v in ground["values"].items() if k in r["values"]]
                same = sum(abs(a - b) < 0.0015 for a, b in both)
                if len(both) >= 10 and same >= 0.9 * len(both):
                    bad.append((sheet["page"], ground, r, same, len(both)))
                    break
    if not bad:
        return
    pages = sorted({b[0] for b in bad})
    _, ground, road, _, _ = bad[0]
    first = min(set(ground["values"]) & set(road["values"]))
    proof = {(p, r["name"]): r for p, g, r0, _, _ in bad for r in (g, r0)}
    yield finding("DRAWING_LEVELS", "Major",
                  f"Ground level is printed the same as the finished road level on {len(pages)} profile sheet{'s' if len(pages) > 1 else ''}",
                  "; ".join(f"page {p}: '{g['name']}' equals '{r['name']}' at {s} of {n} points" for p, g, r, s, n in bad)
                  + ". The ground rows look like a copy of the road levels, so filling and cutting cannot be checked on these sheets.",
                  "Put the surveyed ground levels in these rows and recheck the earthwork of this length.",
                  [Evidence(pdf.name, f"page {p}, row '{name}'", f"{len(r['values'])} levels, first {r['values'][min(r['values'])]:.3f}",
                            page=p, bbox=r["box"]) for (p, name), r in list(proof.items())[:6]],
                  [(road["name"], f"{road['values'][first]:.3f}"), (ground["name"], f"{ground['values'][first]:.3f}")])
