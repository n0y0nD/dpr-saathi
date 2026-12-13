"""Read text and ruled tables from a PDF, keeping page number and row position."""
import os
import re

import pymupdf

from ..model import PdfDoc, Row, Table
from .classify import classify

CHAINAGE = re.compile(r"\b(\d{1,3})\s*\+\s*(\d{3})\b")
NUMBER = re.compile(r"^-?[\d,]+(\.\d+)?$")
TITLE_HINT = re.compile(
    r"^(table\s+\d|[A-Z]\.\s|\(?[ivx]+\)\s|\([a-z]\)\s|\d+(\.\d+)+\s|for median|minor bridge|major bridge|canal syphon|details of)",
    re.I,
)


def clean(cell) -> str:
    return re.sub(r"\s+", " ", cell or "").strip()


def chainages(text: str) -> list[int]:
    return [int(a) * 1000 + int(b) for a, b in CHAINAGE.findall(text or "")]


def number(text) -> float | None:
    text = clean(str(text)).replace(",", "")
    return float(text) if NUMBER.match(text) else None


def _split(cells: list[str]) -> list[str]:
    """Undo merged cells such as '1 116+670 117+240' or '116+670 117+240'."""
    out = []
    for c in cells:
        if CHAINAGE.search(c) and len(c.split()) > 1 and re.fullmatch(r"[\d+\s.]+", c):
            out += c.split()
        else:
            out.append(c)
    return out


def _is_data(cells: list[str]) -> bool:
    if not cells:
        return False
    first = cells[0].rstrip(".")
    return (first.isdigit() and len(cells) > 1) or bool(chainages(cells[0])) or (
        len(cells) > 2 and bool(re.fullmatch(r"\(?([A-Z]|[ivx]+)\)?", first)) and bool(re.search(r"[\d,]{6,}$", cells[-1])))


def _is_total(cells: list[str]) -> bool:
    return bool(cells) and bool(re.match(r"(sub\s*)?total", cells[0], re.I)) and any(
        number(c) is not None for c in cells[1:])


def _title_above(lines, top: float, floor: float) -> str:
    """Nearest heading-like line between the previous table and this one."""
    near = [(y, t) for y, t in lines if floor < y <= top + 3]
    for _, text in reversed(near):
        if TITLE_HINT.match(text):
            return text[:140]
    return near[-1][1][:140] if near else ""


def read_pdf(path: str) -> PdfDoc:
    doc = pymupdf.open(path)
    pages = [p.get_text() for p in doc]
    name = os.path.basename(path)
    kind = classify(name, pages[0] if pages else "")
    out = PdfDoc(name=name, kind=kind, path=path, pages=pages)
    if kind in ("tcs_drawings", "traffic_report"):      # only their text is used by the checks
        return out
    # running header lines repeat on most pages and are never table titles
    seen: dict[str, int] = {}
    for text in pages:
        for line in {clean(x) for x in text.splitlines()}:
            seen[line] = seen.get(line, 0) + 1
    running = {t for t, n in seen.items() if n > max(2, len(pages) * 0.4)}

    for pno, page in enumerate(doc, 1):
        if not re.search(r"\d", pages[pno - 1]):
            continue
        lines = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = clean("".join(s["text"] for s in line["spans"]))
                if text and text not in running and not text.isdigit():
                    lines.append((line["bbox"][3], text))
        lines.sort()
        floor = 0.0
        for found in page.find_tables().tables:
            grid = found.extract()
            header, rows, started = [], [], False
            for raw, pos in zip(grid, found.rows):
                cells = _split([clean(c) for c in raw if clean(c)])
                if _is_data(cells) or _is_total(cells):
                    started = True
                if not started:
                    header += cells
                elif cells:
                    rows.append(Row(cells, pno, [round(v, 1) for v in pos.bbox]))
            title = _title_above(lines, found.bbox[1], floor)
            floor = found.bbox[3]
            if rows:
                out.tables.append(Table(name, title, " ".join(header).lower(), rows))
    out.tables = _join_continued(out.tables)
    return out


def _join_continued(tables: list[Table]) -> list[Table]:
    """Merge a table that runs over a page break with its first part."""
    merged: list[Table] = []
    for t in tables:
        if merged:
            prev = merged[-1]
            first = t.rows[0].cells[0].rstrip(".")
            last = next((r.cells[0].rstrip(".") for r in reversed(prev.rows)
                         if r.cells[0].rstrip(".").isdigit()), None)
            follows = first.isdigit() and last is not None and int(first) == int(last) + 1
            total_only = bool(re.match(r"(sub\s*)?total", t.rows[0].cells[0], re.I))
            same_head = bool(t.header) and t.header == prev.header and not first.isdigit()
            if t.rows[0].page == prev.rows[-1].page + 1 and (follows or total_only or same_head):
                prev.rows += t.rows
                continue
        merged.append(t)
    return merged
