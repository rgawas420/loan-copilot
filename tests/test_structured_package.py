from contextlib import closing

import app.rag.vectorstore as vectorstore
from app.core.config import get_settings
from app.rag import lookup
from app.services import banker_directory as bd
from app.services import knowledge_base as kb, policy_facts


class FakeStore:
    def __init__(self):
        self.docs = {}

    def add_documents(self, docs, ids=None):
        self.docs.update(zip(ids, docs))

    def delete(self, ids=None):
        for item in ids:
            self.docs.pop(item, None)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_sync_imports_structured_rows_and_pending_facts(monkeypatch, tmp_path):
    root = tmp_path / "Urban Money"
    root.mkdir()
    pkg = tmp_path / "Urban_Money_RAG_Data" / "data"
    monkeypatch.setattr(get_settings(), "urban_money_dir", root)
    monkeypatch.setattr(get_settings(), "structured_data_dir", tmp_path / "Urban_Money_RAG_Data")
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    monkeypatch.setattr(vectorstore, "get_vectorstore", lambda: FakeStore())
    from app.services import kb_versions
    kb_versions._invalidate()
    bd._cities.clear()
    bd._city_names.clear()

    _write(pkg / "sources.csv",
           "source_id,source_version_id,title,source_url\n"
           "src1,v1,Connector Pune,https://example.com/src1\n"
           "src2,v2,Code Book,https://example.com/src2\n"
           "src3,v3,Payout Sheet,https://example.com/src3\n"
           "src4,v4,Serviceability,https://example.com/src4\n"
           "src5,v5,HL Policy,https://example.com/src5\n")
    _write(pkg / "contacts.csv",
           "contact_id,name,phone_e164,email,lender_name,product,city,state,contact_role,access_scope,approval_status\n"
           "c1,Ajit Pawar,+919800000001,ajit@example.com,HDFC Bank,Home Loan,Pune,MH,RM,internal_contacts,pending\n")
    _write(pkg / "urban_money_codes.csv",
           "record_id,lender_name,product,code_raw,code_value,requires_lookup,location_scope,approval_status,access_scope,source_id,source_version_id,source_url,locator,quoted_passage\n"
           "r1,Kotak Mahindra Bank,LAP,171504070,171504070,False,,pending,internal_codes,src2,v2,https://example.com/src2,\"{\"\"sheet\"\": \"\"CODES\"\", \"\"row\"\": 2}\",\n")
    _write(pkg / "payouts.csv",
           "record_id,lender_name,product,payout_raw,payout_percent,excel_number_format,basis,conditions,effective_from,effective_to,source_period_hint,approval_status,access_scope,source_id,source_version_id,source_url,locator,quoted_passage\n"
           "p1,HDFC Bank,Home Loan,0.04,4.0,0.00%,,,2026-08-01,,Aug 2026,pending,internal_payouts,src3,v3,https://example.com/src3,\"{\"\"sheet\"\": \"\"PAYOUT\"\", \"\"row\"\": 2}\",\n")
    _write(pkg / "serviceability.csv",
           "record_id,lender_name,product,pincode,city,state,serviceability_status,source_row,approval_status,access_scope,source_id,source_version_id,source_url,locator,quoted_passage\n"
           "s1,HDFC Bank,Home Loan,411001,PUNE,MH,listed_unverified,{},pending,internal,src4,v4,https://example.com/src4,\"{\"\"sheet\"\": \"\"Pins\"\", \"\"row\"\": 2}\",\n")
    _write(pkg / "bank_parameters.csv",
           "rule_id,lender_name,product,program,field,operator,numeric_value,numeric_value_max,text_value,unit,scope,conditions,approval_status,executable,effective_from,effective_to,access_scope,source_id,source_version_id,source_url,locator,quoted_passage\n"
           "b1,HDFC Bank,Home Loan,Salaried,cibil_score,gte,700,,,score,{},[],pending,False,2026-08-01,,internal,src5,v5,https://example.com/src5,\"{\"\"line_start\"\": 10, \"\"line_end\"\": 10}\",Min CIBIL 700\n")

    report = kb.sync()
    assert report["structured_package"]["row_files"] == 4
    assert report["structured_package"]["facts"]["added"] == 1

    with closing(kb._db()) as db:
        assert bd.ready(db)
        recs = bd.records(db, "Pune", "Home Loan", ["HDFC Bank"])
        assert any(r["name"] == "Ajit Pawar" for r in recs)
    code = lookup.find("Kotak Mahindra Bank LAP code", ["Kotak Mahindra Bank"], ["LAP"])
    assert code and "171504070" in "\n".join(code.files[0]["rows"])
    pins = lookup.find("serviceable pincode 411001 for HDFC home loan", ["HDFC Bank"], ["Home Loan"])
    assert pins and "411001" in "\n".join(pins.files[0]["rows"])
    rows = policy_facts.listing(policy_facts.PENDING, 20)
    assert any(r["lender"] == "HDFC Bank" and r["fact"] == "min_cibil" and r["value"] == "700" for r in rows)


