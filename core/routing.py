"""
Fiscal year detection, multi-year query parsing, and document auto-routing engine.
"""

import re

PREETI_NUM_MAP = {'!': '1', '@': '2', '#': '3', '$': '4', '%': '5', '^': '6', '&': '7', '*': '8', '(': '9', ')': '0'}
NEP_TO_ARABIC = {'०': '0', '१': '1', '२': '2', '३': '3', '४': '4', '५': '5', '६': '6', '७': '7', '८': '8', '९': '9'}
ARABIC_TO_NEP = {v: k for k, v in NEP_TO_ARABIC.items()}

NEPALI_MONTHS_MAP = {
    'बैशाख': 1, 'वैशाख': 1, 'baisakh': 1, 'baishakh': 1,
    'जेठ': 2, 'ज्येष्ठ': 2, 'jestha': 2, 'jeth': 2,
    'असार': 3, 'आषाढ': 3, 'ashad': 3, 'asar': 3,
    'साउन': 4, 'श्रावण': 4, 'shrawan': 4, 'saun': 4,
    'भदौ': 5, 'भाद्र': 5, 'bhadra': 5, 'bhadau': 5,
    'असोज': 6, 'आश्विन': 6, 'asoj': 6, 'ashwin': 6,
    'कात्तिक': 7, 'कार्तिक': 7, 'kartik': 7,
    'मंसिर': 8, 'मङ्सिर': 8, 'मार्ग': 8, 'mangsir': 8,
    'पुस': 9, 'पौष': 9, 'poush': 9, 'pus': 9,
    'माघ': 10, 'magh': 10,
    'फागुन': 11, 'फाल्गुन': 11, 'falgun': 11, 'fagun': 11,
    'चैत': 12, 'चैत्र': 12, 'chaitra': 12, 'chait': 12
}

def parse_nepali_date(query: str):
    """Parses Bikram Sambat dates in numeric YYYY/MM/DD or textual YYYY Month DD format."""
    q = query.lower()
    norm_q = "".join(NEP_TO_ARABIC.get(c, c) for c in q)
    m1 = re.search(r'\b(20[5-9][0-9])[/-](0?[1-9]|1[0-2])[/-](0?[1-9]|[12][0-9]|3[0-2])\b', norm_q)
    if m1:
        return int(m1.group(1)), int(m1.group(2)), int(m1.group(3))
    for mname, mnum in NEPALI_MONTHS_MAP.items():
        pat = rf'\b(20[5-9][0-9])\s+{re.escape(mname)}\s+(0?[1-9]|[12][0-9]|3[0-2])\b'
        m2 = re.search(pat, norm_q)
        if m2:
            return int(m2.group(1)), mnum, int(m2.group(2))
    return None

def extract_target_directive_number(query: str) -> int | None:
    """Extracts explicit directive number requested by the user, e.g. Directive 2, निर्देशन नं. २, Directive 17."""
    m = re.search(r'\b(?:directive|निर्देशन|lgb\]\{zg)\s*(?:नं\.?|no\.?|number)?\s*([०-९0-9]+)\b', query, re.IGNORECASE)
    if m:
        num_str = "".join(NEP_TO_ARABIC.get(ch, ch) for ch in m.group(1))
        try:
            val = int(num_str)
            if 1 <= val <= 50:
                return val
        except Exception:
            pass
    return None

_PDF_LAYOUT_CACHE = {}
_DIRECTIVE_TITLE_CACHE = {}

