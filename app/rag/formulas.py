"""The formula library: every calculation Document Chat may run, defined once, with its method, inputs, source and
test cases (the arithmetic itself lives in app/rag/calculators.py).

Documents provide the evidence, this library defines the calculation, code computes it, and the model only
explains it. A formula is chosen from here by id; nothing written in an uploaded document is ever executed.

Verification. A formula is VERIFIED only when all of these hold:
  - it names its source (a standard definition, a regulator's or an RBI-adopted committee's method),
  - its calculation method is fully defined here,
  - its test cases (worked out by hand, see each case's note) pass,
  - an admin (the owner or the credit team) approved this exact version (Admin console > Document Chat >
    Formulas); a new version needs a new approval.
Otherwise it is PENDING APPROVAL (source, method and tests in place), LENDER-CONFIGURABLE (lenders define it
differently: the method used is always named, and approving it approves that method only, never a lender's
policy) or FAILING (a test case does not pass: never verified). An RBI source establishes what the regulator
says (e.g. a housing-loan LTV ceiling), never what one lender requires.

Statuses are shown with every Document Chat calculation, so a result from an unapproved formula is labelled."""
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from app.rag import calculators as calc

VERIFIED, PENDING, CONFIGURABLE, FAILING = "verified", "pending_approval", "lender_configurable", "failing"
LABEL = {VERIFIED: "Verified", PENDING: "Pending approval", CONFIGURABLE: "Lender-configurable (unverified)",
         FAILING: "Failing its test cases"}

STANDARD, REGULATOR, COMMITTEE, PRACTICE = "standard", "regulator", "committee", "industry_practice"


@dataclass(frozen=True)
class Input:
    name: str
    unit: str                         # "₹", "₹ per month", "% p.a.", "years", "months", "fraction", "times", "days",
                                      # "₹ by month", "₹ by name", "₹ by period", "yes/no", "text"
    description: str
    required: bool = True


@dataclass(frozen=True)
class Case:
    values: Dict[str, object]
    expected: float
    tolerance: float
    note: str                         # how the expected value was worked out, independently of the code


@dataclass(frozen=True)
class Formula:
    id: str
    version: str
    name: str
    category: str                     # loan / banking / ratio / business
    description: str
    expression: str
    method: str
    inputs: Tuple[Input, ...]
    output_unit: str
    source: str
    source_kind: str
    fn: Callable[[dict], calc.Result]
    cases: Tuple[Case, ...]
    assumptions: Tuple[str, ...] = ()
    limitations: Tuple[str, ...] = ()
    lender_configurable: bool = False
    effective: str = ""
    keywords: Tuple[str, ...] = field(default=())     # words a question uses for it (for choosing a formula)

    def compute(self, values: dict) -> calc.Result:
        r = self.fn(values)
        r.formula_id = self.id
        return r

    def run_cases(self) -> List[str]:
        """The test cases that fail ([] when all pass)."""
        bad = []
        for c in self.cases:
            try:
                got = self.compute(dict(c.values)).value
            except Exception as e:                        # a case that raises fails
                bad.append(f"{c.note}: raised {type(e).__name__}")
                continue
            if got is None or not math.isclose(got, c.expected, abs_tol=c.tolerance):
                bad.append(f"{c.note}: expected {c.expected}, got {got}")
        return bad

    def describe(self) -> dict:
        return {"id": self.id, "version": self.version, "name": self.name, "category": self.category,
                "description": self.description, "expression": self.expression, "method": self.method,
                "inputs": [i.__dict__ for i in self.inputs], "output_unit": self.output_unit, "source": self.source,
                "source_kind": self.source_kind, "assumptions": list(self.assumptions),
                "limitations": list(self.limitations), "lender_configurable": self.lender_configurable,
                "effective": self.effective, "cases": [{"values": c.values, "expected": c.expected,
                                                         "tolerance": c.tolerance, "note": c.note} for c in self.cases]}


def _g(v: dict, k: str, default=None):
    x = v.get(k, default)
    return default if x is None else x


_LAKH = 1e5
_P, _R, _Y = (Input("principal", "₹", "loan amount"), Input("roi", "% p.a.", "interest rate (0 allowed)"),
              Input("years", "years", "tenure"))

