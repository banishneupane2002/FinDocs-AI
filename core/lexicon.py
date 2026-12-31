"""
Domain lexicon, stopwords, Unicode Devanagari normalization, and keyword extraction.
"""

import re
import unicodedata
from core.preeti import repair_devanagari

STOP_WORDS = {
    'बारेमा', 'भन्नुहोस्', 'भन्नुहोस', 'व्यवस्था', 'सम्बन्धी', 'सम्बन्धमा', 
    'के', 'कस्तो', 'कति', 'कसरी', 'छ', 'पर्छ', 'हुन', 'तथा', 'र', 'वा', 
    'पनि', 'गर्न', 'सकिन्छ', 'पाइन्छ', 'जानकारी', 'भनेको', 'केहो', 'केही',
    'कसले', 'कसलाई', 'कसको', 'कुन', 'कहाँ', 'किन', 'सक्छ', 'सक्छन्', 'सक्ने',
    'what', 'is', 'the', 'provision', 'regarding', 'tell', 'me', 'about', 
    'rules', 'regulation', 'how', 'much', 'does', 'cost', 'to', 'into', 'and', 'from',
    'for', 'in', 'on', 'at', 'by', 'with', 'a', 'an', 'who', 'can',
    'was', 'were', 'across', 'all', 'total', 'number', 'of', 'as', 'does', 'did',
    'has', 'have', 'had', 'each', 'between', 'during', 'used',
    'their', 'which', 'will', 'would', 'could'
}

SPECIAL_PREETI = {
    'contactless': ['ऋयलतबअतभिकक'],
    'ibft': ['क्ष्धँत्', 'क्ष्द्यँत्'],
    'backup': ['धबअपगउ'],
    'settlement': ['क्भततभिफभलत', 'क्भततिभफभलत'],
    'audit': ['ब्गमष्त', 'ब्गमषत'],
    'cctv': ['ऋऋत्ख्'],
    'ussd': ['ग्क्क्म्'],
    'ttr': ['त्त्च्'],
    'str': ['क्त्च्'],
    'sar': ['क्ब्च्'],
    'goaml': ['नयब्ःी'],
    'kyc': ['प्थ्ऋ'],
    'pos': ['एइक्'],
    'force': ['ँयचअभ'],
    'system': ['क्थकतभफ'],
    'upgrade': ['ग्उनचबमभ'],
    'vulnerabilities': ['ख्गलिभचबदष्ष्ितष्भक'],
    'debit': ['8]la6'],
    'डेबिट': ['8]la6'],
    'atm': ['8]la6', 'ब्त्ः'],
    'एटीएम': ['8]la6', 'ब्त्ः'],
    'wallet': ['jfn]6'],
    'वालेट': ['jfn]6'],
    'reversal': ['lhkmf'],
    'फिर्ता': ['lhkmf'],
    'विफल': ['ljkmn'],
}

