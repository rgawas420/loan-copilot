"""Report patterns, Stage 3 (REPORT_PATTERNS_PROMPT.md): the four calculations the example reports use that the
formula library lacked, and the admin assumptions table their limits come from when no lender rule gives one.
Every expected figure is worked out by hand in the comment beside it."""
import pytest

from app.rag import calculators as calc
from app.rag import doc_calc, formulas
from app.services import db
from app.services import report_assumptions as ra
from app.services import report_blueprints as bp

NEW = ("loan.foir_grid", "loan.dscr_required_cash", "loan.min_property_value", "card.utilisation")


# ------------------------------------------------------------------ FOIR at assumed limits
def test_foir_grid_rows_and_fit():
    r = calc.foir_grid(100000, 20000, 1200000, 0, 10, [0.6, 0.25, 0.5])
    assert r.value == 0.30                                   # EMI 10,000; (20,000 + 10,000) ÷ 1,00,000
    rows = dict(r.rows)
    assert rows["EMI of the requested loan"] == "₹10,000"
    assert rows["At 25% FOIR"] == "EMI room ₹5,000; loan ₹6,00,000; requested loan does not fit"   # 25,000 − 20,000
    assert rows["At 50% FOIR"] == "EMI room ₹30,000; loan ₹36,00,000; requested loan fits"
    assert list(rows)[-1] == "At 60% FOIR"                   # limits sorted
    assert "assumed unless the lender's own" in r.assumptions[0]


def test_foir_grid_with_interest_and_no_room():
    r = calc.foir_grid(50000, 30000, 1000000, 10, 20, [0.5])
    assert r.value == pytest.approx(0.793, abs=0.0001)      # (30,000 + 9,650.22) ÷ 50,000
    assert dict(r.rows)["At 50% FOIR"].startswith("EMI room ₹0; loan ₹0; requested loan does not fit")


def test_foir_grid_refuses_bad_inputs_and_takes_one_number():
    assert calc.foir_grid(None, 0, 100000, 10, 5, [0.5]).value is None
    assert calc.foir_grid(50000, 0, 100000, 10, 5, [1.5]).value is None
    assert calc.foir_grid(50000, 0, 100000, 10, 5, []).value is None
    assert calc.foir_grid(50000, -1, 100000, 10, 5, [0.5]).value is None
    one = calc.foir_grid(50000, None, 1200000, 0, 10, 0.5)  # Document Chat passes one figure
    assert one.value == 0.2 and "At 50% FOIR" in dict(one.rows)
    assert one.warnings == ["existing EMIs not given: none deducted"]


# ------------------------------------------------------------------ cash flow at a DSCR floor
def test_dscr_required_cash():
    r = calc.dscr_required_cash(1200000, 0, 10, 5000, 1.25)
    assert r.value == 225000                                 # (10,000 + 5,000) × 12 × 1.25
    assert dict(r.rows)["Cash flow needed a month"] == "₹18,750"
    assert calc.dscr_required_cash(1200000, 0, 10, None, 1.25).warnings == ["existing EMIs not given: none included"]
    assert calc.dscr_required_cash(1200000, 0, 10, 0, None).value is None


# ------------------------------------------------------------------ property value at assumed LTVs
def test_min_property_value():
    r = calc.min_property_value(3000000, [0.6, 0.75])
    assert r.value == 4000000                                # 30 lakh ÷ 0.75
    rows = r.rows[1:]
    assert rows[0] == ("At 75% LTV", "property value ₹40,00,000; own contribution ₹10,00,000")
    assert rows[1] == ("At 60% LTV", "property value ₹50,00,000; own contribution ₹20,00,000")
    assert any("stamp duty" in a for a in r.assumptions)
    assert calc.min_property_value(3000000, [0]).value is None
    assert calc.min_property_value(0, [0.8]).value is None


# ------------------------------------------------------------------ card utilisation
def test_card_utilisation():
    assert calc.card_utilisation(85000, 100000).value == 0.85
    over = calc.card_utilisation(120000, 100000)
    assert over.value == 1.2 and "above the limit" in over.warnings[0]
    assert calc.card_utilisation(None, 100000).value is None
    assert calc.card_utilisation(1000, 0).value is None


