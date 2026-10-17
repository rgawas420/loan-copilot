"""The owner's ChatGPT export: imported once (re-imports add nothing), branches kept with the active path marked,
technical and empty messages dropped; pasted lender flyers (never ChatGPT's replies) become PENDING facts dated
only by their paste, read once; questions are de-identified golden candidates; the knowledge base is not touched."""
import json
from contextlib import closing

import app.services.fact_extraction as fx
from app.services import chat_history as ch, policy_facts

FLYER = """*KOGTA FINANCIAL*
Loan against property
Loan Amount 10 Lakh to 2 Cr
ROI 13% to 16%
CIBIL 650+  LTV up to 60%
Tenure up to 15 years
Property: Residential, Commercial, Gram Panchayat
Programs: Banking, GST, Cash profit"""


def _node(nid, parent, role, text, ctype="text", t=1791270509, attachments=None):
    msg = {"id": nid, "author": {"role": role}, "create_time": t, "content": {"content_type": ctype, "parts": [text]},
           "metadata": {"attachments": attachments or []}}
    return {"id": nid, "parent": parent, "message": msg}


def _conv(cid, title, nodes, current, updated=1791270600):
    mapping = {"root": {"id": "root", "parent": None, "message": None}}
    mapping.update({n["id"]: n for n in nodes})
    return {"id": cid, "title": title, "create_time": 1791270500, "update_time": updated, "current_node": current,
            "conversation_template_id": ch.URBAN_MONEY_PROJECT, "mapping": mapping}


def _export(tmp_path):
    a = _conv("c1", "HDFC code", [
        _node("u1", "root", "user", "Kindly provide HDFC Bank HL code for customer Ramesh Patil 9876543210"),
        _node("a1", "u1", "assistant", "HDFC HL code is 616973 citex"),
        _node("u1b", "root", "user", "Kindly provide HDFC Bank HL code"),                   # the edited question
        _node("t1", "u1b", "assistant", "", ctype="thoughts"),                               # reasoning: dropped
        _node("a1b", "t1", "assistant", "HDFC HL code is 616973"),
        _node("e1", "a1b", "user", "", attachments=[{"id": "file_1", "name": "flyer.jpg"}]),  # image only
    ], current="e1")
    b = _conv("c2", "Kogta poster", [_node("u2", "root", "user", FLYER + "\n\nCreate image"),
                                    _node("u3", "u2", "user", "Write mail to customer Raj about the sanction")],
              current="u3")
    c = _conv("c3", "Kogta again", [_node("u4", "root", "user", FLYER)], current="u4")
    (tmp_path / "conversations-000.json").write_text(json.dumps([a, b]), encoding="utf-8")
    (tmp_path / "conversations-001.json").write_text(json.dumps([c]), encoding="utf-8")
    (tmp_path / "conversation_asset_file_names.json").write_text(json.dumps({"file-x.dat": "flyer.jpg"}),
                                                                 encoding="utf-8")


def test_import_keeps_branches_drops_technical_text_and_is_idempotent(tmp_path):
    _export(tmp_path)
    db = tmp_path / "chat.db"
    r = ch.import_export(tmp_path, db)
    assert (r["conversations"], r["new"], r["branched"], r["skipped_technical"]) == (3, 3, 1, 1)
    assert r["attachments"] == 1 and r["attachments_missing"] == 1          # the export has names, not the files
    with closing(ch._db(db)) as c:
        rows = {m["msg_id"]: dict(m) for m in c.execute("SELECT * FROM messages")}
    assert rows["u1"]["active"] == 0 and rows["u1b"]["active"] == 1 and rows["a1b"]["active"] == 1
    assert "" not in rows["a1"]["text"]                               # citation markers removed
    again = ch.import_export(tmp_path, db)
    assert again["unchanged"] == 3 and again["new"] == again["updated"] == 0
    with closing(ch._db(db)) as c:
        assert c.execute("SELECT count(*) FROM messages").fetchone()[0] == len(rows)


def test_flyers_are_user_text_once_and_become_pending_facts_without_a_policy_date(tmp_path, monkeypatch):
    _export(tmp_path)
    db = tmp_path / "chat.db"
    ch.import_export(tmp_path, db)
    found = ch.flyers(db)
    assert len(found) == 1 and found[0]["copies"] == 2 and "Create image" not in found[0]["text"]
    calls = []

    def call(llm, prompt, wait):
        calls.append(prompt)
        return fx.Proposed(facts=[fx.ProposedFact(lender="Kogta Financial", product="LAP", fact="min_cibil",
                                                  value="650+", quote="CIBIL 650+"),
                                  fx.ProposedFact(lender="Kogta Financial", fact="roi", value="12%")])   # invented
    monkeypatch.setattr(fx, "_call", call)
    with closing(policy_facts._db()) as kb:
        kb_rows = kb.execute("SELECT count(*) FROM kb_fts").fetchone()[0]
    r = ch.extract_flyer_facts(object(), db)
    assert r["added"] == 1 and r["rejected"] == {"value": 1} and len(calls) == 1
    with closing(policy_facts._db()) as kb:
        row = dict(kb.execute("SELECT * FROM policy_facts WHERE by=?", (ch.BY,)).fetchone())
        assert kb.execute("SELECT count(*) FROM kb_fts").fetchone()[0] == kb_rows       # not in the knowledge base
    assert row["status"] == policy_facts.PENDING and row["evidence"] == "CIBIL 650+"
    assert row["effective_from"] is None and row["published_on"] is None and "paste date" in row["source"]
    again = ch.extract_flyer_facts(object(), db)
    assert again["skipped_done"] == 1 and len(calls) == 1                               # read once


def test_questions_are_deidentified_and_tasks_are_left_out(tmp_path):
    _export(tmp_path)
    db = tmp_path / "chat.db"
    ch.import_export(tmp_path, db)
    qs = ch.question_candidates(db)
    assert [q["question"] for q in qs] == ["Kindly provide HDFC Bank HL code"]        # active path; mail / flyer out
    assert qs[0]["category"] == "code" and qs[0]["urban_money_project"]
    assert ch.redact("customer Ramesh Patil 9876543210, PAN ABCDE1234F") == "customer [name] [phone], PAN [PAN]"
    assert ch.redact("Customer is salaried, earns 50k") == "Customer is salaried, earns 50k"
    out = tmp_path / "c.yaml"
    assert ch.write_candidates(out, qs) == 1 and "PRIVATE" in out.read_text(encoding="utf-8")


def test_urban_money_project_flag_respects_configured_project_id(tmp_path, monkeypatch):
    _export(tmp_path)
    db = tmp_path / "chat.db"
    from app.core.config import get_settings          # settings are cached: an env var set now is not read
    monkeypatch.setattr(get_settings(), "urban_money_chat_project_id", "g-p-custom-urban-money-work")
    ch.import_export(tmp_path, db)
    qs = ch.question_candidates(db)
    assert qs[0]["urban_money_project"] is False