# Directive heading, e.g. Preeti "O=k|f=lgb]{zg g+= @÷)*@", "c=k|f= lgb]{zg g+= %÷)*!" or Unicode "इ.प्रा. निर्देशन नं. १७/०८२"
_DIRECTIVE_HEADING_RE = re.compile(r'(?:[cO]=k\|f=\s*lgb\]\{zg|[अइ]\.प्रा\.\s*निर्देशन|lgb\]\{zg|निर्देशन)\s*(?:g\+=|नं\.?)\s*([!@#$%\^&*()०-९0-9]+)\s*[÷/]\s*([!@#$%\^&*()०-९0-9]+)')
# Schedules section = Part "ख" / Part 2 ("खण्ड ख" page headers, "खण्ड–२ (अनुसूचीहरु)" cover).
# Preeti: "v08 ævÆ" / "v08–@". Part "क" ("v08 æsÆ") is the directives themselves and must NOT match.
# (A clause reference such as "खण्ड (२) बमोजिम" in body text must not match either.)
_ANNEX_PAGE_RE = re.compile(
    r'(?m)^[ \t]*(?:v08\s*æ\s*v\s*Æ|खण्ड\s*["\'æ]?\s*ख\b)'
    r'|(?:v08\s*[–\-]\s*@|खण्ड\s*[–\-]\s*२)\s*\n?\s*[-(]?\s*(?:cg\';"rL|अनुसूची)'
)
# Which directive a schedule belongs to:
#   "इ.प्रा.निर्देशन नं. १/०८२ सँग सम्बन्धित अनुसूची" (block heading) or "अनुसूची नं. १.१" / "अनुसूची–९.३"
_ANNEX_BLOCK_RE = re.compile(r'(?:lgb\]\{zg|निर्देशन)\s*(?:g\+=|नं\.?)\s*([!@#$%\^&*()०-९0-9]+)\s*[÷/][^\n]{0,30}?(?:;DaGwLt|;DalGwt|सम्बन्धि?त)')
_ANNEX_NUMBER_RE = re.compile(r'(?:cg\';"rL|अनुसूची)\s*(?:g\+=|नं\.?)?\s*[–\-]?\s*([!@#$%\^&*()०-९0-9]{1,2})\s*[=.]\s*[!@#$%\^&*()०-९0-9]')


def _to_int(raw: str):
    try:
        return int("".join(PREETI_NUM_MAP.get(c, NEP_TO_ARABIC.get(c, c)) for c in raw))
    except Exception:
        return None


def get_directive_layout(pdf_filename: str) -> dict:
    """
    Reads the structure of a directive PDF straight from the document (no hardcoding):
      ranges      {directive_no: (first_page, last_page)} of the directive's main text
      annex_start first page of the schedules section (None if the PDF has none)
      annex_owner {page: directive_no} for schedule pages whose owning directive is marked
    Cached in memory after the first call.
    """
    if pdf_filename in _PDF_LAYOUT_CACHE:
        return _PDF_LAYOUT_CACHE[pdf_filename]
    empty = {"ranges": {}, "annex_start": None, "annex_owner": {}}

    import os
    pdf_path = os.path.join("File_System", pdf_filename)
    if not os.path.exists(pdf_path):
        pdf_path = pdf_filename
    if not os.path.exists(pdf_path):
        return empty

    try:
        import pymupdf
        doc = pymupdf.open(pdf_path)
        n_pages = len(doc)
        directive_starts = {}
        annex_start = None
        annex_owner = {}
        current_owner = None
        for page_idx in range(n_pages):
            page_no = page_idx + 1
            text = doc[page_idx].get_text("text")
            head = text.lstrip()[:400]

            if annex_start is None:
                m = _DIRECTIVE_HEADING_RE.search(head)
                if m:
                    num = _to_int(m.group(1))
                    if num and 1 <= num <= 50 and num not in directive_starts:
                        directive_starts[num] = page_no
                # The schedules section only counts once the directives themselves have started
                if directive_starts and _ANNEX_PAGE_RE.search(head):
                    annex_start = page_no
                    continue

            if annex_start is not None:
                block = _ANNEX_BLOCK_RE.search(text[:800])
                number = _ANNEX_NUMBER_RE.search(text[:800])
                found = _to_int(block.group(1)) if block else (_to_int(number.group(1)) if number else None)
                if found and found in directive_starts:
                    current_owner = found
                if current_owner:
                    annex_owner[page_no] = current_owner

        last_main_page = (annex_start - 1) if annex_start else n_pages
        ranges = {}
        sorted_dirs = sorted(directive_starts.items(), key=lambda x: x[1])
        for i, (d_num, start_pg) in enumerate(sorted_dirs):
            end_pg = sorted_dirs[i + 1][1] - 1 if i + 1 < len(sorted_dirs) else last_main_page
            ranges[d_num] = (start_pg, end_pg)

        layout = {"ranges": ranges, "annex_start": annex_start, "annex_owner": annex_owner}
        _PDF_LAYOUT_CACHE[pdf_filename] = layout
        return layout
    except Exception:
        return empty


