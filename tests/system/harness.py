"""System-test harness: the real server, started the way the Dockerfile starts it, against a fake model provider.

- FakeOpenAI: an OpenAI-compatible Chat Completions server on 127.0.0.1 (streamed and plain answers, token usage, an
  outage switch). The app reaches it through OPENAI_BASE_URL: no network, no tokens spent.
- Server: `uvicorn app.main:app --workers 1 --proxy-headers ...` in its own process, production settings, every file
  and database in a temp folder. Every key of the developer's .env is overridden (the app reads .env by absolute path),
  so no real key, database, Drive folder or payment account is ever used.
- Browser: an HTTP client that keeps the login cookie itself. The cookie is Secure in production and the server is
  plain http here (Caddy terminates TLS in production), so a normal cookie jar would not send it back.
"""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

import httpx

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
ANSWER = "Sample Lender A offers home loans up to 80% of the property value [S1]."
TRANSCRIPT = "What is the maximum home loan LTV at Sample Lender A?"     # what a recording "says" (voice)


def _form_field(raw: bytes, name: str) -> str:
    """One text field of a multipart body (enough for the fake: the model the app asked for)."""
    m = re.search(rb'name="' + name.encode() + rb'"\r\n\r\n([^\r]*)\r\n', raw)
    return m.group(1).decode() if m else ""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ------------------------------------------------------------------ fake model provider
