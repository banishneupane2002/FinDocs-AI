"""
Dual-pass cross-lingual hybrid retrieval (Dense Vector + BM25 Full-Text + RRF ranking).
"""

import os
import re
from core.lexicon import extract_meaningful_keywords, BANKING_DOMAIN_LEXICON, normalize_devanagari
from core.preeti import decode_preeti_text
from core.llm import MODELS_TO_TRY
from core.routing import (extract_target_directive_number, get_directive_ranges_for_pdf,
                          get_directive_for_page, get_directive_title, to_devanagari_digits,
                          is_schedule_page, split_glued_words)

# Schedule pages (forms, reporting formats, the English annex frameworks) share vocabulary with
# almost any question and used to crowd out the directive text itself. Unless the question asks
# for a schedule/form, their score is multiplied by this factor (1.0 = no effect).
# 0.7 was chosen with tests/run_eval.py: 0.7, 0.5 and 0.35 gave the same gains, so the gentlest
# one is used; schedule-only answers (e.g. Capital Adequacy Framework risk weights) still pass.
SCHEDULE_PAGE_WEIGHT = 0.7
# Weight of the best-matching translated phrase in keyword search; below the user's own keyword
# search (1.3), so the Groq translation can help a question but never outvote it.
TRANSLATED_PHRASE_WEIGHT = 0.8   # 1.3 -> 0.8 after the diversity-cap change: 47 vs 46/52, 0 regressions (0.5 worse: 45)
_SCHEDULE_INTENT = re.compile(r'अनुसूची|फाराम|ढाँचा|schedule|annex|form\b|forms\b|format|template', re.IGNORECASE)

_TRANSLATION_CACHE = {}

def build_where_filter(doc_spec) -> str | None:
    """Builds a LanceDB SQL WHERE filter based on user selection or auto-routing target."""
    if not doc_spec or doc_spec == "All Documents":
        return None
    if isinstance(doc_spec, (list, set, tuple)):
        doc_list = [str(d) for d in doc_spec]
        if not doc_list:
            return None
        if len(doc_list) == 1:
            return f"source = '{doc_list[0]}'"
        doc_in_str = ", ".join(f"'{d}'" for d in doc_list)
        return f"source IN ({doc_in_str})"
    return f"source = '{doc_spec}'"

