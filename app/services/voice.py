"""Voice: speech to text and text to speech around the existing answer paths (VOICE_ASSISTANT_PROMPT.md).

Voice is a way in and a way out, never a second brain. A transcript goes to the same endpoints a typed message does;
this module only listens, speaks, and meters both. It writes no answer and calls no language model.

Switch      VOICE_ASSISTANT=off|on, and VOICE_ASSISTANT_ONLY (empty = everyone, "admins", or emails) for the rollout.
Providers   speech to text: Groq Whisper large-v3 (never turbo: VOICE_ASSISTANT_AUDIT.md 3a), Sarvam as fallback.
            text to speech: Sarvam Bulbul; "browser" (or no Sarvam key, or a Sarvam failure) tells the app to use
            the device's own voice, which costs nothing and is metered as nothing.
Keys        always the app's own, also for BYOK users (decision 3). The browser never sees a provider key: audio
            comes to this server, which calls the provider.
Money       each call is a ledger row (usage.record with cost_usd, units, unit) under feature "voice": it counts in
            the monthly AI budget and in a seat's rupee allowance like any model call, and adds no tokens.
Minutes     the plan's voice_minutes per seat per billing period (0 = no voice), when plan limits are on: audio
            heard, plus speech spoken by the paid voice (characters / TTS_CHARS_PER_SECOND).
Privacy     audio is held in memory for the call only and never stored or logged; transcripts are never logged here.

Admission is a check, not a reservation: a voice call costs paise (a long reply about Rs 1.35), so a few calls in
flight when the budget or the minutes run out can end slightly over, as a running answer can (spend.py)."""
import base64
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import List, Optional

import httpx

from app.core.config import get_settings
from app.services import billing, spend, teams, usage
from app.services.db import transaction

log = logging.getLogger(__name__)

FEATURE = "voice"
STT_UNIT, TTS_UNIT = "audio_s", "chars"
TTS_CHARS_PER_SECOND = 15            # about how fast Indian-English speech runs, for minutes spoken
GROQ_MIN_BILLED_S = 10               # Groq bills every transcription for at least 10 seconds
TIMEOUT_S = 20
# The words the partner is most likely to say, and how to write them (Whisper prompt / Sarvam keyterms)
LOAN_TERMS = ["CIBIL", "FOIR", "EMI", "LAP", "LTV", "ABB", "DSCR", "lakh", "crore", "PIN code", "balance transfer",
              "top-up", "salaried", "self-employed", "proprietorship", "ITR", "GST", "home loan", "Bajaj"]
WHISPER_PROMPT = ("Indian loan conversation, English and Hinglish in Roman script. Amounts are in rupees: lakh, "
                  "crore, hazaar. Terms: " + ", ".join(LOAN_TERMS) + ".")
# MULTILINGUAL Stage 6: a chat in Hindi or Marathi (Devanagari) is heard in that language, so the transcript comes back
# in Devanagari; a chat in English letters (English, Hinglish, Marathi-English) is heard as before (Roman script).
WHISPER_LANGUAGE = {"hi": "hi", "mr": "mr"}
WHISPER_PROMPTS = {
    "hi": "भारतीय लोन की बातचीत। रकम रुपये में: लाख, करोड़, हज़ार। शब्द: EMI, CIBIL, ROI, FOIR, LTV, LAP, ITR, GST।",
    "mr": "भारतीय कर्जाबद्दल संभाषण. रक्कम रुपयांमध्ये: लाख, कोटी, हजार. शब्द: EMI, CIBIL, ROI, FOIR, LTV, LAP, ITR, GST.",
}
SARVAM_LANGUAGE = {"hi": "hi-IN", "mr": "mr-IN"}


class VoiceError(Exception):
    """Refused or failed: status is the HTTP status, code is machine-readable, str() is the message for the user."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message}


UNAVAILABLE = "Voice is not available right now. Type your message instead."


# ------------------------------------------------------------------ switch
def _refresh() -> None:
    """Admin > AI Intelligence > Voice: the console's values over .env (at most once per few seconds)."""
    from app.services import voice_admin
    voice_admin.refresh()


def _audit(kind: str, user: Optional[dict] = None, **kw) -> None:
    from app.services import voice_admin
    voice_admin.event(kind, (user or {}).get("id"), **kw)


def is_on() -> bool:
    _refresh()
    return (get_settings().voice_assistant or "").strip().lower() == "on"


def allowed(user: Optional[dict]) -> bool:
    """Voice for this account: the switch is on and VOICE_ASSISTANT_ONLY lets them in."""
    if not is_on() or not user:
        return False
    from app.core import permissions
    if not permissions.allowed(user, "voice"):                # never a Banking Partner (app/core/permissions.py)
        return False
    only = (get_settings().voice_assistant_only or "").strip().lower()
    if not only:
        return True
    if only == "admins":
        return user.get("role") == "admin"
    return (user.get("email") or "").strip().lower() in {e.strip() for e in only.split(",") if e.strip()}


