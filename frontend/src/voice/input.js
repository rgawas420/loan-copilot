// The microphone: one recording per utterance, cut by voice activity detection (VOICE_ASSISTANT_PROMPT.md 3a).
//
// The level is measured every TICK_MS from an AnalyserNode. Speech starts when the level stays above the threshold for
// START_MS (a click or a cough is ignored); the recording then runs until SILENCE_MS of quiet, or maxSeconds. The
// threshold follows the room: a slowly adapting noise floor times NOISE_RATIO, never below MIN_LEVEL.
//
// While the assistant is speaking, the browser's echo cancellation removes most of its voice from the microphone, but
// not all (the device's own voice is not always played through the page), so a stricter threshold applies then
// (setStrict): a real interruption is louder and longer than leftover echo.
//
// Audio never leaves this module except as the finished recording handed to onUtterance.

const TICK_MS = 50;
const START_MS = 200;
const SILENCE_MS = 850;
const MIN_SPEECH_MS = 350;
const MIN_LEVEL = 0.012;
const NOISE_RATIO = 3;
const STRICT_RATIO = 2.2;          // while the assistant speaks: this much above the normal threshold
const STRICT_START_MS = 350;

function pickType() {
  if (typeof MediaRecorder === "undefined") return "";
  for (const t of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) {
    if (MediaRecorder.isTypeSupported?.(t)) return t;
  }
  return "";
}

export function voiceSupported() {
  return !!(navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined" &&
            (window.AudioContext || window.webkitAudioContext));
}

export class VoiceInput {
  /** onSpeechStart(): the partner started talking (used to interrupt the assistant). onUtterance(blob, seconds): one
   *  finished recording. onLevel(0..1): for the on-screen meter. onError(err): no microphone, or it stopped. */
  /** deviceId (VOICE_V2): the microphone chosen on this device; one that is gone falls back to the default. */
  constructor({ onSpeechStart, onUtterance, onLevel, onError, maxSeconds = 60, auto = true, deviceId = null } = {}) {
    Object.assign(this, { onSpeechStart, onUtterance, onLevel, onError, maxSeconds, auto, deviceId });
    this.stream = null; this.ctx = null; this.timer = 0; this.recorder = null;
    this.noise = MIN_LEVEL / NOISE_RATIO; this.above = 0; this.quiet = 0; this.talking = false;
    this.paused = false; this.strict = false; this.started = 0; this.manual = false;
  }

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
               ...(this.deviceId ? { deviceId: { ideal: this.deviceId } } : {}) },
    });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    this.ctx = new Ctx();
    if (this.ctx.state === "suspended") await this.ctx.resume().catch(() => {});
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    src.connect(this.analyser);
    this.buf = new Float32Array(this.analyser.fftSize);
    this.stream.getAudioTracks()[0]?.addEventListener("ended", () => {
      if (this.stream) this.onError?.(new Error("The microphone stopped."));    // not after stop(): that was us
    });
    this.timer = setInterval(() => this.tick(), TICK_MS);
  }

  level() {
    this.analyser.getFloatTimeDomainData(this.buf);
    let sum = 0;
    for (let i = 0; i < this.buf.length; i += 1) sum += this.buf[i] * this.buf[i];
    return Math.sqrt(sum / this.buf.length);
  }

  threshold() {
    const base = Math.max(MIN_LEVEL, this.noise * NOISE_RATIO);
    return this.strict ? base * STRICT_RATIO : base;
  }

  tick() {
    if (!this.analyser) return;
    const lvl = this.level();
    this.onLevel?.(Math.min(1, lvl / 0.2));
    if (this.paused) return;
    const th = this.threshold();
    if (!this.talking && lvl < th) this.noise = this.noise * 0.97 + lvl * 0.03;   // the room, while nobody talks
    if (this.manual) {                                                            // hold / tap: the partner decides
      if (this.recorder && (performance.now() - this.started) / 1000 >= this.maxSeconds) this.finish();
      return;
    }
    if (!this.auto) return;
    if (!this.talking) {
      if (lvl >= th) {
        if (!this.recorder) this.record();             // on trial from the first loud tick: the first syllable is kept
        this.above += TICK_MS;
        if (this.above >= (this.strict ? STRICT_START_MS : START_MS)) {
          this.talking = true; this.quiet = 0;
          this.onSpeechStart?.();
        }
      } else if (this.above) {                          // a click or a cough: the trial recording is dropped
        this.above = 0;
        this.drop();
      }
      return;
    }
    this.quiet = lvl < th / 1.5 ? this.quiet + TICK_MS : 0;                     // a little hysteresis
    const long = (performance.now() - this.started) / 1000 >= this.maxSeconds;
    if (this.quiet >= SILENCE_MS || long) this.finish();
  }

  record() {
    const type = pickType();
    this.chunks = [];
    this.recorder = new MediaRecorder(this.stream, type ? { mimeType: type } : undefined);
    this.recorder.ondataavailable = (e) => { if (e.data?.size) this.chunks.push(e.data); };
    this.recorder.start();
    this.started = performance.now();
  }

  finish() {
    const rec = this.recorder;
    this.recorder = null; this.talking = false; this.above = 0; this.quiet = 0;
    if (!rec || rec.state === "inactive") return;
    const secs = (performance.now() - this.started) / 1000;
    const manual = this.manual;                        // read now: end() clears it before onstop runs
    rec.onstop = () => {
      const blob = new Blob(this.chunks, { type: rec.mimeType || "audio/webm" });
      // trailing silence is part of the recording: what counts as speech is the part before it (hold-to-talk: all)
      if (manual || secs * 1000 - SILENCE_MS >= MIN_SPEECH_MS) this.onUtterance?.(blob, Math.min(secs, this.maxSeconds));
    };
    rec.stop();
  }

  /** Hold-to-talk and tap-to-send: begin() starts a recording now, end() sends it. */
  begin() {
    if (this.recorder) return;
    this.manual = true;
    this.onSpeechStart?.();
    this.record();
  }

  end() {
    if (!this.manual) return;
    this.finish();
    this.manual = false;
  }

  drop() {
    const r = this.recorder;
    this.recorder = null; this.talking = false;
    if (r && r.state !== "inactive") { r.onstop = null; r.stop(); }
  }

  /** While a recording is being sent: nothing new starts. A recording in progress is dropped. */
  pause() {
    this.paused = true;
    if (!this.manual) this.drop();
  }

  resume() {
    this.paused = false; this.above = 0;
    // the browser suspends the audio while the tab is hidden or a call comes in (iOS): wake it, or nothing is heard
    if (this.ctx?.state === "suspended") this.ctx.resume().catch(() => {});
  }

  /** Whether the microphone is still delivering sound (false after it was unplugged or the browser took it). */
  get live() { return !!this.stream?.getAudioTracks().some((t) => t.readyState === "live"); }

  setStrict(on) { this.strict = !!on; }

  setAuto(on) { this.auto = !!on; }

  stop() {
    clearInterval(this.timer);
    this.timer = 0;
    this.drop();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    this.stream = null; this.ctx = null; this.analyser = null;
  }
}
