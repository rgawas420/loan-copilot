"""Questions answered from the knowledge base, grounded in the retrieved passages.

mode 'kb':  standalone questions ("Bajaj LAP RM contact in Pune?", "Max HDFC business loan?").
mode 'ask': follow-up questions about a recommendation ("Why not Lender B?", "What if CIBIL is 710?"); these are
            also grounded on the structured policies for the case's loan type, the rules-engine result and the
            case (personal data removed).

Every answer goes through the same pipeline (app/rag/retrieval.py): query understanding and rewriting, hybrid
search, metadata filtering, reranking and an evidence check. For a knowledge-base question without reliable
evidence the LLM is not asked at all: the user is told the information was not found. Otherwise the model gets
the numbered passages under a strict grounding prompt (app/rag/grounding.py), its [S#] citations are mapped back
to the exact passages, and every figure in the answer is checked against the sources. An answer that fails the
check is rewritten once with the problems pointed out, and the rewrite is kept only if it has fewer problems.
Each answer's full trace is recorded for admins (app/services/rag_debug.py).

A question asking for table rows (RM lists, contacts, codes, payout grids, "how many") also gets the exact
matching spreadsheet rows, counted in code (app/rag/lookup.py), as the first passages.
"""
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

from app.rag import (attachment_search, bankers, calc_question, case_memory, decision_card, drafting, localise, evidence, evidence_router, financials, followup, language, grounding, lender_eligibility, live_check, lookup, profile as profiles, statement, survey,
                     official_answer, policy_gap, retrieval, smalltalk, states, typed_calc, websearch)
from langchain_core.documents import Document

from app import intelligence
from app.intelligence import answer_style, instructions, layout_check, preference, validator
from app.services import chat_settings, multilingual
from app.core.config import get_settings
from app.rag.llm import answer_params, get_llm, model_name, provider
from app.rag.metering import is_channel_partner, purpose
from app.rag.policies import programs_for
from app.rag.questionnaire import llm_safe_case
from app.rag.state import status_label

log = logging.getLogger(__name__)
CONTACT_FIELDS = {"banker_rm", "mobile", "urban_money_code"}
ATTACHMENT_CHARS = attachment_search.BUDGET_CHARS   # the default; CHAT_ATTACHMENT_CHARS / Admin > New Chat in force


def attachment_chars() -> int:
    return get_settings().chat_attachment_chars or ATTACHMENT_CHARS
NOTHING_FOUND = grounding.NOT_FOUND
PLACES_WAIT_S = 20                    # how long a finished answer waits for its branch map
PROFILE_POLICY_PASSAGES = 3           # policy passages sent with a profile's banker match
_PLACES_POOL = ThreadPoolExecutor(2, thread_name_prefix="places")


def _llm(required: bool = True):
    llm = get_llm("rag")
    if llm is None and required:
        key = "OPENAI_API_KEY" if provider() == "openai" else "GROQ_API_KEY"
        raise RuntimeError(f"{key} is not configured, so AI answers are unavailable.")
    return llm


def _checklist_pending(question: str, case: Optional[dict]) -> Optional[str]:
    try:
        from app.rag import checklist
        return checklist.pending_reply(question, case)
    except Exception:
        log.exception("Checklist reply failed; answering as usual")
        return None


def _ask_sections(case: dict, result: dict) -> List[Tuple[str, str]]:
    policies = [p.model_dump(mode="json", exclude=CONTACT_FIELDS | {"source"}) for p in programs_for(case.get("loan_type"))]
    slim = {k: result.get(k) for k in ("status", "top_lender", "program", "indicative_eligibility", "comparison",
                                       "evidence_source", "concerns_or_deviations")}
    # the names on the partner's screen (Policy Match, Conditional Match...), so a follow-up answer uses them too
    slim["status"] = status_label(slim["status"]) if slim["status"] else slim["status"]
    if isinstance(slim["comparison"], list):
        slim["comparison"] = [{**r, "status": status_label(r.get("status"))} if isinstance(r, dict) else r
                              for r in slim["comparison"]]
    return [("CASE (personal data removed)", json.dumps(llm_safe_case(case), indent=1, default=str)),
            ("LENDER PROGRAM RULES for this loan type (structured policy) [Rules]",
             json.dumps(policies, indent=1, default=str) if policies else "none (recommendation came from policy text or web)"),
            ("RESULT SHOWN TO THE PARTNER [Result]", json.dumps(slim, indent=1, default=str, ensure_ascii=False)[:8000])]


def _att(a):
    """(name, text, id, kind) for an attachment given as an Attachment or a plain (name, text) pair."""
    name, text = a[0], a[1]
    return name, text, (a[2] if len(a) > 2 else ""), (a[3] if len(a) > 3 else "file")


def _attachment_section(attachments, question: str = "") -> List[Tuple[str, str]]:
    """Each upload whole when it fits the budget; a longer one as its passages most relevant to the question,
    found by searching the whole file (app/rag/attachment_search.py), each labelled with its page or sheet."""
    if not attachments:
        return []
    blocks = []
    for i, a in enumerate(attachments, 1):
        name, text, _, kind = _att(a)
        whole = a[4] if len(a) > 4 and a[4] else text     # a long statement's full text (text is cut at 60,000)
        body, searched = attachment_search.context(question, whole, a[5] if len(a) > 5 else "", attachment_chars())
        what = ("image, transcribed" if kind == "image" else "expired, no longer available" if kind == "expired"
                else "file")
        if searched:
            what += "; only its passages most relevant to this question are shown, each labelled with its page or sheet"
        blocks.append(f"[A{i}] {name} ({what})\n{body}")
    return [("FILES ATTACHED BY THE USER to this question (user-provided, not part of the knowledge base). If the "
             "question is about them, answer from them with the same rules (exact figures, nothing invented) and cite "
             "them as [A1], [A2], naming the page or sheet when the passage shows one (e.g. \"[A1], page 30\")",
             "\n\n".join(blocks))]


# "Summarize this", "what does the image say", "explain the attached file": answer from the upload alone.
_ABOUT_UPLOAD = re.compile(r"\b(this|these|the|attached|uploaded|above|my)\s+(docs?|documents?|files?|images?|pictures?|photos?|"
                           r"posters?|screenshots?|pdfs?|sheets?|letters?|attachments?|upload)\b|\battach|\bupload|"
                           r"\b(summari[sz]e|describe|explain|extract|transcribe|read)\b(?!.*\b(knowledge base|kb)\b)", re.I)


def about_upload(question: str, attachments) -> bool:
    return bool(attachments) and bool(_ABOUT_UPLOAD.search(question))


def _attachment_refs(attachments, answer: str, focus: bool) -> List[dict]:
    """Source cards for the attachments the answer cites (all of them when the question was about the upload)."""
    cited = {int(n) for n in re.findall(r"\[A(\d+)\]", answer)}
    out = []
    for i, a in enumerate(attachments, 1):
        name, text, aid, kind = _att(a)
        if i in cited or (focus and not cited):
            out.append({"ref": f"A{i}", "title": name, "source": name, "attachment": True, "attachment_id": aid,
                        "kind": kind, "location": "Your upload", "primary": False,
                        "excerpt": text[:700] + ("…" if len(text) > 700 else "")})
    return out


MIN_SHRINK = 0.3                      # passages are never cut below this share of their length


