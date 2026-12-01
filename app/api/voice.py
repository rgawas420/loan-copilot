"""Voice routes (app/services/voice.py). With VOICE_ASSISTANT off, or for an account the rollout does not include,
every route answers 404, as if it did not exist. These routes only listen and speak: a transcript is sent by the app
to the existing chat, questionnaire and Document Chat endpoints exactly as typed text."""
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.ratelimit import rate_limited
from app.services import usage, voice

router = APIRouter(prefix="/api/voice", tags=["voice"])

AUDIO_TYPES = ("audio/", "video/webm", "video/mp4")      # MediaRecorder labels some audio-only recordings video/*


def voice_user(user=Depends(current_user)):
    if not voice.allowed(user):
        raise HTTPException(404, "Not Found")
    return user


def _language(user, requested: Optional[str]) -> Optional[str]:
    """The chat's language for voice (MULTILINGUAL=on and the account in the rollout); None = as before (English)."""
    from app.rag.localise import LANGS
    from app.services import multilingual
    req = (requested or "").strip().lower()
    if req not in LANGS or multilingual.mode() != "on" or not multilingual.allowed(user):
        return None
    return req


def _http(e) -> HTTPException:
    """A refusal (VoiceError, or the plan's / budget's QuotaError) as the chats send them: {code, message}."""
    return HTTPException(e.status, e.detail())


def voice_v2_user(user=Depends(voice_user)):
    if not voice.v2_on():
        raise HTTPException(404, "Not Found")
    return user


class VoiceSessionIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=64)
    seconds: float = Field(ge=0, le=86_400)
    turns: int = Field(ge=0, le=10_000)
    language: Optional[str] = Field(default=None, max_length=10)
    loan_type: Optional[str] = Field(default=None, max_length=80)


@router.post("/sessions", dependencies=[Depends(rate_limited)])
def record_session(body: VoiceSessionIn, user=Depends(voice_v2_user)):
    """A voice session in one of the caller's chats ended (VOICE_V2_PLAN.md stage 5): its length, spoken questions,
    language and loan type. Another user's chat is "not found". Returns the chat's voice summary (null: nothing said)."""
    from app.services import voice_history
    try:
        return {"voice": voice_history.record(user["id"], body.conversation_id, body.seconds, body.turns,
                                              body.language, body.loan_type)}
    except voice_history.HistoryError as e:
        raise HTTPException(e.status, str(e))


class VoiceEventIn(BaseModel):
    kind: str = Field(max_length=40)
    seconds: Optional[float] = Field(default=None, ge=0, le=86_400)
    detail: str = Field(default="", max_length=60)      # e.g. "chat" / "doc": where voice was used


@router.post("/events", dependencies=[Depends(rate_limited)])
def record_event(body: VoiceEventIn, user=Depends(voice_v2_user)):
    """The app's part of the voice audit (VOICE_V2_PLAN.md stage 6): a session started or ended (with its length), or
    the browser refused the microphone. No audio, no words."""
    from app.services import voice_admin
    if body.kind not in voice_admin.CLIENT_KINDS:
        raise HTTPException(422, "Unknown event.")
    seconds = min(body.seconds, 4 * 3600) if body.seconds is not None else None
    voice_admin.event(body.kind, user["id"], seconds=seconds, detail=re.sub(r"[^a-z_ -]", "", body.detail.lower()))
    return {"ok": True}


@router.get("/config")
def config(user=Depends(voice_user)):
    """Whether voice can be used, the paid voice and its speakers, and the minutes left this period."""
    return voice.status(user)


def _prefs_payload(user) -> dict:
    from app.services import voice_prefs
    premium = voice.premium_voice()
    return {"settings": voice_prefs.get(user["id"]), "defaults": voice_prefs.defaults(), "limits": voice_prefs.limits(),
            "speakers": voice.speakers() if premium else [], "premium_voice": premium,
            "default_speaker": (voice.speakers() or [None])[0] if premium else None}


@router.get("/settings")
def get_voice_settings(user=Depends(voice_user)):
    """The account's voice settings (VOICE_V2_PLAN.md stage 2) and the voices this server can offer."""
    return _prefs_payload(user)


