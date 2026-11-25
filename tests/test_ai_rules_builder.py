"""Response instructions stage 2 (RESPONSE_INSTRUCTIONS_PROMPT.md): templates and the layout builder. Every template
is a valid rule that conflicts with nothing; the builder's sections become the required sections; protected sections
cannot be dropped; the builder's choices reach the prompt in plain words; a rule without a builder is exactly as
before."""
import pytest

from app.intelligence import context
from app.intelligence import instructions
from app.intelligence import rule_store as store
from tests.test_ai_rules import BASE, SPEC, _account, empty  # noqa: F401  (the fixture empties the tables)

CASE = instructions.built_in_layouts()[context.CUSTOMER_CASE]


def _builder(order, **kw):
    return {"layout": context.CUSTOMER_CASE, "sections": [{"name": s, "length": "normal"} for s in order], **kw}


def _spec(builder, intents=(context.CUSTOMER_CASE,), instructions_text=""):
    return {"conditions": {"intents": list(intents)}, "instructions": instructions_text, "builder": builder}


# ------------------------------------------------------------------ templates (decision 1)
def test_every_template_is_a_valid_rule_with_a_line_saying_what_it_does():
    c, _ = _account()
    ts = c.get(f"{BASE}/templates").json()["templates"]
    assert [t["id"] for t in ts] == ["short", "eligibility_first", "documents_checklist", "statement_summary", "plain"]
    for t in ts:
        assert t["name"] and t["does"]
        r = c.post(f"{BASE}/check", json={"kind": "response", "spec": t["spec"], "name": t["name"]}).json()
        assert r["ok"] is True, (t["id"], r["errors"])
        assert store.lint(t["spec"]) == []


def test_the_templates_need_an_admin():
    c, _ = _account(admin=False)
    assert c.get(f"{BASE}/templates").status_code in (401, 403)


def test_a_template_saved_as_a_rule_publishes():
    c, _ = _account()
    t = next(x for x in c.get(f"{BASE}/templates").json()["templates"] if x["id"] == "eligibility_first")
    r = c.post(BASE, json={"kind": "response", "name": t["name"], "spec": t["spec"]})
    assert r.status_code == 200
    rule = r.json()
    v = rule["versions"][0]
    assert v["spec"]["required_sections"][0] == "Eligibility calculation"
    assert c.post(f"{BASE}/{rule['id']}/publish", json={"version": 1, "revision": v["revision"]}).status_code == 200


# ------------------------------------------------------------------ the builder
def test_the_builders_sections_become_the_required_sections():
    order = ["Eligibility calculation"] + [s for s in CASE if s != "Eligibility calculation"]
    out = store._parse("response", _spec(_builder(order)))
    assert out["required_sections"] == order
    text = instructions._text(out, context.CUSTOMER_CASE)
    assert "Use these sections, in this order" in text and text.index("- Eligibility calculation") < text.index("- Case summary")


def test_a_section_can_be_hidden_but_never_a_protected_one():
    hidden = [s for s in CASE if s != "Documents required"]
    assert store._parse("response", _spec(_builder(hidden)))["required_sections"] == hidden
    for protected in instructions.PROTECTED_SECTIONS[context.CUSTOMER_CASE]:
        with pytest.raises(store.RuleError) as e:
            store._parse("response", _spec(_builder([s for s in CASE if s != protected])))
        assert any("must stay" in x and protected in x for x in e.value.errors)


@pytest.mark.parametrize("builder,intents,needle", [
    (_builder(CASE + ["Made-up section"]), [context.CUSTOMER_CASE], "Not a section of this layout"),
    (_builder(CASE + [CASE[0]]), [context.CUSTOMER_CASE], "listed twice"),
    (_builder(CASE), [context.CUSTOMER_CASE, context.CALCULATION], "that one question type"),
    (_builder(CASE), [], "that one question type"),
    ({"layout": "policy_question", "sections": [{"name": "X", "length": "normal"}]}, ["policy_question"], "no built-in"),
])
def test_a_builder_that_does_not_fit_its_layout_is_refused(builder, intents, needle):
    with pytest.raises(store.RuleError) as e:
        store._parse("response", _spec(builder, intents))
    assert any(needle in x for x in e.value.errors), e.value.errors


def test_lengths_tone_hinglish_and_ending_reach_the_prompt_in_plain_words():
    b = _builder(CASE, tone="plain", hinglish=True, end_with="documents")
    b["sections"][0]["length"] = "short"
    b["sections"][2]["length"] = "detailed"
    out = store._parse("response", _spec(b))
    text = instructions._text(out, context.CUSTOMER_CASE)
    assert f'Keep "{CASE[0]}" short: two or three lines.' in text
    assert f'Give "{CASE[2]}" in full detail.' in text
    assert "plain, simple words" in text and "mix Hindi and English" in text and "documents to collect" in text
    assert "Use these sections" not in text                    # the built-in order: no section instruction
    added = "\n".join(instructions.builder_text(out["builder"]))
    assert store.lint({"instructions": added}) == []           # the builder's own words pass the admin-text check


def test_a_builder_alone_is_enough_for_a_rule():
    out = store._parse("response", _spec({"tone": "formal"}, intents=[]))
    assert instructions._text(out, context.POLICY_QUESTION).endswith("Use a formal, professional tone.")
    with pytest.raises(store.RuleError):
        store._parse("response", _spec({"tone": "chatty"}, intents=[]))


def test_a_rule_without_a_builder_is_exactly_as_before():
    old = store._parse("response", SPEC)
    assert old["builder"] is None
    without_key = {k: v for k, v in old.items() if k != "builder"}
    assert instructions._text(old, context.CUSTOMER_CASE) == instructions._text(without_key, context.CUSTOMER_CASE)
    c, _ = _account()
    r = c.post(BASE, json={"kind": "response", "name": "Old style", "spec": SPEC})
    assert r.status_code == 200 and r.json()["versions"][0]["spec"]["required_sections"] == SPEC["required_sections"]
