// The user's theme, kept on this browser. Light and Dark set <html data-theme>; System removes it, so the stylesheets'
// own prefers-color-scheme rules apply and follow the device live. index.html sets the saved theme before first paint.
const KEY = "9paisa-theme";

export const THEMES = [["light", "Light", "sun"], ["dark", "Dark", "moon"], ["system", "System", "monitor"]];

const apply = (theme) => {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
};

export function getTheme() {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch { return "system"; }
}

export function setTheme(theme) {
  try {
    if (theme === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, theme);
  } catch { /* private mode: it still applies to this page */ }
  apply(theme);
}

/** What the page shows now, whichever way it was chosen. */
export function isDark() {
  const set = document.documentElement.dataset.theme;
  return set ? set === "dark" : !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;
}

window.addEventListener("storage", (e) => { if (e.key === KEY) apply(getTheme()); });   // another tab changed it
