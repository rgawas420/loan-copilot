"""Stage 1 of the new questionnaire (NEW_QUESTIONNAIRE_PROMPT.md): the category registry and its selection engine
(app/rag/category_flow.py). A made-up category with a branch, registered for these tests only, is walked through the
real questionnaire code: PDF order with no reordering, branch sections, "Section · n of N" headings, the fixed
profile, derived answers, saved cases' old keys carried over, and nothing changed with the switch off."""
import pytest

from app.core.config import get_settings
from app.rag import category_flow as cflow
from app.rag import questionnaire as qn
from app.rag.question_spec import Q, YND

LT = "LRD"                                      # any questionnaire loan type; replaced by the test category


def _is(key, *values):
    return lambda c: c.get(key) in values


def _derive(c):
    """Net rent = base rent − deductions, only when both are given."""
    rent, deduct = qn_num(c.get("base_rent")), qn_num(c.get("deductions"))
    if rent is not None and deduct is not None:
        c["monthly_rent"] = str(int(rent - deduct))
    else:
        c.pop("monthly_rent", None)
    return c


TEST = cflow.Category(
    loan_type=LT,
    profile="Self-Employed Business",
    sections=[
        cflow.Section("customer", "Customer", [
            cflow.Step(1, "Name", [Q("name", "What is the borrower's name?")]),
            cflow.Step(2, "Credit record", [Q("overdue", "Any current overdue?", YND),
                                            Q("settled", "Ever settled or written off?", YND)]),
            cflow.Step(3, "Main promoter", [Q("age", "What is the main promoter's age?"),
                                            Q("pin", "What is the main promoter's home PIN code?"),
                                            Q("existing_emi", "What is the total monthly EMI?")])]),
        cflow.Section("common", "Common questions", [
            cflow.Step(1, "Requirement", [Q("lrd_kind", "Fresh, transfer or top-up?", ["Fresh", "Balance transfer"]),
                                          Q("loan_amount", "How much is needed?")]),
            cflow.Step(2, "Rent", [Q("base_rent", "What is the monthly base rent?", kind="money"),
                                   Q("deductions", "How much is deducted each month?", kind="money")]),
            cflow.Step(3, "Credit", [Q("cibil", "What is the CIBIL score?")])]),
        cflow.Section("BT", "B. Balance transfer", [
            cflow.Step(1, "Current lender", [Q("bt_outstanding", "What is the current outstanding?")]),
            cflow.Step(2, "Top-up", [Q("bt_topup", "How much top-up?"),
                                     Q("bt_topup_purpose", "For what?", when=lambda c: (qn_num(c.get("bt_topup")) or 0) > 0,
                                       kind="text")])],
            when=_is("lrd_kind", "Balance transfer")),
        cflow.Section("checks", "Checking points", [
            cflow.Step(1, "Enquiries in 6 months", [Q("enquiries_6m", "How many enquiries in 6 months?", kind="count_dk")])]),
    ],
    min_keys=["base_rent", "bt_outstanding"],
    labels={"lrd_kind": "LRD request", "base_rent": "Base rent"},
    personal_keys={"tenant_x"}, derived_keys={"monthly_rent"}, derive=_derive,
    key_map={"rent_old": "base_rent"},
)


def qn_num(v):
    from app.rag.eligibility import num
    return num(v)


@pytest.fixture
def registered(monkeypatch):
    monkeypatch.setitem(cflow.REGISTRY, LT, TEST)
    yield


@pytest.fixture
def on(monkeypatch, registered):
    monkeypatch.setattr(get_settings(), "new_questionnaire", "on")


def walk(answers, limit=60):
    case, asked, heads = {}, [], []
    for _ in range(limit):
        q = qn.next_question(case)
        if q is None:
            return case, asked, heads
        p = qn.question_payload(q, case)
        heads.append((p.get("checkpoint") or {}).get("heading", ""))
        v = answers.get(q.key) or (q.options[0] if q.options else "1")
        new, err = qn.apply_answer(case, q.key, v)
        if isinstance(err, qn.NeedsConfirm):
            new, err = qn.apply_answer(case, q.key, v, confirm=True)
        assert err is None, (q.key, v, err)
        case = new
        asked.append(q.key)
    raise AssertionError("the flow did not finish")


ANSWERS = {"loan_type": LT, "name": "Test Owner", "overdue": "No", "settled": "No", "age": "45", "pin": "411001",
           "existing_emi": "20000", "lrd_kind": "Fresh",
           "loan_amount": "2 cr", "base_rent": "3 lakh", "deductions": "30000", "cibil": "760", "enquiries_6m": "2",
           "bt_outstanding": "1 cr", "bt_topup": "20 lakh", "bt_topup_purpose": "Fit-out"}


def test_the_sections_are_asked_in_pdf_order_with_nothing_reordered(on):
    case, asked, heads = walk(ANSWERS)
    assert asked == ["loan_type", "name", "overdue", "settled", "age", "pin", "existing_emi", "lrd_kind", "loan_amount",
                     "base_rent", "deductions", "cibil", "enquiries_6m"]
    assert heads[1] == "Customer · 1 of 3 · Name"
    assert heads[7] == heads[8] == "Common questions · 1 of 3 · Requirement"
    assert heads[-1] == "Checking points · 1 of 1 · Enquiries in 6 months"
    assert heads[0] == ""                                                   # the loan-type question has none


