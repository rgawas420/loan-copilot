"""Admin > Tools settings (PARTNER_TOOLS_PROMPT.md Stage 6): each tool's switch, the FOIR calculator's default limit and
which account types see each tool, saved in the console over the .env values.

Readers ask here instead of reading get_settings() directly: get("tool_cibil") is the admin's saved value when there is
one, else the .env value (TOOLS_PAGE, TOOL_CALCULATORS, TOOL_KNOWLEDGE, TOOL_COMPANY_CATEGORY, TOOL_PINCODE,
TOOL_CIBIL, TOOL_FOIR_DEFAULT). access(feature) is the admin's account types for a tools_* permission, else None (the
built-in rule in app/core/permissions.py applies). The Settings object is never changed, so tests that set a value on
it and the golden-test autorun see exactly what they did before.

Saved values are read at most once per CACHE_TTL_S per process; a save here applies in this process at once and in the
others within that time. A database problem never breaks a request: the .env values apply."""
import json
import logging
import threading
import time
from typing import Dict, FrozenSet, Optional

from app.core.config import get_settings
from app.services.db import read, transaction

log = logging.getLogger(__name__)

OFF_ON = ("off", "on")
OFF_ADMIN_ON = ("off", "admin", "on")
# key -> its choices. tools_page and the calculators have no admin preview (nothing to approve first).
SWITCHES: Dict[str, tuple] = {
    "tools_page": OFF_ON,
    "tool_calculators": OFF_ON,
    "tool_knowledge": OFF_ADMIN_ON,
    "tool_company_category": OFF_ADMIN_ON,
    "tool_pincode": OFF_ADMIN_ON,
    "tool_cibil": OFF_ADMIN_ON,
}
FOIR_KEY = "tool_foir_default"
FOIR_RANGE = (0.20, 0.90)                     # the calculator's default FOIR limit, as a fraction
ACCESS_KEY = "access"
# tools_* permission -> the switch it belongs to (for the console's table)
TOOL_FEATURES = {
    "tools_calculators": "tool_calculators",
    "tools_knowledge": "tool_knowledge",
    "tools_company": "tool_company_category",
    "tools_pincode": "tool_pincode",
    "tools_cibil": "tool_cibil",
}
ACCOUNT_TYPES = ("partner", "customer", "banker")      # banker: an approved Banking Partner (BANKING_PARTNER)
CACHE_TTL_S = 5.0
_SCHEMA = "CREATE TABLE IF NOT EXISTS tool_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);"

_lock = threading.Lock()
_cache: dict = {"at": -1e9, "values": {}}


class ToolSettingsError(Exception):
    pass


def init_db() -> None:
    with read() as c:
        c.executescript(_SCHEMA)


def _load() -> dict:
    with read() as c:
        c.executescript(_SCHEMA)
        return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM tool_settings")}


def stored(fresh: bool = False) -> dict:
    """The admin's saved values (cached for CACHE_TTL_S). {} when the table cannot be read."""
    with _lock:
        if not fresh and time.monotonic() - _cache["at"] < CACHE_TTL_S:
            return _cache["values"]
    try:
        values = _load()
    except Exception:                                      # noqa: BLE001 - the .env values apply
        log.exception("Tools settings could not be read")
        values = {}
    with _lock:
        _cache.update(at=time.monotonic(), values=values)
    return values


def forget_cache() -> None:
    with _lock:
        _cache.update(at=-1e9, values={})


def env_value(key: str):
    return getattr(get_settings(), key)


def get(key: str):
    """The value in force: the admin's saved one, else the .env value."""
    s = stored()
    return s[key] if key in s else env_value(key)


def foir_default() -> float:
    try:
        v = float(get(FOIR_KEY))
    except (TypeError, ValueError):
        return 0.50
    lo, hi = FOIR_RANGE
    return v if lo <= v <= hi else 0.50


