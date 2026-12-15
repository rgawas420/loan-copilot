"""scripts/cv_case_form.py: the CV Loan Customer Case Form becomes a draft of the Commercial Vehicle template."""
import pytest

from app.rag.qtemplates import conditions
from app.rag.qtemplates import flow as tflow
from app.rag.qtemplates import seed as S
from app.services import qt_admin, qt_checks
from app.services import question_templates as qt
from scripts import cv_case_form as F


@pytest.fixture
def draft():
    qt.init_db()
    tflow.clear_cache()
    before = qt_admin.template(F.CATEGORY)
    if before.get("draft"):
        qt_admin.discard_draft(F.CATEGORY)
    out = F.run()
    yield out
    qt_admin.discard_draft(F.CATEGORY)
    for key, *_ in F.NEW_QUESTIONS:           # tests share one database: the library goes back to the seed
        try:
            qt_admin.delete_question(key)
        except qt_admin.TemplateError:
            pass
    tflow.clear_cache()


def _items(snap):
    return {it["key"]: (s, it) for s in snap["sections"] for it in s["items"]}


def test_form_sections_saved_as_a_draft_not_published(draft):
    t = qt_admin.template(F.CATEGORY)
    assert t["draft_version"] == draft["draft_version"] and t["current_version"] != draft["draft_version"]
    titles = [s["title"] for s in t["draft"]["sections"]]
    for title in ("Customer / contact details", "Business details", "Income details", "Vehicle requirement",
                  "Used vehicle details", "BT / Top-up details", "Existing fleet details",
                  "Partners / Directors credit history", "Firm credit history", "Document availability"):
        assert title in titles
    lib = qt.library()
    for key, *_ in F.NEW_QUESTIONS:
        assert key in lib


def test_draft_passes_the_publish_checks(draft):
    snap = qt_admin.template(F.CATEGORY)["draft"]
    qt_admin.validate_sections(snap["sections"])
    assert qt_checks.blocking(snap, qt.library()) == []
    keys = _items(snap)
    for k in (m["key"] for m in snap["min_keys"]):    # engine minimum keys are still asked
        assert k in keys or k in ("veh_cost", "onroad")


def test_conditions_follow_the_form(draft):
    snap = qt_admin.template(F.CATEGORY)["draft"]
    sec = {s["key"]: s for s in snap["sections"]}
    show = lambda s, a: conditions.evaluate(sec[s]["when"], a)      # noqa: E731
    assert not show("used", {"cv_request": S.CV_REQ[0]}) and show("used", {"cv_request": S.CV_REQ[1]})
    assert show("bt", {"cv_request": S.CV_REQ[3]}) and not show("bt", {"cv_request": S.CV_REQ[1]})
    assert not show("fleet", {"fleet_total": "0"}) and show("fleet", {"fleet_total": "4"})
    for s in ("pd_credit", "firm_credit"):
        assert not show(s, {"constitution": "Proprietorship"}) and show(s, {"constitution": "LLP"})
    reason = _items(snap)["cv_pd_issue_reason"][1]["when"]
    assert not conditions.evaluate(reason, {"cv_pd_credit": "Clean"})
    assert conditions.evaluate(reason, {"cv_pd_credit": "Major issues"})


def test_refuses_to_overwrite_an_admin_draft(draft):
    with pytest.raises(SystemExit):
        F.run()
    assert F.run(force=True)["draft_version"] == draft["draft_version"]
