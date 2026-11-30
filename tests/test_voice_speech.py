"""Voice stage 2 (app/rag/speech_text.py): the spoken version of an answer, the transcript clean-up and the number
read-back. Plain code: no model, no network."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import speech_text as st
from app.rag.speech_text import DISCLAIMER, MORE, clean_transcript, readback, say_amount, speech
from app.services.db import transaction

ANSWER = """### Customer profile
| Field | Value |
|---|---|
| Profile | Salaried |
| Net salary | ₹85,000 / month |

### Eligibility
- Indicative eligibility: **Rs 38,50,000** at 8.5% p.a. over 20 years [S1].
- FOIR after the new EMI: 48% (limit 55%) [S2, S3].
- EMI on ₹40 lakh: ₹34,713 per month. See [the policy](https://example.com/policy) 🙂

### Lender results
| Lender | Status | Why this lender | Conditions to confirm |
|---|---|---|---|
| HDFC Bank | Policy Match | Salary and CIBIL fit | Property legal |
| Bajaj Housing | Conditional Match | FOIR near limit | Co-applicant |
| ICICI Bank | Unverified | Lender rule not loaded | - |

### Red flags
- 3 enquiries in the last month.
- Salary credited by IMPS, not NEFT.

### Thane bankers and UM codes
| # | Lender | Banker / RM | Contact | UM code |
|---|---|---|---|---|
| 1 | HDFC Bank | Ramesh K | 9876543210 | UMHL001 |

### Missing information
- Property market value.
- Co-applicant income.

Indicative only. Not a sanction. The lender makes the final decision.
"""


def _all_parts(md, seconds=20):
    parts, start = [], 0
    while True:
        p = speech(md, start, seconds)
        parts.append(p)
        if not p["more"]:
            return parts
        start = p["next"]


# ------------------------------------------------------------------ numbers
@pytest.mark.parametrize("n, said", [(999, "999"), (12_500, "12,500"), (85_000, "85 thousand"), (1e5, "1 lakh"),
                                     (25e5, "25 lakh"), (38.5e5, "38.5 lakh"), (1.2e7, "1.2 crore"),
                                     (12_345_678, "1.23 crore"), (-5e5, "minus 5 lakh")])
def test_indian_amounts(n, said):
    assert say_amount(n) == said


def test_money_percent_dates_pin_and_symbols_are_words():
    said = speech("- Loan Rs 12,50,000 at 8.5% p.a.\n- Top-up ₹1.2 cr, margin INR 45k.\n- Disbursal 2026-03-15, "
                  "PIN 400601, FOIR ≤ 55%, DSCR ~1.5x.\n- Rent 25,00,000 / year.")["text"]
    for part in ("12.5 lakh rupees", "8.5 percent a year", "1.2 crore rupees", "45 thousand rupees", "15 March 2026",
                 "PIN 4 0 0 6 0 1", "up to 55 percent", "about 1.5 times", "25 lakh a year"):
        assert part in said, (part, said)
    assert not any(ch in said for ch in "₹%≤~*|#")


def test_full_width_citations_from_the_model_are_not_spoken():
    """Seen in the stage 4 latency run: gpt-oss cites as 【S1】."""
    said = speech("Maximum LTV: 80% (up to ₹30 lakh)【S1】; above that 75%【S1†L3】.")["text"]
    assert said == "Maximum LTV: 80 percent (up to 30 lakh rupees); above that 75 percent."


def test_a_grouped_figure_before_a_comma_is_said_in_lakh():
    """Seen in the stage 5 e2e run: "takes home 1,50,000, wants ..." was left as digits."""
    assert speech("Takes home 1,50,000, wants 45 lakh.")["text"] == "Takes home 1.5 lakh, wants 45 lakh."
    assert speech("Turnover 2,50,00,000; profit 18,00,000.")["text"] == "Turnover 2.5 crore; profit 18 lakh."


def test_citations_links_emoji_and_markdown_are_not_spoken():
    said = speech(ANSWER)["text"]
    for gone in ("[S1]", "S2", "https://", "🙂", "**", "###", "|"):
        assert gone not in said
    assert "See the policy" in said                       # a link's own words stay
    assert "20 years." in said                            # no stray space where a citation was


# ------------------------------------------------------------------ tables and screen-only sections
def test_lender_table_is_summarised_by_status():
    said = speech(ANSWER, seconds=120)["text"]
    assert "Policy Match: HDFC Bank. Conditional Match: Bajaj Housing. Unverified: ICICI Bank. Details are on screen." \
        in said
    assert "Salary and CIBIL fit" not in said             # cells are never read one by one


def test_many_lenders_in_one_status_are_counted():
    rows = "\n".join(f"| Lender {i} | Not Suitable | x |" for i in range(5))
    said = speech(f"| Lender | Status | Reason |\n|---|---|---|\n| A | Policy Match | y |\n{rows}")["text"]
    assert "Policy Match: A." in said and "Not Suitable: 5 lenders." in said


def test_banker_contacts_phone_numbers_and_um_codes_are_never_spoken():
    whole = " ".join(p["text"] for p in _all_parts(ANSWER))
    assert "Banker contacts are on screen." in whole
    for gone in ("9876543210", "9 8 7 6", "Ramesh", "UMHL001", "UM code"):
        assert gone not in whole
    assert "the number on screen" in speech("Call the RM on 9876543210 today.")["text"]


def test_other_tables_point_to_the_screen():
    assert "The details are on screen." in speech(ANSWER, seconds=120)["text"]


BANK = """### Banking summary
| Metric | Value |
|---|---:|
| Account holder name | Rahul Test |
| Account number | 50100123456789 |
| Average bank balance (daily) | ₹2,45,000 |
| Total credits (6 months) | ₹18,60,000 |
| Cheque bounces | 2 |

### Month-wise banking
| Month | Credits | Debits | Closing |
|---|---:|---:|---:|
| Apr | ₹3,10,000 | ₹2,90,000 | ₹1,20,000 |
| May | ₹2,95,000 | ₹3,05,000 | ₹1,10,000 |

### Points to check
- Two inward cheque returns in June.
- Cash deposits of ₹4,00,000 just before the statement end.
"""


def test_document_chat_headline_figures_are_said_and_private_rows_are_not():
    said = speech(BANK, seconds=120)["text"]
    assert ("Average bank balance (daily): 2.45 lakh rupees. Total credits (6 months): 18.6 lakh rupees. "
            "Cheque bounces: 2.") in said
    for private in ("Rahul", "50100123456789", "Account"):
        assert private not in said
    assert "Month-wise banking. The details are on screen." in said            # a wide table: pointed to


def test_points_to_check_are_never_cut():
    first = speech(BANK, seconds=5)
    assert "Two inward cheque returns in June." in first["text"]
    assert "Cash deposits of 4 lakh rupees just before the statement end." in first["text"]


def test_a_customer_profile_table_is_not_read_out():
    md = "### Customer profile\n| Field | Value |\n|---|---|\n| Net salary | ₹85,000 |\n| CIBIL | 780 |"
    assert speech(md)["text"] == "Customer profile. The details are on screen."


def test_code_blocks_are_not_spoken():
    assert speech("Before.\n```\nsecret_formula = 1\n```\nAfter.")["text"] == "Before. After."


# ------------------------------------------------------------------ length, must-keep and the disclaimer
def test_first_part_is_about_twenty_seconds_then_more():
    md = " ".join(f"Sentence number {i} says something plain." for i in range(40))   # nothing must be kept
    first = speech(md)
    assert first["more"] and first["text"].endswith(MORE)
    spoken = first["text"].replace(" " + MORE, "")
    longest = max(len(f"Sentence number {i} says something plain.") for i in range(40))
    assert 20 * st.CHARS_PER_SECOND - longest <= len(spoken) <= 20 * st.CHARS_PER_SECOND   # whole sentences only
    assert speech(ANSWER)["text"].endswith(MORE)


def test_red_flags_and_unverified_are_said_even_after_the_cut():
    first = speech(ANSWER, seconds=5)                     # a cut long before the red flags
    for kept in ("Red flags.", "3 enquiries in the last month.", "Salary credited by IMPS, not NEFT.",
                 "Unverified: ICICI Bank."):
        assert kept in first["text"], kept
    assert "lender rule not loaded" in speech("Note.\n" + "Filler sentence here. " * 40 +
                                              "\nICICI: lender rule not loaded.", seconds=5)["text"].lower()


def test_disclaimer_once_at_the_end_of_the_first_part_only():
    parts = _all_parts(ANSWER, seconds=5)
    assert len(parts) > 1
    assert parts[0]["text"].count(DISCLAIMER) == 1
    assert parts[0]["text"].replace(" " + MORE, "").endswith(DISCLAIMER)
    later = " ".join(p["text"] for p in parts[1:])
    assert "Indicative only" not in later and "final decision" not in later and "sanction" not in later


def test_parts_cover_every_sentence_once():
    parts = _all_parts(ANSWER, seconds=5)
    whole = " ".join(p["text"].replace(MORE, "") for p in parts)
    for s in ("Eligibility.", "Missing information.", "Property market value.", "Co-applicant income."):
        assert whole.count(s) == 1, s
    assert whole.count("3 enquiries in the last month.") == 1          # a must-keep is not repeated later
    assert not parts[-1]["more"] and parts[-1]["next"] == parts[-1]["total"]


def test_no_disclaimer_is_added_to_an_answer_without_one():
    assert DISCLAIMER not in speech("HDFC allows FOIR up to 55%.")["text"]


def test_empty_and_hinglish_answers():
    assert speech("")["text"] == "" and speech("")["more"] is False
    assert speech("Bajaj ka FOIR 55% tak allowed hai.")["text"] == "Bajaj ka FOIR 55 percent tak allowed hai."


# ------------------------------------------------------------------ transcripts
def test_dollars_are_removed_from_what_was_heard():
    assert clean_transcript("Salary $85,000 and loan $40,000 USD")[0] == "Salary 85,000 and loan 40,000"
    assert clean_transcript("  Net salary 45,000  ") == ("Net salary 45,000", None)


@pytest.mark.parametrize("heard", ["बाजाज का FOIR कितना है", "کسٹمر کا سینری پچاس ہزار"])
def test_non_roman_script_is_flagged(heard):
    assert clean_transcript(heard)[1] == "script"


# ------------------------------------------------------------------ read-back
@pytest.mark.parametrize("kind, heard, value, say", [
    ("money", "Net salary is 45,000 per month.", "45,000", "I heard 45 thousand rupees. Correct?"),
    ("money", "25,00,000", "25,00,000", "I heard 25 lakh rupees. Correct?"),
    ("money", "1.2 crore", "1,20,00,000", "I heard 1.2 crore rupees. Correct?"),
    ("money", "$40,000", "40,000", "I heard 40 thousand rupees. Correct?"),
    ("pin", "400 601", "400601", "I heard PIN code 4 0 0 6 0 1. Correct?"),
    ("mobile", "98765 43210", "9876543210", "I heard mobile number 9 8 7 6 5 4 3 2 1 0. Correct?"),
    ("cibil", "742", "742", "I heard CIBIL 742. Correct?"),
    ("cibil", "not checked", "Not Checked", "I heard: CIBIL not checked. Correct?"),
    ("money_dk", "pata nahi", "Do Not Know", "I heard: do not know. Correct?"),
    ("count_dk", "I don't know", "Do Not Know", "I heard: do not know. Correct?"),
    ("age", "38 years", "38", "I heard 38 years. Correct?"),
    ("months", "60", "60", "I heard 60 months. Correct?"),
    ("percent", "8.5", "8.5", "I heard 8.5 percent. Correct?"),
    ("money_list", "40 lakh / 45 lakh", "40,00,000 / 45,00,000", "I heard 40 lakh, 45 lakh rupees. Correct?"),
])
def test_numbers_are_read_back_before_they_are_sent(kind, heard, value, say):
    r = readback(heard, {"kind": kind, "key": "x"})
    assert (r["value"], r["say"], r["confirm"], r["problem"]) == (value, say, True, None)


@pytest.mark.parametrize("n, written", [(999, "999"), (85_000, "85,000"), (4_500_000, "45,00,000"),
                                        (12_345_678, "1,23,45,678"), (1_000_000_000, "1,00,00,00,000"),
                                        (12_500.5, "12,500.5")])
def test_amounts_are_sent_exact_in_indian_digits(n, written):
    from app.rag.eligibility import num
    assert st.indian_digits(n) == written
    assert num(written) == n                              # what is sent parses back to the very same amount


def test_a_sentence_with_a_figure_is_confirmed_whole():
    r = readback("Salaried, 38, takes home 85,000, wants 40 lakh for a resale flat in Thane", {"kind": "sentence"})
    assert r["confirm"] and r["value"].startswith("Salaried, 38")
    assert r["say"] == ("I heard: Salaried, 38, takes home 85,000, wants 40 lakh for a resale flat in Thane. "
                        "Correct?")                       # under a lakh, a bare figure stays digits (voices read it)
    plain = readback("Which lenders fund resale flats in Thane?", {"kind": "sentence"})
    assert (plain["confirm"], plain["say"], plain["value"]) == (False, "", "Which lenders fund resale flats in Thane?")


def test_do_not_know_only_where_the_question_offers_it():
    assert readback("pata nahi", {"kind": "money", "key": "net_salary"})["problem"] == "unclear"


@pytest.mark.parametrize("kind, heard", [("pin", "4006"), ("mobile", "98765"), ("money", "something"), ("age", "")])
def test_unclear_answers_ask_again(kind, heard):
    r = readback(heard, {"kind": kind, "key": "x"})
    assert r["value"] is None and r["problem"] == "unclear" and r["confirm"] is False


def test_hindi_and_marathi_number_words_are_read_back_before_they_are_sent():
    """Since multilingual Stage 1: "pachchees lakh" is 25 lakh (was "unclear"); still confirmed by voice first."""
    r = readback("pachchees lakh", {"kind": "money", "key": "loan_amount"})
    assert (r["value"], r["confirm"], r["problem"]) == ("25,00,000", True, None) and "25 lakh" in r["say"]


def test_words_and_options_go_to_the_server_unchanged():
    for kind in ("choice", "multi", "text"):
        r = readback("Salaried", {"kind": kind, "key": "profile", "options": ["Salaried", "Self-employed"]})
        assert (r["value"], r["confirm"]) == ("Salaried", False)


def test_a_wrong_script_is_never_sent():
    r = readback("पचास हज़ार", {"kind": "money", "key": "net_salary"})
    assert r["value"] is None and r["problem"] == "script"


def test_loan_amount_far_outside_the_range_is_called_out():
    r = readback("25 crore", {"kind": "money", "key": "loan_amount"}, "Personal Loan")
    assert r["say"] == "I heard 25 crore rupees. That is far outside the usual range for a Personal Loan. Correct?"
    assert "far outside" not in readback("25 lakh", {"kind": "money", "key": "loan_amount"}, "Personal Loan")["say"]


# ------------------------------------------------------------------ routes
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_assistant", "on")
    c = TestClient(app)
    for _ in range(3):
        u = c.post("/api/auth/register", json={"email": f"vs-{uuid.uuid4().hex[:8]}@example.com", "name": "V",
                                               "password": "correct-horse"}).json()["user"]
        if u["role"] != "admin":
            return c, u
    return c, u


def test_routes_cost_nothing_and_follow_the_switch(client, monkeypatch):
    c, u = client
    r = c.post("/api/voice/speech", json={"text": ANSWER})
    assert r.status_code == 200 and r.json()["more"] is True
    r = c.post("/api/voice/readback", json={"text": "45,000", "question": {"kind": "money", "key": "net_salary"}})
    assert r.json()["value"] == "45,000"
    with transaction() as db:
        assert not db.execute("SELECT 1 FROM usage_ledger WHERE user_id=?", (u["id"],)).fetchall()
    monkeypatch.setattr(get_settings(), "voice_assistant", "off")
    assert c.post("/api/voice/speech", json={"text": "x"}).status_code == 404
    assert c.post("/api/voice/readback", json={"text": "x", "question": {}}).status_code == 404

def test_a_spoken_correction_keeps_the_figure_said_last():
    """"25 lakh nahi, 45 lakh": since Hindi number words are read (MULTILINGUAL), both are figures; the last wins."""
    q = {"kind": "money", "key": "loan_amount"}
    for said in ("pachchees lakh nahi, 45 lakh", "not 25 lakh, 45 lakh", "25 lakh sorry 45 lakh", "no, 45 lakh",
                 "पच्चीस लाख नहीं, 45 lakh"):
        r = readback(said, q, "Home Loan", "hi")
        assert r["value"] == "45,00,000" and "45" in r["say"], (said, r)
    for said, value in (("1 cr 20 lakh", "1,20,00,000"), ("5 lakh 50 thousand", "5,50,000"), ("45 lakh", "45,00,000")):
        assert readback(said, q, "Home Loan")["value"] == value
    assert readback("35 nahi 36", {"kind": "age", "key": "age"})["value"] == "36"
    assert readback("no emi", {"kind": "money", "key": "emi"})["value"] is None
