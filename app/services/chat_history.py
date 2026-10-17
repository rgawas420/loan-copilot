"""The owner's ChatGPT history (an export: conversations-*.json + conversation_asset_file_names.json), used for two
things only. It is never added to the knowledge base, so no partner's answer ever retrieves or cites it:

  1. Lender flyers / policy messages the owner pasted (user messages only, never ChatGPT's replies) become PENDING
     policy facts through the same extraction and checks as the rate sheets (app/services/fact_extraction.py): a
     value and its quote must occur in the pasted text. The paste date is shown with the source, but it is not the
     policy's effective or publication date, so neither is set. Nothing is used until an admin approves it.
  2. The owner's real loan questions become draft golden-test candidates, de-identified (phone numbers, e-mails,
     PAN, Aadhaar, account numbers, customer names after "customer" / "Mr" ...), for the credit team's review
     (python -m evals.build_golden_review --chat-history).

The export is first copied, unchanged in content, into a private database (var/chat_history.db; never the knowledge
base). Importing again updates conversations in place, so repeated imports add no duplicates. Conversations are
trees (an edited message starts a branch); every message is kept, and the path ending at the conversation's
current_node is marked active. Attachment files are not part of the export's JSON: only their names are recorded.
"""
import glob
import hashlib
import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from app.core.config import BASE_DIR, get_settings

log = logging.getLogger(__name__)
BY = "system (ChatGPT history)"
DEFAULT_CHAT_HISTORY_DIR = BASE_DIR / "data" / "chat history"
URBAN_MONEY_PROJECT = "g-p-6a4a78bc39408191b9de33cf4d38c9d2"     # legacy default for tests / old envs


def history_dir() -> Path:
    configured = get_settings().chat_history_dir
    if configured and str(configured) not in ("", "."):
        return configured
    return DEFAULT_CHAT_HISTORY_DIR