def get_directive_ranges_for_pdf(pdf_filename: str) -> dict[int, tuple[int, int]]:
    """Page ranges of each directive's main text (schedules excluded), discovered from the PDF."""
    return get_directive_layout(pdf_filename)["ranges"]


def is_schedule_page(page, pdf_filename: str) -> bool:
    """True if the page lies in the PDF's schedules section (अनुसूची / forms / formats)."""
    try:
        start = get_directive_layout(pdf_filename)["annex_start"]
        return bool(start) and int(page) >= start
    except Exception:
        return False


def split_glued_words(text: str) -> str:
    """Separates an abbreviation typed straight into a word: "ALMpolicy" -> "ALM policy"."""
    return re.sub(r'\b([A-Z]{2,6})([a-z]{3,})\b', r'\1 \2', text or "")


def to_devanagari_digits(n) -> str:
    return "".join(ARABIC_TO_NEP.get(c, c) for c in str(n))


def get_directive_title(pdf_filename: str, directive_no: int, table=None) -> str:
    """
    Official title of a directive, read from the heading on its first page in the indexed text
    (e.g. "अनिवार्य मौज्दात/वैधानिक तरलता सम्बन्धी व्यवस्था"). Empty string if unavailable.
    """
    key = (pdf_filename, directive_no)
    if key in _DIRECTIVE_TITLE_CACHE:
        return _DIRECTIVE_TITLE_CACHE[key]
    title = ""
    rng = get_directive_ranges_for_pdf(pdf_filename).get(directive_no)
    if rng and table is not None:
        try:
            from core.preeti import decode_preeti_text
            recs = table.search().where(f"source = '{pdf_filename}' AND page = {rng[0]}").select(["text"]).to_pandas()
            text = decode_preeti_text("\n".join(recs["text"].tolist()))
            m = re.search(r'निर्देशन\s*नं\.?\s*[०-९0-9]+\s*/\s*[०-९0-9]+\s*', text)
            if m:
                rest = text[m.end():m.end() + 300]
                lines = [ln.strip() for ln in rest.split("\n") if ln.strip()]
                if lines:
                    title = lines[0]
                    # Titles may wrap onto a second line; stop at the conventional ending "व्यवस्था"
                    if "व्यवस्था" not in title and len(lines) > 1 and len(title) + len(lines[1]) < 110:
                        title = f"{title} {lines[1]}"
                    # cut at the whole word "व्यवस्था" (not inside "व्यवस्थापन…", as in Directive 5)
                    end = re.search(r"व्यवस्था(?![ऀ-ॿ])", title)
                    if end:
                        title = title[:end.end()]
                    title = title[:110].strip()
        except Exception:
            title = ""
    if table is not None:
        _DIRECTIVE_TITLE_CACHE[key] = title
    return title


def get_directive_for_page(page, pdf_filename: str) -> tuple[int, bool] | None:
    """(directive_no, is_schedule_page) for a page, or None if the page belongs to no directive."""
    try:
        p_val = int(page)
    except Exception:
        return None
    layout = get_directive_layout(pdf_filename)
    if layout["annex_start"] and p_val >= layout["annex_start"]:
        owner = layout["annex_owner"].get(p_val)
        return (owner, True) if owner else None
    for d_num, (p_start, p_end) in layout["ranges"].items():
        if p_start <= p_val <= p_end:
            return d_num, False
    return None


