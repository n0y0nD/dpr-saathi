"""A small invented project. It shares no data with any real DPR."""
import copy
from pathlib import Path

import openpyxl
import pymupdf

CLEAN = {
    # start, end, code, description
    "tcs": [[10000, 12000, "TCS-1", "Four-Lane Carriageway"], [12000, 13000, "TCS-2", "Four-Lane with Service Road on Both Sides"],
            [13000, 15000, "TCS-1", "Four-Lane Carriageway"], [15000, 15500, "TCS-3", "Four-Lane with Service Road on one side"],
            [15500, 20000, "TCS-1", "Four-Lane Carriageway"], [20000, 21000, "TCS-2", "Four-Lane with Service Road on Both Sides"],
            [21000, 30000, "TCS-1", "Four-Lane Carriageway"], [30000, 31000, "TCS-2", "Four-Lane with Service Road on Both Sides"],
            [31000, 40000, "TCS-1", "Four-Lane Carriageway"], [40000, 45000, "TCS-2", "Four-Lane with Service Road on Both Sides"]],
    "tcs_other": None,      # separate TCS schedule; None = same as "tcs"
    # start, end, lhs, rhs, width, total, code
    "service": [[12000, 13000, 1000, 1000, "7.50", 2000, "TCS-2"], [15000, 15500, 500, None, "5.50", 500, "TCS-3"],
                [20000, 21000, 1000, 1000, "7.50", 2000, "TCS-2"]],
    "service_total": 4500,
    # start, end, length, side
    "walls": [[11000, 11100, 100, "LHS"], [11050, 11200, 150, "RHS"], [16000, 16300, 300, "LHS"]],
    "walls_total": 550,
    "minor": [[14000, 2, 6.0], [22000, 3, 10.0], [33000, 1, 20.0]],
    "minor_estimate": None,
    "minor_skew": 0,
    "minor_stated": 3,
    "bc": {"schedule": 40, "report": 40, "pavement": 40},
    "manual": "Four Laning of Highways (IRC:SP:84-2019)",
    "growth": "traffic of Gujarat",
    "existing_stated": 2,
    "abstract": [[100.0, "Cum", 50.0], [200.0, "Sqm", 10.0]],
    "abstract_total": 7000.0,
    "measured_unit": "Cum",
    "formula": "ok",
    "recap_total": 7000.0,
    "report_total": 7000,
    "stones": [35, 35],
}


def ch(m):
    return f"{m // 1000}+{m % 1000:03d}"


class Page:
    def __init__(self, doc):
        self.p = doc.new_page(width=720, height=900)
        self.y = 60

    def text(self, line):
        self.p.insert_text((40, self.y), line, fontsize=9)
        self.y += 18

    def table(self, rows, widths):
        self.y += 4
        for row in rows:
            x = 40
            for cell, w in zip(row, widths):
                self.p.draw_rect(pymupdf.Rect(x, self.y, x + w, self.y + 18), color=(0, 0, 0), width=0.7)
                self.p.insert_text((x + 3, self.y + 12), str(cell), fontsize=7.5)
                x += w
            self.y += 18
        self.y += 24


def write_pdf(path, build):
    doc = pymupdf.open()
    build(doc)
    doc.save(path)
    doc.close()