def expand_query_crosslingual(q: str, client, cache: dict = None) -> str:
    """Bidirectional cross-lingual query expansion for English & Nepali banking documents."""
    clean_q = q.strip().lower()
    if cache is not None and clean_q in cache:
        return cache[clean_q]
    if clean_q in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[clean_q]

    is_nepali = sum(1 for c in q if '\u0900' <= c <= '\u097f') >= max(len(q.replace(' ', '')), 1) * 0.3
    is_report = bool(re.search(
        r'\b(?:annual\s*report|supervision\s*report|supervision|balance\s*sheet|financial\s*position|financial\s*statement|total\s*assets|total\s*liabilities|commercial\s*bank\s*list|development\s*bank\s*list|growth\s*rate|overall\s*npl|npl\s*ratio|npl\s*percentage|total\s*branch(?:es)?|number\s*of\s*branches|debit\s*cards?|number\s*of\s*customers|mobile\s*banking\s*customers|internet\s*banking\s*customers|total\s*atms?|indicators\s*summary'
        r'|list\s*of\s*(?:finance\s*companies|finance\s*company|fcs|development\s*banks?|dbs?|commercial\s*banks?|cbs?|banks|bfis|institutions)|(?:finance\s*compan(?:y|ies)|development\s*banks?|commercial\s*banks?|fcs?|dbs?|cbs?)\s*list|names?\s*of\s*(?:finance\s*companies|fcs|development\s*banks|commercial\s*banks)|operating\s*finance\s*companies|annex\s*4\.1|annex\s*3\.1|annex\s*1\.1)\b'
        r'|(?:वार्षिक\s*प्रतिवेदन|सुपरीवेक्षण|कुल\s*शाखा|शाखा\s*संख्या|प्रदेश\s*शाखा|शाखा\s*सञ्जाल|निष्कृय\s*कर्जा|खराब\s*कर्जा|ग्राहक\s*संख्या|ग्राहकसंख्या|प्रयोग\s*गर्ने\s*ग्राहक|इन्टरनेट\s*बैंकिङ\s*ग्राहक|मोबाइल\s*बैंकिङ\s*ग्राहक|वित्त\s*कम्पनी(?:हरू)?को\s*सूची|विकास\s*बैंक(?:हरू)?को\s*सूची|वाणिज्य\s*बैंक(?:हरू)?को\s*सूची|बैंक(?:हरू)?को\s*सूची|संस्थाहरूको\s*सूची)',
        q,
        re.IGNORECASE
    ))

    if is_nepali and is_report:
        sys_instruction = (
            "You are a specialized bilingual terminology engine for Nepal Rastra Bank annual supervision reports.\n"
            "The user question is in Nepali seeking statistical data or financial indicators from English Annual Reports.\n"
            "Translate the core banking entities and financial metrics into their official English terminology and table references:\n"
            "- एकीकृत वित्तीय स्थिति / वित्तीय विवरण -> Consolidated Statement of Financial Position, Financial Position, Balance Sheet\n"
            "- विकास बैंक -> Development Banks, DBs\n"
            "- वाणिज्य बैंक -> Commercial Banks, CBs\n"
            "- वित्त कम्पनी -> Finance Companies, FCs\n"
            "- जुलाई / मध्य जुलाई -> Mid-July, July\n"
            "- कुल सम्पत्ति / दायित्व -> Total Assets, Total Liabilities, Equity\n"
            "- इन्टरनेट बैंकिङ प्रयोग गर्ने ग्राहक संख्या -> Internet Banking Customers, DBs\n"
            "- मोबाइल बैंकिङ ग्राहक संख्या -> Mobile Banking Customers\n"
            "- कुल एटीएम संख्या -> Total ATMs, Indicators Summary\n"
            "- डेबिट कार्ड संख्या -> Debit Cards\n"
            "- वञ्चित क्षेत्र कर्जा -> Deprived Sector Lending\n"
            "- आधार दर -> Base Rate\n"
            "- तनाव परीक्षण / स्ट्रेस टेस्टिङ -> Stress Testing, Liquidity Shock\n"
            "- शीघ्र सुधारात्मक कारबाही -> Prompt Corrective Action, PCA\n"
            "- निष्कृय कर्जा / खराब कर्जा -> Non-Performing Loans, NPL, NPL ratio, Gross NPL\n"
            "- कुल शाखा संख्या / शाखा -> Total branches, number of branches, Structure of Financial Sector\n"
            "- प्रदेश अनुसार शाखा / कर्णाली प्रदेश -> Province-wise Branch Network, Karnali Province, DB branches, FC branches\n"
            "- वित्त कम्पनीहरूको सूची -> List of FCs, Finance Companies\n"
            "- नाफा / घाटा -> net profit, net loss\n"
            "Output 3-5 comma-separated official English terms, nothing else."
        )
    elif is_nepali and not is_report:
        sys_instruction = (
            "You are a specialized regulatory terminology engine for Nepal Rastra Bank Unified and Payment Directives.\n"
            "The user question is in Nepali seeking regulatory provisions, limits, and timelines from Nepali directives.\n"
            "Expand key regulatory concepts into their official NRB Devanagari terminology, clause references, and numerical caps:\n"
            "- वालेटबाट बैंक खातामा दैनिक फण्ड ट्रान्सफर सीमा -> वालेटबाट अन्य बैंक खातामा, प्रतिदिन, विद्युतीय वालेट\n"
            "- एजेन्टमार्फत वालेटमा नगद जम्मा -> आधिकारिक प्रतिनिधि, एजेन्ट, नगद जम्मा, प्रतिदिन\n"
            "- एजेन्टमार्फत वालेटबाट नगद झिक्ने सीमा -> आधिकारिक प्रतिनिधि, एजेन्ट, नगद झिक्ने\n"
            "- वालेटमा अधिकतम ओभरनाइट मौज्दात -> ओभरनाइट मौज्दात, निक्षेप बैंक खाता\n"
            "- स्व-घोषणासम्बन्धी व्यवस्था -> सञ्चालक, स्वघोषणा, स्वःघोषणा\n"
            "- कालोसूचीमा परेको एजेन्टको कुलिङ पिरियड -> आधिकारिक प्रतिनिधि, एजेन्ट, कालोसूची, स्वघोषणा\n"
            "- संस्थागत सुशासनसम्बन्धी व्यवस्था -> संस्थागत सुशासन\n"
            "- युएसएसडी भुक्तानी सीमा -> USSD\n"
            "- व्यक्तिगत आवासीय घर कर्जाको अधिकतम सीमा -> व्यक्तिगत आवासीय घर कर्जा, सीमा गणना गर्दा\n"
            "- विफल कारोबार फिर्ता / दाबी फर्छ्यौट -> विफल कारोबार, दाबी फर्छ्यौट, Force Settlement, फिर्ता\n"
            "- सीमा कारोबार र शंकास्पद कारोबार -> सीमा कारोबार, शंकास्पद कारोबार, goAML\n"
            "- पुँजी पर्याप्तता फ्रेमवर्क -> Capital Adequacy Framework, जोखिम तौल\n"
            "- सञ्चालक ऋण -> सञ्चालक कर्जा, लिन पाउने छैन, प्रतिबन्ध\n"
            "Output 3-6 comma-separated official Devanagari terms, nothing else."
        )
    elif not is_nepali and is_report:
        sys_instruction = (
            "You are a specialized banking terminology engine for Nepal Rastra Bank annual supervision reports.\n"
            "The user question is in English seeking statistical data or metrics from English Annual Reports.\n"
            "Expand key entities into their official report table references, section titles, and indicators:\n"
            "- debit cards issued by Development Banks -> Debit Cards, Development Banks, DBs\n"
            "- mobile banking customers in Finance Companies -> Mobile Banking Customers, Finance Companies, FCs\n"
            "- total ATMs across all banks -> Total ATMs, Indicators Summary\n"
            "- NPL ratio of Finance Companies vs Commercial Banks -> NPL ratio, Gross NPL, Non-Performing Loans, Financial Soundness Indicators\n"
            "- total branches -> Total branches, number of branches, Structure of Financial Sector\n"
            "- province-wise branches -> Province-wise Branch Network, Karnali Province, DB branches, FC branches\n"
            "- list of finance companies / finance companies in Nepal -> List of FCs, Finance Companies\n"
            "Output 3-5 comma-separated English terms, nothing else."
        )
    else:
        sys_instruction = (
            "Translate all key banking subjects, services, and regulatory concepts from the question into official Nepal Rastra Bank (NRB) Nepali terms.\n"
            "- wallet -> वालेट (NOT वॉलेट)\n"
            "- banking -> बैंकिङ्ग (NOT बैंकिंग)\n"
            "- payment -> भुक्तानी (NOT पेमेन्ट)\n"
            "- agent -> आधिकारिक प्रतिनिधि, एजेन्ट\n"
            "- cash deposit -> नगद जम्मा\n"
            "- cash withdrawal -> नगद झिक्ने, नगद प्राप्त\n"
            "- blacklisting -> कालोसूची, फुकुवा\n"
            "- watchlist / loan classification / provision -> सूक्ष्म निगरानी, सुक्ष्म निगरानी, कर्जा वर्गीकरण, कर्जा नोक्सानी व्यवस्था\n"
            "- personal guarantee / additional provision -> व्यक्तिगत जमानी\n"
            "- blacklisted borrower loan classification -> कर्जा सूचना केन्द्र, कालोसूचीमा कायम खराब वर्ग वर्गीकरण\n"
            "- CD ratio / credit deposit -> कर्जा निक्षेप अनुपात, Credit to Deposit, हर्जाना, बैंक दर\n"
            "- SLR / CRR / liquidity / cash reserve -> अनिवार्य नगद मौज्दात, वैधानिक तरलता अनुपात\n"
            "- CAR / Capital Adequacy / residential property risk weight -> Capital Adequacy Framework, residential property, mortgages, risk-weighted\n"
            "- deprived sector lending -> विपन्न वर्ग कर्जा\n"
            "- MSME / agriculture lending requirement -> तोकिएका क्षेत्र, कृषि, साना तथा मझौला\n"
            "- personal residential home loan limit -> व्यक्तिगत आवासीय घर कर्जा\n"
            "- single obligor limit / SOL -> एकल ग्राहक कर्जा सीमा, प्राथमिक पुँजी\n"
            "- margin lending / share loan / LTV -> Margin Lending, शेयर धितो कर्जा, मार्जिन कर्जा, बजार मूल्य\n"
            "- CEO age limit -> प्रमुख कार्यकारी अधिकृत\n"
            "- CEO vacancy / appointment -> प्रमुख कार्यकारी अधिकृत, रिक्त पद, पदपूर्ति\n"
            "- director loan -> सञ्चालक कर्जा, लिन पाउने छैन, प्रतिबन्ध\n"
            "- self-declaration -> स्वघोषणा\n"
            "- threshold transaction / TTR -> सीमा कारोबार, TTR, goAML\n"
            "- suspicious transaction / STR -> शंकास्पद कारोबार, STR\n"
            "- blacklisting minimum loan default amount -> कालोसूची, कर्जा सूचना केन्द्र\n"
            "- mobile banking / QR transfer daily limit -> मोबाइल बैंकिङ्ग, क्युआर कोड\n"
            "- bank account to digital wallet transfer -> बैंक खाताबाट वालेट, प्रतिदिन\n"
            "- suspicious activity / SAR -> शंकास्पद गतिविधि, SAR\n"
            "- USSD -> USSD\n"
            "- CCTV / camera / backup -> CCTV, क्यामेरा, ब्याकअप, एटीएम\n"
            "- force settlement -> Force Settlement\n"
            "- simplified KYC -> सरलीकृत ग्राहक पहिचान, मर्चेन्ट, KYC\n"
            "- IBFT / fund transfer -> IBFT, अन्तर बैंक, रकमान्तर\n"
            "- system audit -> System Audit, प्रणाली परीक्षण\n"
            "- overnight balance -> ओभरनाइट मौज्दात, बैंक खाता\n"
            "- debit card / ATM cash withdrawal limit -> कार्डबाट नगद झिक्ने अधिकतम सीमा, डेबिट कार्ड, नगद झिक्ने, एटीएम\n"
            "- contactless -> Contactless, कन्ट्याक्टलेस\n"
            "- blacklisted agent / previously blacklisted agent -> आधिकारिक प्रतिनिधि, एजेन्ट, कालोसूची, स्वघोषणा\n"
            "- NPL ratio / non-performing loan ratio -> NPL ratio, Gross NPL, Non-Performing Loans, Financial Soundness Indicators\n"
            "- total branches / branch count -> Total branches, number of branches, Structure of Financial Sector\n"
            "- threshold and suspicious transaction / TTR and STR -> सीमा कारोबार, TTR, शंकास्पद कारोबार, STR, goAML\n"
            "- real estate loan LTV / home loan LTV -> घरजग्गा तथा रियल स्टेट कर्जा, Loan to Value Ratio, First Home Buyer\n"
            "- failed transaction reversal / refund timeframe -> विफल कारोबार, दाबी फर्छ्यौट, Force Settlement, फिर्ता, Reversal, ATM, POS, QR\n"
            "- wallet to bank transfer limit -> वालेटबाट अन्य बैंक खातामा, विद्युतीय वालेट, अधिकतम सीमा, प्रतिदिन\n"
            "- finance companies letter of credit / LC import -> प्रतितपत्र, Letter of Credit, LC, वाणिज्य बैंकले जमानत तथा प्रतितपत्र जारी, ग वर्गका वित्तीय संस्था\n"
            "- compliance officer / qualification of compliance officer -> व्यवस्थापकीय तहको कार्यान्वयन अधिकारी, Compliance Officer, AML/CFT, योग्यता, एकाघर परिवार\n"
            "- directors meeting allowance / meeting allowance -> सञ्चालक समितिको बैठक, बैठक भत्ता, नियमावलीमा तोकिए बमोजिम, भत्ता तथा सुविधा\n"
            "Return 3-6 comma-separated terms in official script (Devanagari or English as specified), nothing else."
        )

    for model_cand in MODELS_TO_TRY:
        try:
            max_toks = 450 if "gpt-oss" in model_cand else 100
            res = client.chat.completions.create(
                model=model_cand,
                messages=[
                    {"role": "system", "content": sys_instruction},
                    {"role": "user", "content": q}
                ],
                temperature=0.0,
                max_tokens=max_toks
            )
            terms = res.choices[0].message.content.strip()
            if terms:
                _TRANSLATION_CACHE[clean_q] = terms
                if cache is not None:
                    cache[clean_q] = terms
                return terms
        except Exception as e:
            continue
    return ""

