"""
Retrieval regression test: checks what the LLM would SEE for each test question.
Uses the real production code in core/ and never calls Groq (no tokens are spent).

Usage (from the project root):
    python tests/run_eval.py                 # run and compare with tests/baseline_results.json
    python tests/run_eval.py --save-baseline # run and store the result as the new baseline
    python tests/run_eval.py --expansion     # replay the Groq query translations recorded in
                                             # tests/expansions.json (= real app behaviour, 0 tokens);
                                             # compared with tests/baseline_results_expansion.json
Run BOTH modes before accepting a change.

Exit code 1 if any question that passed in the baseline no longer passes (a regression).

Grades:
    PASS    answer text is inside the LLM context, from the expected document
    PARTIAL expected document was retrieved, but the answer text did not reach the context
    STALE   answer only came from an OLDER version of the document
    CARD    a clarification card was shown instead of an answer
    FAIL    answer not in the context at all
"""
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import lancedb
from sentence_transformers import SentenceTransformer
from core import build_document_year_map, hybrid_search, detect_query_disambiguation
from core.context import route_query, search_for_question, build_page_context, plan_page_request
from core.routing import get_directive_for_page
from eval_cases import FAMILIES, CASES, BEHAVIOUR

EXPANSION_MODE = "--expansion" in sys.argv
SUFFIX = "_expansion" if EXPANSION_MODE else ""
BASELINE = os.path.join(ROOT, "tests", f"baseline_results{SUFFIX}.json")
LATEST = os.path.join(ROOT, "tests", f"latest_results{SUFFIX}.json")
EXPANSIONS_FILE = os.path.join(ROOT, "tests", "expansions.json")
EXPANSIONS = json.load(open(EXPANSIONS_FILE, encoding="utf-8")) if (EXPANSION_MODE and os.path.exists(EXPANSIONS_FILE)) else {}
if EXPANSION_MODE and not EXPANSIONS:
    sys.exit("No tests/expansions.json yet: run python tests/record_expansions.py first.")

table = lancedb.connect("./lancedb_data").open_table("bank_documents")
model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
doc_year_map = build_document_year_map(table)


def build_context(question):
    """Same sequence as app.py, with the UI defaults (all categories, all documents).
    Default mode: no query translation. --expansion: the recorded Groq translation for this question."""
    matched_years, effective_doc, _, search_query = route_query(question, doc_year_map)
    page_plan = plan_page_request(question, effective_doc, doc_year_map, table)
    if page_plan and page_plan[0] == "pages":
        results, is_amb, info = page_plan[1], False, None
    elif page_plan and page_plan[0] == "card":
        results, is_amb, info = [], True, page_plan[1]
    else:
        translated = EXPANSIONS.get(question, {}).get("terms", "") if EXPANSION_MODE else ""
        results = search_for_question(search_query, table, model, translated, effective_doc, matched_years, doc_year_map, top_k=8)
        is_amb, info = detect_query_disambiguation(question, results, selected_cat="all", table=table)
    if is_amb and info:
        return {"card": info, "context": "", "pages": [], "results": [(r["source"], int(r["page"])) for r in results]}
    context, page_map = build_page_context(results, table)
    return {"card": None, "context": context, "pages": [(s, int(p)) for s, p in page_map.keys()],
            "results": [(r["source"], int(r["page"])) for r in results]}


