import { useEffect, useId, useState } from "react";
import { analyticsState, onAnalyticsChange, setConsent } from "./traffic.js";
import "./consent.css";

/** The cookie banner: only once an admin has saved a Google Analytics ID, until the visitor accepts or declines.
 *  "Cookie settings" in the Marketplace footer asks again (setConsent("")). Two views: the notice with Reject all /
 *  Accept all (same size, so declining is as easy as accepting), and "Manage preferences" with the essential cookies
 *  shown as always on and one switch for analytics. Only Google Analytics is optional, so nothing else is listed. */
export default function ConsentBanner() {
  const [state, setState] = useState(analyticsState);
  const [manage, setManage] = useState(false);
  const [analytics, setAnalytics] = useState(false);
  const titleId = useId();
  useEffect(() => onAnalyticsChange(setState), []);
  if (!state.ga || state.consent) return null;
  const choose = (value) => () => { setManage(false); setConsent(value); };

  return <section className="cookie-banner" role="region" aria-labelledby={titleId}>
    <div className="cookie-head">
      <span className="cookie-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z" /><path d="M9 12l2 2 4-4" />
        </svg>
      </span>
      <h2 id={titleId}>{manage ? "Cookie preferences" : "Your privacy matters to us"}</h2>
    </div>

    {manage ? <>
      <p className="cookie-text">Choose which cookies we may use. You can change this at any time from
        <strong> Cookie settings</strong> at the bottom of any page.</p>
      <ul className="cookie-list">
        <li>
          <div><h3>Essential</h3>
            <p>Keep the site secure, keep you signed in and remember this choice. The site cannot work without them.</p></div>
          <span className="cookie-always">Always on</span>
        </li>
        <li>
          <div><h3><label htmlFor={`${titleId}-analytics`}>Analytics</label></h3>
            <p>Google Analytics shows us which pages help visitors, so we can improve them. Off unless you turn it on.</p></div>
          <input id={`${titleId}-analytics`} className="cookie-switch" type="checkbox" role="switch"
            checked={analytics} onChange={(event) => setAnalytics(event.target.checked)} />
        </li>
      </ul>
      <div className="cookie-actions">
        <button type="button" className="cookie-link" onClick={() => setManage(false)}>Back</button>
        <button type="button" className="cookie-secondary" onClick={choose("denied")}>Reject all</button>
        <button type="button" className="cookie-primary" onClick={choose(analytics ? "granted" : "denied")}>Save preferences</button>
      </div>
    </> : <>
      <p className="cookie-text">We use essential cookies to run 9paisa securely. With your permission, we would also like to
        use analytics cookies to understand how our pages are used and improve them. Analytics cookies are set only if
        you accept, and you can change your choice at any time.</p>
      <div className="cookie-actions">
        <button type="button" className="cookie-link" onClick={() => setManage(true)}>Manage preferences</button>
        <button type="button" className="cookie-secondary" onClick={choose("denied")}>Reject all</button>
        <button type="button" className="cookie-primary" onClick={choose("granted")}>Accept all</button>
      </div>
    </>}
  </section>;
}
