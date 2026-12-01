"""Voice v2 stage 4 (VOICE_V2_PLAN.md): a long structured answer (bank comparison, customer profile report, CE credit
report) is first said as a short summary built only from the answer itself; FOIR, LTV and ABB said in full the first
time; scores and ranges worded for listening in every language. The summary's figures must all come from the answer,
and nothing private (the profile table, bankers, numbers, codes) is ever said."""
import re

import pytest

from app.core.config import get_settings
from app.rag.speech_text import DISCLAIMER, SUMMARY_ASK, _spoken_line, speech, summary, v2_words
from tests.test_voice_service import _user

PRIVATE = ["Ramesh Patil", "9876543210", "ABCDE1234F", "Suresh Kale", "9822012345", "UM123", "UM456",
           "Flat 12, Shanti Nagar"]


def _profile_table(income: str) -> str:
    return f"""**Customer Profile**

| Field | Value |
|---|---|
| Customer name | Ramesh Patil |
| Mobile | 9876543210 |
| PAN | ABCDE1234F |
| Address | Flat 12, Shanti Nagar |
| Net monthly income | {income} |
"""


BANKERS = """### Pune bankers and UM codes
| Lender | Banker | Phone | UM code |
|---|---|---|---|
| HDFC Bank | Suresh Kale | 9822012345 | UM123 |
| ICICI Bank | Suresh Kale | 9822012345 | UM456 |

*Ranked by policy fit.*

Indicative only. Not a sanction. The lender makes the final decision.
"""


def _comparison_answer(loan: str, amount: str, income: str, scores) -> str:
    rows = "\n".join(f"| {i + 1} | {l} | {f} | {ltv} | {cibil} | UM{100 + i} |"
                     for i, (l, f, ltv, cibil) in enumerate(scores))
    return f"""### Case summary
1. **Indicative eligibility: about {amount}**
2. {loan} for a salaried applicant earning {income} a month; FOIR 38% after the new EMI.

{_profile_table(income)}
### Missing information
- Existing EMIs: deducted from the EMI capacity
- Property value: decides the LTV
- CIBIL score: decides the rate

### Eligibility calculation
Assumptions: rate 8.5-9.2%, tenure 20 years, FOIR 50%.

| Item | Value |
|---|---|
| EMI capacity | ₹75,000 |
| Loan amount | {amount} |

### Suitable lenders
**Lender comparison**

| # | Lender | Fit | Max LTV | Min CIBIL | UM code |
|---|---|---|---|---|---|
{rows}

*Values come only from lender rules loaded in the app.*

### Red flags
- Property in a gaothan area: most lenders do not fund it.

### Documents required
- KYC: PAN and Aadhaar for every applicant
- 3 months' salary slips and 6 months' bank statement

{BANKERS}"""


def _report_answer(loan: str, amount: str, income: str, lenders) -> str:
    rows = "\n".join(f"| {l} | Tentative | Funds this case [S{i + 1}] | Income proof |" for i, l in enumerate(lenders))
    return f"""### Case summary
1. **Indicative eligibility: about {amount}**
2. {loan}, income {income} a month.

{_profile_table(income)}
### Missing information
- Property value: decides the LTV

### Eligibility calculation
Assumptions: rate 9.5%, tenure 15 years, FOIR 55%.

| Item | Value |
|---|---|
| EMI capacity | ₹62,500 |
| Loan amount | {amount} |

### Suitable lenders
| Lender | Status | Why this lender | Conditions to confirm |
|---|---|---|---|
{rows}

### Documents required
- KYC: PAN and Aadhaar
- 2 years' ITR with computation
- 12 months' banking

### Sources and verification status
| Source | Used for | Status |
|---|---|---|
| [S1] Lender note | LAP policy | Knowledge base, not verified for this case |

{BANKERS}"""


CE = """### Construction Equipment Loan – Purchase Eligibility Report
**Eligible with conditions: the machine's age decides the funding share.**
Asset: JCB 3DX, 2019
Funding requested: ₹28,00,000

**Customer Profile**

| Field | Value |
|---|---|
| Customer name | Ramesh Patil |
| Mobile | 9876543210 |

### 1. Customer credit assessment
| Parameter | Detail | Assessment |
|---|---|---|
| CIBIL | 742 | Good |
| Existing EMIs | ₹48,000 | High |

**Initial verdict:** Strong repayment track, but obligations are high.

### 2. Financial eligibility
**Current FOIR** 46% on ₹1,05,000 monthly income.
**LTV** Up to 70-75% of the valuation for a 2019 machine.

### 3. Suitable lenders
| Priority | Lender | Refinance / CE suitability | ROI |
|---|---|---|---|
| 1 | Tata Capital | Funds used CE [S1] | 11.5-13% |
| 2 | Shriram Finance | Funds used CE, refinance [S2] | 13-15% |
| 3 | Mahindra Finance | Funds backhoe loaders [S3] | 12-14% |
| 4 | Cholamandalam | Funds used CE [S4] | 12.5% |

### 4. Documents required
- RC and invoice of the machine
- 12 months' banking

### 5. Bankers, UM codes and payout
| Lender | Banker | Phone |
|---|---|---|
| Tata Capital | Suresh Kale | 9822012345 |

### 7. Credit recommendation
Approach Tata Capital and Shriram Finance in parallel.

### 8. Details needed to finalise eligibility
- Valuation report: decides the funding share
- Loan track of the current machine: decides the refinance

Indicative only. Not a sanction. The lender makes the final decision.
"""

