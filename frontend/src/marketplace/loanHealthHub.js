// The Loan Health hub's sections (LoanHealth.jsx -> LoanHealthHub): what every help track includes, the four free
// help tracks, what each track covers, and the privacy and rights section. Our own 9paisa text: 9paisa gives
// guidance, checks that run in the browser and a callback from its team. It does not pull credit reports or monitor
// bureaus, so nothing here may promise that. All four tracks are paid (price below, per loan account per year).
// The checks and calculators stay free for all.
import { calculatorPath } from "./calculators.js";
import { creditPath } from "./creditScorePages.js";
import { healthPath } from "./loanHealthPages.js";

/** Included in every help track: [icon, title, text]. */
export const included = [
  ["bureau", "All four bureaus explained", "How TransUnion CIBIL, Experian, Equifax and CRIF High Mark report you, and where to get each free report."],
  ["check", "Loan readiness check", "Apply now, improve first or fix issues first, with the reasons, before an enquiry reaches your report."],
  ["percent", "EMI burden check", "The share of your income already going to EMIs, and the room left for a new one."],
  ["alert", "Early warning signs", "The patterns lenders worry about: missed EMIs, high card use and many recent applications."],
  ["edit", "Report error guidance", "How to raise a dispute with the bureau and the lender when an entry on your report is wrong."],
  ["phone", "Callback from a 9paisa expert", "Tell us the problem and our team calls or WhatsApps you with the next steps."],
];

/** The four help tracks. topic: the enquiry form's starting topic (app/services/enquiries.py TOPICS).
 *  price: shown on the card with "per loan account / year"; no price means the track is free. */
const PER_ACCOUNT = "per loan account / year";
export const tracks = [
  { key: "individual", icon: "user", name: "Individual Credit Health", who: "Salaried and self-employed people", topic: "readiness", popular: true,
    price: "₹1,999", priceNote: PER_ACCOUNT,
    points: ["Loan readiness check and verdict", "Credit score and report explained", "Rejection reasons and recovery plan", "Callback from a 9paisa expert"] },
  { key: "business", icon: "briefcase", name: "Business Credit Health", who: "Proprietors, partnerships, MSMEs", topic: "business",
    price: "₹4,999", priceNote: PER_ACCOUNT,
    points: ["What lenders check on a company", "Company credit report and rank explained", "GST, ITR and banking habits lenders read", "Business loan fit and documents"] },
  { key: "running", icon: "loop", name: "Running Loans Care", who: "Anyone repaying EMIs today", topic: "emi_burden",
    price: "₹1,999", priceNote: PER_ACCOUNT,
    points: ["EMI burden and prepayment plan", "Missed EMI: what to do first", "Closure, NOC and report update", "Settlement explained before you agree"] },
  { key: "employers", icon: "team", name: "Employee Credit Wellness", who: "Employers and HR teams", topic: "employer",
    price: "₹1,999", priceNote: PER_ACCOUNT,
    points: ["Guides staff can use on their own", "Private checks that run in the browser", "No individual data shared with the employer", "Callback for employees who ask for help"] },
];

