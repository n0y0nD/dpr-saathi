"""Optional local language model (llama.cpp server). Used only to word a finding.

The model never decides whether something is wrong. It receives one finding that a
rule has already proved and drafts a query to the consultant. Any draft that contains
a number which is not in the evidence is thrown away.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parents[2]
PORT = int(os.environ.get("DPR_LLM_PORT", "8091"))
MODEL = Path(os.environ.get("DPR_LLM_MODEL", ROOT / "models" / "Qwen3-4B-Q4_K_M.gguf"))
SERVER = Path(os.environ.get("DPR_LLM_SERVER", ROOT / "models" / "llama" / "llama-server.exe"))
GPU_LAYERS = os.environ.get("DPR_LLM_GPU_LAYERS", "0")
_process: subprocess.Popen | None = None

SCHEMA = {"type": "object", "properties": {"query": {"type": "string", "maxLength": 900}}, "required": ["query"]}
PROMPT = """You write queries from a highway authority officer to the DPR consultant.
Use only the facts below. Copy every number exactly. Do not add numbers, clauses, causes or opinions.
Write 2 to 4 short, polite sentences in plain English: what differs, where it is, and what the consultant should do.

Observation: {title}
Details: {detail}
Evidence:
{evidence}
Suggested action: {action}"""


def available() -> bool:
    return MODEL.exists() and SERVER.exists()


def ready() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def start() -> None:
    global _process
    if available() and not ready() and (_process is None or _process.poll() is not None):
        _process = subprocess.Popen(
            [str(SERVER), "-m", str(MODEL), "--host", "127.0.0.1", "--port", str(PORT), "-c", "4096", "-ngl", GPU_LAYERS],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop() -> None:
    if _process and _process.poll() is None:
        _process.terminate()


def numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def unsupported_numbers(draft: str, source: str) -> set[str]:
    return numbers(draft) - numbers(source)


def draft_query(finding: dict) -> dict:
    evidence = "\n".join(f"- {e['doc']}, {e['where']}: {e['value']}" for e in finding["evidence"])
    prompt = PROMPT.format(title=finding["title"], detail=finding["detail"], evidence=evidence, action=finding["action"])
    body = {"messages": [{"role": "user", "content": prompt + "\n/no_think"}], "temperature": 0.1, "max_tokens": 400,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "query", "schema": SCHEMA}}}
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=240) as r:
        text = json.loads(json.load(r)["choices"][0]["message"]["content"])["query"].strip()
    extra = unsupported_numbers(text, prompt)
    if extra:
        return {"ok": False, "text": "", "reason": f"Draft rejected: it contained {', '.join(sorted(extra))}, which is not in the evidence."}
    return {"ok": True, "text": text, "reason": ""}