def grade(family, res):
    doc_re, ans_re, family_re = FAMILIES[family]
    if res["card"]:
        return "CARD", res["card"].get("type")
    answer_pages, stale_pages = [], []
    for part in re.split(r"\n(?=\[कागजात: )", res["context"]):
        m = re.match(r"\s*\[कागजात: ([^|]+) \| पृष्ठ: (\d+)", part)
        if not m:
            continue
        src, pg = m.group(1).strip(), int(m.group(2))
        # PDF text breaks lines mid-sentence; compare answers with whitespace collapsed
        part = re.sub(r"\s+", " ", part)
        if re.search(doc_re, src):
            if re.search(ans_re, part, re.S):
                answer_pages.append(f"{src}:{pg}")
        elif re.search(family_re, src) and re.search(ans_re, part, re.S):
            stale_pages.append(f"{src}:{pg}")
    if answer_pages:
        return "PASS", ",".join(answer_pages)
    if stale_pages:
        return "STALE", ",".join(stale_pages)
    retrieved = [f"{s}:{p}" for s, p in res["results"] if re.search(doc_re, s)]
    if retrieved:
        return "PARTIAL", "retrieved " + ",".join(retrieved[:3])
    return "FAIL", "top: " + ",".join(f"{s}:{p}" for s, p in (res["pages"] or res["results"])[:3])


def main():
    save = "--save-baseline" in sys.argv
    out = {"cases": [], "behaviour": []}
    for family, style, q in CASES:
        r = build_context(q)
        status, note = grade(family, r)
        out["cases"].append({"family": family, "style": style, "q": q, "status": status, "note": note,
                             "pages": r["pages"], "ctx_chars": len(r["context"])})
    for q, expect in BEHAVIOUR:
        r = build_context(q)
        card = r["card"]
        got = "card" if card else "answer"
        option_checks = []
        # Simulate clicking each chapter option: its pages must belong to the directive it names.
        for opt in (card or {}).get("options", []):
            m = re.search(r"निर्देशन नं\. ?([0-9]+)$", opt.get("query", ""))
            if not m:
                continue
            want = int(m.group(1))
            clicked = build_context(opt["query"])
            owners = [get_directive_for_page(p, s) for s, p in clicked["pages"] if "unified" in s.lower()]
            inside = sum(1 for o in owners if o and o[0] == want)
            option_checks.append({"option": opt["label"], "directive": want,
                                  "pages_in_directive": f"{inside}/{len(owners)}"})
        out["behaviour"].append({"q": q, "expect": expect, "got": got,
                                 "card_type": card.get("type") if card else None,
                                 "options": [o["label"] for o in card["options"]] if card else [],
                                 "option_checks": option_checks,
                                 "pages": r["pages"][:3]})

    json.dump(out, open(LATEST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    counts = Counter(c["status"] for c in out["cases"])
    print(f"Questions: {len(out['cases'])}  " + "  ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    bad_behaviour = [b for b in out["behaviour"] if b["expect"] and b["expect"] != b["got"]]
    for b in out["behaviour"]:
        flag = "  " if not b["expect"] or b["expect"] == b["got"] else "!!"
        extra = f"{b['card_type']}: {b['options']}" if b["card_type"] else f"pages {b['pages']}"
        print(f" {flag} [{b['got']:6s}] {b['q'][:45]:45s} {extra[:150]}")
        for oc in b.get("option_checks", []):
            print(f"        click -> directive {oc['directive']}: {oc['pages_in_directive']} context pages inside it | {oc['option'][:70]}")

    if save:
        json.dump(out, open(BASELINE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"Saved as baseline: {BASELINE}")
        return 0
    if not os.path.exists(BASELINE):
        print("No baseline yet; run with --save-baseline first.")
        return 0

    base = {(c["family"], c["style"], c["q"]): c for c in json.load(open(BASELINE, encoding="utf-8"))["cases"]}
    regressions = 0
    for c in out["cases"]:
        b = base.get((c["family"], c["style"], c["q"]))
        if not b or b["status"] == c["status"]:
            continue
        if b["status"] == "PASS":
            regressions += 1
            tag = "REGRESSED"
        else:
            tag = "IMPROVED " if c["status"] == "PASS" else "CHANGED  "
        print(f"  {tag} {c['family']:9s} {c['style']:7s} {b['status']} -> {c['status']} | {c['q'][:60]}")
    base_pass = sum(1 for b in base.values() if b["status"] == "PASS")
    print(f"PASS: baseline {base_pass} -> now {counts.get('PASS', 0)}; regressions: {regressions}; "
          f"behaviour mismatches: {len(bad_behaviour)}")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