def get_unified_directive_for_page(page: int, pdf_filename: str = "Unified_directive_2082.pdf", table=None) -> tuple[int, str] | None:
    """
    Directive number and a context label for a page, e.g.
      (13, "निर्देशन नं. १३: अनिवार्य मौज्दात/वैधानिक तरलता सम्बन्धी व्यवस्था")
      (1,  "अनुसूची (निर्देशन नं. १: न्यूनतम पुँजीकोष सम्बन्धी व्यवस्था)")   for a schedule page
    """
    found = get_directive_for_page(page, pdf_filename)
    if not found:
        try:
            layout = get_directive_layout(pdf_filename)
            if layout["annex_start"] and int(page) >= layout["annex_start"]:
                return 0, "अनुसूची"
        except Exception:
            pass
        return None
    d_num, is_schedule = found
    title = get_directive_title(pdf_filename, d_num, table)
    label = f"निर्देशन नं. {to_devanagari_digits(d_num)}" + (f": {title}" if title else "")
    return d_num, (f"अनुसूची ({label})" if is_schedule else label)

def detect_document_years(filename: str, sample_text: str = "") -> set:
    """
    Detects all official fiscal or calendar years covered by a document.
    Distinguishes real years from phone numbers, P.O. Box, registration numbers.
    Supports multi-year documents (e.g. 2079/80, 2022-23).
    """
    years = set()

    # 1. From Filename
    for m in re.finditer(r'(20[5-9][0-9]|20[0-4][0-9])', filename):
        years.add(int(m.group(1)))

    # 2. Preeti Cover Shift Glyphs (Anchor: follows 'निर्देशन' or cover title)
    for preeti_m in re.finditer(r'@\)([&*][!@#$%\^&*()०-९0-9])', sample_text):
        decade_code = preeti_m.group(1)[0]
        unit_code = preeti_m.group(1)[1]
        decade = '7' if decade_code == '&' else '8'
        unit = PREETI_NUM_MAP.get(unit_code, NEP_TO_ARABIC.get(unit_code, unit_code))
        try:
            val = int(f"20{decade}{unit}")
            if 2050 <= val <= 2100:
                years.add(val)
        except Exception:
            pass

    # 3. Multi-year Devanagari ranges (e.g. २०७९/८० or आर्थिक वर्ष २०८०/८१)
    for m in re.finditer(r'२०([७८][०-९])(?:/([०-९]{2}))?', sample_text):
        decade_unit = "".join(NEP_TO_ARABIC.get(c, c) for c in m.group(1))
        y1 = int(f"20{decade_unit}")
        if 2050 <= y1 <= 2100:
            years.add(y1)
        if m.group(2):
            unit2 = "".join(NEP_TO_ARABIC.get(c, c) for c in m.group(2))
            y2 = int(f"20{unit2}")
            if 2050 <= y2 <= 2100:
                years.add(y2)

    # 4. Multi-year English ranges (e.g. 2023/24, 2022-23)
    for m in re.finditer(r'\b(20[12][0-9])[/-]([0-9]{2})\b', sample_text):
        y1 = int(m.group(1))
        y2 = int(str(y1)[:2] + m.group(2))
        years.add(y1)
        years.add(y2)

    # 5. Standalone English / Devanagari with Regulatory Anchors (rejects phone numbers, fax, PO Box)
    anchored_matches = re.finditer(
        r'(?:directive|circular|report|fiscal\s*year|निर्देशन|परिपत्र|प्रतिवेदन|संवत्|मिति)\s*[,:\s]*([०-९\d]{4})',
        sample_text,
        re.IGNORECASE
    )
    for m in anchored_matches:
        raw = m.group(1)
        arabic = "".join(NEP_TO_ARABIC.get(c, c) for c in raw)
        try:
            val = int(arabic)
            if 2050 <= val <= 2100 or 1990 <= val <= 2050:
                years.add(val)
        except Exception:
            pass

    return years

