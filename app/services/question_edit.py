"""Editing a sent question in New Chat: the question changes, everything after it goes, and a new answer follows.

Everything is checked before anything changes. Then, in order: the loan case forgets what the removed messages told it
(loan_cases.rewind, so an edited income cannot live on), and the shortened chat is saved with a higher revision, so a
second tab's older copy cannot bring the removed messages back (accounts.update_conversation refuses it). The browser
then asks for the new answer with a new message id: ratings, traces, support tickets and answer logs of the removed
answers stay as records and never attach to it.

Only typed questions can be edited, and only while nothing after them changed the chat's case sheet: going back past an
intake answer or a recommendation would leave that sheet out of step with the chat.
"""
import re
from typing import Optional, Tuple

from app.services import accounts, loan_cases

EDITABLE_MODES = ("ask", "kb")


class EditError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _later_is_chat(m: dict) -> bool:
    if m.get("role") == "user":
        return m.get("mode") in EDITABLE_MODES
    return m.get("kind") in ("answer", "error")


def locate(user_id: int, cid: str, message_id: str, text: str) -> Tuple[dict, int]:
    """(the conversation, the question's position), or EditError when this question cannot be edited."""
    conv = accounts.get_conversation(user_id, cid)
    if conv is None:
        raise EditError("Conversation not found.", 404)
    msgs = (conv.get("data") or {}).get("messages") or []
    i = next((n for n, m in enumerate(msgs) if str(m.get("id")) == message_id), None)
    if i is None or msgs[i].get("role") != "user":
        raise EditError("That question was not found.", 404)
    if msgs[i].get("mode") not in EDITABLE_MODES:
        raise EditError("Only typed questions can be edited.")
    if not all(_later_is_chat(m) for m in msgs[i + 1:]):
        raise EditError("This question can't be edited: the case details changed after it.")
    if text.strip() == str(msgs[i].get("text") or "").strip():
        raise EditError("Change the question first.")
    return conv, i


def _bare(title: str) -> str:
    return re.sub(r"[*_`#\s]+", "", title or "").lower()


def apply(user_id: int, conv: dict, index: int, text: str, title: str = "", auto_title: str = "") -> dict:
    """Rewind the loan case and save the shortened chat. title replaces the chat's title only while that is still the
    automatic one (auto_title): a title the user chose, or a case result set, stays."""
    data = conv["data"]
    msgs = data["messages"]
    gone = msgs[index + 1:]
    loan_cases.rewind(user_id, conv["id"], [str(m.get("id")) for m in gone if m.get("id")],
                      [str(m.get("text") or "") for m in [msgs[index], *gone] if m.get("role") == "user"],
                      [str(m.get("text") or "") for m in msgs[:index] if m.get("role") == "user"])
    rev = int(data.get("rev") or 0) + 1
    cases = loan_cases.cases(user_id, conv["id"])
    active = next((c for c in cases if c.active), None)
    chip: Optional[dict] = active.chip(len(cases)) if active else None
    saved = {**data, "messages": [*msgs[:index], {**msgs[index], "text": text.strip()}], "rev": rev, "loanCase": chip}
    renamed = title.strip() if title and index == first_question(msgs) and _bare(conv.get("title", "")) == _bare(auto_title) else None
    summary = accounts.update_conversation(user_id, conv["id"], renamed, saved)
    return {"conversation": summary, "rev": rev, "loan_case": chip}


def first_question(msgs: list) -> int:
    return next((n for n, m in enumerate(msgs) if m.get("role") == "user"), -1)