FORMULAS: Dict[str, Formula] = {f.id: f for f in [
    # -------------------------------------------------------------- loan
    Formula("loan.emi", "1", "EMI (reducing balance)", "loan",
            "Equated monthly instalment on a reducing-balance loan, with total repayment and total interest.",
            "P × r × (1 + r)^n ÷ ((1 + r)^n − 1)", "r = annual rate ÷ 12 ÷ 100; n = tenure in months; r = 0: P ÷ n",
            (_P, _R, _Y), "₹ per month",
            "Standard annuity (reducing-balance) formula, as used in lenders' EMI calculators", STANDARD,
            lambda v: calc.loan_emi(v.get("principal"), v.get("roi"), v.get("years")),
            (Case({"principal": 10 * _LAKH, "roi": 10, "years": 20}, 9650.22, 0.01,
                  "₹10 lakh, 10%, 20 years: r = 0.10/12, (1+r)^240 = 7.328074; 1,000,000 × 0.0083333 × 7.328074 ÷ "
                  "6.328074 = ₹9,650.22 (the figure published in standard EMI tables)"),
             Case({"principal": 1 * _LAKH, "roi": 10, "years": 1}, 8791.59, 0.01,
                  "₹1 lakh, 10%, 12 months: (1+r)^12 = 1.104713; 100,000 × 0.0083333 × 1.104713 ÷ 0.104713 = ₹8,791.59"),
             Case({"principal": 1.2 * _LAKH, "roi": 0, "years": 1}, 10000, 0.01, "₹1.2 lakh at 0% over 12 months = ₹10,000")),
            assumptions=("monthly rests; the first EMI one month after disbursal",),
            limitations=("no broken-period interest, fees or insurance; floating rates change the EMI",),
            keywords=("emi", "instalment", "installment", "monthly payment")),
    Formula("loan.total_interest", "1", "Total interest and repayment", "loan",
            "Total interest paid over the full tenure at a fixed rate.",
            "EMI × n − P", "EMI from loan.emi; n = tenure in months", (_P, _R, _Y), "₹",
            "Standard annuity (reducing-balance) formula", STANDARD,
            lambda v: _total_interest(v),
            (Case({"principal": 1 * _LAKH, "roi": 10, "years": 1}, 5499.06, 0.05,
                  "₹1 lakh, 10%, 1 year: unrounded EMI 8,791.5887 × 12 = 105,499.06; less 100,000 = ₹5,499.06"),),
            limitations=("assumes no prepayment and an unchanged rate",),
            keywords=("total interest", "total repayment", "interest cost", "total cost")),
    Formula("loan.foir", "1", "FOIR (fixed obligations to income)", "loan",
            "Monthly EMIs (existing plus the proposed loan's) as a share of net (take-home) monthly income.",
            "(Σ existing EMIs + proposed EMI) ÷ net monthly income", "net monthly income; each EMI named",
            (Input("monthly_income", "₹ per month", "net monthly income"),
             Input("existing_emis", "₹ per month by name", "existing EMIs", required=False),
             Input("proposed_emi", "₹ per month", "the proposed loan's EMI", required=False)),
            "fraction", "Common Indian lending practice; lenders differ on the income used and which obligations count",
            PRACTICE, lambda v: calc.foir(v.get("monthly_income"), v.get("existing_emis"), v.get("proposed_emi"), "net"),
            (Case({"monthly_income": 60000, "existing_emis": {"Car loan": 10000}, "proposed_emi": 15000}, 0.4167, 0.0001,
                  "(10,000 + 15,000) ÷ 60,000 = 0.41667"),
             Case({"monthly_income": 50000, "existing_emis": {"Car": 5000, "Personal": 7000, "Card": 3000}}, 0.30, 0.0001,
                  "(5,000 + 7,000 + 3,000) ÷ 50,000 = 0.30")),
            lender_configurable=True,
            assumptions=("credit-card dues count only when given as an EMI (lenders often take 5% of the outstanding)",),
            keywords=("foir", "fixed obligation", "obligation to income")),
    Formula("loan.dbr", "1", "DBR (debt burden ratio)", "loan",
            "Monthly EMIs as a share of gross monthly income.",
            "(Σ existing EMIs + proposed EMI) ÷ gross monthly income", "gross monthly income",
            (Input("monthly_income", "₹ per month", "gross monthly income"),
             Input("existing_emis", "₹ per month by name", "existing EMIs", required=False),
             Input("proposed_emi", "₹ per month", "the proposed loan's EMI", required=False)),
            "fraction", "Common lending practice; lenders differ on the income used", PRACTICE,
            lambda v: calc.foir(v.get("monthly_income"), v.get("existing_emis"), v.get("proposed_emi"), "gross"),
            (Case({"monthly_income": 80000, "existing_emis": {"Home loan": 20000}}, 0.25, 0.0001, "20,000 ÷ 80,000 = 0.25"),),
            lender_configurable=True, keywords=("dbr", "debt burden")),
    Formula("loan.ltv.market_value", "1", "LTV on market value", "loan", "Loan as a share of the valuer's market value.",
            "Loan amount ÷ market value", "market value from the valuation report",
            (Input("loan_amount", "₹", "loan amount"), Input("market_value", "₹", "market value")), "fraction",
            "Standard definition; regulators and lenders set the ceilings", STANDARD,
            lambda v: calc.ltv(v.get("loan_amount"), market_value=v.get("market_value"), basis="market_value"),
            (Case({"loan_amount": 40 * _LAKH, "market_value": 50 * _LAKH}, 0.80, 0.0001, "40 lakh ÷ 50 lakh = 0.80"),),
            lender_configurable=True, keywords=("ltv", "loan to value", "loan-to-value")),
    Formula("loan.ltv.lower_of", "1", "LTV on the lower of market and agreement value", "loan",
            "Loan as a share of the lower of the market value and the agreement (sale) value.",
            "Loan amount ÷ min(market value, agreement value)", "both valuations; the lower one is used",
            (Input("loan_amount", "₹", "loan amount"), Input("market_value", "₹", "market value"),
             Input("agreement_value", "₹", "agreement / sale value")), "fraction",
            "Common home-loan practice; the lender's policy decides the basis", PRACTICE,
            lambda v: calc.ltv(v.get("loan_amount"), v.get("market_value"), v.get("agreement_value"), "lower_of"),
            (Case({"loan_amount": 40 * _LAKH, "market_value": 50 * _LAKH, "agreement_value": 45 * _LAKH}, 0.8889, 0.0001,
                  "40 lakh ÷ min(50 lakh, 45 lakh) = 40 ÷ 45 = 0.88889"),),
            lender_configurable=True, keywords=("ltv", "agreement value")),
    Formula("loan.margin_money", "1", "Margin money (own contribution)", "loan",
            "What the buyer pays from their own funds: cost less the loan.",
            "Property cost − loan amount (loan = cost × LTV cap when not given)", "LTV cap only as given, never assumed",
            (Input("property_cost", "₹", "property / asset cost"), Input("loan_amount", "₹", "loan amount", required=False),
             Input("ltv_cap", "fraction", "the lender's LTV cap", required=False)), "₹", "Standard arithmetic", STANDARD,
            lambda v: calc.margin_money(v.get("property_cost"), v.get("loan_amount"), v.get("ltv_cap")),
            (Case({"property_cost": 60 * _LAKH, "ltv_cap": 0.8}, 12 * _LAKH, 1, "60 lakh × (1 − 0.80) = 12 lakh"),
             Case({"property_cost": 60 * _LAKH, "loan_amount": 45 * _LAKH}, 15 * _LAKH, 1, "60 lakh − 45 lakh = 15 lakh")),
            keywords=("margin money", "down payment", "own contribution")),
    Formula("loan.max_by_foir", "1", "Loan amount by FOIR", "loan",
            "The largest loan whose EMI fits the income at the lender's FOIR, after existing EMIs.",
            "PV of (income × FOIR − existing EMIs) over the tenure at the rate",
            "FOIR, rate and tenure only as given (the lender's), never assumed",
            (Input("monthly_income", "₹ per month", "net monthly income"), Input("foir", "fraction", "the lender's FOIR"),
             Input("existing_emi", "₹ per month", "existing EMIs", required=False), _R, _Y), "₹",
            "Annuity present value; FOIR from the lender", PRACTICE, lambda v: _max_by_foir(v),
            (Case({"monthly_income": 100000, "foir": 0.5, "existing_emi": 20000, "roi": 0, "years": 10},
                  3600000, 1, "room 100,000 × 0.5 − 20,000 = 30,000 a month; at 0% × 120 months = 36 lakh"),),
            lender_configurable=True, keywords=("eligible loan", "maximum loan", "loan eligibility", "how much loan")),
    # -------------------------------------------------------------- banking
    Formula("banking.abb.sample_days", "1", "ABB on sample dates (5, 10, 15, 20, 25, last day)", "banking",
            "Average bank balance from the end-of-day balance on fixed dates of each full month.",
            "Average over months of (average of the month's sample-date balances)",
            "end-of-day balances on the 5th, 10th, 15th, 20th, 25th and last day; full months only",
            (Input("balances", "₹ by month", "sample-date balances by month"),), "₹",
            "Common lender practice; sample dates differ by lender", PRACTICE, lambda v: calc.abb(v.get("balances") or {}),
            (Case({"balances": {"2026-04": [10000, 20000, 30000, 40000, 50000, 60000],
                                "2026-05": [0, 0, 0, 0, 0, 60000]}}, 22500, 0.5,
                  "April (10+20+30+40+50+60)/6 = 35,000; May 60,000/6 = 10,000; (35,000 + 10,000)/2 = 22,500"),),
            lender_configurable=True, keywords=("abb", "average bank balance", "average balance")),
    Formula("banking.abb.daily", "1", "ABB on every day's balance", "banking",
            "Average bank balance from every calendar day's end-of-day balance.",
            "Average over months of (average of the month's daily end-of-day balances)",
            "every calendar day of each full month (a day without entries carries the previous balance)",
            (Input("balances", "₹ by month", "daily end-of-day balances by month"),), "₹",
            "Common lender practice", PRACTICE, lambda v: calc.abb_daily(v.get("balances") or {}),
            (Case({"balances": {"2026-02": [100] * 14 + [200] * 14}}, 150, 0.5,
                  "28 days: 14 at 100 and 14 at 200 = 4,200 ÷ 28 = 150"),),
            lender_configurable=True, keywords=("daily average", "daily balance")),
    Formula("banking.bto.adjusted", "1", "Banking turnover, adjusted", "banking",
            "Business credits: all credits less own-account transfers, loan / OD drawdowns, FD closures, reversals "
            "and related-party credits; annualised.",
            "Σ (credits − non-business credits) ÷ months × 12", "full months; the exclusions are listed with the result",
            (Input("credits", "₹ by month", "total credits by month"),
             Input("excluded", "₹ by month", "non-business credits by month", required=False)), "₹ per year",
            "Common lender practice; which credits are excluded differs by lender", PRACTICE,
            lambda v: calc.bto(v.get("credits") or {}, v.get("excluded") or {}),
            (Case({"credits": {"2026-04": 10 * _LAKH, "2026-05": 12 * _LAKH}, "excluded": {"2026-04": 2 * _LAKH}},
                  120 * _LAKH, 1, "(10 − 2 + 12) lakh = 20 lakh over 2 months = 10 lakh a month × 12 = 120 lakh"),),
            lender_configurable=True, keywords=("bto", "banking turnover", "turnover", "business credits")),
    Formula("banking.bto.gross", "1", "Banking turnover, gross", "banking", "All credits, annualised.",
            "Σ credits ÷ months × 12", "full months; nothing excluded",
            (Input("credits", "₹ by month", "total credits by month"),), "₹ per year", "Common lender practice", PRACTICE,
            lambda v: _gross_bto(v),
            (Case({"credits": {"2026-04": 10 * _LAKH, "2026-05": 12 * _LAKH}}, 132 * _LAKH, 1,
                  "22 lakh over 2 months = 11 lakh a month × 12 = 132 lakh"),),
            lender_configurable=True, keywords=("gross bto", "total credits")),
    Formula("banking.obligations", "1", "Monthly obligations", "banking", "The monthly total of the EMIs named.",
            "Σ EMIs", "each lender's latest instalment",
            (Input("emis", "₹ per month by name", "EMIs"),), "₹ per month", "Standard arithmetic", STANDARD,
            lambda v: calc.monthly_obligations(v.get("emis") or {}),
            (Case({"emis": {"HDFC": 10000, "Bajaj": 5500}}, 15500, 0.01, "10,000 + 5,500 = 15,500"),),
            keywords=("obligations", "emi debits", "monthly emi")),
    Formula("banking.reconciliation", "1", "Balance reconciliation", "banking",
            "Whether opening balance + credits − debits equals the closing balance.",
            "Closing − (Opening + Credits − Debits)", "a difference above ₹1 (or 0.05%) means entries are missing",
            (Input("opening", "₹", "opening balance"), Input("credits", "₹", "total credits"),
             Input("debits", "₹", "total debits"), Input("closing", "₹", "closing balance")), "₹",
            "Standard arithmetic", STANDARD,
            lambda v: calc.balance_reconciliation(v.get("opening"), v.get("credits"), v.get("debits"), v.get("closing")),
            (Case({"opening": 1000, "credits": 500, "debits": 300, "closing": 1200}, 0, 0.001, "1,000 + 500 − 300 = 1,200: no gap"),
             Case({"opening": 1000, "credits": 500, "debits": 300, "closing": 1150}, -50, 0.001, "1,150 − 1,200 = −50")),
            keywords=("reconcile", "reconciliation", "opening balance", "closing balance")),
    # -------------------------------------------------------------- ratios
    Formula("ratio.current", "1", "Current ratio", "ratio", "Short-term liquidity.", "Current assets ÷ current liabilities",
            "balance-sheet figures of the same date",
            (Input("current_assets", "₹", "current assets"), Input("current_liabilities", "₹", "current liabilities")),
            "ratio", "Standard accounting definition", STANDARD,
            lambda v: calc.current_ratio(v.get("current_assets"), v.get("current_liabilities")),
            (Case({"current_assets": 15 * _LAKH, "current_liabilities": 10 * _LAKH}, 1.5, 0.001, "15 ÷ 10 = 1.5"),),
            keywords=("current ratio",)),
    Formula("ratio.quick", "1", "Quick ratio", "ratio", "Liquidity without inventories.",
            "(Current assets − inventories) ÷ current liabilities", "balance-sheet figures of the same date",
            (Input("current_assets", "₹", "current assets"), Input("inventories", "₹", "inventories"),
             Input("current_liabilities", "₹", "current liabilities")), "ratio", "Standard accounting definition", STANDARD,
            lambda v: calc.quick_ratio(v.get("current_assets"), v.get("inventories"), v.get("current_liabilities")),
            (Case({"current_assets": 15 * _LAKH, "inventories": 5 * _LAKH, "current_liabilities": 10 * _LAKH}, 1.0, 0.001,
                  "(15 − 5) ÷ 10 = 1.0"),), keywords=("quick ratio", "acid test")),
    Formula("ratio.debt_equity", "1", "Debt to equity", "ratio", "Borrowings against tangible net worth.",
            "Total borrowings ÷ tangible net worth", "long- and short-term borrowings; net worth less intangibles",
            (Input("total_debt", "₹", "total borrowings"), Input("net_worth", "₹", "tangible net worth")), "ratio",
            "Standard definition; lenders differ on quasi-equity", STANDARD,
            lambda v: calc.debt_to_equity(v.get("total_debt"), v.get("net_worth")),
            (Case({"total_debt": 30 * _LAKH, "net_worth": 20 * _LAKH}, 1.5, 0.001, "30 ÷ 20 = 1.5"),),
            keywords=("debt to equity", "debt-equity", "d/e", "leverage", "gearing")),
    Formula("ratio.working_capital", "1", "Net working capital", "ratio", "Current assets less current liabilities.",
            "Current assets − current liabilities", "balance-sheet figures of the same date",
            (Input("current_assets", "₹", "current assets"), Input("current_liabilities", "₹", "current liabilities")),
            "₹", "Standard accounting definition", STANDARD,
            lambda v: calc.working_capital(v.get("current_assets"), v.get("current_liabilities")),
            (Case({"current_assets": 15 * _LAKH, "current_liabilities": 10 * _LAKH}, 5 * _LAKH, 1, "15 − 10 = 5 lakh"),),
            keywords=("working capital", "nwc")),
    Formula("ratio.interest_coverage", "1", "Interest coverage", "ratio", "How many times EBITDA covers interest.",
            "EBITDA ÷ interest", "EBITDA = PBT + interest + depreciation",
            (Input("ebitda", "₹", "EBITDA"), Input("interest", "₹", "finance costs")), "times",
            "Standard definition (EBITDA basis; some lenders use EBIT)", STANDARD,
            lambda v: calc.interest_coverage(v.get("ebitda"), v.get("interest")),
            (Case({"ebitda": 20 * _LAKH, "interest": 4 * _LAKH}, 5.0, 0.001, "20 ÷ 4 = 5"),),
            lender_configurable=True, keywords=("interest coverage", "icr")),
    Formula("ratio.dscr", "1", "DSCR", "ratio", "Debt service coverage.",
            "(PAT + depreciation + interest) ÷ (principal + interest due in the year)", "annual figures",
            (Input("pat", "₹", "profit after tax"), Input("depreciation", "₹", "depreciation"),
             Input("interest", "₹", "interest"), Input("annual_debt_service", "₹", "principal + interest due in the year")),
            "times", "Standard term-loan appraisal method; lenders differ on add-backs", STANDARD,
            lambda v: calc.dscr(v.get("pat"), v.get("depreciation"), v.get("interest"), v.get("annual_debt_service")),
            (Case({"pat": 12 * _LAKH, "depreciation": 3 * _LAKH, "interest": 4 * _LAKH, "annual_debt_service": 10 * _LAKH},
                  1.9, 0.001, "(12 + 3 + 4) ÷ 10 = 1.9"),), lender_configurable=True, keywords=("dscr", "debt service")),
    Formula("ratio.net_margin", "1", "Net profit margin", "ratio", "Profit after tax as a share of revenue.",
            "PAT ÷ revenue from operations", "same year's figures",
            (Input("profit", "₹", "profit after tax"), Input("revenue", "₹", "revenue")), "fraction",
            "Standard accounting definition", STANDARD, lambda v: calc.margin(v.get("profit"), v.get("revenue"), "Net profit"),
            (Case({"profit": 10 * _LAKH, "revenue": 100 * _LAKH}, 0.10, 0.0001, "10 ÷ 100 = 0.10"),),
            keywords=("net margin", "profit margin", "net profit margin")),
    Formula("ratio.ebitda_margin", "1", "EBITDA margin", "ratio", "EBITDA as a share of revenue.", "EBITDA ÷ revenue",
            "same year's figures", (Input("profit", "₹", "EBITDA"), Input("revenue", "₹", "revenue")), "fraction",
            "Standard definition", STANDARD, lambda v: calc.margin(v.get("profit"), v.get("revenue"), "EBITDA"),
            (Case({"profit": 15 * _LAKH, "revenue": 100 * _LAKH}, 0.15, 0.0001, "15 ÷ 100 = 0.15"),),
            keywords=("ebitda margin", "operating margin")),
    # -------------------------------------------------------------- business finance
    Formula("business.mpbf.tandon_2", "1", "MPBF, Tandon second method", "business",
            "Maximum permissible bank finance for working capital.", "0.75 × current assets − other current liabilities",
            "other current liabilities = current liabilities other than bank borrowings",
            (Input("current_assets", "₹", "current assets"),
             Input("other_current_liabilities", "₹", "current liabilities other than bank borrowings")), "₹",
            "Tandon Committee (1975), adopted by RBI", COMMITTEE,
            lambda v: calc.mpbf_tandon(v.get("current_assets"), v.get("other_current_liabilities"), 2),
            (Case({"current_assets": 100 * _LAKH, "other_current_liabilities": 40 * _LAKH}, 35 * _LAKH, 1,
                  "0.75 × 100 − 40 = 35 lakh"),), keywords=("mpbf", "tandon", "permissible bank finance")),
    Formula("business.mpbf.nayak", "1", "MPBF, turnover method (Nayak)", "business",
            "Working-capital limit as 20% of projected turnover, within a 25% need and 5% own margin.",
            "min(20% of turnover, 25% of turnover − available margin)", "projected annual turnover",
            (Input("projected_turnover", "₹ per year", "projected turnover"),
             Input("available_margin", "₹", "the borrower's available margin", required=False)), "₹",
            "Nayak Committee (1991), adopted by RBI for limits up to ₹5 crore", COMMITTEE,
            lambda v: calc.mpbf_nayak(v.get("projected_turnover"), v.get("available_margin")),
            (Case({"projected_turnover": 400 * _LAKH, "available_margin": 20 * _LAKH}, 80 * _LAKH, 1,
                  "min(20% × 4 cr = 80 lakh, 25% × 4 cr − 20 lakh = 80 lakh) = 80 lakh"),),
            keywords=("nayak", "turnover method")),
    Formula("business.annualised_turnover", "1", "Annualised turnover", "business",
            "Monthly turnover (GST returns, sales register) as a yearly figure.", "Σ monthly turnover ÷ months × 12",
            "the months given; no seasonal adjustment", (Input("monthly", "₹ by month", "turnover by month"),),
            "₹ per year", "Standard arithmetic", STANDARD, lambda v: calc.annualised_turnover(v.get("monthly") or {}),
            (Case({"monthly": {"2026-04": 5 * _LAKH, "2026-05": 7 * _LAKH}}, 72 * _LAKH, 1, "12 lakh ÷ 2 × 12 = 72 lakh"),),
            limitations=("GST turnover can differ from bank credits and the books; compare them",),
            keywords=("gst turnover", "annualised", "annualized", "yearly turnover")),
    # -------------------------------------------------------------- report scenarios (REPORT_PATTERNS_PROMPT.md, Stage 3)
    Formula("loan.foir_grid", "1", "FOIR at assumed limits", "loan",
            "FOIR after the requested loan, and at each FOIR limit the EMI room left and the loan that room supports.",
            "(Existing EMIs + EMI of the requested loan) ÷ Net monthly income; room = Income × limit − Existing EMIs",
            "EMI on a reducing balance; the loan a room supports is its present value over the tenure at the rate; the "
            "limits are the lender's own or the admin assumptions table's, and each row names its limit",
            (Input("monthly_income", "₹ per month", "net monthly income"),
             Input("existing_emi", "₹ per month", "existing EMIs", required=False), _P, _R, _Y,
             Input("limits", "fraction", "the FOIR limits to show (a list)")), "fraction",
            "Common Indian lending practice (FOIR); the limits are assumptions unless the lender's", PRACTICE,
            lambda v: calc.foir_grid(v.get("monthly_income"), v.get("existing_emi"), v.get("principal"), v.get("roi"),
                                     v.get("years"), v.get("limits") or []),
            (Case({"monthly_income": 100000, "existing_emi": 20000, "principal": 12 * _LAKH, "roi": 0, "years": 10,
                   "limits": [0.5, 0.6]}, 0.30, 0.0001,
                  "EMI 12 lakh ÷ 120 = 10,000; (20,000 + 10,000) ÷ 1,00,000 = 0.30"),
             Case({"monthly_income": 50000, "existing_emi": 10000, "principal": 10 * _LAKH, "roi": 10, "years": 20,
                   "limits": [0.5]}, 0.393, 0.0001,
                  "EMI on 10 lakh at 10% for 20 years = 9,650.22 (standard tables); (10,000 + 9,650.22) ÷ 50,000 = 0.3930")),
            lender_configurable=True, assumptions=("the limits are assumptions unless the lender's own",),
            keywords=("foir grid", "foir scenarios", "foir at each limit")),
    Formula("loan.dscr_required_cash", "1", "Cash flow needed at a DSCR floor", "loan",
            "The yearly cash flow available for debt service that the EMIs need at a DSCR floor.",
            "(EMI of the requested loan + Existing EMIs) × 12 × DSCR floor",
            "EMI on a reducing balance; the floor is the lender's own or the admin assumptions table's",
            (_P, _R, _Y, Input("existing_emi", "₹ per month", "existing EMIs", required=False),
             Input("min_dscr", "times", "the DSCR floor")), "₹ per year",
            "Standard term-loan appraisal (DSCR) solved for the cash flow; the floor is an assumption unless the lender's",
            PRACTICE,
            lambda v: calc.dscr_required_cash(v.get("principal"), v.get("roi"), v.get("years"), v.get("existing_emi"),
                                              v.get("min_dscr")),
            (Case({"principal": 12 * _LAKH, "roi": 0, "years": 10, "existing_emi": 5000, "min_dscr": 1.25}, 225000, 1,
                  "EMI 10,000; (10,000 + 5,000) × 12 = 1,80,000; × 1.25 = 2,25,000"),
             Case({"principal": 10 * _LAKH, "roi": 10, "years": 20, "min_dscr": 1.5}, 173704, 1,
                  "EMI 9,650.22 × 12 = 1,15,802.64; × 1.5 = 1,73,703.96")),
            lender_configurable=True, keywords=("cash flow needed at the dscr", "required cash flow for dscr")),
    Formula("loan.min_property_value", "1", "Property value needed at assumed LTVs", "loan",
            "The property value a loan needs at each LTV, and the own contribution at that value.",
            "Loan ÷ LTV; own contribution = property value − loan",
            "headline: the lowest value that works, at the highest LTV given; stamp duty and costs are not included",
            (Input("loan", "₹", "the loan amount"), Input("ltvs", "fraction", "the LTVs to show (a list)")), "₹",
            "Standard arithmetic on the LTV definition; the LTVs are assumptions unless the lender's", PRACTICE,
            lambda v: calc.min_property_value(v.get("loan"), v.get("ltvs") or []),
            (Case({"loan": 30 * _LAKH, "ltvs": [0.6, 0.75]}, 40 * _LAKH, 1, "30 lakh ÷ 0.75 = 40 lakh (at 0.6: 50 lakh)"),
             Case({"loan": 45 * _LAKH, "ltvs": [0.8]}, 5625000, 1, "45 lakh ÷ 0.8 = 56.25 lakh")),
            lender_configurable=True, keywords=("property value needed", "minimum property value")),
    Formula("card.utilisation", "1", "Credit card utilisation", "ratio",
            "Credit card outstanding as a share of the card limits, all cards together.",
            "Card outstanding ÷ Card limits", "the latest statements' outstanding and limits",
            (Input("outstanding", "₹", "card outstanding"), Input("limit", "₹", "card limits")), "fraction",
            "Standard definition (credit utilisation)", STANDARD,
            lambda v: calc.card_utilisation(v.get("outstanding"), v.get("limit")),
            (Case({"outstanding": 85000, "limit": 100000}, 0.85, 0.0001, "85,000 ÷ 1,00,000 = 0.85"),
             Case({"outstanding": 0, "limit": 50000}, 0.0, 0.0001, "0 ÷ 50,000 = 0")),
            keywords=("card utilisation", "card utilization", "credit utilisation")),
]}


