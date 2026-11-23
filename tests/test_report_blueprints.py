"""Report patterns, Stage 2 (REPORT_PATTERNS_PROMPT.md): the blueprint files, their rules (no figures, no lender
names, nothing copied from or identifying the example cases), and approval per version.

The checks against the owner's example cases run only where they have been extracted (var/ is not in git)."""
import copy
import json
import re

import pytest
import yaml

from app.services import db
from app.services import report_blueprints as bp
from app.services import report_cases as rc
from app.services import report_patterns_build as rb
from app.services import report_redact as rr


def product(**over):
    spec = {
        "id": "home_loan", "kind": "product", "version": 1, "title": "Home loan report", "source_cases": [7, 12],
        "loan_types": ["Home Loan"], "profiles": ["Salaried"], "target_tokens": 1400,
        "opening": ["Open with a one-line verdict."],
        "sections": [{"id": s, "blocks": [f"Write the {s} part."]} for s in rb.SECTIONS],
        "calculations": [{"id": "loan.emi", "show": "The EMI at the assumed rate.", "when": ""},
                         {"id": "loan.foir_grid", "show": "FOIR at each assumed limit.", "when": ""}],
        "lender_table_columns": ["Lender", "Why it fits", "To confirm"],
        "decisive_points": ["Whether the income is documented."],
        "document_categories": [{"category": "KYC", "items": ["PAN"]}, {"category": "Income", "items": ["ITR"]}],
    }
    spec.update(over)
    return spec


def module(**over):
    spec = {"id": "adverse_credit", "kind": "module", "version": 1, "title": "Adverse credit", "source_cases": [7],
            "applies_to": ["all"], "triggers": [r"\bdpd\b"], "case_rules": ["max_dpd_6m > 0"],
            "heading": "Why the recent DPD matters", "why_it_matters": ["Lenders read recent DPD as stress."],
            "lender_checks": ["The bureau report."], "evidence": ["Closure letters."],
            "effect": ["Fewer lenders will consider the case."]}
    spec.update(over)
    return spec


# ------------------------------------------------------------------ the rules of a blueprint
def test_a_valid_product_and_module_parse():
    assert bp.parse(product()).id == "home_loan"
    assert bp.parse(module()).heading.startswith("Why")


@pytest.mark.parametrize("text", ["FOIR up to 60%", "loans of ₹30 lakh", "about 1.5 crore", "rate of 9.5 %",
                                  "Rs.25000 a month"])
def test_figures_are_refused(text):
    spec = product(decisive_points=[text])
    with pytest.raises(ValueError, match="figures belong"):
        bp.parse(spec)


def test_unknown_calculation_heldout_case_and_section_order_are_refused():
    with pytest.raises(ValueError, match="unknown calculation"):
        bp.parse(product(calculations=[{"id": "loan.magic", "show": "x x", "when": ""}]))
    with pytest.raises(ValueError, match="build split"):
        bp.parse(product(source_cases=[6]))                             # case 6 is held out
    with pytest.raises(ValueError, match="build split"):
        bp.parse(product(source_cases=[71]))                            # case 71 is left out
    swapped = product()
    swapped["sections"][0], swapped["sections"][1] = swapped["sections"][1], swapped["sections"][0]
    with pytest.raises(ValueError, match="in this order"):
        bp.parse(swapped)
    with pytest.raises(ValueError, match="keeps the bankers"):
        bp.parse(product(sections=[s for s in product()["sections"] if s["id"] != "bankers"]))


def test_module_triggers_and_case_rules_are_checked():
    with pytest.raises(Exception):
        bp.parse(module(triggers=["(unclosed"]))
    with pytest.raises(ValueError, match="key op value"):
        bp.parse(module(case_rules=["if there is a DPD"]))
    with pytest.raises(ValueError, match="unknown families"):
        bp.parse(module(applies_to=["gold_loan"]))


def test_exemplars_are_short():
    with pytest.raises(ValueError, match="at most"):
        bp.parse(product(exemplars=[{"section": "case_summary", "text": "word " * 260}]))


