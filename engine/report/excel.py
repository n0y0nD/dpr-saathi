"""Write the observation register as an Excel file."""
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..model import SEVERITIES

COLOURS = {"Critical": "F4C7C3", "Major": "FCE0B8", "Minor": "FFF4C2", "Advisory": "DCE9F5"}
COLUMNS = [("No.", 10), ("Severity", 11), ("Observation", 44), ("Details", 60), ("Document 1", 26), ("Location 1", 32),
           ("Value 1", 34), ("Document 2", 26), ("Location 2", 32), ("Value 2", 34), ("More evidence", 40),
           ("Requirement relied on", 36), ("Suggested compliance action", 44), ("Rule", 20),
           ("Officer decision", 22), ("Officer remark", 34)]


def write_excel(findings: list[dict], path: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Observations"
    ws.append(["Machine-generated observations for officer review. Not a final decision."])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append([c for c, _ in COLUMNS])
    for f in findings:
        ev = f["evidence"]
        cells = [f["id"], f["severity"], f["title"], f["detail"]]
        for i in range(2):
            cells += [ev[i]["doc"], ev[i]["where"], ev[i]["value"]] if i < len(ev) else ["", "", ""]
        cells += ["\n".join(f"{e['doc']}, {e['where']}: {e['value']}" for e in ev[2:]),
                  f["reference"], f["action"], f["check"], f["status"], f["remark"]]
        # a leading '=' in extracted text must stay text
        ws.append([("'" + c) if isinstance(c, str) and c[:1] in "=+@" else c for c in cells])
        ws.cell(ws.max_row, 2).fill = PatternFill("solid", fgColor=COLOURS[f["severity"]])
    for i, (_, width) in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
        ws.cell(2, i).font = Font(bold=True, color="FFFFFF")
        ws.cell(2, i).fill = PatternFill("solid", fgColor="1F4E46")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "D3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(COLUMNS))}{ws.max_row}"
    s = wb.create_sheet("Summary", 0)
    s.append(["DPR Saathi review summary"])
    s["A1"].font = Font(bold=True, size=14)
    s.append([])
    s.append(["Severity", "Observations", "Accepted", "Rejected", "Pending"])
    for level in SEVERITIES:
        group = [f for f in findings if f["severity"] == level]
        done = [sum(f["status"].startswith(k) for f in group) for k in ("Accepted", "Rejected", "Pending")]
        s.append([level, len(group), *done])
    s.append(["Total"] + [sum(s.cell(r, c).value for r in range(4, 8)) for c in range(2, 6)])
    for c in "ABCDE":
        s.column_dimensions[c].width = 18
        s[f"{c}3"].font = Font(bold=True)
    wb.save(path)