ANSWERS = {
    "home loan comparison": (_comparison_answer("Home loan", "₹45,00,000", "₹1,50,000", [
        ("HDFC Bank", "Eligible, 82/100", "80%", "700"), ("ICICI Bank", "Conditional, 71/100", "75%", "720"),
        ("Bajaj Housing (NBFC)", "Conditional, 64/100", "80%", "685"), ("Tata Capital", "Not verified", "-", "-")]),
        4, 3),
    "LAP comparison": (_comparison_answer("Loan against property", "₹1.2 crore", "₹3,20,000", [
        ("Axis Bank", "Eligible, 77/100", "65%", "700"), ("Aditya Birla Finance", "Conditional, 58/100", "60%", "675")]),
        2, 3),
    "car loan comparison": (_comparison_answer("Car loan", "₹9,50,000", "₹85,000", [
        ("SBI", "Eligible, 88/100", "90%", "700")]), 1, 3),
    "business loan report": (_report_answer("Business loan", "₹35 lakh", "₹2,40,000",
                                            ["Lendingkart", "Tata Capital", "Bajaj Finance", "Kotak Mahindra Bank"]),
                             None, 1),
    "education loan report": (_report_answer("Education loan", "₹18 lakh", "₹95,000", ["Avanse", "Credila"]), None, 1),
    "CE report": (CE, None, 2),
}


def _numbers(text: str):
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _answer_figures(md: str) -> set:
    """Every figure the answer itself states, in its spoken form (the reference: what the checks passed)."""
    return set().union(*(_numbers(v2_words(_spoken_line(line))) for line in md.splitlines()))


@pytest.mark.parametrize("name", list(ANSWERS))
def test_the_summary_says_only_the_answers_own_figures_and_nothing_private(name):
    md, compared, missing = ANSWERS[name]
    s = summary(md)
    assert s and s["summary"] and s["more"] and s["next"] == 0, name
    text = s["text"]
    counts = {str(n) for n in (compared, missing) if n}
    stray = _numbers(text) - _answer_figures(md) - counts
    assert not stray, (name, stray, text)
    for p in PRIVATE:
        assert p not in text, (name, p)
    assert "Customer Profile" not in text and "Net monthly income" not in text
    assert SUMMARY_ASK in text and text.endswith(DISCLAIMER)            # the disclaimer is never dropped
    assert len(text) < len(speech(md, 0, 10_000)["text"]), name           # shorter than saying it all


def test_a_comparison_summary_names_the_lenders_in_the_tables_order_with_their_fit():
    md = ANSWERS["home loan comparison"][0]
    text = summary(md)["text"]
    assert text.startswith("Indicative eligibility: about 45 lakh rupees.")
    assert "I compared 4 lenders." in text
    assert "HDFC Bank is the strongest fit: Eligible, 82 out of 100." in text
    assert "Next best: ICICI Bank: Conditional, 71 out of 100 and Bajaj Housing (NBFC): Conditional, 64 out of 100." in text
    assert "Tata Capital" not in text                                  # only the first three
    assert "3 details are still needed. The first: Existing EMIs." in text
    assert "Property in a gaothan area" in text                        # red flags are always said


def test_a_report_summary_names_its_lenders_and_the_ce_report_its_verdict():
    biz = summary(ANSWERS["business loan report"][0])["text"]
    assert "Suitable lenders: Lendingkart, Tata Capital, Bajaj Finance and 1 more." in biz
    assert "One detail is still needed: Property value." in biz
    ce = summary(CE)["text"]
    assert ce.startswith("Eligible with conditions: the machine's age decides the funding share.")
    assert "Suitable lenders: Tata Capital, Shriram Finance, Mahindra Finance and 1 more." in ce
    assert "2 details are still needed. The first: Valuation report." in ce


