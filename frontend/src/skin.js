// DESIGN_SKIN (DESIGN_REFRESH_PROMPT.md): the Paisabazaar-style look. The server says whether it is on for this
// account (/api/auth/me) or for everyone (/api/auth/config); its colours are in skin-pb.css.
export const SKIN = "pb";

// Poppins and Roboto Serif are fetched only when the look is on, so with DESIGN_SKIN=off the app loads exactly the
// fonts it always did (index.html: Inter + Noto Sans Devanagari, which stays as the Devanagari fallback).
const FONTS = "https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700"
  + "&family=Roboto+Serif:wght@400;600;700&display=swap";

export function loadSkinFonts() {
  if (document.getElementById("skin-pb-fonts")) return;
  const link = document.createElement("link");
  link.id = "skin-pb-fonts";
  link.rel = "stylesheet";
  link.href = FONTS;
  document.head.appendChild(link);
}

/** The data-skin value for an element: SKIN when the look is on, otherwise undefined (React then leaves it out). */
export const skinAttr = (on) => (on ? SKIN : undefined);
