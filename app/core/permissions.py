"""What each account type may use (AUTH_ROLES_AUDIT.md). The one place the server and the menus read it from.

Account types (users.account_type, app/services/accounts.py):
    partner   a DSA / channel partner: every feature (all accounts made before the types existed)
    customer  a borrower, shown as "User": their own loan in New Chat, their documents, voice, support
    banker    a Banking Partner (BANKING_PARTNER_PROMPT.md): a bank / NBFC employee. Until an admin approves the
              application (users.review_status = 'approved') only "application_status"; after it, the features below:
              the same New Chat, Document Chat and Help & Support as a General User, with General User answers
              (GENERAL_STYLE), plus their own portal

A Channel Partner who signed up while PARTNER_APPROVAL=on is a partner whose users.review_status is 'pending'
(then 'changes_requested' or 'rejected' after an admin's decision). Until it is 'approved' the permissions treat
them as PARTNER_PENDING: only PENDING_FEATURES, whatever ACCOUNT_TYPES or PARTNER_APPROVAL say, so turning a switch
off never turns an applicant into a partner. A partner with no review_status (every account made before the
approval step, or by an admin) is an approved partner (CHANNEL_PARTNER_AUDIT.md decision D2).

Staff (role admin or support_manager) keep every feature whatever their type. With ACCOUNT_TYPES=off everyone is
treated as a partner, exactly as before the types existed; the stored type is kept either way. A banker is never
treated as a partner, whatever the switches say, and a type this map does not know gets nothing.
"""
from typing import List, Optional

from app.core.config import get_settings

PARTNER, CUSTOMER, BANKER = "partner", "customer", "banker"
PARTNER_PENDING = "partner_pending"   # a Channel Partner waiting for, or refused, an admin's approval (never stored)
UNAPPROVED = ("pending", "changes_requested", "rejected")   # review statuses that are not yet (or never) approved
NO_TYPE = "none"                  # an account type this map does not know: no feature includes it
STAFF_ROLES = ("admin", "support_manager")
BOTH = frozenset({PARTNER, CUSTOMER})
PARTNER_ONLY = frozenset({PARTNER})
EVERYONE = frozenset({PARTNER, CUSTOMER, BANKER})
BANKER_ONLY = frozenset({BANKER})
# The types whose answers are written for a General User: lenders only, never RM names, numbers, UM codes or payout,
# and "contact the 9paisa team" as the next step. An approved Banking Partner reads answers this way too (2026-12-15).
GENERAL_STYLE = frozenset({CUSTOMER, BANKER})


def general_style(kind: str) -> bool:
    """This effective type (effective_type() / metering.account_type()) gets General User answers."""
    return kind in GENERAL_STYLE


# feature -> account types that may use it. Every guarded route names one of these (deps.require_feature).
FEATURES = {
    "new_chat": EVERYONE,           # chats, questionnaire, intake, recommendation, KB questions (bankers since 2026-12-15)
    "doc_chat": EVERYONE,           # Document Chat: their own statements, ITR, salary slips...
    "case_documents": EVERYONE,     # uploading a case's KYC and income documents
    "voice": EVERYONE,              # the voice assistant (still only when VOICE_ASSISTANT allows the account)
    "support": EVERYONE | {PARTNER_PENDING},  # Help & Support (an approved banker, and a partner applicant: D4)
    "rm_contacts": PARTNER_ONLY,    # banker / RM names, phones and emails ("Show more bankers")
    "partner_documents": PARTNER_ONLY,  # knowledge-base payout grids, codes, contact and company lists
    "bank_compare": PARTNER_ONLY,   # the Bank Fit Score comparison (BANK_COMPARE)
    "checklist": PARTNER_ONLY,      # the 21-point loan checklist
    "templates_form": EVERYONE,     # New Chat "Fill the form" customer templates (Users since 2026-12-13, bankers 2026-12-15)
    "billing": PARTNER_ONLY,        # usage history, plans, subscription, invoices
    "team": PARTNER_ONLY,           # organisation members and seats
    "byok": PARTNER_ONLY,           # own AI provider keys
    "tools_calculators": EVERYONE,  # Tools > EMI / FOIR / LTV / DSCR calculators (TOOLS_PAGE + TOOL_CALCULATORS)
    "tools_knowledge": EVERYONE,    # Tools > 9paisa Knowledge Series (TOOLS_PAGE + TOOL_KNOWLEDGE)
    # Since 2026-12-15 every tool is open to all three types (the user's decision); Admin > Tools can still narrow one.
    "tools_company": EVERYONE,      # Tools > Company Category Check (TOOLS_PAGE + TOOL_COMPANY_CATEGORY): lender lists
    "tools_pincode": EVERYONE,      # Tools > Bank-wise PIN Code List (TOOLS_PAGE + TOOL_PINCODE): lender lists
    "tools_cibil": EVERYONE,        # Tools > CIBIL Check (TOOLS_PAGE + TOOL_CIBIL), Rs 100 + GST: partners and bankers for a customer (customer's OTP), customers for themselves
    "lender_screening": PARTNER_ONLY,  # lender screening options in the recommendation (LENDER_RULES=on)
    "application_status": BANKER_ONLY,  # a Banking Partner's own application: the only feature before approval
    "partner_application": frozenset({PARTNER_PENDING}),  # a Channel Partner applicant's own status page
    "banker_portal": BANKER_ONLY,   # an approved banker's products, policies and profile (BANKING_PARTNER)
}
# What a banker may use before an admin approves the application (users.review_status).
BANKER_PENDING = frozenset({"application_status"})
# What a Channel Partner applicant may use before approval (decision D4): the status page and Help & Support.
PENDING_FEATURES = frozenset({"partner_application", "support"})