def hybrid_search(user_query: str, table, model, translated_terms: str = "", selected_doc = "All Documents", top_k: int = 6) -> list:
    """
    Executes enterprise multi-concept hybrid retrieval combining dense vectors + multi-phrase sparse BM25.
    Scores chunks via Reciprocal Rank Fusion (RRF) with query-intent awareness and prevailing recency boost.
    """
    k_const = 30  # Standard RRF constant
    where_filter = build_where_filter(selected_doc)

    # Query Intent Detection: Financial/Annual/Supervision Reports vs Regulatory Directives
    has_directive_intent = bool(re.search(
        r'\b(?:directive|clause|circular|limit|withdrawal|rules?|provision|guidelines?|eligibility|penalty|fines?|rates?|fees?'
        r'|requirements?|required|must|mandatory|allowed|permitted)\b'
        r'|(?:निर्देशन|परिपत्र|बुँदा|दफा|व्यवस्था|प्रावधान|सीमा|झिक्ने|नोक्सानी|हर्जाना|नियम|शुल्क|ब्याजदर)',
        user_query,
        re.IGNORECASE
    ))

    is_report_query = (not has_directive_intent) and bool(re.search(
        r'\b(?:annual\s*report|supervision\s*report|supervision|balance\s*sheet|financial\s*position|financial\s*statement|total\s*assets|total\s*liabilities|commercial\s*bank\s*list|development\s*bank\s*list|growth\s*rate|overall\s*npl|npl\s*ratio|npl\s*percentage|total\s*branch(?:es)?|number\s*of\s*branches|number\s*of\s*customers|mobile\s*banking\s*customers|internet\s*banking\s*customers|total\s*atms?|indicators\s*summary'
        r'|list\s*of\s*(?:finance\s*companies|finance\s*company|fcs|development\s*banks?|dbs?|commercial\s*banks?|cbs?|banks|bfis|institutions)|(?:finance\s*compan(?:y|ies)|development\s*banks?|commercial\s*banks?|fcs?|dbs?|cbs?)\s*list|names?\s*of\s*(?:finance\s*companies|fcs|development\s*banks|commercial\s*banks)|operating\s*finance\s*companies|annex\s*4\.1|annex\s*3\.1|annex\s*1\.1'
        # financial results only exist in the annual reports
        r'|profits?|loss(?:es)?|earnings|performance)\b'
        r'|(?:वार्षिक\s*प्रतिवेदन|सुपरीवेक्षण|कुल\s*शाखा|शाखा\s*संख्या|प्रदेश\s*शाखा|शाखा\s*सञ्जाल|ग्राहक\s*संख्या|ग्राहकसंख्या|प्रयोग\s*गर्ने\s*ग्राहक|वित्त\s*कम्पनी(?:हरू)?को\s*सूची|विकास\s*बैंक(?:हरू)?को\s*सूची|वाणिज्य\s*बैंक(?:हरू)?को\s*सूची|बैंक(?:हरू)?को\s*सूची|संस्थाहरूको\s*सूची'
        r'|नाफा|घाटा|मुनाफा)',
        user_query,
        re.IGNORECASE
    ))

    def get_doc_year(src: str) -> int:
        ym = re.search(r'(20[78][0-9]|20[12][0-9])', src)
        return int(ym.group(1)) if ym else 0

    # 1. Primary Dense Search (Direct Query Intent)
    d_pri = {}
    q_vec = model.encode(user_query).tolist()
    search_q = table.search(q_vec)
    if where_filter:
        search_q = search_q.where(where_filter)
    for rank, (_, row) in enumerate(search_q.limit(80).to_pandas().iterrows(), 1):
        k = (row['source'], int(row['page']))
        if k not in d_pri:
            d_pri[k] = (rank, row)

    # 1b. Directive Chapter Guided Dense Search (Guarantees target chapter chunks are in candidate pool)
    target_dir_num = extract_target_directive_number(user_query)
    if target_dir_num:
        cand_docs = [selected_doc] if isinstance(selected_doc, str) and selected_doc != "All Documents" else ([d for d in selected_doc] if isinstance(selected_doc, (list, set, tuple)) else ["Unified_directive_2082.pdf", "directive_2082.pdf"])
        for c_doc in cand_docs:
            p_ranges = get_directive_ranges_for_pdf(c_doc)
            if target_dir_num in p_ranges:
                p_start, p_end = p_ranges[target_dir_num]
                try:
                    c_query = table.search(q_vec).where(f"source = '{c_doc}' AND page >= {p_start} AND page <= {p_end}").limit(20)
                    for rank, (_, row) in enumerate(c_query.to_pandas().iterrows(), 1):
                        k = (row['source'], int(row['page']))
                        if k not in d_pri or d_pri[k][0] > rank:
                            d_pri[k] = (rank, row)
                except Exception:
                    pass

    # 2. Translated Dense Search (Cross-Lingual Bridge)
    d_trans = {}
    if translated_terms and translated_terms.strip():
        t_vec = model.encode(translated_terms).tolist()
        search_t = table.search(t_vec)
        if where_filter:
            search_t = search_t.where(where_filter)
        for rank, (_, row) in enumerate(search_t.limit(80).to_pandas().iterrows(), 1):
            k = (row['source'], int(row['page']))
            if k not in d_trans:
                d_trans[k] = (rank, row)

    # 3. Primary Sparse Inverted Index Search (Exact Native Term Matching with Domain Lexicon Expansion)
    s_pri = {}
    kw_pri = extract_meaningful_keywords(user_query)
    q_lower = user_query.lower()
    for lex_k, synonyms in BANKING_DOMAIN_LEXICON.items():
        # English keys match whole words only ("pan" must not fire inside "company")
        hit = (re.search(rf"(?<![a-z0-9]){re.escape(lex_k)}(?![a-z0-9])", q_lower) if lex_k.isascii()
               else lex_k in q_lower)
        if hit or lex_k in kw_pri:
            for syn in synonyms:
                kw_pri.update(extract_meaningful_keywords(syn))

    clean_pri_fts = " ".join([normalize_devanagari(w) for w in kw_pri if len(w) > 1 or w in '०१२३४५६७८९0123456789'])
    if clean_pri_fts.strip():
        try:
            search_fts1 = table.search(clean_pri_fts)
            if where_filter:
                search_fts1 = search_fts1.where(where_filter)
            for rank, (_, row) in enumerate(search_fts1.limit(80).to_pandas().iterrows(), 1):
                k = (row['source'], int(row['page']))
                if k not in s_pri:
                    s_pri[k] = (rank, row)
        except Exception:
            pass

    # 4. Multi-Concept Sparse Search on Translated Terms (handles compound concepts without LLM calls)
    # Each translated phrase is searched separately, but a page only keeps its BEST phrase score,
    # weighted like the user's own keyword search. Previously every phrase hit was ADDED (weight
    # 2.2 each), so 3-6 phrases could outvote the question itself 5-10x and drag English questions
    # (answer in an English schedule) to Nepali chapters. Tuned with tests/run_eval.py --expansion.
    s_trans_scores = {}
    s_trans_rows = {}
    if translated_terms and translated_terms.strip():
        concept_phrases = [p.strip() for p in translated_terms.split(',') if p.strip()]
        for phrase in concept_phrases:
            clean_phrase = phrase.strip()
            fts_candidates = []
            if any(c in clean_phrase for c in '/.-+') or len(clean_phrase.split()) <= 2:
                fts_candidates.append(clean_phrase)
            kw_c = extract_meaningful_keywords(clean_phrase)
            c_fts = " ".join([w for w in kw_c if len(w) > 1 or w in '०१२३४५६७८९0123456789'])
            if c_fts and c_fts not in fts_candidates:
                fts_candidates.append(c_fts)

            for cand in fts_candidates:
                try:
                    s_t = table.search(cand)
                    if where_filter:
                        s_t = s_t.where(where_filter)
                    for rank, (_, row) in enumerate(s_t.limit(20).to_pandas().iterrows(), 1):
                        k = (row['source'], int(row['page']))
                        s_trans_scores[k] = max(s_trans_scores.get(k, 0.0), TRANSLATED_PHRASE_WEIGHT / (k_const + rank))
                        if k not in s_trans_rows:
                            s_trans_rows[k] = row
                except Exception:
                    pass

    # 5. RRF Fusion with Year Recency Boost & Directive-Aware Routing
    target_dir_num = extract_target_directive_number(user_query)
    all_keys = set(d_pri.keys()) | set(d_trans.keys()) | set(s_pri.keys()) | set(s_trans_scores.keys())
    all_sources = [k[0] for k in all_keys]
    bs_years = [get_doc_year(s) for s in all_sources if get_doc_year(s) >= 2050]
    ad_years = [get_doc_year(s) for s in all_sources if 2000 <= get_doc_year(s) < 2050]
    max_bs_year = max(bs_years, default=0)
    max_ad_year = max(ad_years, default=0)

    wants_schedule = bool(_SCHEDULE_INTENT.search(user_query))
    rrf_scores = {}
    for k in all_keys:
        score = 0.0
        row_obj = None

        if k in d_pri:
            score += 0.8 / (k_const + d_pri[k][0])
            row_obj = d_pri[k][1]
        if k in d_trans:
            score += 0.8 / (k_const + d_trans[k][0])
            if row_obj is None:
                row_obj = d_trans[k][1]
        if k in s_pri:
            score += 1.3 / (k_const + s_pri[k][0])
            if row_obj is None:
                row_obj = s_pri[k][1]
        if k in s_trans_scores:
            score += s_trans_scores[k]
            if row_obj is None:
                row_obj = s_trans_rows[k]

        doc_yr = get_doc_year(k[0])
        is_bs = (doc_yr >= 2050)
        if is_report_query:
            if not is_bs and max_ad_year > 0 and doc_yr == max_ad_year:
                score *= 1.60
            elif not is_bs and max_ad_year > 0 and doc_yr == max_ad_year - 1:
                score *= 1.10
            elif is_bs:
                score *= 0.35
        else:
            if is_bs and max_bs_year > 0 and doc_yr == max_bs_year:
                score *= 1.80
            elif is_bs and max_bs_year > 0 and doc_yr == max_bs_year - 1:
                score *= 0.75
            elif is_bs:
                score *= 0.40
            elif has_directive_intent or not (max_ad_year > 0 and doc_yr >= max_ad_year - 1):
                # Report pages are penalised for questions that clearly ask about directive rules
                score *= 0.40
            # else: a neutral question (no directive or report keywords) keeps recent report pages
            # at full weight, e.g. "When was Nepal Bank Limited established?" (answer: annual report)

        # Directive-Aware Chapter Routing: If user specifically asks for Directive X, lock to that chapter dynamically
        if target_dir_num:
            pdf_ranges = get_directive_ranges_for_pdf(k[0])
            if target_dir_num in pdf_ranges:
                d_start, d_end = pdf_ranges[target_dir_num]
                chunk_page = k[1]
                if d_start <= chunk_page <= d_end:
                    score *= 5.0  # Strongly boost the exact target directive chapter
                else:
                    score *= 0.02  # Suppress wrong directive chapters so they never overshadow the target
            else:
                score *= 0.02  # Strongly suppress documents that do not have this directive chapter

        if SCHEDULE_PAGE_WEIGHT != 1.0 and not wants_schedule and is_schedule_page(k[1], k[0]):
            score *= SCHEDULE_PAGE_WEIGHT

        rrf_scores[k] = (score, row_obj)

    sorted_items = sorted(rrf_scores.values(), key=lambda x: x[0], reverse=True)

    # Diversity capping: allow prevailing documents up to top_k slots
    # Non-prevailing older documents get at most 1 slot so they do not crowd out prevailing regulations
    results = []
    if not selected_doc or selected_doc == "All Documents":
        doc_counts = {}
        for score, r in sorted_items:
            if r is not None:
                src = r['source']
                yr = get_doc_year(src)
                is_bs = (yr >= 2050)
                if is_report_query:
                    is_prevailing = (not is_bs and max_ad_year > 0 and yr == max_ad_year)
                else:
                    is_prevailing = (is_bs and max_bs_year > 0 and yr == max_bs_year)
                # 4 (was 3): a 4th page of the CURRENT document beats a page from an older
                # version; e.g. the mobile-banking limits (directive_2082 p21) lost its slot to
                # directive_2078/2079/2080 copies. Chosen with tests/run_eval.py (4, 5, 8 equal).
                max_for_doc = 4 if is_prevailing else 1
                if doc_counts.get(src, 0) < max_for_doc:
                    doc_counts[src] = doc_counts.get(src, 0) + 1
                    r_dict = r.to_dict() if hasattr(r, 'to_dict') else dict(r)
                    results.append(r_dict)
                    if len(results) >= top_k:
                        break

        # Fill any remaining slots if needed
        if len(results) < top_k:
            existing_keys = {(r['source'], r['page']) for r in results}
            for score, r in sorted_items:
                if r is not None:
                    k = (r['source'], r['page'])
                    if k not in existing_keys:
                        existing_keys.add(k)
                        r_dict = r.to_dict() if hasattr(r, 'to_dict') else dict(r)
                        results.append(r_dict)
                        if len(results) >= top_k:
                            break
    else:
        results = [item[1].to_dict() for item in sorted_items[:top_k] if item[1] is not None]

    return results

