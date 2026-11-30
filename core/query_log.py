"""
Question log: records every question asked in the app, and the 👍/👎 feedback on answers, so that
questions the system could not answer can be found and turned into new test cases.

Where records go:
  * Google Sheet  - when Streamlit secrets contain [query_log] sheet_id and [gcp_service_account]
                    (needed on Streamlit Cloud, whose disk is wiped on every restart)
  * Local file    - otherwise: logs/questions.jsonl (one JSON record per line, not committed to git)

Logging must never break the app: every failure is swallowed and the answer is still shown.
"""

import json
import os
import threading
import uuid
from datetime import datetime, timezone

LOCAL_LOG = os.path.join("logs", "questions.jsonl")
COLUMNS = ["timestamp", "id", "event", "question", "status", "scope", "pages",
           "model", "latency_s", "answer_preview", "feedback"]

# The exact "not found" sentence the LLM is instructed to use (core/llm.py, rule 7)
NOT_FOUND_MARKERS = ("फेला परेन", "Information not found")

_sheet_cache = {"ws": None, "tried": False}
_lock = threading.Lock()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def answer_status(answer_text: str) -> str:
    """'not_found' if the LLM used the not-found sentence, otherwise 'answered'."""
    return "not_found" if any(m in (answer_text or "") for m in NOT_FOUND_MARKERS) else "answered"


def _secrets():
    try:
        import streamlit as st
        return st.secrets
    except Exception:
        return {}


def _worksheet():
    """The configured Google Sheet tab, or None (then the local file is used)."""
    if _sheet_cache["tried"]:
        return _sheet_cache["ws"]
    _sheet_cache["tried"] = True
    try:
        secrets = _secrets()
        cfg = secrets.get("query_log", {}) if hasattr(secrets, "get") else {}
        account = secrets.get("gcp_service_account") if hasattr(secrets, "get") else None
        sheet_id = cfg.get("sheet_id") if cfg else None
        if not (sheet_id and account):
            return None
        import gspread
        client = gspread.service_account_from_dict(dict(account))
        ws = client.open_by_key(sheet_id).sheet1
        if not ws.row_values(1):
            ws.append_row(COLUMNS, value_input_option="RAW")
        _sheet_cache["ws"] = ws
    except Exception:
        _sheet_cache["ws"] = None
    return _sheet_cache["ws"]


def backend_name() -> str:
    return "Google Sheet" if _worksheet() is not None else f"local file ({LOCAL_LOG})"


def _write(record: dict):
    row = {c: record.get(c, "") for c in COLUMNS}
    ws = _worksheet()
    if ws is not None:
        ws.append_row([str(row[c]) for c in COLUMNS], value_input_option="RAW")
        return
    with _lock:
        os.makedirs(os.path.dirname(LOCAL_LOG), exist_ok=True)
        with open(LOCAL_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def log_event(**fields) -> None:
    """Records one event without slowing down or breaking the app.

    Typical fields: id, event ("question" | "feedback"), question, status ("answered" |
    "not_found" | "card" | "error"), scope, pages, model, latency_s, answer_preview, feedback.
    """
    record = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), **fields}
    if isinstance(record.get("pages"), (list, tuple)):
        record["pages"] = "; ".join(f"{s} p{p}" for s, p in record["pages"])
    if isinstance(record.get("scope"), (list, tuple)):
        record["scope"] = ", ".join(record["scope"])
    if record.get("answer_preview"):
        record["answer_preview"] = str(record["answer_preview"])[:300]

    def _safe_write():
        try:
            _write(record)
        except Exception:
            pass

    # Network writes (Google Sheet) run in the background so the answer is never delayed
    threading.Thread(target=_safe_write, daemon=True).start()


def read_log() -> list[dict]:
    """All recorded events, oldest first."""
    try:
        ws = _worksheet()
        if ws is not None:
            return ws.get_all_records()
        if not os.path.exists(LOCAL_LOG):
            return []
        with open(LOCAL_LOG, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except Exception:
        return []


def questions_with_feedback(events: list[dict]) -> list[dict]:
    """One row per question, with the latest 👍/👎 attached; problem questions first."""
    questions, feedback = {}, {}
    for e in events:
        if e.get("event") == "question":
            questions[e.get("id")] = dict(e)
        elif e.get("event") == "feedback":
            feedback[e.get("id")] = e.get("feedback")
    rows = []
    for qid, q in questions.items():
        q["feedback"] = feedback.get(qid, "")
        q["needs_review"] = q.get("status") in ("not_found", "error", "card") or q["feedback"] == "👎"
        rows.append(q)
    rows.sort(key=lambda r: str(r.get("timestamp", "")), reverse=True)   # newest first
    rows.sort(key=lambda r: not r["needs_review"])                       # then problems on top (stable)
    return rows
