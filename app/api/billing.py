"""Usage, subscriptions, plans, payment webhooks and the admin billing console.

Users only ever see their own usage, subscription and payments: the user id always comes from the session,
never from the request. Token counts and costs are computed on the server from the provider's usage reports.
"""
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import admin_user, current_user, require_feature
from app.core.config import get_settings
from app.rag import providers
from app.rag.llm import model_for
from app.services import accounts, billing, commercial, invoices, payments, profit, teams, usage

router = APIRouter(prefix="/api")


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except billing.BillingError as e:
        raise HTTPException(e.code, str(e))
    except payments.PaymentError:              # e.g. the payment provider is not configured yet
        raise HTTPException(503, "Online payments are not available right now. Contact your administrator to "
                                 "change your plan.")
    except teams.TeamError as e:
        raise HTTPException(e.code, str(e))


def billing_on():
    """BILLING_ENABLED=false: users see no usage, plans or checkout (admins still see usage in the console)."""
    if not get_settings().billing_enabled:
        raise HTTPException(404, "Usage and billing are not enabled.")


# ------------------------------------------------------------------ usage (own data only)
Range = Literal["7d", "30d", "90d", "period"]


@router.get("/usage/current")
def usage_current(user=Depends(current_user)):
    if not get_settings().billing_enabled:
        return {"enabled": False}                    # the app hides the meter, warnings and billing page
    return {"enabled": True, **usage.current_usage(user["id"])}


@router.get("/usage/history", dependencies=[Depends(billing_on)])
def usage_history(limit: int = 50, offset: int = 0, date_from: Optional[str] = None, date_to: Optional[str] = None,
                  model: Optional[str] = None, conversation_id: Optional[str] = None, user=Depends(require_feature("billing"))):
    return usage.history(user["id"], limit=limit, offset=offset, date_from=date_from, date_to=date_to, model=model,
                         conversation_id=conversation_id)


@router.get("/usage/daily", dependencies=[Depends(billing_on)])
def usage_daily(range: Range = "7d", user=Depends(require_feature("billing"))):
    if usage.is_ai_mode(user["id"]):            # a % of the seat's allowance per day: no tokens, models or rupees
        return usage.seat_daily(user["id"], range)
    return usage.daily(user["id"], range)


@router.get("/usage/by-model", dependencies=[Depends(billing_on)])
def usage_by_model(range: Range = "period", user=Depends(require_feature("billing"))):
    if usage.is_ai_mode(user["id"]):            # by kind of work (chat, case matching, Document Chat), as a %
        return {"models": [], **usage.seat_by_category(user["id"])}
    return usage.by_model(user["id"], range)


# ------------------------------------------------------------------ team (seats) and invoices
class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Literal["admin", "member"] = "member"


class RoleIn(BaseModel):
    role: Literal["admin", "member"]


class OverageIn(BaseModel):
    opt_in: bool


@router.get("/team", dependencies=[Depends(billing_on)])
def team_get(user=Depends(require_feature("team"))):
    return _guard(teams.team_view, user["id"])


@router.post("/team/members", dependencies=[Depends(billing_on)])
def team_add(body: MemberIn, user=Depends(require_feature("team"))):
    out = _guard(teams.add_member, user["id"], str(body.email), body.role)
    accounts.log(user["id"], "team_member_added", body.role)   # or a seat request, for a partner awaiting approval
    return out


@router.patch("/team/members/{member_id}", dependencies=[Depends(billing_on)])
def team_role(member_id: int, body: RoleIn, user=Depends(require_feature("team"))):
    return _guard(teams.set_role, user["id"], member_id, body.role)


@router.delete("/team/members/{member_id}", dependencies=[Depends(billing_on)])
def team_remove(member_id: int, user=Depends(require_feature("team"))):
    out = _guard(teams.remove_member, user["id"], member_id)
    accounts.log(user["id"], "team_member_removed")
    return out