def extract_cited_sources(response_text: str, retrieved_candidates: list, full_page_map: dict = None, live_table = None, target_years: set = None, target_doc = None) -> list:
    """
    Extracts verified document citations strictly aligned with the ground-truth source
    that generated the AI response, ordered with primary source first.
    Robustly handles all markdown variations (bullet lists, bold, multiline, backticks).
    """
    cited = []
    seen = set()
    full_page_map = full_page_map or {}
    found_matches = []
    matched_spans = []

    nep_map = {'०':'0','१':'1','२':'2','३':'3','४':'4','५':'5','६':'6','७':'7','८':'8','९':'9'}

    # 1. Broad Proximity Search for any known disk document name + Page number in the response
    known_docs = [f for f in os.listdir("File_System") if f.lower().endswith(('.pdf', '.docx', '.txt'))] if os.path.exists("File_System") else []
    # Sort known docs by length descending so longer filenames (e.g. Unified_directive_2082.pdf) are evaluated before shorter sub-names (directive_2082.pdf)
    known_docs.sort(key=len, reverse=True)

    for fname in known_docs:
        base_name = os.path.splitext(fname)[0]
        # Strict boundary: must NOT be preceded or succeeded by letters, numbers, or underscores
        # Prevents 'directive_2082.pdf' from falsely matching as a substring inside 'Unified_directive_2082.pdf'
        pat = rf'(?<![a-zA-Z0-9_])(?:{re.escape(fname)}|{re.escape(base_name)})(?![a-zA-Z0-9_])'
        for m in re.finditer(pat, response_text, re.IGNORECASE):
            doc_start = m.start()
            doc_end = m.end()

            # Prevent shorter filename from matching inside an already matched longer filename span
            if any(s <= doc_start and doc_end <= e for s, e in matched_spans):
                continue

            # Look in a window after the doc name (up to 200 chars) for page indicator
            window_after = response_text[doc_end:min(len(response_text), doc_end + 200)]
            pg_match = re.search(r'(?:page|पृष्ठ|p\.?)\s*[:\-–—\s\*\_]*([०-९0-9]+)', window_after, re.IGNORECASE)
            if pg_match:
                pg_str = "".join(nep_map.get(c, c) for c in pg_match.group(1))
                page_num = int(pg_str)
                found_matches.append((doc_start, fname, page_num))
                matched_spans.append((doc_start, doc_end))
            else:
                # Also check window before (e.g. "Page 22 of directive_2082.pdf")
                window_before = response_text[max(0, doc_start - 100):doc_start]
                pg_match_before = re.search(r'(?:page|पृष्ठ|p\.?)\s*[:\-–—\s\*\_]*([०-९0-9]+)', window_before, re.IGNORECASE)
                if pg_match_before:
                    pg_str = "".join(nep_map.get(c, c) for c in pg_match_before.group(1))
                    page_num = int(pg_str)
                    found_matches.append((doc_start, fname, page_num))
                    matched_spans.append((doc_start, doc_end))

    # 2. Standard Regex Patterns for inline citation blocks with strict word boundaries
    regex_patterns = [
        r'(?<![a-zA-Z0-9_])([a-zA-Z0-9_\-\.]+\.(?:pdf|docx|txt))(?:\s*[\:\|\-\–\—\(\)\[\]\*\_]?\s*|\s+(?:clause|section|दफा|खण्ड)\s*[^\n\r]{0,25}?\s*|\s*\n\s*\-?\s*\*\*?)(?:page|पृष्ठ|p\.?)\s*[:\-]?\s*([०-९0-9]+)',
        r'(?:page|पृष्ठ|p\.?)\s*[:\-]?\s*([०-९0-9]+)(?:\s*[\:\|\-\–\—\(\)\[\]\*\_]?\s*|\s*\n\s*\-?\s*\*\*?)(?<![a-zA-Z0-9_])(([a-zA-Z0-9_\-\.]+\.(?:pdf|docx|txt)))',
        r'\[\s*(?:कागजात|doc|document)?\s*[:\-]?\s*([a-zA-Z0-9_\-\.]+\.(?:pdf|docx|txt))\s*\|\s*(?:पृष्ठ|page)\s*[:\-]?\s*([०-९0-9]+)\s*\]',
        r'(?<![a-zA-Z0-9_])([a-zA-Z0-9_\-]+(?:directive|report)[a-zA-Z0-9_\-]*)(?:\s*[\:\|\-\–\—\(\)\[\]\*\_]?\s*|\s*\n\s*\-?\s*\*\*?)(?:page|पृष्ठ|p\.?)\s*[:\-]?\s*([०-९0-9]+)'
    ]

    for pat in regex_patterns:
        for m in re.finditer(pat, response_text, re.IGNORECASE):
            g1, g2 = m.group(1), m.group(2)
            if re.match(r'^[०-९0-9]+$', g1):
                doc_name = g2
                page_str = "".join(nep_map.get(c, c) for c in g1)
                page_num = int(page_str)
            else:
                doc_name = g1
                page_str = "".join(nep_map.get(c, c) for c in g2)
                page_num = int(page_str)

            if not doc_name.lower().endswith(('.pdf', '.docx', '.txt')):
                if os.path.exists(os.path.join("File_System", f"{doc_name}.pdf")):
                    doc_name = f"{doc_name}.pdf"

            if os.path.exists(os.path.join("File_System", doc_name)):
                if not any(s <= m.start() and m.end() <= e for s, e in matched_spans):
                    found_matches.append((m.start(), doc_name, page_num))
                    matched_spans.append((m.start(), m.end()))

    # Sort matches by character position in the AI's response text
    found_matches.sort(key=lambda x: x[0])

    for pos, doc_name, page_num in found_matches:
        key = (doc_name, page_num)
        if key not in seen:
            seen.add(key)
            snippet = full_page_map.get(key, "")
            if not snippet and live_table is not None:
                try:
                    recs = live_table.search().where(f"source = '{doc_name}' AND page = {page_num}").to_pandas()
                    if len(recs) > 0:
                        snippet = decode_preeti_text("\n".join(recs['text'].tolist()))
                except Exception:
                    pass
            cited.append({
                'source': doc_name,
                'page': page_num,
                'text': snippet,
                'pos': pos
            })

    # 3. Match against retrieved candidate chunks ONLY if no citations found yet, with strict word boundary
    if not cited:
        for item in retrieved_candidates:
            src = item['source']
            pg = str(item['page'])
            base_src = src.replace('.pdf', '').replace('.docx', '').replace('.txt', '')
            exact_doc_pat = rf'(?<![a-zA-Z0-9_]){re.escape(base_src)}(?![a-zA-Z0-9_])'
            if re.search(exact_doc_pat, response_text, re.IGNORECASE):
                pg_pattern = rf'(?:page|पृष्ठ|p\.?)\s*[:\-–—\s\*\_]*{pg}\b'
                m_pg = re.search(pg_pattern, response_text, re.IGNORECASE)
                if m_pg:
                    key = (src, item['page'])
                    if key not in seen:
                        seen.add(key)
                        pos = m_pg.start()
                        cited.append({
                            'source': src,
                            'page': item['page'],
                            'text': full_page_map.get(key, item.get('text', '')),
                            'pos': pos
                        })

    # 4. Fallback to top-1 primary search match if no explicit citation was found
    if not cited and retrieved_candidates:
        top_item = retrieved_candidates[0]
        key = (top_item['source'], top_item['page'])
        cited.append({
            'source': top_item['source'],
            'page': top_item['page'],
            'text': full_page_map.get(key, top_item.get('text', '')),
            'pos': 0
        })

    def citation_sort_key(c):
        pos = c.get('pos', 999999)
        src = c['source']
        ym = re.search(r'(20[78][0-9]|20[12][0-9])', src)
        yr = int(ym.group(1)) if ym else 0

        target_match = 1
        if target_doc:
            if isinstance(target_doc, (list, set, tuple)) and src in target_doc:
                target_match = 0
            elif isinstance(target_doc, str) and src == target_doc:
                target_match = 0
        elif target_years and yr in target_years:
            target_match = 0

        tiebreak_year = -yr if not target_years else 0
        return (target_match, pos, tiebreak_year)

    cited.sort(key=citation_sort_key)
    return cited


