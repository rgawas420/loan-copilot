"""Where each fact in an answer comes from, decided by the app (never by the model):

  Internal   Urban Money's knowledge base: documents, spreadsheets and approved policy facts
  Official   a regulator (RBI, NHB, SEBI, government) or the lender's own website
  Public     any other website (news, comparison or aggregator sites): verify before relying on it
  Estimated  computed by the app (eligibility, calculators): indicative, not a sanction
  Not found  no source had it

Web searches about a regulator are limited to regulator sites, and searches about a lender go to its own site
first. Official lender domains below are the lenders' main Indian sites; OFFICIAL_DOMAINS_EXTRA in the environment
(comma separated, e.g. "Some Bank=somebank.in,other.in") adds or corrects them without a release."""
import os
import re
from typing import Dict, List

INTERNAL, OFFICIAL, PUBLIC, ESTIMATED, NOT_FOUND = "Internal", "Official", "Public", "Estimated", "Not found"

REGULATOR_DOMAINS = ["rbi.org.in", "nhb.org.in", "sebi.gov.in", "npci.org.in", "cersai.org.in", "gov.in", "nic.in",
                     "incometax.gov.in", "gst.gov.in", "mca.gov.in"]
REGULATOR_QUESTION = re.compile(r"\b(rbi|reserve bank|repo rate|reverse repo|crr|slr|monetary policy|circular|"
                                r"master direction|nhb|national housing bank|sebi|npci|cersai|gst council|"
                                r"income tax|tds rate|section 194|regulat\w*|guidelines?)\b", re.I)

# Main Indian sites of lenders, keyed by the names entities.find_banks() returns.
LENDER_DOMAINS: Dict[str, List[str]] = {
    "State Bank of India": ["sbi.co.in", "onlinesbi.sbi", "sbi.bank.in"],
    "HDFC Bank": ["hdfcbank.com", "hdfc.bank.in"],
    "ICICI Bank": ["icicibank.com", "icici.bank.in"],
    "Axis Bank": ["axisbank.com", "axis.bank.in"],
    "Kotak Mahindra Bank": ["kotak.com", "kotak.bank.in"],
    "Bank of Baroda": ["bankofbaroda.in", "bankofbaroda.bank.in"],
    "Punjab National Bank": ["pnbindia.in", "pnb.bank.in"],
    "Canara Bank": ["canarabank.com", "canarabank.bank.in"],
    "Union Bank of India": ["unionbankofindia.co.in", "unionbankofindia.bank.in"],
    "Bank of India": ["bankofindia.co.in", "bankofindia.bank.in"],
    "Bank of Maharashtra": ["bankofmaharashtra.in", "bankofmaharashtra.bank.in"],
    "Indian Bank": ["indianbank.in", "indianbank.bank.in"],
    "Central Bank of India": ["centralbankofindia.co.in"],
    "IDBI Bank": ["idbibank.in", "idbi.bank.in"],
    "IDFC First Bank": ["idfcfirstbank.com", "idfcfirst.bank.in"],
    "Yes Bank": ["yesbank.in", "yes.bank.in"],
    "IndusInd Bank": ["indusind.com", "indusind.bank.in"],
    "Federal Bank": ["federalbank.co.in", "federal.bank.in"],
    "RBL Bank": ["rblbank.com", "rbl.bank.in"],
    "Bandhan Bank": ["bandhanbank.com", "bandhan.bank.in"],
    "AU Small Finance Bank": ["aubank.in", "au.bank.in"],
    "Bajaj Finserv": ["bajajfinserv.in", "bajajhousingfinance.in"],
    "LIC Housing Finance": ["lichousing.com", "lichfl.com"],
    "PNB Housing Finance": ["pnbhousing.com"],
    "Tata Capital": ["tatacapital.com"],
    "Aditya Birla Capital": ["adityabirlacapital.com"],
    "Shriram Finance": ["shriramfinance.in"],
    "Muthoot Finance": ["muthootfinance.com"],
    "Cholamandalam": ["cholamandalam.com"],
    "Piramal Finance": ["piramalfinance.com"],
    "Poonawalla Fincorp": ["poonawallafincorp.com"],
    "Mahindra Finance": ["mahindrafinance.com"],
    "Aavas Financiers": ["aavas.in"],
    "Home First Finance": ["homefirstindia.com"],
    "Can Fin Homes": ["canfinhomes.com"],
    "L&T Finance": ["ltfinance.com", "ltfs.com"],
    "Hero FinCorp": ["herofincorp.com"],
    "Godrej Capital": ["godrejcapital.com"],
    "Urban Money": ["urbanmoney.com"],
}


def _domain(url: str) -> str:
    m = re.match(r"^https?://([^/:?#]+)", url or "")
    return (m.group(1) if m else url or "").lower().removeprefix("www.")


def lender_domains() -> Dict[str, List[str]]:
    out = {k: list(v) for k, v in LENDER_DOMAINS.items()}
    extra = os.environ.get("OFFICIAL_DOMAINS_EXTRA", "")
    for part in extra.split(","):
        name, _, dom = part.partition("=")
        if dom.strip():
            out.setdefault(name.strip(), []).append(dom.strip().lower())
    return out


def _all_official() -> List[str]:
    return REGULATOR_DOMAINS + [d for ds in lender_domains().values() for d in ds]


def _matches(host: str, dom: str) -> bool:
    return host == dom or host.endswith("." + dom)


def web_label(url: str) -> str:
    """Official for a regulator or a known lender domain (and its subdomains), else Public."""
    host = _domain(url)
    return OFFICIAL if host and any(_matches(host, d) for d in _all_official()) else PUBLIC


def official_domains_for(question: str, banks: List[str]) -> List[str]:
    """The domains a web search should be limited to: regulator sites for a regulatory question, the lenders' own
    sites when every lender named has a known domain, else [] (search the whole web, results labelled)."""
    if REGULATOR_QUESTION.search(question or "") and not banks:
        return list(REGULATOR_DOMAINS)
    known = lender_domains()
    if banks and all(b in known for b in banks):
        return [d for b in banks for d in known[b]]
    return []
