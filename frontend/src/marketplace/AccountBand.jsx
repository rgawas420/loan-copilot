import "./accountBand.css";

// The sign-in panel on the Marketplace Home and every loan page. Signed out: Sign in and Create free account
// (both open /sign-in; ?mode=register opens the sign-up form). Signed in: a welcome back and a way into Loan Copilot.

const perks = [
  ["✓", "Save your eligibility checks"],
  ["◷", "Pick up where you left off"],
  ["☺", "Guided help from Loan Copilot"],
];

// "Home Loan" -> "home loan", keeping names and initialisms: "Mudra loan", "MSME loan"
const inSentence = (name) => name.toLowerCase().replace(/\bmudra\b/g, "Mudra").replace(/\b(msme|nri|pm|sme|cgtmse|emi)\b/g, (word) => word.toUpperCase());

export default function AccountBand({ signedIn, loan: loanName }) {
  const loan = loanName && inSentence(loanName);
  const title = loan ? `Sign in to plan your ${loan} in one place` : "Sign in to keep all your loan plans in one place";
  const welcome = loan ? `Welcome back. Continue planning your ${loan} in Loan Copilot.` : "Welcome back. Continue your loan plans in Loan Copilot.";
  if (signedIn) {
    return <section className="mp-account mp-account-in" aria-label="Your account">
      <div className="mp-account-badge" aria-hidden="true">✓</div>
      <div className="mp-account-copy">
        <p className="mp-account-kicker">You are signed in</p>
        <h2>{welcome}</h2>
      </div>
      <div className="mp-account-actions">
        <a className="mp-account-primary" href="/copilot">Open Loan Copilot <span aria-hidden="true">→</span></a>
      </div>
    </section>;
  }
  return <section className="mp-account" aria-labelledby="mp-account-title">
    <div className="mp-account-badge" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="12" cy="8" r="4" /><path d="M4 20c1.6-3.6 4.5-5.4 8-5.4s6.4 1.8 8 5.4" />
      </svg>
    </div>
    <div className="mp-account-copy">
      <p className="mp-account-kicker">Your 9paisa account</p>
      <h2 id="mp-account-title">{title}</h2>
      <ul className="mp-account-perks">{perks.map(([icon, label]) => <li key={label}><span aria-hidden="true">{icon}</span>{label}</li>)}</ul>
    </div>
    <div className="mp-account-actions">
      <a className="mp-account-primary" href="/sign-in">Sign in <span aria-hidden="true">→</span></a>
      <a className="mp-account-secondary" href="/sign-in?mode=register">Create free account</a>
      <p className="mp-account-trust"><span aria-hidden="true">🔒</span> Free · Secure sign-in · No effect on your credit score</p>
    </div>
  </section>;
}