# ---------------------------------------------------------------------------
# 5. INTENT CLARIFICATION & QUERY DISAMBIGUATION (0 GROQ TOKENS, DETERMINISTIC)
# ---------------------------------------------------------------------------

SPECIFIC_ANCHORS = [
    # Metrics, ratios, and limits
    r'\bltv\b', r'loan\s*to\s*value', r'एलटीभी', r'धितो\s*अनुपात',
    r'\bcrr\b', r'cash\s*reserve', r'अनिवार्य\s*नगद',
    r'\bslr\b', r'statutory\s*liquidity', r'वैधानिक\s*तरलता',
    r'\bturnover\b', r'वार्षिक\s*कारोबार', r'[०-९0-9]+\s*(?:करोड|लाख|हजार|crore|lakh|million)',
    r'kathmandu\s*valley', r'काठमाडौ[ंँ]?\s*उपत्यका',
    r'residential\s*home\s*loan', r'आवासीय\s*घर\s*कर्जा',
    r'first\s*home\s*buyer', r'पहिलो\s*घर',
    r'earthquake', r'भूकम्प',
    r'working\s*capital', r'चालू\s*पुँजी',
    r'non-banking\s*asset', r'\bnba\b.*?(?:बिक्री|वर्ष|limit|sale)', r'गैर-?बैंकिङ\s*सम्पत्ति',
    r'letter\s*of\s*credit', r'\blc\b', r'प्रतितपत्र', r'trust\s*receipt', r'ट्रष्ट\s*रिसिप्ट',
    r'cooling\s*period', r'कुलिङ\s*पिरियड', r'कालोसूची\s*(?:समय|अवधि|फुकुवा|criteria)',
    r'debit\s*card', r'डेबिट\s*कार्ड', r'atms?', r'एटीएम',
    r'base\s*rate', r'आधार\s*दर', r'spread\s*rate', r'स्प्रेड\s*दर',
    r'stress\s*test', r'तनाव\s*परीक्षण', r'prompt\s*corrective', r'शीघ्र\s*सुधारात्मक',
    # Specific compliance, multi-directive, and ratio anchors
    r'bad\s*loans?', r'खराब\s*कर्जा',
    r'\bnpl\b', r'\bnpa\b', r'non-?performing', r'निष्क्रि?य\s*कर्जा',
    r'substandard', r'कमसल',
    r'doubtful', r'शंकास्पद',
    r'pass\s*loans?', r'असल\s*कर्जा',
    r'loan\s*classification', r'कर्जा\s*वर्गीकरण',
    r'categories\s*of\s*(?:bad\s*)?loans?',
    r'loan\s*loss\s*provision(?:ing)?', r'कर्जा\s*नोक्सानी\s*व्यवस्था', r'नोक्सानी\s*व्यवस्था',
    r'restructur(?:ing|ed)', r'पुनर्संरचना',
    r'reschedul(?:ing|ed)', r'पुनर्तालिकीकरण',
    r'single\s*obligor', r'\bsol\b', r'एकल\s*ग्राहक',
    r'penal\s*interest', r'पेनाल\s*ब्याज', r'हर्जाना\s*ब्याज', r'हर्जाना\s*दर', r'fund\s*diversion', r'दुरुपयोग',
    r'microfinance', r'लघुवित्त', r'विपन्न\s*वर्ग', r"['\"]?d['\"]?\s*class", r'घ\s*वर्ग',
    r'tier\s*[12]', r'प्राथमिक\s*पुँजी', r'पूरक\s*पुँजी', r'supplementary\s*capital', r'core\s*capital',
    r'watchlist', r'सूक्ष्म\s*निगरानी',
    r'ceo', r'प्रमुख\s*कार्यकारी', r'fixed\s*deposit', r'मुद्दती\s*(?:रसिद|निक्षेप)', r'premature',
    r'audit', r'लेखापरीक्ष[ाण]', r'lock-?in', r'लकइन', r'promoter', r'संस्थापक',
    r'counterfeit', r'जाली\s*नोट', r'खोटा', r'security\s*guard', r'काउन्टर',
    r'liquidity\s*facility', r'olf', r'slf', r'अन्तरबैंक', r'तरलता\s*सुविधा',
    r'prepayment', r'अग्रिम\s*भुक्तानी', r'consortium', r'सह-?वित्तीयकरण',
    r'independent\s*director', r'स्वतन्त्र\s*सञ्चालक', r'tenure', r'कार्यकाल',
    r'compliance\s*officer', r'कम्प्लायन्स', r'qualification', r'योग्यता',
    r'meeting\s*allowance', r'directors?\s*(?:meeting\s*)?allowance', r'बैठक\s*भत्ता', r'remuneration', r'पारिश्रमिक',
    r'working\s*capital', r'चालू\s*पुँजी', r'hire\s*purchase', r'हायर\s*पर्चेज',
    r'home\s*loan', r'housing\s*loan', r'residential\s*(?:home\s*)?loan', r'घर\s*कर्जा',
    r'crr', r'slr', r'cd\s*ratio', r'credit\s*to\s*deposit', r'कर्जा\s*निक्षेप',
    r'paid-?up\s*capital', r'चुक्ता\s*पुँजी', r'capital\s*fund', r'पुँजी\s*कोष',
    r'margin\s*lending', r'सेयर\s*धितो', r'loan\s*against\s*shares?',
    # Specific Directive numbers and explicit category anchors
    r'निर्देशन\s*नं\.?\s*[०-९0-9]+', r'\bdirective\s*[०-९0-9]+\b',
    r'एकीकृत\s*निर्देशन', r'unified\s*directive',
    r'भुक्तानी\s*(?:प्रणाली)?\s*निर्देशन', r'payment\s*directive',
    r'सुपरीवेक्षण\s*प्रतिवेदन', r'supervision\s*report',
    # Specific Calendar Dates (Bikram Sambat & Gregorian, both English & Devanagari numerals)
    r'\b(?:20[5-9][0-9]|२०[५-९][०-९])[/-](?:[0-9]{1,2}|[०-९]{1,2})[/-](?:[0-9]{1,2}|[०-९]{1,2})\b',
    r'\b(?:20[5-9][0-9]|२०[५-९][०-९])\s+(?:बैशाख|वैशाख|जेठ|ज्येष्ठ|असार|आषाढ|साउन|श्रावण|भदौ|भाद्र|असोज|आश्विन|कात्तिक|कार्तिक|मंसिर|मङ्सिर|पुस|पौष|माघ|फागुन|फाल्गुन|चैत|चैत्र|baisakh|jestha|jeth|ashad|shrawan|bhadra|asoj|kartik|mangsir|poush|magh|falgun|chaitra)\s+(?:[0-9]{1,2}|[०-९]{1,2})\b'
]

