// Instant support alerts for admins (Web Push): this browser's subscription. The popup itself is shown by the service
// worker (public/sw.js), also when the tab is closed. The worker is registered only in a production build (pwa.js).
import { api } from "./api.js";

const registration = () => navigator.serviceWorker.getRegistration();

function keyBytes(text) {
  const b64 = text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4);
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
}

/** "unsupported" | "blocked" | "on" | "off" for this browser. An existing subscription is sent to the server again,
 *  so a browser stays on the list after the server's copy was removed. */
export async function pushState() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  const reg = await registration();
  if (!reg) return "unsupported";
  const sub = await reg.pushManager.getSubscription();
  if (!sub) return "off";
  await api.adminPushSubscribe(sub.toJSON()).catch(() => {});
  return "on";
}

/** Must run from a click: browsers show the permission question only then. */
export async function enablePush() {
  if ((await Notification.requestPermission()) !== "granted") return Notification.permission === "denied" ? "blocked" : "off";
  const reg = await registration();
  const { public_key: key } = await api.adminPushKey();
  await (await reg.pushManager.getSubscription())?.unsubscribe();       // an older key cannot be reused
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  await api.adminPushSubscribe(sub.toJSON());
  return "on";
}

export async function disablePush() {
  const sub = await (await registration())?.pushManager.getSubscription();
  if (sub) {
    await api.adminPushUnsubscribe(sub.endpoint).catch(() => {});
    await sub.unsubscribe();
  }
  return "off";
}