class FakeOpenAI:
    def __init__(self):
        self.calls = []
        self.fail = False                  # True: every call is a 500 (a provider outage)
        self.delay = 0.0                   # seconds before answering (slow provider)
        self.answer = ANSWER
        self.json_answer = None            # the reply to a JSON-mode call (response_format json_object), when set
        # voice (app/services/voice.py reaches it through VOICE_GROQ_BASE_URL): what each recording "said"
        self.transcriptions = []           # one entry per speech-to-text call: {"bytes", "model"}
        self.transcript = TRANSCRIPT       # the default reply
        self.transcripts = []              # replies used first, in order
        self.transcript_seconds = 3.0
        self.word_delay = 0.0              # seconds between streamed words (a slow answer that can be stopped mid-way)
        self.streams_finished = self.streams_cut = 0
        self.port = free_port()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path.endswith("/audio/transcriptions"):     # voice: Groq-style speech to text (multipart)
                    fake.transcriptions.append({"bytes": len(raw), "model": _form_field(raw, "model")})
                    if fake.fail:
                        self._send(500, {"error": {"message": "upstream exploded", "type": "server_error"}})
                        return
                    text = fake.transcripts.pop(0) if fake.transcripts else fake.transcript
                    self._send(200, {"text": text, "duration": fake.transcript_seconds})
                    return
                body = json.loads(raw or b"{}")
                fake.calls.append(body)
                if fake.delay:
                    time.sleep(fake.delay)
                if fake.fail:
                    self._send(500, {"error": {"message": "upstream exploded", "type": "server_error"}})
                    return
                if not self.path.endswith("/chat/completions"):
                    self._send(404, {"error": {"message": "not faked"}})
                    return
                text = fake.reply(body)
                usage = {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280}
                model = body.get("model", "gpt-5-mini")
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    words = re.findall(r"\S+\s*", text) or [text]
                    try:
                        for w in words:
                            self._chunk({"choices": [{"index": 0, "delta": {"content": w}, "finish_reason": None}]}, model)
                            if fake.word_delay:
                                time.sleep(fake.word_delay)
                        self._chunk({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}, model)
                        self._chunk({"choices": [], "usage": usage}, model)
                        self.wfile.write(b"data: [DONE]\n\n")
                        fake.streams_finished += 1
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        fake.streams_cut += 1             # the app hung up mid-answer (a stopped answer)
                    return
                msg = {"role": "assistant", "content": text}
                if body.get("tools"):                       # structured output through function calling
                    fn = body["tools"][0]["function"]["name"]
                    msg = {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "call_1", "type": "function", "function": {"name": fn, "arguments": "{}"}}]}
                self._send(200, {"id": "chatcmpl-fake", "object": "chat.completion", "created": int(time.time()),
                                 "model": model, "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                                 "usage": usage})

            def _chunk(self, data, model):
                data = {"id": "chatcmpl-fake", "object": "chat.completion.chunk", "created": int(time.time()),
                        "model": model, **data}
                self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
                self.wfile.flush()

            def _send(self, code, data):
                raw = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def reply(self, body) -> str:
        """Structured output (JSON schema): an object with every required field, strings set to the user's last
        message (a query rewrite then searches for the question itself). Anything else: the canned answer."""
        rf = body.get("response_format") or {}
        if rf.get("type") == "json_object" and self.json_answer is not None:
            return self.json_answer           # JSON mode has no schema to fill: the test says what to return
        if rf:
            schema = (rf.get("json_schema") or {}).get("schema") or {}
            question = next((m.get("content") for m in reversed(body.get("messages", [])) if m.get("role") == "user"), "")
            question = question if isinstance(question, str) else ""
            return json.dumps(_fill(schema, question[-300:]))
        return self.answer

    def reset(self):
        self.calls.clear()
        self.fail, self.delay, self.answer, self.json_answer = False, 0.0, ANSWER, None
        self.transcriptions.clear()
        self.transcript, self.transcripts, self.transcript_seconds = TRANSCRIPT, [], 3.0
        self.word_delay, self.streams_finished, self.streams_cut = 0.0, 0, 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.httpd.shutdown()


def _fill(schema: dict, text: str, defs: Optional[dict] = None):
    defs = defs if defs is not None else schema.get("$defs", {})
    if "$ref" in schema:
        return _fill(defs.get(schema["$ref"].rsplit("/", 1)[-1], {}), text, defs)
    if "anyOf" in schema:
        return _fill(next((s for s in schema["anyOf"] if s.get("type") != "null"), {}), text, defs)
    t = schema.get("type")
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        return {k: _fill(v, text, defs) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return []
    if t == "string":
        return text
    if t in ("integer", "number"):
        return 0
    if t == "boolean":
        return False
    return None


# ------------------------------------------------------------------ the server
def _env_keys() -> list:
    keys = []
    for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines() if (ROOT / ".env").exists() else []:
        m = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=", line)
        if m:
            keys.append(m.group(1))
    return keys


def server_env(data: Path, fake: Optional[FakeOpenAI], **overrides) -> dict:
    """Production settings with everything inside `data`. Every Settings field whose default is a file or folder in
    the project is moved under `data`; every key of the developer's .env is set (to a test value or the app default)."""
    sys.path.insert(0, str(ROOT))
    from app.core.config import BASE_DIR, Settings
    env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE",
                                                                 "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
                                                                 "COMSPEC", "PATHEXT", "WINDIR", "HOME")}
    for name, f in Settings.model_fields.items():
        d = f.default
        if isinstance(d, Path):
            try:
                rel = d.resolve().relative_to(BASE_DIR.resolve())
            except ValueError:
                continue
            env[name.upper()] = str(data / "files" / rel)
    for key in _env_keys():                        # never the developer's values
        f = Settings.model_fields.get(key.lower())
        if key not in env:
            d = None if f is None else f.default
            env[key] = "" if d is None else (str(d).lower() if isinstance(d, bool) else str(d))
    kb = data / "kb"
    kb.mkdir(parents=True, exist_ok=True)
    for p in (ROOT / "tests" / "fixtures" / "sample_kb").glob("*.md"):
        (kb / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    env.update({
        "APP_ENV": "production", "ADMIN_API_KEY": secrets.token_urlsafe(24), "ADMIN_EMAILS": "",
        "ALLOW_REGISTRATION": "false", "GOOGLE_CLIENT_ID": "",
        "LLM_PROVIDER": "openai", "LLM_FALLBACK_PROVIDER": "", "OPENAI_API_KEY": "sk-system-test",
        "OPENAI_BASE_URL": fake.base_url if fake else "http://127.0.0.1:9/v1",
        "OPENAI_API_BASE": fake.base_url if fake else "http://127.0.0.1:9/v1",
        "GROQ_API_KEY": "", "TAVILY_API_KEY": "", "PINECONE_API_KEY": "", "VISION_MODEL": "",
        # voice: speech to text on the fake (Groq-style), never Sarvam; VOICE_ASSISTANT stays off unless a test sets it
        "VOICE_GROQ_API_KEY": "gsk-system-test", "SARVAM_API_KEY": "",
        "VOICE_GROQ_BASE_URL": fake.base_url if fake else "http://127.0.0.1:9/v1",
        "OPENAI_MODEL": "gpt-5-mini", "OPENAI_MODEL_SMART": "gpt-5-mini", "LLM_TIMEOUT_S": "20",
        "VECTOR_STORE": "local", "URBAN_MONEY_DIR": str(kb), "KB_SYNC_ON_STARTUP": "true", "WARMUP": "true",
        "STRUCTURED_DATA_DIR": str(data / "no_package"), "CHAT_HISTORY_DIR": str(data / "no_history"),
        "AUDIT_DB": str(data / "audit.db"), "POLICY_DIR": str(ROOT / "tests" / "fixtures" / "policies"),
        "DATABASE_URL": "", "DOC_CHAT_DATABASE_URL": "", "REDIS_URL": "", "RERANKER_URL": "", "RERANKER": "lexical",
        "DOC_CHAT_WORKER": "inline", "DRIVE_SYNC_ENABLED": "false", "OCR_ENABLED": "false", "LIVE_CHECK": "false",
        "BYOK_ENABLED": "false", "BYOK_ENCRYPTION_KEY": "", "PAYMENT_PROVIDER": "mock",
        "RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": "", "RAZORPAY_WEBHOOK_SECRET": "",
        "BILLING_ENABLED": "true", "PLAN_LIMITS_ENABLED": "true", "RAG_EVAL_AUTORUN": "false", "EVAL_JUDGE": "false",
        "INSTITUTION_MONITOR": "false", "OFFICIAL_WEB_FALLBACK": "false", "ADS_ENABLED": "false",
        "RATE_LIMIT_PER_MIN": "12", "AUTH_RATE_LIMIT_PER_MIN": "10", "THREADPOOL_SIZE": "200",
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HOME": os.environ.get("HF_HOME", ""),
        "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
    })
    if not env["HF_HOME"]:
        env.pop("HF_HOME")
    env.update({k: str(v) for k, v in overrides.items()})
    return env


class Server:
    def __init__(self, data: Path, env: dict, startup_timeout: float = 180):
        self.data, self.env = data, env
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.log_path = data / f"server-{self.port}.log"
        self.proc = None
        self.startup_timeout = startup_timeout

    def start(self, wait_ready=True, kb=True):
        self.log = open(self.log_path, "ab")
        # the Dockerfile's command line; "--forwarded-allow-ips *" goes in the environment, because on Windows the
        # command-line parser (click) expands a bare * into the folder's file names
        cmd = [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port),
               "--workers", "1", "--proxy-headers", "--timeout-keep-alive", "75"]
        self.proc = subprocess.Popen(cmd, cwd=ROOT, env={**self.env, "FORWARDED_ALLOW_IPS": "*"},
                                     stdout=self.log, stderr=subprocess.STDOUT)
        if wait_ready:
            self.wait_ready(kb)
        return self

    def wait_ready(self, kb=True):
        """Up when /api/health answers; ready when the knowledge base has been loaded (the warm-up log line, counted
        from this start: a restart appends to the same log)."""
        end = time.time() + self.startup_timeout
        seen = self.text().count("Knowledge base ready")
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError(f"server exited with {self.proc.returncode}:\n{self.tail()}")
            try:
                if httpx.get(self.base + "/api/health", timeout=2).status_code == 200 and (
                        not kb or self.text().count("Knowledge base ready") > seen):
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise TimeoutError(f"server not ready in {self.startup_timeout}s:\n{self.tail()}")

    def text(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def tail(self, n=60) -> str:
        return "\n".join(self.text().splitlines()[-n:])

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)
        if getattr(self, "log", None):
            self.log.close()

    def run_script(self, code: str) -> str:
        """An operator's one-off command against the same data (e.g. creating the first admin)."""
        r = subprocess.run([PYTHON, "-c", code], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
        return r.stdout


SESSION = "um_session"


class Browser:
    """One person's browser: keeps the login cookie (Secure, so sent by hand over plain http here)."""

    def __init__(self, base: str, ip: Optional[str] = None):
        self.base, self.cookie, self.set_cookie_header = base, None, None
        self.headers = {"X-Forwarded-For": ip} if ip else {}
        self.http = httpx.Client(base_url=base, timeout=60, follow_redirects=False)

    def request(self, method, path, **kw):
        headers = {**self.headers, **kw.pop("headers", {})}
        if self.cookie:
            headers["Cookie"] = f"{SESSION}={self.cookie}"
        self.http.cookies.clear()
        r = self.http.request(method, path, headers=headers, **kw)
        for raw in r.headers.get_list("set-cookie"):
            if raw.startswith(SESSION + "="):
                self.set_cookie_header = raw
                value = raw.split(";", 1)[0].split("=", 1)[1].strip('"')
                self.cookie = value or None
                if "max-age=0" in raw.lower() or 'expires=thu, 01 jan 1970' in raw.lower():
                    self.cookie = None
        return r

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def patch(self, path, **kw):
        return self.request("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def login(self, email, password="correct-horse-battery"):
        r = self.post("/api/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["user"]

    def close(self):
        self.http.close()


def sse(text: str) -> list:
    out = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        kind = lines[0].removeprefix("event: ")
        data = "\n".join(l.removeprefix("data: ") for l in lines[1:])
        try:
            out.append((kind, json.loads(data)))
        except ValueError:
            out.append((kind, data))
    return out


SEED_ADMIN = """
from app.services import accounts
accounts.init_db()
u = accounts.register({email!r}, "System Admin", {password!r})
accounts.update_user(u["id"], -1, role="admin")
print(u["id"])
"""