def test_a_branch_section_is_asked_only_when_its_answer_says_so(on):
    _, asked, heads = walk({**ANSWERS, "lrd_kind": "Balance transfer"})
    assert asked[asked.index("cibil") + 1:] == ["bt_outstanding", "bt_topup", "bt_topup_purpose", "enquiries_6m"]
    assert "B. Balance transfer · 2 of 2 · Top-up" in heads
    _, asked, _ = walk({**ANSWERS, "lrd_kind": "Balance transfer", "bt_topup": "0"})
    assert "bt_topup_purpose" not in asked                                  # a question's own branch


def test_the_checkpoint_switch_does_not_reorder_a_category(on, monkeypatch):
    monkeypatch.setattr(get_settings(), "loan_checklist", "on")
    _, asked, heads = walk(ANSWERS)
    assert asked[:4] == ["loan_type", "name", "overdue", "settled"]
    assert not any(" of 21 · " in h for h in heads)


def test_the_matching_minimum_is_required_of_every_category(on):
    case = {"loan_type": LT, "name": "Test Owner"}
    ok, msg = qn.enough_info(case)
    assert not ok and "Age" in msg and "PIN code" in msg                  # MIN_COMMON applies to categories too


def test_profile_is_fixed_and_derived_answers_are_kept(on):
    case, _, _ = walk(ANSWERS)
    assert case["profile"] == "Self-Employed Business"
    assert case["monthly_rent"] == "270000"                                 # 3 lakh − 30,000
    assert qn.intake_complete(case)[0]


def test_changing_the_branch_drops_the_other_branchs_answers(on):
    case, _, _ = walk({**ANSWERS, "lrd_kind": "Balance transfer"})
    assert case["bt_outstanding"]
    case, err = qn.apply_answer(case, "lrd_kind", "Fresh")
    assert err is None and "bt_outstanding" not in case and "bt_topup" not in case


def test_needed_to_match_lenders_follows_the_branch(on):
    fresh = {"loan_type": LT, "lrd_kind": "Fresh"}
    assert "base_rent" in qn.critical_keys(fresh) and "bt_outstanding" not in qn.critical_keys(fresh)
    assert "bt_outstanding" in qn.critical_keys({"loan_type": LT, "lrd_kind": "Balance transfer"})
    assert set(qn.MIN_COMMON) <= set(qn.critical_keys(fresh))


def test_a_saved_case_keeps_an_old_keys_answer_and_is_asked_only_whats_left(on):
    old = {"loan_type": LT, "name": "Test Owner", "overdue": "No", "settled": "No", "age": "45", "pin": "411001",
           "existing_emi": "0", "rent_old": "4 lakh", "cibil": "750"}
    case = qn.prune_case(old)
    assert case["base_rent"] == "4 lakh" and "rent_old" not in case
    assert qn.next_question(case).key == "lrd_kind"                         # the first question it has not answered
    left = qn.unanswered(case)
    assert "base_rent" not in left and "cibil" not in left and "lrd_kind" in left
    kept = qn.prune_case({**old, "base_rent": "5 lakh"})                    # the new key's own answer wins
    assert kept["base_rent"] == "5 lakh"


def test_labels_and_the_free_text_field_list(on):
    assert qn.label_of("lrd_kind") == "LRD request"
    assert "lrd_kind:" in qn.field_catalogue(LT)                           # the category's own short list
    assert "lrd_kind:" not in qn.field_catalogue()                         # type unknown: the list as before


def test_another_loan_type_keeps_the_old_flow_while_its_category_is_not_built(on):
    case = {"loan_type": "Other"}                                            # no PDF section (decision 4)
    assert not cflow.applies(case)
    get_settings().new_questionnaire = "off"
    before = [q.key for q in qn.applicable(case)]
    get_settings().new_questionnaire = "on"
    assert [q.key for q in qn.applicable(case)] == before                    # its old flow, unchanged


def test_with_the_switch_off_nothing_changes(registered):
    assert not cflow.is_on()
    case = {"loan_type": LT}
    with_registry = [q.key for q in qn.applicable(case)]
    cflow.REGISTRY.pop(LT)
    without = [q.key for q in qn.applicable(case)]
    cflow.REGISTRY[LT] = TEST
    assert with_registry == without and "lrd_kind" not in with_registry
    assert "lrd_kind:" not in qn.field_catalogue(LT)


def test_a_key_asked_twice_in_one_section_is_refused():
    with pytest.raises(ValueError, match="asked twice"):
        cflow.register(cflow.Category("X", [cflow.Section("s", "S", [cflow.Step(1, "a", [Q("cibil", "?")]),
                                                                     cflow.Step(2, "b", [Q("cibil", "?")])])]))


def test_the_api_serves_the_category_flow_with_the_switch_on(on):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    assert client.get("/api/health").json()["new_questionnaire"] is True
    r = client.post("/api/questionnaire/next", json={"case": {"loan_type": LT}}).json()
    assert r["question"]["key"] == "name"
    assert r["question"]["checkpoint"] == {"id": "customer-1", "heading": "Customer · 1 of 3 · Name"}
    r = client.post("/api/questionnaire/answer", json={"case": {"loan_type": LT}, "key": "name", "value": "Test Owner"})
    assert r.status_code == 200 and r.json()["question"]["key"] == "overdue"
