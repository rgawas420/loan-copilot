"""Where each fact in an answer comes from, decided by the app (never by the model):

  Internal   Urban Money's knowledge base: documents, spreadsheets and approved policy facts
  Official   a regulator (RBI, NHB, SEBI, government) or the lender's own website
  Public     any other website (news, comparison or aggregator sites): verify before relying on it
  Estimated  computed by the app (eligibility, calculators): indicative, not a sanction
  Not found  no source had it

Web searches about a regulator are limited to regulator sites, and searches about a lender go to its own site
first. Official lender domains below are the lenders' main Indian sites; OFFICIAL_DOMAINS_EXTRA in the environment
(comma separated, e.g. "Some Bank=somebank.in,other.in") adds or corrects them without a release.

Insurers are institutions of their own: SBI Life is not State Bank of India, HDFC ERGO is not HDFC Bank, and a
bank's site is not an official source for its insurance subsidiary's products (web_label(..., institution=)).
Domains are trusted only by their parsed hostname (the host itself or a subdomain of it), never by a substring:
"hdfcbank.com.offers.example" and "hdfcbank.com@evil.example" are Public. Every domain here should be confirmed
against the institution's own published site before it is relied on; corrections go in OFFICIAL_DOMAINS_EXTRA."""
import ipaddress
import os
import re
from typing import Dict, List, Optional
from urllib.parse import urlparse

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


# Insurers, keyed by canonical name: (spellings partners use, official domains). The regulator is IRDAI.
INSURERS: Dict[str, tuple] = {
    "SBI Life Insurance": (["sbi life"], ["sbilife.co.in"]),
    "SBI General Insurance": (["sbi general"], ["sbigeneral.in"]),
    "HDFC Life Insurance": (["hdfc life"], ["hdfclife.com"]),
    "HDFC ERGO General Insurance": (["hdfc ergo"], ["hdfcergo.com"]),
    "ICICI Prudential Life Insurance": (["icici prudential", "icici pru"], ["iciciprulife.com"]),
    "ICICI Lombard General Insurance": (["icici lombard"], ["icicilombard.com"]),
    "Kotak Life Insurance": (["kotak life"], ["kotaklife.com"]),
    "Bajaj Allianz Life Insurance": (["bajaj allianz life", "bajaj life"], ["bajajallianzlife.com"]),
    "Bajaj Allianz General Insurance": (["bajaj allianz", "bajaj general"], ["bajajallianz.com"]),
    "Tata AIA Life Insurance": (["tata aia"], ["tataaia.com"]),
    "Life Insurance Corporation of India": (["lic of india", "life insurance corporation"], ["licindia.in"]),
}
INSURANCE_REGULATOR = ["irdai.gov.in"]


def insurers_in(text: str) -> List[str]:
    """Insurers named in the text, longest spelling first ("bajaj allianz life" before "bajaj allianz")."""
    t = " " + re.sub(r"[^a-z0-9&]+", " ", (text or "").lower()) + " "
    found, taken = [], t
    for name, sp in sorted(((n, s) for n, (ss, _) in INSURERS.items() for s in ss), key=lambda x: -len(x[1])):
        if f" {sp} " in taken and name not in found:
            found.append(name)
            taken = taken.replace(f" {sp} ", " ")
    return found


def insurer_spellings() -> List[str]:
    return sorted((s for ss, _ in INSURERS.values() for s in ss), key=len, reverse=True)


def insurer_domains(name: str) -> List[str]:
    return list(INSURERS.get(name, ((), []))[1])


def host(url: str) -> str:
    """The URL's hostname (lower case, no "www."), or "" when it has none or carries user info (a disguise)."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return ""
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or "\\" in (url or ""):
        return ""
    return u.hostname.lower().rstrip(".").removeprefix("www.")


def public_url(url: str) -> bool:
    """An https address on a public host name (not an IP address, localhost or an internal name)."""
    h = host(url)
    if not h or not (url or "").lower().startswith("https://") or "." not in h or h.endswith((".local", ".internal", "localhost")):
        return False
    try:
        ipaddress.ip_address(h.strip("[]"))
        return False                                   # a bare IP: not a site a lender or regulator publishes on
    except ValueError:
        return True


def _domain(url: str) -> str:
    return host(url) if "://" in (url or "") else (url or "").lower().removeprefix("www.")


_admin_sites = None                    # (added {institution: [domains]}, blocked {domains}) from the console


def reload_admin_sites():
    """Read the admin's official sites again (app/services/official_sites.py, after a change)."""
    global _admin_sites
    try:
        from app.services import official_sites
        _admin_sites = official_sites.current()
    except Exception:                  # no knowledge-base database (a bare test): the built-in list only
        _admin_sites = ({}, set())


def _admin():
    if _admin_sites is None:
        reload_admin_sites()
    return _admin_sites


def lender_domains() -> Dict[str, List[str]]:
    """Built-in lender domains, OFFICIAL_DOMAINS_EXTRA, and the admin's (Admin > Data quality > Official sites),
    less the domains an admin blocked."""
    out = {k: list(v) for k, v in LENDER_DOMAINS.items()}
    extra = os.environ.get("OFFICIAL_DOMAINS_EXTRA", "")
    for part in extra.split(","):
        name, _, dom = part.partition("=")
        if dom.strip():
            out.setdefault(name.strip(), []).append(dom.strip().lower())
    added, blocked = _admin()
    for name, doms in added.items():
        out.setdefault(name, []).extend(d for d in doms if d not in out.get(name, []))
    return {k: [d for d in v if d not in blocked] for k, v in out.items() if any(d not in blocked for d in v)}


