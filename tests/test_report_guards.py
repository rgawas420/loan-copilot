"""Report guards (REPORT_PATTERNS_PROMPT.md, Stage 5): copying, deny-list names, unmatched lenders and uncalculated
figures in an answer written with a report blueprint; the one rewrite, then removal. Code only, no model."""
import json

import pytest

from app.rag import grounding, report_guards as g
from tests.test_report_patterns import POST, _approve_all, _mode, _prep, store  # noqa: F401  (store: autouse fixture)

EXAMPLE = ("The applicant's banking shows steady monthly credits and the obligations stay well inside the band most "
           "lenders accept for a salaried profile of this kind")
COPY = "Overall, " + " ".join(EXAMPLE.split()[:14]) + "."
OWN = " ".join(EXAMPLE.split()[:10]) + " here."             # 11 words in a row ("applicant's" is two): no copy


@pytest.fixture
def index(tmp_path, monkeypatch):
    path = tmp_path / "fp.bin"
    g.build_fingerprints([EXAMPLE], path)
    monkeypatch.setattr(g, "FINGERPRINTS", path)
    g.fingerprints.cache_clear()
    monkeypatch.setattr(g, "deny_names", lambda: ("ravindra kale", "zephyrine agro traders"))
    yield path
    g.fingerprints.cache_clear()


# ------------------------------------------------------------------ copying and names
def test_a_run_of_twelve_words_from_an_example_is_flagged(index):
    found = g.leaks(f"### Case summary\n{COPY}\n{OWN}", prompt_text="")
    assert [i.line for i in found] == [COPY] and found[0].kind == g.LEAK


def test_wording_the_app_itself_gave_the_model_is_not_a_copy(index):
    assert g.leaks(COPY, prompt_text="RULES: " + EXAMPLE) == []


def test_the_file_holds_hashes_only(index):
    b = index.read_bytes()
    assert b.startswith(b"RPFP1\n") and (len(b) - 6) % g.HASH_BYTES == 0
    assert b"banking" not in b and b"salaried" not in b


def test_a_name_from_the_examples_is_flagged_unless_the_app_gave_it(index):
    line = "Speak to Ravindra Kale first."
    assert [i.kind for i in g.leaks(line, "")] == [g.LEAK]
    assert g.leaks(line, "BANKERS TABLE | 1 | Ravindra Kale | Axis Bank |") == []     # the app's own banker
    assert g.leaks("Ravindranath Kalekar runs the account.", "") == []                # whole words only


def test_without_the_private_store_the_name_check_is_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "DENYLIST", tmp_path / "missing.json")
    g.deny_names.cache_clear()
    try:
        assert g.deny_names() == ()
    finally:
        g.deny_names.cache_clear()


def test_the_committed_fingerprints_load():
    g.fingerprints.cache_clear()
    assert len(g.fingerprints()) > 10_000


def test_a_held_out_answer_line_is_caught():
    cases = g.BASE_DIR / "var" / "report_patterns" / "cases.jsonl"
    if not cases.exists():
        pytest.skip("private case store not present")
    g.fingerprints.cache_clear()
    held = [json.loads(l) for l in cases.read_text(encoding="utf-8").splitlines() if '"holdout"' in l]
    line = next(b["text"] for r in held for b in r["blocks"] if b["kind"] == "para" and len(g.words(b["text"])) > 20)
    assert g.leaks(line, "") and g.leaks(line, "")[0].kind == g.LEAK


# ------------------------------------------------------------------ lenders
ANSWER = """### Suitable lenders
| Lender | Status |
|---|---|
| Axis Bank | Conditional Match |
ICICI Bank may also look at it.
### Sources and verification status
| ICICI Bank home loan note | policy | Knowledge base |"""


def test_a_lender_the_app_did_not_match_is_flagged_outside_sources():
    found = g.lenders(ANSWER, "BANKERS TABLE: Axis Bank")
    assert [i.line for i in found] == ["ICICI Bank may also look at it."] and found[0].kind == g.LENDER
    assert g.lenders(ANSWER, "BANKERS TABLE: Axis Bank\nUSER QUESTION: compare with ICICI Bank") == []


