"""Read structure boxes and curve boxes from plan-and-profile and road furniture drawings.

The sheets are vector drawings, so their labels are text with a position and a writing
direction. Boxes follow the road and are tilted, therefore every label is first turned
into its own frame: u runs along the writing, v runs down the lines.
"""
import re

import pymupdf

from ..model import Label

AT = re.compile(r"(\d{2,3})\s*\+\s*(\d{3}(?:\.\d+)?)")
SPAN = re.compile(r"(\d+)\s*[xX*]\s*(\d+(?:\.\d+)?)")
NAMES = [("Canal Syphon", r"canal\s+sh?yphon"), ("Major Bridge", r"\bMJB\b|major bridge"), ("Minor Bridge", r"\bMNB\b|minor bridge"),
         ("LVUP", r"\bL(VU|UV)P\b"), ("SVUP", r"\bSVUP\b"), ("PUP", r"\bPUP\b"), ("VUP", r"\bVUP\b"), ("FOB", r"\bFOB\b"),
         ("Flyover", r"flyover"), ("Pipe Culvert", r"\bHPC\b|\bP\.\s*C\b|pipe culvert"), ("Box Culvert", r"\bB\.\s*C\b|\bRCC BOX\b|box culv")]


def name_of(text: str) -> str:
    return next((n for n, p in NAMES if re.search(p, text, re.I)), "")


