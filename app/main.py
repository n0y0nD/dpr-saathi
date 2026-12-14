"""DPR Saathi web app. Start with:  python -m app.main"""
from __future__ import annotations

import json
import re
import shutil
import threading
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

import pymupdf
import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine.ai import local_llm
from engine.checks.common import col_letter
from engine.extract.classify import LABELS
from engine.report.excel import write_excel
from engine.run import files_in, load, review

ROOT = Path(__file__).parents[1]
DATA = ROOT / "data"
UPLOADS = DATA / "uploads"
SAMPLE = DATA / "raw"
SAVED = DATA / "last_review.json"
ALLOWED = {".pdf", ".xlsx", ".xlsm"}
EXPECTED = [LABELS[k] for k in ("schedule_a", "schedule_b", "schedule_c", "schedule_d", "tcs_schedule",
                                "main_report", "pavement_report", "cost_estimate", "plan_profile", "furniture_drawing", "curve_report")]
MAX_MB = 600        # drawing sets with photographs are large

state: dict = {"running": False, "step": "", "error": "", "findings": [], "documents": []}
project = None
lock = threading.Lock()


def save() -> None:
    DATA.mkdir(exist_ok=True)
    SAVED.write_text(json.dumps({"findings": state["findings"], "documents": state["documents"]}, ensure_ascii=False), "utf8")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if SAVED.exists():
        state.update(json.loads(SAVED.read_text("utf8")))
    local_llm.start()
    yield
    local_llm.stop()


app = FastAPI(title="DPR Saathi", lifespan=lifespan)


def run_review(folder: Path) -> None:
    global project
    try:
        def progress(text):
            state["step"] = text
        project = load(files_in(folder), progress)
        findings = [f.to_dict() for f in review(project, progress)]
        state["documents"] = [{"name": d.name, "label": LABELS.get(d.kind, d.kind), "path": d.path, "pages": len(d.pages),
                               "scanned": len(d.scanned)}
                              for d in project.pdfs] + \
                             [{"name": b.name, "label": LABELS[b.kind], "path": b.path,
                               "pages": sum(s.visible for s in b.sheets.values())} for b in project.books]
        state["findings"] = findings
        save()
    except Exception as e:      # shown to the user; the server keeps running
        traceback.print_exc()
        state["error"] = f"The review stopped: {e}"
    finally:
        state["running"] = False


def start_review(folder: Path) -> dict:
    with lock:
        if state["running"]:
            raise HTTPException(409, "A review is already running.")
        if not folder.exists() or not files_in(folder):
            raise HTTPException(400, "No PDF or Excel files found.")
        state.update(running=True, error="", step="Starting")
    threading.Thread(target=run_review, args=(folder,), daemon=True).start()
    return {"started": True}


@app.post("/api/review/sample")
def review_sample():
    return start_review(SAMPLE)


@app.post("/api/review/upload")
async def review_upload(files: list[UploadFile]):
    if state["running"]:
        raise HTTPException(409, "A review is already running.")
    new = DATA / "uploads_new"      # every file is checked before the previous upload is replaced
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    for f in files:
        name = re.sub(r"[^\w\-. ()&–]", "_", Path(f.filename or "file").name)
        if Path(name).suffix.lower() not in ALLOWED:
            raise HTTPException(400, f"{name}: only PDF and Excel files can be reviewed.")
        size = 0
        with (new / name).open("wb") as out:
            while part := await f.read(4 * 1024 * 1024):
                size += len(part)
                if size > MAX_MB * 1024 * 1024:
                    raise HTTPException(400, f"{name} is larger than {MAX_MB} MB.")
                out.write(part)
    shutil.rmtree(UPLOADS, ignore_errors=True)
    new.rename(UPLOADS)
    return start_review(UPLOADS)


@app.get("/api/state")
def get_state():
    return {**{k: state[k] for k in ("running", "step", "error", "findings")},
            "documents": [{k: d.get(k, 0) for k in ("name", "label", "pages", "scanned")} for d in state["documents"]],
            "missing": sorted(set(EXPECTED) - {d["label"] for d in state["documents"]}) if state["documents"] else [],
            "sample": SAMPLE.exists(),
            "ai": "ready" if local_llm.ready() else "starting" if local_llm.available() else "off"}


def get_finding(fid: str) -> dict:
    f = next((f for f in state["findings"] if f["id"] == fid), None)
    if not f:
        raise HTTPException(404, "Observation not found.")
    return f


class Decision(BaseModel):
    status: str
    remark: str = ""


