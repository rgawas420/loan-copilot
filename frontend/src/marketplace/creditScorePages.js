// Credit Score section. 9paisa does not pull credit reports or ask for PAN:
// every page explains the subject and points to the credit bureaus themselves.
export const creditPath = (slug) => slug ? `/marketplace/credit-score/${slug}` : "/marketplace/credit-score";

export const bureaus = [
  ["TransUnion CIBIL", "https://www.cibil.com"],
  ["Experian India", "https://www.experian.in"],
  ["Equifax India", "https://www.equifax.co.in"],
  ["CRIF High Mark", "https://www.crifhighmark.com"],
];

export const scoreBands = [
  { range: "750 – 900", label: "Strong", note: "Usually seen as low risk. Expect the widest choice of lenders and terms." },
  { range: "700 – 749", label: "Good", note: "Most lenders will consider the application; pricing may vary." },
  { range: "650 – 699", label: "Fair", note: "Some lenders may ask for more documents, a co-applicant or security." },
  { range: "300 – 649", label: "Needs work", note: "Fix overdue accounts and high balances before applying again." },
];

const bureauPage = (slug, bureau, name, extra) => ({
  slug, name, group: "Free credit reports",
  summary: `How to get your free ${name.replace("Free ", "")} report directly from ${bureau}.`,
  intro: `${bureau} is one of the four credit bureaus licensed in India. Under RBI rules, every bureau must give you one free full credit report a year, including the score, when you ask for it on the bureau's own website.`,
  sections: [
    ["How to get it", [
      `Go to the official ${bureau} website and choose the free annual report option.`,
      "Verify your identity with the details the bureau asks for, usually your name, date of birth, PAN and mobile number.",
      "Download the report and keep a copy so you can compare it with the next one.",
    ]],
    ["What to look at first", extra],
  ],
  faq: [
    [`Is a ${bureau} score the same as other bureau scores?`, "No. Each bureau gets data from the lenders that report to it and uses its own scoring model, so scores often differ by a few points."],
    ["Does checking my own report lower my score?", "No. Checking your own report is a soft enquiry. Only lender enquiries made when you apply for credit are recorded as hard enquiries."],
  ],
  bureau: true,
});