def build(folder: Path, changes: dict | None = None) -> Path:
    s = copy.deepcopy(CLEAN)
    s.update(changes or {})
    dash = lambda v: "-" if v is None else v

    def tcs_table(p, rows):
        p.text("2.10 Typical Cross Section")
        p.table([["Sr. No.", "From", "To", "Length (m)", "TCS No.", "Description"]]
                + [[i, ch(a), ch(b), b - a, code, d] for i, (a, b, code, d) in enumerate(rows, 1)], [45, 70, 70, 70, 70, 280])

    def schedule_b(doc):
        p = Page(doc)
        p.text("Schedule B: four-laning of a sample road")
        p.text("2.8 Service roads")
        p.table([["Sr. No.", "From", "To", "LHS length (m)", "RHS length (m)", "Width (m)", "Total (m)", "Remarks"]]
                + [[i, ch(a), ch(b), dash(l), dash(r), w, t, c] for i, (a, b, l, r, w, t, c) in enumerate(s["service"], 1)]
                + [["Total Length (m)", "", "", "", "", "", s["service_total"], ""]], [75, 60, 60, 80, 80, 60, 60, 60])
        tcs_table(p, s["tcs"])
        p.text("5.3.1 Main carriageway")
        p.text("flexible pavement")
        p.text(f"BC {s['bc']['schedule']}")
        p.text("DBM 50")
        p.text("5.3.2 Other")
        p = Page(doc)
        p.text("B. Minor Bridge")
        p.table([["Sr. No.", "Design chainage", "Span arrangement", "Width"]]
                + [[i, ch(a), f"{n} x {sp}", "20.6"] for i, (a, n, sp) in enumerate(s["minor"], 1)], [50, 90, 110, 60])
        p.text("A summary of Culverts, Bridges and Structures:")
        p.table([["Sr. No.", "Name of structure", "Total numbers", "Remarks"], [1, "Minor Bridge", f"{s['minor_stated']:02d}", "-"],
                 [2, "Flyover", "-", "-"]], [50, 130, 90, 60])
        p.text("A. Toe wall")
        p.table([["Sr. No.", "From", "To", "Length (m)", "Side", "Total length (m)", "Height (m)"]]
                + [[i, ch(a), ch(b), l, side, l, "1.5"] for i, (a, b, l, side) in enumerate(s["walls"], 1)]
                + [["Total", "", "", "", "", s["walls_total"], ""]], [60, 60, 60, 70, 50, 90, 70])

    def tcs_schedule(doc):
        tcs_table(Page(doc), s["tcs_other"] or s["tcs"])

    def report(doc):
        p = Page(doc)
        p.text("Main Report of a sample road in Gujarat")
        for _ in range(14):
            doc.new_page()
        p = Page(doc)
        p.text(f"Growth was estimated from the {s['growth']} for ten years.")
        p.text("Table 1 Proposed Pavement Composition for MCW")
        p.text(f"BC {s['bc']['report']} mm")
        p.text("DBM 50 mm")
        p.text("Table 2 Summary of the Project Cost")
        p.table([["Sr. No.", "Description", "Amount (Rs.)"], [1, "Sub Estimate No. 1 : Road Work", f"Rs. {s['report_total']:,}"],
                 [2, "Sub Estimate No. 2 : Other Work", "Rs. 9,000"]], [50, 260, 120])

    def pavement(doc):
        p = Page(doc)
        p.text("Flexible Crust Composition for Main Carriageway")
        p.text(f"1. 10.00% 30 {s['bc']['pavement']} 50 250 200")

    def schedule_a(doc):
        p = Page(doc)
        p.text("The Site includes the following Minor Bridges:")
        p.table([["Sr. No.", "Chainage", "Type"], [1, "14+100", "Box"], [2, "22+300", "Box"]], [50, 90, 90])
        p.text(f"No. of Minor Bridges {s['existing_stated']}")

    def schedule_c(doc):
        p = Page(doc)
        p.text("3.2 Road furniture")
        p.table([["Sr. No.", "Item", "Number", "Remarks"], [1, "Kilometre Stones", s["stones"][0], "Both sides"],
                 [2, "Roadway arrows", 40, "-"]], [50, 160, 80, 100])

    def schedule_d(doc):
        p = Page(doc)
        p.text(f"The Manual of Specifications and Standards for {s['manual']} shall apply.")
        p.text("Annexure: IRC:SP:84-2019")

    for name, fn in (("Schedule A", schedule_a), ("Schedule B", schedule_b), ("Schedule C", schedule_c), ("Schedule D", schedule_d),
                     ("TCS Schedule", tcs_schedule), ("Main Report", report), ("Pavement Design Report", pavement)):
        write_pdf(folder / f"{name}.pdf", fn)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Abs-Road"
    ws.append(["Sr. No.", "Quantity", "Unit.", "Reference", "Description of items", "Rate", "Per", "Amount"])
    for i, (q, u, rate) in enumerate(s["abstract"], 1):
        ws.append([i, q, u, "1.1", f"Item {i}", rate, u, s.get("amounts", {}).get(i, q * rate)])
    ws.append([None, None, None, None, "Total Rs.", None, None, s["abstract_total"]])
    ws.append([s["formula"]])
    ms = wb.create_sheet("Mes-Road")
    ms.append(["Say", 100.0, s["measured_unit"]])
    br = wb.create_sheet("Bridge")
    br.append(["Sl. No.", "Chainage", "Structure", "Skew", "No.", "x", "Span", "Proposal", "Deck width", "Slab Area"])
    for i, (a, n, sp) in enumerate(s["minor_estimate"] or s["minor"], 1):
        br.append([i, a, "Minor Bridge", s["minor_skew"], n, "x", sp, "New", 20.0, n * sp * 20.0])
    lane = wb.create_sheet("Lane Configuration")
    lane.append(["Sr", "TCS", "Length"])
    for code in ("TCS-1", "TCS-2", "TCS-3"):
        lane.append([None, code, sum(b - a for a, b, c, _ in CLEAN["tcs"] if c == code)])
    rc = wb.create_sheet("RECAP (HAM)")
    rc.append([1, "Sub Estimate No. 1 : Road Work", s["recap_total"]])
    rc.append([2, "Sub Estimate No. 2 : Other Work", 9000])
    fu = wb.create_sheet("Abs-Furniture")
    fu.append(["Sr. No.", "Quantity", "Unit.", "Description of items", "Rate", "Per", "Amount"])
    fu.append([1, s["stones"][1], "Nos", "Kilo Metre Stone", 100, "Nos", s["stones"][1] * 100])
    wb.save(folder / "Cost Estimate.xlsx")
    return folder