@app.post("/api/findings/{fid}")
def decide(fid: str, d: Decision):
    if d.status not in ("Accepted by officer", "Rejected by officer", "Pending officer review"):
        raise HTTPException(400, "Unknown status.")
    f = get_finding(fid)
    f["status"], f["remark"] = d.status, d.remark[:1000]
    save()
    return f


def document_path(name: str) -> str:
    doc = next((d for d in state["documents"] if d["name"] == name), None)
    if not doc or not Path(doc["path"]).exists():
        raise HTTPException(404, "Source document is not available.")
    return doc["path"]


@app.get("/api/evidence/{fid}/{n}.png")
def evidence_image(fid: str, n: int, full: bool = False):
    """The PDF page with the source row marked. Cropped unless full=1."""
    f = get_finding(fid)
    if not 0 <= n < len(f["evidence"]):
        raise HTTPException(404)
    e = f["evidence"][n]
    if not e["page"]:
        raise HTTPException(404)
    with pymupdf.open(document_path(e["doc"])) as doc:
        page = doc[e["page"] - 1]
        clip = None
        if e["bbox"]:
            # table boxes are in displayed coordinates; drawing needs unrotated ones
            box = pymupdf.Rect(e["bbox"])
            page.draw_rect((box + (-3, -2, 3, 2)) * page.derotation_matrix, color=(0.80, 0.16, 0.12), width=1.4)
            if not full:
                clip = pymupdf.Rect(page.rect.x0, box.y0 - 95, page.rect.x1, box.y1 + 85) & page.rect
            if not full and page.rect.width > 1000:     # a drawing: a small box, or the start of a long row
                end = box.x1 + 170 if box.width < 400 else box.x0 + 330
                clip = pymupdf.Rect(box.x0 - (170 if box.width < 400 else 10), box.y0 - 70, end, box.y1 + 70) & page.rect
            elif not full:
                # leave out the blank side margins so the text reads larger
                words = [pymupdf.Rect(w[:4]) * page.rotation_matrix for w in page.get_text("words")]
                near = [w for w in words if w.y1 > clip.y0 and w.y0 < clip.y1] + [box]
                clip.x0 = max(clip.x0, min(w.x0 for w in near) - 36)
                clip.x1 = min(clip.x1, max(w.x1 for w in near) + 36)
        image = page.get_pixmap(dpi=200 if clip and clip.width < 420 else 150, clip=clip).tobytes("png")
    return Response(image, media_type="image/png")


@app.get("/api/evidence/{fid}/{n}.json")
def evidence_cells(fid: str, n: int):
    """The worksheet cells around the source cell."""
    global project
    f = get_finding(fid)
    if not 0 <= n < len(f["evidence"]) or not f["evidence"][n]["sheet"]:
        raise HTTPException(404)
    e = f["evidence"][n]
    if project is None or not any(b.name == e["doc"] for b in project.books):
        project = load([document_path(e["doc"])])
    sheet = next(b for b in project.books if b.name == e["doc"]).sheets[e["sheet"]]
    col, row = re.match(r"([A-Z]+)(\d+)", e["cell"]).groups()
    target = 0
    for c in col:
        target = target * 26 + ord(c) - 64
    row = int(row)
    lines = range(max(1, row - 3), min(len(sheet.rows), row + 2) + 1)
    width = max((i + 1 for r in lines for i, v in enumerate(sheet.rows[r - 1]) if v is not None), default=1)
    # wide sheets: the first three columns (labels) and the columns around the source cell
    cols = list(range(width)) if max(width, target) <= 14 else [0, 1, 2, *range(max(3, target - 6), target + 2)]

    def pick(values, wanted):
        return [values[c] if c < len(values) else None for c in wanted]

    def text(v):
        return "" if v is None else f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)[:110]
    return {"cols": [col_letter(c) for c in cols], "target": [row, col],
            "rows": [{"n": r, "cells": [text(v) for v in pick(sheet.rows[r - 1], cols)]} for r in lines]}


@app.post("/api/findings/{fid}/draft")
def draft(fid: str):
    f = get_finding(fid)
    if not local_llm.ready():
        raise HTTPException(503, "The local AI model is not running. The checks work without it.")
    try:
        result = local_llm.draft_query(f)
    except (OSError, ValueError, KeyError) as e:
        raise HTTPException(502, f"The local AI model did not answer: {e}")
    if result["ok"]:
        f["ai_note"] = result["text"]
        save()
    return result


@app.get("/api/export.xlsx")
def export():
    if not state["findings"]:
        raise HTTPException(400, "Run a review first.")
    out = DATA / "DPR_observations.xlsx"
    write_excel(state["findings"], str(out))
    return FileResponse(out, filename=out.name)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8090)
