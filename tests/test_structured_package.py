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
    assert report["structured_package"]["row_files"] == 5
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


def _setup(monkeypatch, tmp_path):
    root = tmp_path / "Urban Money"
    root.mkdir(exist_ok=True)
    monkeypatch.setattr(get_settings(), "urban_money_dir", root)
    monkeypatch.setattr(get_settings(), "structured_data_dir", tmp_path / "pkg")
    monkeypatch.setattr(get_settings(), "kb_index_db", tmp_path / "kb.db")
    monkeypatch.setattr(get_settings(), "kb_cache_dir", tmp_path / "cache")
    monkeypatch.setattr(vectorstore, "is_pinecone", lambda: True)
    monkeypatch.setattr(vectorstore, "get_vectorstore", lambda: FakeStore())
    from app.services import kb_versions
    kb_versions._invalidate()
    bd._cities.clear()
    bd._city_names.clear()
    main = tmp_path / "pkg" / "data"
    _write(main / "sources.csv", "source_id,source_version_id,title,source_url\nm1,v1,Pan India RM List Aug 2026.xlsx,u\n")
    _write(main / "contacts.csv",
           "contact_id,name,phone_e164,email,lender_name,product,city,state,contact_role,access_scope,approval_status\n"
           "c1,Main Person,+919800000011,,HDFC Bank,Home Loan,Pune,,banker_or_rm,internal_contacts,pending\n")
    _write(main / "contact_evidence.csv", "evidence_id,contact_id,source_id\ne1,c1,m1\n")
    _write(main / "urban_money_codes.csv", "record_id,lender_name,product,code_raw,code_value,source_id\nr1,Kotak Mahindra Bank,LAP,171504070,171504070,m1\n")
    return main


def _paths():
    with closing(kb._db()) as db:
        return {r[0] for r in db.execute("SELECT path FROM kb_row_files")}


