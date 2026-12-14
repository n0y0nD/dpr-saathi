"""Shared data types. Every value the engine uses carries its source location."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

SEVERITIES = ("Critical", "Major", "Minor", "Advisory")


@dataclass
class Evidence:
    doc: str            # file name
    where: str          # "page 48, table 'D. Pedestrian Guard Rail', row 1"
    value: str          # value exactly as read from the source
    page: int | None = None       # 1-based PDF page
    sheet: str | None = None      # worksheet name
    cell: str | None = None       # worksheet cell
    bbox: list[float] | None = None   # row position on the PDF page


@dataclass
class Finding:
    check: str          # rule id, e.g. "ROW_TOTAL"
    severity: str
    title: str
    detail: str
    action: str
    evidence: list[Evidence]
    reference: str = ""     # requirement relied upon
    compare: list[list[str]] = field(default_factory=list)  # [source, value] pairs shown side by side
    id: str = ""
    status: str = "Pending officer review"
    remark: str = ""
    ai_note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Row:
    cells: list[str]        # non-empty cells, left to right
    page: int
    bbox: list[float]


@dataclass
class Table:
    doc: str
    title: str
    header: str             # header text, lower case
    rows: list[Row] = field(default_factory=list)

    @property
    def pages(self) -> list[int]:
        return sorted({r.page for r in self.rows})


@dataclass
class Label:
    """A box on a drawing that names a structure or a curve."""
    kind: str               # "structure" or "curve"
    source: str             # "plan" or "profile"
    at: float               # chainage in metres
    page: int
    bbox: list[float]
    text: str
    data: dict = field(default_factory=dict)


@dataclass
class PdfDoc:
    name: str
    kind: str               # schedule_a, schedule_b, main_report, ...
    path: str
    pages: list[str]        # text per page
    tables: list[Table] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    levels: list[dict] = field(default_factory=list)     # level rows under the profile, per page
    scanned: list[int] = field(default_factory=list)     # pages read with OCR
    unread: list[int] = field(default_factory=list)      # image pages that could not be read


@dataclass
class Sheet:
    name: str
    visible: bool
    rows: list[list]        # cached values; row i is worksheet row i + 1


@dataclass
class Workbook:
    name: str
    kind: str
    path: str
    sheets: dict[str, Sheet] = field(default_factory=dict)


@dataclass
class Project:
    pdfs: list[PdfDoc] = field(default_factory=list)
    books: list[Workbook] = field(default_factory=list)

    def pdf(self, kind: str) -> PdfDoc | None:
        return next((d for d in self.pdfs if d.kind == kind), None)

    def book(self, kind: str = "cost_estimate") -> Workbook | None:
        return next((b for b in self.books if b.kind == kind), None)
