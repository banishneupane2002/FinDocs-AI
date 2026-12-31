"""
Ground-truth test set for retrieval quality (what the LLM gets to see).

Every answer below was located by searching the document text directly, independent of the
search code. A case PASSES only when the answer text itself is inside the LLM context.

FAMILIES: name -> (expected source regex, answer regex, "same document family" regex used to
detect an answer coming only from an OLDER version of the document).
"""

UD = r"Unified_directive_2082"
PD = r"^directive_2082"

FAMILIES = {
    "LTV_FHB":   (UD, r"First Home Buyer.{0,200}८० प्रतिशत|८० प्रतिशतसम्म", r"Unified"),
    "LTV_RE":    (UD, r"रियल ?स्टेट.{0,200}५० प्रतिशत|५० प्रतिशतसम्म मात्र", r"Unified"),
    "SOL":       (UD, r"२५ प्रतिशतसम्मको एकल ग्राहक|एकल ग्राहक.{0,80}२५ प्रतिशत", r"Unified"),
    "CRR":       (UD, r"४ .?चार.? ?प्रतिशत अनिवार्य|दायित्वको ४", r"Unified"),
    "SLR":       (UD, r"वैधानिक तरलता अनुपात.{0,300}(१२|१०) प्रत", r"Unified"),
    "WALLET":    (PD, r"वालेटबाट (अन्य )?बैंक ख", r"directive_20"),
    "OVERNIGHT": (PD, r"५०,?000|५० हजार", r"directive_20"),
    "IBFT":      (PD, r"(IBFT|रकमान्तर|क्ष्धँत्).{0,250}(रु\.? ?१०|१० ?सम्म)", r"directive_20"),
    "CCTV":      (PD, r"नब्बे|९० ?दिन", r"directive_20"),
    "TTR":       (PD, r"१० लाख.{0,250}१५ दिन|१५ दिनभित्र", r"directive_20"),
    "ATM_2082":  (PD, r"५० हजार|५०,०००", r"directive_20"),
    "NPL_FC24":  (r"Annual_Report_2024", r"10\.31", r"Annual_Report"),
    "FC_PROFIT": (r"Annual_Report_2025", r"0\.67", r"Annual_Report"),
    # Directive 6 clause 14 (p75) / p27: "शिक्षा कर्जा, हायर पर्चेज कर्जा, घर कर्जा ... बाहेक"; also Annual Report 2025 p45
    "DIR_LOAN":  (r"Annual_Report_2025|Unified_directive_2082", r"educational loan|hire purchase|शिक्षा कर्जा|हायर पर्चेज", r"Unified|Annual"),
    "NBL":       (r"Annual_Report_202[45]", r"1937", r"Annual_Report"),
    "SOL_2080":  (r"Unified_directive_2080", r"२५ प्रतिशत", r"Unified"),
    # Answers that exist ONLY in the schedules (अनुसूची) -- the English Capital Adequacy Framework
    "RW_RESI":   (UD, r"residential propert.{0,400}60 ?%|60 ?%.{0,60}residential", r"Unified"),
    "RW_OD":     (UD, r"Overdraft Loans shall attract risk weight of 150 ?%", r"Unified"),
    "CAR_BREACH": (UD, r"inform NRB within 30 days", r"Unified"),
    # Reported by the user: directive_2082 p21 (mobile app incl. QR: ३ लाख/day; web application: २० लाख/day)
    "MOBILE_LIMIT": (PD, r"मोबाइल एप्लिकेशन.{0,80}३ लाख", r"directive_20"),
    # Supervisor's 20-question sheet -- only questions whose answer was VERIFIED in the PDFs
    # (several "expected answers" on the sheet were wrong or not in the documents; see docs, problem 40)
    "SHEET_SOL":     (UD, r"२५ प्रतिशतसम्मको एकल ग्राहक", r"Unified"),
    "SHEET_HOME":    (UD, r"(निजी|व्यक्तिगत) आवासीय घर कर्जा.{0,350}७० प्रतिशत|७० प्रतिशतसम्म कायम", r"Unified"),
    "SHEET_SLR":     (UD, r"वित्त कम्पनीले १० प्रतिशत वैधानिक तरलता", r"Unified"),
    "SHEET_PENALTY": (UD, r"नपुग भए जति रकममा प्रचलित बैंक दरको", r"Unified"),
    "SHEET_MARGIN":  (UD, r"मार्ज(?:नि|िन) प्रकृतिको कर्जा.{0,200}४० प्रतिशत|४० प्रतिशतसम्म मात्र प्रवाह", r"Unified"),
    "SHEET_CD":      (UD, r"९० प्रतिशत तोकिएको|प्रचलित बैंक दरको आधारमा हर्जाना", r"Unified"),
    "SHEET_TTR":     (r"Unified_directive_2082|^directive_2082", r"१५ दिनभित्र", r"Unified|directive_20"),
    "SHEET_REVERSAL": (PD, r"\(T\+1\)", r"directive_20"),
    "SHEET_AGENT":   (PD, r"फुकुवा भएको कम्तीमा ३ वर्ष", r"directive_20"),
    "SHEET_NPL25":   (r"Annual_Report_2025", r"11\.34", r"Annual_Report"),
    "SHEET_KARNALI": (r"Annual_Report_2025", r"21 DB branches and 3 FC branches", r"Annual_Report"),
    # From the Google Sheet question log (Dec 2026); answers verified in the PDFs
    "PAN_FD":      (UD, r"५० लाख भन्दा बढीको मुद्दती निक्षेप.{0,80}स्थायी लेखा नम्बर", r"Unified"),
    "CAR_FC":      (UD, r"Tier 1 \(core\) capital of not less than 6 percent|capital fund of not less than 10 percent", r"Unified"),
    "DORMANT":     (UD, r"कल खाता र चल्ती खाताको हकमा १ (?:बर्ष|वर्ष)", r"Unified"),
    "ATM_2081":    (r"^directive_2081", r"(नगद झिक्ने|ATM).{0,400}(१ लाख|१,००,०००)", r"directive_20"),
    # Page requests ("page 85"): the exact PDF page must be given to the AI
    "PAGE85_UD":  (r"^Unified_directive_2082\.pdf", r"सहायक कम्पनीले आफूले जारी गरेको", r"Unified"),
    "PAGE86_UD":  (r"^Unified_directive_2082\.pdf", r"खारेजी र बचाउ|सहायक कम्पनी", r"Unified"),
    "PAGE21_PD":  (PD, r"मोबाइल बैंकिङ्ग तथा वेब एप्लिकेशन", r"directive_20"),
    # Reported by the user (answer on p246 table; also p222/p267 text)
    "RW_FOREIGN": (UD, r"(?i)foreign\s+government\S*\s+and\s+(?:their\s+)?central\s+banks?.{0,120}(?:ECA|\d+\s?%)", r"Unified"),
}

