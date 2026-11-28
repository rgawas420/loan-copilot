"""Multilingual Stage 6 (MULTILINGUAL_PROMPT.md): voice in the partner's language. A Hindi / Marathi chat is heard in
that language (Devanagari transcripts accepted), read back in it, and spoken in it; a spoken case reaches the same
stored case as the typed English one."""
import pytest

from app.core.config import get_settings
from app.rag import speech_text
from app.rag.questionnaire import NeedsConfirm, apply_answer, next_question, question_payload
from app.services import voice
from tests.test_multilingual_questionnaire import EN, FORMS, YES_NO, PREFER, walk
from app.rag import localise


class _Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class _Client:
    def __init__(self, body):
        self.body, self.calls = body, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return _Resp(self.body)


@pytest.mark.parametrize("lang, language, prompt_has", [(None, "en", "Roman script"), ("hi-latn", "en", "Roman script"),
                                                         ("hi", "hi", "लोन"), ("mr", "mr", "कर्ज")])
def test_whisper_hears_the_chats_language(monkeypatch, lang, language, prompt_has):
    client = _Client({"text": "पंचवीस लाख", "duration": 2.0})
    monkeypatch.setattr(voice, "_client", lambda: client)
    monkeypatch.setattr(voice, "_groq_key", lambda: "k")
    voice.groq_transcribe(b"x", "s.webm", "audio/webm", lang)
    data = client.calls[0][1]["data"]
    assert data["language"] == language and prompt_has in data["prompt"]


def test_sarvam_listens_and_speaks_in_the_chats_language(monkeypatch):
    import base64
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "k")
    client = _Client({"transcript": "x", "audios": [base64.b64encode(b"mp3").decode()]})
    monkeypatch.setattr(voice, "_client", lambda: client)
    voice.sarvam_transcribe(b"x", "s.webm", "audio/webm", "mr")
    voice.sarvam_speak("नमस्कार", "priya", "mr")
    voice.sarvam_speak("Hello", "priya", None)
    assert client.calls[0][1]["data"]["language_code"] == "mr-IN" and client.calls[0][1]["data"]["mode"] == "transcribe"
    assert client.calls[1][1]["json"]["language_code"] == "mr-IN" and client.calls[2][1]["json"]["language_code"] == "en-IN"


def test_devanagari_transcripts_are_read_only_in_a_hindi_or_marathi_chat():
    assert speech_text.clean_transcript("पंचवीस लाख")[1] == "script"                 # as before
    assert speech_text.clean_transcript("पंचवीस लाख", devanagari=True) == ("पंचवीस लाख", None)
    assert speech_text.clean_transcript("पिन ४११००१", devanagari=True)[0] == "पिन 411001"
    assert speech_text.clean_transcript("پچیس لاکھ", devanagari=True)[1] == "script"   # Urdu: still asked again


@pytest.mark.parametrize("lang, heard, value, say", [
    ("mr", "पंचवीस लाख", "25,00,000", "मी ऐकले 25 लाख रुपये. बरोबर आहे का?"),
    ("hi", "पच्चीस लाख", "25,00,000", "मैंने सुना 25 लाख रुपये। सही है?"),
    ("hi-latn", "pachchees lakh", "25,00,000", "Maine suna 25 lakh rupaye. Sahi hai?"),
    ("mr-latn", "pachvis lakh", "25,00,000", "Mi aikle 25 lakh rupaye. Barobar aahe ka?"),
    (None, "pachchees lakh", "25,00,000", "I heard 25 lakh rupees. Correct?"),
])
def test_amounts_are_read_back_in_the_language(lang, heard, value, say):
    r = speech_text.readback(heard, {"key": "loan_amount", "kind": "money"}, None, lang)
    assert (r["value"], r["confirm"], r["say"]) == (value, True, say)


def test_other_read_backs():
    r = speech_text.readback("४११००१", {"key": "pin", "kind": "pin"}, None, "mr")
    assert r["value"] == "411001" and r["say"].startswith("मी ऐकले PIN code 4 1 1 0 0 1")
    r = speech_text.readback("माहित नाही", {"key": "enquiries_6m", "kind": "count_dk"}, None, "mr")
    assert r["value"] == "Do Not Know" and r["say"] == "मी ऐकले: माहित नाही. बरोबर आहे का?"
    r = speech_text.readback("चौतीस", {"key": "age", "kind": "age"}, None, "mr")
    assert r["value"] == "34" and "34 वर्षे" in r["say"]
    assert speech_text.readback("", {"key": "age", "kind": "age"}, None, "hi")["say"] == "मैं समझ नहीं पाया। फिर से बोलिए, या लिख दीजिए।"


def test_a_marathi_answer_is_spoken_in_marathi():
    md = ("**ग्राहक पात्र आहे.** EMI ₹18,500 दरमहा. FOIR 42% आहे. व्याजदर 8.5% p.a. पासून.\n\n"
          "Indicative only. Not a sanction. The lender makes the final decision.")
    out = speech_text.speech(md, lang="mr")["text"]
    assert "18,500 रुपये" in out and "42 टक्के" in out and "rupees" not in out and "percent" not in out
    assert "अंतिम निर्णय लेंडर घेईल" in out
    assert "rupees" in speech_text.speech(md)["text"]                               # English as before


def test_devanagari_answers_are_cut_into_sentences():
    md = "पहिले वाक्य आहे। दुसरे वाक्य आहे। " * 20
    part = speech_text.speech(md, seconds=5, lang="hi")
    assert part["more"] and part["next"] < part["total"]


@pytest.mark.parametrize("lang", ["mr", "hi", "hi-latn", "mr-latn"])
def test_a_spoken_case_is_the_typed_english_case(lang):
    """Each answer said in the language (as Whisper / Sarvam would write it), read back, then sent: the stored case is
    the one typed in English."""
    english = walk(None)
    case = {}
    for _ in range(90):
        q = next_question(case)
        if q is None:
            break
        payload = question_payload(q, case)
        if q.key in EN:
            said = FORMS.get(lang, {}).get(q.key) or EN[q.key]
        elif q.options:
            pick = next((o for o in PREFER if o in q.options), q.options[0])
            said = YES_NO[lang][0 if pick == "Yes" else 1] if pick in ("Yes", "No") else localise.ui(pick, lang)
        else:
            said = {"money": "0", "count": "0", "years": "5"}.get(payload["kind"], "Test")
        r = speech_text.readback(said, payload, case.get("loan_type"), lang)
        assert r["problem"] is None and r["value"] is not None, (q.key, said, r)
        new, err = apply_answer(dict(case), q.key, r["value"], False, False)
        if isinstance(err, NeedsConfirm):
            new, err = apply_answer(dict(case), q.key, r["value"], False, True)
        assert not err, (lang, q.key, said, r["value"], err)
        case = new
    from app.rag.eligibility import num
    for k, a in english.items():
        b = case.get(k)
        assert a == b or (num(a) is not None and num(a) == num(b)), (lang, k, a, b)
