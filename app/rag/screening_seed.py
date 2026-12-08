"""The screening rules and lender lists as first seeded (LENDER_RULES_PROMPT.md section 2, LENDER_RULES_AUDIT.md
sections 4 and 10). Seeded once as DRAFTS (app/services/screening.py `seed`); an admin approves each one. After that
the database is the source of truth: an admin's edit is never overwritten by this file.

Sources (the user's 9paisa documents, 2026-12-05 to 2026-12-08):
    make rule.docx                               rule 1's nine lenders; PL app-loan BT, card BT, OD, CIBIL-issue lists; age
    9paisa_CIBIL_KPI_Developer_Requirements      the score bands and the CIBIL Call triggers
    9paisa_HL_LAP_CIBIL_Call_Master_List         the 21 CIBIL Call lenders, their floors and notes
    Home_Loan_OD_Banks-1                         the HL OD banks, products and conditions
    9paisa_Code_Verified_Prime_Lenders           the prime lists per loan type
    9paisa_Affordable_Lenders                    the affordable lists per loan type
    9Paisa_Simple_Lender_List                    property types per lender and product (screening_property_seed.json)
Every list is a screening list (verification SCREENING_LIST or NEEDS_CONFIRMATION), never a policy approval."""
import json
from pathlib import Path

SCREENING_LIST, POLICY_VERIFIED, NEEDS_CONFIRMATION = "SCREENING_LIST", "POLICY_VERIFIED", "NEEDS_CONFIRMATION"
VERIFIED_ON = "2026-12-08"
HL, LAP, PL, BL, PROF, WC, LRD, CAR, EDU, CF = ("Home Loan", "LAP", "Personal Loan", "Business Loan", "Professional Loan",
                                                 "Working Capital", "LRD", "Car Loan", "Education Loan",
                                                 "Construction Finance")
MAKE_RULE, KPI, CALL_MASTER = "make rule.docx", "9paisa_CIBIL_KPI_Developer_Requirements.docx", \
    "9paisa_HL_LAP_CIBIL_Call_Master_List.docx"
HL_OD_DOC, PRIME_DOC, AFFORD_DOC = "Home_Loan_OD_Banks-1.docx", "9paisa_Code_Verified_Prime_Lenders.docx", \
    "9paisa_Affordable_Lenders.docx"
PROPERTY_DOC = "9Paisa_Simple_Lender_List.docx"


def _c(field, op, value=None):
    return {"field": field, "op": op, "value": value}


CLEAN = [_c("has_dpd", "==", False), _c("active_overdue", "==", False), _c("settled_or_written_off", "==", False)]
ADVERSE = [_c("has_dpd", "==", True), _c("emi_bounce", "==", True), _c("settled_or_written_off", "==", True),
           _c("active_overdue", "==", True), _c("adverse_remarks", "==", True)]

# The score bands (KPI requirements section 3). NTC (-1 / 0) is never a low score: it gets its own line.
BANDS = [{"min": 750, "max": 900, "action": "Normal matching"},
         {"min": 700, "max": 749, "action": "Standard matching"},
         {"min": 650, "max": 699, "action": "CIBIL Call module"},
         {"min": 600, "max": 649, "action": "Flexible-credit screening"},
         {"min": 550, "max": 599, "action": "Restricted screening"},
         {"min": 1, "max": 549, "action": "Manual credit assessment"}]
NTC_ACTION = "Separate NTC (new to credit) assessment"


def _rows(*names, **common):
    return [{"lender": n, **common} for n in names]


def _set(key, name, loan_types, rows, source, verification=SCREENING_LIST, when=None, note=""):
    return {"key": key, "body": {"type": "lenders", "name": name, "loan_types": loan_types, "when": when,
                                 "rows": rows, "note": note},
            "source": source, "verification": verification}