# ------------------------------------------------------------------ in the formula library
def test_new_formulas_pass_their_cases_and_are_not_verified_without_approval():
    for fid in NEW:
        f = formulas.get(fid)
        assert f is not None and formulas.failures(f) == [], fid
        assert formulas.status(f, {}) in (formulas.PENDING, formulas.CONFIGURABLE)
        assert formulas.status(f, {fid: {"version": f.version}}) == formulas.VERIFIED


def test_every_blueprint_calculation_now_exists():
    specs = bp.load_files()
    assert bp.planned_calcs(specs) == []
    used = {c["id"] for s in specs.values() for c in s.get("calculations", [])}
    assert used <= set(formulas.FORMULAS)


def test_document_chat_planning_is_unchanged_for_ordinary_questions():
    for q in ("What is the FOIR for this salary?", "Calculate DSCR from these financials", "What is the LTV?",
              "How much loan can he get?"):
        assert not set(doc_calc.relevant(q)) & set(NEW), q
    assert "card.utilisation" in doc_calc.relevant("what is the card utilisation on these statements")


# ------------------------------------------------------------------ the assumptions table
@pytest.fixture
def table():
    ra.init_db()
    with db.transaction() as c:
        c.execute("DELETE FROM report_assumptions")
        c.execute("DELETE FROM report_assumption_events")
    return ra


def test_built_in_values_say_they_are_not_confirmed(table):
    t = ra.table("home_loan")
    assert t["ltv_grid"] == {"value": [0.75, 0.8, 0.9], "source": ra.BUILT_IN, "family": "home_loan", "by": None, "at": None}
    assert t["foir_limits"]["family"] == ra.DEFAULT                     # falls back to the default row
    assert ra.resolve("home_loan", "dscr_floor") == (1.25, ra.BUILT_IN)


def test_the_lenders_own_value_always_wins(table):
    ra.save("home_loan", "rate_pct", 9.0, "admin@example.com")
    assert ra.resolve("home_loan", "rate_pct", lender_value=8.4) == (8.4, ra.LENDER)
    assert ra.resolve("home_loan", "rate_pct") == (9.0, ra.ADMIN)


def test_admin_values_override_and_reset(table):
    ra.save(ra.DEFAULT, "foir_limits", [0.7, 0.55], "admin@example.com")
    assert ra.resolve("lap", "foir_limits") == ([0.55, 0.7], ra.ADMIN)                    # sorted, via the default row
    assert ra.resolve("personal_loan", "foir_limits") == ([0.5, 0.55, 0.6, 0.65], ra.BUILT_IN)  # its own built-in wins
    ra.save("personal_loan", "foir_limits", [0.6], "admin@example.com")
    assert ra.resolve("personal_loan", "foir_limits") == ([0.6], ra.ADMIN)
    ra.reset("personal_loan", "foir_limits", "admin@example.com")
    assert ra.resolve("personal_loan", "foir_limits") == ([0.5, 0.55, 0.6, 0.65], ra.BUILT_IN)
    assert [(e["family"], e["key"]) for e in ra.history()] == [(ra.DEFAULT, "foir_limits"),
                                                               ("personal_loan", "foir_limits"),
                                                               ("personal_loan", "foir_limits")]


@pytest.mark.parametrize("key,value", [("foir_limits", [1.4]), ("foir_limits", []), ("foir_limits", [0.5] * 6),
                                       ("foir_limits", ["half"]), ("dscr_floor", 0.8), ("dscr_floor", True),
                                       ("rate_pct", 50), ("tenure_years", "20"), ("pin_code", 1)])
def test_bad_values_are_refused(table, key, value):
    with pytest.raises(ValueError):
        ra.save("lap", key, value, "admin@example.com")


def test_only_an_admin_saves_and_only_known_families(table):
    with pytest.raises(ValueError, match="an admin"):
        ra.save("lap", "dscr_floor", 1.3, "system")
    with pytest.raises(ValueError, match="unknown family"):
        ra.save("gold_loan", "dscr_floor", 1.3, "admin@example.com")
    assert ra.resolve("gold_loan", "dscr_floor") == (1.25, ra.BUILT_IN)    # an unknown family reads the default row


def test_built_in_defaults_are_valid():
    for fam, values in ra.DEFAULTS.items():
        assert fam in ra.FAMILIES
        for k, v in values.items():
            assert ra.validate(k, v) == (sorted(v) if isinstance(v, list) else float(v))
