// Learn & Resources: short original guides written for 9paisa.
export const articlePath = (slug) => slug ? `/marketplace/learn/${slug}` : "/marketplace/learn";

export const articles = [
  {
    slug: "how-emi-is-calculated", title: "How your EMI is calculated", category: "Loans", minutes: 4,
    summary: "Why early EMIs are mostly interest, and what changes when the rate or tenure moves.",
    sections: [
      ["The formula in plain words", [
        "An EMI is a fixed monthly payment that covers that month's interest plus part of the principal. Interest is charged on the balance still owed, so it is highest at the start.",
        "As the balance falls, less of each EMI goes to interest and more goes to principal. That is why prepaying early in the loan saves the most interest.",
      ]],
      ["What changes the EMI", [
        "A higher rate or a larger amount raises the EMI. A longer tenure lowers it but increases the total interest you pay.",
        "On a floating-rate loan, many lenders keep the EMI the same when rates rise and extend the tenure instead. Ask which your lender does.",
      ]],
      ["Check before you sign", [
        "Compare the total amount repayable, not just the EMI. Add processing fees and insurance if they are financed into the loan.",
      ]],
    ],
    related: [["EMI Calculator", "/marketplace/emi-calculator"], ["Home Loan Prepayment Calculator", "/marketplace/calculators/home-loan-prepayment"]],
  },
  {
    slug: "fixed-vs-floating-interest-rate", title: "Fixed or floating interest rate?", category: "Loans", minutes: 4,
    summary: "How each rate type behaves, and which suits a short or long loan.",
    sections: [
      ["Fixed rate", [
        "The rate stays the same for the period the lender fixes it, so your EMI is predictable. Some 'fixed' home loans are fixed only for the first few years, then switch to floating.",
      ]],
      ["Floating rate", [
        "The rate moves with the lender's benchmark. For most bank loans to individuals, that benchmark is an external rate such as the repo rate, so changes pass through after each reset date.",
        "Floating-rate loans to individuals usually carry no prepayment penalty, which makes part-payments easier.",
      ]],
      ["How to choose", [
        "For a short loan, the difference is small and predictability may matter more. For a 15 to 20 year home loan, compare the fixed premium with how rates could move, and check the switching fee.",
      ]],
    ],
    related: [["Home Loan", "/marketplace/home-loan"], ["Home Loan EMI Calculator", "/marketplace/calculators/home-loan-emi"]],
  },
  {
    slug: "what-lenders-check", title: "What lenders check before approving a loan", category: "Loans", minutes: 5,
    summary: "Income, existing EMIs, credit history and documents: how each one is weighed.",
    sections: [
      ["Repayment capacity", [
        "Lenders compare your total EMIs, including the new one, with your income. This share is often called FOIR. A lower share leaves more room for the new loan.",
      ]],
      ["Credit history", [
        "Your credit report shows whether you have paid on time, how much you already owe and how often you have applied recently.",
      ]],
      ["Stability and documents", [
        "Salaried applicants are asked for salary slips, bank statements and employment details. Self-employed applicants usually show income tax returns, business bank statements and proof that the business has run for some years.",
        "For a secured loan, the lender also values the property or asset and checks its legal title.",
      ]],
    ],
    related: [["Personal Loan Eligibility Calculator", "/marketplace/calculators/personal-loan-eligibility"], ["Credit Report", "/marketplace/credit-score/credit-report"]],
  },
  {
    slug: "reading-your-credit-report", title: "Reading your credit report in ten minutes", category: "Credit", minutes: 5,
    summary: "The four sections to read, and the status words that worry lenders.",
    sections: [
      ["Start with accounts", [
        "List every loan and card the report shows. Anything you do not recognise is the first thing to dispute.",
      ]],
      ["Then payment history", [
        "Look for any month marked as late. A single late payment matters less than a recent run of them.",
      ]],
      ["Watch the status", [
        "'Settled' and 'written off' tell a lender it did not get its money back in full. If you can, repay and ask for the account to be reported as closed.",
      ]],
      ["Finish with enquiries", [
        "Several hard enquiries in a few weeks can suggest you are short of credit. Space out applications.",
      ]],
    ],
    related: [["Credit Score Dispute Resolution", "/marketplace/credit-score/credit-score-dispute-resolution"], ["How to Increase CIBIL Score", "/marketplace/credit-score/how-to-increase-cibil-score"]],
  },
  {
    slug: "prepay-or-invest", title: "Prepay your loan or invest the money?", category: "Planning", minutes: 5,
    summary: "A simple way to compare a guaranteed saving with an uncertain return.",
    sections: [
      ["Prepaying is a guaranteed return", [
        "Every rupee prepaid saves interest at your loan rate. On a 10% loan, that is like earning 10% with no risk, before any tax benefit you may lose on interest.",
      ]],
      ["Investing may earn more, with risk", [
        "Market-linked investments can beat the loan rate over long periods but can also fall. Compare after-tax returns, not headline returns.",
      ]],
      ["A balanced approach", [
        "Keep an emergency fund first. Then prepay high-rate loans such as personal loans and card balances, and weigh investing against lower-rate loans such as home loans.",
      ]],
    ],
    related: [["Personal Loan Prepayment Calculator", "/marketplace/calculators/personal-loan-prepayment"], ["SIP Calculator", "/marketplace/calculators/sip"]],
  },
  {
    slug: "home-loan-documents", title: "Documents to keep ready for a home loan", category: "Loans", minutes: 4,
    summary: "A checklist for identity, income and property papers.",
    sections: [
      ["Identity and address", [
        "PAN, Aadhaar or another address proof, and photographs for every applicant.",
      ]],
      ["Income", [
        "Salaried: recent salary slips, Form 16 and six months of bank statements. Self-employed: two or three years of income tax returns with financials, and business bank statements.",
      ]],
      ["Property", [
        "Sale agreement, title documents, approved building plan and, for a new project, the builder's approvals. The lender's legal team checks these before it disburses.",
      ]],
    ],
    related: [["Home Loan Eligibility Calculator", "/marketplace/calculators/home-loan-eligibility"], ["Home Loan", "/marketplace/home-loan"]],
  },
  {
    slug: "secured-vs-unsecured-loans", title: "Secured and unsecured loans", category: "Loans", minutes: 3,
    summary: "Why a loan against security is usually cheaper, and what you put at stake.",
    sections: [
      ["Secured loans", [
        "Home loans, loans against property, gold loans and car loans are backed by an asset. Because the lender can recover the asset, rates are usually lower and tenures longer.",
      ]],
      ["Unsecured loans", [
        "Personal loans and credit cards rely on your income and credit history alone, so rates are higher and amounts smaller.",
      ]],
      ["The trade-off", [
        "A secured loan costs less but puts the asset at risk if you cannot repay. Borrow against an asset only for a need you can plan repayments for.",
      ]],
    ],
    related: [["Loan Against Property", "/marketplace/loan-against-property"], ["Personal Loan", "/marketplace/personal-loan"]],
  },
  {
    slug: "avoid-loan-fraud", title: "How to spot a loan fraud", category: "Safety", minutes: 4,
    summary: "Warning signs of fake lenders and what to do if you are targeted.",
    sections: [
      ["Warning signs", [
        "Being asked to pay a 'processing' or 'insurance' fee before the loan is approved or disbursed.",
        "Approval promised without any check of income or credit history.",
        "Requests for OTPs, card PINs or remote access to your phone.",
        "Apps that ask to read your contacts and photos before showing an offer.",
      ]],
      ["Check the lender", [
        "Lend only from a bank or an RBI-regulated NBFC. A lending app should name the regulated lender behind each loan and give you a key fact statement before you accept.",
      ]],
      ["If you are targeted", [
        "Stop contact, keep the messages, and report it at the national cyber crime portal or helpline 1930. Tell your bank at once if money has left your account.",
      ]],
    ],
    related: [["CIBIL Score Check by PAN", "/marketplace/credit-score/cibil-score-check-by-pan"], ["Credit Card Bill Payment Guide", "/marketplace/bill-payments/credit-card-bill"]],
  },
];

export const articleCategories = [...new Set(articles.map(({ category }) => category))];
