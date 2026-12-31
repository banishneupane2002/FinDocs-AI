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

_sheet_cache = {"ws": None, "tried": False, "error": ""}
_lock = threading.Lock()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def answer_status(answer_text: str) -> str:
    """'not_found' if the answer OPENS with the not-found sentence, otherwise 'answered'.
    Only the beginning is checked: a full answer that says one detail "was not found" further
    down is still an answer (the log marked such answers as not_found)."""
    head = (answer_text or "")[:250]
    return "not_found" if any(m in head for m in NOT_FOUND_MARKERS) else "answered"


def _secrets():
    try:
        import streamlit as st
        return st.secrets
    except Exception:
        return {}


def _explain_sheet_error(exc: Exception, account: dict) -> str:
    """Turns a Google/gspread failure into a plain-language fix."""
    robot = account.get("client_email", "the service account email") if isinstance(account, dict) else "the service account email"
    text = f"{type(exc).__name__}: {exc}"
    low = text.lower()
    if "has not been used in project" in low or "is disabled" in low or "sheets.googleapis.com" in low:
        return "Google Sheets API is not enabled. In Google Cloud: APIs & Services -> Library -> Google Sheets API -> Enable."
    if "spreadsheetnotfound" in low or "404" in low or "not found" in low:
        return f"Sheet not found. Check sheet_id, and share the sheet with {robot} as Editor."
    if "403" in low or "permission" in low or "does not have permission" in low:
        return f"No permission. Share the sheet with {robot} as Editor."
    if "private key" in low or "could not deserialize" in low or "pem" in low or "invalid_grant" in low or "jwt" in low:
        return ("The private_key in secrets is not in the right format. Copy it exactly from the JSON file, "
                "in double quotes, keeping the \\n characters.")
    return f"Could not connect: {text[:300]}"


def _worksheet():
    """The configured Google Sheet tab, or None (then the local file is used).
    The reason for a failure is kept in _sheet_cache["error"] and shown on the admin page."""
    if _sheet_cache["tried"]:
        return _sheet_cache["ws"]
    _sheet_cache["tried"] = True
    _sheet_cache["error"] = ""
    account = None
    try:
        secrets = _secrets()
        json_text = None
        try:
            cfg = secrets.get("query_log", None) if hasattr(secrets, "get") else None
            account = secrets.get("gcp_service_account", None) if hasattr(secrets, "get") else None
            # Easiest option: the whole downloaded JSON key pasted as one block, e.g.
            #   gcp_service_account_json = '''{ ...paste the file here... }'''
            json_text = secrets.get("gcp_service_account_json", None) if hasattr(secrets, "get") else None
        except Exception:   # no secrets file at all (normal when running locally)
            cfg, account = None, None
        # Also accept it placed under [query_log] (everything below a [section] line belongs to it)
        if not json_text and cfg and hasattr(cfg, "get"):
            json_text = cfg.get("gcp_service_account_json", None)
        if json_text:
            json_text = str(json_text).strip()
            if not json_text.startswith("{"):        # outer braces lost while copying
                json_text = "{" + json_text.rstrip(",") + "}"
            try:
                account = json.loads(json_text)
            except Exception as exc:
                _sheet_cache["error"] = (f"gcp_service_account_json is not valid JSON ({exc}). Paste the whole key "
                                         "file between ''' and ''' exactly as downloaded.")
                return None
        sheet_id = cfg.get("sheet_id") if cfg else None
        if sheet_id and "/d/" in str(sheet_id):   # accept the full sheet URL too
            sheet_id = str(sheet_id).split("/d/", 1)[1].split("/", 1)[0]
        if not cfg and not account:
            _sheet_cache["error"] = "No Google Sheet configured (no [query_log] / [gcp_service_account] in secrets)."
            return None
        if not sheet_id:
            _sheet_cache["error"] = "Secrets have no [query_log] section with sheet_id = \"...\"."
            return None
        if not account:
            _sheet_cache["error"] = "Secrets have no [gcp_service_account] section (the JSON key fields)."
            return None
        account = dict(account)
        missing = [k for k in ("type", "client_email", "private_key", "token_uri") if not account.get(k)]
        if missing:
            hint = (" The private key spans several lines, which the Secrets format loses unless it is in "
                    "quotes with \\n characters. Easier: replace the whole [gcp_service_account] section with "
                    "gcp_service_account_json = '''<paste the entire JSON key file>'''."
                    if "private_key" in missing else "")
            _sheet_cache["error"] = f"[gcp_service_account] is missing: {', '.join(missing)}.{hint}"
            return None
        try:
            import gspread
        except ImportError:
            _sheet_cache["error"] = "The gspread package is not installed. Reboot the app so requirements.txt is installed."
            return None
        client = gspread.service_account_from_dict(account)
        ws = client.open_by_key(str(sheet_id).strip()).sheet1
        if not ws.row_values(1):
            ws.append_row(COLUMNS, value_input_option="RAW")
        _sheet_cache["ws"] = ws
    except Exception as exc:
        _sheet_cache["ws"] = None
        _sheet_cache["error"] = _explain_sheet_error(exc, account or {})
    return _sheet_cache["ws"]


def sheet_status() -> tuple[bool, str]:
    """(connected, message) for the admin page."""
    ws = _worksheet()
    if ws is not None:
        return True, "Connected to Google Sheet."
    return False, _sheet_cache["error"] or "Not connected."


def test_sheet_connection() -> tuple[bool, str]:
    """Retries the connection (e.g. after fixing secrets or sharing) and writes one test row."""
    _sheet_cache.update(ws=None, tried=False, error="")
    ok, msg = sheet_status()
    if ok:
        try:
            _write({"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "id": new_id(), "event": "connection_test", "question": "(connection test)"})
            return True, "Connected. A test row was written to the sheet."
        except Exception as exc:
            return False, _explain_sheet_error(exc, {})
    return False, msg


def backend_name() -> str:
    return "Google Sheet" if _worksheet() is not None else f"local file ({LOCAL_LOG})"


def _write(record: dict):
    row = {c: record.get(c, "") for c in COLUMNS}
    ws = _worksheet()
    if ws is not None:
        # Google's "append" writes after the block of data it detects and, by default, OVERWRITES
        # the row it lands on. If the sheet's data was formatted as a table (or detection stops early),
        # every new question landed on the same row (reported: row 24 overwritten each time).
        # Anchor detection at A1 and INSERT a new row instead.
        ws.append_row([str(row[c]) for c in COLUMNS], value_input_option="RAW",
                      insert_data_option="INSERT_ROWS", table_range="A1")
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
