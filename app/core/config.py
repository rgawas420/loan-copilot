from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    groq_api_key: str = ""
    tavily_api_key: str = ""
    pinecone_api_key: str = ""
    pinecone_index_name: str = "urban-money-lender-policies"
    pinecone_namespace: str = "lender-policies-v1"
    # Where the knowledge-base vectors live: "local" (a file next to the keyword index, searched in memory: no
    # network, ~5 ms), "pinecone", or "memory" (rebuilt on every start; development). "auto" = pinecone when
    # PINECONE_API_KEY is set, else memory.
    vector_store: str = "auto"
    vector_index_path: Path = BASE_DIR / "var" / "vectors.npz"
    # Which provider writes answers, rewrites questions, reads cases ("groq" or "openai"). The golden tests and the
    # release gate measure whichever is set, so change it, run them, then set a new baseline.
    llm_provider: str = "groq"
    groq_model: str = "openai/gpt-oss-20b"             # fast model: grading, intake extraction, query rewrite
    groq_model_smart: str = "openai/gpt-oss-120b"      # explanations, text-only recommendations, follow-up chat
    openai_model: str = "gpt-5.4-mini"                 # LLM_PROVIDER=openai: fast tasks
    openai_model_smart: str = "gpt-5.5"                 # LLM_PROVIDER=openai: answers (RAG_MODEL overrides)
    openai_reasoning_effort: str = "low"               # minimal / low / medium / high; RAG_REASONING_EFFORT overrides answers
    openai_max_output_tokens: int = 16000               # answer plus the model's hidden reasoning (both count as output)
    llm_timeout_s: int = 30
    # Automatic fallback (app/rag/failover.py): when LLM_PROVIDER reports a rate / daily / token limit, no credit, a
    # timeout or a server error, partners' requests are answered on this provider instead ("openai" / "groq"; empty
    # = off; needs its API key). Golden tests and the admin bench never switch.
    llm_fallback_provider: str = "openai"
    llm_fallback_cooldown_s: int = 60                  # main provider paused this long after a failure (when it
                                                       # suggests no wait of its own)
    llm_fallback_max_cooldown_s: int = 900             # longest pause: the main provider is tried again after it
    llm_fallback_primary_retries: int = 0              # SDK retries on the main provider before switching (each can
                                                       # wait up to 60 s on a rate limit)
    llm_fallback_daily_tokens: int = 2_000_000         # fallback tokens a day (UTC) for partners' requests; 0 = no cap
    embedding_model: str = "BAAI/bge-small-en-v1.5"     # 384 dims; a change re-indexes every file once
    embedding_dim: int = 384
    admin_api_key: str = "change-me"
    app_env: str = "development"

    # Primary, authoritative knowledge base: every supported file in this folder (and its subfolders) is
    # indexed automatically. Empty = the folder named "Urban Money" (any case) inside data/.
    urban_money_dir: Optional[Path] = None
    # Owner ChatGPT export folder: conversations-*.json + conversation_asset_file_names.json.
    # Empty = data/chat history.
    chat_history_dir: Optional[Path] = None
    # Optional extracted structured-data package (contacts, codes, payouts, serviceability, bank parameters).
    # Empty = data/Urban_Money_RAG_Data.
    structured_data_dir: Optional[Path] = None
    # ChatGPT project / folder id to mark as the owner's Urban Money workspace in imported history.
    # Empty = accept any project id as "not Urban Money" instead of assuming one.
    urban_money_chat_project_id: str = "g-p-6a4a78bc39408191b9de33cf4d38c9d2"
    kb_index_db: Path = BASE_DIR / "var" / "kb_index.db"  # sync manifest + keyword (full-text) index
    kb_cache_dir: Path = BASE_DIR / "var" / "kb_cache"    # cached text extractions (avoids re-running OCR)
    raw_index_db: Path = BASE_DIR / "var" / "raw_index.db"  # keyword index of the package's raw rows and Drive originals
    kb_sync_on_startup: bool = True                      # index new / changed / deleted files at startup
    # Institution page monitor (app/services/site_monitor.py): scheduled scans of the registry's official pages run
    # only when this is on; "Scan now" and "Find pages" work either way. Pages are fetched one at a time.
    institution_monitor: bool = False
    institution_pages_dir: Path = BASE_DIR / "var" / "institution_pages"  # page versions (text, and PDFs as published)
    institution_monitor_delay_s: float = 10.0            # at least this long between two requests to one site
    institution_monitor_poll_s: int = 30                 # how often the worker looks for due pages and queued jobs
    institution_monitor_max_mb: int = 15                 # larger downloads are refused
    institution_monitor_budget_inr: float = 1000.0       # monthly AI + search budget for monitoring (used from phase 3)
    drive_sync_enabled: bool = False
    drive_sync_folder_ids: str = ""                      # comma-separated Drive folder IDs, recursively scanned
    drive_sync_credentials: Optional[Path] = None        # service-account or authorized-user JSON; never logged
    drive_sync_interval_s: int = 900
    drive_sync_min_free_mb: int = 1024
    drive_sync_max_file_mb: int = 50
    kb_max_file_mb: int = 200                            # larger files are skipped and reported
    kb_upload_max_mb: int = 50                           # largest file an admin can upload in the browser
    kb_vector_max_chunks: int = 5000                     # bigger files (huge lists) go to the keyword index only
    ocr_enabled: bool = True                             # OCR for images and scanned PDF pages
    # Verifying OCR text (Knowledge base > Verify text): an independent second reading of each image / scanned page
    # by a vision model, compared figure by figure with the OCR. "auto" = OpenAI when OPENAI_API_KEY is set, else
    # Groq when VISION_MODEL is set; "openai" / "groq" force one; "off" = OCR confidence and checks only.
    ocr_review: bool = True                              # check OCR'd pages before they can be verified
    ocr_second_reader: str = "auto"
    ocr_second_reader_model: str = ""                    # empty = gpt-5.5 (OpenAI) / VISION_MODEL (Groq)
    ocr_second_reader_max_pages: int = 40                # pages per document read a second time (cost cap)
    ocr_low_confidence: float = 0.85                     # OCR boxes below this are listed for checking
    kb_dir: Path = BASE_DIR / "data" / "sample_kb"       # free-text policy sheets (retrieval evidence)
    policy_dir: Path = BASE_DIR / "data" / "policies"    # structured policy rules (YAML, used by the rules engine)
    upload_dir: Path = BASE_DIR / "uploads"
    audit_db: Path = BASE_DIR / "audit.db"
    # Postgres for what AUDIT_DB holds (accounts, sessions, chats, billing, usage, audit, feedback, ads, RAG traces)
    # so several web processes or servers share it, e.g. postgresql://app:pw@postgres:5432/urban_money. Copy the
    # SQLite records first: scripts/migrate_to_postgres.py. Search indexes and caches stay SQLite on each server.
    database_url: str = ""
    max_upload_mb: int = 10
    policy_stale_days: int = 90
    rate_limit_per_min: int = 12                         # per logged-in user (per client IP when not logged in)
    redis_url: str = ""                                  # e.g. redis://redis:6379/0: rate limits shared by every web process
    warmup: bool = True                                  # load embeddings + KB at startup, not on the first request
    # Concurrency. Every request handler, and every step of a streamed answer, runs on a worker thread; most of
    # their time is spent waiting on Groq / Pinecone, so threads are cheap and the default 40 is far too few.
    threadpool_size: int = 200                           # requests (and answer streams) handled at the same time
    vector_search_threads: int = 32                      # vector searches in flight, shared by all users

    # Grounded answers from the knowledge base (RAG). Every value here is recorded with each answer and each
    # golden-test run, and a change triggers the golden tests; nothing is changed per request.
    rag_model: str = ""                                  # empty = groq_model_smart
    rag_temperature: float = 0.0                         # factual answers: deterministic
    rag_max_tokens: int = 1200
    rag_top_p: float = 1.0
    rag_reasoning_effort: str = ""                       # gpt-oss on Groq: low / medium / high; empty = model default
    reranker: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"   # a cross-encoder model, "lexical", or "none"
    reranker_url: str = ""                               # the reranker service (app/rerank_service.py), e.g. http://reranker:8100
    reranker_timeout_s: float = 10.0
    rag_candidates: int = 30                             # candidates kept after hybrid search, before reranking (30: a
                                                         # policy's other sections reach the reranker; no slower)
    rag_keyword_reserved: int = 0                        # best keyword-only matches also reranked (0 = off; ACCURACY_PROMPT.md Stage 2)
    rag_top_k: int = 6                                   # passages sent to the LLM (5-8)
    rag_min_relevance: float = 0.2                       # 0..1 reranker score a passage needs to count as evidence
    # New Chat input size (Admin > New Chat can change these and the RAG_* values above; app/services/chat_settings.py)
    chat_history_turns: int = 6                          # earlier messages sent with a question
    chat_history_chars: int = 800                        # characters of each earlier message sent
    chat_attachment_chars: int = 12000                   # characters of one attached file sent with a question
    vector_timeout_s: float = 5.0                        # a vector search slower than this is skipped (0 = no limit)
    rag_query_rewrite: bool = True                       # LLM rewrite of conversational / follow-up questions
    rag_debug_log: bool = True                           # record every question's retrieval trace for admins
    rag_trace_keep: int = 3000                           # traces kept (oldest are deleted)
    rag_eval_autorun: bool = True                        # run golden tests when the config or documents change
    # Golden-test judge: a second model checks every claim of each answer against the passage it cites, and the
    # answer against the reviewer's reference answer. Best as a different (stronger) model than RAG_MODEL.
    # Live claim check: after each knowledge-base answer, the fast model checks every claim against the passages; an
    # unsupported claim gets one rewrite, and partners see a confidence level (high / medium / low).
    live_check: bool = True
    # Before a knowledge-base answer in a conversation, the fast model decides whether the message is a follow-up
    # (a change to the customer discussed earlier, a lender for that customer, ...) or a new question.
    chat_followup_router: bool = True
    # A lender-policy question the knowledge base has nothing on is answered from the lender's own website, marked
    # "not confirmed by Urban Money" (app/rag/official_answer.py; needs TAVILY_API_KEY). Off until the golden tests
    # have been run with it on.
    official_web_fallback: bool = False
    # The shared layer over the chats (app/intelligence): off, shadow (records each turn's context, changes no answer)
    # or on. Not part of rag_debug.config(): shadow changes no answer, so it must not trigger a golden re-run.
    ai_engine: str = "off"
    # The 21-point loan checklist (app/rag/checklist.py, LOAN_CHECKLIST_PROMPT.md): off, shadow (computed for every
    # recommendation and logged as counts only, changes nothing anyone sees) or on. Not part of rag_debug.config().
    loan_checklist: str = "off"
    # Report patterns (app/rag/report_patterns.py, REPORT_PATTERNS_PROMPT.md): off, shadow (the blueprint block is
    # built for each New Chat customer case and logged as ids and sizes only, nothing sent) or on (the approved
    # blueprint's guidance and filled figures go into the answer prompt). Not part of rag_debug.config().
    report_patterns: str = "off"
    # With REPORT_PATTERNS=on, who gets the blueprints: empty = everyone; "admins" = admin accounts only; or a
    # comma-separated list of emails (release step 4). Everyone else gets today's answer (built and logged as in shadow).
    report_patterns_only: str = ""
    # Four business loan types in New Chat (app/rag/business_intake.py, NEW_LOAN_TYPES_PROMPT.md): Project Finance,
    # Medical Equipment Loan and MSME Loan join the loan-type chips, and Machinery Loan asks its new questions.
    # off = the chips and questions are exactly as before; on = the new intakes.
    new_loan_types: str = "off"
    # Bank recommendation & comparison (app/intelligence/bank_case.py, BANK_RECOMMENDATION_PROMPT.md): the Bank Fit
    # Score, ranking and comparison table, lender rules from slab facts and typed-case details passed to the rules
    # engine. off = everything exactly as before; on = the new engine. Works only with AI_ENGINE=on.
    bank_compare: str = "off"
    # The category-wise New Chat questionnaire (app/rag/category_flow.py, NEW_QUESTIONNAIRE_PROMPT.md): each loan
    # category asks the partner's PDF questions in order, replacing the old question sets and the checkpoint-ordered
    # flow for that category. off = exactly as before; on = the categories built so far use the new flow.
    new_questionnaire: str = "off"
    # Response instructions v2 (RESPONSE_INSTRUCTIONS_PROMPT.md stage 4): with a rule that sets sections, the written
    # answer is checked for them in code, and a plainly ignored layout gets the existing single rewrite; drafts can
    # run in shadow. off = answers exactly as before.
    response_rules_v2: str = "off"
    # Natural answers (NATURAL_ANSWERS_PROMPT.md): advisor-style wording, and a customer detail kept in one of four
    # states (not provided, confirmed none, unknown, stated) so a confirmed "none" is never asked again and an unknown
    # is never counted as zero (app/rag/detail_states.py). off = answers and case memory exactly as before; admins =
    # only answers an admin asks for (the rollout's first week); on = everyone.
    natural_answers: str = "off"
    # Partner decision card (app/rag/decision_card.py, PARTNER_ANSWERS_PLAN.md Stage 1): a customer-case answer starts
    # with an app-built card (eligible amount, three lenders with an RM each, the one thing to clear first) sent before
    # the model writes. off = answers exactly as before; admins = only answers an admin asks for; on = partners + staff.
    partner_card: str = "off"
    # General User case answers (PARTNER_ANSWERS_PLAN.md): a customer account's case answer gets the same lenders,
    # eligibility and layout as a partner's, without RM names / numbers, UM codes or payout, and is told to contact
    # the 9paisa team (numbers from Admin > customer contact numbers). off = as before (no lenders for customers).
    customer_case_answers: str = "off"
    # Leads CRM (LEADS_CRM_PLAN.md): General Users' loan requests become leads for the 9paisa team. off = nothing
    # recorded; admins = recorded, only admins see Admin > Leads; on = Support Managers too.
    leads_crm: str = "off"
    # Multilingual (app/services/multilingual.py, MULTILINGUAL_PROMPT.md): the conversation keeps its language, the
    # account sets a preferred one. off = each message's own language, as before; shadow = decided and logged only.
    multilingual: str = "off"
    multilingual_only: str = ""                          # empty = everyone; "admins"; or comma-separated emails
    # Voice (app/services/voice.py, VOICE_ASSISTANT_PROMPT.md): speech in, the existing answer paths, speech out. off =
    # no voice route answers and no microphone is shown; on = voice for the accounts VOICE_ASSISTANT_ONLY allows.
    voice_assistant: str = "off"
    voice_assistant_only: str = ""                       # empty = everyone; "admins"; or comma-separated emails
    # Voice v2 (VOICE_V2_PLAN.md): the full voice screen, checked state moves, pause / mute / replay / transcript.
    # off = voice exactly as v1; on = v2 for everyone who has voice. Needs VOICE_ASSISTANT=on.
    voice_v2: str = "off"
    voice_stt_provider: str = "groq"                     # groq or sarvam: who turns speech into text
    voice_stt_fallback: str = "sarvam"                   # tried when the first fails (needs its key); empty = none
    # Groq: full large-v3, never turbo (turbo turned "pachchees lakh" into 25,000,000: VOICE_ASSISTANT_AUDIT.md 3a)
    voice_stt_model: str = "whisper-large-v3"
    voice_groq_api_key: str = ""                         # empty = GROQ_API_KEY
    voice_groq_base_url: str = "https://api.groq.com/openai/v1"
    voice_tts_provider: str = "sarvam"                   # sarvam, or browser (the device's own voice, no cost)
    voice_tts_model: str = "bulbul:v3"
    voice_tts_speakers: str = "priya,rahul"              # offered to partners; the first is the default
    sarvam_api_key: str = ""
    voice_max_seconds: int = 60                          # longest single utterance accepted
    # VOICE_V2 stage 6 (Admin > AI Intelligence > Voice): also changeable in the console
    voice_max_session_min: int = 30                      # a voice session ends itself after this long (0 = no limit)
    voice_default_hands_free: bool = True                # a partner who has not chosen starts hands-free (else hold)
    voice_hands_free_allowed: bool = True                # off: hold-to-talk only (noisy branches, shared rooms)
    voice_max_upload_kb: int = 2048
    voice_tts_max_chars: int = 2500                      # Sarvam's limit per request
    # Prices (confirm on the providers' pages): what each call is charged at in the ledger and the AI budget
    voice_groq_usd_per_hour: float = 0.111               # whisper-large-v3; billed for at least 10 s a request
    voice_sarvam_stt_inr_per_hour: float = 30.0
    voice_sarvam_tts_inr_per_10k_chars: float = 30.0
    eval_judge: bool = True
    eval_judge_provider: str = "groq"                    # "groq" or "openai" (needs OPENAI_API_KEY; independent of
                                                         # the answer model, and outside Groq's rate limits)
    eval_judge_model: str = ""                           # empty = groq_model_smart (groq) / gpt-5.5 (openai)
    eval_judge_reasoning_effort: str = "high"            # low / medium / high; empty = model default
    openai_api_key: str = ""

    # Bring your own key (app/services/byok.py): a partner connects their own AI provider key, and their requests run
    # on their provider account instead of the plan's token allowance. Providers, model allowlists and the daily
    # request cap are admin settings (Billing settings); these are deployment settings only.
    byok_enabled: bool = False
    # Master key(s) encrypting stored keys: comma-separated, the first encrypts, any of them decrypts (rotation).
    # Generate one with: python -m app.services.byok generate-key. Required in production when BYOK is on.
    byok_encryption_key: str = ""
    byok_openai_compatible: bool = False                 # also offer an OpenAI-compatible base URL (e.g. OpenRouter)

    # User accounts (the chat app). The first account ever registered, and any email listed here, becomes admin.
    admin_emails: str = ""                               # comma-separated
    allow_registration: bool = True                      # false = only admins can create accounts
    # Google Sign-In: the OAuth client id (Web application) from Google Cloud Console; empty = no Google button.
    # Not a secret: the browser needs it too. Its "Authorized JavaScript origins" must list the app's URL.
    google_client_id: str = ""
    session_days: int = 7                                # login cookie lifetime
    # Account types (AUTH_ROLES_AUDIT.md): every account is a 'partner' (DSA / channel partner, all of today's
    # features) or a 'customer' (shown as "User": a borrower with a smaller set). off = everyone is treated as a
    # partner, exactly as before the types existed; the stored type is kept either way.
    account_types: str = "off"
    # Banking Partner (BANKING_PARTNER_PROMPT.md): a banker / NBFC employee who registers, is verified and is
    # approved by an admin. off = no one sees it; admin = the admin review works and admins try the registration;
    # on = the sign-up offers it. Needs ACCOUNT_TYPES=on. A banker account is never treated as a partner.
    banking_partner: str = "off"
    banker_retention_days: int = 90                      # a rejected application's personal details and file
    partner_retention_days: int = 90                     # decision D11: a rejected Channel Partner applicant who has not
                                                         # applied again is deleted (or, if they were a General User, made one again)
    # Channel Partner approval (CHANNEL_PARTNER_APPROVAL_PROMPT.md): on = a Channel Partner who signs up starts as
    # 'pending' and gets no partner feature until an admin approves. off = approved at sign-up, as before. Needs
    # ACCOUNT_TYPES=on. Applicants already pending, sent back or rejected stay restricted in every mode (D13).
    partner_approval: str = "off"
    # Knowledge gaps (KNOWLEDGE_GAPS_PROMPT.md, app/intelligence/lender_status.py): one lender status model, gap
    # records, next actions, verification requests. off = shown as before; admin = admins see the new statuses and
    # screens; on = everyone. The status codes are worked out in every mode (data only); only display changes.
    knowledge_gaps: str = "off"
    # Design refresh (DESIGN_REFRESH_PROMPT.md, frontend/src/skin-pb.css): the Paisabazaar-style look on every page
    # except New Chat and Document Chat. off = today's look; admin = admins see it once signed in; on = everyone,
    # the sign-in page included. Visual only: nothing else changes in any mode.
    design_skin: str = "off"
    # Sending SMS and email (app/services/notify.py): verification codes and, later, notices. "mock" keeps the
    # message in memory and shows the code on screen in development; it is refused in production.
    notify_sms_provider: str = "mock"                    # mock / msg91 (MSG91 Flow API; needs DLT registration done)
    sms_sender_id: str = ""                              # DLT header (6 letters), from the operator's DLT portal
    sms_dlt_entity_id: str = ""                          # DLT principal entity id
    sms_otp_template_id: str = ""                        # DLT template id of the verification-code SMS (text in notify.py)
    sms_api_key: str = ""                                # the gateway's key (secret): MSG91's auth key
    sms_otp_var: str = "otp"                             # MSG91: the variable name of the code in the OTP flow template
    # OTP sign-up and sign-in (OTP_AUTH.md): "on" = sign-up verifies the email and the mobile with a one-time code
    # before the details, and sign-in can use a code sent to the email or mobile (password and Google stay). Switch on
    # only once SMS (MSG91) and email (SMTP) are seen to send in production.
    otp_auth: str = "off"
    notify_email_provider: str = "mock"                  # mock / smtp (Amazon SES, ZeptoMail and most mail hosts offer SMTP)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"                      # starttls (port 587) / ssl (port 465)
    smtp_user: str = ""
    smtp_password: str = ""                              # secret
    smtp_from: str = ""                                  # "9paisa <no-reply@9paisa.com>": the domain needs SPF and DKIM
    # WhatsApp replies to enquiries (ENQUIRIES.md). link: the admin sends from their own WhatsApp in one click (no setup);
    # meta: sent automatically through the WhatsApp Business Cloud API with an approved template; mock: tests only.
    notify_whatsapp_provider: str = "link"
    whatsapp_token: str = ""                             # secret: the Cloud API access token
    whatsapp_phone_number_id: str = ""                   # the sending number's id in Meta's WhatsApp Manager
    whatsapp_reply_template: str = "enquiry_reply"       # approved template: {{1}} name, {{2}} ref, {{3}} reply, {{4}} link
    whatsapp_template_language: str = "en"
    public_base_url: str = ""                            # https://9paisa.com: the sign-in link in emails (none if empty)
    seo_canonical_redirect: bool = False                 # on: /marketplace/* on another host -> 301 to PUBLIC_BASE_URL
    # Admin > Traffic (TRAFFIC.md): "on" = every page view is counted on this server (no cookie, no IP kept: a visitor
    # is a daily-salted hash) and signed-in accounts are listed by name; Google Analytics loads only after a visitor
    # accepts the cookie banner, and only once a measurement ID is saved in Admin > Traffic. "off" = nothing recorded.
    traffic: str = "off"
    traffic_retention_days: int = 400                    # page views older than this are deleted
    # Other sites allowed to send state-changing API requests with the login cookie (app/core/csrf.py), as full
    # origins, comma-separated (https://example.com). The app's own domains need no entry.
    trusted_origins: str = ""
    auth_rate_limit_per_min: int = 10                    # per client IP, on login and register
    max_conversation_kb: int = 2048                      # largest saved conversation
    attachment_dir: Path = BASE_DIR / "var" / "attachments"  # text extracted from files attached to chats
    attachment_max_mb: int = 15
    attachment_retention_days: int = 30                  # an upload is deleted this long after it was last used
    # Help & Support chat with the admins (app/services/support.py): files shared both ways, outside any public folder
    support_dir: Path = BASE_DIR / "var" / "support"
    support_max_file_mb: int = 15
    support_file_types: str = "pdf,jpg,jpeg,png,doc,docx,xls,xlsx,csv"   # comma-separated, from these only
    support_retention_days: int = 180                    # a resolved / closed conversation's files are deleted after this
    support_messages_per_min: int = 20                   # per user: messages and uploads
    # Answer feedback review (app/services/feedback.py, FEEDBACK_REVIEW.md): hours an open disliked answer may wait,
    # per priority, before it counts as overdue; FEEDBACK_NOTIFY=on lets reviewers ask the partner / tell them it is
    # fixed through Help & Support.
    # Editable customer input templates from 9PAISA.pdf (app/rag/qtemplates, app/services/question_templates.py,
    # CUSTOMER_TEMPLATES_PROMPT.md): off = New Chat exactly as before; on = the templates drive New Chat.
    question_templates: str = "off"
    # Tools (PARTNER_TOOLS_PROMPT.md): TOOLS_PAGE shows the Tools menu; each tool has its own switch. off = the app
    # exactly as before (no menu, every /api/tools route 404).
    tools_page: str = "off"
    tool_calculators: str = "off"                        # EMI, FOIR, LTV and DSCR calculators (code only, free)
    tool_foir_default: float = 0.50                      # the FOIR calculator's limit when none is typed (Admin > Tools can change it)
    tool_knowledge: str = "off"                          # 9paisa Knowledge Series: off / admin (admins write and preview) / on
    tool_company_category: str = "off"                   # Company Category Check (PL): off / admin (admins import lists and try it) / on
    tool_pincode: str = "off"                            # Bank-wise PIN Code List: off / admin (admins import lists and try it) / on
    # CIBIL Check (Tools stage 5): off / admin (admins only) / on (partners and customers). A paid bureau pull.
    tool_cibil: str = "off"
    cibil_provider: str = "mock"                         # the credit bureau (app/services/credit_bureau.py); mock refused in production
    cibil_price_minor: int = 10000                       # Rs 100 before GST, in paise; the customer pays this + GST (decision 3)
    cibil_retention_days: int = 30                       # the report and the customer's details are deleted after this (decision 5)
    # Lender screening rules (LENDER_RULES_PROMPT.md): off / shadow (runs and logs, nobody sees it) / admin / on
    lender_rules: str = "off"
    # A case's uploaded documents (app/services/case_documents.py): admins verify them; kept this long after upload
    case_documents_dir: Path = BASE_DIR / "var" / "case_documents"
    case_documents_retention_days: int = 180
    feedback_sla_hours: str = "urgent:4,high:24,normal:72,low:168"
    feedback_notify: str = "off"
    # Document Chat (app/services/doc_chat_store.py): temporary by default, retained only by the user's choice
    doc_chat_enabled: bool = True
    doc_chat_dir: Path = BASE_DIR / "var" / "doc_chat"   # tmp/ (deleted with the session) and retained/
    doc_chat_db: Path = BASE_DIR / "var" / "doc_chat.db"
    # Postgres for Document Chat's records instead of the SQLite file above (several servers or web processes share
    # it), e.g. postgresql://app:pw@postgres:5432/urban_money. Copy the SQLite records first:
    # scripts/migrate_to_postgres.py
    doc_chat_database_url: str = ""
    db_pool_size: int = 20                               # Postgres connections per process
    doc_chat_retention_hours: int = 24                   # a temporary session expires this long after its last activity
    doc_chat_max_file_mb: int = 25
    doc_chat_max_pages: int = 300
    doc_chat_max_files: int = 10                         # per chat
    doc_chat_retained_quota_mb: int = 200                # saved documents per user
    doc_chat_sweep_minutes: int = 15
    doc_chat_small_chunks: int = 40                      # up to this many chunks: keyword search only, no embeddings
    doc_chat_context_chars: int = 100000                 # document text per question: a chat's files up to this are sent whole
    # ... for a specific question (a rate, a clause, one figure): the most relevant passages up to this; files up to it
    # still go whole. Widened to DOC_CHAT_CONTEXT_CHARS when the evidence is weak or the answer is not found in it.
    doc_chat_specific_chars: int = 30000
    # Who reads uploads (app/services/doc_chat_process.py): "inline" = a thread of the web process; "external" = the
    # doc-worker containers (python -m app.services.doc_chat_worker), the web process reading only what they leave
    # waiting for DOC_CHAT_WORKER_FALLBACK_S (none running, or all busy).
    doc_chat_worker: str = "inline"
    doc_chat_poll_s: float = 2.0                         # how often an external worker looks for new uploads
    doc_chat_worker_fallback_s: int = 120
    ads_enabled: bool = True                             # sponsored cards under knowledge-base answers
    ads_every_n_answers: int = 3                         # at most one ad per this many answers, per user
    # Branch map under customer-profile answers: OpenStreetMap (Nominatim) search, no key; cached, 1 request/s.
    places_enabled: bool = True
    places_cache_db: Path = BASE_DIR / "var" / "places_cache.db"
    places_user_agent: str = "UrbanMoneyLoanCopilot/1.0 (lender branch map)"   # OSM policy: identify the app
    vision_model: str ="qwen/qwen3.8-27b"              # reads attached images (text, tables, layout); empty = OCR only

    # Usage and billing. Plans, model prices, warning thresholds and the other business settings are edited by
    # admins (Admin > Billing & usage) and stored in the database; these are deployment settings only.
    billing_enabled: bool = True                         # False: no usage meter, plans or checkout for users and no plan
                                                         # limits; usage is still recorded for the admin console.
    plan_limits_enabled: bool = True                     # False: no plan limit applies (tokens, requests, rate, models,
                                                         # files, RAG); usage is still recorded. A temporary switch.
    usage_reservation_ttl_min: int = 15                  # a reservation left open longer (crash) is released
    # The monthly AI budget itself (₹, alerts) is an admin setting (app/services/spend.py); alerts are logged, shown in
    # the console and, with this set, posted as JSON {"text", "threshold", "spent_inr", ...} (Slack, Google Chat...).
    spend_alert_webhook_url: str = ""
    usage_estimate_chat: int = 4000                      # tokens reserved for a chat answer, besides the user's text
    usage_estimate_recommend: int = 6000                 # ... for a recommendation (explanation, grading, rewrites)
    usage_estimate_intake: int = 2500                    # ... for reading a free-text case description
    payment_provider: str = "mock"                       # "razorpay", or "mock" (development only: no real money)
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    mock_payment_secret: str = ""                        # empty = a random secret per process

    @property
    def limits_on(self) -> bool:
        """Plan limits apply: billing is on and the temporary PLAN_LIMITS_ENABLED switch is not off."""
        return self.billing_enabled and self.plan_limits_enabled


@lru_cache
def get_settings() -> Settings:
    return Settings()
