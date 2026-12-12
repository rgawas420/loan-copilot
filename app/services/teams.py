"""Teams: organisations, their members (seats) and per-seat allowance adjustments.

One subscription per organisation: it stays on the owner's user row (billing.py), and every active member uses the
owner's subscription. A user who never joined a team is an organisation of one: the organisation is created the
first time it is needed (ensure_org), so existing accounts migrate on their own.

    owner   pays, changes the plan, adds / removes members and admins
    admin   adds / removes members (never the owner or another admin's role), sees the team's usage
    member  uses a seat; sees only their own usage

Seats: a plan has `seats`. Members beyond the plan's seats (after a downgrade) keep their account and history but
cannot start AI requests until a seat is free; the owner and the earliest members keep theirs.

Each seat has its own allowance for the billing period (usage.py); an admin adjustment (seat_adjustments) adds to
or takes from one seat's allowance for one period, with a reason, and is written to the billing audit log.
Removing a member never deletes their usage history.

Seat requests (CHANNEL_PARTNER_AUDIT.md decision D6): a Channel Partner still waiting for 9paisa approval cannot hold
a seat. Adding one records a request instead (team_requests): it reserves a seat but gives nothing, the team page
shows "waiting for 9paisa approval", and the admin's review queue shows "wants to join team X". An admin's approval
seats them (join_on_approval); a rejection drops the request; the owner or a team admin can cancel it.
"""
from typing import List, Optional

from app.services.db import iso, now, read, transaction

ROLES = ("owner", "admin", "member")

SCHEMA = """
CREATE TABLE IF NOT EXISTS organisations(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    owner_user_id INTEGER NOT NULL UNIQUE, created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS org_members(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL, role TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
    overage_opt_in INTEGER NOT NULL DEFAULT 0, added_by INTEGER, created TEXT, removed TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS org_members_one_active ON org_members(user_id) WHERE status='active';
CREATE INDEX IF NOT EXISTS org_members_org ON org_members(org_id, status);
CREATE TABLE IF NOT EXISTS seat_adjustments(id INTEGER PRIMARY KEY AUTOINCREMENT, subscription_id INTEGER NOT NULL,
    period_start TEXT NOT NULL, user_id INTEGER NOT NULL, amount_minor INTEGER NOT NULL, reason TEXT NOT NULL,
    admin_id INTEGER, created TEXT);
CREATE INDEX IF NOT EXISTS seat_adjustments_seat ON seat_adjustments(subscription_id, period_start, user_id);
CREATE TABLE IF NOT EXISTS team_requests(id INTEGER PRIMARY KEY AUTOINCREMENT, org_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL UNIQUE, role TEXT NOT NULL, requested_by INTEGER, created TEXT);
"""


class TeamError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


# ------------------------------------------------------------------ lookups (inside the caller's transaction)
def membership(c, user_id: int) -> Optional[dict]:
    """The user's active membership with its organisation, or None (an organisation of one not created yet)."""
    r = c.execute("""SELECT m.*, o.name AS org_name, o.owner_user_id FROM org_members m
                     JOIN organisations o ON o.id=m.org_id WHERE m.user_id=? AND m.status='active'""",
                  (user_id,)).fetchone()
    return dict(r) if r else None


def payer_of(c, user_id: int) -> int:
    """Whose subscription this user's requests use: the organisation owner's (the user's own when solo)."""
    m = membership(c, user_id)
    return m["owner_user_id"] if m else user_id


def ensure_org(c, user_id: int) -> dict:
    """The user's membership, creating their organisation of one when they have none (needs a write transaction)."""
    m = membership(c, user_id)
    if m:
        return m
    t = iso(now())
    u = c.execute("SELECT name FROM users WHERE id=?", (user_id,)).fetchone()
    name = f"{(u['name'] if u else '') or 'My'} team".strip()
    org = c.execute("SELECT id FROM organisations WHERE owner_user_id=?", (user_id,)).fetchone()
    org_id = org["id"] if org else c.execute(
        "INSERT INTO organisations(name, owner_user_id, created, updated) VALUES (?,?,?,?) RETURNING id",
        (name[:80], user_id, t, t)).fetchone()[0]
    c.execute("INSERT INTO org_members(org_id, user_id, role, status, added_by, created) VALUES (?,?,?,?,?,?)",
              (org_id, user_id, "owner", "active", user_id, t))
    return membership(c, user_id)