def test_short_or_unstructured_answers_are_said_as_before():
    assert summary("HDFC Bank gives up to 80% LTV for home loans. Indicative only.") is None
    long_plain = " ".join(f"Point {i}: the lender checks the applicant's income and the property papers." for i in range(30))
    assert summary(long_plain) is None                                 # long, but not a report or a comparison
    short_report = "### Case summary\nEligible.\n### Missing information\n- PAN\n### Documents required\n- KYC"
    assert summary(short_report) is None                               # a report short enough to say whole


@pytest.mark.parametrize("lang,expect", [
    ("hi", ["मैंने 4 लेंडर्स की तुलना की।", "सबसे अच्छा मेल HDFC Bank है: Eligible, 100 में से 82।", "पूरा जवाब स्क्रीन पर है।"]),
    ("hi-latn", ["Maine 4 lenders ki tulna ki.", "100 mein se 82", "Kya main vistaar se bataun?"]),
    ("mr", ["मी 4 लेंडर्सची तुलना केली.", "100 पैकी 82", "आणि Bajaj Housing (NBFC)", "सविस्तर सांगू का?"]),
    ("mr-latn", ["Mi 4 lenders chi tulna keli.", "Sarvat yogya HDFC Bank aahe", "100 paiki 71 ani Bajaj"]),
])
def test_the_summary_in_hindi_and_marathi(lang, expect):
    text = summary(ANSWERS["home loan comparison"][0], lang)["text"]
    for e in expect:
        assert e in text, (lang, e, text)
    for p in PRIVATE:
        assert p not in text


def test_terms_in_full_the_first_time_and_numbers_for_listening():
    t = v2_words("FOIR is 45 percent. The FOIR cap is 50 percent. LTV up to 80 percent. ABB 2.1 lakh rupees.")
    assert t.count("fixed obligations to income ratio") == 1 and t.startswith("fixed obligations to income ratio, FOIR is")
    assert "loan to value, LTV up to" in t and "average bank balance, ABB" in t
    assert v2_words("The FOIR cap is 50 percent.", said_before="FOIR is 45 percent.") == "The FOIR cap is 50 percent."
    assert v2_words("Average bank balance (ABB): 2 lakh. ABB is fine.").count("average bank balance") == 0
    assert v2_words("Score 82/100, rate 8.5-9.2 percent.") == "Score 82 out of 100, rate 8.5 to 9.2 percent."
    assert v2_words("Score 82/100, rate 8.5-9.2 percent.", "hi") == "Score 100 में से 82, rate 8.5 से 9.2 percent."
    assert v2_words("82/100, 8.5-9.2", "mr") == "100 पैकी 82, 8.5 ते 9.2"
    assert "आय पर तय किस्तों का अनुपात, FOIR" in v2_words("FOIR 40 प्रतिशत", "hi")
    assert v2_words("Dated 12 March 2024, PIN 4 1 1 0 0 1.") == "Dated 12 March 2024, PIN 4 1 1 0 0 1."


def test_whole_answer_reading_keeps_the_disclaimer_and_never_reads_the_profile():
    """Fixed with stage 4 for v1 too: a disclaimer below the bankers table was dropped, and a profile table under a
    bold "Customer Profile" label (not a heading) had its rows read out."""
    md = ANSWERS["home loan comparison"][0]
    full = speech(md, 0, 10_000)["text"]
    assert full.rstrip().endswith(DISCLAIMER) or DISCLAIMER in full
    assert "Net monthly income" not in full and "1.5 lakh rupees a month" in full     # the case line, not the row
    for p in PRIVATE:
        assert p not in full


def test_later_parts_expand_a_term_only_if_not_said_before():
    md = ANSWERS["home loan comparison"][0]
    first = speech(md, 0, 20, v2=True)
    assert "fixed obligations to income ratio, FOIR" in first["text"]
    rest = speech(md, first["next"], 20, v2=True)["text"]
    assert "fixed obligations to income ratio" not in rest


# ------------------------------------------------------------------ the endpoint
@pytest.fixture
def client(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_assistant", "on")
    monkeypatch.setattr(s, "voice_assistant_only", "")
    c, _ = _user(minutes=60)
    return c


def test_the_endpoint_summarises_only_with_voice_v2(client, monkeypatch):
    md = ANSWERS["home loan comparison"][0]
    monkeypatch.setattr(get_settings(), "voice_v2", "on")
    got = client.post("/api/voice/speech", json={"text": md, "summary": True}).json()
    assert got["summary"] is True and "I compared 4 lenders." in got["text"]
    full = client.post("/api/voice/speech", json={"text": md, "start": 0}).json()     # then the whole answer
    assert "summary" not in full and full["text"].startswith("Case summary.")
    monkeypatch.setattr(get_settings(), "voice_v2", "off")
    v1 = client.post("/api/voice/speech", json={"text": md, "summary": True}).json()
    assert "summary" not in v1 and "fixed obligations" not in v1["text"]              # v1 exactly as before
