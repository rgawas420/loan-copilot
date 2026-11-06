"""Source labels decided by the app (Internal / Official / Public / Estimated), web searches kept to official
sites first, what non-admins see of the sources, and answers in the partner's language (Marathi, Hindi)."""
import app.rag.calc_question as cq
import app.rag.chat as chat
import app.rag.retrieval as retrieval
import app.rag.websearch as ws
from app.rag import language, sources
from app.services import source_policy

USER, ADMIN = {"role": "user"}, {"role": "admin"}


def test_web_labels():
    assert sources.web_label("https://www.rbi.org.in/Scripts/NotificationUser.aspx") == "Official"
    assert sources.web_label("https://www.hdfcbank.com/personal/borrow/home-loan") == "Official"
    assert sources.web_label("https://loans.hdfcbank.com/x") == "Official"            # subdomain
    assert sources.web_label("https://pib.gov.in/x") == "Official"
    assert sources.web_label("https://hdfcbank.com.offers.example.com/") == "Public"   # look-alike
    assert sources.web_label("https://fakehdfcbank.com/") == "Public"
    assert sources.web_label("https://www.bankbazaar.com/hdfc") == "Public"


def test_extra_official_domains_from_the_environment(monkeypatch):
    monkeypatch.setenv("OFFICIAL_DOMAINS_EXTRA", "Some NBFC=somenbfc.in")
    assert sources.web_label("https://somenbfc.in/") == "Official"
    assert sources.official_domains_for("Some NBFC website", ["Some NBFC"]) == ["somenbfc.in"]


def test_which_sites_a_search_is_limited_to():
    assert "rbi.org.in" in sources.official_domains_for("current RBI repo rate", [])
    assert sources.official_domains_for("HDFC customer care", ["HDFC Bank"])[0] == "hdfcbank.com"
    assert sources.official_domains_for("Unknown Bank website", ["Unknown Bank"]) == []
    assert sources.official_domains_for("SBI share price", []) == []


def _fake_tavily(monkeypatch, official_hits):
    calls = []

    def fake(query, k, deep, domains=None, question="", institution=None, fresh=False):
        calls.append(domains)
        if domains:
            hits = [{"title": "HDFC", "url": "https://www.hdfcbank.com/contact", "content": "1800", "query": query,
                     "label": "Official"}] if official_hits else []
            return hits, ("ok" if hits else "no_results")
        return [{"title": "Agg", "url": "https://www.bankbazaar.com/hdfc", "content": "x", "query": query, "label": "Public"},
                {"title": "HDFC", "url": "https://www.hdfcbank.com/x", "content": "y", "query": query, "label": "Official"}], "ok"
    monkeypatch.setattr(ws, "_tavily", fake)
    return calls


def test_search_uses_the_lenders_site_first(monkeypatch):
    calls = _fake_tavily(monkeypatch, official_hits=True)
    r = ws.search("HDFC customer care number")
    assert calls == [sources.LENDER_DOMAINS["HDFC Bank"]] and r[0]["label"] == "Official"


def test_search_falls_back_to_the_web_and_puts_official_first(monkeypatch):
    calls = _fake_tavily(monkeypatch, official_hits=False)
    r = ws.search("HDFC customer care number")
    assert calls[-1] is None and [x["label"] for x in r] == ["Official", "Public"]
    assert "[W1] (Official)" in ws.context(r) and ws.refs(r)[1]["label"] == "Public"


def test_only_admins_get_sources_except_public_web_pages():
    srcs = [{"ref": "S1", "label": "Internal", "source": "02 - Payouts/Slab Book.xlsx", "excerpt": "secret rows"},
            {"ref": "W1", "web": True, "label": "Official", "url": "https://x.com"},
            {"ref": "W2", "web": True, "url": "file:///etc/passwd"},
            {"ref": "A1", "attachment": True, "source": "mine.png"},
            {"ref": "D1", "file": "statement.pdf", "excerpt": "closing balance"},
            {"app": True, "label": "Estimated", "title": "Calculated by the app"}]
    assert [s["ref"] for s in source_policy.sources_for(USER, srcs)] == ["W1"]
    assert source_policy.sources_for(ADMIN, srcs) == srcs
    assert source_policy.sources_for(USER, None) is None and source_policy.sources_for(USER, []) == []
    assert source_policy.sources_for(None, srcs[:1]) == [] and source_policy.sources_for({"role": "member"}, srcs[:1]) == []