def members(c, org_id: int) -> List[dict]:
    """Active members, owner first, then in the order they joined (the order seats are covered in)."""
    rows = c.execute("""SELECT m.user_id, m.role, m.overage_opt_in, m.created, u.name, u.email FROM org_members m
                        LEFT JOIN users u ON u.id=m.user_id WHERE m.org_id=? AND m.status='active'
                        ORDER BY CASE m.role WHEN 'owner' THEN 0 ELSE 1 END, m.id""", (org_id,)).fetchall()
    return [dict(r) for r in rows]


def requests(c, org_id: int) -> List[dict]:
    """Seat requests waiting for 9paisa approval of the person (decision D6), oldest first."""
    rows = c.execute("""SELECT r.user_id, r.role, r.created, u.name, u.email FROM team_requests r
                        LEFT JOIN users u ON u.id=r.user_id WHERE r.org_id=? ORDER BY r.id""", (org_id,)).fetchall()
    return [dict(r) for r in rows]


def seat_covered(c, user_id: int, seats: int) -> bool:
    """The user holds one of the plan's seats (the owner and the earliest members first)."""
    m = membership(c, user_id)
    if not m:
        return True                                   # solo: the owner's own seat
    order = [x["user_id"] for x in members(c, m["org_id"])]
    return user_id in order[:max(int(seats or 1), 1)]


def adjustment_minor(c, subscription_id: int, period_start: str, user_id: int) -> int:
    return int(c.execute("""SELECT COALESCE(SUM(amount_minor),0) FROM seat_adjustments
                            WHERE subscription_id=? AND period_start=? AND user_id=?""",
                         (subscription_id, period_start, user_id)).fetchone()[0])


def overage_opt_in(c, user_id: int) -> bool:
    m = membership(c, user_id)
    return bool(m and m["overage_opt_in"])


# ------------------------------------------------------------------ actions
def _actor(c, user_id: int) -> dict:
    return ensure_org(c, user_id)


def add_member(actor_id: int, email: str, role: str = "member") -> dict:
    """Owner or admin: give an existing account a seat in the team. The plan's seat count is the limit."""
    from app.services import billing
    if role not in ("admin", "member"):
        raise TeamError("Role must be admin or member.")
    with transaction() as c:
        me = _actor(c, actor_id)
        if me["role"] not in ("owner", "admin"):
            raise TeamError("Only the team owner or an admin can add members.", 403)
        if role == "admin" and me["role"] != "owner":
            raise TeamError("Only the team owner can add an admin.", 403)
        u = c.execute("SELECT * FROM users WHERE lower(email)=?", (email.strip().lower(),)).fetchone()
        if u is None or not u["active"]:
            raise TeamError("No active account with that email. Ask them to sign up first.", 404)
        from app.core import permissions
        waiting = permissions.effective_type(dict(u)) == permissions.PARTNER_PENDING     # decision D6
        if waiting and u["review_status"] == "rejected":
            raise TeamError("That Channel Partner application was not approved, so they cannot join a team.")
        if not waiting and not permissions.allowed(dict(u), "team"):   # a borrower's account is never a partner team's seat
            raise TeamError("That account is a General User account. Only Channel Partner accounts can join a team.")
        if u["id"] == actor_id:
            raise TeamError("You are already in this team.")
        req = c.execute("SELECT org_id FROM team_requests WHERE user_id=?", (u["id"],)).fetchone()
        if req:
            raise TeamError("They are already waiting to join your team." if req["org_id"] == me["org_id"]
                            else "They are waiting to join another team.")
        theirs = membership(c, u["id"])
        if theirs and theirs["org_id"] == me["org_id"]:
            raise TeamError("They are already in this team.")
        if theirs and (theirs["role"] != "owner" or len(members(c, theirs["org_id"])) > 1):
            raise TeamError("They belong to another team. They must leave it first.")
        own = billing.current(c, u["id"])
        if own["plan"]["price_minor"] > 0 and own["status"] in billing.LIVE and not own["is_trial"]:
            raise TeamError("They have their own paid plan. They must cancel it before joining a team.")
        sub = billing.current(c, me["owner_user_id"])
        seats = int(sub["plan"].get("seats") or 1)
        if len(members(c, me["org_id"])) + len(requests(c, me["org_id"])) >= seats:   # a request reserves its seat
            raise TeamError(f"All {seats} seat{'' if seats == 1 else 's'} of the {sub['plan']['name']} plan are in "
                            "use. Upgrade the plan or remove a member first.", 409)
        t = iso(now())
        if waiting:                                    # decision D6: a request, seated when 9paisa approves them
            c.execute("INSERT INTO team_requests(org_id, user_id, role, requested_by, created) VALUES (?,?,?,?,?)",
                      (me["org_id"], u["id"], role, actor_id, t))
            billing.audit(c, actor_id, "seat_requested", f"org {me['org_id']}", None,
                          {"user_id": u["id"], "email": u["email"], "role": role})
            return team_view_c(c, actor_id)
        if theirs:                                     # leave their own organisation of one
            c.execute("UPDATE org_members SET status='removed', removed=? WHERE user_id=? AND status='active'", (t, u["id"]))
        c.execute("INSERT INTO org_members(org_id, user_id, role, status, added_by, created) VALUES (?,?,?,?,?,?)",
                  (me["org_id"], u["id"], role, "active", actor_id, t))
        billing.audit(c, actor_id, "seat_added", f"org {me['org_id']}", None,
                      {"user_id": u["id"], "email": u["email"], "role": role})
        return team_view_c(c, actor_id)


