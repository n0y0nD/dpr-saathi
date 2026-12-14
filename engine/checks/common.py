"""Helpers shared by the checks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from ..extract.classify import LABELS, classify
from ..extract.pdf import chainages, number
from ..model import Evidence, Finding, Row, Sheet, Table, Workbook

RULES = json.loads((Path(__file__).parents[2] / "rules" / "rules.json").read_text("utf8"))
CHECKS = []


def check(fn):
    """Register a check: a function Project -> iterable of Finding."""
    CHECKS.append(fn)
    return fn


def finding(code, severity, title, detail, action, evidence, compare=(), reference=None) -> Finding:
    return Finding(code, severity, title, detail, action, evidence,
                   reference=RULES["references"].get(reference or code, ""),
                   compare=[[str(a), str(b)] for a, b in compare])


def ch(metres: float) -> str:
    metres = int(round(metres))
    return f"{metres // 1000}+{metres % 1000:03d}"


def num(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def short_title(table: Table) -> str:
    title = re.sub(r"\s*\(clause.*", "", table.title, flags=re.I).split(": ")[0].rstrip(": ")
    if len(title) > 80:
        title = title[:80].rsplit(" ", 1)[0] + "..."
    return title or "table without a title"


def ev_row(table: Table, row: Row, value: str | None = None) -> Evidence:
    sr = row.cells[0].rstrip(".")
    label = f"row {sr}" if sr.isdigit() else f"'{sr}' row"
    return Evidence(table.doc, f"page {row.page}, {short_title(table)}, {label}",
                    value or " | ".join(row.cells)[:220], page=row.page, bbox=row.bbox)


def ev_text(pdf, page: int, value: str, where: str = "") -> Evidence:
    """Evidence for a phrase in running text; the box is located on the page."""
    bbox = None
    with pymupdf.open(pdf.path) as doc:
        hits = doc[page - 1].search_for(value)
        if hits:
            bbox = [round(v, 1) for v in hits[0]]
    return Evidence(pdf.name, f"page {page}" + (f", {where}" if where else ""), value, page=page, bbox=bbox)


def doc_label(name: str) -> str:
    return LABELS[classify(name)]


def locate(pdf, page: int, *words: str) -> list[float] | None:
    """Box of the first text line on the page that contains all the given words."""
    with pymupdf.open(pdf.path) as doc:
        found = doc[page - 1].get_text("words")
    for w in found:
        if w[4].strip("().,:") != words[0]:
            continue
        mid = (w[1] + w[3]) / 2
        line = [x for x in found if abs((x[1] + x[3]) / 2 - mid) < 7]
        texts = [x[4].strip("().,:") for x in line]
        if all(t in texts for t in words):
            return [round(v, 1) for v in (min(x[0] for x in line), min(x[1] for x in line),
                                          max(x[2] for x in line), max(x[3] for x in line))]
    return None


def ev_cell(book: Workbook, sheet: str, row: int, col: str, value) -> Evidence:
    return Evidence(book.name, f"sheet '{sheet.strip()}', cell {col}{row}", str(value), sheet=sheet, cell=f"{col}{row}")


def is_total(row: Row) -> bool:
    return bool(re.match(r"(sub\s*)?total", row.cells[0], re.I))


@dataclass
class Stretch:
    """One row of a From-To table."""
    row: Row
    start: int
    end: int
    lhs: float | None = None
    rhs: float | None = None
    width: float | None = None
    total: float | None = None
    length: float | None = None
    side: str = ""

    @property
    def span(self) -> int:
        return self.end - self.start


def stretches(table: Table) -> list[Stretch]:
    """Read From-To rows. Column order is taken from the header words."""
    h = table.header
    two_sided = "lhs" in h and "rhs" in h and "category" not in h and "road on" not in h
    out = []
    for row in table.rows:
        cells = row.cells[1:] if row.cells[0].rstrip(".").isdigit() else row.cells
        if len(cells) < 3 or len(chainages(cells[0])) != 1 or len(chainages(cells[1])) != 1:
            continue
        s = Stretch(row, chainages(cells[0])[0], chainages(cells[1])[0])
        rest = cells[2:]
        if len(rest) > 2 and chainages(rest[0]) and chainages(rest[1]):
            continue    # existing + design chainage pairs are handled elsewhere
        if two_sided:
            vals = [None if c == "-" else number(c) for c in rest[:2]]
            if len(vals) == 2 and all(v is not None or c == "-" for v, c in zip(vals, rest)):
                s.lhs, s.rhs = vals
                tail = rest[2:]
                if "width" in h and tail:
                    s.width = number(tail[0])
                    tail = tail[1:]
                if "total" in h and tail:
                    s.total = number(tail[0])
            elif vals and vals[0] is not None and len(rest) == 2:
                s.total = number(rest[1])       # single printed length: side not stated
                s.length = vals[0]
            elif vals and vals[0] is not None:
                s.length = vals[0]
        elif "top width" in h:
            s.width, s.length = number(rest[0]), number(rest[1]) if len(rest) > 1 else None
        else:
            idx = next((i for i, c in enumerate(rest[:2]) if number(c) is not None), None)
            if idx is not None and "length" in h:
                s.length = number(rest[idx])
                if "(km)" in h and "." in rest[idx] and s.length < 100:
                    s.length = round(s.length * 1000, 1)
            s.side = next((c for c in rest if c in ("LHS", "RHS", "BHS")), "")
        out.append(s)
    return out


def sheet(book: Workbook | None, name: str) -> Sheet | None:
    """Visible sheet by name, ignoring punctuation and case."""
    if not book:
        return None
    key = re.sub(r"\W", "", name).lower()
    return next((s for n, s in book.sheets.items()
                 if s.visible and re.sub(r"\W", "", n).lower() == key), None)


def chainage_column(cells: list) -> int | None:
    """Column headed 'Design Chainage', otherwise the first one headed 'Chainage'."""
    heads = [(c, str(v).lower()) for c, v in enumerate(cells[:14]) if isinstance(v, str) and "chainage" in v.lower()]
    return next((c for c, v in heads if "design" in v), heads[0][0] if heads else None)


def col_letter(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out
