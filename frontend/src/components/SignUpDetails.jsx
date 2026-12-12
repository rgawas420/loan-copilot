import { useState } from "react";
import { api } from "../api.js";

// The mobile on every sign-up, and a Channel Partner applicant's PIN, place, firm and referrer
// (CHANNEL_PARTNER_APPROVAL_PROMPT.md stages 2 and 4): the sign-up form, a new Google account's step, the
// applicant's status page and a General User's application use the same fields.

export const PIN_RE = /^[1-9]\d{5}$/;
export const MOBILE_RE = /^[6-9]\d{9}$/;
/** "+91 98765 43210" -> "9876543210" (the server stores the same 10 digits). */
export const cleanMobile = (v) => { let d = (v || "").replace(/\D/g, ""); if (d.length === 12 && d.startsWith("91")) d = d.slice(2); else if (d.length === 11 && d.startsWith("0")) d = d.slice(1); return d; };
export const EMPTY = { name: "", email: "", password: "", mobile: "", pin: "", city: "", district: "", state: "", firm_name: "", referred_by: "" };
export const PARTNER_FIELDS = ["pin", "city", "district", "state", "firm_name", "referred_by"];

/** The mobile on every sign-up, and a Channel Partner applicant's PIN, place, firm and referrer (PARTNER_APPROVAL=on).
 *  Used by the sign-up form and by the step a new Google account goes through (English, like the rest of sign-in),
 *  and by the signed-in partner screens, which pass tr (i18n t) so the labels follow the screen language. */
const same = (s) => s;
export default function SignUpDetails({ form, set, setForm, applicant, invalid, idPrefix = "su", part = "all", tr = same }) {
  const [pinNote, setPinNote] = useState("");
  async function pin(e) {
    const v = e.target.value.replace(/\D/g, "").slice(0, 6);
    setForm((f) => ({ ...f, pin: v }));
    setPinNote("");
    if (v.length !== 6) return;
    try {
      const p = await api.pin(v);
      setForm((f) => ({ ...f, city: p.city || f.city, district: p.district || f.district, state: p.state || f.state }));
      setPinNote(tr("Filled from the PIN code. Correct it if needed."));
    } catch { setPinNote(tr("PIN code not found: type your city and state.")); }
  }
  return (
    <>
      {part !== "partner" && (
      <label className="field" htmlFor={`${idPrefix}-mobile`}>
        <span>{tr("Mobile number")}</span>
        <div className="ba-prefix"><span aria-hidden="true">+91</span>
          <input id={`${idPrefix}-mobile`} type="tel" inputMode="numeric" autoComplete="tel-national" required maxLength={14}
                 value={form.mobile} onChange={set("mobile")} aria-label={tr("10-digit mobile number")} {...invalid} />
        </div>
      </label>
      )}
      {applicant && part !== "mobile" && (
        <>
          <label className="field">
            <span>{tr("PIN code")}</span>
            <input inputMode="numeric" autoComplete="postal-code" required maxLength={6} value={form.pin} onChange={pin} {...invalid} />
          </label>
          {pinNote && <p className="field-hint">{pinNote}</p>}
          {(form.pin.length === 6 || form.city || form.state) && (
            <div className="ba-two">
              <label className="field"><span>{tr("City")}</span>
                <input autoComplete="address-level2" maxLength={80} value={form.city} onChange={set("city")} /></label>
              <label className="field"><span>{tr("State")}</span>
                <input autoComplete="address-level1" maxLength={60} value={form.state} onChange={set("state")} /></label>
            </div>
          )}
          <label className="field">
            <span>{tr("Firm or business name")} <small className="muted">({tr("optional")})</small></span>
            <input autoComplete="organization" maxLength={120} value={form.firm_name} onChange={set("firm_name")} />
          </label>
          <label className="field">
            <span>{tr("Referred by")} <small className="muted">({tr("optional")})</small></span>
            <input maxLength={120} value={form.referred_by} onChange={set("referred_by")} />
          </label>
        </>
      )}
    </>
  );
}