# ------------------------------------------------------------------ calculation figures
def test_a_figure_in_the_calculation_must_be_the_apps_or_the_partners():
    answer = ("### Eligibility calculation\nEMI on the requested loan: ₹18,202.\nAt a 9.5% rate the EMI is ₹17,100.\n"
              "### Suitable lenders\nThe lender's note mentions 9.5% for this segment [S1].")
    found = g.calculation_figures(answer, "REPORT FIGURES\n- EMI of the requested loan: ₹18,202")
    assert [i.line for i in found] == ["At a 9.5% rate the EMI is ₹17,100."] and found[0].kind == g.FIGURE


# ------------------------------------------------------------------ check, repair
def test_one_finding_per_line_and_the_repair_note_once(index):
    answer = f"### Case summary\n{COPY}\nKeep this line."
    found = g.check(answer, "", "")
    assert len(found) == 1 and g.counts(found) == {"leak": 1, "lender": 0, "figure": 0}
    fixed = g.repair(answer, found)
    assert COPY not in fixed and "Keep this line." in fixed and fixed.count(g.REMOVED_NOTE) == 1
    assert g.repair(fixed, [g.Issue("", g.LEAK, "Keep this line.", "x")]).count(g.REMOVED_NOTE) == 1


def test_a_broken_guard_never_breaks_the_answer(monkeypatch):
    monkeypatch.setattr(g, "leaks", lambda *a: 1 / 0)
    assert g.check("### Case summary\nFine.", "", "") == []


def test_the_rewrite_request_names_the_report_findings():
    msgs = grounding.correction_messages([], "a", [], [], report=['repeats an example report word for word: "x"'])
    assert "break the report rules" in msgs[-1].content
    assert "break the report rules" not in grounding.correction_messages([], "a", [], [])[-1].content


# ------------------------------------------------------------------ in the answer path
def test_with_the_flag_on_the_answer_is_checked_and_a_failing_line_removed(monkeypatch, index):
    _approve_all()
    _mode(monkeypatch, "on")
    prep = _prep(monkeypatch)
    answer = f"### Case summary\n**Indicative eligibility: about something**\n{COPY}\n### Pune bankers\n(table)"
    post = prep.finish(answer)
    assert [i.kind for i in post["report_issues"]] == [g.LEAK]
    assert prep.problems(post) >= 1
    out = prep.anchored(answer, post)
    assert COPY not in out and g.REMOVED_NOTE in out and prep.removed >= 1
    t = prep.trace(out, {**POST, **post}, None, {})
    assert t["report_pattern"]["guards"]["leak"] == 1


def test_with_the_flag_off_nothing_is_added(monkeypatch, index):
    _approve_all()
    _mode(monkeypatch, "off")
    prep = _prep(monkeypatch)
    post = prep.finish(f"### Case summary\n{COPY}")
    assert "report_issues" not in post


def test_off_with_approved_blueprints_is_todays_answer_path(monkeypatch, index):
    """The same answer through finish, the rewrite request and anchored: identical with blueprints approved and off,
    and with no blueprint at all."""
    answer = f"### Case summary\n**Indicative eligibility: about something**\n{COPY}\n### Pune bankers\n(table)"
    _mode(monkeypatch, "off")
    before = _prep(monkeypatch)
    b_post = before.finish(answer)
    _approve_all()
    after = _prep(monkeypatch)
    a_post = after.finish(answer)
    assert a_post == b_post and after.problems(a_post) == before.problems(b_post)
    assert after.anchored(answer, a_post) == before.anchored(answer, b_post) == answer
    msgs = lambda p, post: grounding.correction_messages(p.messages, answer, post["unsupported_figures"],
                                                         post["invalid_citations"], post["contact_mismatches"], [])
    assert [m.content for m in msgs(after, a_post)] == [m.content for m in msgs(before, b_post)]
