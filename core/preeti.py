"""
Preeti font mapping and legacy text normalization utilities.
"""

import re

PREETI_SECTION_DIGIT_MAP = [
    (r'(?<![०-९\d])द्ध\.', '४.'),
    (r'(?<![०-९\d])द्द\.', '२.'),
    (r'(?<![०-९\d])ज्ञ\.', '१.'),
    (r'\(ज्ञ\)', '(१)'),
    (r'\(द्द\)', '(२)'),
    (r'\(द्ध\)', '(४)'),
]

PREETI_LIGATURE_FIXES = [
    ('आर्थकि', 'आर्थिक'),
    ('गरार्इ', 'गराई'),
    ('इकार्इ', 'इकाई'),
    ('र्इ', 'ई'),
    ('गनर्ुपनर्े', 'गर्नुपर्ने'),
    ('गनर्े', 'गर्ने'),
    ('व्यत्तिफ', 'व्यक्ति'),
    ('कैफियतह्र', 'कैफियतहरू'),
    ('विवरणह्र', 'विवरणहरू'),
    ('उपायह्र', 'उपायहरू'),
    ('भुत्तफानी', 'भुक्तानी'),
    ('भिफक्न', 'झिक्न'),
    ('भिफक्ने', 'झिक्ने'),
    ('उपयर्ुत्तफ', 'उपर्युक्त'),
    ('अतिरित्तफ', 'अतिरिक्त'),
    ('सम्बन्िधत', 'सम्बन्धित'),
    ('निदर्ेशन', 'निर्देशन'),
    ('नियुत्तफ', 'नियुक्त'),
    ('उत्तफ', 'उक्त'),
    ('सम्भफाैता', 'सम्झौता'),
    ('स्वःघोषणा', 'स्वघोषणा'),
    ('स्व-घोषणा', 'स्वघोषणा'),
    ('अन्ितम', 'अन्तिम'),
    ('भाैगोलिक', 'भौगोलिक'),
    ('माैज्दात', 'मौज्दात'),
]

PREETI_CLEAN_REPLACEMENTS = [
    ('ऋयलतबअतभिकक', 'Contactless'),
    ('म्यफभकतष्अ ऋबचम क्अजभफभ', 'Domestic Card Scheme'),
    ('्र .', 'रु. '),
    ('्र.', 'रु. '),
    ('इखभचलष्नजत धबबिलअभ', 'Overnight Balance'),
    ('इखभचलष्नजत', 'Overnight'),
    ('धबबिलअभ', 'Balance'),
    ('ँयचअभ क्भततभिफभलत', 'Force Settlement'),
    ('ँयचअभ', 'Force'),
    ('क्भततभिफभलत', 'Settlement'),
    ('क्भततिभफभलत', 'Settlement'),
    ('क्थकतभफ ब्गमष्त', 'System Audit'),
    ('क्थकतभफ ग्उनचबमभ', 'System Upgrade'),
    ('प्रतिस्थापन वा क्थकतभफ ग्उनचबमभ', 'प्रतिस्थापन वा System Upgrade'),
    ('प्रतिस्थापन वा System ग्उनचबमभ', 'प्रतिस्थापन वा System Upgrade'),
    ('प्रतिस्थापन वा ग्उनचबमभ', 'प्रतिस्थापन वा Upgrade'),
    ('ग्उनचबमभ', 'Upgrade'),
    ('क्थकतभफ', 'System'),
    ('ब्गमष्त', 'Audit'),
    ('ब्गमषत', 'Audit'),
    ('ऋऋत्ख् ऋबफभचब', 'CCTV Camera'),
    ('ऋऋत्ख्', 'CCTV'),
    ('ऋबफभचब', 'Camera'),
    ('ःभफयचथ धबअपगउ', 'Memory Backup'),
    ('ःभफयचथ', 'Memory'),
    ('धबअपगउ', 'Backup'),
    ('द्यबअपगउ', 'Backup'),
    ('क्ष्धँत्', 'IBFT'),
    ('क्ष्द्यँत्', 'IBFT'),
    ('नयब्ःी क्यातधबचभ', 'goAML Software'),
    ('नयब्ःी', 'goAML'),
    ('क्यातधबचभ', 'Software'),
    ('त्जचभकजयमि त्चबलकबअतष्यल च्भउयचतष्लन( त्त्च्०', 'Threshold Transaction Reporting (TTR)'),
    ('त्जचभकजयमि त्चबलकबअतष्यल च्भउयचतष्लन', 'Threshold Transaction Reporting'),
    ('त्जचभकजयमि', 'Threshold'),
    ('त्त्च्', 'TTR'),
    ('क्त्च्', 'STR'),
    ('क्ब्च्', 'SAR'),
    ('ग्क्क्म्', 'USSD'),
    ('प्थ्ऋ', 'KYC'),
    ('ब्त्ः', 'ATM'),
    ('एइक्', 'POS'),
    ('एइत्', 'POT'),
    ('क्ष्ककगभच', 'Issuer'),
    ('ष्ककगभच', 'Issuer'),
    ('ब्अत्रगष्चभच', 'Acquirer'),
    ('ख्गलिभचबदष्ष्ितष्भक', 'Vulnerabilities'),
    ('म्ऋ(म्च्', 'DC-DR'),
    ('९त्ंघ०', '(T+3)'),
    ('९त्ंज्ञ०', '(T+1)'),
    ('९त्ंघण्०', '(T+30)'),
    ('त्ंघ', 'T+3'),
    ('त्ंज्ञ', 'T+1'),
    ('त्ंघण्', 'T+30'),
    ('९ब्ःी०', '(AML)'),
    ('९ऋँत्०', '(CFT)'),
    ('ब्ःीरऋँत्', 'AML/CFT'),
]

