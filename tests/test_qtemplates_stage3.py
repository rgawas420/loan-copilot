"""Customer input templates, stage 3: the admin editor's backend (library, translations, drafts, publish checks,
status, duplicate, delete) and that a published edit reaches New Chat without a deploy."""
import copy
import uuid

import pytest

from app.core.config import get_settings
from app.rag import questionnaire as qn
from app.rag.qtemplates import flow as tflow
from app.services import accounts, qt_admin, qt_checks
from app.services import question_templates as qt
from tests.test_chat_stream import _user

API = "/api/admin/templates"


@pytest.fixture
def admin():
    qt.init_db()
    tflow.clear_cache()
    c, u = _user()
    accounts.update_user(u["id"], -1, role="admin")
    return c


def _restore(category: str, version: int):
    """Put a template back on a given version (tests share one database)."""
    from contextlib import closing
    with closing(qt._conn()) as c:
        c.execute("DELETE FROM qt_template_versions WHERE category=? AND version>?", (category, version))
        c.execute("UPDATE qt_templates SET current_version=?, status='published' WHERE category=?", (version, category))
        c.commit()
    tflow.clear_cache()


def test_only_admins_reach_the_editor(admin):
    partner, _ = _user()
    assert partner.get(API).status_code == 403
    sm, su = _user()
    accounts.update_user(su["id"], -1, role="support_manager")
    assert sm.get(API).status_code == 403 and sm.put(f"{API}/home_loan/draft", json={"sections": [{}]}).status_code == 403
    r = admin.get(API).json()
    hl = next(t for t in r["templates"] if t["category"] == "home_loan")
    assert hl["current_version"] == 1 and hl["questions"] > 50 and hl["used_in_calculations"] > 10


def test_library_shows_usage_and_what_feeds_calculations(admin):
    qs = {q["key"]: q for q in admin.get(f"{API}/library").json()["questions"]}
    assert qs["net_salary"]["used_in_calculations"] and "Home Loan" in qs["net_salary"]["used_in"]
    assert qs["itr_turnover"]["feeds"] == ["turnover"] and qs["itr_turnover"]["used_in_calculations"]
    assert not qs["designation"]["used_in_calculations"]                # information only
    assert qs["name"]["personal"]
    found = admin.get(f"{API}/library?q=salary").json()["questions"]
    assert found and all("salary" in q["key"] or "salary" in q["label"].lower() for q in found)


def test_question_create_edit_translate_and_guards(admin):
    key = f"q_{uuid.uuid4().hex[:8]}"
    body = {"key": key, "type": "single", "label": "Has a GST number?", "options": ["Yes", "No"]}
    assert admin.post(f"{API}/library", json=body).status_code == 200
    assert admin.post(f"{API}/library", json=body).status_code == 409                    # exists
    assert admin.post(f"{API}/library", json={**body, "key": "Bad Key"}).status_code == 400
    assert admin.post(f"{API}/library", json={**body, "key": key + "x", "options": []}).status_code == 400
    r = admin.put(f"{API}/library/{key}", json={**body, "label": "GST registered?"})
    assert r.status_code == 200 and r.json()["label"] == "GST registered?"
    assert admin.put(f"{API}/library/{key}", json={**body, "key": "other"}).status_code == 400   # key never changes
    t = admin.put(f"{API}/library/{key}/translation", json={"lang": "hi", "label": "जीएसटी पंजीकृत?",
                                                            "option_labels": ["हाँ", "नहीं"]})
    assert t.status_code == 200
    assert admin.put(f"{API}/library/{key}/translation", json={"lang": "hi", "option_labels": ["हाँ"]}).status_code == 400
    assert admin.put(f"{API}/library/{key}/translation", json={"lang": "fr"}).status_code == 422
    q = next(x for x in admin.get(f"{API}/library?q={key}").json()["questions"] if x["key"] == key)
    assert q["translations"]["hi"]["label"] == "जीएसटी पंजीकृत?"
    # a seed (9PAISA) question cannot be deleted, nor a personal one made non-personal; its type cannot change
    assert admin.delete(f"{API}/library/net_salary").status_code == 409
    nm = admin.get(f"{API}/library?q=name").json()["questions"]
    name = next(x for x in nm if x["key"] == "name")
    assert admin.put(f"{API}/library/name", json={**{k: name[k] for k in ("key", "type", "label")},
                                                  "personal": False}).status_code == 409
    assert admin.put(f"{API}/library/net_salary", json={"key": "net_salary", "type": "text",
                                                        "label": "x"}).status_code == 409
    assert admin.delete(f"{API}/library/{key}").status_code == 200                       # unused: deletable