def remove_member(actor_id: int, user_id: int) -> dict:
    """Owner or admin: free a seat. The member's usage history stays; they go back to their own (free) account."""
    from app.services import billing
    with transaction() as c:
        me = _actor(c, actor_id)
        target = membership(c, user_id)
        if target is None or target["org_id"] != me["org_id"]:
            raise TeamError("Not a member of your team.", 404)
        if target["role"] == "owner":
            raise TeamError("The owner cannot be removed.")
        if user_id != actor_id and (me["role"] not in ("owner", "admin") or
                                    (target["role"] == "admin" and me["role"] != "owner")):
            raise TeamError("You cannot remove this member.", 403)
        c.execute("UPDATE org_members SET status='removed', removed=? WHERE user_id=? AND status='active'",
                  (iso(now()), user_id))
        billing.audit(c, actor_id, "seat_removed", f"org {me['org_id']}", {"user_id": user_id, "role": target["role"]}, None)
        return team_view_c(c, actor_id)


def cancel_request(actor_id: int, user_id: int) -> dict:
    """Owner or team admin: withdraw a seat request that is waiting for 9paisa approval (decision D6)."""
    from app.services import billing
    with transaction() as c:
        me = _actor(c, actor_id)
        if me["role"] not in ("owner", "admin"):
            raise TeamError("Only the team owner or an admin can do this.", 403)
        r = c.execute("SELECT * FROM team_requests WHERE user_id=? AND org_id=?", (user_id, me["org_id"])).fetchone()
        if r is None:
            raise TeamError("No request for this person in your team.", 404)
        c.execute("DELETE FROM team_requests WHERE id=?", (r["id"],))
        billing.audit(c, actor_id, "seat_request_cancelled", f"org {me['org_id']}", {"user_id": user_id}, None)
        return team_view_c(c, actor_id)


def request_team(user_id: int) -> Optional[str]:
    """The name of the team a waiting Channel Partner was asked to join, or None."""
    with read() as c:
        r = c.execute("""SELECT o.name FROM team_requests r JOIN organisations o ON o.id=r.org_id
                         WHERE r.user_id=?""", (user_id,)).fetchone()
    return r["name"] if r else None


def join_on_approval(user_id: int) -> Optional[str]:
    """9paisa approved a Channel Partner: a waiting seat request becomes their seat (the seat was reserved when it was
    made; after a downgrade they join like any member beyond the plan's seats). Returns the team's name, or None."""
    from app.services import billing
    with transaction() as c:
        r = c.execute("SELECT * FROM team_requests WHERE user_id=?", (user_id,)).fetchone()
        if r is None:
            return None
        c.execute("DELETE FROM team_requests WHERE id=?", (r["id"],))
        org = c.execute("SELECT * FROM organisations WHERE id=?", (r["org_id"],)).fetchone()
        theirs = membership(c, user_id)
        if org is None or (theirs and (theirs["org_id"] == org["id"] or theirs["role"] != "owner"
                                       or len(members(c, theirs["org_id"])) > 1)):
            return None                                # the team is gone, or they are already in one
        t = iso(now())
        if theirs:                                     # leave their own organisation of one
            c.execute("UPDATE org_members SET status='removed', removed=? WHERE user_id=? AND status='active'", (t, user_id))
        c.execute("INSERT INTO org_members(org_id, user_id, role, status, added_by, created) VALUES (?,?,?,?,?,?)",
                  (org["id"], user_id, r["role"], "active", r["requested_by"], t))
        billing.audit(c, r["requested_by"], "seat_added", f"org {org['id']}", None,
                      {"user_id": user_id, "role": r["role"], "after_9paisa_approval": True})
        return org["name"]


