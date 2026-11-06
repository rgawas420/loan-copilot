"""Response Instructions (app/intelligence/instructions.py): which rule presents an answer, where its text goes, that
seeds change nothing, that follow-ups survive a template, and that a rule never changes the app's own figures."""
import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document

import app.rag.bankers as bankers
import app.rag.chat as chat
import app.rag.retrieval as retrieval
from app.core.config import get_settings
from app.intelligence import context, instructions as ins, rule_store as store
from app.main import app
from app.rag import followup
from app.services import accounts, db
from tests.test_chat_stream import DOCS, FakeLLM, _events, _kb, _user
from tests.test_doc_chat_answer import _ask, _setup, isolated  # noqa: F401  (isolated: autouse fixture)
from tests.test_profile import AUG, FIELDS, PROFILE_Q, _match, _profile

BASE = "/api/admin/ai-rules"
WORDING = "Open with one line on repayment capacity."


@pytest.fixture(autouse=True)
def empty():
    store.init_db()
    with db.read() as c:
        for t in ("ai_rules", "ai_rule_versions", "ai_rule_events"):
            c.execute(f"DELETE FROM {t}")
    yield


def _mode(monkeypatch, value):
    monkeypatch.setattr(get_settings(), "ai_engine", value)


def _live(name="Rule", priority=100, instructions=WORDING, sections=(), **conditions):
    r = store.create("response", name, {"conditions": conditions, "instructions": instructions,
                                        "required_sections": list(sections), "priority": priority}, "a@b.c")
    return store.publish(r["id"], 1, 1, "a@b.c")


def _rule(name, version=1, priority=100, **conditions):
    cond = {k: conditions.get(k, []) for k, _ in ins.DIMENSIONS}
    return {"id": name, "name": name, "version": version, "spec": {"conditions": cond, "priority": priority}}


TURN = ins.Turn("new_chat", context.CUSTOMER_CASE, "Home Loan", "Salaried")


def test_no_rule_matches_a_turn_it_is_not_for():
    assert ins.choose(TURN, [_rule("a", products=["LAP"])])[0] is None
    assert ins.choose(TURN, [_rule("a", chat_types=["document_chat"])])[0] is None
    assert ins.choose(ins.Turn("new_chat", "policy_question"), [_rule("a", products=["Home Loan"])])[0] is None   # unknown


def test_a_rule_with_no_conditions_is_global():
    assert ins.choose(TURN, [_rule("all")])[0]["name"] == "all"


def test_the_most_specific_rule_wins_even_over_a_higher_priority():
    win, others = ins.choose(TURN, [_rule("wide", priority=900, products=["Home Loan"]),
                                    _rule("narrow", priority=1, products=["Home Loan"], intents=[context.CUSTOMER_CASE])])
    assert win["name"] == "narrow" and [o["name"] for o in others] == ["wide"]


def test_equally_specific_rules_follow_the_fixed_order_of_conditions():
    win, _ = ins.choose(TURN, [_rule("profile", priority=900, customer_profiles=["Salaried"]),
                               _rule("intent", priority=800, intents=[context.CUSTOMER_CASE]),
                               _rule("product", priority=700, products=["Home Loan"]),
                               _rule("chat", priority=600, chat_types=["new_chat"])])
    assert win["name"] == "chat"


def test_then_priority_then_the_newest_version():
    a, b = _rule("a", priority=5, products=["Home Loan"]), _rule("b", priority=9, products=["Home Loan"])
    assert ins.choose(TURN, [a, b])[0]["name"] == "b"
    old, new = _rule("old", version=1, products=["Home Loan"]), _rule("new", version=4, products=["Home Loan"])
    assert ins.choose(TURN, [old, new])[0]["name"] == "new"


def test_the_same_turn_always_gets_the_same_rule_whatever_the_order():
    rules = [_rule(n, products=["Home Loan"]) for n in "abcdef"]
    assert {ins.choose(TURN, list(reversed(rules)))[0]["name"], ins.choose(TURN, rules)[0]["name"]} == {"f"}


@pytest.mark.parametrize("mode", ["off", "shadow"])
def test_only_on_reads_rules(monkeypatch, mode):
    _mode(monkeypatch, mode)
    monkeypatch.setattr(store, "in_force", lambda *a: pytest.fail("rules read while not on"))
    assert ins.for_turn(TURN) is None and ins.signature() == ""


def test_a_failure_here_leaves_the_answer_without_a_rule(monkeypatch):
    _mode(monkeypatch, "on")

    def boom(*a):
        raise RuntimeError("db down")
    monkeypatch.setattr(store, "in_force", boom)
    assert ins.for_turn(TURN) is None and ins.signature() == ""


def _prompt(monkeypatch, question="Axis home loan code?"):
    """What the model is sent, and what the partner gets (without the usage event)."""
    llm = FakeLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    _kb(monkeypatch, DOCS)
    c, _ = _user()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": question})
    assert r.status_code == 200
    return llm.prompts[0], [(k, p) for k, p in _events(r.text) if k not in ("usage", "sources")]


