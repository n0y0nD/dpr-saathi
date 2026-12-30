# DPR Saathi

DPR Saathi checks the documents of a highway Detailed Project Report (DPR) against each other. It reads the schedules, the reports, the drawings and the cost estimate, finds values that do not agree, and shows the officer the exact page, table row or worksheet cell for each one.

Built for NHAI Innovation Hackathon 8.0.

**Live demo:** https://dpr-saathi.onrender.com (free server: the first visit after a quiet spell can take about a minute to start). The demo uses an invented project, not real DPR data.

## What it does

- Reads PDF schedules and reports, plan and profile drawings, the Excel cost estimate and the curve report.
- Reads scanned pages with OCR on the same computer, and marks the values that come from them.
- Runs 36 rule-based checks on arithmetic, chainages, cross sections, structures, pavement layers, quantities, costs and references.
- Compares the structures and curves on the drawings with the schedules and the curve report.
- Checks road geometry and underpass sizes against clauses of IRC:SP:84-2019.
- Links every observation to its source and marks the row on the page image.
- Grades each observation as Critical, Major, Minor or Advisory and suggests an action.
- Lets the officer accept or reject each observation and add a remark.
- Exports the register to Excel.
- Can draft a query to the consultant with a small local AI model. This part is optional.

Everything runs on one computer. No document is sent to the internet.

## AI reads and writes, rules decide

A language model can misread a table or invent a number. Here, fixed rules compare the values, so the same documents always give the same result and each result can be checked by hand.

Two open AI models work around the rules. PP-OCRv4 neural networks read scanned pages before the check. Qwen3 4B drafts a query to the consultant after it. The language model only receives an observation that a rule has already found. If its draft contains a number that is not in the evidence, the draft is discarded.

## Run it

You need Python 3.12.

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.main
```

Open http://127.0.0.1:8090 and upload the documents of one project. File names should say which document it is, for example `Schedule B.pdf` or `Cost Estimate.xlsx`.

To run the checks without the browser app:

```
.venv\Scripts\python -m engine.run path\to\folder
```

### Public demo

The `Dockerfile` and `render.yaml` run the app as a public demo (`DPR_PUBLIC=1`): each visitor gets an own review that is deleted after an hour, "Check sample project" uses an invented project (`app/demo.py`), uploads are limited to 40 MB a file and the AI query is off. On Render, choose New > Blueprint and pick this repository.

### Optional AI model

Put a [llama.cpp](https://github.com/ggml-org/llama.cpp) build in `models/llama/` and a GGUF model in `models/`. The default is `Qwen3-4B-Q4_K_M.gguf`. Other settings:

| Variable | Meaning | Default |
|---|---|---|
| `DPR_LLM_MODEL` | Path to the GGUF model | `models/Qwen3-4B-Q4_K_M.gguf` |
| `DPR_LLM_SERVER` | Path to `llama-server` | `models/llama/llama-server.exe` |
| `DPR_LLM_GPU_LAYERS` | Layers to place on the GPU | `0` |

## Tests

```
.venv\Scripts\python -m pytest
```

The tests build a small invented project, plant one error at a time and check that the right rule finds it. They also check that the clean project gives no observation.

## Home page graphics

The built files are included, so the app needs no build step and no internet. To change them:

- 3D road: `cd web/road`, `npm install`, `npm run build`
- Film: run `art/highway.py` in Blender (the commands are at the top of the file)

The values shown in the 3D road are invented examples.

## Folders

| Folder | Content |
|---|---|
| `engine/extract` | PDF, drawing, scan and Excel reading |
| `engine/checks` | The checks |
| `engine/ai` | Optional local model |
| `engine/report` | Excel register |
| `rules/rules.json` | Tolerances, IRC limits and requirement references |
| `app` | Browser app |
| `web/road` | Source of the 3D road on the home page (three.js) |
| `art` | Blender script that makes the home page film |
| `docs` | Technical documentation |

## Sample data

The DPR material supplied for the hackathon is not part of this repository, because its terms do not allow it to be published.