export const creditPages = [
  bureauPage("free-cibil-score", "TransUnion CIBIL", "Free CIBIL Score", [
    "The account section: every loan and card in your name, with its payment history month by month.",
    "Days past due (DPD) columns: any number other than 0 or 'STD' means a late payment was reported.",
    "The enquiry section: applications made in your name that you do not recognise.",
  ]),
  bureauPage("free-experian-score", "Experian India", "Free Experian Score", [
    "Accounts reported as settled or written off, which lenders read very differently from closed.",
    "The total of current balances against your total credit limits.",
    "Addresses and phone numbers on file, which can show identity mix-ups.",
  ]),
  bureauPage("free-equifax-score", "Equifax India", "Free Equifax Score", [
    "Accounts that you closed but that are still shown as active.",
    "Your date of birth and PAN, since a wrong identifier can attach someone else's loan to you.",
    "The age of your oldest account, which adds to the length of your credit history.",
  ]),
  bureauPage("free-crif-score", "CRIF High Mark", "Free CRIF Score", [
    "Microfinance and small-ticket loans, which are often reported to CRIF High Mark.",
    "Group or joint loans where you are a co-borrower or guarantor.",
    "Overdue amounts on any account, even small ones.",
  ]),
  {
    slug: "cibil-score-check-by-pan", name: "CIBIL Score Check by PAN", group: "Check your score",
    summary: "Why bureaus ask for PAN, and how to use it safely.",
    intro: "Credit bureaus use your PAN as the main way to match loans and cards to you. You will be asked for it when you request your own report, but you should only enter it on the bureau's official site or a lender you are applying to.",
    sections: [
      ["Using PAN safely", [
        "Type the bureau's address yourself rather than following links in messages or ads.",
        "Never share PAN together with an OTP with anyone who calls offering a free score or a loan.",
        "9paisa does not ask for your PAN to show a score.",
      ]],
      ["If the report does not match you", [
        "A loan you never took may mean your PAN was misused or mistyped by a lender.",
        "Raise a dispute with the bureau and contact the lender that reported the account.",
        "Consider filing a police complaint if you suspect identity fraud.",
      ]],
      ["Steps to check your score with PAN", [
        "Open the bureau's official website by typing its address, and choose the free annual report.",
        "Enter your name, date of birth, PAN and mobile number exactly as they appear on your PAN card.",
        "Confirm the one-time password sent to your own mobile, then answer any questions the bureau asks about your loans.",
        "Download the report, check that the PAN and personal details are yours, and keep the file safe.",
      ]],
    ],
    faq: [
      ["Can I check my score without PAN?", "Some bureaus accept other identity documents, but PAN is the most reliable match. Check the bureau's own instructions."],
      ["Is a score shown on an app the same as my bureau score?", "Apps show a score from one bureau, sometimes updated less often. For a lending decision, the lender pulls its own report."],
      ["Does checking my score by PAN lower it?", "No. Checking your own score is a soft enquiry and is not counted against you. Only applications for credit lead to hard enquiries."],
      ["What if my PAN shows no score?", "You may have too little credit history, often because you have never had a loan or card. A small card used lightly and paid in full can help build a history."],
    ],
  },
  {
    slug: "how-to-increase-cibil-score", name: "How to Increase CIBIL Score", group: "Improve your score",
    summary: "The habits that move a score over months, not days.",
    intro: "A credit score reflects how you have handled credit over time. No service can raise it overnight; what helps is a run of on-time payments, lower balances and fewer new applications.",
    sections: [
      ["What helps most", [
        "Pay every EMI and card bill by the due date. Set up auto-debit for at least the minimum due.",
        "Keep card balances well below the limit. Many lenders prefer to see usage under about 30%.",
        "Clear overdue amounts first, then ask the lender to report the account as closed, not settled.",
        "Space out loan and card applications, since each one adds a hard enquiry.",
      ]],
      ["What does not help", [
        "Closing your oldest card, which shortens your history and lowers your total limit.",
        "Paying anyone who promises to 'repair' or delete accurate entries.",
        "Settling a loan for less than you owe, which stays on the report as settled.",
      ]],
    ],
    faq: [
      ["How long does it take to see a change?", "Lenders report every month, so improvements show over two or three reporting cycles. Recovering from serious defaults takes longer."],
      ["Will a new credit card raise my score?", "It can lower your utilisation, but the application adds an enquiry and a new account. It helps only if you use it lightly and pay in full."],
    ],
    tool: "utilisation",
  },
  {
    slug: "credit-score-for-personal-loan", name: "Credit Score for Personal Loan", group: "Score by product",
    summary: "Why unsecured lenders lean on your score, and what else they check.",
    intro: "A personal loan has no security, so the lender relies heavily on your credit history and income. Your score helps decide whether you are approved and the rate you are offered.",
    sections: [
      ["What the lender reads in your report", [
        "Any late payment in the last 12 to 24 months.",
        "How many unsecured loans and cards you already have.",
        "Recent enquiries, which can suggest you are applying in several places at once.",
      ]],
      ["If your score is lower", [
        "Apply for a smaller amount or a shorter term you can comfortably repay.",
        "Ask your salary-account bank first, since it can see your income history.",
        "Fix report errors before you apply rather than after a rejection.",
      ]],
    ],
    faq: [
      ["Is there a minimum score for a personal loan?", "Each lender sets its own cut-off and does not always publish it. A score in the higher bands improves your choice of lenders and rates."],
      ["Can I get a loan with no credit history?", "Some lenders lend to first-time borrowers on the strength of income and employer. Expect a smaller amount or a higher rate at first."],
    ],
    tool: "bands",
    related: [["Personal Loan", "/marketplace/personal-loan"], ["Personal Loan Eligibility Calculator", "/marketplace/calculators/personal-loan-eligibility"]],
  },
  {
    slug: "credit-score-for-credit-card", name: "Credit Score for Credit Card", group: "Score by product",
    summary: "How card issuers use your score to set approval and limits.",
    intro: "Card issuers use your score and income to decide whether to approve you and how high to set the limit. Once you have a card, the way you use it becomes one of the biggest influences on your score.",
    sections: [
      ["Before you apply", [
        "Compare the card's fee and reward terms with how you actually spend.",
        "Avoid applying for several cards in the same month.",
        "If you have no history, a card against a fixed deposit can help you build one.",
      ]],
      ["After approval", [
        "Pay the total due each month, not only the minimum.",
        "Keep the balance low compared with the limit, even if you pay in full.",
        "Keep older cards open if they have no fee, to keep your history long.",
      ]],
    ],
    faq: [
      ["Does a higher limit help my score?", "A higher limit lowers your utilisation for the same spending, which can help, as long as you do not spend more."],
      ["Does a declined card application affect my score?", "The enquiry is recorded whether or not you are approved. Several in a short time can lower your score."],
    ],
    tool: "utilisation",
    related: [["Credit Card Bill Payment Guide", "/marketplace/bill-payments/credit-card-bill"], ["Credit Card Rewards Calculator", "/marketplace/calculators/credit-card-rewards"]],
  },
  {
    slug: "credit-report", name: "Credit Report", group: "Understand your report",
    summary: "What each part of your credit report means.",
    intro: "Your credit report is the record a bureau keeps of your loans, cards and repayments. The score is a summary of it; lenders often read the report itself before deciding.",
    sections: [
      ["The main sections", [
        "Personal and contact details, including PAN, date of birth and addresses.",
        "Accounts: every loan and card, its limit or amount, current balance and status.",
        "Payment history: a month-by-month record of whether each account was paid on time.",
        "Enquiries: lenders that pulled your report when you applied.",
      ]],
      ["Status words to know", [
        "Closed: the account was repaid in full.",
        "Settled: the lender accepted less than the full amount owed. Lenders treat this as a negative.",
        "Written off: the lender has stopped expecting payment. This is a serious negative.",
        "Suit filed or wilful default: legal action has been reported against the account.",
      ]],
      ["How to read the payment history", [
        "Each month is shown as days past due (DPD). '0', '000' or 'STD' means the account was paid on time that month.",
        "A number such as 30, 60 or 90 means the payment was that many days late. 'SMA' marks an account showing early stress, and 'SUB', 'DBT' or 'LSS' mark accounts classed as non-performing.",
        "Read the most recent 12 to 24 months first, since lenders weigh them most.",
      ]],
      ["How often to check", [
        "Get your free report from each bureau at least once a year, and before applying for a large loan.",
        "Check again a month or two after closing a loan or raising a dispute, to confirm the change was reported.",
      ]],
    ],
    faq: [
      ["How long do late payments stay on the report?", "Payment history is shown for several years. Recent behaviour carries the most weight, so steady on-time payments reduce the effect over time."],
      ["Why is a loan I closed still showing?", "Closed accounts stay on the report as part of your history. If it shows as active after closure, ask the lender to update the bureau."],
      ["Why do my reports from different bureaus differ?", "Not every lender reports to every bureau at the same time, and each bureau uses its own scoring model. Small differences are normal; a missing or extra account is worth checking."],
    ],
  },
  {
    slug: "credit-score-dispute-resolution", name: "Credit Score Dispute Resolution", group: "Understand your report",
    summary: "How to correct a wrong entry in your credit report.",
    intro: "If your report shows a loan that is not yours, a wrong balance or a late payment you made on time, you can raise a dispute with the bureau. The bureau checks with the lender that reported the entry.",
    sections: [
      ["How to raise a dispute", [
        "Download your latest report and note the account and the field that is wrong.",
        "Raise the dispute on the bureau's official website, using its dispute or correction form.",
        "Attach proof such as a no-dues certificate, closure letter or bank statement.",
        "Contact the lender as well, because the correction must come from the lender's records.",
      ]],
      ["If it is not resolved", [
        "Escalate through the lender's grievance redressal officer.",
        "If the lender does not resolve it, you can complain under the RBI's complaint scheme through its official portal.",
        "Keep copies of every message and reference number.",
      ]],
      ["What you can dispute", [
        "An account or enquiry that does not belong to you.",
        "A wrong balance, credit limit or sanctioned amount.",
        "A late payment reported for a month you paid on time.",
        "A closed loan still shown as active, or a status of settled where you paid in full.",
        "Wrong personal details, such as your name, date of birth, PAN or address.",
      ]],
      ["Proof to keep ready", [
        "The no-dues or closure certificate from the lender for a repaid loan.",
        "Bank statements showing the EMI or card payment on or before the due date.",
        "Your PAN and an identity proof, in case the bureau needs to confirm who you are.",
      ]],
    ],
    faq: [
      ["How long does a dispute take?", "RBI rules set time limits for bureaus and lenders to resolve disputes, and compensation can apply for delays. Under the current framework a complaint should be resolved within 30 days of being raised with the bureau. Check the bureau's page for the current timeline."],
      ["Can a dispute remove an accurate late payment?", "No. Disputes correct errors. Accurate history stays on the report."],
      ["Does raising a dispute lower my score?", "No. The account may be marked as under dispute while it is checked, but raising a dispute does not count against your score."],
    ],
  },
  {
    slug: "credit-health-improvement", name: "Credit Health Improvement", group: "Improve your score",
    summary: "A 90-day plan to review and steady your credit.",
    intro: "Good credit health means more than a number: it is knowing what you owe, paying it on time and keeping room in your budget. This plan helps you review everything once and then keep it on track.",
    sections: [
      ["Days 1 to 30: review", [
        "Get your free report from at least one bureau and list every account.",
        "Mark anything overdue, anything you do not recognise and any wrong status.",
        "Add up your EMIs and compare them with your monthly take-home income.",
      ]],
      ["Days 31 to 90: fix and steady", [
        "Clear overdue amounts and dispute any errors.",
        "Set auto-debit for EMIs and at least the minimum on cards.",
        "Bring card balances down and avoid new applications for now.",
        "Check your report again after two reporting cycles.",
      ]],
    ],
    faq: [
      ["How much of my income should go to EMIs?", "Many lenders look at total EMIs as a share of income. Keeping them well under half of take-home pay leaves room for savings and emergencies."],
      ["Should I consolidate my debts?", "A consolidation loan can help if it lowers the rate and you stop using the cards you paid off. Compare total cost, not just the EMI."],
    ],
    tool: "utilisation",
    related: [["Debt Consolidation Loan", "/marketplace/loans/debt-consolidation-loan"]],
  },
];

export const creditGroups = [...new Set(creditPages.map(({ group }) => group))];
