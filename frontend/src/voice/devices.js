// This device's voice choices (VOICE_V2 stage 2): the microphone, the speaker / headphones and the device's own voice.
// They are kept in this browser only: their ids mean nothing on another device. The account's settings (speed,
// volume, the paid voice, ...) are on the server (/api/voice/settings).

const KEY = "voiceDevice";

export function readDevice() {
  try { return { mic: null, sink: null, deviceVoice: null, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; }
  catch { return { mic: null, sink: null, deviceVoice: null }; }
}

export function saveDevice(d) {
  try { localStorage.setItem(KEY, JSON.stringify(d)); } catch { /* private window: this session only */ }
}

/** Whether this browser lets a page choose where sound plays (Chromium; not Safari, not most phones). */
export const canChooseSpeaker = () => typeof HTMLMediaElement !== "undefined" && "setSinkId" in HTMLMediaElement.prototype;

/** The microphones and speakers (labels are known once the microphone was allowed). */
export async function listDevices() {
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    const name = (d, i, kind) => d.label || `${kind} ${i + 1}`;
    const mics = all.filter((d) => d.kind === "audioinput");
    const outs = all.filter((d) => d.kind === "audiooutput");
    return { mics: mics.map((d, i) => ({ id: d.deviceId, label: name(d, i, "Microphone") })),
             speakers: outs.map((d, i) => ({ id: d.deviceId, label: name(d, i, "Speaker") })) };
  } catch { return { mics: [], speakers: [] }; }
}

/** The device's own voices for a language (English letters: Indian English first; hi / mr: their own). */
export function deviceVoices(lang) {
  const all = window.speechSynthesis?.getVoices?.() || [];
  const re = lang === "hi" ? /^hi/i : lang === "mr" ? /^mr/i : /^en/i;
  const list = all.filter((v) => re.test(v.lang));
  return list.sort((a, b) => Number(/IN$/i.test(b.lang)) - Number(/IN$/i.test(a.lang)));
}

/** "denied" when the browser already blocks the microphone for this site (then asking again only fails). */
export async function micPermission() {
  try { return (await navigator.permissions.query({ name: "microphone" })).state; } catch { return "unknown"; }
}

/** How to allow the microphone again, in this browser. */
export function micHelp() {
  const ua = navigator.userAgent || "";
  if (/iPhone|iPad|iPod/i.test(ua)) return "The microphone is blocked. On iPhone: Settings › Safari › Microphone › Allow, then reload this page.";
  if (/Firefox/i.test(ua)) return "The microphone is blocked. Click the crossed-out microphone in the address bar, remove the block, then reload.";
  if (/Safari/i.test(ua) && !/Chrome|Chromium|Edg/i.test(ua)) return "The microphone is blocked. Safari › Settings for this website › Microphone › Allow, then reload.";
  if (/Android/i.test(ua)) return "The microphone is blocked. Tap the icon left of the address › Permissions › Microphone › Allow, then reload.";
  return "The microphone is blocked. Click the icon left of the address bar, set Microphone to Allow, then reload this page.";
}