def drop_request(user_id: int):
    """The person was rejected, or their account is being deleted: their seat request goes."""
    with transaction() as c:
        c.execute("DELETE FROM team_requests WHERE user_id=?", (user_id,))


def set_role(actor_id: int, user_id: int, role: str) -> dict:
    from app.services import billing
    if role not in ("admin", "member"):
        raise TeamError("Role must be admin or member.")
    with transaction() as c:
        me = _actor(c, actor_id)
        target = membership(c, user_id)
        if me["role"] != "owner":
            raise TeamError("Only the team owner can change roles.", 403)
        if target is None or target["org_id"] != me["org_id"] or target["role"] == "owner":
            raise TeamError("Not a member whose role can change.", 404)
        c.execute("UPDATE org_members SET role=? WHERE user_id=? AND status='active'", (role, user_id))
        billing.audit(c, actor_id, "seat_role", f"user {user_id}", {"role": target["role"]}, {"role": role})
        return team_view_c(c, actor_id)


def set_overage_opt_in(user_id: int, opt_in: bool) -> dict:
    """A seat agrees (or stops agreeing) to paid usage beyond its allowance, when the admin has enabled overage."""
    from app.services import billing
    with transaction() as c:
        cfg = billing.get_settings_all(c)
        if opt_in and not cfg.get("overage_enabled"):
            raise TeamError("Paid usage beyond the allowance is not available.", 409)
        m = ensure_org(c, user_id)
        c.execute("UPDATE org_members SET overage_opt_in=? WHERE user_id=? AND status='active'", (int(bool(opt_in)), user_id))
        billing.audit(c, user_id, "overage_opt_in", f"user {user_id}", {"opt_in": bool(m["overage_opt_in"])},
                      {"opt_in": bool(opt_in)})
        return team_view_c(c, user_id)


def adjust_allowance(admin_id: int, user_id: int, amount_minor: int, reason: str) -> dict:
    """Admin: add to (or take from) one seat's allowance for its current billing period."""
    from app.services import billing
    reason = (reason or "").strip()
    if not reason:
        raise TeamError("Give a reason for the adjustment.")
    if not amount_minor:
        raise TeamError("Enter an amount.")
    with transaction() as c:
        if c.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is None:
            raise TeamError("User not found.", 404)
        sub = billing.current(c, user_id)
        c.execute("""INSERT INTO seat_adjustments(subscription_id, period_start, user_id, amount_minor, reason, admin_id,
                     created) VALUES (?,?,?,?,?,?,?)""",
                  (sub["id"], sub["current_period_start"], user_id, int(amount_minor), reason[:300], admin_id, iso(now())))
        total = adjustment_minor(c, sub["id"], sub["current_period_start"], user_id)
        billing.audit(c, admin_id, "allowance_adjusted", f"user {user_id}", None,
                      {"amount_minor": int(amount_minor), "period_start": sub["current_period_start"],
                       "period_total_minor": total}, reason)
        return {"user_id": user_id, "period_start": sub["current_period_start"], "adjustment_total": total / 100}


# ------------------------------------------------------------------ views
def team_view_c(c, user_id: int) -> dict:
    """What a user sees of their team. Members see names and roles; owners and admins also see each seat's % used."""
    from app.services import billing, usage
    me = ensure_org(c, user_id)
    sub = billing.current(c, me["owner_user_id"])
    seats = int(sub["plan"].get("seats") or 1)
    lead = me["role"] in ("owner", "admin")
    rows = members(c, me["org_id"])
    out = []
    for i, m in enumerate(rows):
        row = {"user_id": m["user_id"], "name": m["name"], "email": m["email"], "role": m["role"],
               "joined": m["created"], "seat_covered": i < seats, "you": m["user_id"] == user_id}
        if lead or m["user_id"] == user_id:
            s = usage.seat_summary(c, sub, m["user_id"])
            row["percentage"] = s["percentage"]
        out.append(row)
    waiting = [{"user_id": r["user_id"], "name": r["name"], "email": r["email"], "role": r["role"],
                "requested": r["created"]} for r in requests(c, me["org_id"])] if lead else []
    return {"org": {"id": me["org_id"], "name": me["org_name"]}, "role": me["role"], "seats": seats,
            "used_seats": len(rows), "members": out, "waiting": waiting,
            "reserved_seats": len(requests(c, me["org_id"])), "can_manage": lead, "plan": sub["plan"]["name"],
            "overage_opt_in": bool(me["overage_opt_in"])}


def team_view(user_id: int) -> dict:
    with transaction() as c:
        return team_view_c(c, user_id)