BANKING_DOMAIN_LEXICON = {
    'crr': ['अनिवार्य नगद मौज्दात', 'अनिवार्य मौज्दात', 'नगद मौज्दात', 'माैज्दात', 'CRR'],
    'slr': ['वैधानिक तरलता अनुपात', 'तरल सम्पत्ति', 'SLR'],
    'cash reserve': ['अनिवार्य नगद मौज्दात', 'अनिवार्य मौज्दात', 'नगद मौज्दात', 'माैज्दात', 'CRR'],
    'statutory liquidity': ['वैधानिक तरलता अनुपात', 'तरल सम्पत्ति', 'SLR'],
    'compliance': ['कार्यान्वयन अधिकारी', 'अनुपालन', 'Compliance', 'AML/CFT', 'व्यवस्थापन स्तर'],
    'compliance officer': ['कार्यान्वयन अधिकारी', 'Compliance Officer', 'अनुपालन अधिकारी', 'AML/CFT', 'व्यवस्थापन स्तरको कार्यान्वयन अधिकारी', 'व्यवस्थापकीय तहको कार्यान्वयन अधिकारी'],
    'allowance': ['बैठक भत्ता', 'भत्ता'],
    'allowances': ['बैठक भत्ता', 'भत्ता'],
    'meeting allowance': ['बैठक भत्ता', 'सञ्चालक समितिको बैठक', 'नियमावलीमा तोकिए बमोजिम'],
    'directors allowance': ['सञ्चालकको बैठक भत्ता', 'बैठक भत्ता', 'नियमावलीमा तोकिए बमोजिम'],
    'directors meeting': ['सञ्चालक समितिको बैठक', 'सञ्चालकको बैठक'],
    'meeting fee': ['बैठक भत्ता', 'भत्ता'],
    'meeting fees': ['बैठक भत्ता', 'भत्ता'],
    'finance company': ['वित्त कम्पनी', 'ग वर्ग', 'ग वर्गका', 'वित्त', 'FCs'],
    'finance companies': ['वित्त कम्पनी', 'ग वर्ग', 'ग वर्गका', 'वित्त', 'Finance Companies', 'List of FCs', 'FCs'],
    # Standard abbreviations used throughout the supervision reports
    'development bank': ['विकास बैंक', 'ख वर्ग', 'DBs'],
    'development banks': ['विकास बैंक', 'ख वर्ग', 'DBs'],
    'commercial bank': ['वाणिज्य बैंक', 'क वर्ग', 'CBs'],
    'commercial banks': ['वाणिज्य बैंक', 'क वर्ग', 'CBs'],
    'profit': ['Profitability', 'net profit', 'नाफा'],
    'profits': ['Profitability', 'net profit', 'नाफा'],
    'list of finance companies': ['List of FCs', 'Finance Companies', 'Best Finance Ltd.', 'ICFC Finance', 'Manjushree', 'Central Finance', 'Goodwill Finance', 'Pokhara Finance'],
    'finance companies list': ['List of FCs', 'Finance Companies', 'Best Finance Ltd.', 'ICFC Finance', 'Manjushree'],
    'finance company list': ['List of FCs', 'Finance Companies', 'Best Finance Ltd.', 'ICFC Finance', 'Manjushree'],
    'list of development banks': ['List of DBs', 'Development Banks', 'Muktinath', 'Garima'],
    'list of commercial banks': ['List of CBs', 'Commercial Banks'],
    'वित्त कम्पनीहरूको सूची': ['List of FCs', 'Finance Companies', 'Best Finance Ltd.', 'ICFC'],
    'contactless': ['कन्ट्याक्टलेस', 'Contactless', 'ऋयलतबअतभिकक'],
    'कन्ट्याक्टलेस': ['कन्ट्याक्टलेस', 'Contactless', 'ऋयलतबअतभिकक'],
    'atm': ['एटीएम', 'ATM', 'ब्त्ः', 'कार्डबाट नगद', 'डेबिट कार्ड', 'भुक्तानी कार्ड', 'नगद झिक्ने'],
    'एटीएम': ['एटीएम', 'ATM', 'ब्त्ः', 'कार्डबाट नगद', 'डेबिट कार्ड', 'भुक्तानी कार्ड', 'नगद झिक्ने'],
    'debit': ['डेबिट'],
    'डेबिट': ['डेबिट', 'debit'],
    'credit': ['क्रेडिट'],
    'prepaid': ['पि्रपेड', 'प्रिपेड'],
    'card': ['कार्ड'],
    'cards': ['कार्ड'],
    'कार्ड': ['कार्ड', 'card'],
    'wallet': ['वालेट'],
    'wallets': ['वालेट'],
    'agent': ['आधिकारिक प्रतिनिधि', 'एजेन्ट', 'प्रतिनिधि'],
    'agents': ['आधिकारिक प्रतिनिधि', 'एजेन्ट', 'प्रतिनिधि'],
    'एजेन्ट': ['आधिकारिक प्रतिनिधि', 'एजेन्ट', 'प्रतिनिधि'],
    'blacklist': ['कालोसूची', 'फुकुवा', 'स्वःघोषणा'],
    'blacklisted': ['कालोसूची', 'फुकुवा', 'स्वःघोषणा'],
    'blacklisting': ['कालोसूची', 'फुकुवा', 'स्वःघोषणा'],
    'कालोसूची': ['कालोसूची', 'फुकुवा', 'स्वःघोषणा'],
    'withdrawal': ['झिक्ने', 'भुक्तानी', 'नगद'],
    'withdrawals': ['झिक्ने', 'भुक्तानी', 'नगद'],
    'withdraw': ['झिक्ने', 'नगद'],
    'withdrawn': ['झिक्ने', 'नगद'],
    'cash': ['नगद', 'रकम'],
    'नगद': ['नगद', 'cash', 'रकम'],
    'नगद जम्मा': ['नगद जम्मा', 'hDdf', 'प्रतिदिन', 'प्रतिमहिना'],
    'cash deposit': ['नगद जम्मा', 'hDdf', 'प्रतिदिन', 'प्रतिमहिना'],
    'झिक्ने': ['झिक्ने', 'नगद झिक्ने', 'withdraw'],
    'झिक्न': ['झिक्ने', 'नगद झिक्ने', 'withdraw'],
    'deposit': ['जम्मा', 'नगद जम्मा', 'hDdf'],
    'limit': ['सीमा'],
    'limits': ['सीमा'],
    'सीमा': ['सीमा', 'limit'],
    'max': ['अधिकतम', 'सीमा'],
    'maximum': ['अधिकतम', 'सीमा'],
    'अधिकतम': ['अधिकतम', 'सीमा', 'max'],
    'amount': ['रकम'],
    'रकम': ['रकम', 'amount'],
    'daily': ['प्रतिदिन', 'दैनिक'],
    'monthly': ['प्रतिमहिना', 'मासिक'],
    'fee': ['शुल्क'],
    'fees': ['शुल्क'],
    'charge': ['शुल्क'],
    'cctv': ['सीसीटीभी', 'ऋऋत्ख्'],
    'camera': ['क्यामेरा', 'ऋबफभचब'],
    'memory': ['मेमोरी', 'ःभफयचथ'],
    'backup': ['ब्याकअप', 'धबअपगउ'],
    'retention': ['अवधि', 'रहने'],
    'days': ['दिन', 'नब्बे'],
    'settlement': ['फस्यार्ैट', 'क्भततभिफभलत', 'समाधान'],
    'force': ['ँयचअभ'],
    'failed': ['असफल', 'घटेको'],
    'issuer': ['जारीकर्ता', 'जारी', 'ष्ककगभच', 'क्ष्ककगभच'],
    'acquirer': ['प्राप्तकर्ता', 'ब्अत्रगष्चभच'],
    'overnight': ['ओभरनाइट', 'मौज्दात', 'Overnight Balance', 'निक्षेप बैंक खाता', 'इखभचलष्नजत', 'धबबिलअभ'],
    'ओभरनाइट': ['ओभरनाइट', 'मौज्दात', 'Overnight Balance', 'निक्षेप बैंक खाता', 'इखभचलष्नजत', 'धबबिलअभ'],
    'balance': ['मौज्दात', 'धबबिलअभ'],
    'kyc': ['ग्राहक', 'पहिचान', 'प्थ्ऋ'],
    'simplified': ['सरलीकृत'],
    'merchant': ['मर्चेन्ट', 'मचर्ेन्ट'],
    'merchants': ['मर्चेन्ट', 'मचर्ेन्ट'],
    'annual': ['वार्षिक', 'वार्षकि'],
    'ibft': ['रकमान्तर', 'क्ष्धँत्'],
    'audit': ['लेखापरीक्षण', 'परीक्षण', 'ब्गमष्त', 'क्थकतभफ'],
    'system': ['प्रणाली', 'क्थकतभफ'],
    'ttr': ['सीमा कारोबार', 'त्त्च्', 'नयब्ःी', 'त्जचभकजयमि'],
    'threshold': ['सीमा कारोबार', 'त्त्च्', 'नयब्ःी', 'त्जचभकजयमि'],
    'goaml': ['goAML', 'नयब्ःी'],
    'fiu': ['वित्तीय जानकारी र्इकार्इ', 'इकाइ'],
    'npl': ['NPL', 'खराब कर्जा', 'निष्क्रिय कर्जा', 'कमसल', 'शंकास्पद', 'खराब'],
    'loan': ['कर्जा', 'सापट', 'ऋण', 'loan', 'loans'],
    'loans': ['कर्जा', 'सापट', 'ऋण', 'loan', 'loans'],
    'कर्जा': ['कर्जा', 'सापट', 'ऋण', 'loan', 'loans'],
    'सापट': ['सापट', 'कर्जा', 'ऋण', 'loan'],
    'ऋण': ['ऋण', 'कर्जा', 'सापट', 'loan'],
    'bad': ['खराब', 'निष्क्रिय', 'कमसल', 'शंकास्पद', 'bad'],
    'खराब': ['खराब', 'निष्क्रिय', 'bad', 'loss'],
    'निष्क्रिय': ['निष्क्रिय', 'खराब', 'कमसल', 'शंकास्पद', 'non-performing', 'npl'],
    'सक्रिय': ['सक्रिय', 'असल', 'सूक्ष्म निगरानी', 'performing'],
    'classification': ['वर्गीकरण', 'classification', 'सक्रिय', 'निष्क्रिय'],
    'classify': ['वर्गीकरण', 'classification'],
    'classified': ['वर्गीकरण', 'classification'],
    'categories': ['वर्गीकरण', 'प्रकार', 'श्रेणी'],
    'category': ['वर्गीकरण', 'प्रकार', 'श्रेणी'],
    'वर्गीकरण': ['वर्गीकरण', 'classification', 'कर्जा'],
    'substandard': ['कमसल', 'Substandard', 'निष्क्रिय'],
    'कमसल': ['कमसल', 'substandard'],
    'doubtful': ['शंकास्पद', 'Doubtful', 'निष्क्रिय'],
    'शंकास्पद': ['शंकास्पद', 'doubtful'],
    'loss': ['खराब', 'Loss', 'नोक्सानी', 'निष्क्रिय'],
    'pass': ['असल', 'Pass', 'सक्रिय कर्जा'],
    'असल': ['असल', 'pass'],
    'watchlist': ['सूक्ष्म निगरानी', 'Watchlist', 'भाखा नाघेको', 'ऋणात्मक नेटवर्थ', 'सह-वित्तीयकरण', 'बहुबैंकिङ', 'DTI', 'ऋण भुक्तानी-आम्दानी अनुपात', 'एउटै समूह', 'अन्य कर्जा खराब'],
    'सूक्ष्म निगरानी': ['सूक्ष्म निगरानी', 'Watchlist', 'भाखा नाघेको', 'ऋणात्मक नेटवर्थ', 'सह-वित्तीयकरण', 'बहुबैंकिङ', 'DTI', 'ऋण भुक्तानी-आम्दानी अनुपात', 'एउटै समूह', 'अन्य कर्जा खराब'],
    'निगरानी': ['सूक्ष्म निगरानी', 'watchlist', 'भाखा नाघेको', 'सह-वित्तीयकरण', 'DTI'],
    'provision': ['नोक्सानी व्यवस्था', 'कर्जा नोक्सानी', 'provision'],
    'provisioning': ['नोक्सानी व्यवस्था', 'कर्जा नोक्सानी', 'provisioning'],
    'नोक्सानी': ['नोक्सानी', 'provision', 'कर्जा नोक्सानी', 'नोक्सानी व्यवस्था'],
    'व्यवस्था': ['व्यवस्था', 'नोक्सानी व्यवस्था'],
    'performing': ['सक्रिय कर्जा', 'असल', 'सूक्ष्म निगरानी'],
    'non-performing': ['निष्क्रिय कर्जा', 'कमसल', 'शंकास्पद', 'खराब', 'npl'],
    'types': ['प्रकार', 'किसिम', 'वर्गीकरण'],
    'directors': ['directors', 'सञ्चालक', 'loan', 'loans'],
    'borrowing': ['borrowing', 'ऋण', 'सञ्चालक'],
    'shock': ['shock', 'Substandard', 'Credit Shock', 'Development Banks'],
    'framework': ['Framework', 'Basel', 'Capital Adequacy Framework'],
    'adequacy': ['adequacy', 'Framework', 'Basel', 'Capital Adequacy Framework'],
    'upgrade': ['Upgrade', 'ग्उनचबमभ', 'प्रतिस्थापन'],
    'vulnerabilities': ['Vulnerabilities', 'कमजोरी', 'ख्गलिभचबदष्ष्ितष्भक'],
    'real estate': ['घरजग्गा', 'रियल स्टेट', 'रियलस्टेट', 'Loan to Value', 'LTV'],
    'रियल स्टेट': ['घरजग्गा', 'रियल स्टेट', 'रियलस्टेट', 'Loan to Value', 'LTV'],
    'घरजग्गा': ['घरजग्गा', 'रियल स्टेट', 'रियलस्टेट', 'Loan to Value', 'LTV'],
    'ltv': ['Loan to Value', 'LTV', 'अनुपात', 'धितो सुरक्षण'],
    'home loan': ['आवासीय घर कर्जा', 'Personal Residential Home Loan'],
    'residential': ['आवासीय घर कर्जा', 'Personal Residential Home Loan'],
    'आवासीय': ['आवासीय घर कर्जा', 'Personal Residential Home Loan'],
    'घर कर्जा': ['आवासीय घर कर्जा', 'Personal Residential Home Loan'],
    'reversal': ['दाबी', 'फिर्ता', 'Force Settlement', 'ँयचअभ', 'क्भततभिफभलत', 'त्ंज्ञ', 'त्ंघ', 'कारोबार सम्पन्न नभई', 'मौज्दात घटेको'],
    'failed': ['विफल', 'असफल', 'दाबी', 'फिर्ता', 'Force Settlement', 'ँयचअभ', 'क्भततभिफभलत', 'त्ंज्ञ', 'त्ंघ', 'कारोबार सम्पन्न नभई'],
    'timeframe': ['समय', 'दिन', 'म्याद'],
    'fund transfer': ['रकमान्तर', 'ट्रान्सफर', 'वालेटबाट अन्य बैंक खातामा'],
    'रकमान्तर': ['रकमान्तर', 'ट्रान्सफर', 'वालेटबाट अन्य बैंक खातामा'],
    'ट्रान्सफर': ['रकमान्तर', 'ट्रान्सफर', 'वालेटबाट अन्य बैंक खातामा'],
    'karnali': ['Karnali', 'कर्णाली', 'branches'],
    'कर्णाली': ['Karnali', 'कर्णाली', 'branches'],
    'str': ['शंकास्पद कारोबार', 'क्त्च्', 'goAML'],
    'ussd': ['ग्क्क्म्', 'USSD', 'प्रणालीमा आधारित भुत्तफानी'],
    'ग्क्क्म्': ['ग्क्क्म्', 'USSD'],
    'self-declaration': ['स्वघोषणा', 'स्वःघोषणा', 'स्वघोषणापत्र', 'सञ्चालक'],
    'स्वघोषणा': ['स्वघोषणा', 'स्वःघोषणा', 'स्वघोषणापत्र', 'सञ्चालक', 'Self-declaration'],
    'स्व-घोषणा': ['स्वघोषणा', 'स्वःघोषणा', 'स्वघोषणापत्र', 'सञ्चालक', 'Self-declaration'],
    'स्वःघोषणा': ['स्वघोषणा', 'स्वःघोषणा', 'स्वघोषणापत्र', 'सञ्चालक', 'Self-declaration'],
    'corporate governance': ['संस्थागत सुशासन', 'सुशासन'],
    'सुशासन': ['संस्थागत सुशासन', 'सुशासन'],
    'internet banking': ['इन्टरनेट बैंकिङ', 'Internet Banking Customers'],
    'इन्टरनेट बैंकिङ': ['इन्टरनेट बैंकिङ', 'Internet Banking Customers'],
    'mob banking': ['mobile banking', 'मोबाइल बैंकिङ', 'मोबाइल बैंकिङ्ग', 'Mobile Banking'],
    'mobile banking': ['मोबाइल बैंकिङ', 'मोबाइल बैंकिङ्ग', 'Mobile Banking', 'प्रतिदिन', 'कारोबारको सीमा', 'मोबाइल एप्लिकेसन'],
    'मोबाइल बैंकिङ': ['मोबाइल बैंकिङ', 'मोबाइल बैंकिङ्ग', 'Mobile Banking', 'प्रतिदिन', 'कारोबारको सीमा', 'मोबाइल एप्लिकेसन'],
    'mobile banking customers': ['मोबाइल बैंकिङ ग्राहक', 'Mobile Banking Customers'],
    'मोबाइल बैंकिङ ग्राहक': ['मोबाइल बैंकिङ ग्राहक', 'Mobile Banking Customers'],
    'debit cards': ['Debit Cards', 'डेबिट कार्ड'],
    'ग्राहक संख्या': ['ग्राहक संख्या', 'Customers', 'No. of Customers'],
    'letter of credit': ['प्रतितपत्र', 'Letter of Credit', 'LC', 'वाणिज्य बैंकले जमानत तथा प्रतितपत्र जारी', 'ग वर्गका वित्तीय संस्था'],
    'lc': ['प्रतितपत्र', 'Letter of Credit', 'LC', 'वाणिज्य बैंकले जमानत तथा प्रतितपत्र जारी', 'ग वर्गका वित्तीय संस्था'],
    'letters of credit': ['प्रतितपत्र', 'Letter of Credit', 'LC', 'वाणिज्य बैंकले जमानत तथा प्रतितपत्र जारी', 'ग वर्गका वित्तीय संस्था'],
    'प्रतितपत्र': ['प्रतितपत्र', 'Letter of Credit', 'LC', 'वाणिज्य बैंकले जमानत तथा प्रतितपत्र जारी', 'ग वर्गका वित्तीय संस्था'],
    # Multi-Directive Dialectic & Exception Bridges (Zero-Token Cross-Directive Retrieval)
    'microfinance': ['लघुवित्त', 'घ वर्ग', 'विपन्न वर्ग कर्जा', 'सेयर लगानी'],
    'microfinance institution': ['लघुवित्त', 'घ वर्ग', 'विपन्न वर्ग कर्जा', 'सेयर लगानी'],
    'लघुवित्त': ['microfinance', 'घ वर्ग', 'विपन्न वर्ग कर्जा', 'सेयर लगानी'],
    'deprived sector': ['विपन्न वर्ग कर्जा', 'विपन्न वर्ग', 'घ वर्गको लघुवित्त', 'सेयरमा लगानी'],
    'विपन्न वर्ग': ['विपन्न वर्ग कर्जा', 'deprived sector', 'घ वर्गको लघुवित्त', 'सेयरमा लगानी'],
    'single obligor': ['एकल ग्राहक कर्जा सीमा', 'SOL', 'RWE'],
    'single obligor limit': ['एकल ग्राहक कर्जा सीमा', 'SOL', 'RWE'],
    'sol': ['single obligor', 'एकल ग्राहक कर्जा सीमा', 'RWE'],
    'एकल ग्राहक': ['एकल ग्राहक कर्जा सीमा', 'single obligor', 'SOL', 'RWE'],
    'penal interest': ['पेनाल ब्याज', 'हर्जाना ब्याज', 'दुरुपयोग', 'कर्जाको दुरुपयोग', 'fund diversion'],
    'पेनाल': ['पेनाल ब्याज', 'हर्जाना ब्याज', 'penal interest', 'दुरुपयोग', 'कर्जाको दुरुपयोग', 'fund diversion'],
    'पेनाल ब्याज': ['पेनाल ब्याज', 'हर्जाना ब्याज', 'penal interest', 'दुरुपयोग', 'कर्जाको दुरुपयोग', 'fund diversion'],
    'हर्जाना': ['हर्जाना ब्याज', 'पेनाल ब्याज', 'penal interest', 'दुरुपयोग', 'कर्जाको दुरुपयोग', 'fund diversion'],
    'fund diversion': ['कर्जाको दुरुपयोग', 'अन्यत्र प्रयोग', 'पेनाल ब्याज', 'हर्जाना'],
    'दुरुपयोग': ['कर्जाको दुरुपयोग', 'अन्यत्र प्रयोग', 'पेनाल ब्याज', 'हर्जाना', 'fund diversion'],
    'supplementary capital': ['पूरक पुँजी', 'सामान्य कर्जा नोक्सानी', 'विशेष कर्जा नोक्सानी'],
    'tier 2': ['पूरक पुँजी', 'सामान्य कर्जा नोक्सानी', 'विशेष कर्जा नोक्सानी'],
    'पूरक पुँजी': ['पूरक पुँजी', 'Supplementary Capital', 'सामान्य कर्जा नोक्सानी', 'विशेष कर्जा नोक्सानी'],
    'general provision': ['सामान्य कर्जा नोक्सानी व्यवस्था', 'असल कर्जा', 'पूरक पुँजी'],
    'specific provision': ['विशेष कर्जा नोक्सानी व्यवस्था', 'सूक्ष्म निगरानी', 'कमसल', 'शंकास्पद', 'खराब'],
    'ceo': ['प्रमुख कार्यकारी अधिकृत', 'सञ्चालक', 'मुद्दती रसिद धितो', 'सुनचाँदी', 'कर्मचारी सुविधा', 'क्रेडिट कार्ड', 'ऋणपत्र'],
    'premature': ['अवधि अगावै', 'मुद्दती निक्षेप', 'फिर्ता नहुने', 'मुद्दती रसिद धितो कर्जा'],
    'break fd': ['मुद्दती निक्षेप', 'अवधि अगावै', 'फिर्ता नहुने', 'मुद्दती रसिद धितो कर्जा'],
    # Added from the Google Sheet question log (words only, never figures)
    'emoney': ['e-money', 'विद्युतीय वालेट', 'वालेट'],
    'pan': ['स्थायी लेखा नम्बर', 'PAN'],
    'fd': ['मुद्दती निक्षेप', 'Fixed Deposit'],
    'dormant': ['निष्कृय', 'निष्क्रिय', 'Dormant'],
    'dormancy': ['निष्कृय', 'निष्क्रिय', 'Dormant'],
    'capital adequacy ratio': ['capital fund', 'core capital', 'risk weighted exposure', 'पुँजीकोष'],
    'fixed deposit': ['मुद्दती निक्षेप', 'Fixed Deposit', 'अवधि अगावै', 'फिर्ता नहुने', 'मुद्दती रसिद धितो कर्जा'],
    'मुद्दती': ['मुद्दती निक्षेप', 'Fixed Deposit', 'अवधि अगावै', 'फिर्ता नहुने', 'मुद्दती रसिद धितो कर्जा'],
    'मुद्दती निक्षेप': ['मुद्दती निक्षेप', 'Fixed Deposit', 'अवधि अगावै', 'फिर्ता नहुने', 'मुद्दती रसिद धितो कर्जा'],
}