# (family, style, question) -- styles mimic how different employees actually type.
CASES = [
    ("LTV_FHB", "en", "What is the maximum LTV ratio for a first home buyer?"),
    ("LTV_FHB", "np", "पहिलो पटक घर खरिद गर्ने व्यक्तिलाई घर कर्जामा LTV कति प्रतिशत हुन्छ?"),
    ("LTV_FHB", "sloppy", "first home loan how much percent of house value bank can give"),
    ("LTV_FHB", "roman", "pahilo ghar kinne lai kati LTV dina milcha"),
    ("LTV_FHB", "short", "home loan LTV"),
    ("LTV_RE", "en", "What is the LTV limit for real estate loans?"),
    ("LTV_RE", "np", "रियल स्टेट कर्जाको LTV कति हो?"),
    ("LTV_RE", "sloppy", "real estat lone ltv kati"),
    ("SOL", "en", "What is the single obligor limit?"),
    ("SOL", "np", "एकल ग्राहक कर्जा सीमा कति छ?"),
    ("SOL", "sloppy", "maximum loan we can give to one customer group"),
    ("SOL", "typo", "singel obliger limt"),
    ("SOL", "short", "SOL?"),
    ("CRR", "en", "What is the CRR requirement for finance companies?"),
    ("CRR", "np", "वित्त कम्पनीले कति प्रतिशत अनिवार्य नगद मौज्दात राख्नुपर्छ?"),
    ("CRR", "roman", "crr kati ho"),
    ("CRR", "sloppy", "how much cash reserve we need to keep in nrb"),
    ("SLR", "en", "What is the statutory liquidity ratio for finance companies?"),
    ("SLR", "np", "ग वर्गको वैधानिक तरलता अनुपात कति हो?"),
    ("SLR", "short", "SLR"),
    ("WALLET", "en", "What is the daily limit for transferring from a wallet to a bank account?"),
    ("WALLET", "np", "वालेटबाट बैंक खातामा दैनिक कति रकम पठाउन मिल्छ?"),
    ("WALLET", "roman", "wallet bata bank ma kati pathauna milcha"),
    ("OVERNIGHT", "en", "What is the maximum overnight balance allowed in a wallet?"),
    ("OVERNIGHT", "sloppy", "how much money can stay in esewa wallet at night"),
    ("IBFT", "en", "What is the maximum IBFT fee per transaction?"),
    ("IBFT", "sloppy", "charge for sending money to other bank from mobile app"),
    ("CCTV", "en", "How many days must ATM CCTV footage be kept?"),
    ("CCTV", "sloppy", "atm camera recording kati din rakhnu parcha"),
    ("TTR", "en", "What is the deadline for threshold transaction reporting?"),
    ("TTR", "short", "TTR"),
    ("ATM_2082", "en", "What is the daily ATM cash withdrawal limit on a debit card?"),
    ("ATM_2082", "np", "डेबिट कार्डबाट दैनिक कति नगद झिक्न पाइन्छ?"),
    ("ATM_2082", "compare", "Compare debit card daily cash withdrawal limit between 2081 and 2082"),
    ("NPL_FC24", "en", "What was the NPL ratio of finance companies in mid-July 2024?"),
    ("NPL_FC24", "np", "२०२४ मा वित्त कम्पनीहरूको खराब कर्जा अनुपात कति थियो?"),
    ("NPL_FC24", "short", "fc npl 2024"),
    ("FC_PROFIT", "en", "Did finance companies make a profit in FY 2024/25?"),
    ("FC_PROFIT", "vague", "finance companies were in loss last year?"),
    ("DIR_LOAN", "en", "Can directors take a loan from their own finance company?"),
    ("DIR_LOAN", "np", "सञ्चालकले आफ्नै संस्थाबाट कर्जा लिन पाउँछ?"),
    ("NBL", "en", "When was Nepal Bank Limited established?"),
    ("SOL_2080", "year", "2080 को निर्देशन अनुसार एकल ग्राहक कर्जा सीमा कति थियो?"),
    ("SOL", "noyear", "What is the single obligor limit in the 2083 directive?"),
    ("CRR", "multi", "What are the CRR and SLR for finance companies, and what is the penalty if not maintained?"),
    ("RW_RESI", "en", "What is the risk weight for claims secured by residential property?"),
    ("RW_OD", "en", "What risk weight applies to personal overdraft loans?"),
    ("CAR_BREACH", "en", "Within how many days must a bank inform NRB of a breach of minimum capital adequacy?"),
    ("RW_FOREIGN", "en", "risk weight for Claims on Foreign Government and Central Bank"),
    ("MOBILE_LIMIT", "en", "What is the daily transaction limit for mobile banking?"),
    ("MOBILE_LIMIT", "np", "मोबाइल बैंकिङको दैनिक कारोबार सीमा कति हो?"),
    ("MOBILE_LIMIT", "short", "mob banking limit"),
    # Supervisor's sheet, exact wording
    ("SHEET_SOL", "sheet", "Single Obligor Limit for fund-based loans in Class C?"),
    ("LTV_RE", "sheet", "Real estate loan LTV ratio inside Kathmandu Valley?"),
    ("SHEET_HOME", "sheet", "व्यक्तिगत आवासीय घर कर्जाको अधिकतम सीमा कति हो?"),
    ("SHEET_SLR", "sheet", "Minimum CRR and SLR requirement for finance companies?"),
    ("SHEET_PENALTY", "sheet", "Penalty calculation for CRR or SLR shortfall?"),
    ("SHEET_MARGIN", "sheet", "Share margin loan maximum ceiling per individual borrower?"),
    ("SHEET_CD", "sheet", "Penalty for breaching the 90% CD Ratio limit?"),
    ("DIR_LOAN", "sheet", "Can board directors obtain credit from their own institution?"),
    ("SHEET_TTR", "sheet", "Reporting deadline for TTR and STR to FIU?"),
    ("SHEET_REVERSAL", "sheet", "Reversal timeframe for failed ATM or QR transactions?"),
    ("WALLET", "sheet", "वालेटबाट बैंक खातामा दैनिक फण्ड ट्रान्सफर सीमा कति हो?"),
    ("SHEET_AGENT", "sheet", "Cooling-off period required for blacklisted agent?"),
    ("SHEET_NPL25", "sheet", "NPL ratio of Finance Companies in 2024/25 report?"),
    ("SHEET_KARNALI", "sheet", "कर्णाली प्रदेशमा फाइनान्स कम्पनीको शाखा संख्या कति छ?"),
    # Google Sheet question log, exact wording
    ("PAN_FD", "log", "about pan needing in FD"),
    ("PAN_FD", "log", "fixed deposit ko lagi pan chahinxa. kati fixed deposit huda chahinxa"),
    ("PAN_FD", "log", "directive 16 ko 3 ko 8"),
    ("CAR_FC", "log", "What is capital adequacy ratio required for a finance company?"),
    ("DORMANT", "log", "when will be institutional account shall be change to dormancy"),
    ("DORMANT", "log", "dormant period for institution"),
    ("WALLET", "log", "emoney limit"),
    ("WALLET", "log", "e-money limit"),
    ("ATM_2081", "log", "compare atm limit of year 2081 and 2082"),
    ("PAGE85_UD", "page", "page 85 (एकीकृत निर्देशन)"),
    ("PAGE86_UD", "page", "pg 86 unified directive"),
    ("PAGE85_UD", "page", "एकीकृत निर्देशनको पृष्ठ ८५ मा के छ?"),
    ("PAGE21_PD", "page", "page 21 of payment directive"),
]

# Behaviour cases: vague, greeting and out-of-scope questions.
# expect: "card" = a clarification card should appear, "answer" = should go straight to the LLM,
#         None = recorded for review only.
BEHAVIOUR = [
    ("loan", "card"), ("kyc", "card"), ("fees", "card"), ("deposit", "card"),
    ("rules", "card"), ("hi", "card"), ("help", "card"),
    ("interest rate", None), ("what about blacklist?", None),
    ("deposit rules for finance company", "answer"),
    ("ALMpolicy", "answer"), ("ALM policy", "answer"),   # from the Google Sheet log
    ("Directiveno8", "answer"), ("nrb directive16", "answer"),   # from the Google Sheet log
    ("page 85", "card"), ("pg 86", "card"),   # page number but no document -> "which document?" card
    ("What is today's USD exchange rate?", None),
    ("Who is the CEO of Best Finance?", None),
    ("What is the fixed deposit interest rate at Best Finance?", None),
]