def extract_query_years(query: str, available_years: set = None) -> set:
    """
    Extracts all legitimate target regulatory years from user query.
    Rejects:
    - Currency amounts (e.g. '2000 rupees', 'Rs. 2500', 'fee 2000')
    - Standalone numbers not matching any active corpus document year
    - Non-year numbers (e.g. clause numbers, branch codes)
    """
    if not query:
        return set()

    import os
    if available_years is None or not available_years:
        available_years = set()
        if os.path.exists("File_System"):
            for f in os.listdir("File_System"):
                for m in re.finditer(r'(20[5-9][0-9]|20[0-4][0-9])', f):
                    available_years.add(int(m.group(1)))
        if not available_years:
            available_years = {int(m.group(1)) for m in re.finditer(r'\b(20[5-9][0-9]|20[0-4][0-9])\b', query)}

    found_years = set()

    # 0. Check Specific Nepali Date Formats (e.g. 2082/2/12, 2082-02-12, or 2082 jestha 12)
    dt = parse_nepali_date(query)
    if dt:
        yr = dt[0]
        if yr in available_years:
            found_years.add(yr)

    # 1. Check Devanagari year ranges (e.g. २०७९/८०, २०८०, or Gregorian २०२४, २०२५)
    dev_ranges = re.finditer(r'२०([०-९]{2})(?:/([०-९]{2}))?(?![/-][०-९])', query)
    for m in dev_ranges:
        decade_unit = "".join(NEP_TO_ARABIC.get(c, c) for c in m.group(1))
        y1 = int(f"20{decade_unit}")
        if m.group(2):
            unit2 = "".join(NEP_TO_ARABIC.get(c, c) for c in m.group(2))
            y2 = int(f"20{unit2}")
            # Slash range YYYY/YY always targets the closing publication year y2
            if y2 in available_years:
                found_years.add(y2)
            elif y1 in available_years:
                found_years.add(y1)
        else:
            if y1 in available_years:
                found_years.add(y1)

    # 2. Check English year ranges (e.g. 2079/80, 2023/24, 2024/25)
    en_ranges = re.finditer(r'\b(20[5-9][0-9]|20[0-4][0-9])[/-]([0-9]{2})\b(?![/-]\d)', query)
    for m in en_ranges:
        y1 = int(m.group(1))
        y2 = int(str(y1)[:2] + m.group(2))
        # Slash range YYYY/YY always targets the closing publication year y2
        if y2 in available_years:
            found_years.add(y2)
        elif y1 in available_years:
            found_years.add(y1)

    # 3. Check standalone English 4-digit years
    standalone_candidates = re.finditer(r'\b(20[5-9][0-9]|20[0-4][0-9])\b', query)
    for m in standalone_candidates:
        start_idx, end_idx = m.start(), m.end()

        # Reject if adjacent to '/' or '-' (which means it's part of a fiscal year range e.g. 2024/25)
        if (start_idx > 0 and query[start_idx-1] in ['/', '-']) or (end_idx < len(query) and query[end_idx] in ['/', '-']):
            continue

        candidate = int(m.group(1))

        # Check if preceded by currency or quantity terms (e.g. "Rs 2000", "रु २०००", "deposit of 2000")
        pre_ctx = query[max(0, start_idx - 15):start_idx].lower()
        post_ctx = query[end_idx:min(len(query), end_idx + 15)].lower()

        if re.search(r'(?:रु\.?|रु|rs\.?|rs|npr|रुपैयाँ|रुपैंया|rupees)\s*$', pre_ctx):
            continue
        if re.search(r'^\s*(?:रु\.?|रु|rs\.?|rs|npr|रुपैयाँ|रुपैंया|rupees|हजार|लाख)', post_ctx):
            continue

        # If it's a known document year in the corpus, add it
        if candidate in available_years:
            found_years.add(candidate)

    return found_years