def test_citation_markers_are_hidden_from_non_admins_only():
    text = "ABB is ₹3,96,648 [D1]. Code 6159 [S1, S2]; see [Source: W1] and 【A1】. Table [Note] stays."
    assert source_policy.text_for(USER, text) == "ABB is ₹3,96,648. Code 6159; see [Source: W1] and. Table [Note] stays."
    assert source_policy.text_for(ADMIN, text) == text


def _prep(monkeypatch, question, calc=None):
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: calc)
    return chat.Prepared("kb", question, {}, {}, None, [], [], "", use_llm=False)


def test_calculations_get_an_estimated_source_card(monkeypatch):
    i = cq.CalcInputs(calculator="current_ratio", current_assets="50 lakh", current_liabilities="40 lakh")
    prep = _prep(monkeypatch, "current ratio for CA 50 lakh and CL 40 lakh", cq.Calculation("current_ratio", i, cq.run(i)))
    app = [s for s in prep.finish("The current ratio is 1.25.")["sources"] if s.get("app")]
    assert app and app[0]["label"] == "Estimated" and "1.25" in app[0]["excerpt"]


def test_language_detection():
    assert language.detect("एचडीएफसी होम लोनचा ROI किती आहे?") == "mr"
    assert language.detect("HDFC home loan cha ROI kiti aahe?") == "mr-latn"
    assert language.detect("mala HDFC che RM pahije") == "mr-latn"
    assert language.detect("HDFC का होम लोन ROI क्या है?") == "hi"
    assert language.detect("ICICI payout, answer in Marathi") == "mr"
    assert language.detect("bajaj ka hl payout kitna hai") == "hi-latn"
    assert language.detect("customer ka loan ho sakta hai kya nahi") == "hi-latn"
    for q in ["HDFC home loan ROI in Pune", "PAN card copy needed for SBI?", "list RM la Pune", "minimum CIBIL for SBI"]:
        assert language.detect(q) is None, q


def test_marathi_question_gets_the_language_rule_and_english_does_not(monkeypatch):
    mr = _prep(monkeypatch, "HDFC home loan cha ROI kiti aahe?")
    assert mr.language == "mr-latn" and "Marathi written in English letters" in mr.messages[0].content + mr.messages[1].content
    en = _prep(monkeypatch, "HDFC home loan ROI")
    assert en.language is None and "Language:" not in en.messages[0].content + en.messages[1].content


def test_translated_rewrites_may_name_banks_in_english():
    q = "एचडीएफसी होम लोनचा ROI किती आहे?"
    assert retrieval._rewrite_ok(q, "", "HDFC Bank home loan ROI") is not None       # an English rewrite: rejected
    assert retrieval._rewrite_ok(q, "", "HDFC Bank home loan ROI", translated=True) is None
    assert language.needs_translation(language.detect(q)) and language.needs_translation("mr-latn")
    assert not language.needs_translation(None)


def test_web_answers_follow_the_language():
    msgs = ws.messages("HDFC customer care number kay aahe sanga", [])
    assert "Marathi written in English letters" in msgs[0].content
    assert "Language:" not in ws.messages("HDFC customer care number", [])[0].content


# ------------------------------------------------------------------ Devanagari questions use every route
class _FakeLLM:
    def __init__(self, text="उत्तर"):
        self.text, self.prompts = text, []

    def stream(self, prompt):
        self.prompts.append("\n".join(m.content for m in prompt))
        yield type("Chunk", (), {"content": self.text})()


def _stream(monkeypatch, question, english, docs=(), calc=None):
    from app.rag import grounding
    seen = []
    monkeypatch.setattr(language, "_translate", lambda q: seen.append(q) or english)
    monkeypatch.setattr(retrieval, "vector_hits", lambda q, k, lt, banks=None: [(d, 0.8) for d in docs])
    monkeypatch.setattr(retrieval, "keyword_hits", lambda q, k, exact: [])
    monkeypatch.setattr(retrieval, "bank_keyword_hits", lambda q, k, banks: [])     # other tests leave pages in the index
    monkeypatch.setattr(retrieval, "raw_hits", lambda q, k: [])
    monkeypatch.setattr(cq, "compute", lambda q, use_llm=True: calc(q) if calc else None)
    llm = _FakeLLM()
    monkeypatch.setattr(chat, "_llm", lambda required=True: llm)
    monkeypatch.setattr(chat, "get_llm", lambda kind="fast", max_tokens=None: llm)
    events = list(chat.stream("kb", question))
    return events, llm, seen


