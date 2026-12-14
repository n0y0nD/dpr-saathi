"""Run the whole review on a folder:  python -m engine.run data/raw"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .checks import CHECKS
from .extract.pdf import read_pdf
from .extract.xlsx import read_xlsx
from .model import SEVERITIES, Finding, Project


PARALLEL_FROM_BYTES = 2_000_000


def load(paths, progress=lambda text: None) -> Project:
    project = Project()
    paths = sorted(map(Path, paths))
    pdfs = [str(p) for p in paths if p.suffix.lower() == ".pdf"]
    for path in paths:
        if path.suffix.lower() in (".xlsx", ".xlsm"):
            progress(f"Reading {path.name}")
            project.books.append(read_xlsx(str(path)))
    if len(pdfs) > 1 and sum(Path(p).stat().st_size for p in pdfs) > PARALLEL_FROM_BYTES:
        # table detection is slow, so large sets use several processor cores
        with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
            jobs = {pool.submit(read_pdf, p): p for p in pdfs}
            for n, job in enumerate(as_completed(jobs), 1):
                project.pdfs.append(job.result())
                progress(f"Read {n} of {len(pdfs)} PDF files")
        project.pdfs.sort(key=lambda d: pdfs.index(d.path))
    else:
        for p in pdfs:
            progress(f"Reading {Path(p).name}")
            project.pdfs.append(read_pdf(p))
    return project


def review(project: Project, progress=lambda text: None) -> list[Finding]:
    found, seen = [], set()
    for fn in CHECKS:
        progress((fn.__doc__ or fn.__name__).strip().splitlines()[0])
        for f in fn(project):
            key = (f.check, f.title, f.evidence[0].where if f.evidence else "")
            if key not in seen:
                seen.add(key)
                found.append(f)
    found.sort(key=lambda f: (SEVERITIES.index(f.severity), f.check, f.evidence[0].page or 0))
    scans = {(d.name, p) for d in project.pdfs for p in d.scanned}
    for f in found:
        for e in f.evidence:
            if (e.doc, e.page) in scans and "scanned" not in e.where:
                e.where += " (read from a scanned page)"
    for i, f in enumerate(found, 1):
        f.id = f"OBS-{i:03d}"
    return found


def files_in(folder) -> list[Path]:
    return [p for p in Path(folder).rglob("*") if p.suffix.lower() in (".pdf", ".xlsx", ".xlsm") and not p.name.startswith("~")]


if __name__ == "__main__":
    start = time.time()
    folder = sys.argv[1] if len(sys.argv) > 1 else "data/raw"
    findings = review(load(files_in(folder), print), print)
    Path("output").mkdir(exist_ok=True)
    Path("output/findings.json").write_text(json.dumps([f.to_dict() for f in findings], indent=1, ensure_ascii=False), "utf8")
    for s in SEVERITIES:
        print(f"{s:9} {sum(f.severity == s for f in findings)}")
    print(f"{len(findings)} observations in {time.time() - start:.0f} s")