REGULATORY_MODIFIERS = {
    # Question / Intent words
    'what', 'how', 'when', 'where', 'why', 'which', 'who', 'can', 'is', 'are', 'does', 'should',
    'कति', 'के', 'कहिले', 'कसरी', 'किन', 'कुन', 'कसले', 'सकिन्छ', 'पाइन्छ', 'हुनुपर्छ', 'गर्नुपर्छ', 'हुन्छ',
    
    # Specific regulatory attributes & parameters
    'category', 'categories', 'classification', 'limit', 'limits', 'rate', 'rates', 'ratio', 'ratios',
    'timeframe', 'period', 'lock-in', 'audit', 'qualification', 'tenure', 'appointment', 'frequency',
    'criteria', 'procedure', 'penalty', 'guideline', 'guidelines', 'requirement', 'requirements',
    'facility', 'charge', 'charges', 'margin', 'counterfeit', 'security', 'target', 'formula',
    'ceiling', 'floor', 'rule', 'rules', 'percent', 'percentage', 'cooling', 'provision', 'provisioning',
    'mandate', 'process', 'deadline', 'concession', 'exemption', 'spread', 'tenor',
    'allowance', 'allowances', 'remuneration', 'meeting', 'meetings',
    
    # Nepali regulatory attributes & parameters
    'प्रकार', 'वर्गीकरण', 'सीमा', 'दर', 'अनुपात', 'समयसीमा', 'म्याद', 'अवधि', 'लकइन',
    'लेखापरीक्षण', 'योग्यता', 'कार्यकाल', 'नियुक्ति', 'पटक', 'मापदण्ड', 'प्रक्रिया', 'जरिवाना',
    'हर्जाना', 'सर्त', 'सुविधा', 'मार्जिन', 'धितो', 'सुरक्षा', 'लक्ष्य', 'फाराम',
    'कागजात', 'छुट', 'पुनर्संरचना', 'पुनर्तालिकीकरण', 'अपलेखन', 'फुकुवा', 'भत्ता', 'पारिश्रमिक'
}

POLYSEMOUS_CROSS_DIRECTIVE_PATTERNS = [
    r'^(?:fee|fees|charge|charges|service\s*charges?|शुल्क|सेवा\s*शुल्क|दस्तुर)(?:\s*\?*)?$',
    r'^(?:interest\s*rates?|rate|rates|ब्याज|ब्याजदर)(?:\s*\?*)?$',
    r'^(?:blacklists?|blacklisting|कालोसूची)(?:\s*\?*)?$',
    r'^(?:penalt(?:y|ies)|fines?|हर्जाना|जरिवाना|पेनाल्टी)(?:\s*\?*)?$',
    r'^(?:report(?:ing|s)?|returns?|प्रतिवेदन|तथ्याङ्क|विवरण\s*पेश)(?:\s*\?*)?$',
    r'^(?:directives?|circulars?|guidelines?|निर्देशन|परिपत्र|मार्गदर्शन)(?:\s*\?*)?$'
]

def is_polysemous_cross_category(query: str) -> bool:
    """Checks if query is an intentionally broad, cross-directive polysemous keyword."""
    clean_q = query.strip()
    return any(re.search(pat, clean_q, re.IGNORECASE) for pat in POLYSEMOUS_CROSS_DIRECTIVE_PATTERNS)