def test_a_devanagari_calculation_question_reaches_the_calculator(monkeypatch):
    asked = []

    def calc(q):
        asked.append(q)
        i = cq.CalcInputs(calculator="current_ratio", current_assets="50 lakh", current_liabilities="40 lakh")
        return cq.Calculation("current_ratio", i, cq.run(i))
    q = "चालू मालमत्ता 50 लाख आणि चालू देणी 40 लाख असेल तर करंट रेशो किती?"
    events, llm, seen = _stream(monkeypatch, q, "What is the current ratio for current assets 50 lakh and current "
                                                "liabilities 40 lakh?", calc=calc)
    assert seen == [q] and asked and asked[0].startswith("What is the current ratio")       # routed on English
    prompt = llm.prompts[0]
    assert "CALCULATION TABLE" in prompt and "Write the whole answer in clear, simple Marathi" in prompt
    assert ("status", {"stage": "search", "text": "Reading your question"}) in events


def test_the_apps_not_found_reply_is_in_the_partners_language(monkeypatch):
    q = "एचडीएफसी होम लोनचा ROI किती आहे?"
    events, llm, _ = _stream(monkeypatch, q, "What is the HDFC home loan ROI?")
    text = "".join(p for e, p in events if e == "token")
    assert text == language.NOT_FOUND["mr"] and not llm.prompts                        # the app's reply, no model
    from app.rag import grounding
    assert grounding.is_not_found(text) and grounding.is_not_found(language.NOT_FOUND["hi"])


def test_mixed_marathi_and_hinglish_are_routed_in_english_and_answered_in_their_own_style(monkeypatch):
    """The English words of a mixed question do not route or rank it (the reranker is an English model), so it is
    translated like a Devanagari one; the answer stays in the partner's style."""
    from langchain_core.documents import Document
    doc = Document(page_content="Source: x.xlsx\nHDFC Bank home loan ROI 8.5%", metadata={"corpus": "urban_money",
                                                                                         "source": "x.xlsx"}, id="d1")
    q = "HDFC home loan cha ROI kiti aahe?"
    events, llm, seen = _stream(monkeypatch, q, "What is the HDFC home loan ROI?", docs=[doc])
    assert seen == [q] and "Marathi written in English letters" in llm.prompts[0]
    q = "HDFC home loan ka ROI kitna hai, batao"
    events, llm, seen = _stream(monkeypatch, q, "What is the HDFC home loan ROI?", docs=[doc])
    assert seen == [q] and "Hindi in English letters" in llm.prompts[0]


def test_a_hinglish_case_question_reaches_the_customer_path():
    q = ("Mere pass ek customer hai uski salary net 50k hai , icici bank alredy 4 lakh ka personal loan chal raha hai, "
         "customer ka requirement hai 5 lakh extra ye loan ho sakata hai kya nahi")
    from app.rag import profile
    assert language.detect(q) == "hi-latn" and language.needs_translation("hi-latn")
    assert not profile.detect(q)                                   # in Hinglish it is not recognised: hence translated
    assert profile.detect("I have a customer with a net salary of 50k who already has a 4 lakh personal loan running "
                          "with ICICI Bank. The customer needs 5 lakh more. Is this loan possible?")


def test_translation_failures_keep_the_question(monkeypatch):
    language._translate.cache_clear()
    monkeypatch.setattr("app.rag.llm.get_llm", lambda kind="fast", max_tokens=None: None)
    assert language.to_english("एचडीएफसी होम लोनचा ROI किती आहे?") == "एचडीएफसी होम लोनचा ROI किती आहे?"
    language._translate.cache_clear()


def test_web_answers_take_the_language_of_a_translated_question():
    msgs = ws.messages("HDFC customer care number", [], lang="mr")
    assert "Write the whole answer in clear, simple Marathi" in msgs[0].content
    assert language.web_not_found("hi", ws.NOT_FOUND) != ws.NOT_FOUND and language.web_not_found(None, "x") == "x"