# Knowledge-base document types (app/services/kb_versions.DOC_TYPES) that are partners' working material, never
# shown to a customer: retrieval drops them and the table lookup is not used ("partner_documents").
PARTNER_DOC_TYPES = frozenset({"Payout", "Codes", "Contacts", "Company list"})

# What a customer is told when they reach a partner-only feature.
NOT_FOR_CUSTOMERS = "This is available to 9paisa partner accounts only."


def enabled() -> bool:
    return get_settings().account_types == "on"


def partner_approval_on() -> bool:
    """New self-registered Channel Partners start as 'pending' (PARTNER_APPROVAL=on, with ACCOUNT_TYPES=on)."""
    return enabled() and (get_settings().partner_approval or "off").strip().lower() == "on"


def banking_mode() -> str:
    """off / admin / on (BANKING_PARTNER)."""
    v = (get_settings().banking_partner or "off").strip().lower()
    return v if v in ("off", "admin", "on") else "off"


def effective_type(user: Optional[dict]) -> str:
    """The type the permissions use. Staff and visitors are partners here (staff keep everything). A banker is
    always a banker, even with ACCOUNT_TYPES=off: a bank employee must never get partner material (payout grids,
    codes, RM lists). A partner whose application is not approved is PARTNER_PENDING, also whatever the switches
    say. Otherwise a partner unless the switch is on and the account is a customer; a type this map does not know
    gets NO_TYPE, which no feature includes."""
    if not user or user.get("role") in STAFF_ROLES:
        return PARTNER
    kind = user.get("account_type") or PARTNER
    if kind == BANKER:
        return BANKER
    if kind == PARTNER and user.get("review_status") in UNAPPROVED:
        return PARTNER_PENDING
    if kind not in (PARTNER, CUSTOMER):
        return NO_TYPE
    if not enabled():
        return PARTNER
    return kind


def kinds_for(feature: str) -> frozenset:
    """The account types that may use a feature. The Tools' account types can be changed in Admin > Tools
    (app/services/tool_settings.py); every other feature follows FEATURES."""
    if feature.startswith("tools_"):
        from app.services import tool_settings
        chosen = tool_settings.access(feature)
        if chosen is not None:
            return chosen
    return FEATURES[feature]


def is_channel_partner(user: Optional[dict]) -> bool:
    return bool(user and user.get("role") == "user" and
                (user.get("account_type") or PARTNER) == PARTNER and effective_type(user) == PARTNER)


def allowed(user: Optional[dict], feature: str) -> bool:
    if feature not in FEATURES:
        raise KeyError(f"Unknown feature: {feature}")     # a typo must fail loudly, never open a route
    if user and user.get("role") in STAFF_ROLES and feature.startswith("tools_"):
        return True                                       # staff keep the tools even if partners are taken off one
    kind = effective_type(user)
    if kind == PARTNER_PENDING:
        return feature in PENDING_FEATURES                # the status page and Help & Support only, never a tool
    if kind == BANKER:
        if banking_mode() == "off" or not enabled():
            return False                                  # the Banking Partner feature is switched off: nothing
        if (user or {}).get("review_status") != "approved" and feature not in BANKER_PENDING:
            return False                                  # under review / changes asked / rejected: the application only
    return kind in kinds_for(feature)


def features(user: Optional[dict]) -> List[str]:
    """The features this account may use, for /api/auth/me (the menus and dashboards are drawn from it)."""
    return sorted(f for f in FEATURES if allowed(user, f))