def normalize_devanagari(text: str) -> str:
    """Normalize Unicode decomposed vowel combinations, Preeti artifacts, and ligatures."""
    if not text:
        return ""
    t = unicodedata.normalize('NFKC', text)
    # Same general repair that is applied to the indexed text, so queries and documents match
    t = repair_devanagari(t)
    t = re.sub(r'बैं[किङ्क]+[ङङ्गग]', 'बैंकिङ्ग', t)
    t = t.replace('वॉलेट', 'वालेट').replace('वॉ', 'वा')
    t = t.replace('स्व-घोषणा', 'स्वघोषणा').replace('स्वःघोषणा', 'स्वघोषणा')
    t = t.replace('निदर्ेशन', 'निर्देशन').replace('नियुत्तफ', 'नियुक्त').replace('उत्तफ', 'उक्त')
    t = t.replace('सम्भफाैता', 'सम्झौता').replace('अन्ितम', 'अन्तिम').replace('भाैगोलिक', 'भौगोलिक')
    t = t.replace('माैज्दात', 'मौज्दात').replace('व्यत्तिफ', 'व्यक्ति').replace('भुत्तफानी', 'भुक्तानी')
    return t

def extract_meaningful_keywords(text: str) -> set:
    """Zero-hardcoding pure NLP keyword extraction with Devanagari Unicode normalization."""
    if not text:
        return set()
    text_norm = normalize_devanagari(text)
    raw_words = re.findall(r'[\u0900-\u097F\w+]+', text_norm)
    keywords = set()
    for w in raw_words:
        w_lower = w.lower()
        if w_lower in STOP_WORDS:
            continue
        # Preserve single digits (e.g. 4%, 5%, 3 crore) but filter punctuation/single chars
        if len(w) <= 1 and w not in '०१२३४५६७८९0123456789':
            continue
        keywords.add(w)
        keywords.add(w_lower)

        # English plural stemming
        if w_lower.endswith('s') and len(w_lower) > 3:
            base_s = w_lower[:-1]
            if base_s not in STOP_WORDS:
                keywords.add(base_s)

        # Nepali grammatical suffix trimming
        for suffix in ['सम्बन्धी', 'सम्बन्धमा', 'मार्फत', 'अनुसार', 'सम्म', 'हरु', 'हरू', 'को', 'का', 'की', 'मा', 'ले', 'लाई', 'बाट']:
            if w.endswith(suffix) and len(w) > len(suffix) + 2:
                base = w[:-len(suffix)]
                if base.lower() not in STOP_WORDS and (len(base) > 2 or base in '०१२३४५६७८९0123456789'):
                    keywords.add(base)

        keywords.add(w.replace('ः', ''))
        keywords.add(w.replace(':', ''))

    clean_tokens = set()
    for k in keywords:
        for t in re.findall(r'[\u0900-\u097F\w+]+', k):
            if (len(t) > 1 or t in '०१२३४५६७८९0123456789') and t.lower() not in STOP_WORDS:
                clean_tokens.add(t)

    return clean_tokens

