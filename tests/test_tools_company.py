"""Tools > Company Category Check (PARTNER_TOOLS_PROMPT.md Stage 3): company-name matching, importing a lender's
company list (upload, preview, draft, approve, versions), the partner tool, the rules engine's checkpoint 20 and who
may use what."""
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import company_names, rules
from app.rag.policies import Program
from app.services import accounts, lender_lists


def _client(role=None, kind="partner"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"co-{uuid.uuid4().hex[:8]}@example.com", "name": "C",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    if role:
        accounts.update_user(r.json()["user"]["id"], -1, role=role)
    return c


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_company_category", "on")


def _lender():
    return f"Zeta Test Lender {uuid.uuid4().hex[:6]}"            # unknown to the app: kept as written


CSV = ("Employer list as on 01-Nov-2026,,,\n"                      # a title row above the header
       "Sr No,Company Name,Category,City\n"
       "1,INFOSYS LIMITED,CAT A,Pune\n"
       "2,Tata Consultancy Services Ltd,CAT A,Mumbai\n"
       "3,The Acme Widgets Pvt. Ltd.,CAT B,Nashik\n"
       "4,,CAT B,\n"                                               # no name: skipped
       "5,Infosys Ltd,CAT A,Pune\n"                                # the same company again: skipped
       "6,Bharat Forge & Co,CAT C,Pune\n")


def _import(admin, lender, csv=CSV, kind="category", min_salary=None, approve=True, list_date="2026-11-01",
            name="employers.csv"):
    up = admin.post("/api/admin/lender-lists/upload", files={"file": (name, csv.encode())})
    assert up.status_code == 200, up.text
    p = up.json()
    r = admin.post("/api/admin/lender-lists/import", json={
        "token": p["token"], "sheet": p["sheet"], "header_row": p["header_row"], "mapping": p["mapping"],
        "lender": lender, "kind": kind, "list_date": list_date,
        "min_salary": min_salary if min_salary is not None else {"CAT A": "25,000", "CAT B": "35000"}})
    assert r.status_code == 200, r.text
    lst = r.json()
    if approve:
        lst = admin.post(f"/api/admin/lender-lists/{lst['id']}/approve").json()
    return lst


# ------------------------------------------------------------------ names
@pytest.mark.parametrize("a,b", [("Infosys Ltd", "INFOSYS LIMITED"), ("The Infosys Limited.", "infosys"),
                                 ("Acme Widgets Pvt. Ltd.", "ACME WIDGETS PRIVATE LIMITED"),
                                 ("Acme Widgets P.Ltd", "Acme Widgets"), ("Bharat Forge & Co", "bharat forge and"),
                                 ("L&T Infotech Ltd", "L & T Infotech Limited"), ("Zoho Corporation", "ZOHO CORP")])
def test_the_same_company_written_differently(a, b):
    assert company_names.same_company(a, b)


@pytest.mark.parametrize("a,b", [("Tata Consultancy Services", "Tata Services"), ("Accenture Solutions India", "Accenture"),
                                 ("Infosys", "Infosys BPM"), ("", "")])
def test_different_companies_stay_different(a, b):
    assert not company_names.same_company(a, b)


def test_close_names_are_suggestions_never_the_same_key():
    cands = [(n, company_names.key(n)) for n in ("Infosys Limited", "Infosys BPM Ltd", "Infotech Ltd", "Wipro")]
    got = [n for n, _ in company_names.close_matches(company_names.key("Infosis Ltd"), cands)]
    assert got[0] == "Infosys Limited" and "Wipro" not in got
    assert company_names.close_matches(company_names.key("Infosys"), cands)[0][0] != "Infosys Limited"
    assert company_names.key("Limited") == "limited"                 # a name that is only a legal word is kept


def test_the_rules_approved_company_check_reads_names_the_same_way():
    p = Program(id="x", lender="X Bank", name="PL", loan_type="Personal Loan", approved_companies=["INFOSYS LIMITED"])
    got = [c for c in rules.checkpoint_checks(p, {"profile": "Salaried", "employer": "Infosys Ltd"})
           if c[0] == "Approved company"]
    assert got and got[0][1] == rules.PASS


# ------------------------------------------------------------------ importing
def test_upload_preview_guesses_the_header_columns_lender_and_date(on):
    admin = _client("admin")
    p = admin.post("/api/admin/lender-lists/upload",
                   files={"file": ("Utkarsh Company List 15-Oct-2026.csv", CSV.encode())}).json()
    assert p["header_row"] == 1 and p["header"][1] == "Company Name"
    assert p["mapping"] == {"name": 1, "category": 2, "cin": None, "city": 3}
    assert p["lender"] == "Utkarsh Small Finance Bank" and p["rows"][0][1] == "INFOSYS LIMITED"
    bad = admin.post("/api/admin/lender-lists/upload", files={"file": ("notes.pdf", b"%PDF-1.4")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "list_input"


def test_header_guess_reads_joined_export_headings_not_company_names_in_the_data():
    rows = [["EMPLOYERID", "EMPLOYERNAME"], ["742", "FINOLEX INDUSTRIES LIMITED"],
            *[[str(i), f"ACME {i} PRIVATE LIMITED"] for i in range(15)], ["2558", "KIRLOSKAR PNEUMATIC COMPANY LIMITED"]]
    assert lender_lists.guess_header(rows) == 0
    assert lender_lists.guess_mapping(rows[0]) == {"name": 1, "category": None, "cin": None, "city": None}
    assert lender_lists.guess_mapping(["Sr No", "Emp_Category", "Company_Name", "COMPANY_CITY", "CIN"]) == \
        {"name": 2, "category": 1, "cin": 4, "city": 3}


def test_xlsx_import_draft_then_approve_versions_restore_withdraw(on):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Companies"
    ws.append(["Employer", "Cat", "CIN"])
    ws.append(["Infosys Limited", "Super A", "L85110KA1981PLC013115"])
    ws.append(["Wipro Ltd", "Cat 1", ""])
    buf = io.BytesIO()
    wb.save(buf)
    admin, lender = _client("admin"), _lender()
    p = admin.post("/api/admin/lender-lists/upload", files={"file": ("list.xlsx", buf.getvalue())}).json()
    assert p["sheets"] == ["Companies"] and p["mapping"]["name"] == 0 and p["mapping"]["category"] == 1
    body = {"token": p["token"], "sheet": "Companies", "header_row": 0, "mapping": p["mapping"], "lender": lender,
            "kind": "category", "list_date": "2026-10-01", "min_salary": {"Super A": "20000"}}
    d = admin.post("/api/admin/lender-lists/import", json=body).json()
    assert d["status"] == "draft" and d["rows"] == 2 and d["categories"] == {"Super A": 1, "Cat 1": 1}
    assert d["sample"][0]["name"] == "Infosys Limited" and d["sample"][0]["cin"] == "L85110KA1981PLC013115"
    assert lender not in lender_lists.active_lenders()                 # a draft is not read
    v1 = admin.post(f"/api/admin/lender-lists/{d['id']}/approve").json()
    assert v1["status"] == "active" and v1["version"] == 1
    assert admin.put(f"/api/admin/lender-lists/{v1['id']}", json={"note": "x"}).status_code == 422   # approved: copy it

    v2 = _import(admin, lender)                                          # a newer list for the same lender
    assert v2["version"] == 2 and admin.get(f"/api/admin/lender-lists/{v1['id']}").json()["status"] == "archived"
    assert lender_lists.company_status("Wipro", lender) == {**lender_lists.company_status("Wipro", lender),
                                                           "listed": False}
    back = admin.post(f"/api/admin/lender-lists/{v1['id']}/restore").json()
    assert back["status"] == "active" and lender_lists.company_status("Wipro", lender)["category"] == "Cat 1"
    copy = admin.post(f"/api/admin/lender-lists/{v1['id']}/copy").json()
    assert copy["status"] == "draft" and copy["rows"] == 2
    ed = admin.put(f"/api/admin/lender-lists/{copy['id']}", json={"min_salary": {"Cat 1": "40,000"}}).json()
    v3 = admin.post(f"/api/admin/lender-lists/{ed['id']}/approve").json()
    assert v3["version"] == 3 and v3["min_salary"] == {"Cat 1": 40000.0}
    assert admin.post(f"/api/admin/lender-lists/{v3['id']}/withdraw").json()["status"] == "archived"
    assert lender not in lender_lists.active_lenders()
    acts = {a["action"] for a in admin.get("/api/admin/activity").json()["activity"]}
    assert {"lender_list_imported", "lender_list_approved", "lender_list_restored", "lender_list_copied",
            "lender_list_withdrawn"} <= acts


def test_import_checks(on):
    admin, lender = _client("admin"), _lender()
    up = admin.post("/api/admin/lender-lists/upload", files={"file": ("e.csv", CSV.encode())}).json()
    base = {"token": up["token"], "sheet": up["sheet"], "header_row": 1, "mapping": up["mapping"], "lender": lender,
            "kind": "category", "list_date": "2026-11-01"}

    def bad(**kw):
        r = admin.post("/api/admin/lender-lists/import", json={**base, **kw})
        assert r.status_code == 422, r.text
        return r.json()["detail"]["problems"]
    assert "Choose the lender" in bad(lender="")[0]
    assert "column with the category" in bad(mapping={**up["mapping"], "category": None})[0]
    assert "not in the list" in bad(min_salary={"CAT Z": "30000"})[0]
    assert "monthly amount" in bad(min_salary={"CAT A": "-5"})[0]
    assert "future" in bad(list_date="2099-01-01")[0]
    d = admin.post("/api/admin/lender-lists/import", json={**base, "list_date": None}).json()
    assert d["rows"] == 4 and d["skipped"] == 2                         # the blank name and the repeat
    assert admin.post(f"/api/admin/lender-lists/{d['id']}/approve").status_code == 422   # needs the list date
    assert admin.post(f"/api/admin/lender-lists/{d['id']}/reject").json()["status"] == "rejected"
    assert all(x["id"] != d["id"] for x in admin.get("/api/admin/lender-lists").json()["lists"])
    assert admin.post("/api/admin/lender-lists/preview", json={"kb_path": "../../.env"}).status_code == 422
    assert admin.post("/api/admin/lender-lists/preview", json={"token": "nope"}).status_code == 422


# ------------------------------------------------------------------ the tool
def test_the_tool_shows_each_lenders_category_salary_check_and_suggestions(on):
    admin, partner = _client("admin"), _client()
    a, b, gone = _lender(), _lender(), _lender()
    _import(admin, a)
    _import(admin, b, csv="Company,Category\nWipro Ltd,Gold\n", min_salary={})
    old = _import(admin, gone, csv="Company,Category\nInfosys,Cat X\n", min_salary={})
    admin.post(f"/api/admin/lender-lists/{old['id']}/withdraw")

    r = partner.post("/api/tools/company", json={"company": "Infosys Ltd", "salary": "30k"})
    assert r.status_code == 200, r.text
    got = r.json()
    mine = {x["lender"]: x for x in got["results"] if x["lender"] in (a, b)}
    assert mine[a]["status"] == "listed" and mine[a]["category"] == "CAT A" and mine[a]["matched"] == "INFOSYS LIMITED"
    assert mine[a]["min_salary"] == 25000 and mine[a]["salary_check"] == "meets" and mine[a]["list_date"] == "2026-11-01"
    assert mine[b]["status"] == "not_listed" and mine[b]["text"] == f"Not in {b}'s list loaded in the app"
    assert gone in got["not_loaded"] and got["indicative"] == lender_lists.INDICATIVE
    assert "approved" not in r.text.lower().replace("approved-company", "")      # never "approved" / "not approved"

    acme = partner.post("/api/tools/company", json={"company": "acme widgets", "salary": "30,000"}).json()
    assert {x["lender"]: x for x in acme["results"]}[a]["salary_check"] == "below"
    no_sal = partner.post("/api/tools/company", json={"company": "Bharat Forge and Co"}).json()
    assert {x["lender"]: x for x in no_sal["results"]}[a]["salary_check"] == "no_minimum"   # CAT C: none loaded

    typo = partner.post("/api/tools/company", json={"company": "Infosis Limited"}).json()
    assert all(x["status"] == "not_listed" for x in typo["results"] if x["lender"] in (a, b))
    assert "INFOSYS LIMITED" in typo["suggestions"]                      # offered, never used as the match
    assert partner.post("/api/tools/company", json={"company": "Pvt Ltd"}).status_code == 200
    assert partner.post("/api/tools/company", json={"company": "  ", "salary": ""}).status_code == 422
    assert partner.post("/api/tools/company", json={"company": "Infosys", "salary": "lots"}).status_code == 422


# ------------------------------------------------------------------ New Chat: checkpoint 20
def test_checkpoint_20_reads_the_lenders_list_only_when_switched_on(on, monkeypatch):
    admin = _client("admin")
    cat_lender, appr_lender = _lender(), _lender()
    _import(admin, cat_lender)
    _import(admin, appr_lender, csv="Company\nInfosys Ltd\n", kind="approved", min_salary={})

    def checks(lender, case, loan_type="Personal Loan", **kw):
        p = Program(id=lender, lender=lender, name="PL", loan_type=loan_type, **kw)
        return {c[0]: c for c in rules.checkpoint_checks(p, {"profile": "Salaried", **case})
                if c[0] in ("Company list", "Salary for employer category")}

    got = checks(cat_lender, {"employer": "Infosys Ltd", "net_salary": "22000"})
    assert got["Company list"][1] == rules.PASS and "CAT A" in got["Company list"][2] and "2026-11-01" in got["Company list"][2]
    assert got["Salary for employer category"][1] == rules.FAIL
    assert checks(cat_lender, {"employer": "Infosys Ltd", "net_salary": "40000"})["Salary for employer category"][1] == rules.PASS
    unlisted = checks(cat_lender, {"employer": "Unknown Startup Pvt Ltd"})["Company list"]
    assert unlisted[1] == rules.UNKNOWN and "Not in" in unlisted[2]                 # category list: no fail
    assert checks(appr_lender, {"employer": "Unknown Startup"})["Company list"][1] == rules.FAIL
    assert checks(appr_lender, {"employer": "INFOSYS LIMITED"})["Company list"][1] == rules.PASS
    assert checks(cat_lender, {})["Company list"][1] == rules.UNKNOWN               # employer not asked yet
    assert checks(cat_lender, {"employer": "Infosys"}, loan_type="Home Loan") == {}
    assert checks("Lender Without A List", {"employer": "Infosys"}) == {}
    own = checks(cat_lender, {"employer": "Infosys", "employer_category": "CAT A", "net_salary": "22000"},
                 min_salary_by_category={"CAT A": 20000})
    assert own["Salary for employer category"][1] == rules.PASS                     # the program's own table wins
    from app.rag import checklist
    assert checklist.CRITERION_CHECKPOINT["Company list"] == 20
    monkeypatch.setattr(get_settings(), "tool_company_category", "admin")
    assert checks(cat_lender, {"employer": "Infosys Ltd"}) == {}                     # admin preview: New Chat as before


# ------------------------------------------------------------------ switches and access
def test_switches_and_access(monkeypatch):
    partner, admin = _client(), _client("admin")
    assert partner.post("/api/tools/company", json={"company": "Infosys"}).status_code == 404     # all off
    assert admin.get("/api/admin/lender-lists").status_code == 404
    assert admin.get("/api/admin/lender-lists/status").json()["mode"] == "off"
    assert partner.get("/api/admin/lender-lists/status").status_code == 403
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_company_category", "admin")
    assert all(t["id"] != "company" for t in partner.get("/api/tools").json()["tools"])
    assert partner.post("/api/tools/company", json={"company": "Infosys"}).status_code == 404
    k = next(t for t in admin.get("/api/tools").json()["tools"] if t["id"] == "company")
    assert k["preview"] is True and admin.post("/api/tools/company", json={"company": "Infosys"}).status_code == 200
    assert partner.get("/api/admin/lender-lists").status_code == 403
    monkeypatch.setattr(get_settings(), "tool_company_category", "on")
    assert any(t["id"] == "company" for t in partner.get("/api/tools").json()["tools"])
    monkeypatch.setattr(get_settings(), "account_types", "on")
    customer = _client(kind="customer")
    assert all(t["id"] != "company" for t in customer.get("/api/tools").json()["tools"])
    r = customer.post("/api/tools/company", json={"company": "Infosys"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_for_account"
