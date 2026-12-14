// Loan Health section: is a borrower ready for a loan, what to do after a rejection, and how to keep running loans
// healthy. 9paisa does not pull credit reports, monitor bureaus or ask for PAN: every page is general guidance, the
// tools work in the browser only, and lender and bureau decisions stay with them.
import { calculatorPath } from "./calculators.js";
import { creditPath } from "./creditScorePages.js";

export const healthPath = (slug) => slug ? `/marketplace/loan-health/${slug}` : "/marketplace/loan-health";

const emi = ["EMI Calculator", "/marketplace/emi-calculator"];
const dispute = ["Credit Score Dispute Resolution", creditPath("credit-score-dispute-resolution")];
const freeReport = ["Free CIBIL Score", creditPath("free-cibil-score")];
const improve = ["How to Increase CIBIL Score", creditPath("how-to-increase-cibil-score")];

export const healthPages = [
  // ---------------------------------------------------------------- before you apply
  {
    slug: "loan-readiness-check", name: "Loan Readiness Check", group: "Before you apply", tool: "readiness",
    summary: "Answer seven questions and see whether to apply now, improve first or fix issues first.",
    intro: "Most rejections can be predicted before you apply. Lenders look at the same few things: how much of your income already goes to EMIs, your score, recent missed payments, recent applications and any settled account. Check them yourself first, so one avoidable rejection does not cost you another enquiry on your report.",
    sections: [
      ["What the check looks at", [
        "EMI burden: your existing EMIs plus the new one, as a share of your monthly take-home income (FOIR).",
        "Credit score band: the range your latest bureau report shows.",
        "Missed payments in the last 12 months, on any loan or credit card.",
        "Loan and card applications in the last 6 months, which show as hard enquiries.",
        "Any account marked settled or written off, which lenders read as a past loss.",
      ]],
      ["How to read the result", [
        "Apply now: nothing in your answers usually stops an application. The lender still checks your documents and its own policy.",
        "Improve first: you may be approved, but at a higher rate or a lower amount. A few months of clean repayment can change that.",
        "Fix issues first: something in your answers commonly leads to a rejection. Applying now is likely to add an enquiry without a loan.",
      ]],
    ],
    faq: [
      ["Does this check affect my credit score?", "No. It runs only in your browser from the answers you give. Nothing is sent to a bureau or a lender, so no enquiry is recorded."],
      ["Is 'Apply now' a promise of approval?", "No. Each lender has its own rules for income, age, employer, property and location. The check only flags the common reasons for rejection."],
      ["What FOIR do lenders accept?", "It varies by lender and income. Many lenders keep total EMIs within roughly 40% to 60% of take-home income, with higher limits for higher incomes."],
    ],
    related: [emi, ["Personal Loan Eligibility", calculatorPath("personal-loan-eligibility")], freeReport],
  },
  {
    slug: "emi-burden-check", name: "EMI Burden (FOIR) Check", group: "Before you apply", tool: "burden",
    summary: "See how much of your income already goes to EMIs and how much room is left for a new one.",
    intro: "FOIR, the fixed obligations to income ratio, is the share of your monthly take-home income that goes to loan EMIs and other fixed repayments. It is one of the first numbers a lender works out, because it shows whether a new EMI fits your budget.",
    sections: [
      ["How lenders work it out", [
        "Add every running EMI, including car, two-wheeler, consumer durable and personal loans.",
        "Many lenders also count about 5% of your credit card outstanding as a monthly obligation, even if you pay in full.",
        "Divide the total by your net monthly income. Self-employed income is usually taken from the latest ITR, not bank credits.",
      ]],
      ["How to bring it down before applying", [
        "Close small loans with only a few EMIs left: the EMI drops off the calculation completely.",
        "Choose a longer tenure for the new loan, which lowers its EMI, then prepay when you can.",
        "Add an earning co-applicant whose income the lender can count.",
        "Pay credit card balances down before the statement date so a lower outstanding is reported.",
      ]],
    ],
    faq: [
      ["Is FOIR worked out on gross or net income?", "Most lenders use net (take-home) salary for salaried borrowers. Some use gross income for higher salaries. Ask the lender which they use."],
      ["Do EMIs that end next month still count?", "Usually yes, unless you close the loan first. Some lenders ignore loans with very few EMIs left; many do not."],
    ],
    related: [emi, ["Home Loan Eligibility", calculatorPath("home-loan-eligibility")], ["Business Loan Eligibility", calculatorPath("business-loan-eligibility")]],
  },
  {
    slug: "loan-documents-checklist", name: "Loan Documents Checklist", group: "Before you apply",
    summary: "The documents lenders ask for, and the small mismatches that delay or stop a file.",
    intro: "A complete, consistent file is approved faster. Many delays come from small mismatches: a name spelt differently on PAN and Aadhaar, a salary credit that does not match the salary slip, or an ITR that shows less income than the application.",
    sections: [
      ["Salaried applicants", [
        "KYC: PAN, Aadhaar or another address proof, and a photograph.",
        "Last 3 salary slips and the bank statement of the salary account for the last 6 months.",
        "Form 16 or the latest ITR, and an employment letter if you joined recently.",
      ]],
      ["Self-employed applicants", [
        "KYC of the applicant and the business: PAN, GST registration, Udyam or shop licence.",
        "ITR with computation of income for the last 2 to 3 years, with the balance sheet and profit and loss account.",
        "Current account statements for the last 12 months and GST returns for the same period.",
      ]],
      ["Check before you submit", [
        "Name, date of birth and address match across PAN, Aadhaar, bank account and the application.",
        "Income on the application matches the salary slips or ITR, not a rounded or hoped-for figure.",
        "Bank statements have no unexplained cheque bounces or large cash deposits just before applying.",
        "For property loans, the chain of title documents is complete and the approved plan matches the building.",
      ]],
    ],
    faq: [
      ["Why does the lender want bank statements if I give salary slips?", "Statements show that the salary actually arrives, and how you handle EMIs, bounces and balances during the month."],
      ["Can I submit documents online?", "Most lenders accept scanned or digital documents and verify the originals later. Use only the lender's own app, website or branch."],
    ],
    related: [["Home Loan Eligibility", calculatorPath("home-loan-eligibility")], emi],
  },
  {
    slug: "too-many-loan-enquiries", name: "Too Many Loan Enquiries", group: "Before you apply",
    summary: "Why applying to many lenders at once can hurt, and how to compare without the damage.",
    intro: "Each time you apply for a loan or card, the lender pulls your credit report and a hard enquiry is recorded. A few enquiries are normal. Many in a short time look like credit hunger, and some lenders decline an application on that alone.",
    sections: [
      ["What counts as an enquiry", [
        "Hard enquiry: a lender checks your report because you applied. It stays on the report and is visible to other lenders.",
        "Soft enquiry: you check your own report or a lender pre-screens you. It does not affect your score.",
        "Instant loan apps often pull your report when you only check an offer, so read before you tap.",
      ]],
      ["How to compare lenders safely", [
        "Work out your eligibility and EMI yourself first with calculators.",
        "Shortlist two or three lenders whose published criteria fit your profile, then apply one at a time.",
        "After a rejection, find out the reason before applying again.",
        "Space applications out: several within a few weeks hurt more than the same number over a year.",
      ]],
    ],
    faq: [
      ["How long do enquiries stay on my report?", "They remain visible on the report for a long time, but lenders mostly weigh the recent ones, typically those from the last 6 to 12 months."],
      ["Does checking offers on a loan aggregator create enquiries?", "It depends on the platform. Some only pre-screen (soft), others share your details with lenders who pull your report. Read the consent screen before you agree."],
    ],
    related: [freeReport, improve],
  },
  // ---------------------------------------------------------------- after a rejection
  {
    slug: "why-loans-get-rejected", name: "Why Loans Get Rejected", group: "After a rejection",
    summary: "The common reasons behind a loan rejection and how to find out which one applies to you.",
    intro: "Lenders do not always explain a rejection in detail, but most fall into a handful of reasons. Knowing which one applies tells you whether to fix something, wait, or try a lender whose policy fits you better.",
    sections: [
      ["Reasons that come from your credit report", [
        "A missed or late payment in the last 12 months, even a small one on a credit card.",
        "An account marked settled, written off or restructured.",
        "Too many recent applications, or a thin file with little credit history.",
        "A wrong entry: a loan that is not yours, or a closed loan still shown as active.",
      ]],
      ["Reasons that come from your profile", [
        "EMIs already take too large a share of income (high FOIR).",
        "Income below the lender's minimum, or income that cannot be proven with documents.",
        "Employer category, business type or location outside the lender's policy.",
        "Age at the end of the loan beyond the lender's limit, or for property loans, a title or approval issue.",
      ]],
      ["Finding the actual reason", [
        "Ask the lender for the reason in writing. Many will share the broad reason if you ask.",
        "Download your free credit report and check it line by line.",
        "Compare your FOIR and income with the lender's published criteria.",
      ]],
    ],
    faq: [
      ["Will one rejection lower my score?", "The rejection itself is not reported, but the enquiry from the application is. One enquiry has a small effect; several in a short time matter more."],
      ["Should I apply to another lender straight away?", "Only once you know the reason and it does not apply to the next lender. Otherwise you add another enquiry for the same result."],
    ],
    related: [freeReport, dispute],
  },
  {
    slug: "loan-rejection-recovery-plan", name: "Loan Rejection Recovery Plan", group: "After a rejection",
    summary: "A step-by-step plan for the 3 to 6 months after a rejection, so the next application succeeds.",
    intro: "A rejection is information. Most of the reasons behind it can be fixed or waited out within a few months. This plan sets out what to do in what order, so that your next application is made from a stronger position.",
    sections: [
      ["First 2 weeks: find the cause", [
        "Get the rejection reason from the lender, and download your free report from at least two bureaus.",
        "List every account, its status and any overdue amount. Mark anything that is not yours or is wrong.",
        "Work out your FOIR with all running EMIs.",
      ]],
      ["Month 1: fix what is wrong", [
        "Raise a dispute with the bureau for any wrong entry, with proof such as a closure letter or NOC.",
        "Clear any overdue amount, even a small one, and ask the lender to report the account as regular.",
        "Stop all new loan and card applications.",
      ]],
      ["Months 2 to 6: rebuild", [
        "Pay every EMI and card bill in full and on time; set up auto-debit.",
        "Keep card balances low against the limit and close small loans that are nearly paid off.",
        "Check your report again before applying, and apply to one lender whose criteria you meet.",
      ]],
    ],
    faq: [
      ["Can a settled account be changed to closed?", "Only by paying the lender the amount that was waived and getting a letter that the account is closed; the lender then updates the bureau. Ask the lender for the exact amount in writing."],
      ["How long until a missed payment stops hurting?", "It stays on the report, but its weight falls with time. Lenders focus most on the last 12 months, so a year of clean repayment helps a great deal."],
    ],
    related: [improve, dispute, ["Loan Readiness Check", healthPath("loan-readiness-check")]],
  },
  // ---------------------------------------------------------------- running loans
  {
    slug: "managing-multiple-loans", name: "Managing Multiple Loans", group: "Running loans", tool: "burden",
    summary: "Keep several EMIs under control: which to prepay first and when consolidation makes sense.",
    intro: "Several running loans are not a problem in themselves. The risk is the total: when EMIs take most of your income, one bad month can lead to a missed payment that stays on your report. Know your total burden and have a plan to bring it down.",
    sections: [
      ["Keep track", [
        "List every loan with its lender, EMI, rate, outstanding amount and end date.",
        "Set EMI dates close to your salary date, and keep one month of EMIs as a buffer in your account.",
        "Check your credit report twice a year to confirm every loan is reported correctly.",
      ]],
      ["Which loan to pay off first", [
        "Usually the one with the highest interest rate: credit card balances, then personal loans and app loans.",
        "Or the smallest balance, if closing it frees an EMI you need for a new loan application.",
        "Check foreclosure charges first. Floating-rate home loans for individuals have none.",
      ]],
      ["When consolidation helps", [
        "When one new loan at a lower rate replaces several costly ones and the total EMI falls.",
        "Compare the total cost, including processing fees and foreclosure charges, not just the EMI.",
        "Close the old loans and collect closure letters; do not keep them running alongside the new one.",
      ]],
    ],
    faq: [
      ["Is a balance transfer the same as consolidation?", "A balance transfer moves one loan to a lender with a lower rate. Consolidation combines several debts into one new loan. Both make sense only if the total cost falls."],
      ["Does closing a loan early hurt my score?", "No. A loan closed by full repayment is a positive entry. Only 'settled' or 'written off' hurt."],
    ],
    related: [["Home Loan Prepayment", calculatorPath("home-loan-prepayment")], ["Personal Loan Prepayment", calculatorPath("personal-loan-prepayment")], emi],
  },
  {
    slug: "missed-emi-help", name: "Missed EMI: What To Do", group: "Running loans",
    summary: "What happens after a missed EMI, and how to limit the damage to your credit report.",
    intro: "A missed EMI is reported to the credit bureaus as days past due. Paying quickly limits the damage: a payment a few days late is read very differently from one that is months overdue. If a problem will last longer, speak to the lender before it gets worse.",
    sections: [
      ["Straight away", [
        "Pay the overdue EMI and any charges as soon as you can, through the lender's own channels only.",
        "Keep the payment receipt, and check the next statement shows the account as regular.",
        "Fix the reason: a mandate failure, a low balance on the EMI date or a changed bank account.",
      ]],
      ["If you cannot pay for a while", [
        "Contact the lender in writing before the next EMI date and explain the situation.",
        "Ask what options it offers, for example a changed EMI date, a longer tenure or a short pause. These are at the lender's discretion.",
        "Get any arrangement in writing, and ask how it will be reported to the bureaus.",
      ]],
      ["Know your rights", [
        "Recovery agents must follow the RBI's fair practices code: no calls at odd hours, no threats and no harassment of family or colleagues.",
        "If the lender does not resolve a complaint within 30 days, you can escalate to the RBI Ombudsman at cms.rbi.org.in.",
      ]],
    ],
    faq: [
      ["How many days late is reported?", "Lenders report the number of days past due (DPD). Even a few days late can show up, so pay as early as possible."],
      ["Will restructuring show on my report?", "Yes, a restructured loan is usually flagged. It is still better than defaulting, but ask the lender how it will be reported."],
    ],
    related: [dispute, ["Managing Multiple Loans", healthPath("managing-multiple-loans")]],
  },
  {
    slug: "loan-closure-noc-and-settlement", name: "Loan Closure, NOC and Settlement", group: "Running loans",
    summary: "The difference between closed and settled, what to collect when a loan ends, and how to check the bureau.",
    intro: "How a loan ends matters as much as how it ran. A loan closed by full repayment is a positive entry on your report. A loan settled for less than the amount due is read by lenders as a loss, and can block new loans for years.",
    sections: [
      ["Closed or settled", [
        "Closed: you repaid everything that was due. This is the status you want.",
        "Settled: the lender accepted less than the amount due and wrote off the rest. Lenders treat it like a past default.",
        "Written off: the lender has stopped expecting repayment. It is the most serious status.",
      ]],
      ["What to collect when you close a loan", [
        "The No Objection Certificate (NOC) or closure letter, showing a zero balance.",
        "For a secured loan, the original property documents. RBI rules require lenders to return them within 30 days of full repayment, or pay compensation of ₹5,000 for each day of delay.",
        "For a vehicle loan, Form 35 to remove the lender's hypothecation from the registration certificate.",
      ]],
      ["Check the bureau after closure", [
        "Lenders send updates to the bureaus at least every 15 days, so the closure should appear within a few weeks.",
        "Download your report after about 30 to 45 days and check the account shows closed with a zero balance.",
        "If it does not, raise a dispute with the bureau and attach the NOC.",
      ]],
    ],
    faq: [
      ["Should I accept a settlement offer?", "Only if you truly cannot repay. It ends the immediate pressure but leaves a 'settled' status that most lenders read as a default."],
      ["How long does a bureau correction take?", "Under RBI rules, a credit bureau and the lender together must resolve a complaint within 30 days, or pay compensation of ₹100 for each day of delay."],
    ],
    related: [dispute, freeReport],
  },
  // ---------------------------------------------------------------- businesses and employers
  {
    slug: "business-credit-health", name: "Business Credit Health", group: "Business and employers",
    summary: "What lenders check on a company's credit: CMR rank, commercial report, filings and charges.",
    intro: "A business borrower is judged on two credit profiles: the promoters' personal reports and the business's own commercial report. Lenders also check that tax filings are regular and that assets offered as security are not already charged elsewhere.",
    sections: [
      ["The business's credit report", [
        "TransUnion CIBIL's company report includes the CIBIL MSME Rank (CMR), from 1 (lowest risk) to 10.",
        "It lists business loans, overdrafts, guarantees and any overdue or suit-filed accounts.",
        "Check it for loans that are closed but still shown as active, and for guarantees you have forgotten.",
      ]],
      ["Filings and records lenders read", [
        "GST returns filed on time, with turnover that matches the bank statements and the ITR.",
        "TDS deducted and deposited, and income tax returns filed for the last 2 to 3 years.",
        "Charges registered on business assets, visible with the Registrar of Companies and on CERSAI.",
        "A credit rating from an agency such as CRISIL, ICRA or CARE, where the business has one.",
      ]],
      ["Keep it healthy", [
        "Pay suppliers' and lenders' dues on time; delays are reported on the commercial report too.",
        "Get charges satisfied and removed when a secured loan is repaid.",
        "Keep the promoters' personal reports clean: a director's default affects the business's loan.",
      ]],
    ],
    faq: [
      ["Is the CMR the same as a CIBIL score?", "No. The CIBIL score is for individuals (300 to 900). The CMR is a rank from 1 to 10 for businesses with credit exposure, where 1 is the lowest risk."],
      ["Can a sole proprietor have a commercial report?", "Business loans taken in the business's name are reported commercially; a proprietor's loans are often reported on the personal report as well."],
    ],
    related: [["Business Loan Eligibility", calculatorPath("business-loan-eligibility")], ["Business Loan", "/marketplace/business-loan"]],
  },
  {
    slug: "employee-credit-wellness", name: "Employee Credit Wellness", group: "Business and employers",
    summary: "How employers can help staff manage debt and credit, while keeping personal data private.",
    intro: "Money worries show up at work as stress and lost focus. A credit wellness programme helps employees understand their credit, avoid costly app loans and plan repayments. It works only if employees trust that their personal data stays theirs.",
    sections: [
      ["What a programme can include", [
        "Sessions on credit reports, EMIs, card debt and spotting loan fraud.",
        "Free tools and one-to-one guidance that employees choose to use.",
        "Clear information on salary advances or employer loans, where the company offers them.",
      ]],
      ["Keep it private", [
        "Never ask employees for their credit reports or scores, and never use them for appraisals.",
        "Any personal data needs the employee's informed consent under the Digital Personal Data Protection Act, 2023.",
        "If a provider is involved, the employer should see only anonymous, combined figures.",
      ]],
    ],
    faq: [
      ["Can an employer check an employee's credit report?", "Not without the employee's consent, and it should never be a condition of employment or a factor in appraisals."],
      ["Is this financial advice?", "No. A wellness programme should explain options; decisions about loans stay with the employee and the lender."],
    ],
    related: [["Learn & Resources", "/marketplace/learn"], freeReport],
  },
];

export const healthGroups = [...new Set(healthPages.map(({ group }) => group))];