def _total_interest(v: dict) -> calc.Result:
    r = calc.loan_emi(v.get("principal"), v.get("roi"), v.get("years"))
    if r.value is None:
        r.name = "Total interest"
        return r
    from app.rag.eligibility import emi
    n = round(v["years"] * 12)
    total = emi(v["principal"], v["roi"], n / 12) * n
    r.name, r.value, r.formula = "Total interest", round(total - v["principal"], 2), "EMI × months − Loan amount"
    return r


def _gross_bto(v: dict) -> calc.Result:
    r = calc.bto(v.get("credits") or {}, {})
    r.name, r.formula, r.assumptions = "Gross BTO (annualised)", "Σ credits ÷ months × 12", ["nothing excluded"]
    return r


def _max_by_foir(v: dict) -> calc.Result:
    from app.rag.eligibility import emi_to_principal
    f = "PV of (Income × FOIR − Existing EMIs) at the rate over the tenure"
    inputs = {k: v.get(k) for k in ("monthly_income", "foir", "existing_emi", "roi", "years")}
    if miss := [k for k in ("monthly_income", "foir", "roi", "years") if v.get(k) is None]:
        return calc._missing("Loan amount by FOIR", f, miss, inputs)
    if not 0 < v["foir"] <= 1 or v["monthly_income"] <= 0 or v["years"] <= 0 or v["roi"] < 0:
        return calc._missing("Loan amount by FOIR", f, ["income and tenure above zero, FOIR 0-100%, rate 0 or more"], inputs)
    room = max(v["monthly_income"] * v["foir"] - (v.get("existing_emi") or 0), 0)
    amount = emi_to_principal(room, v["roi"], v["years"]) if room else 0
    r = calc.Result("Loan amount by FOIR", round(amount), f, inputs, rows=[
        ("EMI room (income × FOIR − existing EMIs)", calc.rupees(room)), ("Loan amount", calc.rupees(amount))])
    if not room:
        r.warnings.append("existing EMIs already use the whole FOIR: no room for a new EMI")
    return r