@router.put("/settings", dependencies=[Depends(rate_limited)])
def put_voice_settings(body: Dict[str, Any] = Body(...), user=Depends(voice_user)):
    """The changed settings only. Values are checked as sent (no "yes" for true, no true for a number): app/services/
    voice_prefs.py; unknown keys are ignored."""
    from app.services import voice_prefs
    values = {k: v for k, v in body.items() if k in voice_prefs.DEFAULTS}
    try:
        voice_prefs.update(user["id"], values, voice.speakers() if voice.premium_voice() else [])
    except voice_prefs.PrefsError as e:
        raise HTTPException(422, {"code": "bad_voice_setting", "message": str(e)})
    return _prefs_payload(user)


@router.post("/transcribe", dependencies=[Depends(rate_limited)])
def transcribe(file: UploadFile = File(...), seconds: float = Form(default=0, ge=0, le=3600),
               language: Optional[str] = Form(default=None, max_length=10), user=Depends(voice_user)):
    """One utterance of the partner's speech as text. The audio is not stored."""
    ctype = (file.content_type or "").lower()
    if not ctype.startswith(AUDIO_TYPES):
        raise HTTPException(415, {"code": "voice_format", "message": "Send the recording as audio."})
    limit = get_settings().voice_max_upload_kb * 1024
    audio = file.file.read(limit + 1)
    try:
        return voice.transcribe(user, audio, file.filename or "speech.webm", ctype.split(";")[0], seconds,
                                _language(user, language))
    except (voice.VoiceError, usage.QuotaError) as e:
        raise _http(e)


class SpeechIn(BaseModel):
    text: str = Field(max_length=100_000)                    # the written answer, as shown on screen
    start: int = Field(default=0, ge=0, le=10_000)           # "next" of the part said before; 0 = the first part
    seconds: int = Field(default=20, ge=5, le=120)
    language: Optional[str] = Field(default=None, max_length=10)   # the chat's (MULTILINGUAL)
    summary: bool = False      # VOICE_V2 stage 4: a long structured answer is first said as a short summary


@router.post("/speech", dependencies=[Depends(rate_limited)])
def speech(body: SpeechIn, user=Depends(voice_user)):
    """The part of a written answer to say now (app/rag/speech_text.py). Plain code: no model, no cost. With VOICE_V2
    on: a long structured answer's first part is its spoken summary ("summary": true; then start 0 says it in full),
    and terms and numbers are worded for listening."""
    from app.rag.speech_text import speech as spoken, summary
    lang, v2 = _language(user, body.language), voice.v2_on()
    if v2 and body.summary and body.start == 0:
        s = summary(body.text, lang)
        if s:
            return s
    return spoken(body.text, body.start, body.seconds, lang, v2=v2)


class ReadbackIn(BaseModel):
    text: str = Field(max_length=2000)                       # what the partner said (the transcript)
    question: Dict[str, Any]                                 # the question as /api/questionnaire/next gave it
    loan_type: Optional[str] = Field(default=None, max_length=80)
    language: Optional[str] = Field(default=None, max_length=10)   # the chat's (MULTILINGUAL)


@router.post("/readback", dependencies=[Depends(rate_limited)])
def readback(body: ReadbackIn, user=Depends(voice_user)):
    """The value a spoken answer gives, and the sentence that confirms it before it is sent. No model, no cost."""
    from app.rag.speech_text import readback as rb
    return rb(body.text, body.question, body.loan_type, _language(user, body.language))


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)        # the service applies the provider's own limit
    speaker: Optional[str] = Field(default=None, max_length=60)
    language: Optional[str] = Field(default=None, max_length=10)   # the chat's (MULTILINGUAL)


@router.post("/speak", dependencies=[Depends(rate_limited)])
def speak(body: SpeakIn, user=Depends(voice_user)):
    """MP3 of the text in the paid voice; 503 "use_browser_voice" tells the app to use the device's voice."""
    try:
        audio = voice.speak(user, body.text, body.speaker, _language(user, body.language))
    except (voice.VoiceError, usage.QuotaError) as e:
        raise _http(e)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