@router.delete("/team/requests/{member_id}", dependencies=[Depends(billing_on)])
def team_cancel_request(member_id: int, user=Depends(require_feature("team"))):
    """Withdraw a seat request still waiting for 9paisa approval of the person (decision D6)."""
    out = _guard(teams.cancel_request, user["id"], member_id)
    accounts.log(user["id"], "team_request_cancelled")
    return out


@router.put("/team/overage", dependencies=[Depends(billing_on)])
def team_overage(body: OverageIn, user=Depends(require_feature("team"))):
    """The user's own seat agrees (or stops agreeing) to paid usage beyond its allowance."""
    return _guard(teams.set_overage_opt_in, user["id"], body.opt_in)


@router.get("/invoices", dependencies=[Depends(billing_on)])
def invoices_list(user=Depends(require_feature("billing"))):
    return {"invoices": invoices.list_for(user["id"])}


@router.get("/invoices/{invoice_id}/pdf", dependencies=[Depends(billing_on)])
def invoice_pdf(invoice_id: int, user=Depends(require_feature("billing"))):
    inv = invoices.get_for(user["id"], invoice_id)
    if inv is None:
        raise HTTPException(404, "Invoice not found.")
    return _pdf_response(inv)


def _pdf_response(inv: dict) -> Response:
    name = inv["number"].replace("/", "-") + ".pdf"
    return Response(invoices.pdf(inv), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


# ------------------------------------------------------------------ plans and subscription
class PlanChoice(BaseModel):
    plan_id: int


class VerifyIn(BaseModel):
    checkout_id: str = Field(max_length=64)
    payload: Dict[str, str] = Field(default_factory=dict)


class MockPayIn(BaseModel):
    checkout_id: str = Field(max_length=64)
    outcome: Literal["success", "fail"] = "success"


@router.get("/plans", dependencies=[Depends(billing_on)])
def plans_list(_=Depends(require_feature("billing"))):
    return {"plans": billing.list_plans(), "provider": get_settings().payment_provider}


@router.get("/subscription", dependencies=[Depends(billing_on)])
def subscription_get(user=Depends(require_feature("billing"))):
    return billing.get_subscription(user["id"])


@router.post("/subscription/checkout", dependencies=[Depends(billing_on)])
def subscription_checkout(body: PlanChoice, user=Depends(require_feature("billing"))):
    client = _guard(billing.start_checkout, user, body.plan_id)
    accounts.log(user["id"], "checkout_started", f"plan {body.plan_id}")
    return {"checkout": client}


@router.post("/subscription/upgrade", dependencies=[Depends(billing_on)])
def subscription_upgrade(body: PlanChoice, user=Depends(require_feature("billing"))):
    client = _guard(billing.start_checkout, user, body.plan_id, "upgrade")
    accounts.log(user["id"], "checkout_started", f"upgrade to plan {body.plan_id}")
    return {"checkout": client}


@router.post("/subscription/trial", dependencies=[Depends(billing_on)])
def subscription_trial(body: PlanChoice, user=Depends(require_feature("billing"))):
    sub = _guard(billing.start_trial, user, body.plan_id)
    accounts.log(user["id"], "trial_started", sub["plan"]["name"])
    return {"subscription": sub}


@router.post("/subscription/verify", dependencies=[Depends(billing_on)])
def subscription_verify(body: VerifyIn, user=Depends(require_feature("billing"))):
    """The browser's checkout finished: the server confirms the payment with the provider before activating."""
    return _guard(billing.verify_checkout, user, body.checkout_id, body.payload)


@router.post("/subscription/downgrade", dependencies=[Depends(billing_on)])
def subscription_downgrade(body: PlanChoice, user=Depends(require_feature("billing"))):
    sub = _guard(billing.downgrade, user, body.plan_id)
    accounts.log(user["id"], "plan_downgrade_scheduled", f"plan {body.plan_id}")
    return {"subscription": sub}


@router.post("/subscription/cancel", dependencies=[Depends(billing_on)])
def subscription_cancel(user=Depends(require_feature("billing"))):
    sub = _guard(billing.cancel, user)
    accounts.log(user["id"], "subscription_canceled", sub["plan"]["name"])
    return {"subscription": sub}


@router.post("/subscription/mock/complete", dependencies=[Depends(billing_on)])
def subscription_mock_complete(body: MockPayIn, user=Depends(require_feature("billing"))):
    """Development only: finish a test checkout. Sends signed test webhooks through the normal webhook path."""
    if get_settings().app_env == "production":
        raise HTTPException(404, "Not found.")
    return _guard(billing.mock_complete, user, body.checkout_id, body.outcome)


# ------------------------------------------------------------------ provider webhooks
@router.post("/webhooks/payment")
async def payment_webhook(request: Request):
    """Signed events from the payment provider. Each event is applied once (idempotent by event id)."""
    body = await request.body()
    if len(body) > 512 * 1024:
        raise HTTPException(413, "Payload too large.")
    try:
        results = billing.handle_webhook(get_settings().payment_provider, dict(request.headers), body)
    except payments.SignatureError as e:
        raise HTTPException(400, str(e))
    except payments.PaymentError as e:
        raise HTTPException(503, str(e))
    except ValueError:
        raise HTTPException(400, "Malformed webhook payload.")
    return {"ok": True, "results": [{"event": r["event"], "status": r["status"]} for r in results]}


# ------------------------------------------------------------------ admin: billing and usage
class PlanIn(BaseModel):
    code: Optional[str] = Field(default=None, max_length=40)
    name: Optional[str] = Field(default=None, max_length=60)
    description: Optional[str] = Field(default=None, max_length=500)
    price: Optional[float] = Field(default=None, ge=0, le=10_000_000)
    currency: Optional[str] = Field(default=None, max_length=3)
    billing_interval: Optional[Literal["monthly", "yearly"]] = None
    token_limit: Optional[int] = Field(default=None, ge=0)
    allowed_models: Optional[List[str]] = None
    max_requests: Optional[int] = Field(default=None, ge=0)
    requests_per_minute: Optional[int] = Field(default=None, ge=1, le=10_000)
    max_concurrent: Optional[int] = Field(default=None, ge=1, le=100)
    max_context_tokens: Optional[int] = Field(default=None, ge=100)
    max_output_tokens: Optional[int] = Field(default=None, ge=50, le=100_000)
    rag_enabled: Optional[bool] = None
    max_file_mb: Optional[int] = Field(default=None, ge=0, le=1000)
    max_files_per_month: Optional[int] = Field(default=None, ge=0)
    allow_overage: Optional[bool] = None
    overage_price_per_1k: Optional[float] = Field(default=None, ge=0)
    max_overage_tokens: Optional[int] = Field(default=None, ge=0)
    trial_days: Optional[int] = Field(default=None, ge=0, le=365)
    features: Optional[List[str]] = None
    external_ids: Optional[Dict[str, str]] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    byok_allowed: Optional[bool] = None
    seats: Optional[int] = Field(default=None, ge=1, le=1000)
    ai_allowance: Optional[float] = Field(default=None, ge=0, le=10_000_000)   # rupees of AI cost per seat per period
    max_overage: Optional[float] = Field(default=None, ge=0, le=10_000_000)    # most a seat pays for overage a period
    voice_minutes: Optional[int] = Field(default=None, ge=0, le=100_000)      # per seat per period; 0 = no voice

    def values(self) -> dict:
        d = self.model_dump(exclude_none=True)
        if "price" in d:
            d["price_minor"] = round(d.pop("price") * 100)
        for k in ("ai_allowance", "max_overage"):
            if k in d:
                d[f"{k}_minor"] = round(d.pop(k) * 100)
        if "overage_price_per_1k" in d:
            d["overage_price_per_1k_minor"] = round(d.pop("overage_price_per_1k") * 100)
        if "currency" in d:
            d["currency"] = d["currency"].upper()
        return d


class PriceIn(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=120)
    input_per_1m: float = Field(ge=0)
    output_per_1m: float = Field(ge=0)
    currency: str = Field(default="USD", max_length=3)
    cached_input_per_1m: Optional[float] = Field(default=None, ge=0)
    per_call: Optional[float] = Field(default=None, ge=0)


class SettingsIn(BaseModel):
    warn_thresholds: Optional[List[int]] = None
    usd_to_inr: Optional[float] = None
    grace_days: Optional[int] = None
    near_limit_policy: Optional[Literal["block", "allow"]] = None
    anonymous_daily_tokens: Optional[int] = None
    anonymous_max_concurrent: Optional[int] = None
    byok_providers: Optional[Dict[str, Dict]] = None
    byok_daily_requests: Optional[int] = None
    byok_vision_fallback: Optional[Literal["app", "ocr"]] = None
    llm_budget_enabled: Optional[bool] = None
    llm_budget_monthly_inr: Optional[float] = None
    llm_budget_alerts: Optional[List[int]] = None
    gst_rate_pct: Optional[float] = None
    seller_legal_name: Optional[str] = None
    seller_gstin: Optional[str] = None
    seller_address: Optional[str] = None
    seller_state: Optional[str] = None
    sac_code: Optional[str] = None
    invoice_prefix: Optional[str] = None
    razorpay_fee_pct: Optional[float] = None
    fee_gst_pct: Optional[float] = None
    fixed_costs_monthly_inr: Optional[float] = None
    margin_target_pct: Optional[float] = None
    overage_enabled: Optional[bool] = None
    overage_multiplier: Optional[float] = None


class ChargePatch(BaseModel):
    status: Literal["due", "paid", "waived"]


@router.get("/admin/billing/overview")
def admin_overview(_=Depends(admin_user)):
    return usage.admin_overview()


@router.get("/admin/billing/daily")
def admin_daily(_=Depends(admin_user)):
    return usage.daily(None, "30d")


@router.get("/admin/billing/users")
def admin_billing_users(q: str = "", _=Depends(admin_user)):
    return {"users": usage.admin_users(q[:100])}


@router.get("/admin/billing/users/{user_id}")
def admin_billing_user(user_id: int, _=Depends(admin_user)):
    return _guard(usage.admin_user_detail, user_id)


@router.post("/admin/billing/users/{user_id}/plan")
def admin_assign_plan(user_id: int, body: PlanChoice, admin=Depends(admin_user)):
    before = usage.plan_for(user_id)["name"] if _user_exists(user_id) else None
    sub = _guard(billing.assign_plan, user_id, body.plan_id)
    accounts.log(admin["id"], "admin_assigned_plan", f"user {user_id}: {sub['plan']['name']}")
    billing.audit_log(admin["id"], "plan_assigned", f"user {user_id}", {"plan": before}, {"plan": sub["plan"]["name"]})
    return {"subscription": sub}


def _user_exists(user_id: int) -> bool:
    from app.services.db import read
    with read() as c:
        return c.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is not None


@router.get("/admin/billing/ledger")
def admin_ledger(user_id: Optional[int] = None, date_from: Optional[str] = None, date_to: Optional[str] = None,
                 model: Optional[str] = None, provider: Optional[str] = None, conversation_id: Optional[str] = None,
                 subscription_id: Optional[int] = None, feature: Optional[str] = None,
                 billed_to: Optional[Literal["plan", "user_key"]] = None, limit: int = 100,
                 offset: int = 0, _=Depends(admin_user)):
    return usage.history(user_id, admin=True, limit=limit, offset=offset, date_from=date_from, date_to=date_to,
                         model=model, provider=provider, conversation_id=conversation_id,
                         subscription_id=subscription_id, feature=feature, billed_to=billed_to)


@router.get("/admin/billing/plans")
def admin_plans(_=Depends(admin_user)):
    return {"plans": billing.list_plans(include_inactive=True, admin=True)}


@router.post("/admin/billing/plans")
def admin_plan_create(body: PlanIn, admin=Depends(admin_user)):
    plan = _guard(billing.save_plan, body.values())
    accounts.log(admin["id"], "admin_plan_saved", plan["name"])
    billing.audit_log(admin["id"], "plan_created", f"plan {plan['id']}", None, _plan_audit(plan))
    return {"plan": plan}


@router.put("/admin/billing/plans/{plan_id}")
def admin_plan_update(plan_id: int, body: PlanIn, admin=Depends(admin_user)):
    before = next((p for p in billing.list_plans(include_inactive=True, admin=True) if p["id"] == plan_id), None)
    plan = _guard(billing.save_plan, body.values(), plan_id)
    accounts.log(admin["id"], "admin_plan_saved", plan["name"])
    billing.audit_log(admin["id"], "plan_changed", f"plan {plan_id}", _plan_audit(before) if before else None,
                      _plan_audit(plan))
    return {"plan": plan}


def _plan_audit(p: dict) -> dict:
    return {k: p.get(k) for k in ("name", "price_minor", "seats", "ai_allowance_minor", "token_limit", "allow_overage",
                                  "max_overage_minor", "is_active", "is_default", "external_ids", "voice_minutes")}


@router.get("/admin/billing/prices")
def admin_prices(_=Depends(admin_user)):
    return {"prices": usage.list_prices()}


@router.post("/admin/billing/prices")
def admin_price_set(body: PriceIn, admin=Depends(admin_user)):
    p = _guard(usage.set_price, body.provider, body.model, body.input_per_1m, body.output_per_1m, body.currency,
               body.cached_input_per_1m, body.per_call, admin["id"])
    accounts.log(admin["id"], "admin_price_set", f"{body.provider}/{body.model}")
    return {"price": p}


@router.get("/admin/billing/settings")
def admin_settings(_=Depends(admin_user)):
    s = get_settings()
    return {"settings": billing.get_settings_all(), "provider": s.payment_provider,
            "models": sorted({model_for("fast"), model_for("smart"), model_for("rag")}),
            "mock_tools": s.app_env != "production" and s.payment_provider == "mock",
            "byok": {"enabled": s.byok_enabled, "openai_compatible": s.byok_openai_compatible,
                     "encryption_configured": bool(s.byok_encryption_key.strip()),
                     "providers": {n: p.label for n, p in providers.REGISTRY.items()}}}


@router.put("/admin/billing/settings")
def admin_settings_update(body: SettingsIn, admin=Depends(admin_user)):
    values = body.model_dump(exclude_none=True)
    before = billing.get_settings_all()
    out = _guard(billing.update_settings, values)
    accounts.log(admin["id"], "admin_billing_settings")
    changed = {k: out[k] for k in values if before.get(k) != out.get(k)}
    if changed:
        billing.audit_log(admin["id"], "settings_changed", "billing settings", {k: before.get(k) for k in changed}, changed)
    return {"settings": out}


class TermsIn(BaseModel):
    aggregator_share_pct: Optional[float] = None
    inhouse_share_pct: Optional[float] = None
    gst_rate_pct: Optional[float] = None
    tds_rate_pct: Optional[float] = None
    clawback_months: Optional[int] = None


@router.get("/admin/billing/sharing-terms")
def admin_terms(_=Depends(admin_user)):
    return {"terms": commercial.get_terms(), "labels": {k: v[0] for k, v in commercial.TERMS.items()}}


@router.put("/admin/billing/sharing-terms")
def admin_terms_update(body: TermsIn, admin=Depends(admin_user)):
    """Every field is sent; an empty (null) field clears that term."""
    try:
        out = commercial.update_terms(body.model_dump())
    except commercial.TermsError as e:
        raise HTTPException(400, str(e))
    accounts.log(admin["id"], "admin_sharing_terms")
    return {"terms": out}


@router.get("/admin/billing/payments")
def admin_payments(_=Depends(admin_user)):
    return {"payments": billing.admin_payments(), "charges": billing.admin_charges(),
            "webhooks": billing.admin_webhooks(50)}


@router.patch("/admin/billing/charges/{charge_id}")
def admin_charge_update(charge_id: int, body: ChargePatch, admin=Depends(admin_user)):
    ch = _guard(billing.set_charge_status, charge_id, body.status, admin["id"])
    accounts.log(admin["id"], "admin_charge_updated", f"charge {charge_id}: {body.status}")
    return {"charge": ch}


@router.post("/admin/billing/rebuild-totals")
def admin_rebuild_totals(admin=Depends(admin_user)):
    n = usage.rebuild_totals()
    accounts.log(admin["id"], "admin_rebuilt_usage_totals", f"{n} periods")
    return {"periods": n}


class MockEventIn(BaseModel):
    kind: Literal["renew", "fail", "cancel", "expire"]


@router.post("/admin/billing/mock/subscriptions/{subscription_id}")
def admin_mock_event(subscription_id: int, body: MockEventIn, _=Depends(admin_user)):
    """Development only: send a signed test webhook (renewal, failed payment, ...) for a test subscription."""
    if get_settings().app_env == "production":
        raise HTTPException(404, "Not found.")
    return {"results": _guard(billing.mock_event, subscription_id, body.kind)}


# ------------------------------------------------------------------ admin: profit, seats, invoices, audit
@router.get("/admin/billing/profit")
def admin_profit(date_from: Optional[str] = None, date_to: Optional[str] = None, plan_id: Optional[int] = None,
                 org_id: Optional[int] = None, provider: Optional[str] = None, model: Optional[str] = None,
                 _=Depends(admin_user)):
    return profit.report(date_from, date_to, plan_id, org_id, provider, model)


@router.get("/admin/billing/simulate")
def admin_simulate(seats_total: int = 50, _=Depends(admin_user)):
    """30 days for every active paid plan at median (50%) and full use of the allowance that fits the target."""
    plans = [{"name": p["name"], "price": p["price"], "seats": p["seats"]}
             for p in billing.list_plans(admin=True) if p["price"] > 0]
    return {"seats_total": seats_total,
            "rows": profit.simulate(plans, max(1, min(seats_total, 100000)), {"median (50%)": 0.5, "full": 1.0})}


class AdjustIn(BaseModel):
    amount: float = Field(ge=-1_000_000, le=1_000_000)          # rupees; negative takes allowance away
    reason: str = Field(min_length=3, max_length=300)


@router.post("/admin/billing/seats/{user_id}/adjust")
def admin_adjust_seat(user_id: int, body: AdjustIn, admin=Depends(admin_user)):
    return _guard(teams.adjust_allowance, admin["id"], user_id, round(body.amount * 100), body.reason)


@router.post("/admin/billing/charges/{charge_id}/collect")
def admin_collect_charge(charge_id: int, admin=Depends(admin_user)):
    return {"charge": _guard(billing.collect_charge, admin["id"], charge_id)}


@router.get("/admin/billing/invoices")
def admin_invoices(_=Depends(admin_user)):
    return {"invoices": invoices.admin_list()}


@router.get("/admin/billing/invoices/{invoice_id}/pdf")
def admin_invoice_pdf(invoice_id: int, _=Depends(admin_user)):
    inv = invoices.get_for(None, invoice_id, admin=True)
    if inv is None:
        raise HTTPException(404, "Invoice not found.")
    return _pdf_response(inv)


@router.get("/admin/billing/audit")
def admin_audit(action: Optional[str] = None, limit: int = 200, _=Depends(admin_user)):
    return {"entries": billing.audit_list(limit, action)}


@router.get("/admin/billing/orgs")
def admin_orgs(_=Depends(admin_user)):
    from app.services.db import read
    with read() as c:
        rows = c.execute("""SELECT o.id, o.name, o.owner_user_id, u.email AS owner_email,
                            (SELECT COUNT(*) FROM org_members m WHERE m.org_id=o.id AND m.status='active') members
                            FROM organisations o LEFT JOIN users u ON u.id=o.owner_user_id ORDER BY o.name""").fetchall()
    return {"orgs": [dict(r) for r in rows]}
