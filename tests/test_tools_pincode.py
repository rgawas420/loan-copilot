"""Tools > Bank-wise PIN Code List (PARTNER_TOOLS_PROMPT.md Stage 4): reading PIN cells and status words, guessing
the columns, importing serviceable / negative / mixed lists (main and negative-area slots), the partner tool, the
reverse view, the rules engine's PIN check and who may use what."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.rag import rules
from app.rag.policies import Program
from app.services import accounts, lender_lists, pin_lists


def _client(role=None, kind="partner"):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"pin-{uuid.uuid4().hex[:8]}@example.com", "name": "P",
                                           "password": "correct-horse", "account_type": kind})
    assert r.status_code == 200, r.text
    if role:
        accounts.update_user(r.json()["user"]["id"], -1, role=role)
    return c


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_pincode", "on")
    from app.services import places                                      # no India Post calls in tests
    monkeypatch.setattr(places, "pin_place", lambda pin: {"city": "Pune", "district": "Pune", "state": "Maharashtra"})


def _lender():
    return f"Zeta Pin Lender {uuid.uuid4().hex[:6]}"


MIXED = ("PIN Code,City,State,Status,Branch\n"
         "411001,Pune,Maharashtra,Serviceable,Pune Camp\n"
         "411002,Pune,Maharashtra,Negative,Pune Camp\n"
         "411003,Pune,Maharashtra,OGL,\n"
         "411004,Pune,Maharashtra,Maybe later,\n"              # unread: kept, never used
         "411001,Pune,Maharashtra,Negative,\n"                 # a repeat: the negative mark wins
         "12345,Bad,,Serviceable,\n")                          # not a PIN: skipped


def _import(admin, lender, csv=MIXED, kind="", approve=True, list_date="2026-11-01", name="pins.csv", **extra):
    up = admin.post("/api/admin/lender-lists/upload?list_type=pin", files={"file": (name, csv.encode())})
    assert up.status_code == 200, up.text
    p = up.json()
    body = {"list_type": "pin", "token": p["token"], "sheet": p["sheet"], "header_row": p["header_row"],
            "mapping": p["mapping"], "lender": lender, "kind": kind, "list_date": list_date, **extra}
    r = admin.post("/api/admin/lender-lists/import", json=body)
    assert r.status_code == 200, r.text
    lst = r.json()
    if approve:
        a = admin.post(f"/api/admin/lender-lists/{lst['id']}/approve")
        assert a.status_code == 200, a.text
        lst = a.json()
    return lst


# ------------------------------------------------------------------ reading cells
@pytest.mark.parametrize("cell,pin", [("411001", "411001"), (" 411 001 ", "411001"), ("411001.0", "411001"),
                                      ("411-001", "411001"), ("011001", ""), ("41100", ""), ("4110011", ""),
                                      ("Pune", ""), (None, "")])
def test_clean_pin(cell, pin):
    assert pin_lists.clean_pin(cell) == pin


@pytest.mark.parametrize("cell,status", [("Serviceable", "serviceable"), ("YES", "serviceable"), ("Y", "serviceable"),
                                         ("Negative", "negative"), ("Not Serviceable", "negative"),
                                         ("NON-SERVICEABLE", "negative"), ("No", "negative"), ("n", "negative"),
                                         ("OGL", "ogl"), ("Out of Geo Limits", "ogl"), ("IGL", "serviceable"),
                                         ("maybe later", "unread"), ("", "unread")])
def test_status_words(cell, status):
    assert pin_lists.read_status(cell) == status


def test_a_blank_status_is_the_lists_kind():
    assert pin_lists.read_status("", "negative") == "negative"


def test_header_and_column_guesses():
    rows = [["Sr", "Pincode", "Location", "District", "State", "Status"], ["1", "411001", "Camp", "Pune", "MH", "Yes"]]
    assert pin_lists.guess_header(rows) == 0
    assert pin_lists.guess_mapping(rows[0], rows[1:]) == {"pin": 1, "status": 5, "city": 2, "district": 3, "state": 4,
                                                          "branch": None, "note": None}
    bare = [["411001"], ["411002"], ["560001"]]
    assert pin_lists.guess_header(bare) == -1                      # no header row: the first row is a PIN
    assert pin_lists.guess_mapping(["Column A"], bare)["pin"] == 0
    odd = [["Area", "Code"], ["Camp", "411001"], ["Shivaji Nagar", "411005"]]
    assert pin_lists.guess_mapping(odd[0], odd[1:])["pin"] == 1    # found from the data, not the heading
    typed = [["Pincode Type", "Pin"], ["Urban", "411001"]]
    assert pin_lists.guess_mapping(typed[0], typed[1:])["pin"] == 1


# ------------------------------------------------------------------ importing
def test_mixed_import_reads_statuses_and_shows_how_each_value_was_read(on):
    admin, lender = _client("admin"), _lender()
    p = admin.post("/api/admin/lender-lists/upload?list_type=pin",
                   files={"file": ("Utkarsh BL PIN list 15-Oct-2026.csv", MIXED.encode())}).json()
    assert p["list_type"] == "pin" and p["header_row"] == 0 and p["mapping"]["pin"] == 0
    assert p["mapping"]["status"] == 3 and p["product"] == "Business Loan"
    d = _import(admin, lender, approve=False)
    assert d["status"] == "draft" and d["kind"] == "mixed" and d["rows"] == 4 and d["skipped"] == 2
    assert d["summary"] == {"serviceable": 1, "negative": 2, "ogl": 1, "unread": 1}
    assert d["categories"]["Maybe later"] == {"status": "unread", "rows": 1}
    first = next(x for x in d["sample"] if x["pin"] == "411001")
    assert first["status"] == "negative" and first["branch"] == "Pune Camp"
    assert lender not in pin_lists.active_lenders()                # a draft is not read


def test_bare_column_import_and_kind_checks(on):
    admin, lender = _client("admin"), _lender()
    csv = "411001\n411 002\n560001\n560002\n560003\nnot a pin\n"
    up = admin.post("/api/admin/lender-lists/upload?list_type=pin", files={"file": ("p.csv", csv.encode())}).json()
    assert up["header_row"] == -1 and up["header"][0] == "Column A"
    base = {"list_type": "pin", "token": up["token"], "sheet": up["sheet"], "header_row": -1, "mapping": up["mapping"],
            "lender": lender, "list_date": "2026-11-01"}

    def bad(**kw):
        r = admin.post("/api/admin/lender-lists/import", json={**base, **kw})
        assert r.status_code == 422, r.text
        return " ".join(r.json()["detail"]["problems"])
    assert "mixed list needs" in bad(kind="mixed")
    assert "Choose the column with the PIN" in bad(mapping={**up["mapping"], "pin": None})
    assert "future" in bad(list_date="2099-01-01")
    assert "serviceable PIN codes, negative-area" in bad(kind="approved")
    d = admin.post("/api/admin/lender-lists/import", json=base).json()
    assert d["kind"] == "serviceable" and d["rows"] == 5 and d["skipped"] == 1
    neg = admin.put(f"/api/admin/lender-lists/{d['id']}", json={"kind": "negative"}).json()
    assert neg["kind"] == "negative"
    assert admin.get(f"/api/admin/lender-lists/{d['id']}").json()["summary"] == {"negative": 5}
    assert admin.put(f"/api/admin/lender-lists/{d['id']}", json={"kind": "mixed"}).status_code == 422
    company = admin.post("/api/admin/lender-lists/import", json={**base, "list_type": "company", "kind": "category"})
    assert company.status_code in (404, 422)                       # company lists off; no header row is PIN-only


def test_main_and_negative_lists_are_separate_slots(on):
    admin, lender = _client("admin"), _lender()
    main = _import(admin, lender, csv="Pincode\n411001\n411002\n")
    neg = _import(admin, lender, csv="Pincode\n411002\n400001\n", kind="negative")
    assert main["status"] == "active" and neg["status"] == "active"
    assert admin.get(f"/api/admin/lender-lists/{main['id']}").json()["status"] == "active"
    newer = _import(admin, lender, csv="Pincode\n411001\n")
    assert newer["version"] == 2
    assert admin.get(f"/api/admin/lender-lists/{main['id']}").json()["status"] == "archived"
    assert admin.get(f"/api/admin/lender-lists/{neg['id']}").json()["status"] == "active"
    listing = admin.get("/api/admin/lender-lists?list_type=pin").json()
    assert listing["kinds"] == ["serviceable", "negative", "mixed"]
    assert {x["id"] for x in listing["lists"]} >= {main["id"], neg["id"], newer["id"]}


# ------------------------------------------------------------------ the tool
def test_the_tool_shows_each_lenders_word_on_a_pin(on):
    admin, partner = _client("admin"), _client()
    mixed, only_neg, main_neg, gone = _lender(), _lender(), _lender(), _lender()
    _import(admin, mixed)
    _import(admin, only_neg, csv="Pincode\n400001\n", kind="negative")
    _import(admin, main_neg, csv="Pincode\n411002\n")
    _import(admin, main_neg, csv="Pincode\n411002\n", kind="negative")
    old = _import(admin, gone, csv="Pincode\n411002\n")
    admin.post(f"/api/admin/lender-lists/{old['id']}/withdraw")

    def look(pin):
        r = partner.post("/api/tools/pincode", json={"pin": pin})
        assert r.status_code == 200, r.text
        return r.json(), {x["lender"]: x for x in r.json()["results"]}
    got, by = look("411 002")
    assert got["pin"] == "411002" and got["place"]["state"] == "Maharashtra"
    assert by[mixed]["status"] == "negative" and by[mixed]["text"] == "Negative area"
    assert by[mixed]["list_date"] == "2026-11-01" and by[mixed]["branch"] == "Pune Camp"
    assert by[only_neg]["status"] == "not_negative" and "negative-area list" in by[only_neg]["text"]
    assert by[main_neg]["status"] == "negative"                    # the negative-area list wins
    assert gone in got["not_loaded"] and got["indicative"] == lender_lists.INDICATIVE
    _, by = look("411003")
    assert by[mixed]["status"] == "ogl"
    _, by = look("411004")
    assert by[mixed]["status"] == "not_listed"                     # an unread status is never used
    assert by[mixed]["text"] == f"Not in {mixed}'s PIN list loaded in the app"
    _, by = look("400001")
    assert by[only_neg]["status"] == "negative" and by[main_neg]["status"] == "not_listed"
    assert "approved" not in str(look("411001")[0]).lower()
    assert partner.post("/api/tools/pincode", json={"pin": "4110"}).status_code == 422
    opts = partner.get("/api/tools/pincode/options").json()
    assert opts["products"][0] == "Personal Loan" and mixed in opts["lenders"]


def test_the_reverse_view_lists_a_lenders_pins_by_place_or_prefix(on):
    admin, partner, lender = _client("admin"), _client(), _lender()
    _import(admin, lender)

    def rev(q, who=lender):
        return partner.post("/api/tools/pincode/lender", json={"lender": who, "q": q})
    r = rev("pune")
    assert r.status_code == 200, r.text
    assert [x["pin"] for x in r.json()["pins"]] == ["411001", "411002", "411003"]   # the unread row is left out
    assert [x["pin"] for x in rev("41100").json()["pins"]] == ["411001", "411002", "411003"]
    assert rev("camp").json()["pins"][0]["branch"] == "Pune Camp"
    assert rev("delhi").json()["pins"] == []
    assert rev("p").status_code == 422
    assert rev("pune", who="Nobody Bank").status_code == 422


# ------------------------------------------------------------------ New Chat: the PIN code check
def test_the_rules_engine_reads_the_pin_lists_only_when_switched_on(on, monkeypatch):
    admin, lender, other = _client("admin"), _lender(), _lender()
    _import(admin, lender)

    def checks(case, who=lender, loan_type="Personal Loan"):
        p = Program(id=who, lender=who, name="PL", loan_type=loan_type)
        return [c for c in rules.checkpoint_checks(p, {"profile": "Salaried", **case}) if c[0] == "PIN code"]
    neg = checks({"pin": "411002"})
    assert neg[0][1] == rules.FAIL and "negative-area list" in neg[0][2] and "2026-11-01" in neg[0][2]
    assert checks({"pin": "411001"})[0][1] == rules.FAIL                   # the repeat marked it negative
    assert checks({"pin": "411003"})[0][1] == rules.UNKNOWN                # OGL: ask the lender
    assert checks({"pin": "560001"})[0][1] == rules.UNKNOWN                # not in the list: no fail
    both = checks({"pin": "560001", "office_pin": "411002"})
    assert [c[1] for c in both] == [rules.UNKNOWN, rules.FAIL] and "Workplace" in both[1][2]
    assert checks({})[0][1] == rules.UNKNOWN                               # PIN not asked yet
    assert checks({"pin": "411002"}, who=other) == []                      # no list: nothing
    assert checks({"pin": "411002"}, loan_type="Home Loan") == []          # lists are per loan type
    _import(admin, other, csv="Pincode\n411002\n", kind="negative")
    assert checks({"pin": "560001"}, who=other) == []                      # outside a negative list: nothing
    from app.rag import checklist
    assert checklist.CRITERION_CHECKPOINT["PIN code"] == 4
    monkeypatch.setattr(get_settings(), "tool_pincode", "admin")
    assert checks({"pin": "411002"}) == []                                 # admin preview: New Chat as before


# ------------------------------------------------------------------ switches and access
def test_switches_and_access(monkeypatch):
    partner, admin = _client(), _client("admin")
    assert partner.post("/api/tools/pincode", json={"pin": "411001"}).status_code == 404     # all off
    assert admin.get("/api/admin/lender-lists?list_type=pin").status_code == 404
    monkeypatch.setattr(get_settings(), "tools_page", "on")
    monkeypatch.setattr(get_settings(), "tool_pincode", "admin")
    assert admin.get("/api/admin/lender-lists/status").json() == {"mode": "admin", "company": "off", "pin": "admin"}
    assert admin.get("/api/admin/lender-lists?list_type=company").status_code == 404     # only PIN lists on
    assert admin.get("/api/admin/lender-lists?list_type=pin").status_code == 200
    assert all(t["id"] != "pincode" for t in partner.get("/api/tools").json()["tools"])
    assert partner.post("/api/tools/pincode", json={"pin": "411001"}).status_code == 404
    k = next(t for t in admin.get("/api/tools").json()["tools"] if t["id"] == "pincode")
    assert k["preview"] is True and k["group"] == "personal"
    assert partner.get("/api/admin/lender-lists?list_type=pin").status_code == 403
    monkeypatch.setattr(get_settings(), "tool_pincode", "on")
    assert any(t["id"] == "pincode" for t in partner.get("/api/tools").json()["tools"])
    monkeypatch.setattr(get_settings(), "account_types", "on")
    customer = _client(kind="customer")
    assert all(t["id"] != "pincode" for t in customer.get("/api/tools").json()["tools"])
    r = customer.post("/api/tools/pincode", json={"pin": "411001"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_for_account"