def speakers() -> List[str]:
    return [s.strip() for s in (get_settings().voice_tts_speakers or "").split(",") if s.strip()]


def premium_voice() -> bool:
    """The paid voice can be used: Sarvam is the text-to-speech provider and its key is set."""
    s = get_settings()
    return s.voice_tts_provider.strip().lower() == "sarvam" and bool(s.sarvam_api_key)


# ------------------------------------------------------------------ minutes and admission
def _seconds_used(c, sub_id: int, period_start: str, user_id: int) -> float:
    """Voice seconds this seat used in the period: audio heard plus paid speech spoken."""
    rows = c.execute("""SELECT unit, COALESCE(SUM(units), 0) n FROM usage_ledger WHERE feature=? AND user_id=?
                        AND subscription_id=? AND billing_period_start=? AND billed_to='plan' GROUP BY unit""",
                     (FEATURE, user_id, sub_id, period_start)).fetchall()
    by = {r["unit"]: float(r["n"]) for r in rows}
    return by.get(STT_UNIT, 0.0) + by.get(TTS_UNIT, 0.0) / TTS_CHARS_PER_SECOND


def status(user: dict) -> dict:
    """What the app needs to show the microphone and the voice choice, and the minutes left (None: no limit)."""
    s = get_settings()
    with transaction() as c:                 # current() may create or renew the subscription
        sub = billing.current(c, user["id"])
        plan = sub["plan"]
        minutes = int(plan.get("voice_minutes") or 0) if s.limits_on else None
        used = _seconds_used(c, sub["id"], sub["current_period_start"], user["id"])
    return {"enabled": True, "premium_voice": premium_voice(), "speakers": speakers() if premium_voice() else [],
            "default_speaker": (speakers() or [None])[0] if premium_voice() else None,
            "minutes": minutes, "used_seconds": round(used, 1),
            "left_seconds": None if minutes is None else max(0, round(minutes * 60 - used, 1)),
            "in_plan": minutes is None or minutes > 0, "max_seconds": s.voice_max_seconds,
            "tts_max_chars": s.voice_tts_max_chars, "v2": v2_on(),
            "prefs": _prefs(user["id"]) if v2_on() else None,
            # v2 stage 6 (Admin > Voice): the longest session, and whether hands-free may be used at all
            "max_session_s": int(s.voice_max_session_min) * 60 if v2_on() else 0,
            "hands_free_allowed": bool(s.voice_hands_free_allowed) if v2_on() else True}


def _prefs(user_id: int) -> dict:
    from app.services import voice_prefs
    return voice_prefs.get(user_id)


def v2_on() -> bool:
    """Voice v2's screen and controls (VOICE_V2_PLAN.md); off = v1 exactly."""
    _refresh()
    return get_settings().voice_v2.strip().lower() == "on"


def _admit_audited(user: dict, estimate_inr: float) -> usage.Reservation:
    """admit(), with a refusal by a limit (plan, minutes, seat, allowance, budget) written to the voice audit."""
    try:
        return admit(user, estimate_inr)
    except (VoiceError, usage.QuotaError) as e:
        if getattr(e, "status", None) == 402:
            _audit("limit_refused", user, detail=getattr(e, "code", "") or "")
        raise


def admit(user: dict, estimate_inr: float) -> usage.Reservation:
    """Check that this seat may use voice now and that the call fits the month's AI budget. Returns the
    reservation-shaped ticket that record() bills to (no ai_requests row: nothing is held). Raises VoiceError or
    usage.QuotaError (the AI budget, the seat's allowance), as the chats do."""
    s = get_settings()
    if not allowed(user):
        raise VoiceError(404, "voice_off", "Voice is not enabled.")
    with transaction() as c:
        sub = billing.current(c, user["id"])
        plan = sub["plan"]
        period = (sub["id"], sub["current_period_start"])
        if s.limits_on:
            minutes = int(plan.get("voice_minutes") or 0)
            if minutes <= 0:
                raise VoiceError(402, "voice_not_in_plan", f"Voice is not included in the {plan['name']} plan.")
            if _seconds_used(c, *period, user["id"]) >= minutes * 60:
                raise VoiceError(402, "voice_minutes_used", f"You have used all {minutes:,} voice minutes in this "
                                 "billing period. You can keep typing.")
            if not teams.seat_covered(c, user["id"], plan["seats"]):
                raise usage.QuotaError(402, "seat_not_covered", f"Your team's {plan['name']} plan has no free seat "
                                       "for you. Ask the team owner to upgrade the plan or free a seat.")
            if plan.get("ai_allowance_minor"):
                allowance = usage.seat_allowance_uinr(c, sub, user["id"])
                if usage.seat_used_uinr(c, *period, user["id"]) >= allowance:
                    raise usage.QuotaError(402, "quota_exceeded", "You've used your full AI allowance for this "
                                           "billing period.")
        spend.admit(c, estimate_inr)              # raises QuotaError ai_budget_reached; holds nothing
        org_id = teams.ensure_org(c, user["id"])["org_id"]
        ai_mode = bool(plan.get("ai_allowance_minor"))
        return usage.Reservation(f"voice-{secrets.token_hex(10)}", user["id"], FEATURE, 0, sub["id"], plan,
                                 sub["current_period_start"], sub["current_period_end"], org_id=org_id, ai_mode=ai_mode,
                                 allowance_uinr=usage.seat_allowance_uinr(c, sub, user["id"]) if ai_mode else 0)


