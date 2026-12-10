"""Credit bureau providers behind one interface (PARTNER_TOOLS_PROMPT.md Stage 5), like app/services/payments.py.

A provider sends the customer the consent OTP, checks the OTP, and pulls the report. The CIBIL Check service
(app/services/cibil_check.py) decides when each step may happen (consent first, payment confirmed before the pull);
nothing here touches the database.

Providers:
  mock   Development and tests only (refused when APP_ENV=production). No network. The OTP is derived from the
         request reference (shown on screen in development); the report is made up from the PAN, the same every
         time. Test PANs: NOHIT1234X = no record found; FAILS1234X = the bureau call fails; NTCXX1234X = new to credit.
  (the real bureau / aggregator is added when the user signs one: TOOLS_AUDIT.md decision 1. Until its keys are
  set on the server, CIBIL_PROVIDER stays mock and production refuses to pull.)

A report is returned in one shape, whatever the bureau:
  {"score": int | None, "ntc": bool, "report_date": "YYYY-MM-DD", "bureau": str,
   "accounts": [{"type", "lender", "open": bool, "opened", "sanctioned", "balance", "overdue", "limit" (cards),
                 "dpd": [24 numbers, newest month first], "written_off": bool, "settled": bool}],
   "enquiries": [{"date", "lender", "purpose", "amount"}]}"""
import hashlib
import hmac
import random
import secrets
from datetime import date, timedelta
from typing import Optional

from app.core.config import get_settings


class BureauError(Exception):
    """The bureau could not be reached or refused the request: the customer is refunded."""


class NoHit(Exception):
    """The bureau has no record for these details: the customer is refunded (decision 4)."""


class Provider:
    name = ""

    def send_otp(self, mobile: str) -> dict:
        """Send the consent OTP to the customer's mobile. Returns {"ref": ...} (and "dev_code" for the mock)."""
        raise NotImplementedError

    def check_otp(self, ref: str, code: str) -> bool:
        raise NotImplementedError

    def pull(self, applicant: dict) -> dict:
        """The report for {"name", "pan", "dob", "mobile", "gender", "pin"}. Raises NoHit or BureauError."""
        raise NotImplementedError


_MOCK_SECRET = secrets.token_hex(16)
LOAN_TYPES = ["Home Loan", "Personal Loan", "Credit Card", "Auto Loan", "Consumer Durable", "Business Loan", "Gold Loan"]
LENDERS = ["HDFC Bank", "ICICI Bank", "Axis Bank", "SBI", "Bajaj Finserv", "Kotak Mahindra Bank", "IDFC First Bank",
           "Tata Capital"]


class MockProvider(Provider):
    name = "mock"

    @property
    def secret(self) -> str:
        return get_settings().mock_payment_secret or _MOCK_SECRET

    def _code(self, ref: str) -> str:
        return str(int(hmac.new(self.secret.encode(), ref.encode(), hashlib.sha256).hexdigest(), 16) % 1_000_000).zfill(6)

    def send_otp(self, mobile):
        ref = f"otp_mock_{secrets.token_hex(8)}"
        return {"ref": ref, "dev_code": self._code(ref)}

    def check_otp(self, ref, code):
        return bool(ref) and hmac.compare_digest(self._code(ref), (code or "").strip())

    def pull(self, applicant):
        pan = (applicant.get("pan") or "").upper()
        if pan.startswith("NOHIT"):
            raise NoHit("No record found at the bureau for these details.")
        if pan.startswith("FAILS"):
            raise BureauError("The bureau did not answer (test PAN).")
        today = date.today()
        if pan.startswith("NTCXX"):
            return {"score": None, "ntc": True, "report_date": today.isoformat(), "bureau": "Mock bureau",
                    "accounts": [], "enquiries": []}
        rnd = random.Random(int(hashlib.sha256(pan.encode()).hexdigest(), 16))
        score = rnd.randint(580, 860)
        bad = score < 700
        accounts = []
        for i in range(rnd.randint(2, 6)):
            kind = rnd.choice(LOAN_TYPES)
            is_open = rnd.random() < 0.65
            sanctioned = rnd.choice([50_000, 150_000, 300_000, 800_000, 2_500_000])
            dpd = [0] * 24
            if bad and rnd.random() < 0.6:
                for m in rnd.sample(range(24), rnd.randint(1, 4)):
                    dpd[m] = rnd.choice([15, 30, 60, 90])
            limit = sanctioned if kind == "Credit Card" else None
            balance = int(sanctioned * rnd.uniform(0.1, 0.9)) if is_open else 0
            accounts.append({
                "type": kind, "lender": rnd.choice(LENDERS), "open": is_open,
                "opened": (today - timedelta(days=rnd.randint(200, 2500))).isoformat(),
                "sanctioned": sanctioned, "balance": balance,
                "overdue": int(balance * 0.05) if is_open and bad and dpd[0] else 0, "limit": limit, "dpd": dpd,
                "written_off": bad and i == 0 and rnd.random() < 0.3, "settled": bad and i == 1 and rnd.random() < 0.3})
        enquiries = [{"date": (today - timedelta(days=rnd.randint(5, 360))).isoformat(), "lender": rnd.choice(LENDERS),
                      "purpose": rnd.choice(LOAN_TYPES), "amount": rnd.choice([100_000, 500_000, 1_000_000])}
                     for _ in range(rnd.randint(0, 7 if bad else 3))]
        return {"score": score, "ntc": False, "report_date": today.isoformat(), "bureau": "Mock bureau",
                "accounts": accounts, "enquiries": sorted(enquiries, key=lambda e: e["date"], reverse=True)}


def get_provider(name: Optional[str] = None) -> Provider:
    s = get_settings()
    name = (name or s.cibil_provider or "mock").lower()
    if name == "mock":
        if s.app_env == "production":
            raise BureauError("The test credit bureau cannot be used in production. A bureau partner must be set up "
                              "first (CIBIL_PROVIDER).")
        return MockProvider()
    raise BureauError(f"Unknown credit bureau provider: {name}")