def test_a_knowledge_base_sync_never_deletes_the_imported_rows(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    kb.sync()
    first = _paths()
    assert "Structured Package/urban_money_codes.csv" in first and any("/contacts/" in p for p in first)
    kb.sync()                                       # the folder has none of these files: they must stay
    assert _paths() == first
    with closing(kb._db()) as db:
        assert bd.records(db, "Pune", "Home Loan", ["HDFC Bank"])[0]["name"] == "Main Person"


def test_missing_rows_are_imported_again_although_the_files_did_not_change(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    kb.sync()
    with closing(kb._db()) as db:                   # e.g. emptied by an older version's sync
        for p in _paths():
            lookup.remove_rows(db, p)
        db.commit()
    assert _paths() == set()
    kb.sync()
    assert "Structured Package/urban_money_codes.csv" in _paths()
    code = lookup.find("Kotak Mahindra Bank LAP code", ["Kotak Mahindra Bank"], ["LAP"])
    assert code and "171504070" in "\n".join(code.files[0]["rows"])


def test_a_later_delivery_is_added_as_a_batch_beside_the_main_package(monkeypatch, tmp_path):
    import json as _json
    from app.services import structured_package as sp
    _setup(monkeypatch, tmp_path)
    b = tmp_path / "pkg" / "batches" / "uploaded-2026-10-17" / "data"
    _write(b / "sources.csv", "source_id,source_version_id,title,source_url\nb1,v1,OCT 26 - FEST CODES AND CONTACTS.xls,u\n")
    _write(b / "contacts.csv", "contact_id,name,phone_e164,lender_name,product,city,state,email,role,approval_status,access_scope\n"
           "k1,Batch Person,+919800000022,HDFC Bank,Home Loan,Pune,,,Bank/ NBFC RM Name,pending,internal_contacts\n")
    _write(b / "contact_evidence.jsonl", _json.dumps({"evidence_id": "x", "contact_id": "k1", "source_id": "b1"}) + "\n")
    _write(b / "urban_money_codes.csv", "record_id,lender_name,product,code_raw,code_value,code_in_name,asset_conditions,source_id\n"
           "r2,EQUITAS SMALL FINANCE BANK,USED CARS,DCID0012010,DCID0012010,GIRNAR SOFTWARE PRIVATE LIMITED,USED CAR ONLY,b1\n")
    _write(b / "payouts.csv", "record_id,lender_name,product,values,context,payout_percent,normalization_status,source_id,numeric_payout_candidates\n"
           "p1,Tata Capital,Used Car,\"{\"\"H\"\": 0.006}\",\"{\"\"section\"\": \"\"Slab 1\"\"}\",,context_review_required,b1,"
           "\"[{\"\"column\"\": \"\"H\"\", \"\"percent\"\": 0.6}]\"\n")
    _write(b / "serviceability.csv", "record_id,lender_name,product,pincode,city,state,listed_status,area,restriction_scope,source_id\n"
           "s1,Protium,BL,390016,VADODARA,GUJARAT,negative_list,Old City,area_only,b1\n")
    report = kb.sync()["structured_package"]
    assert report["batches"]["uploaded-2026-10-17"]["row_files"] == 4
    paths = _paths()
    assert "Structured Package/urban_money_codes.csv" in paths                                    # main kept
    assert "Structured Package/batches/uploaded-2026-10-17/urban_money_codes.csv" in paths
    with closing(kb._db()) as db:
        rows = {r[0]: r[1] for r in db.execute("SELECT path, text FROM kb_rows")}
        names = {r["name"]: r["last_seen"] for r in bd.records(db, "Pune", "Home Loan", ["HDFC Bank"])}
    assert names == {"Main Person": 202608, "Batch Person": 202610}         # both lists, each with its month
    batch = "Structured Package/batches/uploaded-2026-10-17/"
    assert "CODE HOLDER: GIRNAR SOFTWARE PRIVATE LIMITED" in rows[batch + "urban_money_codes.csv"]
    assert "PAYOUT: H: 0.6%" in rows[batch + "payouts.csv"] and "Review: context review required" in rows[batch + "payouts.csv"]
    assert "Area: Old City" in rows[batch + "serviceability.csv"] and "Status: negative_list" in rows[batch + "serviceability.csv"]
    assert sp._role("Bank/ NBFC RM Name") == "RM" and sp._role("PRESENT_INCHARGE") == "Present Incharge"
    kb.sync()
    assert _paths() == paths                                                # nothing re-imported or lost


def test_version_caches_follow_changes_made_by_another_process(monkeypatch, tmp_path):
    """An import run from a script must be seen by the running app (its caches are per process)."""
    from app.services import kb_versions
    _setup(monkeypatch, tmp_path)
    kb.sync()
    monkeypatch.setattr(kb_versions, "STAMP_CHECK_S", 0.0)
    rel = "Structured Package/urban_money_codes.csv"
    assert rel in kb_versions.active_versions()
    with closing(kb._db()) as db:                   # another process disables the version, without _invalidate()
        doc = db.execute("SELECT doc_id FROM kb_docs WHERE path=?", (rel,)).fetchone()[0]
        db.execute("UPDATE kb_versions SET status='DISABLED' WHERE doc_id=?", (doc,))
        db.commit()
    assert rel not in kb_versions.active_versions()

def test_business_data_is_searchable_and_stays_current(monkeypatch, tmp_path):
    import json
    _setup(monkeypatch, tmp_path)
    pkg = tmp_path / 'pkg' / 'data'
    _write(pkg / 'faqs.jsonl', json.dumps({'faq_id': 'f1', 'question': 'What is the Zephyr program?',
                                         'answer': 'Zephyr supports solar equipment.', 'approval_status': 'pending'}) + '\n')
    kb.sync()
    hits = kb.lexical_search('Zephyr solar', 5)
    assert any('solar equipment' in d.page_content and 'pending' in d.page_content for d in hits)
    kb.sync()
    assert kb.lexical_search('Zephyr solar', 5)
    with closing(kb._db()) as db:
        db.execute("DELETE FROM kb_fts WHERE path='Structured Package/faqs.csv'")
        db.commit()
    kb.sync()
    assert kb.lexical_search('Zephyr solar', 5)
    _write(pkg / 'faqs.jsonl', json.dumps({'faq_id': 'f1', 'question': 'What is the Orion program?',
                                         'answer': 'Orion supports wind equipment.'}) + '\n')
    kb.sync()
    assert not kb.lexical_search('Zephyr', 5)
    assert kb.lexical_search('Orion', 5)
    (pkg / 'faqs.jsonl').unlink()
    kb.sync()
    assert not kb.lexical_search('Orion', 5)

def test_identical_batch_dataset_reuses_main_search_entries(monkeypatch, tmp_path):
    main = _setup(monkeypatch, tmp_path)
    text = 'record_id,lender_name,employer_name,approval_status\ne1,HDFC Bank,Zephyr Solar,pending\n'
    _write(main / 'employers.csv', text)
    batch = tmp_path / 'pkg' / 'batches' / 'repeat' / 'data'
    _write(batch / 'employers.csv', text)
    kb.sync()
    assert 'Structured Package/employers.csv' in _paths()
    assert 'Structured Package/batches/repeat/employers.csv' not in _paths()
    hits = kb.lexical_search('Zephyr Solar', 5)
    assert len(hits) == 1
    kb.sync()
    assert len(kb.lexical_search('Zephyr Solar', 5)) == 1


def test_policy_chunks_of_compilations_are_left_out(monkeypatch, tmp_path):
    import json
    main = _setup(monkeypatch, tmp_path)
    _write(main / "sources.csv", "source_id,source_version_id,title,source_url,category\n"
                                 "m1,v1,Pan India RM List Aug 2026.xlsx,u,contacts\n"
                                 "merged,v2,Merged_All_Files_Single_Sheet-1.xlsx,u,derived_compilation\n"
                                 "jul,v3,JULY 26 PAYOUT SHEET.xls,u,payouts\n")
    _write(main / "policy_chunks.jsonl", "".join(json.dumps(r) + "\n" for r in [
        {"chunk_id": "a", "text": "Quokka Finance personal loan payout 2.5%", "source_id": "jul"},
        {"chunk_id": "b", "text": "Quokka Finance personal loan payout 2.5% (merged copy)", "source_id": "merged"}]))
    kb.sync()
    hits = kb.lexical_search("Quokka payout", 5)
    assert hits and all("merged copy" not in d.page_content for d in hits)
    assert any("SOURCE TITLE: JULY 26 PAYOUT SHEET.xls" in d.page_content for d in hits)   # only copy: kept
    with closing(kb._db()) as db:
        rows = [r[0] for r in db.execute("SELECT text FROM kb_rows WHERE path='Structured Package/policy_chunks.csv'")]
    assert len(rows) == 1 and "JULY 26" in rows[0]
