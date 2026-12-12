"""Channel Partner approval, stage 5: every label on the applicant and General User screens of this plan has a Hindi
and a Marathi entry (DRAFT, reviewed with the rest), so a Hindi partner never sees half an English page. Reads the
source with a plain pattern: t("...") and tr("...") literals."""
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "frontend" / "src"
SCREENS = ["components/PartnerApplication.jsx", "components/AccountNotices.jsx"]
VARIABLE = [                                   # passed to t() as values, not literals
    "Under review", "Changes requested", "Rejected", "Approved",
    "The 9paisa team is checking your details. This usually takes one or two working days. We will email you when "
    "your account is approved; partner features open then.",
    "The 9paisa team needs a few changes before approving. Update your details below and send them again.",
    "Your application was not approved. You can ask the 9paisa team about it through Help & Support.",
    "Mobile number", "10-digit mobile number", "PIN code", "City", "State", "Firm or business name", "Referred by",
    "optional", "Filled from the PIN code. Correct it if needed.", "PIN code not found: type your city and state.",
    "General User", "Channel Partner", "Channel Partner (applied)", "Become a Channel Partner",
    "Handle your customers' loans with 9paisa",
]


def _keys(lang):
    text = (SRC / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
    return {k.replace('\\"', '"') for k in re.findall(r'^\s*"((?:[^"\\]|\\.)*)":', text, re.M)}


def _labels():
    out = set(VARIABLE)
    for f in SCREENS:
        out |= set(re.findall(r'\b(?:t|tr)\(\s*"((?:[^"\\]|\\.)*)"', (SRC / f).read_text(encoding="utf-8")))
    return out


@pytest.mark.parametrize("lang", ["hi", "mr"])
def test_every_partner_screen_label_is_translated(lang):
    assert sorted(_labels() - _keys(lang)) == []


def test_the_two_catalogues_have_the_same_entries():
    assert _keys("hi") == _keys("mr")