def _all_official() -> List[str]:
    blocked = _admin()[1]
    return [d for d in REGULATOR_DOMAINS if d not in blocked] + [d for ds in lender_domains().values() for d in ds]


def _matches(host: str, dom: str) -> bool:
    return host == dom or host.endswith("." + dom)


def web_label(url: str, institution: Optional[str] = None) -> str:
    """Official for a regulator or a known lender domain (and its subdomains), else Public. With an institution
    (an insurer), only that institution's own domains and the regulators are Official: its parent bank's site
    does not describe the insurer's products."""
    h = host(url)
    if not h:
        return PUBLIC
    if institution in INSURERS:
        allowed = insurer_domains(institution) + INSURANCE_REGULATOR + REGULATOR_DOMAINS
    else:
        allowed = _all_official() + [d for _, ds in INSURERS.values() for d in ds] + INSURANCE_REGULATOR
    return OFFICIAL if any(_matches(h, d) for d in allowed) else PUBLIC


# Within Public: established financial news (reports what lenders and the RBI announce) and comparison /
# aggregator sites (rates and fees often out of date or "starting from"). Everything else is "other".
NEWS_DOMAINS = ["economictimes.indiatimes.com", "livemint.com", "business-standard.com", "moneycontrol.com",
                "thehindubusinessline.com", "financialexpress.com", "reuters.com", "ndtvprofit.com", "cnbctv18.com",
                "thehindu.com", "indianexpress.com", "hindustantimes.com", "timesofindia.indiatimes.com"]
AGGREGATOR_DOMAINS = ["bankbazaar.com", "paisabazaar.com", "policybazaar.com", "myloancare.in", "wishfin.com",
                      "basichomeloan.com", "andromedaloans.com", "creditmantri.com", "loanadda.com", "dialabank.com",
                      "magicbricks.com", "99acres.com", "nobroker.in", "cleartax.in", "groww.in", "bajajfinservmarkets.in"]
OFFICIAL_KIND, NEWS_KIND, AGGREGATOR_KIND, OTHER_KIND = "official", "news", "aggregator", "other"


def kind(url: str, institution: Optional[str] = None) -> str:
    """official (a regulator or the institution's own site), news, aggregator, or other."""
    if web_label(url, institution) == OFFICIAL:
        return OFFICIAL_KIND
    h = host(url)
    if any(_matches(h, d) for d in NEWS_DOMAINS):
        return NEWS_KIND
    if any(_matches(h, d) for d in AGGREGATOR_DOMAINS):
        return AGGREGATOR_KIND
    return OTHER_KIND


def _edits(a: str, b: str) -> int:
    """Levenshtein distance (small strings only)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Brands that are everyday words: "capital-market.com" says nothing about Capital Small Finance Bank.
_WORD_BRANDS = {"capital", "unity", "slice", "cosmos", "dhan", "jana", "shubham"}


def _brand_counts(brand: str) -> bool:
    """Whether a domain's first label identifies its owner when it appears in another site's name. A code of three
    letters counts only for the built-in lenders (sbi, pnb): an added lender's (mas, svc, rgb) starts too many names."""
    if brand in _WORD_BRANDS or brand in ("gov", "nic", "mca", "gst") or len(brand) < 3:
        return False
    return len(brand) > 3 or any(d.split(".")[0] == brand for ds in LENDER_DOMAINS.values() for d in ds)


def lookalike(url: str) -> Optional[str]:
    """The official domain a non-official host imitates, else None: one typo away from it ("hdfcbnk.com"), or its
    brand name with a hyphen or digits added ("hdfcbank-loans.in", "sbihomeloan24.com"). A lender's group sites
    without such marks (kotaksecurities.com) are not look-alikes, only Public. Nor is an address under .bank.in, which
    only licensed banks can register: southindianbank.bank.in merely contains indianbank.bank.in."""
    h = host(url)
    if not h or web_label(url) == OFFICIAL or h.endswith(".bank.in"):
        return None
    for dom in _all_official():
        if dom + "." in h + "." and not _matches(h, dom):          # "icicibank.com.offers.example"
            return dom
        if len(dom) >= 8 and _edits(h, dom) == 1:
            return dom
        brand, label = dom.split(".")[0], h.split(".")[0]
        if not _brand_counts(brand):
            continue
        named = label.startswith(brand) or f"-{brand}" in label        # the brand starts a word, not "taxis"
        if named and ("-" in label or re.search(r"\d", label)):
            return dom
    return None


def official_domains_for(question: str, banks: List[str]) -> List[str]:
    """The domains a web search should be limited to: regulator sites for a regulatory question, the lenders' own
    sites when every lender named has a known domain, else [] (search the whole web, results labelled)."""
    if REGULATOR_QUESTION.search(question or "") and not banks:
        return list(REGULATOR_DOMAINS)
    known = lender_domains()
    if banks and all(b in known for b in banks):
        return [d for b in banks for d in known[b]]
    return []
