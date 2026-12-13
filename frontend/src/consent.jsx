import { useEffect, useState } from "react";
import { analyticsState, onAnalyticsChange, setConsent } from "./traffic.js";
import "./consent.css";

/** The cookie banner: only once an admin has saved a Google Analytics ID, until the visitor accepts or declines.
 *  "Cookie settings" in the Marketplace footer asks again (setConsent("")). */
export default function ConsentBanner() {
  const [state, setState] = useState(analyticsState);
  useEffect(() => onAnalyticsChange(setState), []);
  if (!state.ga || state.consent) return null;
  return <div className="cookie-banner" role="dialog" aria-live="polite" aria-label="Cookie choice">
    <p><strong>Cookies for analytics.</strong> We would like to use Google Analytics cookies to understand which pages
      help people and improve the site. They are used only if you accept. Our own visit counts use no cookies.</p>
    <div className="cookie-actions">
      <button type="button" className="cookie-decline" onClick={() => setConsent("denied")}>Decline</button>
      <button type="button" className="cookie-accept" onClick={() => setConsent("granted")}>Accept</button>
    </div>
  </div>;
}
