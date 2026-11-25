"""Response instructions stage 4 (RESPONSE_INSTRUCTIONS_PROMPT.md, decision 2): after the answer, code checks that a
rule's sections were followed. With RESPONSE_RULES_V2=on a plainly ignored layout gets the existing single rewrite
(no other model call); a missing section the model may rightly leave out is only recorded. Drafts can run in shadow:
recorded, never in the prompt. With the switch off, answers are exactly as before."""
import pytest

import app.rag.chat as chat
from app.core.config import get_settings
from app.intelligence import context, instructions as ins, layout_check, rule_store as store
from tests.test_chat_stream import DOCS, FakeLLM, _kb, _user
from tests.test_response_instructions import _live, _mode, empty  # noqa: F401  (empty: autouse fixture)

SECTIONS = ["Code", "Notes", "Next step"]


# ------------------------------------------------------------------ the check, in code
def _answer(*heads, body="A line of text."):
    return "\n\n".join(f"### {h}\n{body}" for h in heads)


def test_a_followed_layout_is_left_alone():
    r = layout_check.check(_answer(*SECTIONS), SECTIONS)
    assert r["present"] == SECTIONS and not r["rewrite"] and r["issue"] == ""


def test_one_section_left_out_is_recorded_not_rewritten():
    r = layout_check.check(_answer("Code", "Next step"), SECTIONS)       # "show only sections that have content"
    assert r["missing"] == ["Notes"] and not r["rewrite"]


def test_sections_out_of_order_ask_for_the_rewrite():
    r = layout_check.check(_answer("Next step", "Code", "Notes"), SECTIONS)
    assert r["out_of_order"] and r["rewrite"] and "Code; Notes; Next step" in r["issue"]


def test_a_layout_mostly_ignored_asks_for_the_rewrite():
    r = layout_check.check("Axis code is 6159MUM.", SECTIONS)
    assert r["present"] == [] and r["rewrite"]


def test_headings_are_read_as_partners_see_them():
    case = ins.built_in_layouts()[context.CUSTOMER_CASE]
    answer = ("**Case summary**\nx\n\n### 1. Missing information\nx\n\n## Pune bankers and UM codes\nx\n\n"
              "### Sources and verification status\nx")
    r = layout_check.check(answer, case)
    assert {"Case summary", "Missing information", "<location> bankers and UM codes",
            "Sources and verification status"} <= set(r["present"])


def test_a_short_section_that_runs_long_is_noted():
    r = layout_check.check(_answer("Code", "Notes", body="word " * 120), ["Code", "Notes"], {"Code": "short"})
    assert r["long"] == ["Code"] and not r["rewrite"]


# ------------------------------------------------------------------ in the answer path
class RewritingLLM(FakeLLM):
    """Streams an answer with no headings; its one rewrite (invoke) follows the sections."""

    def __init__(self):
        super().__init__()
        self.invoked = []

    def invoke(self, msgs):
        self.invoked.append("\n".join(m.content for m in msgs))
        return type("Msg", (), {"content": _answer(*SECTIONS, body="**Axis** code is 6159MUM.")})()


def _ask(monkeypatch):
    llm = RewritingLLM()
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast": llm)
    _kb(monkeypatch, DOCS)
    c, _ = _user()
    r = c.post("/api/chat/stream", json={"mode": "kb", "question": "Axis home loan code?"})
    assert r.status_code == 200
    return llm, r.text


def test_v2_off_answers_exactly_as_before(monkeypatch):
    _mode(monkeypatch, "on")
    _live("Layout", instructions="Use these headings.", sections=SECTIONS, chat_types=["new_chat"])
    llm, _ = _ask(monkeypatch)
    assert llm.invoked == []                                              # no rewrite for the layout


def test_v2_on_a_plainly_ignored_layout_gets_the_single_rewrite(monkeypatch):
    _mode(monkeypatch, "on")
    monkeypatch.setattr(get_settings(), "response_rules_v2", "on")
    _live("Layout", instructions="Use these headings.", sections=SECTIONS, chat_types=["new_chat"])
    llm, text = _ask(monkeypatch)
    assert len(llm.invoked) == 1                                          # one rewrite, no other model call
    assert "does not follow the section order" in llm.invoked[0] and "Code; Notes; Next step" in llm.invoked[0]
    assert "### Next step" in text                                        # the rewrite that followed it went out


def test_v2_on_without_sections_nothing_is_checked(monkeypatch):
    _mode(monkeypatch, "on")
    monkeypatch.setattr(get_settings(), "response_rules_v2", "on")
    _live("Words only", instructions="Use plain words.", chat_types=["new_chat"])
    llm, _ = _ask(monkeypatch)
    assert llm.invoked == []


# ------------------------------------------------------------------ shadow drafts
def _draft(name="Shadow", **conditions):
    r = store.create("response", name, {"conditions": conditions, "instructions": "Shadow wording.",
                                        "required_sections": SECTIONS}, "a@b.c")
    return r["id"]


def test_a_draft_runs_in_shadow_until_published_or_discarded():
    rid = _draft(chat_types=["new_chat"])
    with pytest.raises(store.RuleError):
        store.shadow_start(rid, 0, "a@b.c")
    r = store.shadow_start(rid, 7, "a@b.c")
    assert r["shadow_until"] and [s["id"] for s in store.shadows()] == [rid]
    store.publish(rid, 1, 1, "a@b.c")
    assert store.shadows() == []                                          # no draft left to shadow


def test_a_shadow_draft_is_recorded_never_in_the_prompt(monkeypatch):
    _mode(monkeypatch, "on")
    monkeypatch.setattr(get_settings(), "response_rules_v2", "on")
    rid = _draft(chat_types=["new_chat"])
    turn = ins.Turn("new_chat", context.TABLE_LOOKUP, "Home Loan")
    assert ins.shadow_for_turn(turn) is None                              # not started yet
    store.shadow_start(rid, 7, "a@b.c")
    s = ins.shadow_for_turn(turn)
    assert s["rule"] == "Shadow" and s["sections"] == SECTIONS and s["would_add_chars"] > 0
    assert ins.for_turn(turn) is None                                     # what partners get: no rule
    llm, _ = _ask(monkeypatch)
    assert "Shadow wording." not in llm.prompts[0]


def test_shadow_needs_v2(monkeypatch):
    _mode(monkeypatch, "on")
    rid = _draft(chat_types=["new_chat"])
    store.shadow_start(rid, 7, "a@b.c")
    assert ins.shadow_for_turn(ins.Turn("new_chat", context.TABLE_LOOKUP)) is None


def test_the_shadow_api_needs_an_admin_and_a_draft():
    from tests.test_ai_rules import BASE, _account
    c, _ = _account()
    rid = c.post(BASE, json={"kind": "response", "name": "Shadow API", "spec": {"instructions": "x"}}).json()["id"]
    r = c.post(f"{BASE}/{rid}/shadow", json={"days": 5})
    assert r.status_code == 200 and r.json()["shadow_until"]
    assert c.delete(f"{BASE}/{rid}/shadow").json()["shadow_until"] is None
    u, _ = _account(admin=False)
    assert u.post(f"{BASE}/{rid}/shadow", json={"days": 5}).status_code in (401, 403)