def _fx() -> float:
    return spend.config()["usd_to_inr"]


def _record(ticket: usage.Reservation, purpose: str, provider: str, model: str, cost_usd: float, units: float,
            unit: str) -> dict:
    return usage.record(ticket, provider=provider, model=model, input_tokens=0, output_tokens=0, purpose=purpose,
                        cost_usd=cost_usd, units=round(units, 2), unit=unit, billed_to=usage.PLAN)


# ------------------------------------------------------------------ providers (patched in tests: no network there)
_http: Optional[httpx.Client] = None


def _groq_key() -> str:
    s = get_settings()
    return s.voice_groq_api_key or s.groq_api_key


def _client() -> httpx.Client:
    """One pooled client: each utterance reuses the open connection instead of a new TLS handshake (thread-safe)."""
    global _http
    if _http is None:
        _http = httpx.Client(timeout=TIMEOUT_S)
    return _http


def groq_transcribe(audio: bytes, filename: str, content_type: str, language: Optional[str] = None) -> tuple:
    """(text, seconds) from Groq Whisper; seconds is the audio's length as Groq measured it. language: the chat's
    (MULTILINGUAL): Hindi / Marathi chats are heard in that language."""
    s = get_settings()
    key = _groq_key()
    if not key:
        raise RuntimeError("no Groq key")
    r = _client().post(s.voice_groq_base_url.rstrip("/") + "/audio/transcriptions",
                   headers={"Authorization": f"Bearer {key}"},
                   files={"file": (filename, audio, content_type)},
                   data={"model": s.voice_stt_model, "language": WHISPER_LANGUAGE.get(language or "", "en"),
                         "prompt": WHISPER_PROMPTS.get(language or "", WHISPER_PROMPT),
                         "response_format": "verbose_json", "temperature": "0"})
    r.raise_for_status()
    body = r.json()
    return (body.get("text") or "").strip(), float(body.get("duration") or 0)


def sarvam_transcribe(audio: bytes, filename: str, content_type: str, language: Optional[str] = None) -> str:
    """Text from Sarvam speech to text (saaras:v4): Devanagari for a Hindi / Marathi chat, Roman script otherwise.
    Sarvam does not return the length."""
    s = get_settings()
    if not s.sarvam_api_key:
        raise RuntimeError("no Sarvam key")
    r = _client().post("https://api.sarvam.ai/speech-to-text",
                   headers={"api-subscription-key": s.sarvam_api_key},
                   files={"file": (filename, audio, content_type)},
                   data={"model": "saaras:v4", "mode": "transcribe" if language in SARVAM_LANGUAGE else "translit",
                         "language_code": SARVAM_LANGUAGE.get(language or "", "unknown"),
                         "keyterms": json.dumps(LOAN_TERMS)})
    r.raise_for_status()
    return (r.json().get("transcript") or "").strip()


def sarvam_speak(text: str, speaker: str, language: Optional[str] = None) -> bytes:
    """MP3 audio of the text from Sarvam Bulbul, in the chat's language (hi-IN / mr-IN; en-IN otherwise)."""
    s = get_settings()
    if not s.sarvam_api_key:
        raise RuntimeError("no Sarvam key")
    r = _client().post("https://api.sarvam.ai/text-to-speech",
                   headers={"api-subscription-key": s.sarvam_api_key},
                   json={"text": text, "language_code": SARVAM_LANGUAGE.get(language or "", "en-IN"),
                         "speaker": speaker, "model": s.voice_tts_model,
                         "output_audio_codec": "mp3", "pace": 1.0})
    r.raise_for_status()
    audios = r.json().get("audios") or []
    if not audios:
        raise RuntimeError("no audio returned")
    return base64.b64decode(audios[0])


# ------------------------------------------------------------------ the two operations
def _stt_order() -> List[str]:
    """The speech-to-text providers to try, in order: the configured one, then the fallback; only those with a key."""
    s = get_settings()
    keys = {"groq": _groq_key(), "sarvam": s.sarvam_api_key}
    order = [s.voice_stt_provider.strip().lower(), (s.voice_stt_fallback or "").strip().lower()]
    return [p for p in dict.fromkeys(order) if keys.get(p)]


