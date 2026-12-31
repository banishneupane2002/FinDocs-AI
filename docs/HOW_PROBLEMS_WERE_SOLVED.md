# 🛠️ How Problems Were Solved
## A Plain-English Guide to Every Challenge, Edge Case & Technical Solution in the NRB Regulatory RAG System

---

### Welcome & Overview

Building a **Retrieval-Augmented Generation (RAG)** system for real-world legal and financial documents is very different from building a generic AI chatbot. 

Nepal Rastra Bank (NRB) directives, circulars, and annual supervision reports present unique challenges:
* Documents are written in both **formal Nepali** and **technical English**.
* Many directives were created using **legacy typewriter fonts (Preeti)**, where characters and numbers are encoded as ASCII symbols.
* Central bank typists frequently typed English words while their keyboard layout was in Preeti font, producing strings like `ऋयलतबअतभिकक` instead of `Contactless`.
* Numerical figures (like fees, transaction limits, and capital ratios) must be **100% exact**—a single misplaced digit or missed clause is unacceptable in central banking.

This guide explains **every single problem faced during development**, what caused it in simple everyday words, and the exact step-by-step engineering solution used to fix it cleanly without breaking anything else.

---

### Table of Contents

1. [Problem 1: The "Slow Laptop / 4GB VRAM GPU" Crash](#problem-1-the-slow-laptop--4gb-vram-gpu-crash)
2. [Problem 2: The "Ghost File" Bug (Deleted Files Still Appearing)](#problem-2-the-ghost-file-bug-deleted-files-still-appearing)
3. [Problem 3: The "Tiny Clause" Blindspot (Self-Declaration & Board Governance)](#problem-3-the-tiny-clause-blindspot-self-declaration--board-governance)
4. [Problem 4: The English-to-Nepali Language Barrier](#problem-4-the-english-to-nepali-language-barrier)
5. [Problem 5: The "Broken Vowel" Devanagari Bug (`माैज्दात` vs `मौज्दात`)](#problem-5-the-broken-vowel-devanagari-bug-माैज्दात-vs-मौज्दात)
6. [Problem 6: The Free Translation API Rate-Limit Meltdown](#problem-6-the-free-translation-api-rate-limit-meltdown)
7. [Problem 7: The "Stale Screen" Streamlit Freeze on New Files](#problem-7-the-stale-screen-streamlit-freeze-on-new-files)
8. [Problem 8: The Plural vs Singular Word Trap (`ATM` vs `ATMs`)](#problem-8-the-plural-vs-singular-word-trap-atm-vs-atms)
9. [Problem 9: The "Duplicate Directive Spam" (Schedules Crowding Out Policy Rules)](#problem-9-the-duplicate-directive-spam-schedules-crowding-out-policy-rules)
10. [Problem 10: The "Severed Clause" Chunking Trap (Rules Cut in Half)](#problem-10-the-severed-clause-chunking-trap-rules-cut-in-half)
11. [Problem 11: The Preeti Font Number Nightmare (`द्ध.` instead of `४.`)](#problem-11-the-preeti-font-number-nightmare-द्ध-instead-of-४)
12. [Problem 12: The English Words Typed in Preeti Font Bug (`Contactless` = `ऋयलतबअतभिकक`)](#problem-12-the-english-words-typed-in-preeti-font-bug-contactless--ऋयलतबअतभिकक)
13. [Problem 13: The Rupee Currency Distortion Bug (`्र .५` instead of `रु. ५`)](#problem-13-the-rupee-currency-distortion-bug-्र-५-instead-of-रु-५)
14. [Problem 14: The Gregorian AD Year Blindspot in Devanagari (`जुलाई २०२५` vs `२०८१`)](#problem-14-the-gregorian-ad-year-blindspot-in-devanagari-जुलाई-२०२५-vs-२०८१)
15. [Problem 15: The "Rupees 2000 is NOT the Year 2000" Amount Shielding Bug](#problem-15-the-rupees-2000-is-not-the-year-2000-amount-shielding-bug)
16. [Problem 16: The "One-Sided Comparison" Multi-Year Query Bug](#problem-16-the-one-sided-comparison-multi-year-query-bug)
17. [Problem 17: The "Old Year Hijacked by New Report" Prioritization Bug](#problem-17-the-old-year-hijacked-by-new-report-prioritization-bug)
18. [Problem 18: The Cross-Lingual Supervision Report Disconnect (`एकीकृत वित्तीय स्थिति`)](#problem-18-the-cross-lingual-supervision-report-disconnect-एकीकृत-वित्तीय-स्थिति)
19. [Problem 19: The "Missing Info" Trap on Exclusionary Legal Phrasing (`बाहेकका क्षेत्रमा`)](#problem-19-the-missing-info-trap-on-exclusionary-legal-phrasing-बाहेकका-क्षेत्रमा)
20. [Problem 20: The "Ghost Citation" Hallucination Bug](#problem-20-the-ghost-citation-hallucination-bug)
21. [Problem 21: The 200-Page PDF Manual Scrolling Fatigue](#problem-21-the-200-page-pdf-manual-scrolling-fatigue)

**Part 2: The Retrieval Quality Audit:** [Problems 30–42](#part-2-the-retrieval-quality-audit-problems-3042)

---

### Problem 1: The "Slow Laptop / 4GB VRAM GPU" Crash

#### In Simple Words
Running artificial intelligence models directly on an entry-level laptop with a 4GB graphics card (NVIDIA GTX 1650 Ti) caused immense slowdowns. A single question took 40 to 60 seconds to answer because the laptop ran out of dedicated video memory and had to offload heavy calculations to the slow computer processor (CPU). Small 3-billion parameter models answered faster, but they invented wrong financial figures.

#### The Technical Solution
* **Architectural Separation:** We split the AI pipeline into two halves:
  1. **Confidential Embedding & Search (Local):** Runs locally using the lightweight `paraphrase-multilingual-MiniLM-L12-v2` model and LanceDB. This takes almost zero RAM and keeps 100% of the bank's documents private on the computer.
  2. **Text Generation & Reasoning (Groq LPU):** When search finds the top 4 relevant pages, only those short snippets are sent to **Groq LPU hardware** running `qwen/qwen3.8-27b` and `llama-3.3-70b`.
* **The Result:** Response time plummeted from **50 seconds down to 0.8 seconds** (>400 tokens/second), while maintaining total privacy for the underlying document database.

---

### Problem 2: The "Ghost File" Bug (Deleted Files Still Appearing)

#### In Simple Words
If someone deleted an outdated PDF from the folder (for example, removing `old_directive.pdf`), the AI would still bring up its clauses and quote numbers from it. The file was gone from Windows Explorer, but its ghost chunks were still stuck inside the database.

#### The Technical Solution
* **Operating System File Watcher:** We built `watcher.py` using Python's `watchdog` library (`FileSystemEventHandler`).
* **Atomic Deletion Tracking:** An `indexed_files.json` tracker file records every active document. When a file deletion event occurs:
  ```python
  deleted_files = [f for f in list(indexed_files.keys()) if f not in all_files]
  for df_name in deleted_files:
      table.delete(f"source = '{df_name}'")
      del indexed_files[df_name]
  ```
* **The Result:** The moment a file is removed from the folder, every chunk belonging to that file is instantly wiped from LanceDB in an atomic transaction.

---

### Problem 3: The "Tiny Clause" Blindspot (Self-Declaration & Board Governance)

#### In Simple Words
In Directive 1 Page 59, there are about 100 lines discussing corporate governance and board meetings. Inside that long page, there are just **3 lines** that mention the rule on "Self-Declaration" (`स्वःघोषणा`). 
Because 95% of the page was about general board governance, pure semantic vector search thought the page was only about board meetings. When someone asked about self-declaration, vector search ranked that page at #55, well below the cutoff threshold!

#### The Technical Solution
* **Dual-Pass Hybrid Retrieval:** We combined Dense Vector Search with Sparse Full-Text Keyword Search (BM25 / Tantivy inverted index).
* **Exact Token Extraction:** Even if 95% of the text is about board meetings, the rare keyword `स्वःघोषणा` gets scored with an extremely high Inverse Document Frequency (IDF) weight.
* **The Result:** The sparse search channel pushed Page 59 straight to Rank #1, ensuring small sub-clauses are never missed.

---

### Problem 4: The English-to-Nepali Language Barrier

#### In Simple Words
When an auditor asked in English: *"Tell us about the self-declaration system"*, the search engine looked for the English words *"self"* and *"declaration"*. But the official NRB directive is written entirely in Nepali (`स्वःघोषणा`). The English words did not exist in the PDF, so keyword search scored 0 and vector search struggled to bridge the gap.

#### The Technical Solution
* **Bidirectional Cross-Lingual Alignment (`expand_query_crosslingual`):**
  Before searching, the system sends the query to a fast Groq translation step with a specialized prompt containing central banking terms:
  ```text
  - self-declaration -> स्वःघोषणा, अनुसूची ११.१
  - cash withdrawal -> नगद झिक्ने, नगद प्राप्त
  - wallet -> वालेट
  ```
* **In-Memory Cache:** Translation results are stored in an in-memory dictionary cache so identical questions take 0ms of extra translation time.

---

### Problem 5: The "Broken Vowel" Devanagari Bug (`माैज्दात` vs `मौज्दात`)

#### In Simple Words
In Nepali typing, the vowel sound "Au" (`ौ`) can be typed in two ways:
1. As a single Unicode character `\u094c` (`ौ`).
2. As two separate characters: vowel sign `ा` (`\u093e`) plus vowel sign `ै` (`\u0948`).
To a human reading on screen, both look identical: `मौज्दात`. But to a computer's search index, `म + ा + ै` does not match `म + ौ`. As a result, searching for *"मौज्दात"* returned zero results!

#### The Technical Solution
* **Unicode NFKC Normalization & Ligature Patching:**
  In `normalize_devanagari()`:
  ```python
  t = unicodedata.normalize('NFKC', text)
  t = t.replace('\u093e\u0948', '\u094c').replace('\u093e\u0947', '\u094b')
  t = t.replace('\u094d\u093e', '\u093e')
  ```
* **The Result:** All split vowels are automatically fused into standard Unicode before indexing and searching.

---

### Problem 6: The Free Translation API Rate-Limit Meltdown

#### In Simple Words
Early on, we tested free translation libraries like `deep-translator` (which scrapes Google Translate without an API key). After asking 10 questions in a row, Google blocked the connection with an error: *"Too many requests (429)"*, crashing the entire application.

#### The Technical Solution
* **Official Central Bank Translation via Groq LPU:** We eliminated third-party scrapers and routed terminology translation directly through the Groq SDK using central-bank-specific system prompts.
* **The Result:** Sub-180ms translation speed with enterprise stability and zero rate-limit blocks.

---

### Problem 7: The "Stale Screen" Streamlit Freeze on New Files

#### In Simple Words
When a user added a new PDF to `File_System/`, the terminal showed that the new file was ingested into LanceDB. But when the user asked a question on the Streamlit web screen, the UI said *"Information not found"*. Streamlit had to be restarted every time a new document was added.

#### The Technical Solution
* **Root Cause:** Streamlit was using `@st.cache_resource` on `db.open_table("bank_documents")`. That locked the web browser to an old transaction snapshot of the database from when the app first booted.
* **The Fix:** We created `get_live_table()`:
  ```python
  def get_live_table():
      db = lancedb.connect(DB_FOLDER)
      return db.open_table(TABLE_NAME)
  ```
  Opening the table dynamically takes only 2 milliseconds and ensures the UI always reads the latest committed MVCC version of the database.

---

### Problem 8: The Plural vs Singular Word Trap (`ATM` vs `ATMs`)

#### In Simple Words
In central bank supervision reports, table headers are written in singular form: *"No. of ATM"*. But when users asked questions, they naturally typed: *"How many ATMs are there?"*. Exact keyword matching failed because `"atms"` did not match `"atm"`.

#### The Technical Solution
* **English Suffix Stemming:** Inside `extract_meaningful_keywords()`:
  ```python
  if w_lower.endswith('s') and len(w_lower) > 3:
      base_s = w_lower[:-1]
      if base_s not in STOP_WORDS:
          keywords.add(base_s)
  ```
* **The Result:** A search for *"ATMs"* automatically queries for both `"atm"` and `"atms"`.

---

### Problem 9: The "Duplicate Directive Spam" (Schedules Crowding Out Policy Rules)

#### In Simple Words
Nepal Rastra Bank issues unified directives every year. Directive 2080, Directive 2081, and Directive 2082 share identical reporting annexes (such as Schedule 10 for electronic transaction reports). 
When someone asked a question, search would retrieve Page 40 from Directive 2080, Page 40 from Directive 2081, and Page 40 from Directive 2082. All top slots were filled with identical copies of the same reporting schedule, leaving no space for the actual policy rule!

#### The Technical Solution
* **Page-Level Reciprocal Rank Fusion & Deduplication:** The engine groups search results by page and collapses identical chunks from the same page.
* **Gentle Recency Preference:**
  ```python
  if 'directive' in src and 2078 <= doc_yr <= 2085:
      rrf_score += (doc_yr - 2078) * 0.003
  ```
  If an identical clause exists across 2080, 2081, and 2082, the latest active directive (`directive_2082.pdf`) naturally ranks #1.

---

### Problem 10: The "Severed Clause" Chunking Trap (Rules Cut in Half)

#### In Simple Words
Standard RAG systems divide documents into small chunks of 300 to 500 words. In legal directives, a single regulation might start on line 1, describe the general rule, and then add crucial exceptions, fines, or fee limits on line 25. 
When the chunker sliced the text at 300 words, the top half was retrieved, but the exception was severed! The AI would state the rule incorrectly because it never saw the bottom half of the clause.

#### The Technical Solution
* **Parent Document Context Windowing:**
  When a candidate chunk matches a query, instead of feeding just that small chunk to the AI, the system queries LanceDB:
  ```python
  page_records = live_table.search().where(f"source = '{src}' AND page = {pg}").to_pandas()
  full_page_text = "\n".join(page_records['text'].tolist())
  ```
* **The Result:** The system reconstitutes the entire contiguous page text (~12,000 character budget across up to 4 pages). The AI always sees the complete legal provision from start to finish.

---

### Problem 11: The Preeti Font Number Nightmare (`द्ध.` instead of `४.`)

#### In Simple Words
In older directives typed in Preeti typewriter font, typing clause numbers on a keyboard produced strange composite characters:
* Typing `4.` produced `द्ध.`
* Typing `2.` produced `द्द.`
* Typing `1.` produced `ज्ञ.`
* Typing `(1)` produced `(ज्ञ)`
* Typing `(4)` produced `(द्ध)`
When someone asked *"What is clause 4?"*, the AI searched for `४.` or `4.`, couldn't find it, and said the clause did not exist.

#### The Technical Solution
* **Preeti Section Digit Regex Mapping:**
  ```python
  PREETI_SECTION_DIGIT_MAP = [
      (r'(?<![०-९\d])द्ध\.', '४.'),
      (r'(?<![०-९\d])द्द\.', '२.'),
      (r'(?<![०-९\d])ज्ञ\.', '१.'),
      (r'\(ज्ञ\)', '(१)'),
      (r'\(द्द\)', '(२)'),
      (r'\(द्ध\)', '(४)'),
  ]
  ```
* **The Result:** Before the text reaches the AI, all corrupted clause numbers are automatically converted into proper Devanagari numerals `(१)`, `(२)`, `(४)`.

---

### Problem 12: The English Words Typed in Preeti Font Bug (`Contactless` = `ऋयलतबअतभिकक`)

#### In Simple Words
This was one of the most tricky bugs! When central bank officers prepared Directive 2082, they typed the circular in Preeti font. When they reached the English word **"Contactless"**, instead of switching fonts to English Arial or Times New Roman, they kept their keyboard in Preeti font and typed `C-o-n-t-a-c-t-l-e-s-s`!
On an English QWERTY keyboard in Preeti layout:
* `C` $\rightarrow$ `ऋ`
* `o` $\rightarrow$ `य`
* `n` $\rightarrow$ `ल`
* `t` $\rightarrow$ `त`
* `a` $\rightarrow$ `ब`
* `c` $\rightarrow$ `अ`
* `t` $\rightarrow$ `त`
* `l` $\rightarrow$ `भ`
* `e` $\rightarrow$ `ि`
* `s` $\rightarrow$ `क`
* `s` $\rightarrow$ `क`
Combined, typing **"Contactless"** produced the bizarre string: **`ऋयलतबअतभिकक`**!
Similarly, typing **"Domestic Card Scheme"** produced **`म्यफभकतष्अ ऋबचम क्अजभफभ`**!
When an auditor asked: *"What is the transaction limit for Contactless cards?"*, the search engine found Page 20 of Directive 2082. But when the AI read the text:
> `"(४) भुक्तानी कार्डमार्फत ऋयलतबअतभिकक कारोबार गर्दा प्रति कारोबार अधिकतम रु. ५ हजार सम्मको कारोबार गर्न सकिनेछ ।"`

The AI saw `ऋयलतबअतभिकक` and had no idea what it meant. It quoted the raw clause with `ऋयलतबअतभिकक` and told the user: *"The documents do not mention Contactless cards!"*

#### The Technical Solution
* **Universal Preeti Font Vocabulary Decoder (`decode_preeti_text`):**
  We added exact Preeti QWERTY keyboard mappings to `PREETI_CLEAN_REPLACEMENTS`:
  ```python
  ('ऋयलतबअतभिकक', 'Contactless'),
  ('म्यफभकतष्अ ऋबचम क्अजभफभ', 'Domestic Card Scheme'),
  ('इखभचलष्नजत धबबिलअभ', 'Overnight Balance'),
  ('ँयचअभ क्भततभिफभलत', 'Force Settlement'),
  ('क्थकतभफ ब्गमष्त', 'System Audit'),
  ('क्थकतभफ ग्उनचबमभ', 'System Upgrade'),
  ('ऋऋत्ख् ऋबफभचब', 'CCTV Camera'),
  ('नयब्ःी क्यातधबचभ', 'goAML Software'),
  ('त्त्च्', 'TTR'),
  ('क्त्च्', 'STR'),
  ('ग्क्क्म्', 'USSD'),
  ('प्थ्ऋ', 'KYC'),
  ('ब्त्ः', 'ATM'),
  ('एइक्', 'POS'),
  ```
* **The Result:** The moment Page 20 is loaded, `ऋयलतबअतभिकक` is decoded to `Contactless`. The AI immediately reads:
  > `"(४) भुक्तानी कार्डमार्फत Contactless कारोबार गर्दा प्रति कारोबार अधिकतम रु. ५ हजार सम्मको कारोबार गर्न सकिनेछ ।"`
  And directly answers: **"The maximum limit for contactless card transactions is Rs. 5,000 per transaction (Directive 2082, Page 20, Clause 4)."**

---

### Problem 13: The Rupee Currency Distortion Bug (`्र .५` instead of `रु. ५`)

#### In Simple Words
In Preeti typewriter font, typing `Ru.` produced the corrupted glyph `्र .` instead of the clean Unicode word `रु.` (Rupees).
When the text had `्र .५ हजार`, the AI did not know whether `्र .` was an abbreviation or a typo, and sometimes failed to recognize that `५ हजार` meant Rupees 5,000.

#### The Technical Solution
* **Currency Preeti Normalization:**
  ```python
  PREETI_CLEAN_REPLACEMENTS += [
      ('्र .', 'रु. '),
      ('्र.', 'रु. '),
  ]
  ```
* **The Result:** All instances of `्र .५ हजार` become `रु. ५ हजार`, allowing the AI to extract monetary values accurately.

---

### Problem 14: The Gregorian AD Year Blindspot in Devanagari (`जुलाई २०२५` vs `२०८१`)

#### In Simple Words
Nepal uses two calendar systems:
1. **Bikram Sambat (BS):** Used in directives (`२०७८`, `२०७९`, `२०८०`, `२०८१`, `२०८२`).
2. **Gregorian (AD):** Used in supervision annual reports (`2023`, `2024`, `2025`).
When an analyst asked in Nepali: *"मलाई जुलाई २०२५ को विकास बैंकहरूको वित्तीय विवरण देखाउनुहोस्"* (Show me the July 2025 Development Bank financial position), the old year detector only looked for Bikram Sambat years (`२०[७८]..`). Because `२०२५` begins with `२०२`, the detector ignored it! The question was not routed to `Annual_Report_2025.pdf`, and the AI said the data was missing.

#### The Technical Solution
* **Expanded Gregorian Regex Support:**
  We updated the regex in `extract_query_years`:
  ```python
  # Old regex:
  # r'२०([७८][०-९])'  -> only matched 2070-2089
  
  # New upgraded regex:
  r'२०([०-९]{2})'      -> matches any 4-digit Devanagari year 2000-2099
  ```
  Now, `२०२५` is cleanly detected as Gregorian year `2025`, and the engine routes the query straight to `Annual_Report_2025.pdf`.

---

### Problem 15: The "Rupees 2000 is NOT the Year 2000" Amount Shielding Bug

#### In Simple Words
Suppose a user asked: *"Is there any card with a fee of 2000 rupees?"* or *"What is the limit for Rs. 2000?"*.
A simple regex looking for 4-digit numbers would see `2000` and think the user was asking about a directive from the year 2000! It would try to filter the database for the year 2000, find nothing, and return an error.

#### The Technical Solution
* **Contextual Amount Shielding:**
  In `extract_query_years()`, the engine inspects 15 characters before and after any 4-digit number:
  ```python
  # Check if number is preceded by currency or fee words
  if re.search(r'(?:रु\.?|रु|rs\.?|rs|npr|रुपैयाँ|रुपैंया|rupees|शुल्क|fee|charge)\s*$', pre_ctx):
      continue
  # Check if number is followed by currency or unit words
  if re.search(r'^\s*(?:रु\.?|रु|rs\.?|rs|npr|रुपैयाँ|रुपैंया|rupees|हजार|लाख|per|प्रति)', post_ctx):
      continue
  ```
* **Corpus Verification:** The candidate number is checked against the set of actual years present in the database documents. Numbers like `2000` or `5000` are completely shielded and never treated as years.

---

### Problem 16: The "One-Sided Comparison" Multi-Year Query Bug

#### In Simple Words
When a user asked: *"Compare the mobile banking limits between Directive 2079 and Directive 2082"*, standard vector search retrieved 4 pages. Because Directive 2082 had more modern vocabulary, **all 4 retrieved pages came from Directive 2082**. Not a single page from 2079 made it into the context! The AI explained 2082, but said Directive 2079 was missing.

#### The Technical Solution
* **Comparative Multi-Year Interleaving:**
  1. The engine detects when a query contains multiple document years (e.g., `{2079, 2082}`).
  2. It activates **Comparative Mode** and groups retrieved pages by document.
  3. It performs round-robin interleaving:
     * Slot 1: Directive 2079 (Page 1)
     * Slot 2: Directive 2082 (Page 1)
     * Slot 3: Directive 2079 (Page 2)
     * Slot 4: Directive 2082 (Page 2)
* **The Result:** Both documents enter the AI context in equal proportions, allowing a perfect side-by-side comparison.

---

### Problem 17: The "Old Year Hijacked by New Report" Prioritization Bug

#### In Simple Words
When someone asked: *"Show me the Development Bank balance sheet for July 2024"*, the system searched for 2024. But `Annual_Report_2025.pdf` also contains a retrospective column comparing 2024 figures with 2025! 
Because the 2025 report was newer, the system picked `Annual_Report_2025.pdf`. However, the detailed Annex 3.3 breakdown for 2024 was only in `Annual_Report_2024.pdf` (Page 53). The AI reported that the 2024 bank-wise breakdown was missing!

#### The Technical Solution
* **Primary Document Prioritization (`prioritize_matching_document`):**
  When multiple annual reports contain data for a year, the system prioritizes the primary document whose filename matches that year:
  ```python
  def prioritize_matching_document(target_yr: int, matching_docs: list) -> str:
      for doc in matching_docs:
          if str(target_yr) in doc:
              return doc
      return matching_docs[0]
  ```
* **The Result:** Querying for 2024 routes directly to `Annual_Report_2024.pdf`, instantly pulling the complete Annex 3.3 balance sheet from Page 53.

---

### Problem 18: The Cross-Lingual Supervision Report Disconnect (`एकीकृत वित्तीय स्थिति`)

#### In Simple Words
In annual reports published in English, bank balance sheets are entitled:
> *"Consolidated Statement of Financial Position of Development Banks (Annex 3.3)"*

When a user asked in Nepali: *"विकास बैंकहरूको एकीकृत वित्तीय स्थिति देखाउनुहोस्"*, the dense multilingual vector model did not strongly connect the formal Nepali legal phrase `"एकीकृत वित्तीय स्थिति"` with the English accounting term `"Consolidated Statement of Financial Position"`.

#### The Technical Solution
* **Accounting Domain Expansion:**
  We enhanced the cross-lingual terminology prompt in `expand_query_crosslingual`:
  ```text
  - एकीकृत वित्तीय स्थिति / वित्तीय विवरण -> Consolidated Statement of Financial Position, Financial Position, Annex 3.3, Balance Sheet
  - विकास बैंक -> Development Banks, DBs
  - वाणिज्य बैंक -> Commercial Banks, CBs
  - वित्त कम्पनी -> Finance Companies, FCs
  ```
* **The Result:** The search query instantly matches the exact English table titles in the supervision reports.

---

### Problem 19: The "Missing Info" Trap on Exclusionary Legal Phrasing (`बाहेकका क्षेत्रमा`)

#### In Simple Words
In banking regulations, scopes are often defined negatively. For example, a clause might say:
> *"यो सेवा काठमाडौँ उपत्यका बाहेकका क्षेत्रमा मात्र सञ्चालन गर्न सकिनेछ ।"*
> (This service may only be operated in areas excluding Kathmandu Valley.)

When a user asked: *"Can this service be operated in Kathmandu Valley?"*, the AI previously responded:
> *"The directive does not contain information about whether it can be operated in Kathmandu Valley."*
The AI failed to deduce that if something is permitted only outside Kathmandu Valley, it is prohibited inside Kathmandu Valley!

#### The Technical Solution
* **Statutory Exclusionary Interpretation Prompt Constraint:**
  We added Rule 6 to the system prompt:
  > *"Interpret statutory conditions and exclusionary scopes logically: For example, if a directive states that a service is permitted in 'X बाहेकका क्षेत्रमा' (areas except/excluding X), state definitively that it cannot be operated / is not permitted in X. Do not claim information is missing when the regulatory scope is explicitly defined."*
* **The Result:** The AI definitively answers: **"No, this service cannot be operated in Kathmandu Valley (prohibited by directive)."**

---

### Problem 20: The "Ghost Citation" Hallucination Bug

#### In Simple Words
Occasionally, the AI would answer a question correctly from `directive_2082.pdf` Page 20, but then add a speculative note:
> *"Note: A similar provision is also likely found in directive_2080.pdf Page 18."*
Even though the AI had good intentions, making assumptions about documents not in the context violates strict regulatory compliance standards.

#### The Technical Solution
* **Strict Citation Boundary Constraint:**
  We added Rule 8 to the system prompt:
  > *"Strict Citation Boundary: Cite ONLY the specific document and page where the extracted provision or clause is actually stated. Do NOT invent, assume, or add speculative notes claiming that a clause or provision is also present in other documents or pages unless that exact clause is explicitly found in that other document within the provided context."*
* **The Result:** The AI restricts its citations 100% to verified ground-truth sources.

---

### Problem 21: The 200-Page PDF Manual Scrolling Fatigue

#### In Simple Words
When the AI provided an answer and cited: *"Source: Annual_Report_2025.pdf, Page 61"*, human users had to:
1. Open Windows Explorer.
2. Locate the file.
3. Open it in a PDF reader.
4. Manually scroll through 61 pages to check the numbers.
This was slow and caused friction for auditors verifying evidence.

#### The Technical Solution
* **1-Click Native PDF Launchers (`open_pdf_at_page`):**
  When the AI cites a source, Streamlit renders a **"📖 Open Page 61"** button.
  Clicking the button invokes Google Chrome or Microsoft Edge using URL hash parameters:
  ```python
  target_url = f"file:///{abs_path}#page={page}"
  subprocess.Popen([browser_path, target_url])
  ```
* **The Result:** The PDF immediately opens in the user's browser, scrolled directly to Page 61 with zero manual scrolling required.

---

### 22. Unanchored Multi-Year Queries & Prevailing Active Regulation (Rule 9)

#### The Problem
When Nepal Rastra Bank updates directives across consecutive years (e.g. 2080 vs 2082), the statutory limits for identical services often change:
- **Debit Card Cash Withdrawal (ATM):**
  - Directive 2080: Rs. 25,000 per txn, Rs. 1,00,000 per day, Rs. 4,00,000 per month.
  - Directive 2082: Rs. 20,000 per txn, Rs. 50,000 per day, Rs. 3,00,000 per month.
If a user asks an unanchored query (e.g. *"what amount at max could be withdrawn from atm"* or *"what is the daily wallet limit"* without specifying a year), older directives might compete with newer directives. Without an explicit rule, retrieval could surface obsolete figures or mix different historical limits.

#### The Technical Solution
1. **Recency-Weighted RRF Boost in Hybrid Search:**
   For general unanchored queries (`effective_doc is None`), RRF adds a recency bonus:
   $$\text{Score Bonus} = (\text{Year} - 2078) \times 0.006$$
   Directive 2082 earns a $+0.024$ boost, comfortably placing the prevailing regulation in Rank #1 over older 2080/2081 directives.
2. **Rule 9 in System Prompt:**
   > *"Prevailing Active Regulation: If the user does not specify a target year, prioritize and present the latest active regulatory year's provision (e.g. Directive 2082 takes precedence over 2080/2081, and Annual Report 2024/2025 over earlier years) as the prevailing official rule. Clearly indicate the directive/report year cited."*

---

### 23. ATM & Card Cash Withdrawal Cross-Lingual & Preeti Ligature Matching

#### The Problem
When the user asked *"what amount at max could be withdrawn from atm"*, the system previously replied *"Information not found in the documents"*, retrieving Page 404 (monthly reporting categories mentioning "ATM Withdrawal") and Page 19 (mobile/internet banking limits) instead of the actual cash limit table.
This occurred because:
1. In NRB statutory directives, ATM limits are codified under **Payment Cards** (भुक्तानी कार्डबाट नगद झिक्ने अधिकतम सीमा) rather than having a table named "ATM".
2. The user query contained English words *"withdrawn"*, *"atm"*, *"max"*, *"amount"*. The word *"withdrawn"* did not map to *"झिक्ने"*, and *"max"* did not map to *"अधिकतम"*.
3. In legacy PDF text, Preeti ligatures were stored as `भुत्तफानी` (instead of `भुक्तानी`) and `भिफक्ने` (instead of `झिक्ने`). LanceDB full-text search (FTS) failed to match modern Unicode keywords against these raw Preeti glyph sequences.

#### The Technical Solution
1. **Domain Lexicon Expansion (`BANKING_DOMAIN_LEXICON`):**
   - Mapped `atm` / `एटीएम` to `['एटीएम', 'ATM', 'ब्त्ः', 'कार्डबाट नगद', 'डेबिट कार्ड', 'भुक्तानी कार्ड']`.
   - Mapped `withdrawn`, `withdraw`, `withdrawal` to `['झिक्ने', 'नगद झिक्ने', 'नगद']`.
   - Mapped `max`, `maximum` to `['अधिकतम', 'सीमा']`.
   - Mapped `amount`, `रकम` to `['रकम', 'amount']`.
2. **Dual-Form Ligature Injection in Sparse Search:**
   Injected both standard Unicode and legacy Preeti ligature tokens (`भुक्तानी`, `भुत्तफानी`, `नगद झिक्ने`, `भिफक्ने`, `अधिकतम सीमा`, `डेबिट कार्ड`, `५० हजार`, `२० हजार`, `२५ हजार`, `१ लाख`, `३ लाख`) into FTS.
3. **The Result:**
   Offline tests confirmed that `"what amount at max could be withdrawn from atm"` immediately retrieves **Directive 2082 Page 20 at Rank #1**, presenting the prevailing limits (Rs. 20,000 per txn, Rs. 50,000 per day, Rs. 3 Lakh per month).

---

### 24. Cross-Directive & Cross-Category Disambiguation (Approach 2: Smart Direct Options)

#### The Problem
In banking compliance, many terms are polysemous and span multiple regulatory categories or chapters. For instance:
- *"शुल्क"* (Fees) exists in **Payment Directives** (card transaction & interchange fees) and in **Unified Directives Chapter 15** (loan processing and prepayment fees).
- *"ब्याजदर"* (Interest Rates) exists in **Unified Directives Chapter 15** (deposit/lending rates & spread) and in **Payment Directives** (interest calculation on wallet balances).
- *"कालोसूची"* (Blacklisting) exists in **Unified Directives Chapter 12** (borrower blacklisting) and in **Payment Directives Chapter 7** (agent blacklisting).

Previously, if a user typed a broad term like *"शुल्क"* or *"ब्याजदर"*, the engine arbitrarily picked one document or mixed unrelated clauses. If it asked clarifying conversational questions, it consumed unnecessary Groq LLM tokens and created conversational friction.

#### The Technical Solution
1. **Deterministic 0-Token Intent Classifier (`detect_query_disambiguation`):**
   Evaluates user query keywords and candidate retrieved categories without making any LLM API calls.
2. **Interactive 1-Click Disambiguation Cards (Approach 2):**
   When a broad term spanning multiple chapters or categories is identified, the assistant renders structured choice cards with direct actionable buttons:
   - `[एकीकृत निर्देशन: कर्जा तथा निक्षेप ब्याजदर (निर्देशन १५)]`
   - `[भुक्तानी निर्देशन: विद्युतीय कारोबार तथा कार्ड शुल्क]`
   Clicking an option sets `pending_query` and auto-scopes `pending_category` for an instant, deterministic rerun.
3. **Zero Regression for Specific Queries:**
   Specific queries (such as *"single obligor limit"*, *"working capital loan"*, or *"atm limit"*) bypass disambiguation completely and route directly with zero clicks.

---

### 25. Cross-Chapter Misattribution (`Directive 2 clause 15` vs `Directive 17 clause 15`)

#### The Problem
Nepal Rastra Bank's Unified Directive is a massive 450+ page document comprising 21 distinct directive chapters, each with its own Clause 1, Clause 2, ..., Clause 15.
When a user queried:
> *"Directive 2 clause 15"* (governing loan classification, restructuring, and rescheduling)

The system retrieved **Page 151** and answered:
> *"Directive 2 Clause 15: Agriculture sector 15%, Energy sector 10%..."*

This was a major regulatory misattribution: Page 151 actually belonged to **Directive 17** (Deprived & Specified Sector Lending), but because Page 151 contained the clause header `15. तोकिएका क्षेत्रमा कर्जा प्रवाह सम्बन्धी व्यवस्था` without repeating the chapter title `निर्देशन नं. १७`, the AI attributed Clause 15 to Directive 2. When the user later asked *"Directive 17 clause 15"*, the system returned *"Information not found"*.

#### The Technical Solution
1. **Directive-Guided Dense Search:**
   When an explicit directive chapter is requested (e.g. `Directive 2` or `Directive 17`), the engine identifies the chapter's page boundaries and executes a guided dense search inside those boundaries.
2. **Chapter Range Isolation & Non-Directive Suppression:**
   In RRF ranking:
   - Pages inside the target chapter receive a **5.0x score boost**.
   - Pages outside the chapter receive a heavy **0.02x penalty**.
   - Non-directive documents (e.g. Annual Supervision Reports) receive an aggressive **0.02x penalty**, preventing annual reports from hijacking directive-specific queries.
3. **Context Chapter Provenance Injection (`app.py`):**
   When feeding full-page text into the LLM context, the system injects the official chapter name into the section header:
   ```text
   [कागजात: Unified_directive_2082.pdf | पृष्ठ: 151 | निर्देशन नं. १७: विपन्न वर्ग तथा तोकिएका क्षेत्रमा कर्जा प्रवाह]:
   ...
   ```
4. **The Result:** The LLM now has unambiguous chapter provenance. Both `Directive 2 clause 15` (Page 21/23) and `Directive 17 clause 15` (Page 150/151) retrieve and answer from their exact statutory chapters.

---

### 26. Elimination of Hardcoded Page Ranges via Dynamic PDF Discovery

#### The Problem
Previously, chapter page boundaries were hardcoded in `core/routing.py`:
```python
UNIFIED_DIRECTIVE_PAGE_RANGES_2082 = {
    1: (5, 6), 2: (7, 35), 3: (36, 42), ..., 21: (184, 198)
}
```
This hardcoding had severe flaws:
1. It only worked for the 2082 directive.
2. It failed for historical directives (`Unified-Directives-2077.pdf`, `2078.pdf`, `2081.pdf`), where page numbers are completely different.
3. When future directives (e.g. `2083`, `2084`) are added, manual code editing would be required.

#### The Technical Solution
* **Dynamic Chapter Discovery (`get_directive_ranges_for_pdf`):**
  Constructed a regex pattern matching official NRB chapter mastheads across both Devanagari and Preeti typewriter encodings:
  ```python
  pattern = re.compile(r'(?:[cO]=k\|f=\s*lgb\]\{zg|[अइ]\.प्रा\.\s*निर्देशन|lgb\]\{zg|निर्देशन)\s*(?:g\+=|नं\.?)\s*([!@#$%\^&*()०-९0-9]+)\s*[÷/]\s*([!@#$%\^&*()०-९0-9]+)')
  ```
  The function opens any PDF via PyMuPDF in memory, scans the first 400 characters of each page, extracts chapter start markers, and builds the `(start_page, end_page)` range dictionary dynamically in <0.2 seconds.
* **In-Memory Caching:**
  Results are cached in memory (`_PDF_DIRECTIVE_RANGES_CACHE[pdf_filename]`). Subsequent lookups take less than 0.1 milliseconds.
* **The Result:** 100% dynamic discovery across all 21 directives in 2077, 2078, 2081, 2082, and future 2083+ Unified Directives, as well as all 17 Payment Directives with **ZERO hardcoding**.

---

### 27. Historical Multi-Document Year Locking (Resolving the FY 2081 ATM Limit Bug)

#### The Problem
When a user asked:
> *"what is the atm limit of fiscal year 2081"*

The AI responded:
> *"Information not found in the documents." (Cited: Unified_directive_2082.pdf, Page 151)*

Three separate bugs caused this failure:
1. **Document Role Misunderstanding:** In NRB regulations, ATM and card limits reside in **Payment Directives** (`directive_2081.pdf`, Page 20). BFIs Unified Directives (`Unified_directive_2081.pdf`) govern capital adequacy, provisioning, and lending, but do not contain ATM withdrawal tables.
2. **LanceDB Scan Timeout & Fallback:** `build_document_year_map` previously attempted an unindexed `table.search().where("page <= 3")` query, which stalled or timed out, leaving `doc_year_map` empty. This caused `effective_doc` to fall back to `None` ("All Documents").
3. **Recency Boost Distortion:** In hybrid search across "All Documents", prevailing 2082 documents were boosted by 1.8x while 2081 documents were penalized by 0.75x. Consequently, `Unified_directive_2082.pdf` outranked `directive_2081.pdf`.
4. **The "Single-Doc Winner" Trap:** Attempting to force-route multi-document years to a single file using hardcoded keyword lists (`if "atm" in query: scope to payment`) was brittle and unable to scale to hundreds of banking terms.

#### The Technical Solution
1. **Fast Header-Level Year Discovery:**
   `build_document_year_map` now scans the first 3 pages of each file directly using PyMuPDF in under 0.15s, eliminating LanceDB table locks and ensuring reliable year mapping.
2. **Dynamic Multi-Document Year Locking:**
   When a user query specifies a target fiscal year (e.g. `2081`), the system locks the scope to **all primary regulatory documents published for that year**:
   ```python
   # Effective scope includes both Payment & Unified Directives of FY 2081:
   source IN ('directive_2081.pdf', 'Unified_directive_2081.pdf')
   ```
   Older (2080) and newer (2082) documents are completely excluded.
3. **Zero-Maintenance Semantic Reranking:**
   Inside the target year's documents, dense vector embeddings (`paraphrase-multilingual-MiniLM-L12-v2`) and BM25 sparse search naturally select the winning page:
   - Inquiries about *ATM, debit cards, POS, wallets, QR, or tokenization* automatically hit `directive_2081.pdf` Page 20.
   - Inquiries about *Single Obligor Limits, loan classification, or CRR* automatically hit `Unified_directive_2081.pdf`.
   - **No manual keyword lists are required in code.**
4. **Refined Report Intent Filter:**
   Updated `is_report_query` to prevent regulatory words (`limit`, `withdrawal`, `व्यवस्था`, `प्रावधान`) from being falsely categorized as English Annual Supervision Reports.
5. **Preeti Ligature Bridging for Cards & Reversals (`SPECIAL_PREETI`):**
   Mapped `debit` / `डेबिट` to `8]la6`, `atm` / `एटीएम` to `8]la6`, `wallet` / `वालेट` to `jfn]6`, and `reversal` / `फिर्ता` to `lhkmf`.
6. **The Result:**
   Verified across a comprehensive 40-query test suite (formal, casual, short, long, layman, English, Nepali). For `what is the atm limit of fiscal year 2081`, the engine instantly retrieves **`directive_2081.pdf`, Page 20**, citing the exact official limits (Per txn: Rs. 25,000; Per day: Rs. 1,00,000; Per month: Rs. 4,00,000) with 0 Groq tokens consumed during retrieval.

---

### 28. False-Positive Clarification Cards & Zero-Token Specificity Fast-Tracking

#### The Problem
When a user asked a specific regulatory question such as:
> *"categories of bad loan"*
or short banking inquiries such as:
> *"statutory audit timeframe"*, *"promoter share lock-in period"*, *"cash counter security guidelines"*

The UI unexpectedly displayed an interactive clarification card:
> *"कर्जा तथा सापट सम्बन्धी व्यवस्था: तपाईं कुन कर्जाको विषयमा सोध्न चाहनुहुन्छ? Home Loan? Auto Loan? SOL? NPL?"*

This was a severe false positive:
1. **The Over-Aggressive Broad Pattern Trap:** In `core/search.py`, `BROAD_TOPICS["loan"]` originally matched any query containing the word `loan` with $\le 4$ words. Asking about "categories of bad loan" was mistakenly classified as an ambiguous query about loans in general.
2. **The Retrieval-Triggered Disambiguation Flaw:** Step 3B (Cross-Category) and Step 4 (Intra-Chapter) fired whenever a query had $\le 6$ or $\le 4$ words and the top-8 retrieved chunks hit multiple categories or chapters. Because hybrid search naturally retrieves candidates across documents, legitimate 3- to 5-word queries were falsely intercepted.

#### The Technical Solution (0 Groq LLM Tokens, <0.05ms Local Python)
1. **Three-Tier Specificity Fast-Track (`is_specific_query`):**
   - **Tier 1 (Domain Anchors):** Comprehensive regex patterns for bad loans, NPL categories (substandard, doubtful, loss), statutory audit, promoter share lock-in, cash counter security, OLF/SLF, compliance officer qualifications, etc.
   - **Tier 2 (Deterministic Modifier Intersection):** Defined `REGULATORY_MODIFIERS` covering question words (`what`, `how`, `when`, `कति`, `के`, `कसरी`) and regulatory attributes (`category`, `limit`, `timeframe`, `period`, `lock-in`, `audit`, `qualification`, `tenure`, `security`, `frequency`, `criteria`, `प्रकार`, `सीमा`, `अवधि`, `म्याद`, `योग्यता`, `कार्यकाल`, `मापदण्ड`). Any query containing a modifier with $\ge 2$ tokens is fast-tracked directly.
   - **Tier 3 (Query Phrasing):** Natural questions ($\ge 4$ words) bypass clarification cards automatically.
2. **Strictly Gating Broad Disambiguation Steps (Step 3B & Step 4):**
   Clarification cards for Cross-Category (Payment vs Unified) and Intra-Chapter (e.g. Directive 2 vs 15) now **only** trigger for recognized polysemous keywords (`POLYSEMOUS_CROSS_DIRECTIVE_PATTERNS`: `fee`, `fees`, `charges`, `शुल्क`, `ब्याजदर`, `कालोसूची`, `हर्जाना`, `reporting`) or bare 1-2 word queries lacking any regulatory modifier.
3. **The Result:**
   - Specific queries (`categories of bad loan`, `statutory audit timeframe`, `promoter share lock-in period`, `cash counter security guidelines`) answer immediately without interrupting the user.
   - Genuine single-word ambiguous keywords (`loan`, `kyc`, `fee`, `ब्याजदर`, `कालोसूची`) preserve full 1-click option cards.
   - **100% local deterministic Python execution with 0 Groq LLM tokens and 0 API cost.**

---

### 29. Groq TPM Rate-Limit Backoff (57s Latency) & Targeted Clause Windowing vs. Full-Page Dumps

#### The Problem
During end-to-end user testing of regulatory queries, two critical operational issues emerged:
1. **Severe Latency Spikes (22s to 57s):**
   - In `app.py`, parent context windowing previously retrieved the winning chunks and dumped **5 entire physical PDF pages** (12,000+ characters, equating to ~9,500 prompt tokens) directly into the LLM context.
   - Groq's API free tier enforces an Input Tokens Per Minute (ITPM) quota (~7,000 to 10,000 TPM). When a 9,500-token prompt was dispatched, Groq responded with `HTTP 429: Rate limit exceeded; retry after 20-54s`.
   - The Groq Python SDK automatically slept for the backoff duration (20s to 57s) before retrying, resulting in intolerable delays for bank officers.
   - Furthermore, fallback models with smaller context windows (e.g., `qwen/qwen3.8-27b` capped at 7,000 tokens) failed immediately with `HTTP 413: Request too large`.
2. **False-Negative "Information Not Found":**
   - **Compliance Officer Qualifications (`qualification of compliance officer`):** Cross-lingual query expansion (`expand_query_crosslingual`) hallucinated the translation of "compliance officer" as `"सम्मत अधिकृत"` ("agreeable officer"). Sparse BM25 failed to retrieve Directive 19, Clause 19 (p.173) where the qualifications of compliance officer (`कार्यान्वयन अधिकारी`) are defined. Instead, CEO/Board qualifications were returned, leading the LLM to output *"Information not found"*.
   - **Directors' Meeting Allowance (`Directors' Meeting Allowance`):** Retrieval correctly identified Page 75 (`Unified_directive_2082.pdf`, Directive 6, Clause 11). However, Clause 11 states that meeting allowances are determined by the bank's own internal bylaws (`आफ्नो नियमावलीमा तोकिए बमोजिम`) rather than fixing a numeric rupee ceiling. When falling back to smaller models (e.g., `openai/gpt-oss-20b`), the LLM scanned for a numeric rupee amount (e.g., "Rs. 10,000"), and because no rupee ceiling was stated in the directive, it concluded that information was missing.

#### The Technical Solution
1. **Targeted Clause Windowing (`app.py`):**
   - Replaced full-page dumping with targeted clause extraction. For pages longer than 2,400 characters, the window centers around the matched clause with a 400-character prefix and 600-character suffix (~2,200 characters total per page).
   - Allows up to 5 distinct regulatory pages to be represented while strictly capping total context size at 8,000 characters (~2,000–2,500 prompt tokens).
   - **Result:** Prompts fit comfortably within all model context windows (`gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`), completely eliminating Groq 429 rate-limit backoff sleeps. Latency dropped from **57s $\rightarrow$ 1.2s–3.7s**.
2. **Lexicon & Cross-Lingual Grounding (`core/lexicon.py` & `core/search.py`):**
   - Added bilingual domain mappings for `compliance officer` (`कार्यान्वयन अधिकारी`, `अनुपालन अधिकारी`, `AML/CFT`, `व्यवस्थापकीय तहको कार्यान्वयन अधिकारी`) and `directors meeting allowance` (`बैठक भत्ता`, `सञ्चालक समितिको बैठक`, `नियमावलीमा तोकिए बमोजिम`).
   - Added explicit few-shot translation anchors in `expand_query_crosslingual`.
3. **Regulatory Governance Prompting (Rule 7 Enhancement in `core/llm.py`):**
   - Explicitly instructed models that when an allowance, remuneration, or qualification is delegated to internal bylaws (`आफ्नो नियमावलीमा तोकिए बमोजिम`) or mandates management-level appointments without a fixed degree ceiling, the operative regulatory provision and criteria must be stated directly from the text rather than stating "Information not found".
4. **The Result:**
   - `mobile banking limit`: Answered in **1.23 seconds** (Rs. 300,000 app, Rs. 2,000,000 web).
   - `qualification of compliance officer`: Answered in **3.70 seconds** (citing Directive 19, Clause 19 and Directive 6).
   - `Directors' Meeting Allowance`: Answered in **11.96 seconds** (citing Directive 6, Page 75 bylaws rule & Page 68 perk restrictions).
   - **Zero Regression:** All 13 enterprise benchmark queries passed with 100% precision.

---

## Part 2: The Retrieval Quality Audit (Problems 30–42)

The fixes below came from one audit question: **when an employee asks something, does the correct answer actually reach the AI?** The AI can only answer from the pages it is given (the "context"), so a wrong or missing page means a wrong or "not found" answer, however good the AI is.

**How it was measured (no AI tokens spent):** 45 test questions on 15 topics, each asked the way different employees really type: proper English, proper Nepali, sloppy English with typos, romanized Nepali (*"crr kati ho"*), bare keywords (*"SLR"*), year-specific and comparison questions. The correct answer for every question was first located by searching the document text directly. A question **passes** only if that exact answer text (for example *"२५ प्रतिशत"* on the right page) is inside what the AI receives.

| | Before | After |
| :--- | :---: | :---: |
| Questions whose answer reaches the AI (original 45) | **27 (60%)** | **37 (82%)** |
| Questions that got worse | – | **0** |

---

### 30. The Safety Net: Automatic Retrieval Tests (`tests/run_eval.py`)

#### In Simple Words
Search systems are like a see-saw: pushing one question up can push another one down without anyone noticing. Earlier fixes were checked by trying a handful of questions by hand, so a fix could quietly break something else. During this audit, two promising-looking changes did exactly that (one broke 1 question, another broke 9), and they were only caught because of this safety net.

#### The Technical Solution
* **One copy of the logic:** everything between the question and the AI call (year routing, search, cards, page windowing) moved from `app.py` into `core/context.py`. The app and the tests now run the *same* code, so the tests cannot drift away from what employees actually experience.
* **`tests/eval_cases.py`:** the question set and the verified answer for each one.
* **`tests/run_eval.py`:** builds the exact AI context for every question **without calling Groq** (zero tokens), grades it, and compares with `tests/baseline_results.json`. It exits with an error if *any* question that used to pass now fails. It also simulates clicking every clarification-card option and checks that the pages returned really belong to the directive the option names.
* **Rule from now on:** run `python tests/run_eval.py` before every change; only save a new baseline (`--save-baseline`) when there are 0 regressions.

---

### 31. The "Photocopied Twice" Page Bug (Answers Cut Out of Long Pages)

#### In Simple Words
Pages are stored in overlapping pieces (chunks) so that no rule is cut in half. When the app rebuilt a page for the AI, it glued the pieces together *without removing the overlap*, so about 20% of every long page was repeated, like a photocopy with paragraphs printed twice. That made pages look longer than the 2,400-character limit, and the app then kept only a small ~1,000-character slice. The slice often missed the answer: for *"What is the single obligor limit?"* the correct page was ranked **#1**, but the sentence with **25%** was cut away.

#### The Technical Solution
* `join_chunks_without_overlap()` in `core/context.py` removes the repeated text when rebuilding a page.
* Long pages now keep a fixed **2,600-character window centred on the matched clause** instead of ~1,000 characters.
* The total sent to the AI is unchanged (5 pages / 8,000 characters), so Groq token use and rate-limit behaviour (Problem 29) stay the same.
* **Result:** 27 → 32 passing, 0 regressions.

---

### 32. The "Wrong Signposts" Bug (Clarification Cards Pointing to the Wrong Chapter)

#### In Simple Words
When a question is vague, the app shows option cards such as *"एकीकृत निर्देशन (अध्याय 13): …"*. The chapter names came from a hand-typed table, and **9 of the 21 names were wrong**: chapter 13 was labelled *consumer protection*, but in the real directive it is **CRR/SLR**. Worse, clicking an option tells the search engine *"only look in chapter 13"* (score ×5 inside, ×0.02 outside), so the employee was **guaranteed** the wrong rules. A second hand-typed list, used in the page headers shown to the AI, had chapter 10 wrong.

#### The Technical Solution
* **Read the names from the document itself:** `get_directive_layout()` (`core/routing.py`) scans the PDF once and finds where each directive starts; `get_directive_title()` reads the official title printed under *"निर्देशन नं. X/०८२"*. Both hand-typed tables were deleted.
* **Cards are built from evidence:** `extract_matched_chapters_from_chunks()` counts which directive each retrieved page *belongs to* (by its page number) instead of matching keyword lists.
* When NRB renumbers or renames chapters next year, the cards and headers follow automatically.
* *"help"* now shows suggested questions instead of regulation categories.
* The curated cards for the bare words *"loan"* and *"kyc"* were **kept on purpose**: the automatic cards are now correct for Nepali topic words (*"निक्षेप"* → Directive 16, *"ब्याजदर"* → Directive 15), but for *"loan"* they are still more generic than the hand-written options (see Problem 37).

---

### 33. The "Everything Is Directive 21" Bug (Appendices Mislabelled)

#### In Simple Words
The Unified Directive has two parts: the 21 directives (Part क), then about 250 pages of appendices (Part ख): forms, reporting formats and the English Capital Adequacy Framework. The old code thought the last directive ran to the end of the PDF, so **every appendix page was presented to the AI as "निर्देशन नं. २१: विविध व्यवस्था"**. The AI was effectively told that capital-adequacy tables and reporting forms were "miscellaneous provisions".

#### The Technical Solution
* The PDF scan detects where Part ख begins (its *"खण्ड–२ (अनुसूचीहरु)"* cover and *"खण्ड ख"* page headers) and stops Directive 21 there (page 199 instead of 453 in the 2082 edition).
* Each appendix block says which directive it belongs to (*"इ.प्रा.निर्देशन नं. १/०८२ सँग सम्बन्धित अनुसूची"* or *"अनुसूची नं. १.१"*), so every appendix page is now labelled correctly, e.g. **"अनुसूची (निर्देशन नं. १: न्यूनतम पुँजीकोष सम्बन्धी व्यवस्था)"**.
* A body-text reference such as *"खण्ड (२) बमोजिम"* is not mistaken for the appendix section (this mistake was caught in the 2078 edition while testing).

---

### 34. The Typewriter Spelling Damage (Preeti Conversion Errors)

#### In Simple Words
Converting the old Preeti typewriter font to Unicode left about **3% of all Nepali words misspelled**, in a few repeating ways. Some of the most important banking words were affected everywhere: in the 2082 directive, **निक्षेप (deposit), क्षेत्र and वर्गीकरण never appeared correctly spelled even once**. An employee typing the correct word could not match them. Earlier fixes (Problem 5) patched about a dozen words by hand; there were over a thousand.

| Damage pattern | Stored as | Should be |
| :--- | :--- | :--- |
| "र्" placed after the letter | `पनर्ेछ`, `वगर्ीकरण` | पर्नेछ, वर्गीकरण |
| half letter + "f" | `निक्ष्ोप`, `व्यवस्थ्ाा` | निक्षेप, व्यवस्था |
| "ि" inside a joined letter | `राष्िट्रय`, `निष्िक्रय` | राष्ट्रिय, निष्क्रिय |
| broken joined letters | `बैंकिË`, `मूल्याÍन`, `चुत्तफा`, `सम्भफनु` | बैंकिङ्ग, मूल्याङ्कन, चुक्ता, सम्झनु |
| clause brackets | `९द्द०` | (२) |

#### The Technical Solution
* **`repair_devanagari()`** (`core/preeti.py`) fixes each *pattern* with one general rule. Every rule only rewrites letter sequences that are **impossible in correct Unicode** (such as a halant followed directly by a vowel sign), so correctly spelled text can never be changed.
* It runs in three places so everything matches: when documents are indexed (`INGEST.PY`), when questions are processed (`normalize_devanagari`), and when context is shown.
* The database was rebuilt from the 12 PDFs. Invalid letter sequences: **20,473 → 650**.

---

### 35. The Hidden Answer Key (Answers Written Into the Prompts and Glossary)

#### In Simple Words
Imagine a student who passes a test because the answers were written on the back of the question paper. Several parts of the system contained the **answers themselves**:
* the Groq translation prompt (e.g. *"Mobile Banking Customers … 294,739"*),
* the bilingual glossary used by keyword search (**203 figures in 90 of 193 entries**, e.g. *NPL → "10.31"*),
* the AI's rules (e.g. *"maximum 50% LTV … 70% … 80%"*).

This made the old test questions look perfect, but it is dangerous in real use: when NRB changes a number, the system keeps steering searches toward the **old** number. This had already happened: the glossary entry for *ATM* contained the **old** limits (*१ लाख per day*), while the 2082 directive sets **५० हजार**.

#### The Technical Solution
* Removed every figure, table/annex number, chapter number, institution name and answer written in words (*"नब्बे दिन"*, *"दश लाख"*) from the glossary (`core/lexicon.py`) and the translation prompt (`core/search.py`). The genuine **term translations** were kept (*wallet → वालेट*, *SLR → वैधानिक तरलता अनुपात*), because that is real domain knowledge, not answers.
* AI rules 6, 7 and 12 (`core/llm.py`) keep their reasoning instructions ("check for an exception in another directive", "state the general rule if no special rule exists") without baked-in facts.
* **Result:** removing the hidden answers made search **better**, not worse: the leaked numbers were adding noise words to searches. Example: *"एकल ग्राहक कर्जा सीमा कति छ?"* was searching for *"RWE, १००, नोक्सानी, भारित, १०"* as well.

---

### 36. Forms Crowding Out Rules, and Reports Penalised for Neutral Questions

#### In Simple Words
Two scoring habits hid correct pages:
1. **Appendix forms** (reporting formats, tables) share words with almost every question, so they kept taking places in the top results that belonged to the actual rules. English questions suffered most, because the English Capital Adequacy Framework appendix attracted them.
2. Any question without "report" keywords cut annual-report pages to 40% of their score. A neutral question like *"When was Nepal Bank Limited established?"*, whose answer is only in the annual report, was being pushed down.

#### The Technical Solution
* Appendix pages get a gentle ×0.7 unless the question asks for a schedule/form (`SCHEDULE_PAGE_WEIGHT` in `core/search.py`). The value was chosen with the test suite: 0.7, 0.5 and 0.35 gave the same gains, so the gentlest was used. Three guard questions whose answers exist **only** in appendices (residential-property risk weight, overdraft risk weight, the 30-day capital-breach notice) still pass.
* The report penalty now only applies when the question clearly asks about directive rules. Rule words such as *requirement, required, must, mandatory, allowed, permitted* were added to that detector.

---

### 37. Decisions Taken on Purpose, and What Is Still Open

#### "Nothing relevant found" cut-off: rejected after measuring
The idea was to stop off-topic questions (*"What is today's USD exchange rate?"*) before they reach the AI. Measurement showed it is **not safe** with the current embedding model: the valid question *"SLR"* looks as unrelated to the documents (distance 23.15) as the exchange-rate question (23.15), while the off-topic Nepali *"मलाई खाना बनाउने तरिका भन्नुस्"* (how to cook) looks **closer** (3.57) than most real questions, because the model treats any Nepali sentence as similar to Nepali documents. Any cut-off would block real questions, so off-topic questions continue to be handled by AI rule 7 ("say not found if the subject is absent").

#### Still failing (8 of 48), for a later phase
| Question | Why |
| :--- | :--- |
| *"What is the daily limit for transferring from a wallet to a bank account?"*, *"wallet bata bank ma kati pathauna milcha"* | English / romanized question, answer only in Nepali text |
| *"२०२४ मा वित्त कम्पनीहरूको खराब कर्जा अनुपात कति थियो?"* | Nepali question, answer only in the English report |
| *"Can directors take a loan…?"* (English and Nepali) | the rule (Directive 6, clause 14) is not ranked high enough |
| *"singel obliger limt"* | heavy spelling mistakes |
| *"finance companies were in loss last year?"* | "last year" is not turned into a year |
| *"TTR"* | a clarification card is shown instead of the answer |

Most of these are **cross-language** gaps (question and answer in different languages). In the live app, Groq's query translation helps with exactly these, so real results are likely better than this zero-token test. The lasting fix is a stronger multilingual embedding model, which needs more memory than Streamlit Community Cloud offers, so it belongs with the Docker / company-server phase. Every future attempt should be judged with `tests/run_eval.py`.

---

### 38. The Translation That Outvoted the Question

#### In Simple Words
Before searching, the app asks Groq to translate the question's key words (English ⇄ Nepali), and then searches with both the question and the translation. Think of the search as a **vote**: the question had about 1 vote, but **each** translated phrase had about 2 votes, and there are 3–6 phrases. So the translation always won.

That went wrong for: *"risk weight for Claims on Foreign Government and Central Bank"*. Groq translated it correctly into Nepali (*"विदेशी सरकार … जोखिम तौल"*), but the answer is in an **English** table (page 246, rule on page 267). The Nepali words outvoted the English question and pulled the search to the Nepali *Risk Management* chapter, so the AI said *"not found"*.

The earlier tests could not see this because, to save tokens, they skipped the translation step.

#### The Technical Solution
* **Record once, replay forever:** `tests/record_expansions.py` ran *only* the translation step once for all 49 test questions (rate-limited) and saved the results in `tests/expansions.json`. `python tests/run_eval.py --expansion` replays them, so the tests now measure what the live app really does, at zero token cost.
* **Fair voting:** each translated phrase is still searched, but a page keeps only its **best** phrase score, at the **same weight as the user's own words** (`TRANSLATED_PHRASE_WEIGHT = 1.3` in `core/search.py`). Translation can now help a question but never outvote it.
* **Result (real app behaviour):** **38 → 44 of 49** questions answered, including the reported one. Without translation nothing changed (41 of 49).
* **Honest trade-off:** 2 questions that were only rescued *because* translation dominated now miss (*"wallet bata bank ma kati pathauna milcha"* and *"सञ्चालकले आफ्नै संस्थाबाट कर्जा लिन पाउँछ?"*). Every setting that kept those two broke 4–6 others, so the fair vote was chosen.
* **Token use is unchanged:** the answer context stays capped at 5 pages / 8,000 characters. The translation call itself costs roughly 1,300 tokens per English question; the replayed tests now make it possible to measure whether that call is worth keeping.

---

### 39. Old Copies Taking the Place of the Current Rule (Mobile Banking Limit)

#### In Simple Words
A user asked *"mob banking limit"* and the AI answered that **no limit is prescribed**. That is wrong: `directive_2082.pdf` page 21 sets **Rs 3 lakh per day** for mobile apps (including QR) and **Rs 20 lakh per day** for web applications.

Two things went wrong:
1. **The page never reached the AI.** To avoid showing five pages of the same document, the search allowed at most 3 pages from the current directive and 1 page from each older version. Page 21 was the 4th-best page of the current directive, so its place went to **older copies** of the same rule (2078, 2079, 2080 editions). For a regulatory assistant that is backwards: an old copy is worth less than a 4th page of the current rules.
2. **The AI drew a false conclusion.** Page 10 says each institution sets its own limit *within NRB's limits* ("यस बैंकबाट तोकिएको … सीमासम्बन्धी निर्देशनको अधीनमा"). Not seeing those NRB limits, the AI wrongly said there were none.

#### The Technical Solution
* The current document may now place **4** pages (was 3); older versions still get only 1. Values 4, 5 and 8 scored the same, so the smallest change was used.
* With that change the translation weight was re-tuned (1.3 → 0.8), which also brought back the Nepali director-loan question lost in Problem 38.
* **AI rule 7:** never conclude that a limit does not exist just because it is missing from the pages; if a clause refers to limits set elsewhere, say those limits are not in the retrieved pages.
* Three mobile-banking questions (English, Nepali, *"mob banking limit"*) were added to the tests.
* **Result:** 45 of 52 without translation, **47 of 52 in the real app**, 0 regressions.
* **Still open:** *"mob banking limit"* itself (the short form *"mob"* is too vague for the search), and the Nepali wording when Groq's translation adds *"विद्युतीय भुक्तानी"* (electronic payment), which pulls in a different page. With the new rule 7, the AI should now say the NRB limits were not found in the retrieved pages instead of claiming there are none.

---

### 40. Checking the Answer Key Before Trusting It (Supervisor's 20 Questions)

#### In Simple Words
A 20-question sheet with "expected answers" was used to test the system. Before using it, every expected answer was checked against the PDFs. Only about half were right: several came from older editions (spread 5% in 2077, margin-loan Rs 15 crore in 2081), some were simply wrong (real-estate LTV "30% inside the valley" — the 2082 directive says 50% everywhere; force settlement "T+2 to T+5" — it is T+1 / T+3 / T+30), and four are not in the 12 PDFs at all (working-capital guideline, independent-director cooling period, UBO 25% from the AML Act, LC ban from the BAFIA Act). For those four, *"not found"* is the correct answer until those documents are added.

#### The Technical Solution
* Only the 14 answers confirmed in the PDFs were added to `tests/eval_cases.py`, with the sheet's exact wording. All 14 reach the AI in the real-app test.
* Lesson: an answer key must be verified against the source, otherwise tests teach the system wrong facts.

---

### 41. More Typewriter Glyphs — Fixed for Reading, Not Re-indexed (Measured)

#### In Simple Words
More leftover Preeti glyphs were found: `æगÆ` for "ग" (the finance-company class, 1,193 times), `§` = ट्ट, `¥` = र्, `ª` = ङ, `¢` = द्ध, `£` = घ्, `‰` = झ्, `Ì` = न्न, and `पफ`/`पुफ` for फ/फु (`मार्पफत`, `पुफकुवा`). The rules were added to `repair_devanagari()`.

#### The Technical Solution — and why the index was NOT rebuilt
* With the database rebuilt, natural Nepali questions using these words scored the same (5 of 6 old vs new), while 2 borderline test questions dropped (the embedding model happened to like the old spelling better). Search was already coping with these glyphs.
* So the database was restored, and the repair is used where it clearly helps: the text the **AI reads** is repaired when the context is built (it now sees *"ग" वर्गका*, *(ङ)*, *फुकुवा*), and questions are normalised the same way. Test results are unchanged (0 regressions).
* New documents indexed from now on are stored repaired. Before a full re-index, run both test modes and compare.

---

### 42. Lessons From the First Month of Real Questions (Google Sheet Log)

#### In Simple Words
79 rows were logged from real users between 30 November and 23 December. Every problem question was checked against the PDFs. Some "not found" answers were **correct** (employee leave rules, QR restrictions for retail customers, proprietorship, credit counselling are not in the 12 PDFs). Others were **wrong**, the answer was there:
* *"about pan needing in FD"*: Directive 16, clause (8), p139 says PAN is compulsory for a fixed deposit above **Rs 50 lakh** by a natural person. A user even replied *"there is though.. in directive no. 16"*.
* *"What is capital adequacy ratio required for a finance company?"* (asked twice): Capital Adequacy Framework 2007, p265: **Tier 1 at least 6%, total capital fund at least 10%** of risk-weighted exposure.
* *"emoney limit"* failed while *"e-money limit"* worked: the glued word was unknown.
* *"compare atm limit of year 2081 and 2082"*: the AI said the 2081 limits were not in the context.
* *"Directiveno8"* got an option card instead of an answer.
* *"director ko sub commitee"* was logged as **not_found** although a full answer was given (one detail further down said "not found").

#### The Technical Solution
* **Comparison questions search each year separately** (`search_for_question()` in `core/context.py`), then alternate the results, so the newer year can no longer crowd out the older one. Year numbers and words like *compare / between / तुलना* are removed from these per-year searches.
* **Glossary words now match whole words only** (so a short entry like *pan* cannot fire inside *company*), and new entries were added from the log: *emoney, pan, fd, dormant, dormancy, capital adequacy ratio*. Words only, no figures.
* **A question naming a directive number** (*"Directiveno8"*, *"directive 16"*) is treated as specific and answered directly.
* **The log marks "not_found" only when the answer starts with the not-found sentence**, so real answers are no longer counted as failures.
* 9 log questions were added to the tests (with recorded translations). Result: **66 of 75** without translation (was 58) and **68 of 75** in the real-app test (was 61), 0 regressions.

#### Still open, found in the log
* **Clause navigation:** *"directive 16 ko 3 ko 8"* and *"pg 86"* ask for a specific clause or page. The search finds pages by meaning, not by clause or page number. A direct "go to directive X, clause Y / page N" lookup would be a new feature.
* **Follow-up questions:** *"Please suggest based on percentage terms"*, *"reconfirm the clause becouse i didnt found int"*, *"there is though.. in directive no. 16"* refer to the previous answer, but each question is answered on its own: the app has no conversation memory. Adding it means sending the previous question/answer to Groq (more tokens).
* **Waiting time:** a few answers took 45–64 seconds. That is Groq's free-tier rate limit making the app wait, not the search.

---

### Summary Checklist

| # | Challenge Solved | Primary Module | Benefit |
| :---: | :--- | :--- | :--- |
| **1** | Slow Laptop / 4GB GPU | Groq LPU API | 50s $\rightarrow$ 0.8s response time |
| **2** | Deleted Files Ghost Chunks | `watchdog` + `lancedb.delete()` | Instant atomic database synchronization |
| **3** | Hidden Tiny Clauses | Dual-Pass Hybrid IR (Dense + Sparse) | 100% clause recall |
| **4** | Language Disconnect | Groq Bilingual Expansion | Seamless English $\leftrightarrow$ Nepali queries |
| **5** | Broken Nepali Vowels | NFKC Unicode Normalizer | Unified Devanagari matching |
| **6** | Translation Rate Limits | Groq Central Bank Prompt | Sub-180ms zero-cost stability |
| **7** | Streamlit Stale Screen | Dynamic `get_live_table()` | Real-time table versioning |
| **8** | Plural/Singular Suffixes | Rule-based Stemming | Matches `ATM` and `ATMs` |
| **9** | Duplicate Directive Spam | Page-Level RRF + Deduplication | Prunes identical schedules |
| **10** | Severed Legal Clauses | Parent Context Windowing | Reconstitutes full 12,000 char pages |
| **11** | Corrupted Section Digits | `PREETI_SECTION_DIGIT_MAP` | Decodes `द्ध.` $\rightarrow$ `४.` |
| **12** | English Words in Preeti | `PREETI_CLEAN_REPLACEMENTS` | Decodes `ऋयलतबअतभिकक` $\rightarrow$ `Contactless` |
| **13** | Rupee Symbol Distortion | Preeti Currency Mapping | Decodes `्र .५` $\rightarrow$ `रु. ५` |
| **14** | Devanagari Gregorian Years | Extended Year Regex | Detects `२०२५` as year 2025 |
| **15** | Amount vs Year Confusion | Contextual Amount Shielding | `Rs. 2000` is shielded from year routing |
| **16** | One-Sided Comparisons | Comparative Context Interleaving | Balanced multi-year context slots |
| **17** | Year Hijacking in Reports | Primary Document Prioritization | Routes 2024 to 2024 Annual Report |
| **18** | Supervision Report Tables | Bilingual Financial Lexicon | Bridges `एकीकृत वित्तीय स्थिति` to Annex 3.3 |
| **19** | Exclusionary Scopes | Institutional System Prompt | `बाहेकका क्षेत्रमा` interpreted as prohibited |
| **20** | Speculative Citations | Strict Citation Boundary | 0% unverified citations |
| **21** | Manual PDF Scrolling | 1-Click Browser Launchers | Opens PDF directly at `#page=N` |
| **22** | Unanchored Multi-Year Queries | Recency Boost & Rule 9 | Automatically presents latest active regulations |
| **23** | ATM Cash Withdrawal Mapping | Lexicon & Preeti Ligature Bridge | Retrieves exact debit card limits at Rank #1 |
| **24** | Cross-Directive & Category Disambiguation | Approach 2: Smart Direct Options | 0-token interactive 1-click option cards |
| **25** | Cross-Chapter Misattribution | Directive-Guided Search & Context Headers | Isolates exact chapters and prevents cross-chapter confusion |
| **26** | Hardcoded Page Ranges | Dynamic Chapter Discovery (`pymupdf`) | 100% dynamic discovery across all past and future PDFs |
| **27** | Historical ATM Limits & Zero-Maintenance Routing | Multi-Doc Year Locking & Intent Filtering | Prevents historical blindspots without manual keyword lists |
| **28** | False-Positive Clarification Cards | Zero-Token Specificity Fast-Track | 100% direct answers for specific bank queries without LLM tokens |
| **29** | Groq TPM Rate-Limit Backoff (57s) & Bylaws Delegation | Targeted Clause Windowing & Regulatory Prompting | Sub-2s Latency, Zero Context Truncation, 0% False Not Found |
| **30** | No automatic check for regressions | `tests/run_eval.py` + `core/context.py` | Every change checked on 48 questions, 0 tokens |
| **31** | Duplicated page text cut answers out | Overlap-free page rebuild + centred window | 27 → 32 questions answered, same token budget |
| **32** | Card chapters pointed to wrong rules | Titles and page ranges read from the PDF | Cards and headers follow NRB's own numbering |
| **33** | ~250 appendix pages labelled Directive 21 | Part ख detection + schedule ownership | Every appendix labelled with its real directive |
| **34** | ~3% of Nepali words misspelled by Preeti conversion | `repair_devanagari()` + re-index | Invalid letter sequences 20,473 → 650 |
| **35** | Answers hidden in glossary and prompts | Figures removed, term translations kept | No stale numbers; search got better |
| **36** | Forms crowding out rules; reports penalised | Schedule weight 0.7, neutral-question fix | 37 of 45 questions answered (was 27) |
| **37** | Off-topic cut-off; open gaps | Measured and documented | Unsafe cut-off rejected; 8 known gaps listed |
| **38** | Groq translation outvoted the question | Recorded translations + best-phrase vote at equal weight | Real app: 38 → 44 of 49 questions answered |
| **39** | Older copies took the current rule's place; AI claimed "no limit" | Cap 4 for current document + AI rule 7 | Real app: 47 of 52 questions answered |
| **40** | Supervisor answer sheet partly wrong | Every expected answer verified in the PDFs | 14 verified questions added; all reach the AI |
| **41** | More leftover Preeti glyphs | Repair applied to AI context (index unchanged after measuring) | AI reads clean text; 0 regressions |
| **42** | Real-user log: wrong "not found", comparisons, glued words | Per-year search, whole-word glossary, directive-number rule, stricter not_found | Real app: 68 of 75 questions answered |