# ---------------------------------------------------------------------------------------------- lender lists
_BT = _c("hl_purpose", "==", "Balance Transfer")
STAR = "The source marks this loan type as using a broader product code, or needing confirmation of the purpose."
SETS = [
    _set("PRIME_9", "Prime screening list (CIBIL 750+, clean)", [],
         _rows("HDFC Bank", "ICICI Bank", "Kotak Mahindra Bank", "Axis Bank", "IndusInd Bank", "Deutsche Bank",
               "DBS Bank", "Bandhan Bank", "Bajaj Finserv"), MAKE_RULE,
         note="The user's own list: subject to product and lender-code availability."),
    # Prime lists per loan type (Code Book-5 shortlist)
    _set("PRIME_HL", "Prime lenders: Home Loan (incl. BT + top-up)", [HL],
         _rows("State Bank of India", "Bank of Maharashtra", "Bank of India", "Canara Bank", "Punjab National Bank",
               "Union Bank of India", "HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "HSBC",
               "Federal Bank", kind="Bank")
         + _rows("Bajaj Housing Finance", "LIC Housing Finance", "PNB Housing Finance", "Tata Housing Finance",
                 "L&T Finance", "Jio Finance", "ICICI Home Finance", "Aditya Birla Housing Finance", kind="NBFC / HFC"),
         PRIME_DOC),
    _set("PRIME_LAP", "Prime lenders: LAP (incl. LAP BT)", [LAP],
         _rows("HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "DBS Bank", "HSBC", "IDFC First Bank",
               "Standard Chartered", "Federal Bank", "IndusInd Bank", kind="Bank")
         + _rows("Bajaj Housing Finance", "Bajaj Finserv", "Aditya Birla Capital", "Tata Capital",
                 "Godrej Housing Finance", "L&T Finance", "Kotak Mahindra Prime", "HDB Financial Services",
                 "Axis Finance", kind="NBFC / HFC"), PRIME_DOC),
    _set("PRIME_PL", "Prime lenders: Personal Loan", [PL],
         _rows("HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "IDFC First Bank", "IndusInd Bank",
               "Yes Bank", "Standard Chartered", kind="Bank")
         + _rows("Tata Capital", "Aditya Birla Capital", "Bajaj Finserv", "Poonawalla Fincorp", "L&T Finance",
                 "Axis Finance", kind="NBFC"), PRIME_DOC),
    _set("PRIME_BL", "Prime lenders: Business Loan (unsecured)", [BL],
         _rows("HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "IDFC First Bank", "IndusInd Bank",
               "Deutsche Bank", "Standard Chartered", "Yes Bank", kind="Bank")
         + _rows("Tata Capital", "Aditya Birla Capital", "Bajaj Finserv", "Poonawalla Fincorp", "L&T Finance",
                 "Axis Finance", kind="NBFC"), PRIME_DOC),
    _set("PRIME_PROF", "Prime lenders: Professional Loan", [PROF],
         _rows("HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "IndusInd Bank", kind="Bank")
         + _rows("Aditya Birla Capital", "Tata Capital", "Bajaj Finserv", "L&T Finance", kind="NBFC"), PRIME_DOC,
         NEEDS_CONFIRMATION, note=STAR),
    _set("PRIME_WC", "Prime lenders: Working Capital (CC / OD)", [WC],
         _rows("ICICI Bank", "Axis Bank", "Kotak Mahindra Bank", "Bank of Maharashtra", "IndusInd Bank",
               "Deutsche Bank", "Saraswat Bank", "AU Small Finance Bank", "Utkarsh Small Finance Bank", kind="Bank"),
         PRIME_DOC, NEEDS_CONFIRMATION, note=STAR + " No dedicated NBFC working-capital code verified."),
    _set("PRIME_LRD", "Prime lenders: Lease Rental Discounting", [LRD],
         _rows("Kotak Mahindra Bank", "ICICI Bank", kind="Bank")
         + _rows("Bajaj Housing Finance", "Aditya Birla Capital", "Godrej Housing Finance", "Kotak Mahindra Prime",
                 "L&T Finance", kind="NBFC / HFC"), PRIME_DOC, NEEDS_CONFIRMATION, note=STAR),
    _set("PRIME_CAR", "Prime lenders: Car Loan (new / used)", [CAR],
         _rows("Axis Bank", "IDFC First Bank", "Yes Bank", "Saraswat Bank", kind="Bank")
         + _rows("Kotak Mahindra Prime", "Bajaj Finserv", "HDB Financial Services", kind="NBFC"), PRIME_DOC,
         NEEDS_CONFIRMATION, note=STAR),
    _set("PRIME_EDU", "Prime lenders: Education Loan", [EDU],
         _rows("ICICI Bank", "IDFC First Bank", "Yes Bank", "Saraswat Bank", "DCB Bank", kind="Bank")
         + _rows("HDFC Credila", "Avanse", "Auxilo", "Tata Capital", "InCred", kind="NBFC"), PRIME_DOC,
         NEEDS_CONFIRMATION, note=STAR),
    _set("PRIME_CF", "Prime lenders: Builder / Construction Finance", [CF],
         _rows("HDB Financial Services", kind="NBFC", note="LAP code; separate builder product confirmation needed"),
         PRIME_DOC, NEEDS_CONFIRMATION, note=STAR),
    # Affordable lists per loan type (affordable / non-prime / flexible credit)
    _set("AFFORD_HL", "Affordable lenders: Home Loan", [HL],
         _rows("Axis Bank", program="ASHA", kind="Bank") + _rows("Kotak Mahindra Bank", program="Bharat Mortgages",
                                                                 kind="Bank")
         + _rows("IndusInd Bank", program="Affordable", kind="Bank")
         + _rows("Equitas Small Finance Bank", "AU Small Finance Bank", "Jana Small Finance Bank",
                 "Ujjivan Small Finance Bank", "Utkarsh Small Finance Bank", "Suryoday Small Finance Bank",
                 "ESAF Small Finance Bank", kind="Bank")
         + _rows("Aadhar Housing Finance", "Aavas Financiers", "Vastu Housing Finance", "Piramal Finance",
                 "Grihum Housing Finance", "Cholamandalam (Chola)", "Muthoot Housing Finance", "TruHome Finance",
                 "Shubham Housing Finance", "Capri Global Housing Finance", "Motilal Oswal Home Finance",
                 "Easy Home Finance", "Nido Home Finance", "KIFS Housing Finance", "MAS Rural Housing Finance",
                 "Mahindra Rural Housing Finance", "ICICI Home Finance", "Repco Home Finance", "Niwas Housing Finance",
                 "Home First Finance", "Hinduja Housing Finance", "Umeed Housing Finance", "Wonder Home Finance",
                 "Creditworld", "Sammaan Capital", "JM Financial Home Loans", kind="NBFC / HFC"),
         AFFORD_DOC, note="Credit deviations, income clubbing, property eligibility and code availability need "
                          "confirmation."),
    _set("AFFORD_HL_BT", "Affordable lenders: Home Loan BT + top-up", [HL],
         _rows("Equitas Small Finance Bank", "Jana Small Finance Bank", kind="Bank")
         + _rows("Axis Bank", program="ASHA", kind="Bank") + _rows("Kotak Mahindra Bank", program="Bharat Mortgages",
                                                                   kind="Bank")
         + _rows("Utkarsh Small Finance Bank", kind="Bank")
         + _rows("Piramal Finance", "Repco Home Finance", "Aavas Financiers", "Aadhar Housing Finance",
                 "ICICI Home Finance", "Cholamandalam (Chola)", "Sammaan Capital", "Grihum Housing Finance",
                 "TruHome Finance", kind="NBFC / HFC"), AFFORD_DOC, when=_BT),
    _set("AFFORD_LAP", "Affordable lenders: LAP", [LAP],
         _rows("Axis Bank", program="ASHA", kind="Bank") + _rows("Kotak Mahindra Bank", program="Bharat Mortgages",
                                                                 kind="Bank")
         + _rows("Equitas Small Finance Bank", "AU Small Finance Bank", "Jana Small Finance Bank",
                 "Ujjivan Small Finance Bank", "Utkarsh Small Finance Bank", "Suryoday Small Finance Bank",
                 "ESAF Small Finance Bank", kind="Bank")
         + _rows("Yes Bank", program="Micro LAP", kind="Bank") + _rows("IDFC First Bank", program="Suvidha", kind="Bank")
         + _rows("Piramal Finance", "Cholamandalam (Chola)", kind="NBFC / HFC")
         + _rows("Godrej Capital", program="BLAP", kind="NBFC / HFC")
         + _rows("Bajaj Finserv", program="Affordable LAP", kind="NBFC / HFC")
         + _rows("Hero FinCorp", "Protium", "Credit Saison", "Arka Fincap", "MAS Financial Services", "Ratnaafin",
                 "Kogta Financial", "Aavas Financiers", "Aadhar Housing Finance", "Grihum Housing Finance",
                 "Vastu Housing Finance", "TruHome Finance", "Muthoot Housing Finance", "Nido Home Finance",
                 "Sammaan Capital", "KIFS Housing Finance", "Creditworld", "Kissht Finance", "Veritas Finance",
                 "Tyger Capital", kind="NBFC / HFC"), AFFORD_DOC),
    _set("AFFORD_WC", "Affordable lenders: Working Capital (CC / OD / DLOD)", [WC],
         _rows("AU Small Finance Bank", "Ujjivan Small Finance Bank", "Utkarsh Small Finance Bank", "Bandhan Bank",
               kind="Bank") + _rows("United Capital", kind="NBFC"), AFFORD_DOC),
    _set("AFFORD_BL", "Affordable lenders: Business Loan (unsecured)", [BL],
         _rows("AU Small Finance Bank", "Equitas Small Finance Bank", "Bandhan Bank", "Utkarsh Small Finance Bank",
               kind="Bank")
         + _rows("Lendingkart", "Protium", "FlexiLoans", "NeoGrowth", "Indifi", "FT Cash", "UGRO Capital",
                 "MAS Financial Services", "Ambit Finvest", "Credit Saison", "Hero FinCorp", "Clix Capital",
                 "Shriram Finance", "Niyogin", "Ratnaafin", "Veritas Finance", "ZipLoan", "M Capital", "Fusion Finance",
                 kind="NBFC"), AFFORD_DOC),
    _set("AFFORD_PL", "Affordable lenders: Personal Loan", [PL],
         _rows("Bandhan Bank", "Equitas Small Finance Bank", kind="Bank")
         + _rows("Finnable", "InCred", "Hero FinCorp", "SMFG India Credit", "Piramal Finance", "MAS Financial Services",
                 "Shriram Finance", "CASHe", kind="NBFC"), AFFORD_DOC),
    _set("AFFORD_PROF", "Affordable lenders: Professional Loan", [PROF],
         _rows("AU Small Finance Bank", "Equitas Small Finance Bank", kind="Bank")
         + _rows("UGRO Capital", "MAS Financial Services", "Protium", "Clix Capital", "Hero FinCorp", kind="NBFC"),
         AFFORD_DOC),
    _set("AFFORD_LRD", "Affordable lenders: Lease Rental Discounting", [LRD],
         _rows("Ujjivan Small Finance Bank", "Utkarsh Small Finance Bank", "Equitas Small Finance Bank", kind="Bank")
         + _rows("Godrej Capital", program="BLAP", kind="NBFC")
         + _rows("Hero FinCorp", "Piramal Finance", "Protium", "Sammaan Capital", "Ratnaafin", "Arka Fincap",
                 kind="NBFC"), AFFORD_DOC),
    _set("AFFORD_CAR", "Affordable lenders: used car only", [CAR],
         _rows("IDFC First Bank", kind="Bank")
         + _rows("CarDekho / Rupyy", kind="NBFC")
         + _rows("HDB Financial Services", kind="NBFC", note="Used-car-specific confirmation required"),
         AFFORD_DOC, note="No dedicated affordable new-car code verified: these are for used cars."),
    _set("AFFORD_EDU", "Affordable lenders: Education Loan", [EDU],
         _rows("Avanse", "Auxilo", "InCred", "Clix Capital", "Kuhoo Finance", "Varthana Finance", kind="NBFC"),
         AFFORD_DOC),
    _set("AFFORD_CF", "Affordable lenders: Builder / Construction Finance", [CF],
         _rows("HDB Financial Services", "Piramal Finance", "Sammaan Capital", kind="NBFC"), AFFORD_DOC,
         NEEDS_CONFIRMATION, note="Property-loan code mapping requires confirmation."),
    # The 21 CIBIL Call lenders (HL & LAP). tier A: documented or user-confirmed; B: for discussion only;
    # C: score-based (adverse-credit exceptions not established). deviation: when "Credit deviation confirmation
    # required" is shown (always, or only when the customer has adverse history).
    _set("CIBIL_CALL_HL_LAP", "CIBIL Call lenders (HL & LAP)", [HL, LAP], [
        {"lender": "Equitas Small Finance Bank", "tier": "A", "products": [HL, LAP], "deviation": "always",
         "note": "Case-to-case CIBIL call"},
        {"lender": "Ramkrishna Pure Finance", "tier": "A", "products": [HL, LAP], "deviation": "always",
         "note": "User-confirmed CIBIL call"},
        {"lender": "Arka Fincap", "tier": "A", "products": [HL, LAP], "deviation": "always",
         "note": "User-confirmed CIBIL call"},
        {"lender": "KIFS Housing Finance", "tier": "A", "products": [HL, LAP], "min_cibil": 650, "deviation": "always",
         "note": "User-confirmed CIBIL call"},
        {"lender": "Nido Home Finance", "tier": "A", "products": [HL, LAP], "min_cibil": 650, "deviation": "always",
         "note": "Overdue and settled / write-off cases subject to justification (supplied flyer)"},
        {"lender": "Motilal Oswal Home Finance", "tier": "A", "products": [HL, LAP], "deviation": "always",
         "note": "User-confirmed CIBIL call"},
        {"lender": "TruHome Finance", "tier": "A", "products": [HL, LAP], "min_cibil": 630, "deviation": "always",
         "note": "Past CIBIL issues; old write-off cases under LAP"},
        {"lender": "Godrej Housing Finance", "program": "Affordable", "tier": "A", "products": [HL, LAP],
         "deviation": "always", "note": "CIBIL call subject to justification"},
        {"lender": "HDB Financial Services", "program": "Prime LAP", "tier": "A", "products": [LAP],
         "deviation": "always", "note": "Historical CIBIL issues with the latest 12 months clear"},
        {"lender": "Anand Rathi Global Finance", "tier": "B", "products": [LAP], "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "SRG Housing Finance", "tier": "B", "products": [HL, LAP], "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "Fedbank Financial Services", "tier": "B", "products": [LAP], "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "InCred", "tier": "B", "products": [LAP], "deviation": "always", "note": "For credit discussion only"},
        {"lender": "Kissht Finance", "tier": "B", "products": [LAP], "min_cibil": 650, "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "Kogta Financial", "tier": "B", "products": [LAP], "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "MAS Financial Services", "tier": "B", "products": [LAP], "deviation": "always",
         "note": "For credit discussion only"},
        {"lender": "MAS Rural Housing Finance", "tier": "B", "products": [HL, LAP], "min_cibil": 650,
         "deviation": "always", "note": "650+ with justification"},
        {"lender": "Muthoot Housing Finance", "tier": "B", "products": [HL, LAP], "min_cibil": 550,
         "deviation": "always", "note": "For credit discussion only"},
        {"lender": "Sundaram Home Finance", "tier": "C", "products": [HL, LAP], "min_cibil": 600,
         "profiles": ["Salaried"], "deviation": "if_adverse", "note": "600+ for salaried profiles"},
        {"lender": "Mahindra Rural Housing Finance", "tier": "C", "products": [HL, LAP], "min_cibil": 700,
         "deviation": "if_adverse", "note": "Mahindra Home Finance: 700+, or case-to-case below"},
        {"lender": "Utkarsh Small Finance Bank", "tier": "C", "products": [HL, LAP], "min_cibil": 650,
         "deviation": "if_adverse", "note": "650+"},
    ], CALL_MASTER, note="Screening options, not approvals: acceptance of settlement, write-off, active overdue and "
                         "other adverse records depends on each lender's credit policy and deviation approval."),
    # Personal Loan special requirements (make rule.docx)
    _set("PL_APP_BT", "Personal Loan: app loan balance transfer", [PL],
         _rows("Tata Capital", "Poonawalla Fincorp", "Cholamandalam (Chola)", "SMFG India Credit", "IDFC First Bank",
               "L&T Finance"), MAKE_RULE),
    _set("PL_CC_BT", "Personal Loan: credit card balance transfer", [PL],
         _rows("IDFC First Bank", "Poonawalla Fincorp", "Cholamandalam (Chola)", "Tata Capital", "Piramal Finance",
               "SMFG India Credit", "ICICI Bank", "Utkarsh Small Finance Bank"), MAKE_RULE),
    _set("PL_OD", "Personal Loan in OD format", [PL],
         _rows("Bajaj Finserv", "Poonawalla Fincorp", "Cholamandalam (Chola)", "Piramal Finance", "Tata Capital",
               "Kotak Mahindra Bank"), MAKE_RULE),
    _set("PL_CIBIL_ISSUE", "Personal Loan with a CIBIL issue or DPD", [PL], [
        {"lender": "Utkarsh Small Finance Bank", "min_cibil": 650, "note": "650 and above"},
        {"lender": "SMFG India Credit", "note": "Minimum score not in the source"},
        {"lender": "Piramal Finance", "min_cibil": 680, "note": "680+"},
    ], MAKE_RULE),
    # Home Loan overdraft
    _set("HL_OD", "Home Loan overdraft (OD)", [HL], [
        {"lender": "State Bank of India", "program": "MaxGain / MaxGain Hybrid", "note": "OD / term loan + OD"},
        {"lender": "Bank of Baroda", "program": "Baroda Max Savings", "condition": "Ready properties only",
         "note": "Dropline OD; Rs 30 lakh onwards, up to 30 years"},
        {"lender": "Axis Bank", "program": "Super Saver Home Loan", "condition": "Profile-based eligibility",
         "note": "OD; daily interest calculation"},
        {"lender": "Punjab National Bank", "program": "PNB Max-Saver", "condition": "Monthly reducing drawing power",
         "note": "Dropline OD; Rs 10 lakh onwards"},
        {"lender": "HSBC", "program": "Smart Home DLOD", "condition": "Salaried and self-employed",
         "note": "Dropline OD; up to Rs 45 crore, 25 years"},
        {"lender": "Union Bank of India", "program": "Union Smart Save", "note": "OD-like savings facility"},
        {"lender": "Kotak Mahindra Bank", "program": "Smart Home Loan", "note": "Term loan + OD"},
        {"lender": "ICICI Bank", "program": "Home Overdraft",
         "condition": "Mortgage / top-up OD: not necessarily a purchase home loan OD", "confirm": True},
        {"lender": "Standard Chartered", "program": "Home Saver", "condition": "Availability requires confirmation",
         "confirm": True},
        {"lender": "HDFC Bank", "program": "Home Saver", "condition": "Availability requires confirmation",
         "confirm": True},
        {"lender": "Central Bank of India", "program": "Cent Home Double Plus",
         "condition": "Historical product: availability requires confirmation", "confirm": True},
    ], HL_OD_DOC, note="Current availability, eligibility, DSA codes and payouts require confirmation."),
]


def property_set() -> dict:
    """Property types per lender and product (9Paisa_Simple_Lender_List): screening data, never a confirmed match."""
    data = json.loads((Path(__file__).with_name("screening_property_seed.json")).read_text(encoding="utf-8"))
    return {"key": "PROPERTY_TYPES", "body": {"type": "property", "name": "Property types per lender and product",
                                              "loan_types": [HL, LAP, WC], "when": None, "rows": data["rows"],
                                              "note": data["note"]},
            "source": PROPERTY_DOC, "verification": NEEDS_CONFIRMATION}


# ---------------------------------------------------------------------------------------------- rules
def _rule(key, name, loan_types, priority, conditions, actions, source):
    return {"key": key, "body": {"name": name, "loan_types": loan_types, "priority": priority,
                                 "conditions": conditions, "actions": actions},
            "source": source, "verification": SCREENING_LIST}


PRIME_SETS = ["PRIME_HL", "PRIME_LAP", "PRIME_PL", "PRIME_BL", "PRIME_PROF", "PRIME_WC", "PRIME_LRD", "PRIME_CAR",
              "PRIME_EDU", "PRIME_CF"]
AFFORD_SETS = ["AFFORD_HL", "AFFORD_HL_BT", "AFFORD_LAP", "AFFORD_WC", "AFFORD_BL", "AFFORD_PL", "AFFORD_PROF",
               "AFFORD_LRD", "AFFORD_CAR", "AFFORD_EDU", "AFFORD_CF"]
RULES = [
    _rule("CIBIL_750_CLEAN", "CIBIL 750+ with a clean history: prime screening list", [], 100,
          {"all": [_c("cibil_score", ">=", 750), *CLEAN, _c("emi_bounce", "==", False)]},
          {"category": "PRIME", "sets": ["PRIME_9"]}, MAKE_RULE),
    _rule("PRIME_BY_LOAN_TYPE", "CIBIL 750+ with a clean history: prime lenders for the loan type", [], 95,
          {"all": [_c("cibil_score", ">=", 750), *CLEAN]},
          {"category": "PRIME", "sets": PRIME_SETS}, PRIME_DOC),
    _rule("CIBIL_700_749_CLEAN", "CIBIL 700-749 with a clean history: standard matching", [], 90,
          {"all": [_c("cibil_score", "between", [700, 749]), *CLEAN]},
          {"category": "STANDARD", "standard_matching": True}, KPI),
    _rule("CIBIL_BELOW_700", "CIBIL below 700: CIBIL Call module", [], 80,
          {"all": [_c("cibil_score", "<", 700)]},
          {"category": "CIBIL_CALL", "cibil_call": True, "sets": ["CIBIL_CALL_HL_LAP"], "bands": BANDS,
           "ntc_action": NTC_ACTION}, KPI),
    _rule("ADVERSE_CREDIT", "DPD or adverse credit history: CIBIL Call module at any score", [], 85,
          {"any": ADVERSE},
          {"category": "CIBIL_CALL", "cibil_call": True, "sets": ["CIBIL_CALL_HL_LAP"]}, KPI),
    _rule("AFFORDABLE", "CIBIL below 750: affordable lender search", [], 70,
          {"all": [_c("cibil_score", "<", 750)]},
          {"category": "AFFORDABLE", "sets": AFFORD_SETS,
           "note": "A lender-search route, not underwriting: a score below 750 alone does not make a lender eligible."},
          AFFORD_DOC),
    _rule("PL_APP_LOAN_BT", "Personal Loan: app loan balance transfer", [PL], 60,
          {"all": [_c("pl_app_bt", "==", True)]}, {"category": "SPECIAL", "sets": ["PL_APP_BT"]}, MAKE_RULE),
    _rule("PL_CC_BT", "Personal Loan: credit card balance transfer", [PL], 60,
          {"all": [_c("pl_cc_bt", "==", True)]}, {"category": "SPECIAL", "sets": ["PL_CC_BT"]}, MAKE_RULE),
    _rule("PL_OD", "Personal Loan in OD format", [PL], 60,
          {"all": [_c("pl_od", "==", True)]}, {"category": "SPECIAL", "sets": ["PL_OD"]}, MAKE_RULE),
    _rule("PL_CIBIL_ISSUE", "Personal Loan with a CIBIL issue or DPD", [PL], 60,
          {"any": [_c("cibil_issue", "==", True), _c("has_dpd", "==", True)]},
          {"category": "SPECIAL", "sets": ["PL_CIBIL_ISSUE"]}, MAKE_RULE),
    _rule("HL_OD", "Home Loan overdraft", [HL], 60,
          {"all": [_c("hl_od", "==", True)]}, {"category": "SPECIAL", "sets": ["HL_OD"]}, HL_OD_DOC),
    _rule("AGE_APPLICANT", "Applicant age outside 21-65", [], 50,
          {"any": [_c("applicant_age", "<", 21), _c("applicant_age", ">", 65)]},
          {"category": "WARNING", "warning": "The applicant's age is outside the usual 21-65. Check each lender's "
                                             "age rules and exceptions; replace the applicant where permitted."},
          MAKE_RULE),
    _rule("AGE_COAPPLICANT", "Co-applicant age outside 21-65", [], 50,
          {"any": [_c("coapp_age", "<", 21), _c("coapp_age", ">", 65)]},
          {"category": "WARNING", "warning": "The co-applicant's age is outside the usual 21-65. Check each lender's "
                                             "age rules; replace the co-applicant with an eligible one where "
                                             "permitted."}, MAKE_RULE),
    _rule("PROPERTY_TYPE", "Home Loan / LAP: match the property type to each lender's property policy", [HL, LAP], 40,
          {"all": [_c("loan_type", "in", [HL, LAP])]},
          {"category": "PROPERTY", "property_filter": True, "sets": ["PROPERTY_TYPES"]}, PROPERTY_DOC),
]


def all_sets() -> list:
    return SETS + [property_set()]