def access(feature: str) -> Optional[FrozenSet[str]]:
    """The account types an admin chose for a tools_* permission, or None (use the built-in rule)."""
    if feature not in TOOL_FEATURES:
        return None
    kinds = (stored().get(ACCESS_KEY) or {}).get(feature)
    return frozenset(kinds) if isinstance(kinds, list) else None


# ------------------------------------------------------------------ the console
def _clean_switch(key: str, v) -> str:
    v = str(v or "").strip().lower()
    if v not in SWITCHES[key]:
        raise ToolSettingsError(f"{key} must be one of: {', '.join(SWITCHES[key])}.")
    return v


def _clean_foir(v) -> float:
    """Typed as a percentage (50) or a fraction (0.5)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ToolSettingsError("The default FOIR limit must be a number, such as 50.")
    if v != v:
        raise ToolSettingsError("The default FOIR limit must be a number, such as 50.")
    if v > 1:
        v = v / 100
    lo, hi = FOIR_RANGE
    if not lo <= v <= hi:
        raise ToolSettingsError(f"The default FOIR limit must be between {lo * 100:g}% and {hi * 100:g}%.")
    return round(v, 4)


def _clean_access(v) -> dict:
    if not isinstance(v, dict):
        raise ToolSettingsError("access must map each tool to its account types.")
    out = {}
    for feature, kinds in v.items():
        if feature not in TOOL_FEATURES:
            raise ToolSettingsError(f"Unknown tool: {feature}.")
        if kinds is None:                                  # back to the built-in rule
            continue
        if not isinstance(kinds, list) or any(k not in ACCOUNT_TYPES for k in kinds):
            raise ToolSettingsError(f"{feature}: account types must be among {', '.join(ACCOUNT_TYPES)}.")
        out[feature] = sorted(set(kinds))
    return out


def update(values: dict) -> dict:
    """Validate and save an admin's changes (all or nothing). access is merged per tool: a tool given as null goes back
    to the built-in rule; tools not named keep their saved choice."""
    clean = {}
    for k, v in (values or {}).items():
        if k in SWITCHES:
            clean[k] = _clean_switch(k, v)
        elif k == FOIR_KEY:
            clean[k] = _clean_foir(v)
        elif k == ACCESS_KEY:
            given = v if isinstance(v, dict) else None
            if given is None:
                raise ToolSettingsError("access must map each tool to its account types.")
            merged = {**(stored(fresh=True).get(ACCESS_KEY) or {})}
            for feature in given:
                merged.pop(feature, None)
            merged.update(_clean_access(given))
            clean[k] = merged
        else:
            raise ToolSettingsError(f"Unknown setting: {k}.")
    if clean:
        init_db()
        with transaction() as c:
            for k, v in clean.items():
                c.execute("INSERT INTO tool_settings(key, value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
    forget_cache()
    return view()


def reset() -> dict:
    """Forget every saved value: the .env values and the built-in access rules apply again."""
    init_db()
    with transaction() as c:
        c.execute("DELETE FROM tool_settings")
    forget_cache()
    return view()


def view() -> dict:
    """What the console shows: values in force, the .env values, what is saved, and each tool's account types."""
    from app.core import permissions
    s = stored(fresh=True)
    keys = list(SWITCHES) + [FOIR_KEY]
    saved_access = s.get(ACCESS_KEY) or {}
    return {
        "settings": {k: get(k) for k in keys},
        "defaults": {k: env_value(k) for k in keys},
        "saved": sorted(k for k in keys if k in s),
        "choices": {k: list(v) for k, v in SWITCHES.items()},
        "foir_range": [FOIR_RANGE[0] * 100, FOIR_RANGE[1] * 100],
        "access": {f: sorted(access(f) or permissions.FEATURES[f]) for f in TOOL_FEATURES},
        "access_defaults": {f: sorted(permissions.FEATURES[f]) for f in TOOL_FEATURES},
        "access_saved": sorted(saved_access),
        "tool_switch": dict(TOOL_FEATURES),
        "account_types_on": permissions.enabled(),
    }