# ------------------------------------------------------------------ the files
LENDERS = re.compile(
    r"\b(HDFC|ICICI|SBI|State Bank|Axis|Kotak|Bank of Baroda|Bank of Maharashtra|Canara|Union Bank|PNB|IDFC|"
    r"IndusInd|Yes Bank|Federal Bank|RBL|Bandhan|AU Small|Bajaj|Tata Capital|Aditya Birla|Poonawalla|Protium|"
    r"Lendingkart|Hero Fin|Mahindra Finance|Shriram|Cholamandalam|Chola|Piramal|LIC Housing|Aadhar|Aavas|HDB|"
    r"Credila|Avanse|InCred|Auxilo|Karur Vysya|Saraswat|Cosmos|Muthoot|Sundaram|Kisetsu|Ugro|Neogrowth|Indifi|"
    r"Flexiloans|SIDBI|NABARD|MUDRA|CGTMSE|Vidya Lakshmi|PM-Vidyalaxmi)\b", re.I)


@pytest.fixture(scope="module")
def files():
    return bp.load_files()


def test_every_family_and_module_has_one_valid_file(files):
    products = {k for k, v in files.items() if v["kind"] == "product"}
    modules = {k for k, v in files.items() if v["kind"] == "module"}
    assert products == set(rc.FAMILIES)
    assert modules == set(rb.MODULES)


def test_files_hold_no_figure_and_no_lender_name(files):
    for bid, spec in files.items():
        assert bp.figures(spec) == [], bid
        named = [s for s in bp.strings(spec) if LENDERS.search(s)]
        assert named == [], (bid, named[:3])


def test_exemplars_put_every_figure_and_name_in_a_slot(files):
    for bid, spec in files.items():
        texts = [e["text"] for e in spec.get("exemplars", [])] + ([spec["exemplar"]["text"]] if spec.get("exemplar") else [])
        for t in texts:
            assert not re.search(r"\d", re.sub(r"\{[a-z0-9_]+\}", "", t)), (bid, t)
            assert "{partner" not in t, bid                              # partners are not addressed by name


def test_report_length_targets(files):
    for spec in files.values():
        if spec["kind"] == "product":
            assert spec["target_tokens"] <= bp.MAX_REPORT_TOKENS


def test_planned_calculations_are_stage_3s_list(files):
    assert set(bp.planned_calcs(files)) <= set(bp.PLANNED_CALCS)


# ------------------------------------------------------------------ against the example cases (local only)
@pytest.fixture(scope="module")
def examples():
    if not (rc.RAW.is_file() and rc.DENY.is_file()):
        pytest.skip("example cases not extracted here")
    raw = [json.loads(l) for l in rc.RAW.read_text(encoding="utf-8").splitlines() if l.strip()]
    return raw, json.loads(rc.DENY.read_text(encoding="utf-8"))


