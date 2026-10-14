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

    def fake(query, k, deep, domains=None):
        calls.append(domains)
        if domains:
            return [{"title": "HDFC", "url": "https://www.hdfcbank.com/contact", "content": "1800", "query": query,
                     "label": "Official"}] if official_hits else []
        return [{"title": "Agg", "url": "https://www.bankbazaar.com/hdfc", "content": "x", "query": query, "label": "Public"},
                {"title": "HDFC", "url": "https://www.hdfcbank.com/x", "content": "y", "query": query, "label": "Official"}]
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


def test_non_admins_see_that_the_knowledge_base_was_used_but_not_its_files():
    srcs = [{"ref": "S1", "label": "Internal", "source": "02 - Payouts/Slab Book.xlsx", "excerpt": "secret rows"},
            {"ref": "W1", "web": True, "label": "Public", "url": "https://x.com"},
            {"app": True, "label": "Estimated", "title": "Calculated by the app"}]
    seen = source_policy.sources_for(USER, srcs)
    assert seen[0] == source_policy.INTERNAL_BASIS and "Slab Book" not in str(seen) and "secret" not in str(seen)
    assert [s["label"] for s in seen] == ["Internal", "Public", "Estimated"]
    assert source_policy.sources_for(ADMIN, srcs) == srcs
    uncited = [{"ref": "S1", "label": "Internal", "uncited": True}]
    assert source_policy.sources_for(USER, uncited) == []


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
    assert language.needs_translation(language.detect(q)) and not language.needs_translation("mr-latn")


def test_web_answers_follow_the_language():
    msgs = ws.messages("HDFC customer care number kay aahe sanga", [])
    assert "Marathi written in English letters" in msgs[0].content
    assert "Language:" not in ws.messages("HDFC customer care number", [])[0].content