/** What each track covers, in six areas: [icon, area, [points]]. Points may be [text, href]. */
export const capabilities = {
  individual: [
    ["start", "Getting started", ["Your income, EMIs and goal in one short form", "The loan types that fit your profile", [ "Free reports from each bureau", creditPath("free-cibil-score") ]]],
    ["alert", "Checks and early warning", [["Loan readiness verdict", healthPath("loan-readiness-check")], ["EMI burden (FOIR) check", healthPath("emi-burden-check")], ["Too many enquiries?", healthPath("too-many-loan-enquiries")]]],
    ["doc", "Guides and reports", [["Read your credit report", creditPath("credit-report")], ["How to raise your score", creditPath("how-to-increase-cibil-score")], ["Why loans get rejected", healthPath("why-loans-get-rejected")]]],
    ["edit", "Loan advice and documents", [["Documents checklist", healthPath("loan-documents-checklist")], "Which lender's policy fits you better", ["Rejection recovery plan", healthPath("loan-rejection-recovery-plan")]]],
    ["phone", "Support", ["A 9paisa expert calls or WhatsApps you", "Written reply on your private link", ["Report errors: raise a dispute", creditPath("credit-score-dispute-resolution")]]],
    ["tool", "Useful tools", [["Personal loan eligibility", calculatorPath("personal-loan-eligibility")], ["EMI calculator", "/marketplace/emi-calculator"], ["Prepayment calculator", calculatorPath("personal-loan-prepayment")]]],
  ],
  business: [
    ["start", "Getting started", ["Business type, vintage and turnover", "Promoters' own credit, which lenders read too", "The business loan types that fit"]],
    ["alert", "Checks and early warning", [["Business credit health", healthPath("business-credit-health")], "Cheque bounces and overdrawn limits", "Delayed GST filings and tax dues"]],
    ["doc", "Guides and reports", ["Company credit report and rank explained", "How lenders read bank statements", ["Why loans get rejected", healthPath("why-loans-get-rejected")]]],
    ["edit", "Loan advice and documents", [["Business loan eligibility", calculatorPath("business-loan-eligibility")], "GST returns, ITR and financials lenders ask for", "Secured or unsecured: what changes"]],
    ["phone", "Support", ["A 9paisa expert calls or WhatsApps you", "Written reply on your private link", "Help with the lender's questions"]],
    ["tool", "Useful tools", [["GST calculator", calculatorPath("gst")], ["EMI calculator", "/marketplace/emi-calculator"], ["Business loan", "/marketplace/business-loan"]]],
  ],
  running: [
    ["start", "Getting started", ["List your loans, EMIs and rates once", "See the total share of income going to EMIs", "Which loan costs you the most"]],
    ["alert", "Checks and early warning", [["Managing multiple loans", healthPath("managing-multiple-loans")], ["Missed EMI help", healthPath("missed-emi-help")], "Card use above 30% of the limit"]],
    ["doc", "Guides and reports", [["Closure, NOC and settlement", healthPath("loan-closure-noc-and-settlement")], "Check the bureau shows the loan as closed", "What settled or written-off means for you"]],
    ["edit", "Loan advice and documents", ["Prepay, part-pay or balance transfer", "Documents to collect when a loan closes", "When consolidation makes sense"]],
    ["phone", "Support", ["A 9paisa expert calls or WhatsApps you", "Written reply on your private link", "Help with the lender's questions"]],
    ["tool", "Useful tools", [["Personal loan prepayment", calculatorPath("personal-loan-prepayment")], ["Home loan prepayment", calculatorPath("home-loan-prepayment")], ["EMI calculator", "/marketplace/emi-calculator"]]],
  ],
  employers: [
    ["start", "Getting started", ["Tell us your team size and what staff ask about", "Share the free guides and checks with staff", "Staff use them privately, on their own phones"]],
    ["alert", "Checks and early warning", ["Signs of debt stress staff can check privately", ["Loan readiness check", healthPath("loan-readiness-check")], ["EMI burden check", healthPath("emi-burden-check")]]],
    ["doc", "Guides and reports", [["Employee credit wellness", healthPath("employee-credit-wellness")], "Guides staff can share at home", "No individual data shared with the employer"]],
    ["edit", "Loan advice and documents", ["Salary loans and advances explained", ["Documents checklist", healthPath("loan-documents-checklist")], "Avoiding loan app and fee frauds"]],
    ["phone", "Support", ["HR can send one enquiry for the team", "Employees can ask for their own callback", "Written replies on a private link"]],
    ["tool", "Useful tools", [["Personal loan eligibility", calculatorPath("personal-loan-eligibility")], ["SIP calculator", calculatorPath("sip")], ["EMI calculator", "/marketplace/emi-calculator"]]],
  ],
};

/** How it works: [icon, title, text]. */
export const steps = [
  ["search", "Check yourself first", "Run the free readiness and EMI checks. They take two minutes and stay in your browser."],
  ["chat", "Talk to a 9paisa expert", "Tell us what went wrong. We call or WhatsApp you and put the written answer on your private link."],
  ["flag", "Fix it, then apply", "Clear what holds you back and apply to one lender whose policy fits, not to five at once."],
];

/** The guide groups (loanHealthPages.js healthGroups): [icon, one line]. */
export const stages = {
  "Before you apply": ["check", "See what a lender will see before an enquiry reaches your report."],
  "After a rejection": ["loop", "Find the reason, fix it and apply again from a stronger position."],
  "Running loans": ["pulse", "Keep EMIs under control and close every loan cleanly."],
  "Business and employers": ["briefcase", "Company credit, filings and credit wellness at work."],
};

/** The rights section: rights under India's Digital Personal Data Protection Act, 2023. */
export const rights = [
  ["Access a summary", "Ask what personal data 9paisa holds about you and how it is used."],
  ["Correction and erasure", "Ask us to correct wrong details, or erase them once they are no longer needed."],
  ["Withdraw consent", "Withdraw your consent to be contacted at any time. We stop from then on."],
  ["Grievance redressal", "Raise any concern about how we handled your data and get a reply."],
];