# The 9paisa formula masters (2026-11-01): app/rag/formula_masters.py, arithmetic in app/rag/calc_masters.py.
from app.rag import formula_masters as _masters  # noqa: E402  (needs the classes above)

for _f in _masters.build():
    if _f.id in FORMULAS:
        raise ValueError(f"duplicate formula id {_f.id}")
    FORMULAS[_f.id] = _f


def get(fid: str) -> Optional[Formula]:
    return FORMULAS.get(fid)


# ------------------------------------------------------------------ verification status
_CASES: Dict[Tuple[str, str], List[str]] = {}


def failures(f: Formula) -> List[str]:
    """The formula's failing test cases (computed once per version and process)."""
    key = (f.id, f.version)
    if key not in _CASES:
        _CASES[key] = f.run_cases()
    return _CASES[key]


def status(f: Formula, approvals: Optional[Dict[str, dict]] = None) -> str:
    """VERIFIED only with a source, test cases that all pass and an approval of this exact version."""
    if not f.cases or failures(f):
        return FAILING
    approvals = approvals if approvals is not None else _approvals()
    a = approvals.get(f.id)
    if a and a.get("version") == f.version and f.source:
        return VERIFIED
    return CONFIGURABLE if f.lender_configurable else PENDING


def _approvals() -> Dict[str, dict]:
    from app.services import doc_chat_store as store
    try:
        return store.formula_approvals()
    except Exception:                                     # no approvals readable: nothing is verified
        return {}


def catalogue() -> List[dict]:
    """Every formula with its status, for the admin console and the planning prompt."""
    approvals = _approvals()
    return [{**f.describe(), "status": status(f, approvals), "status_label": LABEL[status(f, approvals)],
             "failures": failures(f), "approval": approvals.get(f.id)} for f in FORMULAS.values()]


def label(fid: str, approvals: Optional[Dict[str, dict]] = None) -> str:
    f = get(fid)
    if f is None:
        return "not in the formula library"
    return f"{f.name} ({f.id} v{f.version}): {LABEL[status(f, approvals)]}; source: {f.source}"
