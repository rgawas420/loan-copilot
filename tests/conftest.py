"""Test isolation: no API keys, no network, no model downloads, temp database, uploads and policy folder.
Environment variables override .env, and must be set before app settings are first read."""
import os
import shutil
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="umtest-"))
# TEST_POSTGRES_URL=postgresql://... runs the tests on that Postgres database instead of SQLite: the main database
# (DATABASE_URL) and Document Chat. It is emptied at the start of the run (like the fresh audit.db file) and Document
# Chat's tables before each test: use a database kept for tests only.
_TEST_PG = os.environ.get("TEST_POSTGRES_URL", "").strip()
if _TEST_PG:
    import psycopg
    with psycopg.connect(_TEST_PG, autocommit=True) as _pg:
        _pg.execute("DROP SCHEMA public CASCADE")
        _pg.execute("CREATE SCHEMA public")
_fixtures = Path(__file__).resolve().parent / "fixtures"     # fictitious sample lenders, test-only
shutil.copytree(_fixtures / "policies", _tmp / "policies")
(_tmp / "uploads").mkdir()
(_tmp / "urban_money").mkdir()
os.environ.update({
    "URBAN_MONEY_DIR": str(_tmp / "urban_money"), "KB_INDEX_DB": str(_tmp / "kb_index.db"),
    "KB_CACHE_DIR": str(_tmp / "kb_cache"), "OCR_ENABLED": "false", "OCR_REVIEW": "false", "OCR_SECOND_READER": "off",
    "RAW_INDEX_DB": str(_tmp / "raw_index.db"),
    "DRIVE_SYNC_ENABLED": "false",
    "SARVAM_API_KEY": "", "VOICE_ASSISTANT": "off", "VOICE_ASSISTANT_ONLY": "", "VOICE_GROQ_API_KEY": "",
    "GROQ_API_KEY": "", "TAVILY_API_KEY": "", "PINECONE_API_KEY": "", "OPENAI_API_KEY": "", "GOOGLE_CLIENT_ID": "", "EVAL_JUDGE_PROVIDER": "groq",
    "LLM_PROVIDER": "groq", "LLM_FALLBACK_PROVIDER": "openai","OPENAI_MODEL_SMART": "gpt-5-mini", "RAG_MODEL": "", "LIVE_CHECK": "false",
    "APP_ENV": "test",
    "ADMIN_API_KEY": "test-admin-key", "WARMUP": "false", "RATE_LIMIT_PER_MIN": "1000", "AUTH_RATE_LIMIT_PER_MIN": "1000",
    "AUDIT_DB": str(_tmp / "audit.db"), "POLICY_DIR": str(_tmp / "policies"), "KB_DIR": str(_fixtures / "sample_kb"),
    "UPLOAD_DIR": str(_tmp / "uploads"), "ATTACHMENT_DIR": str(_tmp / "attachments"),
    "SUPPORT_DIR": str(_tmp / "support"), "CASE_DOCUMENTS_DIR": str(_tmp / "case_documents"),
    "QUESTION_TEMPLATES": "off",       # the templates' own tests switch it on; never the developer's .env value
    "PARTNER_APPROVAL": "off",         # the Channel Partner approval tests switch it on (tests/test_partner_approval.py)
    "OTP_AUTH": "off",                 # the OTP tests switch it on (tests/test_otp_auth.py)
    "LENDER_RULES": "off",             # its screening questions change every intake flow; the screening tests switch it on
    "NATURAL_ANSWERS": "off",          # it rewrites the answer rules; the natural-answer tests switch it on
    "SEO_CANONICAL_REDIRECT": "off",   # the test client's host is not PUBLIC_BASE_URL; tests/test_seo_admin.py switches it on
    "PARTNER_CARD": "off",             # it caps partner banker lists at five; tests/test_decision_card.py switches it on
    "CUSTOMER_CASE_ANSWERS": "off",    # General User answers; tests/test_general_user_case.py switches it on
    "TOOLS_PAGE": "off",               # tests/test_tools_calc.py checks the switch-off state, tools_on switches it on
    "RERANKER": "lexical", "RAG_EVAL_AUTORUN": "false",
    "PLAN_LIMITS_ENABLED": "true",     # the plan tests need the limits, whatever the .env switch says
    "BILLING_ENABLED": "true",
    # payments: always the mock provider, never the developer's Razorpay keys (no network, no real checkout)
    "PAYMENT_PROVIDER": "mock", "RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": "", "RAZORPAY_WEBHOOK_SECRET": "",
    "VECTOR_STORE": "memory",          # never the developer's .env store (tests that need "local" set it themselves)
    "STRUCTURED_DATA_DIR": str(_tmp / "no_structured_package"),   # never the delivered package in data/
    # never the developer's shared services: Document Chat on its SQLite test file, readers and limits in-process
    # Document Chat's SQLite file and folder: never the developer's var/doc_chat.db (its admin-verified lender
    # parameters changed test results, and test sessions were written into it)
    "DOC_CHAT_DB": str(_tmp / "doc_chat.db"), "DOC_CHAT_DIR": str(_tmp / "doc_chat"),
    "DOC_CHAT_DATABASE_URL": "", "REDIS_URL": "", "RERANKER_URL": "", "DOC_CHAT_WORKER": "inline",
    "DATABASE_URL": _TEST_PG,
})


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _doc_chat_database(monkeypatch):
    from app.services import doc_chat_store as store
    store._stored_conf.clear()
    if _TEST_PG:
        from contextlib import closing
        from app.core.config import get_settings
        monkeypatch.setattr(get_settings(), "doc_chat_database_url", _TEST_PG)
        with closing(store._conn()) as c:
            c.execute("TRUNCATE doc_sessions, doc_files, doc_session_files, doc_messages, doc_events, doc_settings, "
                      "formula_approvals RESTART IDENTITY")
            c.commit()
    yield
    store._stored_conf.clear()


_SIGN_UPS = ("/api/auth/register", "/api/auth/google")
_AUTO_MOBILE = {"on": True}


@pytest.fixture(autouse=True, scope="session")
def _sign_up_mobile_patch():
    """Every sign-up asks for a mobile (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 2). Tests written before that sign
    up without one; this adds a fresh, valid mobile to such an in-process sign-up so they keep testing what they were
    written for. Patched once for the session, so module-wide fixtures that sign up are covered too. A test of the
    mobile rule itself is marked no_auto_mobile and sends exactly what it gives (_sign_up_mobile below)."""
    import uuid
    from starlette.testclient import TestClient
    post = TestClient.post

    def with_mobile(self, url, *args, **kwargs):
        body = kwargs.get("json")
        if _AUTO_MOBILE["on"] and str(url).endswith(_SIGN_UPS) and isinstance(body, dict) and "mobile" not in body:
            kwargs["json"] = {**body, "mobile": f"9{uuid.uuid4().int % 10**9:09d}"}
        return post(self, url, *args, **kwargs)
    TestClient.post = with_mobile
    yield
    TestClient.post = post


@pytest.fixture(autouse=True)
def _sign_up_mobile(request):
    _AUTO_MOBILE["on"] = not request.node.get_closest_marker("no_auto_mobile")
    yield
    _AUTO_MOBILE["on"] = True


@pytest.fixture(autouse=True)
def _fresh_web_cache():
    """Each test starts with empty web-search caches (app/rag/websearch.py, app/services/policy_research.py): a
    stand-in search must be called."""
    from app.rag import websearch
    from app.services import policy_research
    websearch._cache.clear()
    policy_research._cache.clear()
    yield
    websearch._cache.clear()
    policy_research._cache.clear()
