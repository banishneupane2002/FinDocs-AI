"""
Query routing and LLM context assembly (everything between the user's question and the LLM call).

Kept free of Streamlit so the exact production logic can be exercised by tests/ without a UI
and without any Groq calls.
"""

from core.preeti import decode_preeti_text
from core.routing import (extract_query_years, clean_query_for_search, get_unified_directive_for_page,
                          split_glued_words, to_devanagari_digits)
from core.ingestion import categorize_file

# Total context budget sent to the LLM (protects the Groq tokens-per-minute limit).
MAX_CONTEXT_PAGES = 5
MAX_CONTEXT_CHARS = 8000
# Pages longer than this are trimmed to a window around the matched chunk.
PAGE_WINDOW_CHARS = 2600


def route_query(active_query: str, doc_year_map: dict, selected_doc="All Documents",
                pending_cat=None, category_labels=None):
    """Decides which document(s) a question is scoped to.

    Returns (matched_years, effective_doc, routed_badge, search_query).
    effective_doc is None (search everything), a filename, or a list of filenames.
    """
    category_labels = category_labels or {}
    available_years = set.union(*doc_year_map.values()) if doc_year_map else set()
    matched_years = extract_query_years(active_query, available_years)

    effective_doc = None if selected_doc in ["Auto (AI-Detected Document)", "All Documents"] else selected_doc
    routed_badge = None

    if effective_doc is None:
        target_scope_cat = pending_cat
        if not target_scope_cat:
            q_lower = active_query.lower()
            if any(k in q_lower for k in ["भुक्तानी प्रणाली निर्देशन", "भुक्तानी निर्देशन", "payment directive"]):
                target_scope_cat = "payment"
            elif any(k in q_lower for k in ["सुपरीवेक्षण प्रतिवेदन", "वार्षिक प्रतिवेदन", "supervision report", "annual report"]):
                target_scope_cat = "report"
            elif any(k in q_lower for k in ["एकीकृत निर्देशन", "unified directive"]):
                target_scope_cat = "unified"

        if target_scope_cat:
            cat_matched_docs = [d for d in doc_year_map.keys() if categorize_file(d) == target_scope_cat]
            if cat_matched_docs:
                effective_doc = cat_matched_docs if len(cat_matched_docs) > 1 else cat_matched_docs[0]
                routed_badge = f"Scoped to {category_labels.get(target_scope_cat, target_scope_cat)}"

    # Fiscal Year Auto-Routing: lock scope to the primary documents of the requested year
    if len(matched_years) == 1:
        target_yr = list(matched_years)[0]
        candidate_pool = effective_doc if isinstance(effective_doc, (list, set, tuple)) else ([effective_doc] if effective_doc else list(doc_year_map.keys()))
        matching_in_year = [d for d in candidate_pool if target_yr in doc_year_map.get(d, set())]
        primary_matching = [d for d in matching_in_year if str(target_yr) in d]
        docs_for_year = primary_matching if primary_matching else matching_in_year
        if docs_for_year:
            effective_doc = docs_for_year if len(docs_for_year) > 1 else docs_for_year[0]
            doc_names_str = ", ".join(f"`{d}`" for d in (docs_for_year if isinstance(docs_for_year, list) else [docs_for_year]))
            routed_badge = f"Auto-routed to FY {target_yr} ({doc_names_str})"
    elif len(matched_years) > 1:
        yrs_str = ", ".join(str(y) for y in sorted(matched_years))
        routed_badge = f"Comparative Multi-Year Query (analyzing across years: {yrs_str})"

    search_query = clean_query_for_search(active_query, matched_years) if effective_doc else active_query
    if not search_query.strip():
        search_query = active_query
    search_query = split_glued_words(search_query)   # "ALMpolicy" -> "ALM policy"
    return matched_years, effective_doc, routed_badge, search_query


