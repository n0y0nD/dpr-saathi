"""Read cached values from a cost-estimate workbook, sheet by sheet."""
import os

import openpyxl

from ..model import Sheet, Workbook


def read_xlsx(path: str) -> Workbook:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=False)
    out = Workbook(os.path.basename(path), "cost_estimate", path)
    for ws in wb:
        visible = ws.sheet_state == "visible"
        # hidden sheets are superseded working sheets; keep the name only
        rows = [list(r) for r in ws.iter_rows(max_col=40, values_only=True)] if visible else []
        out.sheets[ws.title] = Sheet(ws.title, visible, rows)
    return out