def _stt_worst_inr(seconds: float) -> float:
    s = get_settings()
    groq = max(seconds, GROQ_MIN_BILLED_S) / 3600 * s.voice_groq_usd_per_hour * _fx()
    sarvam = seconds / 3600 * s.voice_sarvam_stt_inr_per_hour
    return max(groq, sarvam)


def transcribe(user: dict, audio: bytes, filename: str, content_type: str, client_seconds: float,
               language: Optional[str] = None) -> dict:
    """The partner's speech as text: {"text", "seconds", "provider"}. client_seconds (what the browser recorded) is
    used only where the provider does not measure the length (Sarvam), clamped to the allowed maximum."""
    s = get_settings()
    if not audio:
        raise VoiceError(400, "voice_empty", "No sound was recorded. Try again.")
    if len(audio) > s.voice_max_upload_kb * 1024:
        raise VoiceError(413, "voice_too_long", f"That was too long. Speak for up to {s.voice_max_seconds} seconds.")
    seconds = min(max(float(client_seconds or 0), 1.0), float(s.voice_max_seconds))
    ticket = _admit_audited(user, _stt_worst_inr(seconds))
    for provider in _stt_order():
        t0 = time.monotonic()
        try:                                      # only the provider call: a recording error must not re-bill
            if provider == "groq":
                text, measured = groq_transcribe(audio, filename, content_type, language)
            else:
                text, measured = sarvam_transcribe(audio, filename, content_type, language), 0.0
        except Exception as e:                    # the next provider, if any; never the audio or the text in logs
            log.warning("Voice: speech to text failed on %s (%s)", provider, type(e).__name__)
            _audit("provider_error", user, provider=provider, ms=(time.monotonic() - t0) * 1000,
                   detail=f"speech to text: {type(e).__name__}")
            continue
        _audit("stt", user, provider=provider, ms=(time.monotonic() - t0) * 1000, seconds=measured or seconds)
        if provider == "groq":
            seconds = min(measured or seconds, float(s.voice_max_seconds))
            _record(ticket, "speech_to_text", "groq", s.voice_stt_model,
                    max(measured or seconds, GROQ_MIN_BILLED_S) / 3600 * s.voice_groq_usd_per_hour, seconds, STT_UNIT)
        else:
            _record(ticket, "speech_to_text", "sarvam", "saaras:v4",
                    seconds / 3600 * s.voice_sarvam_stt_inr_per_hour / _fx(), seconds, STT_UNIT)
        from app.rag.speech_text import clean_transcript
        # "$" dropped; "script" for a script the app cannot read (Urdu ...; Devanagari unless MULTILINGUAL is on)
        text, warning = clean_transcript(text, devanagari=language is not None)
        return {"text": text, "seconds": round(seconds, 1), "provider": provider, "warning": warning}
    raise VoiceError(503, "voice_unavailable", UNAVAILABLE)


def _browser_voice() -> VoiceError:
    return VoiceError(503, "use_browser_voice", "Use the device's own voice.")


def speak(user: dict, text: str, speaker: Optional[str] = None, language: Optional[str] = None) -> bytes:
    """MP3 audio of the text in the paid voice. VoiceError "use_browser_voice" when the paid voice is not set up or
    fails: the app then speaks with the device's own voice (no cost, no minutes)."""
    s = get_settings()
    text = (text or "").strip()
    if not text:
        raise VoiceError(400, "voice_empty", "Nothing to say.")
    if len(text) > s.voice_tts_max_chars:
        raise VoiceError(413, "voice_too_long", f"Up to {s.voice_tts_max_chars:,} characters can be spoken at once.")
    if not premium_voice():
        if not allowed(user):
            raise VoiceError(404, "voice_off", "Voice is not enabled.")
        raise _browser_voice()
    choices = speakers()
    speaker = speaker if speaker in choices else (choices[0] if choices else "priya")
    cost_inr = len(text) / 10_000 * s.voice_sarvam_tts_inr_per_10k_chars
    ticket = _admit_audited(user, cost_inr)
    t0 = time.monotonic()
    try:
        audio = sarvam_speak(text, speaker, language)
    except Exception as e:
        log.warning("Voice: text to speech failed on sarvam (%s)", type(e).__name__)
        _audit("provider_error", user, provider="sarvam", ms=(time.monotonic() - t0) * 1000,
               detail=f"text to speech: {type(e).__name__}")
        raise _browser_voice()
    _audit("tts", user, provider="sarvam", ms=(time.monotonic() - t0) * 1000)
    _record(ticket, "text_to_speech", "sarvam", s.voice_tts_model, cost_inr / _fx(), len(text), TTS_UNIT)
    return audio