# Curated cards for two very common bare topics. Kept until dynamic topic cards match their quality
# (see tests/run_eval.py behaviour checks); every other card is built from the documents.
BROAD_TOPICS = {
    "kyc": {
        "pattern": r'^(?:kyc|cdd|केवाईसी|ग्राहक\s*पहिचान|kyc\s*(?:rules?|guidelines?|information)|ग्राहक\s*पहिचान\s*(?:सम्बन्धी|बारेमा|व्यवस्था))(?:\s*\?*)?$',
        "title": "ग्राहक पहिचान (KYC / Customer Due Diligence)",
        "message": "नेपाल राष्ट्र बैंकको निर्देशनमा **KYC (ग्राहक पहिचान)** सम्बन्धी व्यवस्था विभिन्न क्षेत्रमा फैलिएको छ। तपाईं विशेष गरी कुन विषयमा जानकारी चाहनुहुन्छ?",
        "options": [
            {"label": "ग्राहक पहिचान (KYC) फाराम तथा आवश्यक कागजात", "query": "ग्राहक पहिचान KYC फाराम तथा खाता खोल्दा आवश्यक कागजातहरू के के हुन्?"},
            {"label": "उच्च जोखिम तथा PEPs (Politically Exposed Persons) सम्बन्धी व्यवस्था", "query": "उच्च जोखिम ग्राहक तथा PEPs पहिचान र कारोबार सम्बन्धी व्यवस्था के छ?"},
            {"label": "ग्राहक विवरण आवधिक अद्यावधिक (Periodic Updating) गर्ने समयसीमा", "query": "ग्राहक पहिचान KYC विवरण कति समयमा अद्यावधिक (Update) गर्नुपर्छ?"},
            {"label": "विद्युतीय ग्राहक पहिचान (e-KYC / Video KYC)", "query": "विद्युतीय माध्यमबाट ग्राहक पहिचान e-KYC तथा Video KYC सम्बन्धी व्यवस्था"}
        ]
    },
    "loan": {
        "pattern": r'^(?:loan|loans|credit|credits|कर्जा|सापट|ऋण|loans?\s*(?:rules?|policy|information)|कर्जा\s*(?:सम्बन्धी|बारेमा|व्यवस्था|नियम))(?:\s*\?*)?$',
        "title": "कर्जा तथा सापट सम्बन्धी व्यवस्था (Loans & Advances)",
        "message": "नेपाल राष्ट्र बैंकको **कर्जा (Loan)** सम्बन्धी निर्देशनहरू विभिन्न शीर्षकमा विभाजित छन्। तपाईं कुन कर्जाको विषयमा सोध्न चाहनुहुन्छ?",
        "options": [
            {"label": "व्यक्तिगत आवासीय घर कर्जा (Personal Residential Loan) सीमा र LTV", "query": "व्यक्तिगत आवासीय घर कर्जाको अधिकतम सीमा र LTV कति हो?"},
            {"label": "एकल ग्राहक कर्जा सीमा (Single Obligor Limit - SOL) कति प्रतिशत छ?", "query": "एकल ग्राहक कर्जा सीमा Single Obligor Limit कति प्रतिशत तोकिएको छ?"},
            {"label": "सवारी साधन कर्जा (Auto / Vehicle Loan) LTV सीमा", "query": "सवारी साधन खरिद कर्जाको LTV सीमा के कति छ?"},
            {"label": "कर्जा नोक्सानी व्यवस्था तथा वर्गीकरण (NPL & Loan Loss Provision)", "query": "कर्जा वर्गीकरण र कर्जा नोक्सानी व्यवस्था Loan Loss Provision दरहरू के के हुन्?"}
        ]
    }
}

VERIFIED_SUGGESTION_PROMPTS = [
    {"label": "व्यक्तिगत आवासीय घर कर्जाको अधिकतम सीमा र LTV कति हो?", "query": "व्यक्तिगत आवासीय घर कर्जाको अधिकतम सीमा कति हो?"},
    {"label": "एकल ग्राहक कर्जा सीमा (Single Obligor Limit - SOL) कति प्रतिशत छ?", "query": "एकल ग्राहक कर्जा सीमा Single Obligor Limit कति प्रतिशत तोकिएको छ?"},
    {"label": "Finance Companies को लागि Minimum CRR र SLR कति छ?", "query": "Minimum CRR and SLR requirement for finance companies?"},
    {"label": "गैर-बैंकिङ सम्पत्ति (NBA) कति वर्षभित्र बिक्री गर्नुपर्छ?", "query": "गैर-बैंकिङ सम्पत्ति (NBA) कति वर्षभित्र बिक्री गर्नुपर्छ?"},
    {"label": "वित्त कम्पनीले अन्तर्राष्ट्रिय प्रतितपत्र (Import LC) जारी गर्न पाउँछ?", "query": "Can finance companies issue international import Letters of Credit (LC)?"},
    {"label": "वालेटबाट बैंक खातामा दैनिक फण्ड ट्रान्सफर कारोबार सीमा के छ?", "query": "वालेटबाट बैंक खातामा दैनिक फण्ड ट्रान्सफर कारोबार सीमा के छ?"}
]

UNCLEAR_QUERY_PATTERNS = [
    r'^(?:hi|hello|hey|namaste|नमस्ते|नमस्कार|प्रणाम|help|मद्दत|सहयोग)(?:\s|$|[?,.!])',
    r'^(?:what|tell me|explain|how|why|can you|कस्तो|के|किन|कसरी|भन्नुस्|जानकारी)\s*[\?\.]*$',
    r'^(?:rule|rules|guideline|guidelines|policy|policies|limit|limits|provision|provisions|नियम|नीति|निर्देशन|व्यवस्था|सीमा)\s*[\?\.]*$'
]

def is_specific_query(query: str) -> bool:
    """
    Checks if the query contains concrete regulatory anchors, question modifiers,
    or specific attributes ensuring safe fast-tracking directly to LLM answer.
    100% deterministic local Python execution (0 Groq tokens, < 0.05ms).
    """
    clean_q = split_glued_words(query.strip())
    q_lower = clean_q.lower()
    # A question naming a directive number ("Directiveno8", "directive 16", "निर्देशन नं. ८") is specific
    if extract_target_directive_number(clean_q):
        return True
    # An abbreviation typed in capitals (TTR, SLR, IBFT, ALM) names one specific concept, alone or
    # with other words ("ALM policy"). Topics with a curated card (e.g. "kyc") keep their card.
    if re.search(r'(?<![\w])[A-Z][A-Z0-9/&-]{1,5}(?![\w])', clean_q) and not any(
            re.search(t["pattern"], q_lower) for t in BROAD_TOPICS.values()):
        return True
    for pat in SPECIFIC_ANCHORS:
        if re.search(pat, q_lower, re.IGNORECASE):
            return True
    tokens = set(re.findall(r'[\w\u0900-\u097F]+', q_lower))
    if (tokens & REGULATORY_MODIFIERS) and len(tokens) >= 2:
        return True
    words = clean_q.split()
    if len(words) >= 4 and not any(re.search(pat, clean_q, re.IGNORECASE) for pat in UNCLEAR_QUERY_PATTERNS):
        return True
    return False

def format_document_display_label(source_filename: str) -> str:
    """Dynamically converts any filename into a clean, human-readable UI label with emojis."""
    src = source_filename.strip()
    src_lower = src.lower()
    
    # 1. Unified Directives
    if 'unified' in src_lower:
        yr = re.search(r'20\d{2}', src)
        yr_str = f" {yr.group(0)}" if yr else ""
        return f"एकीकृत निर्देशन (Unified Directives{yr_str})"
        
    # 2. Payment Directives
    if 'payment' in src_lower or ('directive' in src_lower and 'unified' not in src_lower):
        yr = re.search(r'20\d{2}', src)
        yr_str = f" {yr.group(0)}" if yr else ""
        return f"भुक्तानी प्रणाली निर्देशन (Payment Directives{yr_str})"
        
    # 3. Supervision & Annual Reports
    if 'report' in src_lower or 'supervision' in src_lower:
        yr = re.search(r'20\d{2}', src)
        yr_str = f" {yr.group(0)}" if yr else ""
        return f"वार्षिक / सुपरीवेक्षण प्रतिवेदन (Annual Report{yr_str})"
        
    # 4. Acts & Laws
    if 'bafia' in src_lower or ('bank' in src_lower and 'act' in src_lower):
        return "बैंक तथा वित्तीय संस्था सम्बन्धी ऐन (BAFIA)"
    if 'nrb_act' in src_lower or 'rastra_bank_act' in src_lower:
        return "नेपाल राष्ट्र बैंक ऐन (NRB Act)"
    if 'act' in src_lower or 'ऐन' in src_lower:
        base = os.path.splitext(src)[0].replace('_', ' ')
        return f"{base}"
        
    # 5. Circulars
    if 'circular' in src_lower or 'परिपत्र' in src_lower:
        base = os.path.splitext(src)[0].replace('_', ' ')
        return f"परिपत्र (Circular: {base})"
        
    # 6. Any other general document
    clean_name = os.path.splitext(src)[0].replace('_', ' ').replace('-', ' ').title()
    return f"{clean_name}"

