"""Revenue, cost and margin: the admin's profit report, and the plan economics behind prices and allowances.

Definitions (all in rupees, GST excluded from revenue):

    gross paid      = what customers paid (price + GST), from the payment provider
    GST collected   = the government's (invoices.py); never revenue
    payment fees    = gross paid x fee % x (1 + GST on the fee)          (billing settings)
    net revenue     = gross paid - GST - payment fees - refunds (ex GST)
    AI cost         = every metered model call and web search on the app's keys (usage ledger), at the INR rate
                      recorded on each row; partners' own keys excluded
    fixed costs     = the admin's monthly figure, pro-rated by days     (billing settings)
    gross profit    = net revenue - AI cost
    net profit      = gross profit - fixed costs
    gross margin %  = gross profit / net revenue x 100
    profit / cost   = net profit / (AI cost + fixed costs)               (the target "profit = 2 x cost" is 2.0)

Plan economics (plan_economics): a seat's total cost may be at most net revenue per seat x (1 - target margin); its
AI allowance is that ceiling minus its share of fixed costs. The hard limit stops a seat at its allowance, so the
margin holds even at full use.
"""
from datetime import timedelta
from typing import Dict, List, Optional

from app.services import billing
from app.services.db import iso, now, parse, transaction

DAYS_PER_MONTH = 30.4375


def _cfg(c=None) -> dict:
    cfg = billing.get_settings_all(c)
    return {"gst": float(cfg["gst_rate_pct"]) / 100, "fee": float(cfg["razorpay_fee_pct"]) / 100,
            "fee_gst": float(cfg["fee_gst_pct"]) / 100, "fixed": float(cfg["fixed_costs_monthly_inr"]),
            "target": float(cfg["margin_target_pct"]) / 100, "fx": float(cfg["usd_to_inr"]),
            "overage_multiplier": float(cfg["overage_multiplier"])}


def fee_on(gross_inr: float, cfg: dict) -> float:
    return gross_inr * cfg["fee"] * (1 + cfg["fee_gst"])


def plan_economics(price_inr: float, seats: int, cfg: dict, fixed_share_per_seat: float,
                   ai_cost_per_seat: Optional[float] = None) -> dict:
    """One plan for one month. price_inr: before GST. ai_cost_per_seat: actual AI cost a seat uses (None: the
    allowance that fits the target)."""
    seats = max(int(seats or 1), 1)
    gross = price_inr * (1 + cfg["gst"])
    fee = fee_on(gross, cfg)
    net = price_inr - fee
    per_seat = net / seats
    ceiling = per_seat * (1 - cfg["target"])
    allowance = max(ceiling - fixed_share_per_seat, 0)
    ai = allowance if ai_cost_per_seat is None else ai_cost_per_seat
    cost = (ai + fixed_share_per_seat) * seats
    profit = net - cost
    return {"price": round(price_inr, 2), "seats": seats, "customer_pays": round(gross, 2),
            "gst": round(gross - price_inr, 2), "payment_fee": round(fee, 2), "net_revenue": round(net, 2),
            "net_per_seat": round(per_seat, 2), "cost_ceiling_per_seat": round(ceiling, 2),
            "fixed_share_per_seat": round(fixed_share_per_seat, 2), "ai_allowance_per_seat": round(allowance, 2),
            "ai_cost_per_seat": round(ai, 2), "total_cost": round(cost, 2), "profit": round(profit, 2),
            "margin_pct": round(profit / net * 100, 1) if net else None,
            "profit_to_cost": round(profit / cost, 2) if cost else None,
            "meets_target": bool(net) and profit / net >= cfg["target"] - 1e-9}


def break_even(fixed_monthly: float, contribution_per_subscription: float) -> Optional[float]:
    """Subscriptions needed to cover the fixed costs (None when each subscription contributes nothing)."""
    return round(fixed_monthly / contribution_per_subscription, 1) if contribution_per_subscription > 0 else None


# ------------------------------------------------------------------ the admin report
def _range(date_from: Optional[str], date_to: Optional[str]):
    end = parse(date_to[:10] + "T00:00:00+00:00") + timedelta(days=1) if date_to else now() + timedelta(seconds=1)
    start = parse(date_from[:10] + "T00:00:00+00:00") if date_from else end.replace(day=1, hour=0, minute=0, second=0)
    return start, end