def search_for_question(search_query: str, table, model, translated_terms: str, effective_doc,
                        matched_years: set, doc_year_map: dict, top_k: int = 8) -> list:
    """Runs the hybrid search. A comparison across several years ("2081 and 2082") is searched once
    PER YEAR, inside that year's own documents, and the results are alternated, so every year gets
    pages. (Searched together, the recency preference let the newest year crowd out the others.)"""
    from core.search import hybrid_search
    if len(matched_years) > 1 and effective_doc is None:
        import re
        # Each per-year search already knows its year: drop the years and comparison words
        # ("compare", "between", "vs", "तुलना") so they do not add noise to the search.
        core_query = search_query
        for yr in matched_years:
            core_query = re.sub(rf"(?:20\d\d[/-])?{yr}|{to_devanagari_digits(yr)}", " ", core_query)
        core_query = re.sub(r"(?i)\b(?:compare|comparison|between|versus|vs\.?|year|years|and|of)\b|तुलना|बीच|र\b",
                            " ", core_query)
        core_query = re.sub(r"\s+", " ", core_query).strip() or search_query
        per_year = []
        for yr in sorted(matched_years):
            covering = [d for d, yrs in doc_year_map.items() if yr in yrs]
            primary = [d for d in covering if str(yr) in d]
            docs = primary or covering
            if docs:
                per_year.append(hybrid_search(core_query, table, model, translated_terms=translated_terms,
                                              selected_doc=docs, top_k=max(2, top_k // len(matched_years))))
        if per_year:
            merged, seen = [], set()
            for i in range(max(len(r) for r in per_year)):
                for r in per_year:
                    if i < len(r):
                        key = (r[i]["source"], r[i]["page"])
                        if key not in seen:
                            seen.add(key)
                            merged.append(r[i])
            return merged
    return hybrid_search(search_query, table, model, translated_terms=translated_terms,
                         selected_doc=effective_doc, top_k=top_k)


def interleave_multi_year(results: list, matched_years: set, doc_year_map: dict) -> list:
    """For comparative multi-year questions, alternate results across the matched documents."""
    if len(matched_years) <= 1:
        return results
    target_docs = set()
    for yr in matched_years:
        for d, yrs in doc_year_map.items():
            if yr in yrs:
                target_docs.add(d)
    if not target_docs:
        return results
    by_doc = {d: [] for d in target_docs}
    for item in results:
        if item['source'] in by_doc:
            by_doc[item['source']].append(item)
    interleaved = []
    for i in range(3):
        for d in sorted(by_doc.keys()):
            if i < len(by_doc[d]):
                interleaved.append(by_doc[d][i])
    return interleaved or results


def join_chunks_without_overlap(chunks: list) -> str:
    """Joins a page's chunks, dropping the text each chunk repeats from the previous one.

    INGEST.PY overlaps consecutive chunks by up to ~250 characters so clauses are never cut in
    half. Joining them naively repeats that overlap (~20% of a long page), which wastes the LLM
    context budget and pushed long pages over the window limit, cutting the answer out.
    """
    if not chunks:
        return ""
    joined = chunks[0]
    for chunk in chunks[1:]:
        overlap = 0
        for n in range(min(len(chunk), 400), 20, -1):
            if joined.endswith(chunk[:n]):
                overlap = n
                break
        joined += "\n" + chunk[overlap:]
    return joined


def load_page_text(live_table, source: str, page) -> str:
    """Reconstructs a page's text from its chunks (overlap removed)."""
    page_records = live_table.search().where(f"source = '{source}' AND page = {page}").select(["text"]).to_pandas()
    return join_chunks_without_overlap(page_records['text'].tolist())


def build_page_context(results: list, live_table):
    """Expands retrieved chunks to their pages and assembles the context block for the LLM.

    Returns (context_text, full_page_map) where full_page_map maps (source, page) -> excerpt.
    """
    seen_pages = set()
    full_page_context = []
    full_page_map = {}
    total_chars = 0

    for item in results:
        sp = (item['source'], item['page'])
        if sp in seen_pages:
            continue
        seen_pages.add(sp)
        try:
            full_page_text = load_page_text(live_table, item['source'], item['page'])
        except Exception:
            full_page_text = item['text']

        full_page_text = decode_preeti_text(full_page_text)

        # Targeted Clause Windowing: if the page is very long, keep a fixed-size window
        # centred on the matched clause (uses the full window instead of ~1000 characters).
        if len(full_page_text) > PAGE_WINDOW_CHARS:
            chunk_txt = decode_preeti_text(item.get('text', ''))
            pos = full_page_text.find(chunk_txt[:80]) if len(chunk_txt) >= 80 else -1
            if pos != -1:
                mid = pos + len(chunk_txt) // 2
                start = max(0, min(mid - PAGE_WINDOW_CHARS // 2, len(full_page_text) - PAGE_WINDOW_CHARS))
                page_excerpt = full_page_text[start:start + PAGE_WINDOW_CHARS]
            else:
                page_excerpt = full_page_text[:PAGE_WINDOW_CHARS]
        else:
            page_excerpt = full_page_text

        full_page_map[sp] = page_excerpt

        dir_info = get_unified_directive_for_page(item['page'], item['source'], table=live_table) if 'unified' in item['source'].lower() else None
        dir_tag = f" | {dir_info[1]}" if dir_info else ""
        full_page_context.append(f"\n[कागजात: {item['source']} | पृष्ठ: {item['page']}{dir_tag}]:\n{page_excerpt}\n")
        total_chars += len(page_excerpt)
        if len(seen_pages) >= MAX_CONTEXT_PAGES or total_chars >= MAX_CONTEXT_CHARS:
            break

    return "\n".join(full_page_context), full_page_map