def extract_matched_chapters_from_chunks(chunks: list, table=None) -> list:
    """
    Which Unified Directive chapters the retrieved chunks come from, decided by each chunk's page
    (directive page ranges and schedule ownership are read from the PDF itself, so this follows
    whatever numbering the current document uses). Titles are the directive's own heading.

    Returns [(directive_no, title, number_of_chunks)] for chapters with at least 2 chunks.
    """
    counts = {}
    title_source = {}
    for c in chunks:
        src = c.get('source', '')
        if 'unified' not in src.lower():
            continue
        found = get_directive_for_page(c.get('page'), src)
        if not found:
            continue
        num = found[0]
        counts[num] = counts.get(num, 0) + 1
        title_source.setdefault(num, src)

    out = []
    for num, n in sorted(counts.items(), key=lambda x: x[1], reverse=True):
        if n < 2:
            continue
        title = get_directive_title(title_source[num], num, table) or f"निर्देशन नं. {to_devanagari_digits(num)}"
        out.append((num, title, n))
    return out

def detect_query_disambiguation(query: str, retrieved_chunks: list, selected_cat: str = "all", table=None) -> tuple[bool, dict | None]:
    """
    Intelligently determines whether a query is broad/ambiguous across directives or sub-topics
    using Option B: Dynamic Document & Chapter Clustering with Dominance Safeguards.
    1. Specificity Fast-Track (Safe, zero regression)
    2. Low-Confidence Suggestion (Did you mean?)
    3. Dynamic Multi-Document Clustering (1-Click Combined Category + Chapter)
    4. Intra-Document Chapter Disambiguation (Single Document / Multi-Chapter Split)
    Chapter options are built from the directives the retrieved pages actually belong to, with the
    titles printed in the PDF (no fixed topic lists). `table` is used to read those titles.
    Runs 100% locally in Python (0 Groq tokens).
    """
    clean_q = split_glued_words(query.strip())
    words = clean_q.split()

    # Step 1: Specificity Fast-Track (Never block clear, well-formed queries)
    if is_specific_query(clean_q):
        return False, None

    # Step 2: Low-Confidence / Unclear Question Check (Empty results, greeting, or fragmented query)
    is_unclear = any(re.search(pat, clean_q, re.IGNORECASE) for pat in UNCLEAR_QUERY_PATTERNS)
    if not retrieved_chunks or len(clean_q) < 3 or is_unclear:
        return True, {
            "type": "suggestion",
            "title": "स्पष्टता आवश्यक (Suggested Prompts)",
            "message": "तपाईंको प्रश्नअनुसार स्पष्ट नियामकीय व्यवस्था पहिचान हुन सकेन। के तपाईं निम्न प्रमुख नियामकीय विषयबारे जानकारी खोज्दै हुनुहुन्छ?",
            "options": VERIFIED_SUGGESTION_PROMPTS[:4]
        }

    # Step 3A: Known Broad Topic patterns (e.g. user types just 'kyc' or 'loan')
    q_lower = clean_q.lower()
    for topic_key, topic_data in BROAD_TOPICS.items():
        if re.search(topic_data["pattern"], q_lower) and len(words) <= 4:
            return True, {
                "type": "broad_topic",
                "title": topic_data["title"],
                "message": topic_data["message"],
                "options": topic_data["options"]
            }

    # Step 3B: Dynamic Multi-Document & Category Clustering
    # Gated to polysemous terms or short <= 2 word queries
    is_poly = is_polysemous_cross_category(clean_q)
    if selected_cat == "all" and retrieved_chunks and (is_poly or len(words) <= 2):
        from core.ingestion import categorize_file
        top_slice = retrieved_chunks[:8]
        
        # 1. Group by category and source
        cat_chunks = {}
        doc_chunks = {}
        for c in top_slice:
            src = c.get('source', '')
            cat = categorize_file(src, c.get('text', ''))
            cat_chunks.setdefault(cat, []).append(c)
            if src:
                doc_chunks.setdefault(src, []).append(c)

        total_slice = len(top_slice)
        max_doc_share = max((len(chks) for chks in doc_chunks.values()), default=0) / max(total_slice, 1)

        # 2. Check if multiple distinct document categories share the top results
        active_cats = [cat for cat, chks in cat_chunks.items() if len(chks) >= 2]
        
        # A split exists if there are 2+ active categories AND no single document has >= 70% dominance
        if len(active_cats) >= 2 and max_doc_share < 0.70:
            combined_options = []

            # Add Payment Option if present
            if 'payment' in active_cats:
                combined_options.append({
                    "label": "भुक्तानी प्रणाली निर्देशन (Payment Directives - वालेट, QR तथा कार्ड)",
                    "category": "payment",
                    "query": f"{clean_q} (भुक्तानी प्रणाली निर्देशन)"
                })

            # Add Supervision / Annual Report Option if present
            if 'report' in active_cats:
                combined_options.append({
                    "label": "वार्षिक / सुपरीवेक्षण प्रतिवेदन (Supervision & Annual Reports)",
                    "category": "report",
                    "query": f"{clean_q} (सुपरीवेक्षण प्रतिवेदन)"
                })

            # Add Dynamic Act / Other Document Options if present
            for src, chks in doc_chunks.items():
                cat = categorize_file(src)
                if cat not in ('unified', 'payment', 'report') and len(chks) >= 2:
                    label = format_document_display_label(src)
                    combined_options.append({
                        "label": label,
                        "category": cat,
                        "query": f"{clean_q} ({os.path.splitext(src)[0]})"
                    })

            # Add Unified Directives - Extract specific chapters directly from the document
            unified_chunks = cat_chunks.get('unified', [])
            if unified_chunks:
                matched_chapters = extract_matched_chapters_from_chunks(unified_chunks, table)
                if matched_chapters:
                    slots = max(1, 4 - len(combined_options))
                    for ch_num, ch_name, _ in matched_chapters[:slots]:
                        combined_options.append({
                            "label": f"एकीकृत निर्देशन (निर्देशन नं. {to_devanagari_digits(ch_num)}): {ch_name}",
                            "category": "unified",
                            "query": f"{clean_q} निर्देशन नं. {ch_num}"
                        })
                else:
                    combined_options.append({
                        "label": "एकीकृत निर्देशन (Unified Directives - बैंकिङ तथा कर्जा कारोबार)",
                        "category": "unified",
                        "query": f"{clean_q} (एकीकृत निर्देशन)"
                    })

            if len(combined_options) >= 2:
                return True, {
                    "type": "cross_category",
                    "title": "सटीक विषय छनोट (Select Specific Regulation)",
                    "message": f"तपाईंको प्रश्न '**{clean_q}**' नेपाल राष्ट्र बैंकका विभिन्न निर्देशन तथा दस्तावेजहरूमा समेटिएको छ। कृपया तपाईंले हेर्न चाहनुभएको विषय छनोट गर्नुहोस् वा (specific) प्रश्न सोध्नुहोस:",
                    "options": combined_options[:4]
                }

    # Step 4: Dynamic Intra-Document Chapter Disambiguation (Single Document / Multi-Chapter Split)
    if is_poly or len(words) <= 2:
        top_slice = retrieved_chunks[:8]
        matched_chapters = extract_matched_chapters_from_chunks(top_slice, table)

        # Valid candidate chapters with score >= 2
        valid_chapters = [(num, name, score) for num, name, score in matched_chapters if score >= 2]
        if len(valid_chapters) >= 2:
            total_score = sum(s for _, _, s in valid_chapters)
            top_score = valid_chapters[0][2]
            top_share = top_score / max(total_score, 1)

            # Dominance safeguard: if the top chapter has >= 70% share, do NOT show options!
            if top_share < 0.70:
                chapter_options = []
                for num, name, _ in valid_chapters[:4]:
                    chapter_options.append({
                        "label": f"एकीकृत निर्देशन (निर्देशन नं. {to_devanagari_digits(num)}): {name}",
                        "category": "unified",
                        "query": f"{clean_q} निर्देशन नं. {num}"
                    })
                return True, {
                    "type": "intra_chapter",
                    "title": "निर्देशन अध्याय छनोट (Select Specific Chapter)",
                    "message": f"एकीकृत निर्देशनभित्र '**{clean_q}**' सम्बन्धी व्यवस्था निम्न फरक-फरक शीर्षकहरूमा उल्लेख छ। तपाईं कुन व्यवस्था हेर्न चाहनुहुन्छ?",
                    "options": chapter_options
                }

    return False, None