def test_contacts_are_split_back_into_their_rm_lists_so_the_newest_list_ranks_first(monkeypatch, tmp_path):
    from app.services import structured_package as sp
    pkg = tmp_path / "data"
    _write(pkg / "sources.csv", "source_id,source_version_id,title,source_url\n"
           "old1,v1,Rm List Jan-2026..xlsx,https://example.com/old\nnew1,v2,Pan India RM List Aug 2026.xlsx,https://example.com/new\n")
    _write(pkg / "contacts.csv",
           "contact_id,name,phone_e164,email,lender_name,product,city,state,contact_role,access_scope,approval_status\n"
           "c1,Old Number,+919800000001,,HDFC Bank,Home Loan,Pune,,banker_or_rm,internal_contacts,pending\n"
           "c2,New Number,+919800000002,,HDFC Bank,Home Loan,Pune,,banker_or_rm,internal_contacts,pending\n"
           "c3,No Evidence,+919800000003,,HDFC Bank,Home Loan,Pune,,connector,internal_contacts,pending\n")
    _write(pkg / "contact_evidence.csv", "evidence_id,contact_id,source_id,source_version_id,source_url,locator,quoted_passage\n"
           "e1,c1,old1,v1,,,\ne2,c2,new1,v2,,,\ne3,c2,old1,v1,,,\n")
    files = sp.contact_files(pkg, {r["source_id"]: r for r in sp._rows(pkg / "sources.csv")})
    titles = {title: [r for p in parts for r in p.rows] for title, parts in files.values()}
    assert set(titles) == {"Rm List Jan-2026..xlsx", "Pan India RM List Aug 2026.xlsx", "Structured contacts"}
    assert len(titles["Rm List Jan-2026..xlsx"]) == 2                   # c2 is in both lists
    assert "Designation: RM" in titles["Pan India RM List Aug 2026.xlsx"][0]
    assert "Designation: Connector" in titles["Structured contacts"][0]
    assert all(p.startswith(sp.PREFIX) for p in files)

    root = tmp_path / "Urban Money"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "urban_money_dir", root)
    monkeypatch.setattr(get_settings(), "structured_data_dir", tmp_path)
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    monkeypatch.setattr(vectorstore, "get_vectorstore", lambda: FakeStore())
    from app.services import kb_versions
    kb_versions._invalidate()
    bd._cities.clear()
    bd._city_names.clear()
    assert kb.sync()["structured_package"]["row_files"] == 3
    with closing(kb._db()) as db:
        recs = bd.records(db, "Pune", "Home Loan", ["HDFC Bank"])
    assert recs[0]["name"] == "New Number" and recs[0]["last_seen"] == 202608
    assert {r["name"]: r["last_seen"] for r in recs}["Old Number"] == 202601