class _Line:
    def __init__(self, text, box, way):
        self.text, self.box = text, box
        dx, dy = way
        corners = [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
        self.u = min(x * dx + y * dy for x, y in corners)
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        self.mid = cx * dx + cy * dy
        self.v = cy * dx - cx * dy
        self.way = way

    def metres(self):
        m = AT.search(self.text)
        return int(m[1]) * 1000 + float(m[2]) if m else None


def _lines(page) -> list[_Line]:
    out = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            text = re.sub(r"\s+", " ", "".join(s["text"] for s in line["spans"])).strip()
            if text:
                out.append(_Line(text, line["bbox"], line["dir"]))
    return out


def _near(a: _Line, lines, height):
    """Lines written in the same direction, close enough to belong to the same box."""
    out = []
    for b in lines:
        if a.way[0] * b.way[0] + a.way[1] * b.way[1] > 0.99:
            dx, dy = a.way
            cx, cy = (b.box[0] + b.box[2]) / 2, (b.box[1] + b.box[3]) / 2
            mid, v = cx * dx + cy * dy, cy * dx - cx * dy      # measured in the frame of a
            if -4 < v - a.v < height and abs(mid - a.mid) < 190:
                out.append((v - a.v, mid, b))
    return sorted(out, key=lambda x: (x[0], x[1]))


def _box(lines) -> list[float]:
    return [round(f(x.box[i] for x in lines), 1) for i, f in enumerate((min, min, max, max))]


def _parts(text):
    return [(int(a), float(b)) for a, b in SPAN.findall(text)]


def read_drawing(doc):
    """Text per page, boxes and level rows of a drawing set."""
    sheets = [_lines(page) for page in doc]
    return ["\n".join(x.text for x in s) for s in sheets], read_labels(doc, sheets), read_levels(doc, sheets)


def read_labels(doc, sheets) -> list[Label]:
    out, seen = [], set()

    def add(kind, source, page, at, box, text, **data):
        key = (kind, source, round(at), data.get("type"), str(data.get("parts")))
        if key not in seen:         # sheets overlap, so a box can appear on two of them
            seen.add(key)
            out.append(Label(kind, source, at, page, _shown(doc[page - 1], box), text, data))

    for number, lines in enumerate(sheets, 1):
        for a in lines:
            if m := re.match(r"TYPE\s*:\s*(.+)", a.text):           # box on the profile
                below = [x for x in _near(a, lines, 34) if abs(x[2].u - a.u) < 6]
                where = next((x[2] for x in below if x[2].text.startswith("CHAINAGE") and x[2].metres()), None)
                span = next((x[2] for x in below if x[2].text.startswith("SPAN")), None)
                if where:
                    used = [a, where] + ([span] if span else [])
                    add("structure", "profile", number, where.metres(), _box(used), " | ".join(x.text for x in used),
                        type=name_of(m[1]), parts=_parts(span.text) if span else [])
            elif a.text == "STRUCTURE DETAIL":                        # box on the plan
                near = _near(a, lines, 60)
                # the heading nearest to this title, because boxes can stand side by side
                head = min((x for x in near if x[2].text == "PROPOSED" and abs(x[0]) < 4 and x[1] > a.mid),
                           key=lambda x: x[1], default=None)
                existing = min((x for x in near if x[2].text == "EXISTING" and abs(x[0]) < 4 and x[1] > a.mid),
                               key=lambda x: x[1], default=None)
                if not head:
                    continue
                pitch = min((x for x in near if x[2].text == "CHAINAGE" and x[0] > 4),
                            key=lambda x: abs(x[1] - a.mid), default=(None,))[0]
                if not pitch:
                    continue

                def cell(row):
                    return min((x for x in near if abs(x[0] - row * pitch) < pitch * .45 and abs(x[1] - head[1]) < 22
                                and x[2].text not in ("PROPOSED", "EXISTING")),
                               key=lambda x: abs(x[1] - head[1]), default=(0, 0, None))[2]

                where, span = cell(1), cell(4)
                kind = cell(2) or next((x[2] for x in near if abs(x[0] - 2 * pitch) < pitch * .45 and existing
                                        and existing[1] - 4 < x[1] < head[1] + 22 and name_of(x[2].text)), None)
                if where and where.metres() and not set(where.text) <= set("- "):
                    used = [a, head[2], where] + [x for x in (kind, span) if x]
                    add("structure", "plan", number, where.metres(), _box(used),
                        " | ".join(x.text for x in used[2:]), type=name_of(kind.text) if kind else "",
                        parts=_parts(span.text) if span else [])
            elif a.text.startswith("HIP CH") and a.metres():           # curve box
                near = [x for x in _near(a, lines, 48) if abs(x[1] - a.mid) < 60]
                text = " | ".join(x[2].text for x in near)

                def value(pattern):
                    m = re.search(pattern, text)
                    return float(m[1]) if m else None

                add("curve", "plan", number, a.metres(), _box([x[2] for x in near]), text,
                    radius=value(r"\bR = ([\d.]+)"), speed=value(r"\(V\) = (\d+) km"), tilt=value(r"e\(%\) ?= ?([\d.]+)"),
                    spiral=value(r"Ls1 = ([\d.]+)"))
    # a box cut by the sheet edge repeats on the next sheet with its span: keep the full one
    full = {(x.source, round(x.at)) for x in out if x.kind == "structure" and x.data["parts"]}
    return [x for x in out if x.kind == "curve" or x.data["parts"] or (x.source, round(x.at)) not in full]


def read_levels(doc, sheets) -> list[dict]:
    """The rows of levels below the profile: {page, rows: [{name, box, values: {position: level}}]}."""
    out = []
    for number, (page, lines) in enumerate(zip(doc, sheets), 1):
        rows = []
        for a in lines:
            if not re.match(r"(PRO\.? ?FRL|EGL AT 15 M|ERL/EGL$)", a.text):
                continue
            near = [b for b in lines if b is not a and abs(b.mid - a.mid) < 40 and -2 < b.v - a.v < 12
                    and re.match(r"(LHS|RHS|FROM CL)", b.text)]
            name = " ".join([a.text] + [b.text for b in near[:1]])
            middle = a.v + (near[0].v - a.v) / 2 if near else a.v
            along = [b for b in lines if re.fullmatch(r"\d{2,4}\.\d{3}", b.text) and abs(_mid_v(b, a.way) - middle) < 9]
            if len(along) > 10:
                rows.append({"name": name, "box": _shown(page, _box([a] + near + along)),
                             "values": {round(_mid_u(b, a.way)): float(b.text) for b in along}})
        if rows:
            out.append({"page": number, "rows": rows})
    return out


def _mid_u(line, way):
    return (line.box[0] + line.box[2]) / 2 * way[0] + (line.box[1] + line.box[3]) / 2 * way[1]


def _mid_v(line, way):
    return (line.box[1] + line.box[3]) / 2 * way[0] - (line.box[0] + line.box[2]) / 2 * way[1]


def _shown(page, box) -> list[float]:
    """Sheets are often stored sideways: turn a box to the way the page is displayed."""
    return [round(v, 1) for v in (pymupdf.Rect(box) * page.rotation_matrix).normalize()]
