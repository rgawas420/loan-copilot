// The screens' language (MULTILINGUAL_PROMPT.md Stage 7): the account's preference (Auto / English / हिंदी / मराठी,
// app/api/multilingual.py), kept on this browser too so the first paint is already right. Auto and English show
// English; answers always follow what the partner writes (the server decides that, not this file).
//
// t("New chat") returns the screen's words for an English string; {name} parts are filled from vars. A string the
// dictionaries do not have stays English: a missing translation is visible, never guessed. The admin console is not
// translated (MULTILINGUAL_AUDIT.md decision 4). DRAFT translations, reviewed with the server's catalogue.
import { useEffect, useState } from "react";
import HI from "./i18n/hi.js";
import MR from "./i18n/mr.js";
import { translate } from "./i18nMatch.js";

const KEY = "9paisa-language";
const DICTS = { hi: HI, mr: MR };
export const LANGUAGES = [["auto", "Auto"], ["en", "English"], ["hi", "हिंदी"], ["mr", "मराठी"]];

let preference = (() => { try { return localStorage.getItem(KEY) || "auto"; } catch { return "auto"; } })();
const listeners = new Set();

/** The screens' language now: "hi", "mr" or null (English). */
export function screenLanguage() {
  return DICTS[preference] ? preference : null;
}

export function getPreference() { return preference; }

/** Set the preference here (the server is told by the caller): every screen using useLanguage() re-renders. */
export function setPreference(value) {
  preference = LANGUAGES.some(([v]) => v === value) ? value : "auto";
  try { localStorage.setItem(KEY, preference); } catch { /* private mode: this page only */ }
  document.documentElement.lang = screenLanguage() || "en";
  listeners.forEach((f) => f(preference));
}

export function t(text, vars) {
  const dict = DICTS[screenLanguage()];
  // With vars the key is the template itself; without, a server message may match a {name} pattern (i18nMatch.js)
  let out = vars ? ((dict && dict[text]) || text) : translate(dict, text);
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return out;
}

/** Re-render this component when the language changes; returns the preference. */
export function useLanguage() {
  const [p, set] = useState(preference);
  useEffect(() => { listeners.add(set); return () => listeners.delete(set); }, []);
  return p;
}

if (typeof document !== "undefined") document.documentElement.lang = screenLanguage() || "en";   // not when pre-rendering at build