def report(date_from: Optional[str] = None, date_to: Optional[str] = None, plan_id: Optional[int] = None,
           org_id: Optional[int] = None, provider: Optional[str] = None, model: Optional[str] = None) -> dict:
    from app.services import teams, usage
    start, end = _range(date_from, date_to)
    days = max((end - start).total_seconds() / 86400, 1 / 24)
    s, e = iso(start), iso(end)
    with transaction() as c:
        cfg = _cfg(c)
        owners = None
        if org_id:
            o = c.execute("SELECT owner_user_id FROM organisations WHERE id=?", (org_id,)).fetchone()
            owners = [o["owner_user_id"]] if o else [-1]
        # ---- revenue (payments, GST from the invoices where issued)
        pw, pa = ["p.created>=? AND p.created<?"], [s, e]
        if plan_id:
            pw.append("s.plan_id=?"); pa.append(plan_id)
        if owners:
            pw.append("p.user_id=?"); pa.append(owners[0])
        pays = c.execute(f"""SELECT p.id, p.amount_minor, p.refunded_minor, p.status, i.taxable_minor, i.gst_rate
                             FROM payments p LEFT JOIN subscriptions s ON s.id=p.subscription_id
                             LEFT JOIN invoices i ON i.payment_id=p.id AND i.kind='invoice'
                             WHERE {' AND '.join(pw)}""", pa).fetchall()
        gross = refunds = gst = 0.0
        failed = 0
        for p in pays:
            if p["status"] == "failed":
                failed += 1
                continue
            amt, rate = p["amount_minor"] / 100, (p["gst_rate"] if p["gst_rate"] is not None else cfg["gst"] * 100)
            gross += amt
            gst += amt - (p["taxable_minor"] / 100 if p["taxable_minor"] is not None else amt * 100 / (100 + rate))
            refunds += (p["refunded_minor"] or 0) / 100 * 100 / (100 + rate)
        fees = fee_on(gross, cfg)
        net_revenue = gross - gst - fees - refunds
        # ---- AI cost (the app's keys only)
        lw, la = ["created>=? AND created<? AND billed_to='plan'"], [s, e]
        for col, val in (("plan_id", plan_id), ("org_id", org_id), ("provider", provider), ("model", model)):
            if val not in (None, ""):
                lw.append(f"{col}=?"); la.append(val)
        where = " AND ".join(lw)
        inr = "COALESCE(cost_inr, total_cost * ?)"
        tot = c.execute(f"SELECT COALESCE(SUM({inr}),0) cost, COUNT(*) calls, COUNT(DISTINCT user_id) users "
                        f"FROM usage_ledger WHERE {where}", (cfg["fx"], *la)).fetchone()
        by = lambda col: [dict(r) for r in c.execute(
            f"SELECT {col} AS k, ROUND(SUM({inr}),2) cost_inr, COUNT(*) calls FROM usage_ledger WHERE {where} "
            f"GROUP BY {col} ORDER BY cost_inr DESC LIMIT 25", (cfg["fx"], *la))]
        by_model = [dict(r) for r in c.execute(
            f"SELECT provider, model, ROUND(SUM({inr}),2) cost_inr, COUNT(*) calls FROM usage_ledger WHERE {where} "
            "GROUP BY provider, model ORDER BY cost_inr DESC", (cfg["fx"], *la))]
        top_users = [dict(r) for r in c.execute(
            f"""SELECT x.user_id, u.name, u.email, x.cost_inr, x.requests FROM
                (SELECT user_id, ROUND(SUM({inr}),2) cost_inr, COUNT(DISTINCT request_id) requests FROM usage_ledger
                 WHERE {where} GROUP BY user_id) x LEFT JOIN users u ON u.id=x.user_id
                ORDER BY x.cost_inr DESC LIMIT 10""", (cfg["fx"], *la))]
        top_requests = [dict(r) for r in c.execute(
            f"""SELECT request_id, MIN(created) created, MAX(user_id) user_id, MAX(feature) feature,
                ROUND(SUM({inr}),2) cost_inr, COUNT(*) calls FROM usage_ledger WHERE {where} AND request_id IS NOT NULL
                GROUP BY request_id ORDER BY cost_inr DESC LIMIT 10""", (cfg["fx"], *la))]
        by_feature, by_provider = by("feature"), by("provider")
        ai_cost = float(tot["cost"])
        fixed = cfg["fixed"] * days / DAYS_PER_MONTH
        gross_profit = net_revenue - ai_cost
        net_profit = gross_profit - fixed
        # ---- subscriptions, MRR and plans
        for u in c.execute("SELECT id FROM users").fetchall():
            billing.current(c, u["id"])                    # apply due renewals / expiries before counting
        subs = c.execute("""SELECT s.id, s.user_id, s.status, s.is_trial, s.current_period_start, s.payment_provider,
                            p.id AS plan_id, p.name, p.price_minor, p.billing_interval, p.seats, p.ai_allowance_minor,
                            p.max_overage_minor, p.currency FROM subscriptions s JOIN plans p ON p.id=s.plan_id
                            WHERE s.status IN ('trialing','active','past_due')""").fetchall()
        status_counts = {"active": 0, "trialing": 0, "past_due": 0}
        for r in subs:
            status_counts["trialing" if r["is_trial"] else r["status"]] = status_counts.get(
                "trialing" if r["is_trial"] else r["status"], 0) + 1
        status_counts["canceled_in_range"] = c.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE status IN ('canceled','expired') AND ended_at>=? AND ended_at<?",
            (s, e)).fetchone()[0]
        paid = [r for r in subs if r["price_minor"] > 0 and not r["is_trial"] and r["payment_provider"] not in ("none",)
                and (not plan_id or r["plan_id"] == plan_id) and (not owners or r["user_id"] in owners)]
        mrr = sum(r["price_minor"] / 100 / (12 if r["billing_interval"] == "yearly" else 1) for r in paid)
        month_ago = iso(now() - timedelta(days=30))
        run_rate = float(c.execute(f"SELECT COALESCE(SUM({inr}),0) FROM usage_ledger WHERE created>=? AND billed_to='plan'",
                                   (cfg["fx"], month_ago)).fetchone()[0])
        seat_count = 0
        plans_out: Dict[int, dict] = {}
        for r in paid:
            members = len(teams.members(c, teams.ensure_org(c, r["user_id"])["org_id"]))
            seat_count += members
            p = plans_out.setdefault(r["plan_id"], {"plan_id": r["plan_id"], "plan": r["name"], "subscriptions": 0,
                                                     "seats_in_use": 0, "mrr": 0.0, "ai_cost_30d": 0.0,
                                                     "price": r["price_minor"] / 100, "seats": r["seats"],
                                                     "ai_allowance_per_seat": (r["ai_allowance_minor"] or 0) / 100})
            p["subscriptions"] += 1
            p["seats_in_use"] += members
            p["mrr"] += r["price_minor"] / 100 / (12 if r["billing_interval"] == "yearly" else 1)
            p["ai_cost_30d"] += float(c.execute(f"SELECT COALESCE(SUM({inr}),0) FROM usage_ledger WHERE subscription_id=? "
                                                f"AND created>=? AND billed_to='plan'", (cfg["fx"], r["id"], month_ago)).fetchone()[0])
        fixed_share = cfg["fixed"] / seat_count if seat_count else cfg["fixed"]
        alerts = []
        plan_rows = []
        for p in plans_out.values():
            econ = plan_economics(p["price"], p["seats"], cfg, fixed_share)
            net = p["mrr"] - fee_on(p["mrr"] * (1 + cfg["gst"]), cfg)
            margin = (net - p["ai_cost_30d"]) / net * 100 if net else None
            row = {**p, "mrr": round(p["mrr"], 2), "ai_cost_30d": round(p["ai_cost_30d"], 2),
                   "net_revenue": round(net, 2), "gross_margin_pct": round(margin, 1) if margin is not None else None,
                   "cost_ceiling_per_seat": econ["cost_ceiling_per_seat"], "fits_allowance_per_seat": econ["ai_allowance_per_seat"]}
            plan_rows.append(row)
            if margin is not None and margin < cfg["target"] * 100:
                alerts.append({"level": "warn", "text": f"{p['plan']}: gross margin {margin:.1f}% is below the "
                                                         f"{cfg['target'] * 100:g}% target over the last 30 days."})
            if p["ai_allowance_per_seat"] > econ["ai_allowance_per_seat"] + 0.005:
                alerts.append({"level": "warn", "text": f"{p['plan']}: AI allowance ₹{p['ai_allowance_per_seat']:,.0f} per seat "
                                                         f"is above the ₹{econ['ai_allowance_per_seat']:,.0f} that fits the target "
                                                         f"with {seat_count} paying seats."})
        # ---- seats over their cost ceiling (current periods, AI-allowance plans)
        seats_out = []
        for r in paid:
            if not r["ai_allowance_minor"]:
                continue
            econ = plan_economics(r["price_minor"] / 100, r["seats"], cfg, fixed_share)
            for m in teams.members(c, teams.ensure_org(c, r["user_id"])["org_id"]):
                cost_ = usage.seat_used_uinr(c, r["id"], r["current_period_start"], m["user_id"]) / usage.UINR
                allow = usage.seat_allowance_uinr(c, {"id": r["id"], "current_period_start": r["current_period_start"],
                                                      "plan": dict(r)}, m["user_id"]) / usage.UINR
                row = {"user_id": m["user_id"], "name": m["name"], "email": m["email"], "plan": r["name"],
                       "cost_inr": round(cost_, 2), "allowance_inr": round(allow, 2),
                       "ceiling_inr": econ["cost_ceiling_per_seat"],
                       "percent_used": round(cost_ / allow * 100, 1) if allow else None}
                seats_out.append(row)
                if cost_ + econ["fixed_share_per_seat"] > econ["cost_ceiling_per_seat"]:
                    alerts.append({"level": "warn", "text": f"{m['email'] or m['user_id']}: this period's AI cost "
                                                             f"₹{cost_:,.2f} + fixed share exceeds the seat's ₹"
                                                             f"{econ['cost_ceiling_per_seat']:,.2f} ceiling."})
        seats_out.sort(key=lambda x: -x["cost_inr"])
        # ---- overage: what was charged vs the AI cost behind it
        ov = c.execute("""SELECT status, amount_minor, detail FROM charges WHERE kind='overage' AND created>=? AND created<?""",
                       (s, e)).fetchall()
        import json as _json
        ov_cost = sum(sum(x.get("eligible_cost_inr", 0) for x in (_json.loads(r["detail"]).get("seats", [])
                                                                  if r["detail"] else [])) for r in ov)
        ov_rev = sum(r["amount_minor"] for r in ov if r["status"] in ("paid", "billed")) / 100
        due = c.execute("SELECT COUNT(*), COALESCE(SUM(amount_minor),0) FROM charges WHERE status='due'").fetchone()
    net_mrr = mrr - fee_on(mrr * (1 + cfg["gst"]), cfg)
    contribution = (net_mrr - run_rate) / len(paid) if paid else 0
    projection = net_mrr - run_rate - cfg["fixed"]
    total_cost = ai_cost + fixed
    if net_revenue > 0 and gross_profit / net_revenue < cfg["target"]:
        alerts.insert(0, {"level": "bad", "text": f"Gross margin {gross_profit / net_revenue * 100:.1f}% is below the "
                                                 f"{cfg['target'] * 100:g}% target in this range."})
    return {
        "range": {"from": s, "to": e, "days": round(days, 1)},
        "settings": {"gst_rate_pct": cfg["gst"] * 100, "fee_pct": cfg["fee"] * 100, "fee_gst_pct": cfg["fee_gst"] * 100,
                     "fixed_costs_monthly_inr": cfg["fixed"], "margin_target_pct": cfg["target"] * 100,
                     "usd_to_inr": cfg["fx"]},
        "revenue": {"gross_paid": round(gross, 2), "gst_collected": round(gst, 2), "payment_fees": round(fees, 2),
                    "refunds_ex_gst": round(refunds, 2), "net_revenue": round(net_revenue, 2), "failed_payments": failed},
        "costs": {"ai": round(ai_cost, 2), "fixed_prorated": round(fixed, 2), "total": round(total_cost, 2),
                  "ai_calls": tot["calls"], "users": tot["users"]},
        "profit": {"gross": round(gross_profit, 2), "net": round(net_profit, 2),
                   "gross_margin_pct": round(gross_profit / net_revenue * 100, 1) if net_revenue else None,
                   "profit_to_cost": round(net_profit / total_cost, 2) if total_cost else None,
                   "target_profit_to_cost": round(cfg["target"] / (1 - cfg["target"]), 2) if cfg["target"] < 1 else None},
        "subscriptions": {**status_counts, "paying": len(paid), "seats_in_use": seat_count, "mrr": round(mrr, 2),
                          "net_mrr": round(net_mrr, 2)},
        "projection_next_month": {"net_mrr": round(net_mrr, 2), "ai_cost_run_rate": round(run_rate, 2),
                                  "fixed": cfg["fixed"], "net_profit": round(projection, 2)},
        "break_even_subscriptions": break_even(cfg["fixed"], contribution) if paid else None,
        "plans": sorted(plan_rows, key=lambda x: x["price"]),
        "by_model": by_model, "by_feature": by_feature, "by_provider": by_provider,
        "top_users": top_users, "top_requests": top_requests, "seats": seats_out[:50],
        "overage": {"revenue": round(ov_rev, 2), "ai_cost": round(ov_cost, 2), "charges": len(ov),
                    "due_count": due[0], "due_amount": due[1] / 100},
        "alerts": alerts,
    }


def simulate(plans: List[dict], seats_total: int, usage_levels: Dict[str, float], cfg: Optional[dict] = None) -> List[dict]:
    """A 30-day simulation per plan and usage level. plans: [{name, price, seats}]; usage_levels: {label: share of
    the fitting allowance a seat uses (1.0 = full allowance)}."""
    cfg = cfg or _cfg()
    fixed_share = cfg["fixed"] / max(seats_total, 1)
    out = []
    for p in plans:
        net = p["price"] - fee_on(p["price"] * (1 + cfg["gst"]), cfg)
        fit = max(net / max(int(p["seats"] or 1), 1) * (1 - cfg["target"]) - fixed_share, 0)   # unrounded allowance
        for label, share in usage_levels.items():
            r = plan_economics(p["price"], p["seats"], cfg, fixed_share, fit * share)
            out.append({"plan": p["name"], "usage": label, **r})
    return out