def test_a_published_rule_reaches_the_model_after_the_fixed_rules_only_when_on(monkeypatch):
    _live(chat_types=["new_chat"])
    _mode(monkeypatch, "shadow")
    assert WORDING not in _prompt(monkeypatch)[0]
    _mode(monkeypatch, "on")
    prompt = _prompt(monkeypatch)[0]
    assert WORDING in prompt and prompt.index("Do not add a \"Sources\" section") < prompt.index("ADMIN PRESENTATION RULES")
    assert "Every rule above still applies" in prompt and prompt.index("ADMIN PRESENTATION") < prompt.index(WORDING)


def test_with_no_rule_on_changes_nothing(monkeypatch):
    _mode(monkeypatch, "off")
    off = _prompt(monkeypatch)
    _mode(monkeypatch, "on")
    prompt, events = _prompt(monkeypatch)
    plain = [(k, {x: y for x, y in p.items() if x != "verification"}) if k == "state" else (k, p) for k, p in events]
    assert (prompt, plain) == off               # on adds the verification status, and nothing else


def test_a_draft_or_a_deactivated_rule_reaches_no_answer(monkeypatch):
    _mode(monkeypatch, "on")
    store.create("response", "Draft", {"instructions": WORDING}, "a@b.c")
    assert WORDING not in _prompt(monkeypatch)[0]
    r = _live("Live", chat_types=["new_chat"])
    assert WORDING in _prompt(monkeypatch)[0]
    store.deactivate(r["id"], "a@b.c")
    assert WORDING not in _prompt(monkeypatch)[0]


def test_the_rule_used_is_in_the_trace_with_what_lost(monkeypatch):
    _mode(monkeypatch, "on")
    wide = _live("Wide", instructions="Be brief.", chat_types=["new_chat"])
    narrow = _live("Narrow", chat_types=["new_chat"], products=["Home Loan"])
    turn = ins.for_turn(ins.Turn("new_chat", context.POLICY_QUESTION, "Home Loan"))
    assert turn.trace()["rule_versions"] == {narrow["id"]: 1} and "Wide" in turn.resolutions[0]
    assert wide["id"] not in turn.trace()["rule_versions"]


def test_every_seed_is_todays_layout_and_adds_nothing_to_the_prompt():
    seeds = ins.seeds()
    assert {s["spec"]["conditions"]["intents"][0] for s in seeds} == {
        context.CUSTOMER_CASE, context.STATEMENT, context.FINANCIALS, context.GST}
    layouts = ins.built_in_layouts()
    assert layouts[context.CUSTOMER_CASE][0] == "Case summary" and len(layouts[context.CUSTOMER_CASE]) == 7
    assert "Sources and verification status" in layouts[context.CUSTOMER_CASE]
    for s in seeds:
        spec = store._parse("response", s["spec"])
        assert ins._text(spec, spec["conditions"]["intents"][0]) == ""


def test_seeds_are_created_as_drafts_once(monkeypatch):
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    made = c.post(f"{BASE}/seed").json()["created"]
    assert len(made) == 4 and c.post(f"{BASE}/seed").json()["created"] == []
    assert {r["status"] for r in c.get(BASE).json()["rules"]} == {"draft"}
    assert store.in_force("response") == []


def _profile_prompt(monkeypatch, llm_text=None):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(DOCS[0], 0.8)])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(bankers, "find", lambda *a, **k: _match([
        (AUG, "Lender Name: Axis Bank | Type of Loan: Home Loan | City*: Pune | Bank/ NBFC RM Name: Ajit | "
              "Bank/ NBFC RM Contact No: 8983240885")]))
    return chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=_profile())


def test_publishing_the_customer_case_seed_leaves_the_prompt_as_it_is(monkeypatch):
    _mode(monkeypatch, "on")
    before = _profile_prompt(monkeypatch).messages
    seed = next(s for s in ins.seeds() if s["spec"]["conditions"]["intents"] == [context.CUSTOMER_CASE])
    r = store.create("response", seed["name"], seed["spec"], "a@b.c")
    store.publish(r["id"], 1, 1, "a@b.c")
    after = _profile_prompt(monkeypatch)
    assert [m.content for m in after.messages] == [m.content for m in before]
    assert after.instructions is not None and after.instructions.version == 1     # applied, and recorded


def test_a_template_changes_the_prompt_not_the_apps_figures(monkeypatch):
    _mode(monkeypatch, "on")
    before = _profile_prompt(monkeypatch)
    _live(intents=[context.CUSTOMER_CASE], sections=["Suitable lenders", "Eligibility calculation"])
    after = _profile_prompt(monkeypatch)
    assert after.messages[0].content != before.messages[0].content
    assert "- Suitable lenders\n- Eligibility calculation" in after.messages[0].content
    assert "\"**Customer Profile**\"" in after.messages[0].content.split("ADMIN PRESENTATION RULES")[1]
    assert after.messages[1].content == before.messages[1].content               # the same data, the same figures
    assert after.profile.calc == before.profile.calc
    assert [r["outcome"] for r in after.profile.eligibility] == [r["outcome"] for r in before.profile.eligibility]