def _shorten(text: str, n: int) -> str:
    """The text cut to about n characters at a line end (a table row is kept whole or left out)."""
    if len(text) <= n:
        return text
    cut = text[:max(n, 200)]
    return (cut.rsplit("\n", 1)[0] if "\n" in cut[len(cut) // 2:] else cut).rstrip() + "\n[…shortened]"


def _invoke_fitting(llm, prep) -> str:
    """The answer, shortening the passages when the provider says the request is over its token limit."""
    for attempt in range(3):
        try:
            return llm.invoke(prep.messages).content.strip()
        except Exception as e:
            if attempt == 2 or not prep.shrink(e):
                raise


def _tail(partial: str) -> str:
    if not partial:
        return ""
    return ("\n\nYOUR EARLIER ANSWER TO THIS QUESTION WAS CUT OFF. Continue it from exactly where it stopped. "
            "Do not repeat any of it and do not start over. It ended with:\n" + partial[-1500:])


class Prepared:
    """Everything decided before generation: retrieval, context, prompt and whether to answer at all."""

    def __init__(self, mode, question, case, result, loan_type, history, attachments, partial, use_llm=True, profile=None,
                 lang=None, asked=None, typed=None, memory=None, ml_on=False):
        # ml_on: MULTILINGUAL=on for this turn (app/services/multilingual.py): stricter language rules
        self.ml_on = ml_on
        # lang / asked: a Marathi or Hindi question arrives here translated to English (routing and search need
        # English); lang is the language to answer in, asked the partner's own words
        # memory: the chat's loan case this question is about (app/rag/case_memory.py), or None
        self.asked = asked or question
        self.memory = memory if memory is not None and memory.applies else None
        self.case_trace = memory.trace() if memory is not None else None     # also when no case applied (why not)
        self.mode, self.question, self.profile, self.bankers, self.facts = mode, question, profile, None, None
        self.route = None                   # how the message relates to the conversation (app/rag/followup.py)
        self.route_obj = None
        self.calculation = None             # a calculation the app computed (app/rag/calc_question.py)
        self.lookup = None
        self.survey = None                  # "which lenders accept R-Zone ...": a passage per lender (app/rag/survey.py)
        self.draft = None                   # a drafting request: whatsapp, email, training ... (app/rag/drafting.py)
        self.rm_cities = None               # a lender's RMs per city, for a contact question naming no city
        self.gap = None                     # no policy for the lender's product: what is held instead (policy_gap.py)
        self.banker_table = False           # a question asking only for bankers: the app's table is the answer
        self.state = None                   # set here when decided before generation (app/rag/states.py)
        self.lender_plan = None             # the lender order, when AI_ENGINE=on (app/intelligence/preference.py)
        self.removed = 0                    # lender claims taken out of the answer (app/intelligence/validator.py)
        self.state_info = None              # the final state, with its actions
        self.next_action = None             # KNOWLEDGE_GAPS: what to do when lenders cannot be concluded on
        self.report = None                  # the approved report blueprint, REPORT_PATTERNS=on (report_patterns.py)
        self.report_figures = None          # a follow-up about the case: the report's figures again
        self.case_rm = None                 # a banker request answered from the loan case (_case_bankers)
        self.banker_note = ""               # how the case's place was resolved ("Mohol" -> its district city)
        self.card = None                    # PARTNER_CARD: the app-built decision card (app/rag/decision_card.py)
        # A customer profile without a loan type or city: the app asks for them (nothing is searched or guessed).
        self.direct = profile.ask_answer() if profile and profile.missing_for_bankers() else ""
        if self.direct:
            self.state = states.MORE_INFORMATION_REQUIRED
        self.case, self.history, self.attachments = case or {}, history or [], list(attachments or [])
        # A question about the uploaded file is answered from the upload; the knowledge base is not searched, so
        # unrelated passages cannot leak into a summary of the user's own document.
        self.focus = about_upload(question, self.attachments)
        # an uploaded bank statement: ABB, credits, bounces ... computed by the app (app/rag/statement.py)
        self.statement = (statement.from_attachments(question, self.attachments, self.focus, use_llm=use_llm)
                          if not profile else None)
        # uploaded company financials: line items, ratios and loan eligibility computed by the app (financials.py)
        self.financials = (financials.from_attachments(question, self.attachments, self.focus, use_llm=use_llm)
                           if not profile and not self.statement else None)
        if self.direct:
            plan = retrieval.understand(question, self.history, loan_type, use_llm=False)
            self.retrieval = retrieval.Retrieval(
                plan=plan, candidates=[], selected=[], passes=[], timings={},
                validation={"sufficient": True, "reason": "", "checks": [
                    {"check": "customer profile complete", "ok": False, "info": True,
                     "detail": "missing: " + "; ".join(profile.missing_for_bankers()) + " (asked; not searched)"}]})
        elif self.focus:
            plan = retrieval.understand(question, self.history, loan_type, use_llm=False)
            self.retrieval = retrieval.Retrieval(
                plan=plan, candidates=[], selected=[], passes=[], timings={},
                validation={"sufficient": True, "reason": "", "checks": [
                    {"check": "question about the attached file", "ok": True,
                     "detail": "answered from the user's attachments; the knowledge base was not searched"}]})
        elif profile:      # a customer profile: the app picks the bankers; a focused query finds the product's policy
            lt = profile.loan_type or loan_type or ""
            fit = [] if profile.lenders else profile.find_fit()     # "school business": lenders that fund schools
            # a General User (CUSTOMER_CASE_ANSWERS=on): the same ranking, lenders only (bankers.find_for_case)
            self.bankers = (bankers.find_for_case(lt, profile.city, profile.lenders or None, profile.exclude or None)
                            if profile.lenders or profile.exclude else bankers.find_for_case(lt, profile.city))
            if fit:            # the fitting lenders' RMs first; the city's other bankers stay in "Also check"
                first = bankers.find_for_case(lt, profile.city, fit, profile.exclude or None)
                if first.top:
                    first.also = [l for l in dict.fromkeys(first.also + self.bankers.lenders + self.bankers.also)
                                  if l not in first.lenders]
                    self.bankers = first
            profile.eligibility = lender_eligibility.evaluate_all(profile.fields, self.bankers.lenders + profile.explain,
                                                                  profile.question)
            self.bankers, profile.eligibility, self.lender_plan = preference.for_chat(profile.fields, self.bankers,
                                                                                      profile.eligibility)
            profile.order_note = self.lender_plan.note if self.lender_plan else ""
            from app.services import knowledge_gaps                # KNOWLEDGE_GAPS: noted only, saved by the route
            knowledge_gaps.note_lender_results(profile.eligibility, lt, profile.city or "")
            self.next_action = _next_action(profile, lt)
            from app.intelligence import bank_recommend           # BANK_COMPARE=on: scored, compared, recommended
            profile.bank = bank_recommend.for_profile(profile, self.bankers)
            stop = _profile_stop(profile, self.bankers)
            if stop:           # the app answers itself: no further lenders, or the RM lists could not be read
                self.direct, self.state = stop
                self.retrieval = retrieval.Retrieval(
                    plan=retrieval.understand(question, [], lt, use_llm=False), candidates=[], selected=[],
                    passes=[], timings={}, validation={"sufficient": True, "reason": "", "checks": [
                        {"check": "banker search", "ok": self.state != states.RETRIEVAL_FAILURE, "info": True,
                         "detail": self.bankers.error or "no further lender has an RM for this loan type and city"}]})
            else:
                self.retrieval = retrieval.retrieve(profile.search, [], profile.loan_type or loan_type, use_llm,
                                                    supporting=True)
                self.card = decision_card.build(profile, self.bankers)
        else:
            lt = loan_type or self.case.get("loan_type") or (self.memory.loan_type() if self.memory else "") or None
            plan = retrieval.understand(question, self.history, lt, use_llm,
                                        case=self.memory.search_context() if self.memory else None)
            # "Bajaj home loan RM in Pune": the banker directory answers (de-duplicated, newest list first)
            # instead of raw spreadsheet rows, which repeat each banker once per monthly list and copy. Otherwise
            # a question asking for rows (codes, payouts, counts) gets the exact rows. Both are decided before the
            # passage search, which then only has to find supporting passages.
            # "DSCR for PAT 12L ...": the app computes; the passages only support (lender norms)
            # "Income 2L, EMI 40k, calculate FOIR": the formula library, from the typed figures (app/rag/typed_calc.py)
            self.calculation = typed or (calc_question.compute(question, use_llm) if mode == "kb" and not partial else None)
            self.draft = drafting.detect(question) if mode == "kb" and not self.calculation else None
            # "R zone lenders in Pune (with RMs)": which lenders accept it, before the city's bankers of any lender
            self.survey = None if self.calculation or self.draft else _survey(question, plan)
            # "provide rm list" in a chat about a customer: the case's loan type and place (a town the lists do not
            # name is searched as its district city); without a place, the app asks for the city
            # also in "About the result" (mode ask): the result's suggested lenders, and the case sheet's place / PIN
            self.case_rm = (None if self.calculation or self.draft or self.survey or mode not in ("kb", "ask")
                            or partial else _case_bankers(question, plan, self.memory, self.case,
                                                          result if mode == "ask" else None))
            if self.case_rm and self.case_rm.match:
                self.bankers, self.banker_note = self.case_rm.match, self.case_rm.note
            elif not self.case_rm or not self.case_rm.ask:
                self.bankers = None if self.calculation or self.survey else _banker_question(question, plan)
            # "Bajaj home loan RM in Pune" and nothing else, in English: the app writes the answer from its own
            # ranking (no answer-writing call, no passage search); a question asking more goes to the model
            self.banker_table = bool(self.bankers and mode in ("kb", "ask") and not partial and not self.attachments
                                     and not self.draft and _only_bankers(plan, lang or language.detect(question)))
            # "L&T personal loan RM" without a city: the cities the lender has RMs in, and which one (no names)
            self.rm_cities = (None if self.calculation or self.draft or self.survey or self.bankers
                              or (self.case_rm and self.case_rm.ask) else _rm_cities(question, plan))
            if self.case_rm and self.case_rm.ask:
                self.direct, self.state = self.case_rm.ask, states.MORE_INFORMATION_REQUIRED
                self.retrieval = retrieval.Retrieval(
                    plan=plan, candidates=[], selected=[], passes=[], timings={},
                    validation={"sufficient": True, "reason": "", "checks": [
                        {"check": "RM lists by city", "ok": True, "info": True,
                         "detail": f"{self.case_rm.detail}; asked for it (not searched)"}]})
            elif self.banker_table:
                self.retrieval = retrieval.Retrieval(
                    plan=plan, candidates=[], selected=[], passes=[], timings={},
                    validation={"sufficient": True, "reason": "", "checks": [
                        {"check": "banker directory", "ok": True, "info": True,
                         "detail": f"{len(self.bankers.top)} of {len(self.bankers.top) + len(self.bankers.rest)} "
                                   "bankers; answered with the app's table (no passage search, no model)"}]})
            elif self.rm_cities:
                self.direct, self.state = self.rm_cities.text(), states.MORE_INFORMATION_REQUIRED
                self.retrieval = retrieval.Retrieval(
                    plan=plan, candidates=[], selected=[], passes=[], timings={},
                    validation={"sufficient": True, "reason": "", "checks": [
                        {"check": "RM lists by city", "ok": True, "info": True,
                         "detail": f"{self.rm_cities.counts['bankers']} bankers in "
                                   f"{len(self.rm_cities.cities)} cities; asked for the city (not searched)"}]})
            else:
                self.lookup = None if self.bankers or self.survey else _table_lookup(question, plan)
                self.facts = None if self.bankers else _policy_facts(plan, self.memory)   # approved exact values, if any
                self.retrieval = retrieval.retrieve(question, self.history, lt, use_llm, plan=plan,
                                                    supporting=bool(self.bankers or self.lookup or self.facts
                                                                    or self.survey or self.calculation))
        limit_partner_contacts = is_channel_partner()
        if limit_partner_contacts:
            if self.bankers:
                self.bankers.limit_for_partner()
            if self.survey and self.survey.bankers:
                self.survey.bankers.limit_for_partner()
            if self.lookup and bankers.contact_requested(question):
                self.lookup = None
        if self.focus or profile or self.direct or self.banker_table:
            self.lookup = None
        docs = self.retrieval.docs
        if self.bankers:   # the chosen bankers' lists first ([S1]...), then at most 3 policy passages
            # Other contact-list passages are left out: their raw rows (other lenders, older numbers) only compete
            # with the app's de-duplicated choice, and the model picked from them instead.
            fit = list(profile.fit.values()) if profile else []       # each fitting lender's passage
            docs = self.bankers.documents() + fit + [d for d in docs if d.metadata.get("source") not in
                                                     {b.path for b in self.bankers.top} and not _is_contacts(d)
                                                     and d.id not in {f.id for f in fit}][:PROFILE_POLICY_PASSAGES]
        if self.lookup:     # the exact rows first; chunks of the same files would only repeat (part of) them
            docs = self.lookup.documents() + [d for d in docs if d.metadata.get("source") not in self.lookup.paths]
        if self.survey:     # one passage per lender; the search's passages only repeat the same flyers
            docs = self.survey.documents()
        if limit_partner_contacts:
            docs = [d for d in docs if d.metadata.get("section") == "Banker match" or not _is_contacts(d)]
        if self.facts:      # approved values come before everything else
            docs = [self.facts] + docs
        self.docs, self.shortened = docs, False
        # "L&T personal loan for salaried" with no L&T personal-loan policy: what the knowledge base does hold
        if (mode == "kb" and not (self.attachments or partial or profile or self.focus or self.direct
                                  or self.calculation or self.draft or self.survey or self.bankers or self.lookup
                                  or self.facts or self.statement or self.financials)):
            self.gap = policy_gap.find(question, self.retrieval.plan, self.retrieval.selected)
            if self.gap:
                self.direct, self.state = self.gap.text(), states.KNOWLEDGE_BASE_GAP
                from app.services import knowledge_gaps
                knowledge_gaps.note_kb_gap(self.gap.lender, self.gap.product)
        # A knowledge-base question with no reliable evidence is answered "not found" without the LLM.
        # (A profile is still answered: its table and eligibility stand without a passage.)
        self.not_found = (mode == "kb" and not self.retrieval.validation["sufficient"] and not self.attachments
                          and not partial and not self.lookup and not profile and not self.bankers and not self.facts
                          and not self.survey
                          and not self.direct and not self.calculation and not self.draft)
        if self.not_found and self.retrieval.degraded:
            # the search itself failed (even after its retry): "not found" was not established
            self.not_found, self.direct, self.state = False, states.RETRIEVAL_FAILURE_REPLY, states.RETRIEVAL_FAILURE
        rules = (grounding.ask_rules() if mode == "ask" else profiles.rules_for(profile) if profile
                 else getattr(self.calculation, "rules", calc_question.CALC_RULES) if self.calculation
                 else drafting.rules(self.draft, question) if self.draft
                 else statement.RULES if self.statement
                 else financials.RULES if self.financials
                 else survey.rules(self.survey) if self.survey
                 else financials.UPLOAD_RULES if self.focus else "")
        self.language = lang or language.detect(question)  # answer in the partner's language (app/rag/language.py)
        self.shadow = None                              # RESPONSE_RULES_V2: a draft running in shadow, recorded only
        self.instructions = None if self.direct or self.not_found or self.banker_table else self._instructions()
        if profile and not (self.direct or self.not_found or self.banker_table):
            from app.rag import report_patterns
            self.report = report_patterns.for_chat(profile, self.memory, self.case)
        elif self.memory and not (self.direct or self.not_found or self.banker_table):
            from app.rag import report_patterns
            self.report_figures = report_patterns.followup_section(self.memory)
        own = self.asked if self.asked and self.asked.strip() != (question or "").strip() else None
        contact_rule = ("For banker or RM contacts, show only the ranked BANKER MATCH rows, "
                        "up to five across the entire answer. If none are available, leave out personal contacts."
                        if limit_partner_contacts else "")
        self._rules = "\n\n".join(x for x in (rules, contact_rule, language.rules(self.language, own, quote=self.ml_on),
                                               self.instructions.text if self.instructions else "",
                                               self.report.rules if self.report else "") if x)
        self._result, self._partial = result, partial
        self._compose(docs)
        if self.banker_table:      # after _compose: each banker's [S#] is known
            paths = {b.path for b in self.bankers.top}
            pending = any("approv" in w for r in self.refs if r.get("source") in paths for w in r.get("warnings") or [])
            self.direct = bankers.answer(self.bankers, pending)
            if self.banker_note:           # the place was resolved to its district city
                self.direct = f"{self.banker_note}\n\n{self.direct}"

    def _instructions(self):
        """The admin's presentation rule for this answer (app/intelligence/instructions.py), when one applies."""
        if intelligence.mode() != "on":
            return None
        plan = self.retrieval.plan
        fields = self.profile.fields if self.profile else (self.memory.case.facts if self.memory and self.memory.case else {})
        turn = instructions.Turn(
            "new_chat" if self.mode == "kb" else "recommendation_follow_up",
            intelligence.chat_intent({"calculation": self.calculation, "profile": self.profile, "bankers": self.bankers,
                                      "rm_cities": self.rm_cities, "lookup": self.lookup, "survey": self.survey,
                                      "statement": self.statement, "financials": self.financials}),
            (self.profile.loan_type if self.profile else "") or plan.loan_type or next(iter(plan.products), ""),
            instructions.customer_profile(fields))
        self.shadow = instructions.shadow_for_turn(turn)
        return instructions.for_turn(turn)

    def anchored(self, answer: str, post: Optional[dict] = None) -> str:
        """The answer as it goes out: lender claims still failing after the one rewrite removed, and what follow-ups
        read back kept in a customer-case answer shaped by an admin rule."""
        issues = ((post or {}).get("lender_issues") or []) + ((post or {}).get("style_issues") or [])
        if issues:
            self.removed = len(issues)
            answer = validator.repair(answer, issues)
        report = (post or {}).get("report_issues") or []
        if report:                          # REPORT_PATTERNS=on: copied, unmatched-lender or uncalculated lines
            from app.rag import report_guards
            self.removed += len(report)
            answer = report_guards.repair(answer, report)
        # an admin rule or the natural layout (NATURAL_ANSWERS=on) may lose a table that follow-ups read back
        if not ((self.instructions or answer_style.is_on()) and self.profile and answer):
            return answer
        return instructions.keep_anchors(answer, self.profile, self.bankers)

    def _compose(self, docs: List[Document]):
        """The numbered passages, the extra sections and the messages for the model, from these passages."""
        self.context, self.refs = grounding.build_context(docs)
        if self.bankers:
            bankers.number(self.bankers, self.refs)
        if self.survey and self.survey.bankers:
            bankers.number(self.survey.bankers, self.refs)
        profile = self.profile
        held = self.memory.section() if self.memory and not profile else None   # a profile shows its own table
        sections = (([held] if held else []) + ([self.report_figures] if self.report_figures else [])
                    + (_ask_sections(self.case, self._result or {}) if self.mode == "ask" else [])
                    + (profile.sections(self.bankers) if profile else [])
                    + [x for x in [decision_card.prompt_section(self.card)] if x]
                    + ([self.report.section] if self.report else [])
                    + ([self.calculation.section()] if self.calculation else [])
                    + ([self.statement.section()] if self.statement else [])
                    + ([self.financials.section()] if self.financials else [])
                    + _attachment_section(self.attachments, self.question))
        self.extra_text = "\n".join(body for _, body in sections)
        # a profile carried over from earlier in the chat is answered for the whole customer, not "city pune"
        self.messages = grounding.messages(profile.question if profile else self.question, self.context, self.history,
                                           "" if profile else self.retrieval.plan.standalone, sections, self._rules,
                                           _tail(self._partial))

    def shrink(self, e: BaseException) -> bool:
        """The provider refused the request as larger than its token limit (Groq's free tier: 8,000 tokens a minute,
        prompt and answer together): shorten every passage by the same share, so each lender and source keeps its
        place, and rebuild the prompt. False when the error is something else or the passages cannot shrink enough
        to stay useful."""
        from app.rag import failover
        if failover.reason(e) != failover.TOO_LARGE or not self.docs:
            return False
        total = sum(len(d.page_content) for d in self.docs) or 1
        m = re.search(r"Limit (\d+), Requested (\d+)", str(e))
        if m:                     # cut the overshoot plus a margin, counting 4 characters a token (generous)
            limit, requested = int(m.group(1)), int(m.group(2))
            factor = (total - (requested - limit * 0.9) * 4) / total
        else:
            factor = 0.6
        if factor < MIN_SHRINK:
            return False
        self.docs = [Document(page_content=_shorten(d.page_content, int(len(d.page_content) * factor)),
                              metadata=d.metadata, id=d.id) for d in self.docs]
        self.shortened = True
        self._compose(self.docs)
        log.info("Prompt over the provider's token limit: passages shortened to %.0f%%", factor * 100)
        return True

    def breakdown(self) -> dict:
        """Prompt size by component (characters), to split the provider's input tokens for admin reports."""
        human = len(self.messages[1].content)
        parts = {"system": len(self.messages[0].content), "context": len(self.context),
                 "history": len(grounding.history_text(self.history)), "question": len(self.question)}
        parts["other"] = max(0, human - parts["context"] - parts["history"] - parts["question"])
        return parts

    def allowed_text(self) -> str:
        """What the figure check accepts besides the passages: the partner's words and the app's own figures."""
        return (self.question + "\n" + "\n".join(str(m.get("text", "")) for m in self.history) + "\n" + self.extra_text
                + "\n" + (self.memory.case.original_question if self.memory else ""))

    def finish(self, answer: str) -> dict:
        if self.direct:            # the app's own reply; its banker table cites the RM lists it was read from
            return {"sources": grounding.cited_refs(answer, self.refs) if self.banker_table else [],
                    "unsupported_figures": [], "contact_mismatches": [], "invalid_citations": [], "not_found": False}
        answer = grounding.normalize_citations(answer)
        sources = [] if self.not_found else grounding.cited_refs(answer, self.refs)
        if self.attachments and not self.not_found:
            att = _attachment_refs(self.attachments, answer, self.focus)
            # an answer that cites the upload but no passage did not use the knowledge base
            sources = ([r for r in sources if not r.get("uncited")] if att else sources) + att
        if not self.not_found:
            sources = sources + self._app_sources()
        allowed = self.allowed_text()
        figures = [] if self.not_found else grounding.verify_figures(answer, self.context, allowed)
        contacts = [] if self.not_found else grounding.verify_contacts(answer, self.context)
        issues = [] if self.not_found else self._lender_issues(answer, allowed)
        out = {"sources": sources, "unsupported_figures": figures, "contact_mismatches": contacts,
               "lender_issues": issues,
               "invalid_citations": grounding.invalid_citations(answer, self.refs),
               "not_found": self.not_found or grounding.is_not_found(answer)}
        if self.instructions and self.instructions.sections and not self.not_found and layout_check.is_on():
            # RESPONSE_RULES_V2=on: did the answer follow the rule's sections? A plainly ignored layout is a problem
            # for the single rewrite; anything else is only recorded (app/intelligence/layout_check.py)
            found = layout_check.check(answer, self.instructions.sections, self.instructions.lengths)
            if found:
                out["layout"] = found
                out["layout_issues"] = [found["issue"]] if found["rewrite"] else []
        if self.shadow and not self.not_found:      # the shadow draft's sections, checked on the live answer
            out["shadow"] = {k: self.shadow[k] for k in ("rule", "version", "would_add_chars")}
            out["shadow"]["layout"] = layout_check.check(answer, self.shadow["sections"], self.shadow["lengths"])
        if self.report and not self.not_found:      # REPORT_PATTERNS=on (report_guards.py); absent otherwise
            from app.rag import report_guards
            found = report_guards.check(answer, grounding.prompt_text(self.messages), allowed)
            out["report_issues"] = found
            if found:
                log.info("Report guards flagged %s", report_guards.counts(found))
        if answer_style.is_on() and not self.not_found and not self.direct:
            # NATURAL_ANSWERS=on: a claim of review, RM confirmation, approval or a guarantee goes to the single rewrite;
            # robotic writing is only recorded (app/intelligence/answer_style.py)
            fields = self.profile.fields if self.profile else (self.memory.case.facts if self.memory and self.memory.case else {})
            found = answer_style.check(answer, fields)
            out["style"], out["style_issues"] = found["style"], found["accuracy"]
        return out

    def _app_sources(self) -> List[dict]:
        """Source cards for figures the app computed itself (labelled Estimated: indicative, not a sanction)."""
        out = []
        if self.calculation:
            out.append({"app": True, "label": "Estimated", "title": "Calculated by the app",
                        "location": "Indicative; final assessment is the lender's",
                        "excerpt": self.calculation.section()[1][:1500]})
        if self.statement:
            out.append({"app": True, "label": "Estimated", "title": "Statement analysed by the app",
                        "location": "Indicative; the lender's banking analysis decides",
                        "excerpt": self.statement.section()[1][:1500]})
        if self.financials:
            out.append({"app": True, "label": "Estimated", "title": "Financials analysed by the app",
                        "location": "Indicative; the lender's credit assessment decides",
                        "excerpt": self.financials.section()[1][:1500]})
        if self.profile and (self.profile.calc or {}).get("table"):
            out.append({"app": True, "label": "Estimated", "title": "Eligibility calculated by the app",
                        "location": "Indicative; final approval is the lender's", "excerpt": self.profile.calc["table"]})
        return out

    @staticmethod
    def problems(post: dict) -> int:
        return (len(post["unsupported_figures"]) + len(post["invalid_citations"]) + len(post.get("contact_mismatches", []))
                + len(post.get("lender_issues", [])) + len(post.get("report_issues", []))
                + len(post.get("layout_issues", [])) + len(post.get("style_issues", [])))

    def _lender_issues(self, answer: str, typed: str) -> list:
        """Lender claims the app cannot stand behind (AI_ENGINE=on). A failure here leaves the answer as it is."""
        if intelligence.mode() != "on":
            return []
        try:
            rows = self.profile.eligibility if self.profile else []
            plan = self.retrieval.plan
            product = (self.profile.loan_type if self.profile else "") or plan.loan_type or next(iter(plan.products), "")
            evidence = [d.page_content for d in self.docs] + self.extra_text.splitlines()
            if self.profile and self.profile.bank:        # the app's own comparison rows: their values are the app's
                evidence += self.profile.bank.full_table().splitlines()
                evidence += [r.details for r in self.profile.bank.comparison.rows if r.details]
            known = {r["lender"]: r.get("band") for r in rows}
            scores = ({s.lender: s.score for s in self.profile.bank.scores} |
                      {r.lender: None for r in self.profile.bank.comparison.rows if not r.score[:1].isdigit()}
                      if self.profile and self.profile.bank else {})
            return (validator.check(answer, validator.truths(answer, known, product, evidence), typed)
                    + self._checkpoint_issues(answer) + validator.score_issues(answer, scores))
        except Exception:
            log.exception("Lender check failed")
            return []

    def _checkpoint_issues(self, answer: str) -> list:
        """LOAN_CHECKLIST=on: "meets HDFC's FOIR limit" and the like, checked against the case's 21-point checklist."""
        from app.core.config import get_settings
        if get_settings().loan_checklist != "on":
            return []
        from app.rag import checklist
        case = checklist.chat_case(self.case, self.memory)
        if not case.get("loan_type"):
            return []
        return validator.checkpoint_issues(answer, checklist.view(case)["lenders"])

    def verification(self, post: dict, state: str, conf: Optional[dict]) -> Optional[dict]:
        """The answer's verification status (AI_ENGINE=on); None for a reply the app wrote itself."""
        if intelligence.mode() != "on" or (self.direct and not post.get("not_found")):
            return None
        if self.not_found:
            return validator.view(validator.NOT_VERIFIED, ["The knowledge base does not hold this"])
        strength = (self.facts.metadata.get("fact_strength") or "") if self.facts else ""
        shown = [r["band"] for r in (self.profile.eligibility if self.profile else []) if r.get("band")]
        return validator.for_chat(post, state, conf, strength, shown, self.removed, state == states.SOURCE_CONFLICT)

    def trace(self, answer: str, post: dict, generation: Optional[dict], timings: dict) -> dict:
        from app.services import rag_debug
        cfg = rag_debug.config()
        return {"mode": self.mode, "question": self.question, "retrieval": self.retrieval.trace(),
                "context_refs": [{k: r.get(k) for k in ("ref", "source", "title", "page")} for r in self.refs],
                "lookup": self.lookup.trace() if self.lookup else None,
                "survey": self.survey.trace() if self.survey else None,
                "rm_cities": self.rm_cities.trace() if self.rm_cities else None,
                "policy_gap": self.gap.trace() if self.gap else None,
                "evidence": evidence.records(answer, self.refs, {f"S{i}": d.page_content for i, d in enumerate(self.docs, 1)}),
                "prompt": {"version": grounding.PROMPT_VERSION, "system": self.messages[0].content,
                           "context": self.context, "full": grounding.prompt_text(self.messages),
                           "allowed": self.allowed_text()},     # what the figure check also accepted (replays)
                "attachments": [_att(a)[0] for a in self.attachments], "about_upload": self.focus,
                "app_written": bool(self.direct),           # the app's own reply (asks for details), not the model's
                "profile": self.profile.trace() if self.profile else None, "route": self.route,
                "lender_outcomes": self.profile.eligibility if self.profile else None,
                **({"bank_comparison": self.profile.bank.record()} if self.profile and self.profile.bank else {}),
                "response_rule": ({**self.instructions.trace(), **({"layout": post["layout"]} if post.get("layout") else {})}
                                  if self.instructions else None),
                **({"response_rule_shadow": post["shadow"]} if post.get("shadow") else {}),
                **({"report_pattern": {**self.report.trace(), "guards": _guard_counts(post)}} if self.report else {}),
                "lender_rule": self.lender_plan.trace() if self.lender_plan else None,
                "case_memory": self.case_trace,
                **({"answer_style": {"style": post.get("style") or [],
                                     "claims": [i.text for i in post.get("style_issues", [])]}}
                   if "style" in post else {}),
                "calculation": self.calculation.trace() if self.calculation else None,
                "language": self.language, "draft": self.draft,
                "asked": self.asked if self.asked != self.question else None,
                "statement": self.statement.trace() if self.statement else None,
                "financials": self.financials.trace() if self.financials else None,
                "state": self.state_info,
                "bankers": self.bankers.trace() if self.bankers else None,
                "generation": generation, "answer": answer, "citations": post["sources"],
                "unsupported_figures": post["unsupported_figures"], "invalid_citations": post["invalid_citations"],
                "contact_mismatches": post.get("contact_mismatches", []),
                "not_found": post["not_found"], "timings": {**self.retrieval.timings, **timings},
                "config": {**cfg, "hash": rag_debug.config_hash(cfg)}}


# Asks for people at a lender (not codes, payouts or pincodes, which the table lookup answers).
_ASKS_BANKER = re.compile(r"\b(rms?|sms?|asms?|bankers?|relationship managers?|sales managers?|managers?|contacts?|"
                          r"phone|mobile|whom|who is)\b", re.I)


def _banker_question(question: str, plan) -> Optional["bankers.Match"]:
    """The directory's bankers for a question naming a bank or product and a city; None when it is not such a
    question, the directory is not built yet, or nothing matches (then the table lookup is tried)."""
    from app.services import banker_directory
    text = plan.standalone if plan.rewrite == "llm" else question
    if not (_ASKS_BANKER.search(text) and (plan.banks or plan.products)) or {"code", "payout", "pincode"} & set(plan.metrics):
        return None
    try:
        city = banker_directory.known_city(text)
        if not city:
            return None
        # "car loan, education loan and machinery loan contacts": each product's bankers, not only the first's
        found = [bankers.find(p, city, plan.banks or None) for p in (plan.products or [""])]
        found = [m for m in found if m.top and m.source == "directory"]
    except Exception:
        log.exception("Banker directory lookup failed")
        return None
    return bankers.combine(found) if found else None


# "provide rm list", "RM contacts for this case": a request for bankers (narrower than _ASKS_BANKER, which also
# matches "who is eligible")
PER_RESULT_LENDER = 3          # "About the result": RMs for each of the result's suggested lenders
_RM_REQUEST = re.compile(r"\b(rms?|relationship managers?|bankers?|sales managers?|asms?|rm (?:list|contacts?|details?|"
                         r"numbers?)|contact (?:list|details|numbers?|persons?)|contacts? (?:of|for) (?:the )?"
                         r"(?:bank|lender|rm)s?)\b", re.I)


@dataclass
class CaseBankers:
    """A banker request answered from the chat's loan case: its loan type and place stand in for what the message
    leaves out. match: the bankers found; note: how the place was resolved; ask: the app's question back."""
    match: Optional["bankers.Match"] = None
    note: str = ""
    ask: str = ""
    detail: str = ""


def _case_bankers(question: str, plan, memory, sheet: Optional[dict] = None,
                  result: Optional[dict] = None) -> Optional[CaseBankers]:
    """A request for bankers that names no city (or no loan type): the loan case's place and loan type are used.
    A place the RM lists do not name ("Mohol") is searched as its district city ("Solapur"), and the answer says so.
    With no place to search, the app asks for the city itself: never a model reading raw rows from every city.
    None when the message is not such a request (then the usual routes apply).

    sheet: the New Chat case sheet (questionnaire / "Fill the form"): its loan type, and its place or PIN when the
    typed case has none (app/rag/result_bankers.case_city). result: a "Find suitable banks" result being asked about
    ("About the result"): without a bank named, the RMs of its suggested lender and the next suitable ones."""
    from app.rag import result_bankers
    from app.services import banker_directory, places
    text = plan.standalone if plan.rewrite == "llm" else question
    if not _RM_REQUEST.search(text) or not set(plan.metrics) <= {"contact"}:
        return None
    sheet = sheet or {}
    typed = memory is not None and getattr(memory, "case", None) is not None
    facts = (memory.case.facts or {}) if typed else {}
    if not typed and not sheet.get("loan_type"):                    # no customer in this chat: the usual routes
        return None
    case = {**{k: v for k, v in sheet.items() if v not in (None, "")}, **facts}
    named = banker_directory.known_city(text)
    if named and (plan.products or plan.banks):                     # "car loan RM in Pune": _banker_question
        return None
    lt = (plan.products[0] if len(plan.products) == 1 else "") or plan.loan_type or case.get("loan_type") or ""
    in_order = not plan.banks and bool(result_bankers.suggested_lenders(result or {}))
    banks = plan.banks or result_bankers.suggested_lenders(result or {})
    if banks:
        banks = [banker_directory.canonical_lender(b)[0] or b for b in banks]

    def search(city):
        """The result's lenders in its order (the suggested one's RMs first, PER_RESULT_LENDER each); a bank the
        partner names: the usual ranking."""
        if not in_order:
            return bankers.find(lt, city, banks or None)
        found = [bankers.find(lt, city, [b], top=PER_RESULT_LENDER) for b in banks]
        m = bankers.combine([x for x in found if x.top] or found[:1])
        m.loan_type, m.lenders_filter = lt, list(banks)
        m.error = next((x.error for x in found if x.error), "")
        m.order = (f"the suggested lender first ({banks[0]}), then the next suitable "
                   f"lender{'s' if len(banks) > 2 else ''} in the result's order; newest RM lists first within each."
                   if len(banks) > 1 else "newest RM lists first.")
        m.rest = []                    # "Show more bankers" pages the usual ranking: not offered for this order
        return m
    place = named or case.get("property_location") or case.get("job_location") or ""
    if not place and lt:                     # the case sheet: its location / city, else its property or home PIN
        city, where, note = result_bankers.case_city(case)
        if city:
            try:
                m = search(city)
            except Exception:
                log.exception("Banker directory lookup failed")
                return None
            if m.top:
                return CaseBankers(match=m, note=note, detail=f"{lt} RMs for {city} (from the case sheet: {where})")
            if m.error:
                return None
            who = f" at {', '.join(banks)}" if banks else ""
            return CaseBankers(ask=f"No {lt} RM{who} is listed for **{city}** in the RM lists. Which nearby city "
                                   "should I search?", detail=f"{city}: no {lt} RM")
        place = where
    if not place:
        if plan.banks:                     # "Kotak RM list": the lender's cities (_rm_cities)
            return None
        need = "the city" + ("" if lt else " and the loan type")
        return CaseBankers(ask=f"Which city should I search{'' if lt else ', and for which loan type'}? The RM lists "
                               f"are kept by city{f' and loan type' if not lt else ''}, so I need {need} to give "
                               "you the right bankers.", detail="no city in the message or the case")
    if not lt:
        return CaseBankers(ask=f"Which loan type are the bankers for in {place}? The RM lists are kept by loan type "
                               "(for example Home Loan, LAP, Business Loan).", detail="no loan type")
    city, note = banker_directory.known_city(place), ""
    if not city:
        dist = places.district(place)
        city = banker_directory.known_city(dist) if dist else ""
        if city:
            note = (f"No {lt} RM is listed for **{place}** in the RM lists, so these are the RMs listed for "
                    f"**{city}**, its district city.")
    if not city:
        return CaseBankers(ask=f"No {lt} RM is listed for **{place}** in the RM lists. Which nearby city should I "
                               "search?", detail=f"{place}: not in the RM lists, no district found")
    try:
        m = search(city)
    except Exception:
        log.exception("Banker directory lookup failed")
        return None
    if not m.top:
        if m.error:
            return None
        who = f" at {', '.join(banks)}" if banks else ""
        return CaseBankers(ask=f"No {lt} RM{who} is listed for **{city}** in the RM lists. Which nearby city should "
                               "I search?", detail=f"{city}: no {lt} RM")
    return CaseBankers(match=m, note=note, detail=f"{lt} RMs for {city}" + (f" (district of {place})" if note else ""))


def _only_bankers(plan, lang: str) -> bool:
    """The question asks for bankers and nothing else (no CIBIL, ROI, code ...), in English: the app's banker
    table answers it as well as the model would. Other languages are written by the model."""
    return set(plan.metrics) <= {"contact"} and not language.needs_translation(lang)


def _rm_cities(question: str, plan) -> Optional["bankers.CitySummary"]:
    """A contact question naming one lender, at most one loan type and no city: the lender's RMs per city."""
    from app.services import banker_directory
    text = plan.standalone if plan.rewrite == "llm" else question
    if not (_ASKS_BANKER.search(text) and len(plan.banks) == 1 and len(plan.products) <= 1) \
            or {"code", "payout", "pincode"} & set(plan.metrics):
        return None
    try:
        if banker_directory.known_city(text):
            return None
        return bankers.city_summary(question, plan.banks[0], plan.products[0] if plan.products else "")
    except Exception:
        log.exception("RM city summary failed")
        return None


def _is_contacts(doc) -> bool:
    try:
        from app.services import kb_versions
        return (kb_versions.authority_map().get(doc.metadata.get("source") or "") or {}).get("doc_type") == "Contacts"
    except Exception:
        return False


def _policy_facts(plan, memory=None):
    """Approved values for the question; across lenders (no lender named), ranked for the loan case's figures."""
    from app.services import policy_facts
    figures = {**memory.details(), **memory.hypothetical} if memory is not None else {}
    return policy_facts.for_question(plan, figures)


def _survey(question: str, plan) -> Optional["survey.Survey"]:
    try:
        return survey.find(plan.standalone if plan.rewrite == "llm" else question, plan.banks, plan.products)
    except Exception:
        log.exception("Lender survey failed")
        return None


def _table_lookup(question: str, plan) -> Optional["lookup.Lookup"]:
    try:
        return lookup.find(plan.standalone if plan.rewrite == "llm" else question, plan.banks, plan.products)
    except Exception:
        log.exception("Table lookup failed")
        return None


def _guard_counts(post: dict) -> dict:
    """The report guards' findings on the answer as traced, by kind (counts only; the lines are in the answer)."""
    from app.rag import report_guards
    return report_guards.counts(post.get("report_issues") or [])


def _correct(llm, prep: Prepared, answer: str, post: dict) -> Tuple[str, dict, dict]:
    """One rewrite of an answer that failed the source check. Returns (answer, post, what happened); the
    rewrite is used only if it has fewer problems and still answers (it is not a 'not found' reply)."""
    keys = ("unsupported_figures", "invalid_citations", "contact_mismatches")
    claims = [i.text for i in post.get("lender_issues", [])]
    styled = [i.text for i in post.get("style_issues", [])]         # NATURAL_ANSWERS=on: claims not on record
    report = [i.text for i in post.get("report_issues", [])]
    layout = list(post.get("layout_issues") or [])
    info = {"original": answer, "before": {**{k: post[k] for k in keys}, "lender_issues": claims,
                                           **({"style_issues": styled} if styled else {}),
                                           **({"report_issues": report} if report else {}),
                                           **({"layout_issues": layout} if layout else {})},
            "accepted": False}
    try:
        with purpose("answer_check"):
            msgs = grounding.correction_messages(prep.messages, answer, post["unsupported_figures"], post["invalid_citations"],
                                                 post["contact_mismatches"], claims + styled, report, layout)
            fixed = grounding.normalize_citations(llm.invoke(msgs).content.strip())
    except Exception as e:
        log.warning("Answer correction failed: %s", e)
        info["error"] = f"{type(e).__name__}: {e}"[:200]
        return answer, post, info
    fpost = prep.finish(fixed)
    info["after"] = {k: fpost[k] for k in keys}
    if report:
        info["after"]["report_issues"] = [i.text for i in fpost.get("report_issues", [])]
    if layout:
        info["after"]["layout_issues"] = list(fpost.get("layout_issues") or [])
    if styled:
        info["after"]["style_issues"] = [i.text for i in fpost.get("style_issues", [])]
    if fixed and not grounding.is_not_found(fixed) and Prepared.problems(fpost) < Prepared.problems(post):
        info["accepted"] = True
        return fixed, fpost, info
    return answer, post, info


def _generation(llm=None, stopped: bool = False, correction: Optional[dict] = None, live: Optional[dict] = None) -> dict:
    d = answer_params()                   # the partner's own provider and model on their key (BYOK)
    return {**d, "model": model_name(llm) or d["model"], "stopped": stopped,
            **({"correction": correction} if correction else {}), **({"live_check": live} if live else {})}


def _brief(r: Optional[dict]) -> Optional[dict]:
    return r and {k: r.get(k) for k in ("verdict", "claims", "supported", "partial", "unsupported", "problems", "error")}


def _live_check(llm, prep: Prepared, answer: str, post: dict) -> Tuple[str, dict, dict, Optional[dict]]:
    """Check every claim of a finished answer (fast model); rewrite it once without unsupported claims and check the
    rewrite. Returns (answer, post, what happened, the partner-facing confidence)."""
    fast = get_llm("fast")
    first = live_check.check(prep, answer, fast)
    result, corrected, info = first, False, {"model": model_name(fast), "first": _brief(first)}
    claims = live_check.unsupported(first)
    if claims:
        try:
            with purpose("answer_check"):
                fixed = grounding.normalize_citations(llm.invoke(live_check.correction(prep, answer, claims)).content.strip())
            fpost = prep.finish(fixed)
            if fixed and not grounding.is_not_found(fixed) and Prepared.problems(fpost) <= Prepared.problems(post):
                again = live_check.check(prep, fixed, fast)
                info["after"] = _brief(again)
                if again and again.get("verdict") != "ERROR" and len(live_check.unsupported(again)) < len(claims):
                    answer, post, result, corrected = fixed, fpost, again, True
        except Exception as e:
            log.warning("Claim-check rewrite failed: %s", e)
            info["error"] = f"{type(e).__name__}: {e}"[:200]
    info["accepted"] = corrected
    conf = live_check.confidence(prep, post, result, corrected)
    info["confidence"] = conf
    return answer, post, info, conf


def _record(prep: Prepared, answer: str, post: dict, generation, timings, user_id, origin) -> Tuple[Optional[str], dict]:
    from app.services import rag_debug
    data = prep.trace(answer, post, generation, timings)
    return rag_debug.record(data, user_id, origin), data


def _status_after_search(prep: Prepared) -> dict:
    r = prep.retrieval
    if prep.rm_cities:
        return {"stage": "read", "text": f"Counted RMs in {len(prep.rm_cities.cities)} cities"}
    if prep.gap:
        return {"stage": "read", "text": f"No {prep.gap.what} policy in the knowledge base"}
    if prep.direct and not prep.banker_table:
        return {"stage": "read", "text": "Some customer details are missing"}
    if prep.focus:
        n = len(prep.attachments)
        return {"stage": "read", "text": f"Reading your {'file' if n == 1 else f'{n} files'}"}
    files = len({d.metadata.get("source") for d in r.docs})
    if prep.bankers is not None:
        n = len(prep.bankers.top)
        return {"stage": "read", "text": f"Matched {n} banker{'' if n == 1 else 's'} in {prep.bankers.city}" if n
                else "No matching banker in the knowledge base"}
    if prep.lookup:
        n, f = prep.lookup.total, prep.lookup.file_count
        return {"stage": "read", "text": f"Found {n} matching row{'' if n == 1 else 's'} in {f} table{'' if f == 1 else 's'}"}
    if prep.not_found:
        return {"stage": "read", "text": "No reliable evidence found in the knowledge base"}
    if not files:
        return {"stage": "read", "text": "No matching documents found"}
    return {"stage": "read", "text": f"Reading {files} relevant document{'' if files == 1 else 's'}"}


def _direct_trace(mode: str, question: str, what: str, answer: str, seconds: float) -> dict:
    """Trace for a small-talk reply: no retrieval, no knowledge-base prompt."""
    from app.services import rag_debug
    cfg = rag_debug.config()
    return {"mode": mode, "question": question, "route": f"direct ({what})",
            "retrieval": {"plan": {"question": question, "standalone": question, "queries": [], "rewrite": "none"},
                          "passes": [], "candidates": [], "selected": [], "timings": {},
                          "validation": {"sufficient": True, "reason": "", "checks": [
                              {"check": "conversational message", "ok": True, "info": True,
                               "detail": f"{what}: answered directly, the knowledge base was not searched"}]}},
            "prompt": {"version": "smalltalk (fixed reply, no LLM)", "system": "", "context": "", "full": ""},
            "generation": None,
            "answer": answer, "citations": [], "unsupported_figures": [], "invalid_citations": [], "not_found": False,
            "attachments": [], "timings": {"generate_s": round(seconds, 3)}, "config": {**cfg, "hash": rag_debug.config_hash(cfg)}}


def _web_trace(mode: str, question: str, results: List[dict], msgs, answer: str, post: dict, llm, seconds: dict,
               route: str = "web", prompt: tuple = ("web-v1", websearch.SYSTEM),
               detail: str = "") -> dict:
    """Trace for a web-search answer, in the same shape as a knowledge-base trace."""
    from app.services import rag_debug
    cfg = rag_debug.config()
    cands = [{"id": r["url"], "source": r["url"], "title": r["title"], "page": None, "section": websearch.domain(r["url"]),
              "bank": "", "product": "", "version": None, "status": "", "corpus": "web", "vector_score": None,
              "vector_rank": None, "keyword_score": None, "exact": False, "found_by": ["web"], "fused": None,
              "rerank": None, "score": None, "bank_match": False, "product_match": None, "dropped": "",
              "selected": True, "text": r["content"][:700]} for r in results]
    return {"mode": mode, "question": question, "route": route,
            "retrieval": {"plan": {"question": question, "standalone": question, "queries": [question], "rewrite": "none"},
                          "passes": [], "candidates": cands, "selected": [c["id"] for c in cands], "timings": {},
                          "validation": {"sufficient": bool(results), "reason": "" if results else "no web results", "checks": [
                              {"check": "public-information question", "ok": True, "info": True,
                               "detail": detail or f"answered from a Tavily web search ({len(results)} results); the knowledge base was not searched"}]}},
            "prompt": {"version": prompt[0], "system": prompt[1], "context": websearch.context(results),
                       "full": grounding.prompt_text(msgs) if msgs else ""},
            "generation": _generation(llm) if llm is not None and results else None, "answer": answer,
            "evidence": post.get("evidence"), "web_status": post.get("web_status"),
            "evidence_route": post.get("evidence_route"),
            "citations": post["sources"], "unsupported_figures": post["unsupported"],
            "invalid_citations": post.get("invalid_citations", []),
            "not_found": not results, "attachments": [], "timings": seconds, "config": {**cfg, "hash": rag_debug.config_hash(cfg)}}


def _web_post(answer: str, question: str, results: List[dict]) -> dict:
    """Checks of a web answer: figures and links not in the results, citations to results that do not exist,
    figures stated without the source's qualifier ("starting from", "up to"), figures only a search snippet
    supports; and the claim-level evidence record (app/rag/evidence.py)."""
    refs = websearch.refs(results)
    answer = grounding.normalize_citations(answer)
    figures = grounding.verify_figures(answer, websearch.context(results), question) if results else []
    figures = [f for f in figures if not re.fullmatch(r"W\d+", f)]
    known = {r["ref"] for r in refs}
    cited_refs = re.findall(r"W\d+", " ".join(re.findall(r"[\[【]((?:W\d+[,;\s†\w-]*)+)[\]】]", answer)))
    invalid = [f"[{c}]" for c in dict.fromkeys(cited_refs) if c not in known]
    records = evidence.records(answer, refs, {r["ref"]: res["content"] for r, res in zip(refs, results)})
    qualifiers = list(dict.fromkeys(f for rec in records for f in rec["qualifiers_dropped"]))
    snippet_only = list(dict.fromkeys(f for rec in records if rec["extraction_method"] == "snippet"
                                      for f in rec["figures_supported"]))
    unsupported = (websearch.unsupported_links(answer, results) + figures
                   + [f"{c} (no such search result)" for c in invalid]
                   + [f"{q} (the source says it is a minimum / maximum, e.g. \"starting from\")" for q in qualifiers]
                   + [f"{s} (only in a search snippet; the page was not read)" for s in snippet_only]
                   + [f"{f} (only one non-official website gives this; verify on the official site)"
                      for f in websearch.single_source(answer, results) if f not in figures])
    return {"sources": websearch.cited(answer, refs) if results else [], "unsupported": list(dict.fromkeys(unsupported)),
            "invalid_citations": invalid, "qualifiers": qualifiers, "snippet_only": snippet_only, "evidence": records}


BLOCKED_REPLY = ("I can't search the web for this without sending personal or internal details. Ask again "
                 "without customer names, phone numbers, PAN, account numbers or 9paisa codes.")


def _stream_web(mode, question, history, user_id, llm, lang=None, route=None) -> Iterator[Tuple[str, object]]:
    """A public-information answer from a web search; route (evidence_router): an insurer's plan question,
    searched on the insurer's own site and the regulator's only."""
    from app.services import rag_debug
    yield "status", {"stage": "search", "text": f"Searching {route.institution}'s website" if route and route.institution
                     else "Searching the web"}
    t0 = time.perf_counter()
    results, status = websearch.search_status(question, domains=route.domains if route else None,
                                              institution=route.institution if route else None,
                                              terms=route.terms if route else None)
    t_search = time.perf_counter() - t0
    if status in (websearch.FAILED, websearch.RATE_LIMITED):     # the search did not run: never "not found"
        rag_debug.record(_web_trace(mode, question, [], None, "", {"sources": [], "unsupported": [], "web_status": status,
                                                                   "evidence_route": route.trace() if route else None},
                                    llm, {"search_s": round(t_search, 3)}), user_id, "chat")
        raise websearch.SearchFailed(status)
    yield "status", {"stage": "read", "text": f"Reading {len(results)} web result{'' if len(results) == 1 else 's'}"
                     if results else "No web results found"}
    msgs, parts, done = None, [], False
    try:
        if status == websearch.BLOCKED:
            parts.append(BLOCKED_REPLY)
            yield "token", BLOCKED_REPLY
            done = True
        elif not results:
            nothing = language.web_not_found(lang, websearch.NOT_FOUND)
            parts.append(nothing)
            yield "token", nothing
            done = True
        else:
            yield "status", {"stage": "write", "text": "Preparing answer"}
            msgs = websearch.messages(question, results, history, lang=lang)
            with purpose("answer_web"):
                for chunk in llm.stream(msgs):
                    if chunk.content:
                        parts.append(chunk.content)
                        yield "token", chunk.content
            done = True
    finally:
        answer = "".join(parts)
        post = {**_web_post(answer, question, results), "web_status": status,
                "evidence_route": route.trace() if route else None}
        rag_debug.record(_web_trace(mode, question, results, msgs, answer, post, llm,
                                    {"search_s": round(t_search, 3), "total_s": round(time.perf_counter() - t0, 3),
                                     **({} if done else {"stopped": True})}), user_id, "chat")
    yield "sources", post["sources"]
    if post["unsupported"]:
        yield "verification", {"unsupported": post["unsupported"]}


def _official_target(prep, llm) -> Optional["official_answer.Target"]:
    """A knowledge-base gap the lender's own website may answer (OFFICIAL_WEB_FALLBACK), else None."""
    if llm is None or not official_answer.enabled():
        return None
    try:
        return official_answer.target(prep)
    except Exception:
        log.exception("Official-site fallback: could not read the question")
        return None


def _official_trace(prep, t, results, msgs, answer, post, llm, seconds) -> dict:
    return _web_trace(prep.mode, prep.question, results, msgs, answer, post, llm, seconds, route="official-web",
                      prompt=("official-v3", official_answer.SYSTEM),
                      detail=f"the knowledge base had {'no ' + prep.gap.what + ' policy' if prep.gap else 'no evidence'}; "
                             f"answered from {len(results)} page(s) of {t.lender}'s own website ({', '.join(t.criteria)})")


def _official_state(prep, answer: str) -> dict:
    info = official_answer.state(answer)
    return {**info, "actions": prep.gap.chips()} if prep.gap else info


def _stream_official(prep, t, llm, user_id, lang) -> Iterator[Tuple[str, object]]:
    """Answer from the lender's own pages (between the knowledge-base sections of a policy gap, when there is one).
    Returns None when answered; else the search status (having sent only status events): the caller then answers
    "not found" or the gap reply, with official_answer.note for that status."""
    from app.services import rag_debug
    yield "status", {"stage": "search", "text": f"Not in the knowledge base: checking {t.lender}'s website"}
    t0 = time.perf_counter()
    results, status = official_answer.pages(t)
    if not results:
        return status
    yield "status", {"stage": "read", "text": f"Reading {len(results)} page{'' if len(results) == 1 else 's'} "
                                              f"from {t.lender}'s website"}
    yield "status", {"stage": "write", "text": "Preparing answer"}
    msgs, parts, done = official_answer.messages(prep.question, results, t.lender, lang), [], False
    head, tail = prep.gap.with_website() if prep.gap else ("", "")
    try:
        if head:
            yield "token", head
        with purpose("answer_web"):
            for chunk in llm.stream(msgs):
                if chunk.content:
                    parts.append(chunk.content)
                    yield "token", chunk.content
        if tail:
            yield "token", tail
        done = True
    finally:
        answer = "".join(parts)                       # the website's answer alone is checked against the pages
        post = _web_post(answer, prep.question, results)
        rag_debug.record(_official_trace(prep, t, results, msgs, head + answer + (tail if done else ""), post, llm,
                                         {"total_s": round(time.perf_counter() - t0, 3),
                                          **({} if done else {"stopped": True})}), user_id, "chat")
    yield "sources", post["sources"] if official_answer.found(answer) else []
    yield "state", _official_state(prep, answer)
    if post["unsupported"]:
        yield "verification", {"unsupported": post["unsupported"]}
    return None


def _with_note(text: str, note: str) -> str:
    return f"{text}\n\n{note}" if note else text


def _typed_calc(mode: str, question: str, history, attachments, partial: str) -> bool:
    """A calculation from typed figures for the formula library (app/rag/typed_calc.py); the calculators New Chat
    already had (DSCR, MPBF, ABB ...) keep their questions."""
    return (mode == "kb" and not partial and not attachments and typed_calc.wanted(question, history)
            and not calc_question.detect(question))


def _is_profile(mode: str, question: str, attachments, partial: str) -> bool:
    """A new knowledge-base question that describes a customer and asks which bankers to approach."""
    return mode == "kb" and not partial and not attachments and profiles.detect(question)


def _read_profile(question: str) -> Optional["profiles.Profile"]:
    """The extracted profile, or None (then the question is answered like any other)."""
    try:
        return profiles.extract(question)
    except Exception:
        log.exception("Could not read the customer profile")
        return None


def _route(mode: str, question: str, history, attachments, partial: str, user_id: Optional[int] = None):
    """A knowledge-base message in a conversation: how it relates to the customer and answers before it
    (followup.py). Returns (route or None, the history to answer with: none for a new question or case)."""
    if mode != "kb" or partial or attachments:
        return None, history
    if not history:
        if followup.needs_lender(question, []):
            return followup.Route(relation="clarify", reason="a lender fact with no lender or product",
                                  direct=followup.ASK_WHICH), history
        return None, history
    route = followup.resolve(question, history, user_id, _conversation_id())
    if route and (route.relation in ("new", "new_case") or route.question):
        return route, []                          # route.question: answered on its own (followup.lender_facts)
    return route, history


def _case_memory(mode: str, question: str, attachments, partial: str, user_id: Optional[int], sheet=None):
    """The chat's loan case for a knowledge-base message (app/rag/case_memory.py), after the chat's case sheet's
    changed answers are copied into it (app/rag/case_sheet.py); None when not applicable or reading the cases
    failed (then the message is answered as before)."""
    if mode != "kb" or partial or attachments:
        return None
    try:
        if sheet:
            from app.rag import case_sheet
            case_sheet.sync(user_id, _conversation_id(), sheet)
        return case_memory.resolve(question, user_id, _conversation_id())
    except Exception:
        log.exception("Could not read the chat's loan cases")
        return None


def _case_direct(mode, question, memory, text, state, actions, user_id) -> Tuple[str, dict]:
    """The app's own reply about the loan case (details noted, which case is meant)."""
    info = {"state": state, "retry": False, "notice": "", "actions": actions}
    _record_direct(mode, question, f"case memory: {memory.relation}", text, 0.0, user_id, "chat",
                   extra={"case_memory": memory.trace(), "state": info})
    return text, info


def _tag_case(memory):
    """Remember which loan case this answer is about (its later turns are left out of other cases' answers)."""
    if memory is None or not memory.applies or memory.case is None or not memory.case.id:
        return
    from app.services import loan_cases, rag_debug
    try:
        cid, mid = rag_debug.message_link.get() or (None, None)
    except LookupError:
        return
    loan_cases.tag(memory.user_id, cid, mid, memory.case.id)


def _next_action(profile, loan_type: str) -> Optional[dict]:
    """KNOWLEDGE_GAPS (not off): the next-action card for a typed customer case (app/intelligence/next_action.py);
    the route sends it only to accounts allowed to see it. Never breaks an answer."""
    from app.intelligence import lender_status, next_action
    if lender_status.mode() == "off":
        return None
    try:
        return next_action.build(profile.eligibility or [], profile.fields or {}, loan_type, profile.city or "")
    except Exception:
        log.exception("Next action failed; the answer goes without it")
        return None


def _card(card: dict, lang: Optional[str], turn) -> dict:
    """The next-action card in the answer's language, as the app's other own replies (MULTILINGUAL on)."""
    from app.intelligence import next_action
    return next_action.localised(card, lang) if turn.notes.get("on") else card


def _with_undo(info: Optional[dict], memory) -> Optional[dict]:
    """An answer whose message changed the case gets an Undo chip (a misread what-if is one tap to take back)."""
    act = memory.undo_action() if memory is not None else None
    if not act or not isinstance(info, dict):
        return info
    return {**info, "actions": [act] + list(info.get("actions") or [])}


def _conversation_id() -> Optional[str]:
    from app.services import rag_debug
    try:
        return (rag_debug.message_link.get() or (None, None))[0]
    except LookupError:
        return None


def _profile_stop(profile, match) -> Optional[Tuple[str, str]]:
    """(the app's own reply, state) when a customer's banker search cannot be answered from the RM lists."""
    if match.top:
        return None
    if match.error:
        return states.RM_LISTS_FAILURE_REPLY, states.RETRIEVAL_FAILURE
    if profile.exclude and not profile.lenders:
        lt, city = profile.loan_type or "loan", profile.city
        rules = ("" if lender_eligibility.any_rules(profile.loan_type) else
                 " These lenders are matched by RM availability; their eligibility rules aren't loaded in the app, so "
                 "this is not a judgement on eligibility.")
        return (f"I couldn't find additional lenders beyond the {len(profile.exclude)} already listed for this customer "
                f"({lt} in {city}): the current RM lists have no other {lt} RM in {city}.{rules}\n\n"
                "You can broaden the search by changing the city, the loan type or the customer's details.",
                states.NO_ADDITIONAL_MATCHES)
    return None


def _clarify(mode, question, er, user_id, origin) -> Tuple[str, dict]:
    """A short clarifying question (evidence_router: the question names an insurer but no plan or topic)."""
    info = {"state": states.CLARIFICATION_REQUIRED, "retry": False, "notice": "",
            "actions": [states.action(o["label"], o["text"], o["send"]) for o in er.options]}
    _record_direct(mode, question, "clarify: " + er.reason, er.clarification, 0.0, user_id, origin,
                   extra={"evidence_route": er.trace(), "state": info})
    return er.clarification, info


def _direct_route(mode, question, route, user_id, origin) -> Tuple[str, dict, Optional[str]]:
    """A follow-up the app answers itself (a new case, a clarifying question): (answer, state, trace id)."""
    st = states.CLARIFICATION_REQUIRED if route.relation == "clarify" else states.MORE_INFORMATION_REQUIRED
    info = {"state": st, "retry": False, "notice": "", "actions": [states.action(o[:40], o) for o in route.options]}
    tid, _ = _record_direct(mode, question, f"follow-up: {route.relation}", route.direct, 0.0, user_id, origin,
                            extra={"route": route.trace(), "state": info})
    return route.direct, info, tid


def _remember(prep: "Prepared", user_id: Optional[int]) -> Optional[str]:
    """Store a customer's banker recommendation (app/services/recommendations.py)."""
    prof, match = prep.profile, prep.bankers
    if prof is None or match is None:
        return None
    from app.services import recommendations
    shown = match.lenders
    return recommendations.save(
        user_id, _conversation_id(), relation=prof.relation or "new_profile", question=prof.question,
        loan_type=prof.loan_type, city=prof.city,
        profile={"fields": prof.fields, "other": prof.other, "scenario": prof.scenario},
        shown=shown, seen=list(dict.fromkeys(prof.seen_before + shown)), evaluations=prof.eligibility,
        sources=list(dict.fromkeys(b.path for b in match.top)), state=(prep.state_info or {}).get("state", ""),
        base_id=prof.base_id, hypothetical=prof.hypothetical,
        **({"scores": prof.bank.record()} if prof.bank is not None else {}))


def _lead_for(card: dict, profile, memory, user_id: Optional[int]) -> Optional[dict]:
    """Record a General User's case on their lead (app/services/leads.py); the card's "Yes, contact me" uses the
    result. A what-if is never recorded as the case: it only finds the lead the case already has. None when
    LEADS_CRM is off, on any error, or without a stored conversation."""
    from app.services import leads
    if not leads.enabled():
        return None
    case_id = memory.case.id if memory is not None and memory.case is not None else None
    key = leads.chat_case_key(_conversation_id(), case_id)
    info = leads.case_summary_from_card(card, profile.fields if profile is not None else None)
    info["conversation_id"] = _conversation_id()
    return leads.capture(user_id, "new_chat", key, info, record=not card.get("scenario"))


def _start_places(prep: Prepared):
    """For a customer profile with a city: start looking up the lenders' branches (map and place cards)."""
    if not (prep.profile and prep.profile.city):
        return None
    from app.services import places
    lenders = prep.bankers.lenders if prep.bankers else []
    if not lenders:
        return None
    return _PLACES_POOL.submit(places.find, lenders, prep.profile.city)


def _finish_places(future) -> Optional[dict]:
    """The branches of the app's chosen lenders; None if the lookup failed or is too slow."""
    try:
        return future.result(timeout=PLACES_WAIT_S)
    except Exception:
        log.warning("Branch lookup unavailable", exc_info=True)
        return None


def _record_direct(mode, question, what, answer, seconds, user_id, origin, extra: Optional[dict] = None):
    from app.services import rag_debug
    data = {**_direct_trace(mode, question, what, answer, seconds), **(extra or {})}
    return rag_debug.record(data, user_id, origin), data


def stream(mode: str, question: str, case: Optional[dict] = None, result: Optional[dict] = None,
           loan_type: Optional[str] = None, history: Optional[List[dict]] = None, attachments=(), partial: str = "",
           user_id: Optional[int] = None) -> Iterator[Tuple[str, object]]:
    """Streaming answer for the chat UI. Yields (event, payload): ('status', {'stage', 'text'}) as each step
    starts, ('token', text) as the model writes, then ('sources', [...]) and, when a figure in the answer could
    not be matched to the sources, ('verification', {'unsupported': [...]}).
    Small talk ("hi", "thanks") is answered directly, without searching the knowledge base."""
    chat_settings.refresh()                          # Admin > New Chat values over .env (at most once per 5 s)
    pending = None if partial else _checklist_pending(question, case)
    if pending:                                      # "what is still pending?": the case's checklist, no model call
        _record_direct(mode, question, "checklist", pending, 0.0, user_id, "chat")
        yield "token", localise.localise(pending, multilingual.current(user_id, _conversation_id()))
        yield "sources", []
        return
    what = None if partial else smalltalk.kind(question, attachments)
    if what:
        parts, t0 = [], time.perf_counter()
        try:
            for piece in smalltalk.reply_stream(question, history, what):
                parts.append(piece)
                yield "token", piece
        finally:
            _record_direct(mode, question, what, "".join(parts), time.perf_counter() - t0, user_id, "chat")
        yield "sources", []
        return
    llm = _llm()
    # the answer's language: the message's own, or (MULTILINGUAL=on) the conversation's for a reply like "25 lakh"
    turn = multilingual.for_answer(question, user_id, _conversation_id())
    lang, asked = turn.language, question
    # the app's own replies (no model) in the answer's language, when MULTILINGUAL is on (app/rag/localise.py)
    local = (lambda t: localise.localise(t, lang)) if turn.notes.get("on") else (lambda t: t)
    if not partial and turn.translate:            # routes and search read English; the answer stays in lang
        yield "status", {"stage": "search", "text": "Reading your question"}
        question = language.to_english(question)
        turn.notes["english"] = question          # the English worked from (answer log)
    er = evidence_router.classify(question, history) if not partial and not attachments and mode == "kb" else None
    if er is not None and er.followup:              # "child plan" after an SBI Life question: about SBI Life
        question = er.question
    if er is not None and er.kind == evidence_router.AMBIGUOUS:      # "SBI Life insurance policy": which plan, what?
        text, info = _clarify(mode, question, er, user_id, "chat")
        yield "token", local(text)
        yield "sources", []
        yield "state", info
        return
    if er is not None and er.kind == evidence_router.INSURANCE and websearch.available():
        yield from _stream_web(mode, question, history, user_id, llm, lang, route=er)
        return
    if not partial and websearch.available() and websearch.is_web_question(question, attachments):
        yield from _stream_web(mode, question, history, user_id, llm, lang)
        return
    # the chat's loan case: which one this message is about, and the details it gives (app/rag/case_memory.py)
    memory = _case_memory(mode, question, attachments, partial, user_id, case)
    if memory is not None and turn.translate:        # read from a translation: figures must be in the partner's words
        memory.original = asked
    if memory is not None and memory.relation == "clarify":
        text, info = _case_direct(mode, question, memory, memory.direct, states.CLARIFICATION_REQUIRED,
                                  [states.action(o, o) for o in memory.options], user_id)
        yield "token", local(text)
        yield "sources", []
        yield "state", info
        return
    if memory is not None and memory.relation == "undo":            # "Undo the last case update"
        memory.commit()
        _tag_case(memory)
        text, info = _case_direct(mode, question, memory, memory.undo_reply(), states.MORE_INFORMATION_REQUIRED,
                                  [], user_id)
        if memory.case is not None and memory.case.id:
            yield "case", memory.event()
        yield "token", local(text)
        yield "sources", []
        yield "state", info
        return
    # Before anything is stored: the case as it will be with this message's details, and only this case's turns
    calc_q = memory.calc_question(question) if memory is not None and memory.applies else question
    calc_history = memory.history_for_case(history) if memory is not None else history
    wants_calc = _typed_calc(mode, calc_q, calc_history, attachments, partial)
    prof, route = None, None
    profile_msg = not wants_calc and _is_profile(mode, question, attachments, partial)
    if profile_msg:
        yield "status", {"stage": "search", "text": "Reading the customer profile"}
        prof = _read_profile(question)
        if prof is not None and memory is not None:
            memory.absorb(prof.fields, new_customer=True)
    if (memory is not None and not wants_calc and prof is None and memory.facts_only
            and followup.active(history) is None):         # after a bankers answer the router updates the customer
        # a statement of details ("Customer monthly income is 2 lakh."): noted now, nothing searched; a wrong
        # reading is one tap to take back (Undo)
        memory.commit()
        _tag_case(memory)
        acts = [a for a in [memory.undo_action()] if a] + [
            states.action("Calculate eligibility", "Calculate eligibility"),
            states.action("Suitable lenders", "Which lenders suit this case?")]
        text, info = _case_direct(mode, question, memory, memory.noted_reply(), states.MORE_INFORMATION_REQUIRED,
                                  acts, user_id)
        if memory.event():
            yield "case", memory.event()
        yield "token", local(text)
        yield "sources", []
        yield "state", info
        return
    typed = None
    if wants_calc:
        yield "status", {"stage": "search", "text": "Working out the calculation"}
        typed = typed_calc.run(calc_q, calc_history, asked)
        if typed is None and _is_profile(mode, question, attachments, partial):     # nothing to compute after all
            profile_msg = True
            yield "status", {"stage": "search", "text": "Reading the customer profile"}
            prof = _read_profile(question)
            if prof is not None and memory is not None:
                memory.absorb(prof.fields, new_customer=True)
    if profile_msg:
        pass
    elif typed is None and mode == "kb" and not partial and not attachments:
        if history:
            yield "status", {"stage": "search", "text": "Reading the conversation"}
        route, history = _route(mode, question, history, attachments, partial, user_id)
        prof = route.profile if route else None
        question = route.question if route is not None and route.question else question
        if memory is not None and route is not None:          # the router's reading, before anything is stored
            memory.router_details(route.details)   # details the patterns missed, checked against the words
            if route.relation == "what_if":
                memory.suppose()                   # a scenario: nothing stored, however it was worded
            elif route.relation in ("update_profile", "loan_type_change") and prof is not None:
                memory.absorb(prof.fields)         # the customer's details, as the router's profile has them
            elif route.relation == "new" and memory.detachable():
                memory.detach("the follow-up router read it as a new, independent question")
    if memory is not None:
        memory.commit()
        _tag_case(memory)
        if memory.event():
            yield "case", memory.event()
        if memory.applies:
            history = memory.history_for_case(history)
        if (memory.from_router and memory.facts_only and prof is None and typed is None
                and not (route is not None and route.direct)):
            # a statement of details only the router could read ("customer earns about three lakh a month")
            acts = [a for a in [memory.undo_action()] if a] + [
                states.action("Calculate eligibility", "Calculate eligibility"),
                states.action("Suitable lenders", "Which lenders suit this case?")]
            text, info = _case_direct(mode, question, memory, memory.noted_reply(), states.MORE_INFORMATION_REQUIRED,
                                      acts, user_id)
            yield "token", local(text)
            yield "sources", []
            yield "state", info
            return
    if route is not None and route.direct:
        text, info, _ = _direct_route(mode, question, route, user_id, "chat")
        yield "token", local(text)
        yield "sources", []
        yield "state", info
        return
    if prof:
        where = " ".join(x for x in [prof.city, prof.loan_type.lower()] if x)
        yield "status", {"stage": "search", "text": f"Searching knowledge base for {where} bankers" if where
                         else "Searching knowledge base for bankers"}
    else:
        yield "status", ({"stage": "search", "text": "Looking at your upload"} if about_upload(question, attachments)
                         else {"stage": "search", "text": "Searching knowledge base"})
    if prof:
        llm = get_llm("rag", max_tokens=profiles.MAX_TOKENS) or llm
    prep = Prepared(mode, question, case, result, loan_type, history, attachments, partial, profile=prof,
                    lang=lang, asked=asked, typed=typed, memory=memory, ml_on=bool(turn.notes.get("on")))
    prep.route, prep.route_obj = (route.trace() if route else None), route
    yield "status", _status_after_search(prep)
    official, web_note = _official_target(prep, llm), ""
    if official is not None:
        status = yield from _stream_official(prep, official, llm, user_id, lang)
        if status is None:
            return
        web_note = official_answer.note(official, status)
    if prep.not_found or prep.direct:
        text = _with_note(prep.direct or language.not_found(prep.language, NOTHING_FOUND), web_note)
        post = prep.finish(text)
        prep.state_info = states.decide(prep, post, None)
        _record(prep, text, post, None, {}, user_id, "chat")
        _remember(prep, user_id)
        yield "token", local(text)
        yield "sources", post["sources"]
        yield "state", _with_undo(prep.state_info, memory)
        if prep.next_action:
            yield "next_action", _card(prep.next_action, lang, turn)
        return
    codes = None
    if prep.card and prep.card.get("general"):    # a General User's case: a lead for the 9paisa team (LEADS_CRM)
        lead = _lead_for(prep.card, prep.profile, memory, user_id)
        if lead:
            prep.card = {**prep.card, "lead": lead}
    if prep.card:                                 # PARTNER_CARD: the app's result before the model writes
        yield "decision", prep.card
        if prep.card.get("codes") and prep.card.get("lenders"):         # its UM codes, looked up meanwhile
            codes = _PLACES_POOL.submit(decision_card.with_codes, prep.card)
    places = _start_places(prep)                  # looked up while the answer is written
    yield "status", {"stage": "write", "text": "Preparing answer"}
    parts, done, t0 = [], False, time.perf_counter()
    answer, post, correction, live, conf = partial or "", None, None, None, None
    try:
        with purpose("answer", prep.breakdown()):
            for attempt in range(3):          # over the provider's token limit: shorter passages (nothing written yet)
                try:
                    for chunk in llm.stream(prep.messages):
                        if chunk.content:
                            parts.append(chunk.content)
                            yield "token", chunk.content
                    break
                except Exception as e:
                    if parts or attempt == 2 or not prep.shrink(e):
                        raise
        answer = (partial or "") + "".join(parts)
        if not answer.strip():                 # e.g. a reasoning model spent its whole output allowance thinking
            raise states.EmptyAnswer("The model returned no text.")
        done = True
        post = prep.finish(answer)
        if not partial and prep.problems(post):          # failed the source check: one rewrite
            yield "status", {"stage": "check", "text": "Double-checking figures against the sources"}
            answer, post, correction = _correct(llm, prep, answer, post)
            if correction["accepted"]:
                yield "replace", answer
        if not partial and live_check.enabled():          # every claim against the passages
            yield "status", {"stage": "check", "text": "Checking every fact against the documents"}
            checked, post, live, conf = _live_check(llm, prep, answer, post)
            if checked != answer:
                answer = checked
                yield "replace", answer
        kept = prep.anchored(answer, post)
        if kept != answer:
            answer, post = kept, prep.finish(kept)
            yield "replace", answer
    finally:
        if post is None:
            answer = (partial or "") + "".join(parts)
            post = prep.finish(answer)
        prep.state_info = states.decide(prep, post, conf)
        _record(prep, answer, post, _generation(llm, stopped=not done, correction=correction, live=live),
                {"generate_s": round(time.perf_counter() - t0, 3)}, user_id, "chat")
        if done:
            _remember(prep, user_id)
    yield "sources", post["sources"]
    if conf:
        yield "confidence", conf
    yield "state", _with_undo(prep.state_info, memory)
    if prep.next_action:
        yield "next_action", _card(prep.next_action, lang, turn)
    if places is not None:
        found = _finish_places(places)
        if found:
            yield "places", found
    if codes is not None:
        card = _finish_places(codes)              # same wait limit; None = the card stays without codes
        if card:
            yield "decision", card
    if post["unsupported_figures"] or post["contact_mismatches"]:
        yield "verification", {"unsupported": post["unsupported_figures"] + post["contact_mismatches"],
                               **({"contact_mismatches": post["contact_mismatches"]} if post["contact_mismatches"] else {})}


def run(mode: str, question: str, case: Optional[dict] = None, result: Optional[dict] = None,
        loan_type: Optional[str] = None, history: Optional[List[dict]] = None, attachments=(),
        user_id: Optional[int] = None, origin: str = "api", require_llm: bool = True) -> dict:
    """Non-streaming answer (API, admin test bench, golden tests). Without an LLM (require_llm=False) the
    retrieval still runs and is evaluated; the answer is then empty and marked llm_skipped."""
    chat_settings.refresh()
    what = smalltalk.kind(question, attachments)
    if what:
        t0 = time.perf_counter()
        answer = "".join(smalltalk.reply_stream(question, history, what)).strip()
        tid, data = _record_direct(mode, question, what, answer, time.perf_counter() - t0, user_id, origin)
        return {"answer": answer, "sources": [], "unsupported_figures": [], "not_found": False, "llm_skipped": False,
                "trace_id": tid, "trace": data}
    llm = _llm(required=require_llm)
    turn = multilingual.for_answer(question, user_id, _conversation_id())
    lang, asked = turn.language, question
    if llm is not None and turn.translate:
        question = language.to_english(question)
        turn.notes["english"] = question          # the English worked from (answer log)
    er = evidence_router.classify(question, history) if not attachments and mode == "kb" else None
    if er is not None and er.followup:
        question = er.question
    if er is not None and er.kind == evidence_router.AMBIGUOUS:
        text, info = _clarify(mode, question, er, user_id, origin)
        return {"answer": text, "sources": [], "unsupported_figures": [], "not_found": False, "llm_skipped": False,
                "state": info, "trace_id": None, "trace": {"evidence_route": er.trace(), "state": info}}
    web_route = er if er is not None and er.kind == evidence_router.INSURANCE else None
    if llm is not None and websearch.available() and (web_route or websearch.is_web_question(question, attachments)):
        from app.services import rag_debug
        t0 = time.perf_counter()
        results, status = websearch.search_status(question, domains=web_route.domains if web_route else None,
                                                  institution=web_route.institution if web_route else None,
                                                  terms=web_route.terms if web_route else None)
        if status in (websearch.FAILED, websearch.RATE_LIMITED):
            raise websearch.SearchFailed(status)
        msgs = websearch.messages(question, results, history, lang=lang) if results else None
        if msgs:
            with purpose("answer_web"):
                answer = llm.invoke(msgs).content.strip()
        elif status == websearch.BLOCKED:
            answer = BLOCKED_REPLY
        else:
            answer = language.web_not_found(lang, websearch.NOT_FOUND)
        post = {**_web_post(answer, question, results), "web_status": status,
                "evidence_route": web_route.trace() if web_route else None}
        data = _web_trace(mode, question, results, msgs, answer, post, llm, {"total_s": round(time.perf_counter() - t0, 3)})
        return {"answer": answer, "sources": post["sources"], "unsupported_figures": post["unsupported"],
                "not_found": not results, "llm_skipped": False, "trace_id": rag_debug.record(data, user_id, origin), "trace": data}
    typed = typed_calc.run(question, history, asked) if llm is not None and _typed_calc(mode, question, history, attachments, "") else None
    prof, route = None, None
    if llm is not None and typed is None and _is_profile(mode, question, attachments, ""):
        prof = _read_profile(question)
    elif llm is not None and typed is None:
        route, history = _route(mode, question, history, attachments, "", user_id)
        prof = route.profile if route else None
        question = route.question if route is not None and route.question else question
        if route is not None and route.direct:
            text, info, tid = _direct_route(mode, question, route, user_id, origin)
            return {"answer": text, "sources": [], "unsupported_figures": [], "not_found": False, "llm_skipped": False,
                    "state": info, "trace_id": tid, "trace": {"route": route.trace(), "state": info}}
    if prof:
        llm = get_llm("rag", max_tokens=profiles.MAX_TOKENS) or llm
    prep = Prepared(mode, question, case, result, loan_type, history, attachments, "", use_llm=llm is not None, profile=prof,
                    lang=lang, asked=asked, typed=typed)
    prep.route, prep.route_obj = (route.trace() if route else None), route
    official = _official_target(prep, llm)
    results, status = official_answer.pages(official) if official is not None else ([], "")
    web_note = official_answer.note(official, status)
    if results:
        from app.services import rag_debug
        t0 = time.perf_counter()
        msgs = official_answer.messages(question, results, official.lender, lang)
        with purpose("answer_web"):
            answer = llm.invoke(msgs).content.strip()
        post = _web_post(answer, question, results)
        head, tail = prep.gap.with_website() if prep.gap else ("", "")
        data = _official_trace(prep, official, results, msgs, head + answer + tail, post, llm,
                               {"total_s": round(time.perf_counter() - t0, 3)})
        found = official_answer.found(answer)
        return {"answer": head + answer + tail, "sources": post["sources"] if found else [],
                "unsupported_figures": post["unsupported"], "not_found": not found and not prep.gap,
                "llm_skipped": False, "state": _official_state(prep, answer),
                "trace_id": rag_debug.record(data, user_id, origin), "trace": data}
    generation, t0 = None, time.perf_counter()
    if prep.direct:
        answer = _with_note(prep.direct, web_note)
    elif prep.not_found:
        answer = _with_note(language.not_found(prep.language, NOTHING_FOUND), web_note)
    elif llm is None:
        answer = ""
    else:
        with purpose("answer", prep.breakdown()):
            answer = _invoke_fitting(llm, prep)
        generation = _generation(llm)
    post = prep.finish(answer)
    correction, live, conf = None, None, None
    if llm is not None and not prep.not_found and not prep.direct and prep.problems(post):
        answer, post, correction = _correct(llm, prep, answer, post)
    if llm is not None and generation is not None and live_check.enabled():
        answer, post, live, conf = _live_check(llm, prep, answer, post)
    if generation is not None:
        kept = prep.anchored(answer, post)
        if kept != answer:
            answer, post = kept, prep.finish(kept)
        generation = _generation(llm, correction=correction, live=live)
    prep.state_info = states.decide(prep, post, conf)
    tid, data = _record(prep, answer, post, generation, {"generate_s": round(time.perf_counter() - t0, 3)}, user_id, origin)
    _remember(prep, user_id)
    return {"answer": answer, "sources": post["sources"], "unsupported_figures": post["unsupported_figures"],
            "contact_mismatches": post["contact_mismatches"], "not_found": post["not_found"], "llm_skipped": llm is None and not prep.not_found,
            "confidence": conf, "state": prep.state_info, "trace_id": tid, "trace": data}


def preview_prep(question: str, fields: Optional[dict] = None) -> Prepared:
    """The AI Playground: what the app would prepare for a made-up customer, without a model. Nothing is stored."""
    if not fields:
        return Prepared("kb", question, {}, {}, None, [], [], "", use_llm=False)
    prof = profiles.Profile(question=question, fields=dict(fields))
    prof.calc = profiles.compute(prof.fields)
    return Prepared("kb", question, {}, {}, None, [], [], "", use_llm=False, profile=prof)


def preview_answer(prep: Prepared) -> dict:
    """The AI Playground: the model's answer with every check a partner's answer gets. Unlike run(), nothing is stored."""
    llm = _llm()
    with purpose("answer", prep.breakdown()):
        answer = _invoke_fitting(llm, prep)
    post, conf = prep.finish(answer), None
    issues = [i.text for i in post.get("lender_issues", [])]
    if prep.problems(post):
        answer, post, _ = _correct(llm, prep, answer, post)
    if live_check.enabled():
        answer, post, _, conf = _live_check(llm, prep, answer, post)
    kept = prep.anchored(answer, post)
    if kept != answer:
        answer, post = kept, prep.finish(kept)
    return {"answer": answer, "lender_issues": issues,
            "verification": states.decide(prep, post, conf).get("verification")}


def answer(question: str, case: dict, result: dict, history: List[dict]) -> str:
    """Follow-up question about a recommendation (POST /api/chat)."""
    return run("ask", question, case, result, history=history)["answer"]


def ask_kb(question: str, loan_type: Optional[str] = None, history: Optional[List[dict]] = None) -> dict:
    """Standalone knowledge-base question (POST /api/kb/ask)."""
    r = run("kb", question, loan_type=loan_type, history=history)
    return {"answer": r["answer"], "sources": r["sources"], "unsupported_figures": r["unsupported_figures"]}