def test_look_alike_sites_are_recognised_and_group_sites_are_not():
    assert sources.lookalike("https://hdfcbnk.com") == "hdfcbank.com"                    # one typo away
    assert sources.lookalike("https://hdfcbank-loans.in/apply") == "hdfcbank.com"        # brand + hyphen
    assert sources.lookalike("https://sbihomeloan24.com") == "sbi.co.in"                 # brand + digits
    assert sources.lookalike("https://www.icicibank.com.offers.example") == "icicibank.com"
    for fine in ("https://www.hdfcbank.com", "https://netbanking.hdfcbank.com", "https://www.kotaksecurities.com",
                 "https://sbicard.com", "https://taxis-24.com", "https://clinic-24.com"):
        assert sources.lookalike(fine) is None, fine
    assert sources.kind("https://www.paisabazaar.com/x") == "aggregator"
    assert sources.kind("https://economictimes.indiatimes.com/x") == "news"
    assert sources.kind("https://www.rbi.org.in/x") == "official"


def test_added_lenders_with_everyday_names_do_not_make_ordinary_sites_look_alikes(monkeypatch):
    added = {"Capital SFB": ["capital.bank.in"], "Unity SFB": ["unity.bank.in"], "MAS": ["mas.co.in"],
             "Indian Bank": ["indianbank.bank.in"], "Ujjivan": ["ujjivansfb.bank.in"]}
    monkeypatch.setattr(sources, "_admin_sites", (added, set()))
    for fine in ("https://capital-market.com", "https://home-capital24.com", "https://unity-finance.com",
                 "https://mas-consulting.in", "https://southindianbank.bank.in"):
        assert sources.lookalike(fine) is None, fine
    assert sources.lookalike("https://ujjivansfb-loans.in") == "ujjivansfb.bank.in"      # a distinctive added brand
    assert sources.lookalike("https://sbi-loans.in") == "sbi.co.in"                      # a built-in lender's code
    assert sources.lookalike("https://myhdfc.bank.in.offers.example") == "hdfc.bank.in"  # not really under .bank.in
    assert sources.lookalike("https://indianbank.bank.in.example.com") == "indianbank.bank.in"


def test_page_dates_freshness_and_tiers_reach_the_model(monkeypatch):
    assert ws.page_date("Rates. Last updated: 12 Aug 2026. From 8.5%") == "2026-08-12"
    assert ws.page_date("w.e.f. 01/10/2026 the MCLR is") == "2026-10-01"
    assert ws.page_date("no date 8.5%") == "" and ws.page_date("", "2025-01-05T10:00:00Z") == "2025-01-05"
    results = [{"title": "Agg", "url": "https://www.bankbazaar.com/x", "content": "HDFC home loan from 8.5%",
                "label": "Public", "kind": "aggregator", "page_date": "2024-03-01", "extraction": "page"}]
    ctx = ws.context(results)
    assert "[W1] (Public, comparison site, page dated 2024-03-01 (over a year old))" in ctx
    assert ws.refs(results)[0]["publication_date"] == "2024-03-01"
    assert ws.single_source("Rates start at 8.5% [W1].", results) == ["8.5%"]          # one public site only
    two = results + [{"title": "News", "url": "https://www.livemint.com/x", "content": "8.5%", "label": "Public"}]
    assert ws.single_source("Rates start at 8.5% [W1][W2].", two) == []
    calls = []
    monkeypatch.setattr(ws, "_tavily", lambda q, k, deep, domains=None, question="", institution=None, fresh=False:
                        (calls.append(fresh) or [], "no_results"))
    ws.search_status("current RBI repo rate")
    ws.search_status("HDFC Bank head office address")
    assert calls[0] is True and calls[-1] is False


def test_the_same_search_within_a_day_is_served_from_the_cache(monkeypatch):
    calls = []

    def search(query, k, deep, domains=None, question="", institution=None, fresh=False):
        calls.append(query)
        return ([{"title": "HDFC", "url": "https://www.hdfcbank.com/contact", "content": "1800 202 6161",
                  "label": "Official"}], "ok") if len(calls) == 1 else ([], "provider_failure")
    monkeypatch.setattr(ws, "_tavily_search", search)
    first = ws._tavily("HDFC Bank customer care India", 6, True, ["hdfcbank.com"], "HDFC customer care number")
    again = ws._tavily("HDFC Bank customer care India", 6, True, ["hdfcbank.com"], "HDFC customer care number")
    assert first == again and first[1] == "ok" and len(calls) == 1
    again[0][0]["content"] = "changed by a caller"                       # callers get copies
    assert ws._tavily("HDFC Bank customer care India", 6, True, ["hdfcbank.com"], "HDFC customer care number")[0][0][
        "content"] == "1800 202 6161"
    assert ws._tavily("other query", 6, True)[1] == "provider_failure"
    assert ws._tavily("other query", 6, True)[1] == "provider_failure" and len(calls) == 3   # failures are not kept
