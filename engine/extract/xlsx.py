"""Read cached values from a workbook, sheet by sheet."""
import os

import openpyxl

from ..model import Sheet, Workbook
from .classify import classify


def read_xlsx(path: str) -> Workbook:
    name = os.path.basename(path)
    kind = "curve_report" if classify(name) == "curve_report" else "cost_estimate"
    out = Workbook(name, kind, path)
    if kind == "curve_report":
        return _read_light(out)
    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    for ws in wb:
        visible = ws.sheet_state == "visible"
        # hidden sheets are superseded working sheets; keep the name only
        rows = [list(r) for r in ws.iter_rows(max_col=40, values_only=True)] if visible else []
        out.sheets[ws.title] = Sheet(ws.title, visible, rows)
    return out


def _read_light(out: Workbook) -> Workbook:
    """Curve reports carry very large hidden sheets, so only the visible rows are read."""
    wb = openpyxl.load_workbook(out.path, data_only=True, read_only=True)
    for ws in wb.worksheets:
        visible, rows, empty = ws.sheet_state == "visible", [], 0
        for r in ws.iter_rows(max_col=40, values_only=True) if visible else []:
            empty = empty + 1 if all(v is None for v in r) else 0
            if empty > 50:
                break
            rows.append(list(r))
        out.sheets[ws.title] = Sheet(ws.title, visible, rows)
    wb.close()
    return out
