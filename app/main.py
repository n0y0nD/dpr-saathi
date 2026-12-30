"""DPR Saathi web app. Start with:  python -m app.main

Set DPR_PUBLIC=1 to run it as a public demo: every visitor then gets an own review that is
deleted after an hour, the sample is an invented project, uploads are smaller and the AI is off.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
import shutil
import threading
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

import pymupdf
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, UploadFile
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
PUBLIC = os.environ.get("DPR_PUBLIC") == "1"
SAMPLE = DATA / ("demo" if PUBLIC else "raw")
SAVED = DATA / "last_review.json"
ALLOWED = {".pdf", ".xlsx", ".xlsm"}
EXPECTED = [LABELS[k] for k in ("schedule_a", "schedule_b", "schedule_c", "schedule_d", "tcs_schedule",
                                "main_report", "pavement_report", "cost_estimate", "plan_profile", "furniture_drawing", "curve_report")]
MAX_MB = 40 if PUBLIC else 600         # per file; drawing sets with photographs are large
MAX_TOTAL_MB = 120 if PUBLIC else 4000
IDLE_S = 3600                           # public demo: a visitor's review is deleted after an hour without use


class Session:
    """One visitor's review. On a laptop there is only one."""

    def __init__(self, folder: Path):
        self.state: dict = {"running": False, "step": "", "error": "", "findings": [], "documents": []}
        self.project = None
        self.folder = folder
        self.used = time.time()
        self.lock = threading.Lock()


LOCAL = Session(DATA)
sample_result: dict = {}        # public demo: the sample's review is the same for everyone, so it runs once
sessions: dict[str, Session] = {}
reviewing = threading.Semaphore(int(os.environ.get("DPR_PARALLEL", "1")))     # the server's memory limits parallel reviews


def tidy() -> None:
    for sid, s in list(sessions.items()):
        if time.time() - s.used > IDLE_S and not s.state["running"]:
            sessions.pop(sid, None)
            shutil.rmtree(s.folder, ignore_errors=True)


def current(s: str = "") -> Session:
    """The visitor's review, named by the random id the page sends as ?s=."""
    if not PUBLIC:
        return LOCAL
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", s):
        raise HTTPException(400, "Reload the page.")
    if s not in sessions:
        tidy()
        if len(sessions) >= 300:
            raise HTTPException(503, "Too many visitors right now. Try again in a few minutes.")
        sessions[s] = Session(DATA / "sessions" / s)
    sessions[s].used = time.time()
    return sessions[s]


def save(v: Session) -> None:
    if PUBLIC:      # nothing of a visitor is kept on disk beyond the session
        return
    DATA.mkdir(exist_ok=True)
    SAVED.write_text(json.dumps({"findings": v.state["findings"], "documents": v.state["documents"]}, ensure_ascii=False), "utf8")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if PUBLIC:
        from app.demo import make_demo
        shutil.rmtree(DATA / "sessions", ignore_errors=True)
        make_demo(SAMPLE)
    else:
        if SAVED.exists():
            LOCAL.state.update(json.loads(SAVED.read_text("utf8")))
        local_llm.start()
    yield
    local_llm.stop()


app = FastAPI(title="DPR Saathi", lifespan=lifespan)


def run_review(v: Session, folder: Path) -> None:
    state = v.state
    try:
        def progress(text):
            state["step"] = text
        v.project = load(files_in(folder), progress)
        project = v.project
        findings = [f.to_dict() for f in review(project, progress)]
        state["documents"] = [{"name": d.name, "label": LABELS.get(d.kind, d.kind), "path": d.path, "pages": len(d.pages),
                               "scanned": len(d.scanned)}
                              for d in project.pdfs] + \
                             [{"name": b.name, "label": LABELS[b.kind], "path": b.path,
                               "pages": sum(s.visible for s in b.sheets.values())} for b in project.books]
        state["findings"] = findings
        if PUBLIC and folder == SAMPLE:
            sample_result.update(findings=findings, documents=state["documents"])
        save(v)
    except Exception as e:      # shown to the user; the server keeps running
        traceback.print_exc()
        state["error"] = f"The review stopped: {e}"
    finally:
        state["running"] = False
        reviewing.release()


def start_review(v: Session, folder: Path) -> dict:
    with v.lock:
        if v.state["running"]:
            raise HTTPException(409, "A review is already running.")
        if not folder.exists() or not files_in(folder):
            raise HTTPException(400, "No PDF or Excel files found.")
        if not reviewing.acquire(blocking=False):
            raise HTTPException(409, "Another review is running on this server. Try again in a minute.")
        v.state.update(running=True, error="", step="Starting")
    threading.Thread(target=run_review, args=(v, folder), daemon=True).start()
    return {"started": True}


@app.post("/api/review/sample")
def review_sample(v: Session = Depends(current)):
    if sample_result and not v.state["running"]:
        v.state.update(json.loads(json.dumps(sample_result)), error="", step="")    # a fresh copy for this visitor
        v.project = None
        return {"started": True}
    return start_review(v, SAMPLE)