# ---------------------------------------------------------------------------------------------
# General repair of Preeti-converter output.
# Every rule below only rewrites letter sequences that are INVALID in Unicode Devanagari
# (e.g. a virama followed directly by a vowel sign), so correctly spelled text is never changed.
# ---------------------------------------------------------------------------------------------
_CONS = r'[क-हक़-य़]़?'                 # consonant (+ optional nukta)
_CLUSTER = rf'(?:{_CONS}्)*{_CONS}'                         # consonant cluster, e.g. ट्र, क्ष
_MATRA = r'[ा-ौॢॣ]'                          # dependent vowel sign

# "ि" typed before a conjunct lands inside it:  राष्िट्रय -> राष्ट्रिय, निष्िक्रय -> निष्क्रिय
_I_MATRA_INSIDE_CLUSTER = re.compile(rf'्ि({_CLUSTER})')
# Reph "र्" placed after its consonant:  पनर्ेछ -> पर्नेछ, वगर्ीकरण -> वर्गीकरण, गनर्ु -> गर्नु
_REPH_AFTER_CLUSTER = re.compile(rf'({_CLUSTER})र्({_MATRA})')
# Preeti half-letter + "f" (= full letter) became virama + ा/ो/ौ:  निक्ष्ोप -> निक्षेप, व्यवस्थ्ाा -> व्यवस्था
_HALF_PLUS_F = re.compile(r'्([ाोौ])')
_HALF_PLUS_F_MAP = {'ा': '', 'ो': 'े', 'ौ': 'ै'}
# Clause brackets typed in Preeti: "(" became ९ and ")" became ०, e.g. ९द्द० -> (द्द) -> (२), ९घ० -> (घ).
# Requires letters inside, so real numbers such as १९० can never match.
_PREETI_BRACKETS = re.compile(r'(?<![०-९\d])९((?:ज्ञ|द्द|द्ध|[क-ह](?:्[क-ह])?)(?:ज्ञ|द्द|द्ध)?)०(?![०-९\d])')
# Glyphs the converter mapped to stray characters / two-letter sequences
_GLYPH_FIXES = [
    ('æ', '"'), ('Æ', '"'),  # quote marks: æगÆ वर्गका -> "ग" वर्गका (so "ग वर्ग" can be matched)
    ('ªि', 'िङ'),          # रिपोर्टªि -> रिपोर्टिङ (ि belongs before ङ)
    ('ª', 'ङ'),            # बैंकिª -> बैंकिङ, मूल्याª्कन -> मूल्याङ्कन
    ('§', 'ट्ट'),           # छु§ै -> छुट्टै, क§ी -> कट्टी
    ('¥', 'र्'),            # पु¥याएको -> पुर्याएको
    ('¢', 'द्ध'),           # बृ¢ि -> बृद्धि, शु¢ता -> शुद्धता
    ('£', 'घ्'),            # ना£ने -> नाघ्ने
    ('‰', 'झ्'),            # बु‰नु -> बुझ्नु
    ('Ì', 'न्न'),           # सम्पÌ -> सम्पन्न
    ('पुफ', 'फु'),          # पुफकुवा -> फुकुवा, आपुफले -> आफुले
    ('पफ', 'फ'),           # मार्पफत -> मार्फत, तर्पफबाट -> तर्फबाट, पफोटो -> फोटो
    ('Ë', 'ङ्ग'),          # बैंकिË -> बैंकिङ्ग
    ('Í', 'ङ्क'),          # मूल्याÍन -> मूल्याङ्कन
    ('त्तिफ', 'क्ति'),     # नियुत्तिफ -> नियुक्ति
    ('त्तफ', 'क्त'),       # चुत्तफा -> चुक्ता, उपयुत्तफ -> उपयुक्त
    ('भफ', 'झ'),          # सम्भफनु -> सम्झनु, सुभफाव -> सुझाव
    ('ाै', 'ौ'),   # ाै -> ौ  (काठमाडाैं -> काठमाडौं)
    ('ाे', 'ो'),   # ाे -> ो
]


def repair_devanagari(text: str) -> str:
    """Fixes the systematic spelling damage left by Preeti -> Unicode conversion."""
    if not text:
        return text
    for bad, good in _GLYPH_FIXES:
        text = text.replace(bad, good)
    text = _PREETI_BRACKETS.sub(r'(\1)', text)
    text = _I_MATRA_INSIDE_CLUSTER.sub(lambda m: '्' + m.group(1) + 'ि', text)
    text = _REPH_AFTER_CLUSTER.sub(lambda m: 'र्' + m.group(1) + m.group(2), text)
    text = _HALF_PLUS_F.sub(lambda m: _HALF_PLUS_F_MAP[m.group(1)], text)
    return text


def decode_preeti_text(text: str) -> str:
    """Universal Preeti font decoder and Devanagari normalizer (idempotent)."""
    if not text:
        return ""
    # 1. Known English words typed in Preeti font (must run before the general repair,
    #    which would otherwise alter these garbled tokens)
    for garbled, clean in PREETI_CLEAN_REPLACEMENTS:
        text = text.replace(garbled, clean)
    # 2. Standard Devanagari spelling / ligature fixes
    for err, fix in PREETI_LIGATURE_FIXES:
        text = text.replace(err, fix)
    # 3. General rule-based repair of converter damage
    text = repair_devanagari(text)
    # 4. Section numbers and points (e.g. द्ध. -> ४., (ज्ञ) -> (१)); after step 3 restores brackets
    for pat, rep in PREETI_SECTION_DIGIT_MAP:
        text = re.sub(pat, rep, text)
    return text