def clean_query_for_search(query: str, matched_years: set) -> str:
    """
    Cleans routing noise ONLY for years that actually matched an active document.
    Leaves amounts, random numbers, and unknown numbers completely untouched.
    """
    if not matched_years or len(matched_years) > 1:
        return query

    # If the query contains a specific date (e.g. 2082/2/12 or 2082 jestha 12), preserve the date intact!
    if re.search(r'\b20[5-9][0-9][/-]\d{1,2}[/-]\d{1,2}\b', query) or any(m in query.lower() for m in NEPALI_MONTHS_MAP):
        return query

    yr = list(matched_years)[0]
    yr_short = str(yr)[2:]
    cleaned = re.sub(
        rf'\b(?:in(?:\s+the)?|of(?:\s+the)?|from|को|अनुसार|बमोजिम)?\s*(?:(?:20\d{{2}}|२०[०-९]{{2}})[/-])?(?:{yr}|{yr_short})\s*(?:directive|circular|report|supervision\s*report|सुपरीवेक्षण\s*प्रतिवेदन|निर्देशन|परिपत्र|प्रतिवेदन)?\b',
        ' ',
        query,
        flags=re.IGNORECASE
    )
    dev_yr_full = "".join(ARABIC_TO_NEP.get(c, c) for c in str(yr))
    dev_yr_short = "".join(ARABIC_TO_NEP.get(c, c) for c in yr_short)
    cleaned = re.sub(
        rf'\b(?:in(?:\s+the)?|of(?:\s+the)?|from|को|अनुसार|बमोजिम)?\s*(?:(?:20\d{{2}}|२०[०-९]{{2}})[/-])?(?:{dev_yr_full}|{dev_yr_short})\s*(?:directive|circular|report|supervision\s*report|सुपरीवेक्षण\s*प्रतिवेदन|निर्देशन|परिपत्र|प्रतिवेदन)?\b',
        ' ',
        cleaned,
        flags=re.IGNORECASE
    )
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned or query

def prioritize_matching_document(target_yr: int, matching_docs: list) -> str:
    """
    Selects the best document when multiple reports cover the target year.
    Prioritizes:
    1. Document with target_yr in filename (e.g. Annual_Report_2024.pdf for 2024)
    2. Primary reporting period over comparative retrospective years.
    """
    if not matching_docs:
        return None
    for doc in matching_docs:
        if str(target_yr) in doc:
            return doc
    return matching_docs[0]

_DOC_YEAR_CACHE = {}

def build_document_year_map(table=None) -> dict:
    """Builds a cached map of document name -> set of detected fiscal/calendar years dynamically."""
    global _DOC_YEAR_CACHE
    if _DOC_YEAR_CACHE:
        return _DOC_YEAR_CACHE
    doc_map = {}
    import os
    if os.path.exists("File_System"):
        try:
            import pymupdf
            for f in os.listdir("File_System"):
                if f.lower().endswith(('.pdf', '.docx', '.txt')):
                    sample_text = ""
                    if f.lower().endswith('.pdf'):
                        try:
                            doc = pymupdf.open(os.path.join("File_System", f))
                            sample_text = " ".join([doc[p].get_text("text") for p in range(min(3, len(doc)))])
                        except Exception:
                            pass
                    doc_map[f] = detect_document_years(f, sample_text)
        except Exception:
            for f in os.listdir("File_System"):
                if f.lower().endswith(('.pdf', '.docx', '.txt')):
                    doc_map[f] = detect_document_years(f)
    if not doc_map and table is not None:
        try:
            df = table.search().select(["source"]).limit(2000).to_pandas()
            for s in df["source"].unique():
                doc_map[s] = detect_document_years(s)
        except Exception:
            pass
    _DOC_YEAR_CACHE = doc_map
    return doc_map