@app.post("/api/review/upload")
async def review_upload(files: list[UploadFile], v: Session = Depends(current)):
    if v.state["running"]:
        raise HTTPException(409, "A review is already running.")
    uploads = v.folder / "uploads"
    new = v.folder / "uploads_new"      # every file is checked before the previous upload is replaced
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    total = 0
    for f in files:
        name = re.sub(r"[^\w\-. ()&–]", "_", Path(f.filename or "file").name)
        if Path(name).suffix.lower() not in ALLOWED:
            raise HTTPException(400, f"{name}: only PDF and Excel files can be reviewed.")
        size = 0
        with (new / name).open("wb") as out:
            while part := await f.read(4 * 1024 * 1024):
                size += len(part)
                total += len(part)
                if size > MAX_MB * 1024 * 1024:
                    shutil.rmtree(new, ignore_errors=True)
                    raise HTTPException(400, f"{name} is larger than {MAX_MB} MB.")
                if total > MAX_TOTAL_MB * 1024 * 1024:
                    shutil.rmtree(new, ignore_errors=True)
                    raise HTTPException(400, f"The files are larger than {MAX_TOTAL_MB} MB together.")
                out.write(part)
    shutil.rmtree(uploads, ignore_errors=True)
    new.rename(uploads)
    return start_review(v, uploads)


@app.get("/api/state")
def get_state(v: Session = Depends(current)):
    state = v.state
    return {**{k: state[k] for k in ("running", "step", "error", "findings")},
            "documents": [{k: d.get(k, 0) for k in ("name", "label", "pages", "scanned")} for d in state["documents"]],
            "missing": sorted(set(EXPECTED) - {d["label"] for d in state["documents"]}) if state["documents"] else [],
            "sample": SAMPLE.exists(),
            "ai": "off" if PUBLIC else "ready" if local_llm.ready() else "starting" if local_llm.available() else "off",
            "public": PUBLIC, "max_mb": MAX_MB}


def get_finding(v: Session, fid: str) -> dict:
    f = next((f for f in v.state["findings"] if f["id"] == fid), None)
    if not f:
        raise HTTPException(404, "Observation not found.")
    return f


class Decision(BaseModel):
    status: str
    remark: str = ""


@app.post("/api/findings/{fid}")
def decide(fid: str, d: Decision, v: Session = Depends(current)):
    if d.status not in ("Accepted by officer", "Rejected by officer", "Pending officer review"):
        raise HTTPException(400, "Unknown status.")
    f = get_finding(v, fid)
    f["status"], f["remark"] = d.status, d.remark[:1000]
    save(v)
    return f


def document_path(v: Session, name: str) -> str:
    doc = next((d for d in v.state["documents"] if d["name"] == name), None)
    if not doc or not Path(doc["path"]).exists():
        raise HTTPException(404, "Source document is not available.")
    return doc["path"]


@app.get("/api/evidence/{fid}/{n}.png")
def evidence_image(fid: str, n: int, full: bool = False, v: Session = Depends(current)):
    """The PDF page with the source row marked. Cropped unless full=1."""
    f = get_finding(v, fid)
    if not 0 <= n < len(f["evidence"]):
        raise HTTPException(404)
    e = f["evidence"][n]
    if not e["page"]:
        raise HTTPException(404)
    with pymupdf.open(document_path(v, e["doc"])) as doc:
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
def evidence_cells(fid: str, n: int, v: Session = Depends(current)):
    """The worksheet cells around the source cell."""
    f = get_finding(v, fid)
    if not 0 <= n < len(f["evidence"]) or not f["evidence"][n]["sheet"]:
        raise HTTPException(404)
    e = f["evidence"][n]
    if v.project is None or not any(b.name == e["doc"] for b in v.project.books):
        v.project = load([document_path(v, e["doc"])])
    sheet = next(b for b in v.project.books if b.name == e["doc"]).sheets[e["sheet"]]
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
def draft(fid: str, v: Session = Depends(current)):
    f = get_finding(v, fid)
    if PUBLIC or not local_llm.ready():
        raise HTTPException(503, "The local AI model is not running. The checks work without it.")
    try:
        result = local_llm.draft_query(f)
    except (OSError, ValueError, KeyError) as e:
        raise HTTPException(502, f"The local AI model did not answer: {e}")
    if result["ok"]:
        f["ai_note"] = result["text"]
        save(v)
    return result


@app.get("/api/export.xlsx")
def export(v: Session = Depends(current)):
    if not v.state["findings"]:
        raise HTTPException(400, "Run a review first.")
    v.folder.mkdir(parents=True, exist_ok=True)
    out = v.folder / "DPR_observations.xlsx"
    write_excel(v.state["findings"], str(out))
    return FileResponse(out, filename=out.name)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("DPR_HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8090")))