def _shingles(text, n):
    w = re.findall(r"[a-z0-9']+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def test_files_identify_no_one_from_the_examples(files, examples):
    _, deny = examples
    for bid, spec in files.items():
        for s in bp.strings(spec):
            assert rr.leaks(s, deny) == [], (bid, s)


def test_files_copy_no_sentence_from_the_examples(files, examples):
    raw, _ = examples
    seen = set()
    for r in raw:
        seen |= _shingles(" ".join(t for t in rc.text_of(r)), 10)
    for bid, spec in files.items():
        copied = [s for s in bp.strings(spec) if _shingles(s, 10) & seen]
        assert copied == [], (bid, copied[:2])


def test_source_cases_belong_to_the_family(files):
    for bid, spec in files.items():
        if spec["kind"] == "product":
            assert all(rc.family_of(n)[0] == bid for n in spec["source_cases"]), bid


def test_statistics_read_only_the_build_split():
    def rec(no):
        fam = rc.family_of(no)
        return {"no": no, "family": fam[0] if fam else None, "loan_type": fam[1] if fam else None,
                "split": rc.split_of(no), "question": {"text": "Loan Type: Home Loan\nDPD History: No", "fields": []},
                "blocks": [{"kind": "heading", "text": "1. Financial eligibility"}, {"kind": "para", "text": "EMI and FOIR."}]}
    stats = rb.by_family([rec(n) for n in range(1, 108)])
    assert stats["home_loan"]["case_numbers"] == [7, 12, 27, 36, 37, 88]          # 11 and 21 are held out
    assert sum(s["cases"] for s in stats.values()) == 73
    assert rb.modules_of(rec(7)) == []                                            # "DPD History: No" is not an issue


def test_module_detection_ignores_negations():
    r = {"question": {"text": "CIBIL: 790 / no bounce\nBanking: no cheque bounce\nDPD: 0\nCo-borrower: father"},
         "blocks": []}
    assert rb.modules_of(r) == ["co_borrower_income"]
    r["question"]["text"] += "\nCIBIL issue: settlement in personal loan"
    assert "adverse_credit" in rb.modules_of(r)


# ------------------------------------------------------------------ approval per version
@pytest.fixture
def store(tmp_path):
    bp.init_db()
    with db.transaction() as c:
        c.execute("DELETE FROM report_pattern_versions")
        c.execute("DELETE FROM report_pattern_events")

    def write(spec):
        (tmp_path / f"{spec['id']}.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return tmp_path, write


def test_nothing_is_used_until_an_admin_approves(store):
    folder, write = store
    write(product())
    assert bp.sync("system", folder) == [{"id": "home_loan", "version": 1, "digest": bp.digest(product())}]
    assert bp.in_force("home_loan") is None
    with pytest.raises(ValueError, match="an admin"):
        bp.approve("home_loan", 1, "system")
    bp.approve("home_loan", 1, "admin@example.com")
    live = bp.in_force("home_loan")
    assert live["_version"] == 1 and live["title"] == "Home loan report"


def test_a_changed_file_needs_a_new_version_and_its_own_approval(store):
    folder, write = store
    write(product())
    bp.sync("system", folder)
    bp.approve("home_loan", 1, "admin@example.com")
    write(product(title="Home loan report, revised"))
    with pytest.raises(ValueError, match="raise its version"):
        bp.sync("system", folder)
    write(product(title="Home loan report, revised", version=2))
    assert bp.sync("system", folder)[0]["version"] == 2
    assert bp.in_force("home_loan")["title"] == "Home loan report"      # still version 1
    bp.approve("home_loan", 2, "admin@example.com")
    assert bp.in_force("home_loan")["_version"] == 2
    states = {v["version"]: v["state"] for v in bp.status("home_loan")["versions"]}
    assert states == {1: bp.RETIRED, 2: bp.APPROVED}
    write(product(version=1))
    assert bp.sync("system", folder) == []                              # back to a stored version: nothing new
    write(product(version=1, title="Something else"))
    with pytest.raises(ValueError, match="raise its version"):
        bp.sync("system", folder)                                       # a stored version is never rewritten


def test_withdraw_and_history(store):
    folder, write = store
    write(module())
    bp.sync("system", folder)
    bp.approve("adverse_credit", 1, "admin@example.com")
    bp.withdraw("adverse_credit", "admin@example.com")
    assert bp.in_force("adverse_credit") is None
    assert [e["action"] for e in bp.history("adverse_credit")] == ["stored", "approved", "withdrawn"]


def test_the_stored_copy_is_what_is_used(store):
    folder, write = store
    spec = product()
    write(spec)
    bp.sync("system", folder)
    bp.approve("home_loan", 1, "admin@example.com")
    (folder / "home_loan.yaml").unlink()                                # the file going away changes nothing
    assert bp.in_force("home_loan")["title"] == spec["title"]


def test_digest_is_stable_and_content_based():
    a = product()
    b = copy.deepcopy(a)
    assert bp.digest(a) == bp.digest(b)
    b["title"] = "Other"
    assert bp.digest(a) != bp.digest(b)
