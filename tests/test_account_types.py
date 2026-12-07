"""Account types (AUTH_ROLES_AUDIT.md, stage 1): partner / customer stored apart from the staff role."""
import sqlite3
import uuid

import pytest

from app.services import accounts


def _email(tag="p"):
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


def test_old_database_gets_the_column_and_every_existing_account_is_a_partner(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:              # the users table as it was before account types
        c.executescript("""
            CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', active INTEGER NOT NULL DEFAULT 1,
                created TEXT, last_login TEXT, google_sub TEXT);
            INSERT INTO users(email,name,password_hash,role) VALUES ('a@x.in','A','h','user'), ('b@x.in','B','h','admin'),
                ('c@x.in','C','h','support_manager');
        """)

    def conn():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(accounts, "_conn", conn)
    accounts.init_db()
    accounts.init_db()                            # safe to run again (every start-up runs it)
    with conn() as c:
        rows = c.execute("SELECT email, role, account_type FROM users ORDER BY id").fetchall()
    assert [(r["role"], r["account_type"]) for r in rows] == [("user", "partner"), ("admin", "partner"),
                                                              ("support_manager", "partner")]
    with conn() as c:
        assert accounts.public_user(c.execute("SELECT * FROM users LIMIT 1").fetchone())["account_type"] == "partner"


def test_sign_up_without_a_choice_is_a_partner_and_with_one_keeps_it():
    assert accounts.register(_email(), "Ravi", "correct-horse")["account_type"] == "partner"
    u = accounts.register(_email("c"), "Meena", "correct-horse", "customer")
    assert u["account_type"] == "customer" and u["role"] in ("user", "admin")
    assert accounts.get_user(u["id"])["account_type"] == "customer"
    with pytest.raises(accounts.AccountError, match="partner or customer"):
        accounts.register(_email(), "X", "correct-horse", "admin")


def test_google_sign_up_takes_the_chosen_type_and_never_changes_an_existing_account():
    sub, email = uuid.uuid4().hex, _email("g")
    user, created = accounts.google_login(sub, email, "Gita", True, "customer")
    assert created and user["account_type"] == "customer"
    again, created = accounts.google_login(sub, email, "Gita", True, "partner")      # a later login's choice is ignored
    assert not created and again["account_type"] == "customer"

    old = accounts.register(_email("o"), "Old", "correct-horse")                     # linked by email: keeps its type
    linked, created = accounts.google_login(uuid.uuid4().hex, old["email"], "Old", True, "customer")
    assert not created and linked["account_type"] == "partner"


def test_admin_changes_the_type_and_it_applies_on_the_next_request():
    u = accounts.register(_email(), "Sam", "correct-horse")
    token = accounts.create_session(u["id"])
    changed = accounts.update_user(u["id"], -1, kind="customer")
    assert changed["account_type"] == "customer" and changed["role"] == u["role"]
    assert accounts.session_user(token)["account_type"] == "customer"                # same session, new type
    with pytest.raises(accounts.AccountError, match="partner or customer"):
        accounts.update_user(u["id"], -1, kind="borrower")
    assert accounts.get_user(u["id"])["account_type"] == "customer"


def test_the_type_does_not_touch_staff_roles_or_the_last_admin_guard():
    a = accounts.register(_email("a"), "Adm", "correct-horse")
    accounts.update_user(a["id"], -1, role="admin")
    staff = accounts.update_user(a["id"], -1, kind="customer")
    assert staff["role"] == "admin" and staff["account_type"] == "customer"
    with pytest.raises(accounts.AccountError, match="your own admin access"):
        accounts.update_user(a["id"], a["id"], role="user", kind="partner")
    assert accounts.get_user(a["id"])["account_type"] == "customer"                  # nothing changed on refusal


def test_admin_list_shows_the_type():
    u = accounts.register(_email("l"), "Lata", "correct-horse", "customer")
    listed = next(x for x in accounts.list_users() if x["id"] == u["id"])
    assert listed["account_type"] == "customer"
