"""
One-time recorder: runs ONLY the Groq query-translation step (expand_query_crosslingual) for every
test question, exactly as app.py does, and saves the result to tests/expansions.json.

tests/run_eval.py --expansion then replays these recorded translations, so the test suite measures
real app behaviour without spending any tokens on later runs.

Usage (from the project root):  python tests/record_expansions.py
Already-recorded questions are skipped, so it is safe to re-run (e.g. after a rate-limit pause).
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import lancedb
from groq import Groq
from core import build_document_year_map, expand_query_crosslingual
from core.context import route_query
from eval_cases import CASES

OUT = os.path.join(ROOT, "tests", "expansions.json")
PAUSE_SECONDS = 15   # stay well under Groq's free-tier tokens-per-minute limit


def read_groq_key():
    """Same lookup order as app.py (environment, then .env). The key is never printed."""
    key = os.getenv("GROQ_API_KEY")
    if not key and os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("GROQ_API_KEY="):
                    key = line.strip().split("=", 1)[1].strip()
    return key


def main():
    key = read_groq_key()
    if not key:
        print("GROQ_API_KEY not found in environment or .env")
        return 1
    client = Groq(api_key=key)
    table = lancedb.connect("./lancedb_data").open_table("bank_documents")
    doc_year_map = build_document_year_map(table)

    recorded = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    todo = [q for _, _, q in CASES if not recorded.get(q, {}).get("terms")]
    print(f"{len(recorded)} already recorded, {len(todo)} to do")

    for i, q in enumerate(todo, 1):
        # app.py translates the routed search query (year words removed), not the raw question
        _, _, _, search_query = route_query(q, doc_year_map)
        terms = expand_query_crosslingual(search_query, client)
        recorded[q] = {"search_query": search_query, "terms": terms}
        json.dump(recorded, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"[{i}/{len(todo)}] {'ok   ' if terms else 'EMPTY'} {q[:60]}", flush=True)
        if i < len(todo):
            time.sleep(PAUSE_SECONDS)

    empty = [q for q, v in recorded.items() if not v.get("terms")]
    print(f"done: {len(recorded) - len(empty)} recorded, {len(empty)} empty (re-run to retry those)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
