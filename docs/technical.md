# DPR Saathi: technical documentation

## 1. Purpose

A DPR reviewer compares several hundred pages of schedules, reports, drawings and worksheets. The same value, such as a layer thickness or a bridge span, appears in many places and the copies drift apart between revisions. DPR Saathi finds those differences and shows where they are. The officer decides what each one means.

## 2. Architecture

```
PDF and Excel files
        |
   Document type          file name, then opening text
        |
   Extraction             tables, text, worksheet cells, drawing labels, OCR
        |                 each value keeps page, row position or cell
   Project model          documents, tables, rows, sheets
        |
   36 checks              rules and tolerances from rules/rules.json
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
| Scanned pages | RapidOCR (ONNX), on the same computer |
| Excel reading and writing | openpyxl |
| Checks | Python, no machine learning |
| Server | FastAPI, bound to 127.0.0.1 |
| Interface | HTML, CSS and JavaScript; three.js for the 3D road on the home page. All files are served locally |
| Local AI | llama.cpp with Qwen3 4B (4-bit) |

## 3. Extraction

Ruled tables are read with their row positions. A table that continues on the next page is joined when its serial numbers continue, when only the total row is left, or when the header is repeated. Merged cells such as `1 12+000 13+000` are split again. Chainages are converted to metres.

Worksheets are read from the values saved by Excel. Hidden sheets are skipped because they usually hold superseded work.

**Drawings.** The plan and profile and the road furniture drawing are vector PDF files, so their labels are text with a position and a direction. The boxes follow the road and are tilted. Each label is turned into its own frame, and the lines of one box are then put together: structure type, chainage and span, or curve radius, superelevation and design speed. The rows of levels under the profile are read in the same way. Boxes that repeat on two sheets are counted once.

**Scanned pages.** A page with almost no text that is covered by a picture, or whose letters are drawn as lines, is read with OCR. The words and the ruled lines of its tables are placed on a blank page of the same size in memory, and the normal table reader works on that page. Every value that comes from such a page is marked in the evidence.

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
| Drawings | Type, chainage and span of each structure box against Schedule B |
| Curve boxes | Radius, design speed and superelevation on the drawing against the curve report |
| Level rows | Ground level that is a copy of the finished road level |
| Design speed | Stretches below 100 km/h in the curve report against the list in Schedule D |
| IRC:SP:84-2019 | Curve radius (Table 2.6), superelevation (cl. 2.9.3), extra width (Table 2.5), gradient (Table 2.8), distance between grade changes (cl. 2.9.6.1), underpass size (cl. 2.10.2) |
| Sight distance | Length of vertical curves for Table 2.7, with the formulas of IRC:SP:23 |
| Costs | Main Report cost table against the estimate recapitulation |
| Quantities | Barriers, walls, stones, studs, blinkers and bus shelters in the schedules against the estimate |

Structures are matched by type and nearest chainage, closest pairs first, within a tolerance. When a span differs, the check also compares the length measured along the skew. If `span / cos(skew)` explains the difference, the observation is reduced to Advisory, because both documents describe the same bridge.

The IRC limits are kept in `rules/rules.json` with their clause numbers. They hold for plain and rolling terrain, so these checks run only when a project document states that terrain.

### Severity

| Level | Used for |
|---|---|
| Critical | A contract or design requirement differs between documents, such as a pavement layer or the governing manual, or an absolute limit of the manual is crossed |
| Major | A difference that changes scope, quantity or cost |
| Minor | A small or local difference, or an error that does not change the result |
| Advisory | A point to clarify, or a difference with a likely explanation |

## 5. Keeping unsupported statements out

- An observation is created only from values that were read from a document, and it always carries at least one page or cell reference.
- The "requirement relied on" names the clause or arithmetic rule used. IRC limits are quoted only from the clauses listed in `rules/rules.json`.
- The language model receives one finished observation. Its draft is rejected if it contains any number that is not in the evidence. This guard covers numbers only, so the officer must still read the wording.
- Every observation starts as "Pending officer review".

## 6. AI models

Both models are open, pre-trained and used as published. We did not train a model.

| Model | Where it works | Guard |
|---|---|---|
| PP-OCRv4 text detection and recognition networks | Before the rules: reads scanned pages | Every value from a scanned page is marked for the officer |
| Qwen3 4B language model (4-bit) | After the rules: drafts the query to the consultant | Drafts with a number that is not in the evidence are discarded |

The language model drafted a query for each of the 39 Critical and Major observations of the sample. All 39 passed the number check. We read them against the observations: 34 were correct and 5 needed a change in wording. One left out an item of a long list, two asked to change only one of the two documents, and two explained the difference wrongly. The number check cannot find such mistakes, so the officer has to read each draft.

## 7. Performance and accuracy

Measured on a laptop with a Ryzen 5 4600H processor, without using the graphics card.

| Measure | Result |
|---|---|
| Sample DPR: 11 PDF files (650 pages, with the drawings) and 2 workbooks (34 visible sheets) | 2 to 3 minutes |
| Observations on the sample set | 84: 4 Critical, 35 Major, 33 Minor, 12 Advisory |
| Structures of Schedule B found on the plan and profile | 181 of 181 |
| The same 13 files (706 MB) uploaded in the browser | Same 84 observations |
| Planted-error test (invented project, 40 error types) | 40 of 40 found |
| OCR test: 13 schedule pages turned into pictures (200 dpi) | All 179 table rows found; 946 of 952 number cells read correctly; 3 to 8 seconds per page |
| Review with Schedule D and the TCS Schedule as pictures | Same observations as with the original files |
| Clean invented project | 0 observations |
| AI draft for one observation | About 15 seconds on average |

The alignment (KMZ) file of the sample set and the presentation were not used. The pictures for the OCR test were clean; a poor scan will give more misread digits.

For the observations above, we compared the source values behind all 84 observations with the PDF pages and worksheet cells, and they were read correctly. This confirms the reading and the arithmetic. It does not confirm the engineering judgement: a highway engineer has not yet reviewed the list, and some differences may have a valid reason.

The planted errors were written by the same team as the rules. The result shows that each rule works; it does not predict the detection rate on another DPR.

While reading the sample set by hand we also saw errors that the software does not report yet, for example an administrative office name that does not belong to the project, a missing sub-estimate number, and a junction listed out of chainage order. A recall figure on real documents needs a list of known errors prepared by reviewers.

## 8. Limitations

- OCR can misread a character. In our test the degree sign was sometimes read as a zero (15° as 150) and some empty cells marked "-" were lost. Skewed or faint scans were not tested. Compare values from scanned pages with the original.
- On drawings only the labels, boxes and level rows are read. The drawn lines are not measured, and a drawing that is itself a scan is not read. Cross section drawings are searched for text only.
- The pavement and quantity checks expect the usual NHAI schedule layout and common sheet names. A different layout can make a check skip silently instead of reporting an error.
- The checks use the values saved in the workbook and do not recalculate formulas.
- The IRC checks cover the clauses listed in section 4, for plain and rolling terrain. They are not a full compliance check of the code.
- The app has no login and is meant for one user on one computer.

## 9. Future work

1. A list of checks that were skipped and why. Today the app only lists documents that were not supplied.
2. More clauses of IRC and MoRTH, approved by NHAI.
3. Measuring cross section drawings and the alignment file.
4. OCR tests with real office scans.
5. Comparison of two revisions of the same DPR, and a multi-user server with login and an audit trail.
6. Learning from officer decisions: observations that are often rejected can be re-graded.
