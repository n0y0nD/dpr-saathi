# DPR Saathi: technical documentation

## 1. Purpose

A DPR reviewer compares several hundred pages of schedules, reports, drawings and worksheets. The same value, such as a layer thickness or a bridge span, appears in many places and the copies drift apart between revisions. DPR Saathi finds those differences and shows where they are. The officer decides what each one means.

## 2. Architecture

```
PDF and Excel files
        |
   Document type          file name, then opening text
        |
   Extraction             tables, text, worksheet cells
        |                 each value keeps page, row position or cell
   Project model          documents, tables, rows, sheets
        |
   28 checks              rules and tolerances from rules/rules.json
        |
   Observations           severity, evidence, requirement, action
        |
   Browser app            evidence image, officer decision, Excel export
        |
   Local AI (optional)    words one observation as a query
```

| Part | Technology |
|---|---|
| PDF reading | PyMuPDF |
| Excel reading and writing | openpyxl |
| Checks | Python, no machine learning |
| Server | FastAPI, bound to 127.0.0.1 |
| Interface | HTML, CSS and JavaScript; three.js for the 3D road on the home page. All files are served locally |
| Local AI | llama.cpp with Qwen3 4B (4-bit) |

## 3. Extraction

Ruled tables are read with their row positions. A table that continues on the next page is joined when its serial numbers continue, when only the total row is left, or when the header is repeated. Merged cells such as `1 12+000 13+000` are split again. Chainages are converted to metres.

Worksheets are read from the values saved by Excel. Hidden sheets are skipped because they usually hold superseded work.

## 4. Validation logic

| Group | What is compared |
|---|---|
| Row length | Length in a row against To minus From |
| Row total | LHS plus RHS against the row total |
| Table total | Sum of all rows against the stated total |
| Continuity | Gaps and overlaps in full-length tables; project length between documents |
| Wall overlap | Two walls on the same side over the same chainage |
| Width range | Road widths outside a plausible limit |
| One-side rule | One-sided cross sections that carry a length on both sides |
| Cross sections | Schedule B against the separate TCS schedule, the estimate, and the labels in drain and road tables |
| Structures | Type, chainage and span in Schedule B against the estimate and the Main Report |
| Structure counts | Stated numbers against itemised lists |
| Pavement | Layer thickness in Schedule B, Main Report, Pavement Report and estimate |
| Governing manual | Two-laning manual cited in a four-laning project |
| Leftover content | Another state's name in the analysis, or chainages far outside the project |
| Tolling | Barrier-free tolling together with a conventional toll plaza |
| Estimate | Quantity x rate, sheet totals, negative quantities, units, broken formulas, duplicate items, formula labels |
| Costs | Main Report cost table against the estimate recapitulation |
| Quantities | Barriers, walls, stones, studs, blinkers and bus shelters in the schedules against the estimate |

Structures are matched by type and nearest chainage, closest pairs first, within a tolerance. When a span differs, the check also compares the length measured along the skew. If `span / cos(skew)` explains the difference, the observation is reduced to Advisory, because both documents describe the same bridge.

### Severity

| Level | Used for |
|---|---|
| Critical | A contract or design requirement differs between documents, such as a pavement layer or the governing manual |
| Major | A difference that changes scope, quantity or cost |
| Minor | A small or local difference, or an error that does not change the result |
| Advisory | A point to clarify, or a difference with a likely explanation |

## 5. Keeping unsupported statements out

- An observation is created only from values that were read from a document, and it always carries at least one page or cell reference.
- The "requirement relied on" names the clause or arithmetic rule used. The software does not quote IRC or MoRTH limits that were not supplied to it.
- The AI model receives one finished observation. Its draft is rejected if it contains any number that is not in the evidence. This guard covers numbers only, so the officer must still read the wording.
- Every observation starts as "Pending officer review".

## 6. Performance and accuracy

Measured on a laptop with a Ryzen 5 4600H processor, without using the graphics card.

| Measure | Result |
|---|---|
| Sample DPR: schedules, reports and cross sections (9 PDF files, 509 pages) and 1 workbook (32 visible sheets) | About 90 seconds |
| Observations on the sample set | 71: 3 Critical, 28 Major, 32 Minor, 8 Advisory |
| Planted-error test (invented project, 25 error types) | 25 of 25 found |
| Clean invented project | 0 observations |
| AI draft for one observation | About 17 seconds |

The plan and profile and alignment files of the sample set, and the presentation, were not used.

For the observations above, we compared the source values behind all 71 observations with the PDF pages and worksheet cells, and they were read correctly. This confirms the reading and the arithmetic. It does not confirm the engineering judgement: a highway engineer has not yet reviewed the list, and some differences may have a valid reason.

The planted errors were written by the same team as the rules. The result shows that each rule works; it does not predict the detection rate on another DPR.

While reading the sample set by hand we also saw errors that the software does not report yet, for example an administrative office name that does not belong to the project, a missing sub-estimate number, and a junction listed out of chainage order. A recall figure on real documents needs a list of known errors prepared by reviewers.

## 7. Limitations

- Scanned pages are not read. OCR is needed for them.
- Drawings are not interpreted. Only their text is searched, and the plan and profile is not compared with the schedules.
- The pavement and quantity checks expect the usual NHAI schedule layout and common sheet names. A different layout can make a check skip silently instead of reporting an error.
- The checks use the values saved in the workbook and do not recalculate formulas.
- Compliance with IRC codes is checked only where the project documents themselves state the requirement.
- The app has no login and is meant for one user on one computer.

## 8. Future work

1. A list of checks that were skipped and why. Today the app only lists documents that were not supplied.
2. OCR for scanned annexures.
3. A clause library for IRC and MoRTH limits, prepared and approved by NHAI.
4. Reading plan and profile and cross section drawings.
5. Comparison of two revisions of the same DPR.
6. Learning from officer decisions: observations that are often rejected can be re-graded.
7. Multi-user server with login and an audit trail.