def test_edit_publish_and_new_chat_follows_without_a_deploy(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    d = admin.get(f"{API}/personal_loan").json()
    assert d["current"] and d["draft"] is None and d["read_only"]["min_keys"]
    old_case = qn.prune_case({"loan_type": "Personal Loan"})
    sections = copy.deepcopy(d["current"]["sections"])
    for s in sections:
        for it in s["items"]:
            if it["key"] == "pl_purpose":
                it["label"] = "What will the loan be used for?"
    cust = next(s for s in sections if s["key"] == "customer")
    cust["items"] = [it for it in cust["items"] if it["key"] != "location"] + \
                    [i for i in cust["items"] if i["key"] == "location"]               # reorder
    emp = next(s for s in sections if s["key"] == "employment")
    for it in emp["items"]:
        if it["key"] == "pf_deducted":
            it["when"] = {"key": "employment_status", "eq": "Permanent"}               # a new condition
    try:
        r = admin.put(f"{API}/personal_loan/draft", json={"sections": sections, "note": "Clearer purpose"})
        assert r.status_code == 200 and r.json()["version"] == 2
        assert admin.get(API).json()["templates"][0] is not None
        assert admin.get(f"{API}/personal_loan/check").json()["problems"] == []
        assert qn.find_question(old_case, "pl_purpose").text == "Loan Purpose"          # drafts never reach partners
        p = admin.post(f"{API}/personal_loan/publish", json={"note": "v2"})
        assert p.status_code == 200 and p.json()["version"] == 2
        new_case = qn.prune_case({"loan_type": "Personal Loan"})
        assert new_case["_template"]["version"] == 2
        assert qn.find_question(new_case, "pl_purpose").text == "What will the loan be used for?"
        assert qn.find_question(old_case, "pl_purpose").text == "Loan Purpose"          # the old case: version 1
        assert qn.find_question({**new_case, "employment_status": "Contractual", "profile": "Salaried"},
                                "pf_deducted") is None
        assert admin.post(f"{API}/personal_loan/publish", json={}).status_code == 409   # no draft
        versions = admin.get(f"{API}/personal_loan").json()["versions"]
        assert [v["version"] for v in versions] == [2, 1] and versions[0]["published_by"]
    finally:
        _restore("personal_loan", 1)


def test_a_draft_that_breaks_lender_matching_cannot_be_published(admin):
    d = admin.get(f"{API}/personal_loan").json()
    sections = copy.deepcopy(d["current"]["sections"])
    for s in sections:
        s["items"] = [dict(it, required=False) if it["key"] == "net_salary" else it
                      for it in s["items"] if it["key"] != "current_job_years"]
    try:
        assert admin.put(f"{API}/personal_loan/draft", json={"sections": sections}).status_code == 200
        chk = admin.get(f"{API}/personal_loan/check").json()
        assert any("current_job_years" in p for p in chk["problems"])
        assert any("net_salary" in p and "optional" in p for p in chk["problems"])
        r = admin.post(f"{API}/personal_loan/publish", json={})
        assert r.status_code == 409 and "current_job_years" in r.json()["detail"]
        assert admin.delete(f"{API}/personal_loan/draft").json()["discarded"]
    finally:
        _restore("personal_loan", 1)


def test_bad_drafts_are_refused_with_a_reason(admin):
    base = admin.get(f"{API}/lrd").json()["current"]["sections"]
    for bad, words in (
        ([{"key": "x", "title": "X", "items": [{"key": "no_such_question"}]}], "no question"),
        ([{"key": "x", "title": "", "items": []}], "title"),
        ([dict(base[0]), dict(base[0])], "used twice"),
        ([{"key": "x", "title": "X", "when": {"key": "nope", "eq": 1}, "items": []}], "Unknown key"),
        ([{"key": "x", "title": "X", "items": [{"key": "lrd_kind", "options": [{"label": "A"}, {"label": "A"}]}]}],
         "same label"),
    ):
        r = admin.put(f"{API}/lrd/draft", json={"sections": bad})
        assert r.status_code == 400 and words in r.json()["detail"], (words, r.text)
    assert admin.get(f"{API}/lrd").json()["draft"] is None
    assert admin.put(f"{API}/nope/draft", json={"sections": base}).status_code == 404


def test_status_duplicate_and_delete(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    try:
        assert admin.put(f"{API}/lrd/status", json={"status": "inactive"}).status_code == 200
        tflow.clear_cache()
        assert "LRD" not in tflow.loan_types()
        assert admin.put(f"{API}/lrd/status", json={"status": "published"}).status_code == 200
        tflow.clear_cache()
        assert "LRD" in tflow.loan_types()
        cat = f"copy_{uuid.uuid4().hex[:6]}"
        r = admin.post(f"{API}/lrd/duplicate", json={"category": cat, "title": "LRD (warehouses)",
                                                     "loan_type": f"LRD Warehouse {cat}"})
        assert r.status_code == 200
        d = admin.get(f"{API}/{cat}").json()
        assert d["status"] == "inactive" and d["draft"] and d["current"] is None
        assert admin.post(f"{API}/lrd/duplicate", json={"category": cat, "title": "Again",
                                                        "loan_type": "Another"}).status_code == 409   # id taken
        assert admin.put(f"{API}/{cat}/status", json={"status": "published"}).status_code == 409   # nothing published
        assert admin.delete(f"{API}/{cat}").status_code == 200
        assert admin.delete(f"{API}/lrd").status_code == 409                                        # published: never
    finally:
        _restore("lrd", 1)


def test_deactivating_a_question_hides_it(admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_templates", "on")
    q = next(x for x in admin.get(f"{API}/library?q=designation").json()["questions"] if x["key"] == "designation")
    body = {k: q[k] for k in ("key", "type", "label")}
    try:
        assert admin.put(f"{API}/library/designation", json={**body, "active": False}).status_code == 200
        case = qn.prune_case({"loan_type": "Home Loan", "profile": "Salaried"})
        assert qn.find_question(case, "designation") is None
    finally:
        admin.put(f"{API}/library/designation", json={**body, "active": True})
        tflow.clear_cache()


def test_checks_report_paths_and_lengths():
    r = qt_checks.report(qt.version("car_loan"), qt.library())
    assert r["problems"] == [] and r["paths"] >= 10 and r["lengths"][0] > 20 and r["required"][1] >= r["required"][0]
