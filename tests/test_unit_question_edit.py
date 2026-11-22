"""Unit tests for editing a sent question (app/services/question_edit.py): accounts and loan_cases are stand-ins, so
only the checks and the shortened chat are tested here, never the database."""
import pytest

from app.services import accounts, loan_cases
from app.services import question_edit as qe

UID, CID = 7, "c1"


def U(id, text, mode="ask"):
    return {"id": id, "role": "user", "text": text, "mode": mode}


def A(id, kind="answer"):
    return {"id": id, "role": "assistant", "kind": kind, "text": "answer " + id}


class FakeCase:
    def __init__(self, active):
        self.active = active

    def chip(self, total):
        return {"label": "Home loan case", "total": total}


@pytest.fixture
def world(monkeypatch):
    """A stand-in store: one conversation, the calls it receives, and the cases it reports."""
    w = {"conv": {"id": CID, "title": "Home loan for salaried", "data": {"rev": 3, "messages": [
        U("u1", "Home loan for salaried, income 85k"), A("a1"), U("u2", "What about SBI?"), A("a2")]}},
         "rewind": None, "update": None, "cases": [FakeCase(False), FakeCase(True)]}
    monkeypatch.setattr(accounts, "get_conversation",
                        lambda uid, cid: w["conv"] if (uid, cid) == (UID, CID) else None)

    def update(uid, cid, title, data):
        w["update"] = (uid, cid, title, data)
        return {"id": cid, "title": title}
    monkeypatch.setattr(accounts, "update_conversation", update)
    monkeypatch.setattr(loan_cases, "rewind", lambda *a: w.__setitem__("rewind", a))
    monkeypatch.setattr(loan_cases, "cases", lambda uid, cid: w["cases"])
    return w


# ---- locate: everything is checked before anything changes ----

def test_locate_finds_a_typed_question(world):
    conv, i = qe.locate(UID, CID, "u2", "What about HDFC?")
    assert conv is world["conv"] and i == 2


@pytest.mark.parametrize("uid,cid,mid,status,msg", [
    (UID, "nope", "u1", 404, "Conversation not found."),
    (99, CID, "u1", 404, "Conversation not found."),            # another user's chat is never found
    (UID, CID, "missing", 404, "That question was not found."),
    (UID, CID, "a1", 404, "That question was not found."),      # an answer is not a question
])
def test_locate_not_found(world, uid, cid, mid, status, msg):
    with pytest.raises(qe.EditError) as e:
        qe.locate(uid, cid, mid, "new text")
    assert e.value.status == status and str(e.value) == msg


def test_only_typed_questions_can_be_edited(world):
    world["conv"]["data"]["messages"][0]["mode"] = "intake"
    with pytest.raises(qe.EditError) as e:
        qe.locate(UID, CID, "u1", "changed")
    assert e.value.status == 400 and "Only typed questions" in str(e.value)


@pytest.mark.parametrize("later", [U("u3", "Salaried", mode="intake"), A("a3", kind="recommendation"),
                                   {"id": "x", "role": "assistant"}])
def test_not_editable_when_the_case_changed_after_it(world, later):
    world["conv"]["data"]["messages"].append(later)
    with pytest.raises(qe.EditError) as e:
        qe.locate(UID, CID, "u1", "changed")
    assert "case details changed" in str(e.value)


def test_error_answers_after_it_do_not_block_an_edit(world):
    world["conv"]["data"]["messages"].append(A("a3", kind="error"))
    assert qe.locate(UID, CID, "u1", "changed")[1] == 0


@pytest.mark.parametrize("text", ["What about SBI?", "  What about SBI?  ", "What about SBI?\n"])
def test_unchanged_text_is_refused(world, text):
    with pytest.raises(qe.EditError, match="Change the question first"):
        qe.locate(UID, CID, "u2", text)


def test_message_ids_are_compared_as_text(world):
    world["conv"]["data"]["messages"][2]["id"] = 42
    assert qe.locate(UID, CID, "42", "changed")[1] == 2


def test_a_conversation_without_data_has_no_question(world):
    world["conv"]["data"] = None
    with pytest.raises(qe.EditError, match="not found"):
        qe.locate(UID, CID, "u1", "x")


# ---- apply: rewind the case, save the shortened chat ----

def test_apply_truncates_rewinds_and_bumps_the_revision(world):
    out = qe.apply(UID, world["conv"], 0, "  Home loan, income 95k  ")
    uid, cid, removed_ids, removed_q, kept_q = world["rewind"]
    assert (uid, cid) == (UID, CID)
    assert removed_ids == ["a1", "u2", "a2"]
    assert removed_q == ["Home loan for salaried, income 85k", "What about SBI?"]   # the edited one and later ones
    assert kept_q == []
    _, _, title, saved = world["update"]
    assert [m["id"] for m in saved["messages"]] == ["u1"]
    assert saved["messages"][0]["text"] == "Home loan, income 95k"                 # stripped
    assert saved["messages"][0]["mode"] == "ask"                                   # the rest of the message stays
    assert saved["rev"] == 4 and out["rev"] == 4
    assert saved["loanCase"] == out["loan_case"] == {"label": "Home loan case", "total": 2}
    assert title is None                                                          # no new title given


def test_apply_keeps_earlier_questions(world):
    qe.apply(UID, world["conv"], 2, "What about HDFC?")
    _, _, removed_ids, removed_q, kept_q = world["rewind"]
    assert removed_ids == ["a2"] and removed_q == ["What about SBI?"]
    assert kept_q == ["Home loan for salaried, income 85k"]
    assert [m["id"] for m in world["update"][3]["messages"]] == ["u1", "a1", "u2"]


def test_apply_without_an_active_case_clears_the_chip(world):
    world["cases"] = [FakeCase(False)]
    assert qe.apply(UID, world["conv"], 2, "x")["loan_case"] is None
    world["cases"] = []
    assert qe.apply(UID, world["conv"], 2, "x")["loan_case"] is None


def test_apply_starts_the_revision_at_one(world):
    del world["conv"]["data"]["rev"]
    assert qe.apply(UID, world["conv"], 2, "x")["rev"] == 1


@pytest.mark.parametrize("index,current,auto,renamed", [
    (0, "Home loan for salaried", "Home loan for salaried", "New title"),        # still the automatic title
    (0, "**Home loan** for salaried", "Home loan for salaried", "New title"),    # markdown and spaces ignored
    (0, "My own name", "Home loan for salaried", None),                         # the user renamed it: kept
    (2, "Home loan for salaried", "Home loan for salaried", None),              # not the first question
])
def test_title_changes_only_while_automatic(world, index, current, auto, renamed):
    world["conv"]["title"] = current
    qe.apply(UID, world["conv"], index, "changed", title="  New title ", auto_title=auto)
    assert world["update"][2] == renamed


def test_first_question():
    assert qe.first_question([A("a0"), U("u1", "x"), U("u2", "y")]) == 1
    assert qe.first_question([A("a0")]) == -1 and qe.first_question([]) == -1