def test_follow_ups_still_work_when_a_template_lost_the_tables(monkeypatch):
    _mode(monkeypatch, "on")
    _live(intents=[context.CUSTOMER_CASE], instructions="Keep it short.")
    prep = _profile_prompt(monkeypatch)
    assert prep.instructions is not None
    short = "**Indicative eligibility: about ₹90 lakh**\n\nApproach the lenders below."
    assert followup.read_table(short) is None and followup.read_lenders(short)[0] == []
    kept = prep.anchored(short)
    assert kept.startswith(short)
    fields, _ = followup.read_table(kept)
    assert fields["monthly_income"] == FIELDS["monthly_income"]
    assert followup.read_lenders(kept)[0] == ["Axis Bank"]


def test_an_answer_that_kept_the_tables_is_left_alone(monkeypatch):
    _mode(monkeypatch, "on")
    _live(intents=[context.CUSTOMER_CASE], instructions="Keep it short.")
    prep = _profile_prompt(monkeypatch)
    once = prep.anchored("Short answer.")
    assert prep.anchored(once) == once


def test_without_a_rule_nothing_is_added_to_an_answer(monkeypatch):
    _mode(monkeypatch, "on")
    prep = _profile_prompt(monkeypatch)
    assert prep.instructions is None and prep.anchored("Short answer.") == "Short answer."


def test_a_rule_never_reaches_an_answer_the_app_writes(monkeypatch):
    _mode(monkeypatch, "on")
    _live(instructions="Add a closing line.")
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": FakeLLM())
    c, _ = _user()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": "hi"})
    assert "closing line" not in r.text
    with_rm = {"loan_type": "Home Loan"}
    p = _profile()
    p.fields = with_rm
    prep = chat.Prepared("kb", PROFILE_Q, {}, {}, None, [], [], "", use_llm=False, profile=p)
    assert prep.direct and prep.instructions is None


def test_an_intent_no_model_writes_cannot_carry_a_rule():
    with pytest.raises(store.RuleError):
        store.create("response", "Web", {"instructions": WORDING, "conditions": {"intents": [context.WEB]}}, "a@b.c")


def test_the_catalogue_tells_the_admin_what_rules_cannot_reach():
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    cat = c.get(f"{BASE}/catalogue").json()
    assert "Banker-only lists" in cat["fixed_by_app"] and cat["built_in_layouts"][context.CUSTOMER_CASE]


# ------------------------------------------------------------------ Document Chat
def test_document_chat_puts_the_rule_after_the_documents_and_leaves_the_system_prompt(monkeypatch):
    _mode(monkeypatch, "on")
    c, _, sid, llm = _setup(monkeypatch)
    _ask(c, sid, "What is the processing fee?")
    plain = llm.msgs[-1]
    _live(chat_types=["document_chat"])
    _ask(c, sid, "What is the prepayment charge?")
    msgs = llm.msgs[-1]
    assert msgs[0].content == plain[0].content                                   # the provider's prompt cache keeps working
    body = msgs[1].content
    assert WORDING in body and body.index("DOCUMENT PASSAGES") < body.index("RULES FOR THIS QUESTION") \
        < body.index("ADMIN PRESENTATION RULES") < body.index("\n\nQUESTION:\n")


def test_document_chat_does_not_reuse_an_answer_after_a_publish(monkeypatch):
    _mode(monkeypatch, "on")
    c, _, sid, llm = _setup(monkeypatch)
    q = "What is the processing fee?"
    _ask(c, sid, q)
    _ask(c, sid, q)
    assert len(llm.msgs) == 1                                                    # the same answer reused
    r = _live(chat_types=["document_chat"])
    _ask(c, sid, q)
    assert len(llm.msgs) == 2 and WORDING in llm.msgs[-1][1].content
    _ask(c, sid, q)
    assert len(llm.msgs) == 2                                                    # reused under the new rule
    store.deactivate(r["id"], "a@b.c")
    _ask(c, sid, q)
    assert len(llm.msgs) == 2                                                    # back to the answer from before the rule


def test_document_chat_records_the_rule_on_the_answer(monkeypatch):
    from app.services import doc_chat_store as doc_store
    _mode(monkeypatch, "on")
    c, u, sid, _ = _setup(monkeypatch)
    r = _live(chat_types=["document_chat"])
    _ask(c, sid, "What is the processing fee?")
    meta = doc_store.messages(u["id"], sid)[-1]["meta"]
    assert meta["intelligence"]["rule_versions"] == {r["id"]: 1} and meta["rules"]


def test_document_chat_with_the_flag_off_keeps_old_answers_reusable(monkeypatch):
    _mode(monkeypatch, "off")
    c, _, sid, llm = _setup(monkeypatch)
    q = "What is the processing fee?"
    _ask(c, sid, q)
    _mode(monkeypatch, "on")                                                     # switched on, no rule published
    _ask(c, sid, q)
    assert len(llm.msgs) == 1