def urban_money_project_id() -> str:
    return (get_settings().urban_money_chat_project_id or "").strip()

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations(conv_id TEXT PRIMARY KEY, title TEXT, created TEXT, updated TEXT,
    project TEXT, source_file TEXT, current_node TEXT, branched INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(msg_id TEXT NOT NULL, conv_id TEXT NOT NULL, parent TEXT, role TEXT,
    created TEXT, content_type TEXT, text TEXT NOT NULL DEFAULT '', attachments TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(conv_id, msg_id));
CREATE TABLE IF NOT EXISTS flyers_done(sha TEXT PRIMARY KEY, done TEXT, added INTEGER, error TEXT);
"""
KEPT_TYPES = ("text", "multimodal_text")                         # thoughts / reasoning recaps / tool output: dropped
_CITE = re.compile("[^]*")                     # ChatGPT's inline citation markers


def _db(path: Optional[Path] = None):
    path = path or get_settings().kb_index_db.with_name("chat_history.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def _ts(t) -> Optional[str]:
    """Unix seconds (some exports give milliseconds, or a string) -> ISO time; None when unreadable."""
    try:
        t = float(t)
    except (TypeError, ValueError):
        return None
    if t > 1e11:
        t /= 1000
    try:
        return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t > 0 else None
    except (OSError, OverflowError, ValueError):
        return None


def _text(content: dict) -> str:
    parts = []
    for p in content.get("parts") or []:
        if isinstance(p, str):
            parts.append(p)
        elif isinstance(p, dict) and p.get("content_type") == "audio_transcription" and p.get("text"):
            parts.append(p["text"])                              # a spoken message: its transcript is the text
    return _CITE.sub("", "\n".join(parts)).strip()


def _active(mapping: dict, current: Optional[str]) -> set:
    path, node = set(), current
    while node and node in mapping and node not in path:
        path.add(node)
        node = mapping[node].get("parent")
    return path


def import_export(folder, db_path: Optional[Path] = None) -> dict:
    """Copy every conversation of the export in `folder` into the private database. Returns the import report."""
    folder = Path(folder)
    project_id = urban_money_project_id()
    names = {}
    names_file = folder / "conversation_asset_file_names.json"
    if names_file.exists():
        names = json.loads(names_file.read_text(encoding="utf-8"))
    present = {p.name for p in folder.rglob("*") if p.is_file()}
    r = {"files": 0, "file_errors": [], "conversations": 0, "new": 0, "updated": 0, "unchanged": 0,
         "duplicate_ids_in_export": 0, "branched": 0, "messages": 0, "active_messages": 0, "skipped_empty": 0,
         "skipped_technical": 0, "attachments": 0, "attachments_named": 0, "attachment_files_present": 0,
         "first": None, "last": None, "urban_money_project": 0}
    seen = set()
    with closing(_db(db_path)) as db:
        for f in sorted(glob.glob(str(folder / "conversations-*.json"))):
            try:
                data = json.loads(Path(f).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                r["file_errors"].append(f"{Path(f).name}: {e}")
                continue
            r["files"] += 1
            for c in data:
                cid = c.get("id") or c.get("conversation_id")
                if not cid or not isinstance(c.get("mapping"), dict):
                    r["file_errors"].append(f"{Path(f).name}: a conversation without id / mapping")
                    continue
                if cid in seen:
                    r["duplicate_ids_in_export"] += 1
                    continue
                seen.add(cid)
                r["conversations"] += 1
                mapping = c["mapping"]
                kids: Dict[str, int] = {}
                for n in mapping.values():
                    if n.get("parent"):
                        kids[n["parent"]] = kids.get(n["parent"], 0) + 1
                branched = int(any(v > 1 for v in kids.values()))
                r["branched"] += branched
                r["urban_money_project"] += bool(project_id) and c.get("conversation_template_id") == project_id
                active = _active(mapping, c.get("current_node"))
                rows = []
                for nid, n in mapping.items():
                    m = n.get("message")
                    if not m:
                        continue
                    ctype = (m.get("content") or {}).get("content_type")
                    role = (m.get("author") or {}).get("role")
                    if ctype not in KEPT_TYPES or role not in ("user", "assistant"):
                        r["skipped_technical"] += 1
                        continue
                    att = [{"id": a.get("id"), "name": a.get("name"), "mime": a.get("mime_type")}
                           for a in ((m.get("metadata") or {}).get("attachments") or [])]
                    for a in att:
                        r["attachments"] += 1
                        dat = next((k for k in names if a["id"] and a["id"].replace("file_", "") in k), None)
                        r["attachments_named"] += bool(a["name"] or dat)
                        r["attachment_files_present"] += bool(dat and dat in present)
                    text = _text(m["content"])
                    if not text and not att:
                        r["skipped_empty"] += 1
                        continue
                    rows.append((m.get("id") or nid, cid, n.get("parent"), role, _ts(m.get("create_time")), ctype,
                                 text, json.dumps(att, ensure_ascii=False), int(nid in active)))
                r["messages"] += len(rows)
                r["active_messages"] += sum(x[-1] for x in rows)
                created, updated = _ts(c.get("create_time")), _ts(c.get("update_time"))
                r["first"] = min(filter(None, [r["first"], created])) if created else r["first"]
                r["last"] = max(filter(None, [r["last"], updated or created])) if (updated or created) else r["last"]
                old = db.execute("SELECT updated, current_node FROM conversations WHERE conv_id=?", (cid,)).fetchone()
                if old and (old["updated"], old["current_node"]) == (updated, c.get("current_node")):
                    r["unchanged"] += 1
                    continue
                r["updated" if old else "new"] += 1
                db.execute("INSERT INTO conversations VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(conv_id) DO UPDATE SET "
                           "title=excluded.title, updated=excluded.updated, project=excluded.project, "
                           "source_file=excluded.source_file, current_node=excluded.current_node, "
                           "branched=excluded.branched",
                           (cid, c.get("title") or "", created, updated, c.get("conversation_template_id") or "",
                            Path(f).name, c.get("current_node"), branched))
                db.execute("DELETE FROM messages WHERE conv_id=?", (cid,))
                db.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?)", rows)
        db.commit()
    r["attachments_missing"] = r["attachments"] - r["attachment_files_present"]
    return r


def _user_messages(db, active_only: bool = True) -> List[sqlite3.Row]:
    return db.execute("SELECT m.*, c.title, c.project FROM messages m JOIN conversations c USING(conv_id) "
                      f"WHERE m.role='user' AND m.text<>'' {'AND m.active=1' if active_only else ''} "
                      "ORDER BY m.created").fetchall()


# ------------------------------------------------------------------ 1. pasted lender flyers -> pending facts
_FIGURE = re.compile(r"(?i)\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?\s*(?:lakhs?|lacs?|l\b|cr\b|crores?)|₹\s*\d")
_POLICY_WORD = re.compile(r"(?i)\b(roi|rate of interest|ltv|foir|cibil|loan amount|ticket size|tenure|tenor|"
                          r"processing fee|pf\b|payout|eligib\w*|programs?|income|salary|property|min(?:imum)?\s+"
                          r"(?:salary|income|cibil|turnover)|geo ?limit)\b")
# Urban Money's own partner ads, letters, and customer cases: figures and policy words, but no lender's policy
_NOT_FLYER = re.compile(r"(?i)urban money|become a channel partner|credit repair|^\W*subject\s*:|"
                        r"^\W*(create|make|write|use|if i\b|i have|salaried customer|self.employed customer|customer\b)")
_TRAILING_ASK =re.compile(r"(?is)\n\s*(create|make|recreate|save|correct|translate)\b[^\n]{0,80}$")


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text.lower())


def flyers(db_path: Optional[Path] = None) -> List[dict]:
    """User messages that are pasted lender policy text (several figures and policy words), one per distinct text
    (the same flyer pasted in five chats is extracted once; the first paste is the one shown)."""
    out: Dict[str, dict] = {}
    with closing(_db(db_path)) as db:
        for m in _user_messages(db, active_only=False):
            text = _TRAILING_ASK.sub("", m["text"]).strip()
            if _NOT_FLYER.search(text[:300]):
                continue
            if len(text) < 200 or len(_FIGURE.findall(text)) < 2 or len(set(
                    w.lower() for w in _POLICY_WORD.findall(text))) < 2:
                continue
            sha = hashlib.sha256(_norm(text).encode()).hexdigest()[:20]
            if sha not in out:
                out[sha] = {"sha": sha, "text": text, "title": m["title"], "conv_id": m["conv_id"],
                            "msg_id": m["msg_id"], "date": (m["created"] or "")[:10], "copies": 0}
            out[sha]["copies"] += 1
    return list(out.values())


def _source(f: dict) -> str:
    return (f"ChatGPT history: \"{f['title'][:80]}\", pasted {f['date'] or 'date unknown'} (paste date, not the "
            f"policy's date) [conv {f['conv_id']} msg {f['msg_id']}]")[:300]


def extract_flyer_facts(llm, db_path: Optional[Path] = None, limit: Optional[int] = None, force: bool = False,
                        wait=None, progress: Callable[[str], None] = lambda s: None) -> dict:
    """Pending policy facts from the pasted flyers, through fact_extraction's prompt and checks. A flyer is done
    once (its text's hash); facts identical to one already added from the history are skipped."""
    import time
    from app.services import fact_extraction as fx, policy_facts
    report = {"flyers": 0, "skipped_done": 0, "proposed": 0, "added": 0, "duplicates": 0, "rejected": {},
              "errors": [], "stopped": ""}
    todo = flyers(db_path)
    with closing(_db(db_path)) as cdb:
        done = {r["sha"] for r in cdb.execute("SELECT sha FROM flyers_done WHERE error IS NULL OR error=''")}
    for f in todo:
        if limit is not None and report["flyers"] >= limit:
            break
        if f["sha"] in done and not force:
            report["skipped_done"] += 1
            continue
        progress(f"{f['date']} {f['title'][:60]}")
        report["flyers"] += 1
        doc = {"path": _source(f), "bank": None, "product": None, "text": f["text"]}
        text_norm, rows, err = fx._norm(f["text"]), [], ""
        try:
            for start in range(0, len(f["text"]), fx.WINDOW):
                for p in fx._call(llm, fx._prompt(doc, f["text"][max(0, start - 300):start + fx.WINDOW]),
                                  wait or time.sleep).facts:
                    report["proposed"] += 1
                    row, why = fx.check(p, doc, text_norm)
                    if row:
                        rows.append(row)
                    else:
                        reason = re.sub(r" '.*", "", why)
                        report["rejected"][reason] = report["rejected"].get(reason, 0) + 1
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:300]
            report["errors"].append(f"{f['title'][:50]}: {err}")
        added = 0
        if rows:
            try:
                added = _save(rows, doc["path"], report)
            except sqlite3.OperationalError as e:
                err = f"OperationalError: {e}"
                report["errors"].append(f"{f['title'][:50]}: {err} (left for the next run)")
        report["added"] += added
        with closing(_db(db_path)) as cdb:
            cdb.execute("INSERT INTO flyers_done VALUES (?,?,?,?) ON CONFLICT(sha) DO UPDATE SET done=excluded.done, "
                        "added=excluded.added, error=excluded.error", (f["sha"], policy_facts._now(), added, err))
            cdb.commit()
        if "insufficient_quota" in err or "per day" in err:
            report["stopped"] = "the provider's daily limit / credit: run again later (it resumes)"
            break
    return report


def _save(rows: List[dict], source: str, report: dict, attempts: int = 6) -> int:
    """Add the rows as pending facts (skipping ones the history already gave). The app or a golden run may be
    writing to the same database: a locked database is waited out, then the flyer is left for the next run."""
    import time
    from app.services import policy_facts
    for attempt in range(attempts):
        try:
            with closing(policy_facts._db()) as db:
                ident = lambda r: (r["lender_key"], r["product"], r["fact"], r["customer_category"], r["value"],
                                   r["amount_min"], r["amount_max"])
                have = {ident(dict(r)) for r in db.execute(
                    "SELECT lender_key, product, fact, customer_category, value, amount_min, amount_max "
                    "FROM policy_facts WHERE by=?", (BY,))}
                fresh = [r for r in rows if ident(r) not in have and not have.add(ident(r))]
                before = db.total_changes
                db.executemany(
                    "INSERT OR IGNORE INTO policy_facts(lender, lender_key, product, fact, value, unit, "
                    "customer_category, effective_from, effective_until, source, page, status, created, by, evidence, "
                    "amount_min, amount_max, source_type) VALUES (?,?,?,?,?,?,?,NULL,NULL,?,?,?,?,?,?,?,?,?)",
                    [(r["lender"], r["lender_key"], r["product"], r["fact"], r["value"], r["unit"],
                      r["customer_category"], source, "pasted text", policy_facts.PENDING, policy_facts._now(),
                      BY, r["evidence"], r["amount_min"], r["amount_max"], policy_facts.INTERNAL) for r in fresh])
                added = db.total_changes - before
                db.commit()
                report["duplicates"] += len(rows) - len(fresh)
                return added
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or attempt == attempts - 1:
                raise                                       # nothing was saved: the flyer is tried again next run
            time.sleep(5 * (attempt + 1))
    return 0


# ------------------------------------------------------------------ 2. real questions -> golden candidates
_LOAN = re.compile(r"(?i)\b(loans?|hl|lap|bl|pl|od|cc|emi|foir|ltv|cibil|roi|payout|code|rm|banker|lender|banks?|"
                   r"nbfcs?|finance|documents?|kagad\w*|property|bt|top ?up|sanction|disburs\w*|salary|itr|gst|abb|"
                   r"bto|gunthewari|gram ?panchayat|r ?zone|varg|mortgage|eligib\w*|tenure|interest)\b")
_NOT_A_QUESTION = re.compile(r"(?i)\b(create|recreate|make|generate)\b.{0,30}\b(image|poster|flyer|logo|banner|"
                             r"photo|video|caption)|\b(correct|proper)\s+english\b|\btranslat\w*\b|"
                             r"\bsave\b.{0,40}\b(drive|folder)\b|@google|\bremove\b.{0,30}\b(image|photo|logo|"
                             r"watermark|name|contact)|\b(write|draft|prepare|create)\b.{0,60}\b(e?-?mail|message|"
                             r"letter|reply|msg|advertisement)\b|\b(e?-?mail|whats ?app message)\b.{0,30}\b(to|for)\b|"
                             r"\bmeaning in\b|\bwrite (this|in)\b|"
                             # needs a file only the chat had (the export has no attachment content)
                             r"\battached\b|\b(read|use|check|analy[sz]e|explain)\s+(this|the|my|attached)\b|"
                             r"\bthis\s+(file|pdf|image|excel|sheet|report|data|document|statement|cibil)\b|"
                             r"\b(provided|previous\w*)\s+(list|data|excel|sheet|file)|\bconnect the results\b|"
                             # the owner's own matters, not partners' loan questions
                             r"\b(interview|ctc|joining|resign\w*|notice period|mba|semester|capstone|appraisal|"
                             r"my friend|criminal|intraday|share market|stock market|last day|brief me)\b|\bhr\b")
# a lender's message pasted for a poster or the record, not a question
_FLYER_START = re.compile(r"(?i)^\W*(\[\d\d/\d\d,|greetings?\b|good (morning|afternoon|evening)|dear (channel )?"
                          r"partners?|hello\b.{0,20}\bfrom\b|\*)|\busps?\b|one pager")
_REDACT = [
    (re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "[phone]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"),
    (re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)"), "[Aadhaar]"),
    (re.compile(r"(?<!\d)\d{9,18}(?!\d)"), "[number]"),
    # a capitalised name after a person word (case matters for the name: "customer is salaried" keeps "is")
    (re.compile(r"\b((?i:customer|client|applicant|co-?applicant|borrower|guarantor|mr|mrs|ms|shri|smt)\.?)"
                r"\s+(?:(?i:name)\s*[:-]?\s*)?(?!(?:Is|Has|Was|And|With|Of|In|For|The|Wants?|Needs?|Salaried|Self|"
                r"Profile|Details|Date|Sheet)\b)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}"), r"\1 [name]"),
    (re.compile(r"(?i)(?<!bank )\b(name)\s*[:-]\s*[a-z]+(?:\s+[a-z]+){0,2}"), r"\1: [name]"),
    (re.compile(r"(?i)\b((?:customer|client|our|my)\s+)[a-z]+(?:\s+[a-z]+)?\s+(ji|sir|saheb|bhau|tai)\b"), r"\1[name]"),
    (re.compile(r"(?i)\bm/s\.?\s+[\w&.' -]{2,50}?\b(?:(?:pvt|private)\.?\s*(?:ltd|limited)?|ltd|limited|llp|enterprises?|traders?)\b\.?"),
     "M/s [company]"),
]
_CATEGORY = [("code", r"\bcode\b"), ("payout", r"payout|slab|commission|\bgross\b|\bnet\b"),
             ("banker", r"\b(rm|sm|banker|contact|number|mobile|phone)\b"),
             ("documents", r"documents?|kagad|checklist|\bdocs?\b"),
             ("calculation", r"\bemi\b|calculat|\bfoir\b.*\d|\babb\b|\bbto\b"),
             ("case", r"customer|client|salary|income|\bearn|wants?\b|required|\bcibil\s*(is|of)?\s*\d"),
             ("policy", r"\broi\b|\bltv\b|\bfoir\b|\bcibil\b|policy|eligib|tenure|minimum|maximum|interest")]
MAX_QUESTION = 600


def redact(text: str) -> str:
    for pat, rep in _REDACT:
        text = pat.sub(rep, text)
    return text


def _category(q: str) -> str:
    for cat, pat in _CATEGORY:
        if re.search(pat, q, re.I):
            return cat
    return "other"


def _is_question(text: str) -> bool:
    t = text.strip()
    return 12 <= len(t) <= MAX_QUESTION and bool(_LOAN.search(t)) and not _NOT_A_QUESTION.search(t) \
        and not (len(t) > 150 and _FLYER_START.search(t)) and len(_FIGURE.findall(t)) < 4 \
        and not re.search(r"(?i)urban money|nilesh gawas|\bpayouts? to (you|channel)", t)   # own ads / messages


def question_candidates(db_path: Optional[Path] = None) -> List[dict]:
    """De-identified loan questions from the active path of every conversation, oldest first, one per distinct
    question. A short question that follows another loan question in the same chat keeps that one as history."""
    from app.rag import entities, language
    out, seen = [], set()
    project_id = urban_money_project_id()
    with closing(_db(db_path)) as db:
        prev: Dict[str, str] = {}
        for m in _user_messages(db):
            text = re.sub(r"(?i)\s*(from|in|@)?\s*(provided data|google drive|@google \w+)\b.*$", "", m["text"]).strip() \
                or m["text"].strip()
            if not _is_question(text):
                continue
            q = redact(" ".join(text.split()))
            k = _norm(q)
            if k in seen:
                prev[m["conv_id"]] = q
                continue
            seen.add(k)
            history = prev.get(m["conv_id"], "") if len(q) < 80 else ""
            prev[m["conv_id"]] = q
            products = entities.find_products(q)
            out.append({"category": _category(q), "question": q, "loan_type": products[0] if products else "",
                        "lenders": ", ".join(entities.find_banks(q)), "language": language.detect(q) or "en",
                        "history": history, "asked": (m["created"] or "")[:10], "chat": (m["title"] or "")[:80],
                        "urban_money_project": bool(project_id) and m["project"] == project_id})
    return out


def write_candidates(path: Path, cases: Iterable[dict]) -> int:
    import yaml
    cases = list(cases)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = ("# Draft golden-test candidates from the owner's ChatGPT history (app/services/chat_history.py).\n"
            "# PRIVATE: kept under data/ (not in git). Phone numbers, e-mails, PAN, Aadhaar, long numbers and names\n"
            "# after customer / Mr / Mrs ... are replaced, but other names may remain: review before sharing.\n"
            "# Build the review workbook: python -m evals.build_golden_review --chat-history\n\n")
    path.write_text(head + yaml.safe_dump({"cases": cases}, allow_unicode=True, sort_keys=False, width=120),
                    encoding="utf-8")
    return len(cases)
