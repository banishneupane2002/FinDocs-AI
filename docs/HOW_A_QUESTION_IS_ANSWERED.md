# How a Question Is Searched, Answered and Stored

### A step-by-step guide to everything the NRB Regulatory Assistant does with a question, in plain words, with the exact code that does each step

---

## Who this guide is for

Anyone who wants to understand, explain or change the system: what happens from the moment an employee presses Enter until the answer appears and the question is saved, and which function in which file does each step.

You do **not** need to read code to follow it. Every step has three parts:
* **In simple words**: what happens, as if a person were doing it.
* **In the code**: the function and file that does it.
* **Numbers that matter**: limits and weights you might one day want to change.

Throughout the guide we follow one example question:

> **"What is the SLR for finance companies?"**

---

## Contents

1. [The whole journey on one page](#1-the-whole-journey-on-one-page)
2. [A few words you will see often](#2-a-few-words-you-will-see-often)
3. [Part A: Before any question: preparing the documents](#part-a-before-any-question-preparing-the-documents)
4. [Part B: When the app starts](#part-b-when-the-app-starts)
5. [Part C: The journey of one question (steps 1 to 12)](#part-c-the-journey-of-one-question)
6. [Part D: How questions are stored](#part-d-how-questions-are-stored)
7. [Part E: Where Groq tokens are spent (and where they are not)](#part-e-where-groq-tokens-are-spent-and-where-they-are-not)
8. [Part F: How the search is tested](#part-f-how-the-search-is-tested)
9. [Part G: "I want to change X": where to look](#part-g-i-want-to-change-x-where-to-look)

---

## 1. The whole journey on one page

```
 BEFORE ANY QUESTION (done once, on your laptop)
 ─────────────────────────────────────────────────
 12 PDFs in File_System/
      │  INGEST.PY: read text → fix Preeti font → cut into chunks → turn each chunk into numbers
      ▼
 lancedb_data/  (the search database: 8,117 chunks)   +   indexed_files.json (which files are done)


 WHEN AN EMPLOYEE ASKS "What is the SLR for finance companies?"
 ───────────────────────────────────────────────────────────────
  1. Receive the question ............................ app.py                       (your computer)
  2. Decide which documents to look in ............... route_query()                (your computer)
  3. Translate key words with Groq ................... expand_query_crosslingual()   ★ GROQ CALL 1
  4. Search the database 4 ways, combine scores ...... hybrid_search()               (your computer)
  5. Is the question too vague? → option card ........ detect_query_disambiguation() (your computer)
  6. "compare 2081 vs 2082": search each year ........ search_for_question()         (your computer)
  7. Rebuild the best pages, trim, clean ............. build_page_context()          (your computer)
  8. Write the instructions for the AI ............... build_rag_prompt()            (your computer)
  9. Ask the AI to write the answer .................. call_groq_with_retry()         ★ GROQ CALL 2
 10. Show the answer as it is typed .................. app.py (streaming)
 11. Find which pages the AI cited, show PDF links ... extract_cited_sources()       (your computer)
 12. Save the question in the log (+ 👍/👎 later) ..... log_event()                   (Google Sheet or file)
```

Only the two steps marked ★ send anything to Groq. Everything else runs on the machine where the app runs (your laptop, or Streamlit's server online) and costs no tokens.

---

## 2. A few words you will see often

| Word | Meaning in plain language |
| :--- | :--- |
| **Chunk** | A piece of a page, about 1,000 characters long. Documents are stored as chunks, not whole PDFs. |
| **Embedding / vector** | A list of 384 numbers that represents the *meaning* of a chunk. Chunks with similar meaning get similar numbers, even with different words or languages. |
| **Embedding model** | The program that turns text into those numbers: `paraphrase-multilingual-MiniLM-L12-v2`. It runs on your computer. |
| **Dense search ("meaning search")** | Finding chunks whose numbers are close to the question's numbers. |
| **Keyword search (FTS / BM25)** | Finding chunks that contain the same words as the question, like the search box in a PDF reader. |
| **LanceDB** | The small database (folder `lancedb_data/`) that stores the chunks, their numbers, page and file name. |
| **Context** | The few pages handed to the AI so it can write the answer. The AI only knows what is in the context. |
| **Token** | The unit Groq counts and charges for: roughly 3–4 English characters; Nepali text uses more tokens per character. |
| **Groq** | The online service that runs the AI models (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`). |
| **Preeti** | An old Nepali typewriter font. Many NRB PDFs were typed in it, so their text has to be converted to normal Unicode Nepali. |
| **Session** | One browser tab using the app. Chat history lives only there. |

---

## Part A: Before any question: preparing the documents

This happens **once per document**, on your laptop, when you run `INGEST.PY` (or press "Ingest" on the admin page, or `tools/watcher.py` notices a new file). The result is committed to GitHub so the online app does not have to repeat it.

### A1. Find which files need work
* **In simple words:** Look at every PDF/DOCX/TXT in `File_System/`. Skip the ones already done and unchanged; remove deleted ones from the database.
* **In the code:** the top of `INGEST.PY` compares each file's modification time (`os.path.getmtime`) with what `indexed_files.json` remembers. Deleted files are removed with `table.delete(f"source = '...'")`.

### A2. Read the text page by page
* **In simple words:** Open each PDF and read the text of every page. Where a piece of text is in a Preeti-type font, convert it to real Nepali letters on the spot.
* **In the code:** `extract_text_from_file()` in `INGEST.PY`. It uses **PyMuPDF** to read every text span with its font name; if the font is `preeti`, `himali`, `kantipur`, `fontasy`, `bishall` or `sagarmatha`, the span goes through `convert_text()` from the `preeti_unicode` package. If PyMuPDF fails, it falls back to **pypdf** with `auto_convert_nepali()`.
* **Note:** `preeti_unicode` is installed on your laptop only, which is why documents must be indexed locally.

### A3. Detect which years a document covers
* **In simple words:** Work out that `Unified_directive_2082.pdf` is about 2081/2082, `Annual_Report_2025.pdf` about 2024/25, and so on, so year questions can be routed later.
* **In the code:** `detect_document_years()` (in `INGEST.PY` and `core/routing.py`). It reads years from the file name, from Preeti-coded cover pages (`@)&*` = २०७८), from Nepali ranges like २०७९/८०, from English ranges like 2023/24, and from years written after words like "directive" or "निर्देशन". Phone numbers and P.O. boxes are ignored.

### A4. Clean the text
* **In simple words:** Fix the damage the font conversion leaves behind: English words typed in Preeti (`ऋऋत्ख्` → CCTV), broken letter combinations (`पनर्ेछ` → पर्नेछ, `निक्ष्ोप` → निक्षेप), stray symbols (`æगÆ` → "ग", `बैंकिË` → बैंकिङ्ग), clause brackets (`९द्द०` → (२)).
* **In the code:** `decode_preeti_text()` in `core/preeti.py`, which runs in this order:
  1. `PREETI_CLEAN_REPLACEMENTS`: known English words typed in Preeti.
  2. `PREETI_LIGATURE_FIXES`: a short list of known misspellings.
  3. `repair_devanagari()`: general rules that only fix letter sequences that are **impossible** in correct Nepali, so correct text is never changed (moving a misplaced "र्" or "ि", half-letter + "f", stray glyphs).
  4. `PREETI_SECTION_DIGIT_MAP`: clause numbers such as `द्ध.` → `४.`.

### A5. Cut each page into chunks
* **In simple words:** A page is too long to compare as one piece, so it is cut into pieces of about 1,000 characters, cutting between paragraphs or sentences, never in the middle of a word. Each piece repeats the last ~250 characters of the previous one, so a rule cut in two still appears whole in one piece.
* **In the code:** `chunk_page_text()` in `INGEST.PY`.
* **Numbers that matter:** target 1,000 characters, maximum 1,500, overlap 250, pieces shorter than 50 characters are dropped.

### A6. Turn every chunk into numbers and save it
* **In simple words:** For each chunk, the embedding model produces its 384 numbers. The chunk text, its numbers, its page number and its file name are saved together.
* **In the code:** `embedding_model.encode(chunk)` in `INGEST.PY`, then `table.add(...)` (or `db.create_table(...)` the first time) into the LanceDB table **`bank_documents`**.
* **What is stored per chunk:** `text`, `vector` (384 numbers), `page`, `source` (file name). Nothing else.

### A7. Build the keyword index and remember what was done
* **In simple words:** Build an index of every word so keyword search is instant, like the index at the back of a book. Write down which files were processed and when.
* **In the code:** `table.create_fts_index("text", replace=True)` and `indexed_files.json`.

### A8. Document structure (read later, on demand)
These are not stored in the database; they are read straight from the PDF the first time they are needed, then kept in memory:
* **Where each directive starts and ends, and where the appendices (अनुसूची) begin:** `get_directive_layout()` in `core/routing.py`. It looks for headings like "इ.प्रा. निर्देशन नं. १३/०८२" and the "खण्ड ख" appendix section. Each appendix page is linked to the directive it belongs to.
* **The official title of each directive:** `get_directive_title()`, read from the heading on the directive's first page, e.g. "अनिवार्य मौज्दात/वैधानिक तरलता सम्बन्धी व्यवस्था".

---

## Part B: When the app starts

When someone opens the app (or Streamlit restarts it):

| What | In simple words | In the code (`app.py`) |
| :--- | :--- | :--- |
| Page settings | Title, wide layout, sidebar closed | `st.set_page_config(...)` |
| Look and feel | Colours, fonts, the "click outside to close sidebar" script | `CUSTOM_CSS`, `inject_sidebar_backdrop()` from `styles.py` |
| Groq key | Found in the environment, then Streamlit secrets, then `.env` | top of `app.py` |
| Embedding model + Groq client | Loaded **once** and shared by everyone, so it is not reloaded for every question | `load_models()` (`@st.cache_resource`) |
| Database | Opened from `./lancedb_data` | `get_live_table()` |
| Document list for the sidebar | How many chunks each document has, refreshed every 60 seconds | `get_cached_sources()` |
| Session memory | Empty chat history, empty translation cache, model usage counters | `st.session_state.messages`, `translation_cache`, `model_usage` |
| Pages | "Regulatory Assistant" (chat) and "Document Management" (admin, `/admin`) | `st.navigation([assistant_page, admin_page])` |

---

## Part C: The journey of one question

### Step 1: The question arrives
* **In simple words:** The employee types *"What is the SLR for finance companies?"* and presses Enter. The question appears on the right as a green bubble, and a "Searching…" indicator appears.
* **Other ways a question can arrive:** clicking an option on a clarification card (Step 5) sends that option's prepared question instead.
* **In the code:** `render_assistant_page()` in `app.py`: `st.chat_input(...)`, or `st.session_state.pending_query` / `pending_category` from a clicked card. The question is added to `st.session_state.messages`.
* **The sidebar choices also travel with the question:** **Category scope** (`selected_cat`: all / unified / payment / report / other) and **Document** (`selected_doc`).

### Step 2: Decide which documents to look in
* **In simple words:** Like a librarian deciding which shelf to search:
  * If the question **mentions a year** ("2080 को निर्देशन…"), search only that year's documents.
  * If it **mentions a category** ("payment directive", "annual report", "एकीकृत निर्देशन"), search only that kind of document.
  * If it mentions **two or more years** ("compare 2081 and 2082"), search all and balance later (Step 6).
  * Otherwise (our SLR example), search **everything**.
  * Clean the question for searching: remove the year words once the year has been used for routing, and split glued abbreviations ("ALMpolicy" → "ALM policy").
* **In the code:** `route_query()` in `core/context.py`, which uses:
  * `build_document_year_map()`: which years each document covers (from A3).
  * `extract_query_years()`: finds years in the question (Nepali or English digits, ranges like 2079/80, dates like 2082/2/12 via `parse_nepali_date()`), but **ignores amounts** like "Rs 2000" or "२००० रुपैयाँ".
  * `categorize_file()` in `core/ingestion.py`: decides a document's category from its text or file name.
  * `clean_query_for_search()`, `split_glued_words()`.
* **Output:** the years found, the documents to search (`effective_doc`), a small badge text ("Auto-routed to FY 2082"), and the cleaned search text.

### Step 2b: "Show me page 85": open that exact page
* **In simple words:** If the question asks for a page (*"page 85"*, *"pg 86"*, *"p. 85"*, *"पृष्ठ ८५"*, *"पेज ८५"*), there is nothing to search for: the app opens that exact page of the document, plus the next page in case a clause continues, and hands them to the AI. Steps 3–6 are skipped, so no Groq translation call is made.
  * The document comes from the question ("…एकीकृत निर्देशन", "…of payment directive", a year), a clicked card or the sidebar. If several editions match, the **newest** is used.
  * If no document is named, a card asks **which document** (the newest edition of each kind). Clicking one asks again with that document added.
  * Page numbers are **PDF page numbers**, the same numbers used in citations and by "Open Page". They can differ from the number printed at the bottom of the page (in the 2082 Unified Directive, PDF page 85 is printed page ८१).
* **In the code:** `extract_page_request()` and `plan_page_request()` in `core/context.py`, called from `app.py` right after Step 2.

### Step 3: Translate the key words (★ Groq call 1)
* **In simple words:** Most rules are written in Nepali, but employees ask in English, Nepali, or a mix. So the question is sent to Groq with the instruction *"give me the official NRB terms for this"*. For our example Groq answers something like: *"अनिवार्य नगद मौज्दात, वैधानिक तरलता अनुपात, वित्तीय कम्पनी"*. These extra terms help the search in Step 4.
* **In the code:** `expand_query_crosslingual()` in `core/search.py`. It picks one of four instruction texts depending on whether the question is **Nepali or English** (is at least 30% Devanagari?) and whether it is about **annual-report statistics**. It tries the models in `MODELS_TO_TRY` in order. If all fail, it returns nothing and the search simply continues without translation.
* **Memory:** the result is remembered for the rest of the session (`st.session_state.translation_cache`, and `_TRANSLATION_CACHE` for the server), so asking the same question again does not call Groq again.
* **Numbers that matter:** about **1,000–1,300 tokens** per new question; answer limited to 100 tokens (450 for gpt-oss models).
* **Rule:** this prompt contains only **term translations**, never figures or answers (they once leaked into it and pointed searches at outdated numbers).

### Step 4: Search the database (four searches, one combined score)
This is the heart of the system: `hybrid_search()` in `core/search.py`. It runs **four separate searches** and then combines them, because each kind of search catches things the others miss.

**4a. First, understand what kind of question it is**
* **Directive question?** Words like *limit, rule, provision, penalty, fee, rate, requirement, must, allowed* or *निर्देशन, सीमा, व्यवस्था, शुल्क…* → `has_directive_intent`.
* **Annual-report question?** Words like *annual report, NPL ratio, total branches, list of finance companies, profit, loss* or *वार्षिक प्रतिवेदन, नाफा, घाटा…* (and no directive words) → `is_report_query`.
* **Asking for a specific directive?** "Directive 13" / "निर्देशन नं. १३" → `extract_target_directive_number()`.
* **Asking for a form/schedule?** *अनुसूची, फाराम, ढाँचा, schedule, annex, form, format* → `wants_schedule`.

Our example contains "SLR" (no intent words), so it is treated as a normal directive-style question.

**4b. The four searches**

| # | Search | What it looks for | Results kept |
| :---: | :--- | :--- | :---: |
| 1 | **Meaning search** on the question | chunks whose 384 numbers are closest to the question's | top 80 |
| 1b | **Chapter search** (only if a directive number was asked) | the same, but only inside that directive's pages | top 20 |
| 2 | **Meaning search** on Groq's translated terms (Step 3) | same idea, using the Nepali terms | top 80 |
| 3 | **Keyword search** on the question | chunks containing the question's words, plus glossary words | top 80 |
| 4 | **Keyword search** on each translated term | each term separately | top 20 each |

How the **keyword search (3)** prepares its words:
* `extract_meaningful_keywords()` in `core/lexicon.py`:
  * drops common words (`STOP_WORDS`: *what, is, the, के, कति, छ…*, 82 of them);
  * adds the singular of English plurals (*ATMs → ATM*);
  * adds Nepali words without their endings (*कर्जाको → कर्जा*, endings like को, का, मा, ले, लाई, बाट, हरू, सम्बन्धी, मार्फत…);
  * cleans spelling with `normalize_devanagari()`, the same repair as Part A, so questions and documents match.
* The **glossary** `BANKING_DOMAIN_LEXICON` (200 entries in `core/lexicon.py`) adds translations: *"slr" → "वैधानिक तरलता अनुपात", "तरल सम्पत्ति", "SLR"*. It contains **only words, never numbers or answers**.

**4c. Combine the four lists into one score per page**
* **In simple words:** Each search is like a judge ranking pages. A page ranked high by several judges wins. Being 1st in a list is worth more than being 50th.
* **In the code:** "Reciprocal Rank Fusion": for every page, add up `weight ÷ (30 + rank)` from each list:

| From search | Weight |
| :--- | :---: |
| 1 / 1b. Meaning search on the question | 0.8 |
| 2. Meaning search on translated terms | 0.8 |
| 3. Keyword search on the question | 1.3 |
| 4. Keyword search on translated terms: **only the best term counts** (`TRANSLATED_PHRASE_WEIGHT`) | 0.8 |

The translation used to have so much weight that it could outvote the question itself; now it can help but never dominate.

**4d. Adjust for which edition is current**
The database holds several editions (2077–2082 directives, 2024 and 2025 reports). Without adjustment, old copies of the same rule would compete with the current one. Multipliers:

| Question type | Page from… | Multiplier |
| :--- | :--- | :---: |
| Directive / normal | newest directive year (2082) | × 1.8 |
| | one year older (2081) | × 0.75 |
| | older directives | × 0.4 |
| | annual reports, when the question has directive words (or the report is old) | × 0.4 |
| | latest annual reports, when the question is **neutral** | × 1.0 |
| Annual-report question | newest report (2025) | × 1.6 |
| | previous report (2024) | × 1.1 |
| | directives | × 0.35 |

**4e. Adjust for directive number and appendices**
* If the question names a directive ("Directive 13"), pages inside that directive × **5**, everything else × **0.02**. (This is also what happens when someone clicks a chapter card.)
* Appendix/schedule pages (forms, reporting formats, the English Capital Adequacy Framework) × **0.7**, unless the question asks for a form or schedule (`SCHEDULE_PAGE_WEIGHT`, checked with `is_schedule_page()`).

**4f. Pick the final 8, without filling them with copies**
* **In simple words:** Take pages from the highest score down, but allow at most **4 pages from the current main document** and **1 page from each other document** (for example an older edition), so the 8 slots are not filled with the same rule repeated across editions. If slots are left, fill them with the next best pages.
* **In the code:** the "Diversity capping" block at the end of `hybrid_search()`. If a specific document was chosen in the sidebar or by routing, it simply takes the top 8 by score.

**Our example:** `Unified_directive_2082.pdf`, page 120 (the SLR rule) ends up near the top, along with page 118 (CRR) and related pages.

### Step 5: Is the question too vague? (option cards)
* **In simple words:** If someone types just *"loan"* or *"deposit"*, answering would be a guess. Instead, the app shows clickable options (a "card"). Clear questions like our SLR example skip this step.
* **In the code:** `detect_query_disambiguation()` in `core/search.py`, in this order:
  1. **Clear enough? Answer directly.** `is_specific_query()` returns yes if the question contains an abbreviation in capitals (SLR, TTR, ALM…), a known regulatory term (`SPECIFIC_ANCHORS`: LTV, CRR, single obligor, CCTV…), a question or attribute word (*what, how, कति, limit, rate, सीमा, दर…*, `REGULATORY_MODIFIERS`) together with at least one other word, or 4+ words that are not a greeting.
  2. **Greeting or empty?** *hi, hello, help, rules, नमस्ते…* (`UNCLEAR_QUERY_PATTERNS`) → a card with suggested example questions (`VERIFIED_SUGGESTION_PROMPTS`).
  3. **"loan" or "kyc"?** → two hand-written cards (`BROAD_TOPICS`), kept because they are better than the automatic ones for these words.
  Steps 4 and 5 only apply to **very short questions (1–2 words)** or bare broad words such as *fees, interest rate, penalty* (`POLYSEMOUS_CROSS_DIRECTIVE_PATTERNS`):
  4. **Results spread over different kinds of documents** (for example payment directive and unified directive, with no single document holding 70% of the top 8 results)? → options per document type, and per chapter of the Unified Directive.
  5. **Results spread over several chapters of one directive** (no chapter holding 70%)? → options per chapter. Chapters are worked out from which directive each found page belongs to (`extract_matched_chapters_from_chunks()`, `get_directive_for_page()`), and labelled with the **real titles from the PDF** (`get_directive_title()`).
* **When a card option is clicked:** its prepared question (for example *"deposit निर्देशन नं. 16"*) becomes the new question and the whole journey starts again from Step 1. The "निर्देशन नं. 16" part triggers the ×5 boost in Step 4e.
* **A card costs no Groq tokens for the answer** (only Step 3 ran), and it is logged with status `card`.

### Step 6: Comparison questions: search each year separately
* **In simple words:** For *"compare the ATM limit in 2081 and 2082"*, searching all documents together lets the newest year crowd out the older one (Step 4d prefers the current edition). So each year is searched **on its own**, inside that year's documents, and the results are alternated 2081, 2082, 2081, 2082… The year numbers and words like *compare, between, vs, तुलना* are removed from these per-year searches, because each search already knows its year.
* **In the code:** `search_for_question()` in `core/context.py`. For one year or no year it simply calls `hybrid_search()`; for two or more years (and no document chosen in the sidebar) it calls `hybrid_search()` once per year and merges the results.

### Step 7: Rebuild the pages the AI will read
* **In simple words:** The search found *chunks*; the AI is given the *page* around each chunk so it sees the whole rule. Repeated text from overlapping chunks is removed, Preeti damage is cleaned again, very long pages are trimmed to the part around the match, and every page gets a label saying which document, page and directive it is.
* **In the code:** `build_page_context()` in `core/context.py`:
  * `load_page_text()` fetches all chunks of that page from the database.
  * `join_chunks_without_overlap()` glues them back together **without** repeating the 250-character overlaps (otherwise about 20% of a long page was repeated).
  * `decode_preeti_text()` cleans the text (Part A4).
  * If the page is longer than **2,600 characters**, a 2,600-character window centred on the matching chunk is kept.
  * Each page gets a header, for example:
    `[कागजात: Unified_directive_2082.pdf | पृष्ठ: 120 | निर्देशन नं. १३: अनिवार्य मौज्दात/वैधानिक तरलता सम्बन्धी व्यवस्था]`
    For appendix pages: `… | अनुसूची (निर्देशन नं. १: न्यूनतम पुँजीकोष सम्बन्धी व्यवस्था)]`
    (made by `get_unified_directive_for_page()` in `core/routing.py`).
* **Numbers that matter:** at most **5 pages** or **8,000 characters** in total, whichever comes first. This limit protects the Groq free-tier limit of roughly 7,000–10,000 input tokens per minute; raising it costs tokens on every question.

### Step 8: Write the instructions for the AI
* **In simple words:** The AI receives a fixed set of rules ("answer only from these pages, cite document and page, answer in the question's language, no emojis…") followed by the pages from Step 7.
* **In the code:** `build_rag_prompt(context_text)` in `core/llm.py`, 14 rules, including:
  * answer in Nepali if asked in Nepali, English if asked in English (1–2);
  * give exact numbers and quote clauses, always cite document and page (3–5, 8);
  * reason about legal wording such as "X बाहेक" (6);
  * only say *"उपलब्ध कागजातमा यो जानकारी फेला परेन / Information not found in the documents"* when the subject is truly absent, and never claim a limit does not exist just because it is missing from the pages (7);
  * prefer the latest directive unless a comparison is asked (9);
  * no internal "thinking" text in the answer, clean tables (10–11);
  * look for exceptions in other directives, keep provision types apart (12);
  * trust the directive number in the page header (13);
  * formal tone, no emojis (14).
* **Rule:** these instructions contain reasoning only, never facts or figures, so they cannot go out of date when NRB changes a number.

### Step 9: Ask the AI for the answer (★ Groq call 2)
* **In simple words:** The instructions + pages + question are sent to Groq. If the first model is busy or the request is too big, the app quietly tries again and then tries the next model.
* **In the code:** `call_groq_with_retry()` in `core/llm.py`:
  * models in order: `qwen/qwen3.8-27b` → `openai/gpt-oss-120b` → `openai/gpt-oss-20b` (`MODELS_TO_TRY`);
  * 2 attempts per model; on errors 429 (rate limit), 413 (too large), 500/503, connection or timeout it waits 0.4 s and retries, other errors move to the next model;
  * `temperature=0.0` (same question → same answer as far as possible), `max_tokens=2500`, `stream=True`.
* **Numbers that matter:** about **3,000–5,500 tokens** per question (instructions + up to 8,000 characters of pages + question + answer).

### Step 10: Show the answer as it is written
* **In simple words:** The answer appears word by word with a "thinking…" indicator first. If the AI returns nothing, the standard "not found" sentence is shown. Under the answer: the time taken and which model answered.
* **In the code:** the streaming loop in `render_assistant_page()` (`app.py`). An approximate token count is added to `st.session_state.model_usage`.

### Step 11: Find the cited pages and show the sources panel
* **In simple words:** Read the AI's answer and find every *"document name + page number"* it mentions, so the right-hand panel can show "Open Page 120 ↗" buttons that open the PDF at that page. Other pages that were searched are listed under "Other reference pages".
* **In the code:** `extract_cited_sources()` in `core/search.py`:
  1. looks for every known file name followed or preceded by "page / पृष्ठ / p." and a number (longest names first, so `directive_2082.pdf` is not confused with `Unified_directive_2082.pdf`);
  2. then common citation formats like `[कागजात: … | पृष्ठ: …]`;
  3. if nothing was found, matches the retrieved pages against the answer text;
  4. if still nothing, falls back to the top search result.
  Then sorts them (matching document/year first, then order of appearance).
* **The panel:** `render_right_sources_panel()` in `app.py`. **"Open Page N ↗"** opens the **whole PDF at page N** in the bundled **PDF.js viewer** (Mozilla's free viewer, in `static/pdfviewer/`), using a link like `app/static/pdfviewer/web/viewer.html?file=../../Unified_directive_2082.pdf#page=142` (made by `pdf_page_link()`). The browsers' own PDF viewers are not used because Chrome and Edge often ignore `#page=N` and open page 1. Streamlit serves the PDFs and the viewer from the `static/` folder, which holds copies of the PDFs in `File_System/`.
* The finished answer, its sources and the related pages are saved in `st.session_state.messages`, so they stay visible while the tab is open.

### Step 12: Save the question in the log
Explained in detail in Part D. In short: `log_event()` saves the question, how it ended, which pages were used, the model and the time, without slowing the answer.

---

## Part D: How questions are stored

There are **three** different kinds of storage. It helps to keep them apart.

### D1. The chat on screen (temporary)
* **What:** the conversation in the browser tab: questions, answers, sources, cards.
* **Where:** `st.session_state.messages` (in the app's memory, per browser tab).
* **How long:** until the tab is closed, the page is refreshed, or "Clear Chat History" is pressed. It is **not** written anywhere permanent.
* Also temporary: `translation_cache` (Step 3) and `model_usage` (token counters).

### D2. The question log (permanent)
* **Why:** to find questions the system could not answer, so they can be fixed and added to the tests.
* **In the code:** `core/query_log.py`.

**What is recorded: one row per event, with these columns (`COLUMNS`):**

| Column | Meaning | Example |
| :--- | :--- | :--- |
| `timestamp` | when, in UTC (Nepal time = UTC + 5:45) | 2026-12-01T03:35:22+00:00 |
| `id` | a random 12-character id linking feedback to its question | 90c2464e7585 |
| `event` | `question`, `feedback`, or `connection_test` | question |
| `question` | exactly what the employee typed | What is the SLR for finance companies? |
| `status` | how it ended: `answered`, `not_found`, `card`, `error` | answered |
| `scope` | which documents were searched (Step 2) | All Documents |
| `pages` | the pages given to the AI (Step 7) | Unified_directive_2082.pdf p120; … |
| `model` | which Groq model answered | openai/gpt-oss-120b |
| `latency_s` | seconds taken | 2.98 |
| `answer_preview` | first 300 characters of the answer, or the card options, or the error | … |
| `feedback` | 👍 or 👎 (on `feedback` rows) | 👎 |

**When rows are written:**
* a card is shown → `status = card` (in `app.py`, Step 5);
* an answer is finished → `status = answered`, or `not_found` if the answer contains the "not found" sentence (`answer_status()` checks for `NOT_FOUND_MARKERS`);
* something crashed → `status = error`;
* someone clicks 👍/👎 under an answer → a separate `feedback` row with the same `id` (`st.feedback(...)` → `_record_feedback()` in `app.py`).

**How it is written without slowing anything down:** `log_event()` hands the row to a background thread (`threading.Thread`), so the answer is never delayed, and any failure (no internet, wrong key) is silently ignored. Logging can never break an answer.

**Where it is written: Google Sheet or local file:**

| Situation | Where rows go | Lasts? |
| :--- | :--- | :--- |
| Streamlit secrets contain `[query_log] sheet_id` and a Google key | the **Google Sheet** (`_worksheet()` uses the `gspread` library) | ✅ permanent |
| No Google setup (normal on your laptop) | the file **`logs/questions.jsonl`** (one row per line; git ignores it) | ✅ on your laptop; ❌ online, because Streamlit Cloud wipes files on restart |

**The Google key can be given in two ways** (in Streamlit secrets):
* `gcp_service_account_json = '''<the whole downloaded JSON key file>'''` (easiest; accepted above or inside `[query_log]`, and even if the outer `{ }` were lost while copying), or
* a `[gcp_service_account]` section with the key's fields.
`sheet_id` may be the full sheet link or just the ID.

**If the sheet does not connect,** `_explain_sheet_error()` turns the problem into a plain sentence (sheet not shared with the robot email, Sheets API not enabled, key pasted wrongly, …), shown on the admin page.

### D3. Reading the log: the admin page
* **Where:** Document Management page → **Question log** (`render_question_log()` in `app.py`). It is on the admin page because it shows everyone's questions.
* **What you see:**
  * a green/yellow box saying where questions are saved and, if not the Google Sheet, why (`sheet_status()`);
  * a **Test connection** button (`test_sheet_connection()`): retries without restarting and writes one test row;
  * counts: questions asked, questions needing review, 👎 count;
  * **Needs review**: questions with `not_found`, `error`, `card`, or 👎, newest first (`questions_with_feedback()` joins each question with its latest feedback);
  * all questions, and a **Download CSV** button.
* **Privacy:** the chat page shows *"Questions and 👍/👎 feedback are recorded to improve this assistant."* No names or logins are recorded (the app has no login yet).

### What is NOT stored anywhere
* the full answers (only the first 300 characters in the log);
* who asked (no login);
* the Groq translation terms;
* the database is never changed by asking questions; only Part A (indexing) changes it.

---

## Part E: Where Groq tokens are spent (and where they are not)

| Step | Runs where | Groq tokens |
| :--- | :--- | :---: |
| 1, 2: receive, route | your computer | 0 |
| **3: translation** (`expand_query_crosslingual`) | **Groq** | **~1,000–1,300** (once per new question; cached after) |
| 4: four searches + scoring (`hybrid_search`, glossary, weights) | your computer | 0 |
| 5: option cards | your computer | 0 |
| 6, 7: balance + rebuild pages | your computer | 0 |
| 8: write instructions | your computer | 0 (but their **length** counts in step 9) |
| **9: the answer** (`call_groq_with_retry`) | **Groq** | **~3,000–5,500** |
| 10, 11, 12: show, cite, log | your computer (+ Google Sheet) | 0 |

**Things that would increase tokens:** a longer translation prompt (Step 3), more AI rules in `core/llm.py` (Step 8), a higher context limit (5 pages / 8,000 characters in `core/context.py`), longer answers.
**Things that do NOT:** more glossary entries, more search rules or weights, more test questions, the question log.

---

## Part F: How the search is tested

* **`tests/eval_cases.py`:** 66 questions with answers verified directly in the PDFs (asked in proper English, proper Nepali, sloppy English, romanized Nepali, abbreviations, year and comparison questions, and the supervisor's sheet), plus behaviour checks (which questions should get a card).
* **`tests/run_eval.py`:** runs every question through **the same code as the app** (Steps 2–7, from `core/`) and checks whether the verified answer text is inside the pages the AI would receive. It never calls Groq.
  * `python tests/run_eval.py`: without translation.
  * `python tests/run_eval.py --expansion`: with **recorded** Groq translations (`tests/expansions.json`, made once by `tests/record_expansions.py`), i.e. exactly what the live app does, at no token cost.
  * It compares with the saved baseline and reports any question that got worse (a **regression**). A change is only kept with **0 regressions in both modes**.
* It also simulates clicking every chapter card and checks that the pages returned belong to the chapter named on the card.

---

## Part G: "I want to change X": where to look

| I want to… | File | Look for |
| :--- | :--- | :--- |
| add or remove documents | `File_System/` + run `INGEST.PY` | then commit `lancedb_data/` and `indexed_files.json` |
| change how text is cut into chunks | `INGEST.PY` | `chunk_page_text()` (then rebuild the database) |
| fix a new Preeti spelling problem | `core/preeti.py` | `repair_devanagari()`, `_GLYPH_FIXES` |
| add a word translation | `core/lexicon.py` | `BANKING_DOMAIN_LEXICON` (words only, no numbers) |
| change which words are ignored | `core/lexicon.py` | `STOP_WORDS` |
| change year / category routing | `core/context.py`, `core/routing.py` | `route_query()`, `extract_query_years()` |
| change search weights | `core/search.py` | `hybrid_search()`, `TRANSLATED_PHRASE_WEIGHT`, `SCHEDULE_PAGE_WEIGHT`, `max_for_doc` |
| change the translation instructions | `core/search.py` | `expand_query_crosslingual()` (costs tokens; re-record test translations) |
| change when option cards appear | `core/search.py` | `detect_query_disambiguation()`, `is_specific_query()` |
| change how many pages the AI reads | `core/context.py` | `MAX_CONTEXT_PAGES`, `MAX_CONTEXT_CHARS`, `PAGE_WINDOW_CHARS` (costs tokens) |
| change the AI's rules | `core/llm.py` | `build_rag_prompt()` (costs tokens; never add facts) |
| change the AI models | `core/llm.py` | `MODELS_TO_TRY` |
| change what is logged | `core/query_log.py` | `COLUMNS`, `log_event()`; calls in `app.py` |
| check nothing broke | `tests/` | `python tests/run_eval.py` and `python tests/run_eval.py --expansion` |

Related guides: `docs/HOW_PROBLEMS_WERE_SOLVED.md` (why things are built this way), `docs/SEARCH_AND_DISAMBIGUATION_EXPLAINED.md`, `docs/SYSTEM_DOCUMENTATION.md`.
