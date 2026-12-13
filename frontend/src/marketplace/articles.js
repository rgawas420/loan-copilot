// Learn & Resources: short original guides written for 9paisa.
export const articlePath = (slug) => slug ? `/marketplace/learn/${slug}` : "/marketplace/learn";

export const articles = [
  {
    slug: "how-emi-is-calculated", title: "How your EMI is calculated", category: "Loans", minutes: 5,
    summary: "Why early EMIs are mostly interest, and what changes when the rate or tenure moves.",
    sections: [
      ["The formula in plain words", [
        "An EMI is a fixed monthly payment that covers that month's interest plus part of the principal. Interest is charged on the balance still owed, so it is highest at the start.",
        "Lenders use the same formula: EMI = P × r × (1 + r)^n ÷ ((1 + r)^n − 1), where P is the loan amount, r is the monthly rate (the yearly rate divided by 12, as a fraction) and n is the number of monthly instalments.",
        "As the balance falls, less of each EMI goes to interest and more goes to principal. That is why prepaying early in the loan saves the most interest.",
      ]],
      ["A worked example", [
        "Take a loan of ₹10 lakh at 9% a year for 20 years. The monthly rate is 0.75% and there are 240 instalments, so the EMI comes to about ₹8,997.",
        "In the first month, interest on ₹10 lakh at 0.75% is ₹7,500, so only about ₹1,497 of the EMI reduces the loan. Over the full 20 years you repay about ₹21.6 lakh, of which roughly ₹11.6 lakh is interest.",
        "Cut the tenure to 10 years and the EMI rises to about ₹12,668, but total interest falls to roughly ₹5.2 lakh: less than half.",
      ]],
      ["What changes the EMI", [
        "A higher rate or a larger amount raises the EMI. A longer tenure lowers it but increases the total interest you pay.",
        "On a floating-rate loan, many lenders keep the EMI the same when rates rise and extend the tenure instead. Ask which your lender does, and whether you can choose a higher EMI to keep the original end date.",
        "If the loan is disbursed in stages, as with a home under construction, you usually pay interest only on the amount released (pre-EMI) until the full loan is paid out.",
      ]],
      ["Check before you sign", [
        "Compare the total amount repayable, not just the EMI. Add processing fees and insurance if they are financed into the loan.",
        "Ask for the key fact statement and the repayment schedule. Together they show the annual percentage rate, every charge and how each EMI is split between interest and principal.",
      ]],
    ],
    related: [["EMI Calculator", "/marketplace/emi-calculator"], ["Home Loan Prepayment Calculator", "/marketplace/calculators/home-loan-prepayment"]],
  },
  {
    slug: "fixed-vs-floating-interest-rate", title: "Fixed or floating interest rate?", category: "Loans", minutes: 5,
    summary: "How each rate type behaves, and which suits a short or long loan.",
    sections: [
      ["Fixed rate", [
        "The rate stays the same for the period the lender fixes it, so your EMI is predictable. Some 'fixed' home loans are fixed only for the first few years, then switch to floating.",
        "Fixed rates are usually set a little higher than the floating rate on the same day. That premium is what you pay for certainty, and you keep paying it even if market rates fall.",
      ]],
      ["Floating rate", [
        "The rate moves with the lender's benchmark. For most bank loans to individuals, that benchmark is an external rate such as the repo rate, so changes pass through after each reset date.",
        "Floating-rate loans to individuals usually carry no prepayment penalty, which makes part-payments easier.",
        "When the rate is reset, RBI's rules ask lenders to tell you clearly and to let you choose between a higher EMI and a longer tenure, or to switch to a fixed rate if the lender offers one.",
      ]],
      ["What a rate change does", [
        "Take a ₹30 lakh home loan over 20 years. At 8.5% the EMI is about ₹26,035. If the rate rises to 9%, the EMI goes up by about ₹957 a month to ₹26,992.",
        "If the lender keeps the EMI at ₹26,035 instead, the loan runs about 27 months longer. The extra interest is far larger than the ₹957 a month you avoided, so ask for the higher EMI if you can afford it.",
      ]],
      ["How to choose", [
        "For a short loan, the difference is small and predictability may matter more. For a 15 to 20 year home loan, compare the fixed premium with how rates could move, and check the switching fee.",
        "Read whether the fixed rate is truly fixed for the whole loan or only for a few years, and what happens after that.",
        "Whichever you pick, leave room in your budget for the EMI to rise, and keep an emergency fund so a rate change does not force you to miss an EMI.",
      ]],
    ],
    related: [["Home Loan", "/marketplace/home-loan"], ["Home Loan EMI Calculator", "/marketplace/calculators/home-loan-emi"]],
  },
  {
    slug: "what-lenders-check", title: "What lenders check before approving a loan", category: "Loans", minutes: 5,
    summary: "Income, existing EMIs, credit history and documents: how each one is weighed.",
    sections: [
      ["Repayment capacity", [
        "Lenders compare your total EMIs, including the new one, with your income. This share is often called FOIR (fixed obligations to income ratio). A lower share leaves more room for the new loan.",
        "For example, if you take home ₹80,000 a month and already pay ₹15,000 in EMIs, a lender that allows 50% would see room for a new EMI of up to about ₹25,000. Each lender sets its own limit, often higher for larger incomes.",
      ]],
      ["Credit history", [
        "Your credit report shows whether you have paid on time, how much you already owe and how often you have applied recently.",
        "Lenders look closely at the last 12 to 24 months. Days past due on any account, a settled or written-off loan, or a high balance on your cards can each lead to a lower amount, a higher rate or a decline.",
      ]],
      ["Stability and documents", [
        "Salaried applicants are asked for salary slips, bank statements and employment details. Self-employed applicants usually show income tax returns, business bank statements and proof that the business has run for some years.",
        "Lenders also check how long you have been with your employer or in business, and whether your bank statements show the same income your documents claim.",
        "For a secured loan, the lender also values the property or asset and checks its legal title.",
      ]],
      ["How to prepare", [
        "Get your free credit report and fix errors before you apply. Close small loans you can pay off, and bring card balances down.",
        "Apply to one or two lenders that suit your profile rather than many at once, since each application adds a hard enquiry to your report.",
        "Adding an earning co-applicant can raise the amount a lender will consider, but they share responsibility for the loan.",
      ]],
    ],
    related: [["Personal Loan Eligibility Calculator", "/marketplace/calculators/personal-loan-eligibility"], ["Credit Report", "/marketplace/credit-score/credit-report"]],
  },
  {
    slug: "reading-your-credit-report", title: "Reading your credit report in ten minutes", category: "Credit", minutes: 6,
    summary: "The four sections to read, and the status words that worry lenders.",
    sections: [
      ["Before you start", [
        "Download your free report from a bureau's official website. Every bureau must give you one free full report a year. Check your name, date of birth, PAN and addresses first: a wrong detail can attach someone else's loan to you.",
      ]],
      ["Start with accounts", [
        "List every loan and card the report shows. Anything you do not recognise is the first thing to dispute.",
        "For each account, check the sanctioned amount or card limit, the current balance and whether it is shown as active or closed. A loan you repaid that still shows a balance needs correcting.",
      ]],
      ["Then payment history", [
        "Look for any month marked as late. A single late payment matters less than a recent run of them.",
        "The history is shown as days past due (DPD) for each month. '0', '000' or 'STD' means the payment was on time; a number such as 30 or 60 means it was that many days late.",
      ]],
      ["Watch the status", [
        "'Settled' and 'written off' tell a lender it did not get its money back in full. If you can, repay and ask for the account to be reported as closed.",
        "'Suit filed' or 'wilful default' means legal action was reported. These weigh heavily, so make sure any such entry really belongs to you.",
      ]],
      ["Finish with enquiries", [
        "Several hard enquiries in a few weeks can suggest you are short of credit. Space out applications.",
        "An enquiry from a lender you never applied to can be a sign that someone used your details. Raise it with the bureau and the lender.",
      ]],
      ["What to do next", [
        "Note every error with its account number, raise a dispute on the bureau's site and attach proof. Then check the next report to confirm the change was made.",
      ]],
    ],
    related: [["Credit Score Dispute Resolution", "/marketplace/credit-score/credit-score-dispute-resolution"], ["How to Increase CIBIL Score", "/marketplace/credit-score/how-to-increase-cibil-score"]],
  },
  {
    slug: "prepay-or-invest", title: "Prepay your loan or invest the money?", category: "Planning", minutes: 6,
    summary: "A simple way to compare a guaranteed saving with an uncertain return.",
    sections: [
      ["Prepaying is a guaranteed return", [
        "Every rupee prepaid saves interest at your loan rate. On a 10% loan, that is like earning 10% with no risk, before any tax benefit you may lose on interest.",
        "Early prepayments save the most. On a ₹30 lakh, 20-year home loan at 8.5%, a single ₹1 lakh part-payment in the first month, with the EMI kept the same, cuts about 19 months from the loan and saves roughly ₹4 lakh of interest.",
      ]],
      ["Investing may earn more, with risk", [
        "Market-linked investments can beat the loan rate over long periods but can also fall. Compare after-tax returns, not headline returns.",
        "The comparison changes over time. If you invest for five years and the market is down when you need the money, the prepayment would have done better.",
      ]],
      ["Count the tax effect", [
        "Under the old tax regime, interest on a home loan for a self-occupied house can be deducted up to ₹2 lakh a year under section 24(b). If you claim it, the real cost of the loan is lower than its rate, and prepaying saves less than it seems.",
        "Under the new tax regime this deduction is not available for a self-occupied house, so the loan rate is the true cost. Personal loans and card balances carry no tax benefit either way.",
      ]],
      ["A balanced approach", [
        "Keep an emergency fund first. Then prepay high-rate loans such as personal loans and card balances, and weigh investing against lower-rate loans such as home loans.",
        "Many people split the money: part-pay the loan each year and invest the rest through a regular SIP. Before you prepay, check the lender's part-payment rules, any minimum amount and whether it reduces the EMI or the tenure.",
      ]],
    ],
    related: [["Personal Loan Prepayment Calculator", "/marketplace/calculators/personal-loan-prepayment"], ["SIP Calculator", "/marketplace/calculators/sip"]],
  },
  {
    slug: "home-loan-documents", title: "Documents to keep ready for a home loan", category: "Loans", minutes: 5,
    summary: "A checklist for identity, income and property papers.",
    sections: [
      ["Identity and address", [
        "PAN, Aadhaar or another address proof, and photographs for every applicant.",
        "Every co-applicant, such as a spouse or parent whose income is added, gives the same identity papers and signs the loan agreement.",
      ]],
      ["Income", [
        "Salaried: recent salary slips, Form 16 and six months of bank statements. Self-employed: two or three years of income tax returns with financials, and business bank statements.",
        "Self-employed applicants are often also asked for GST returns, proof that the business has run for a few years, such as a registration certificate, and details of any existing business loans.",
        "Keep statements for every loan you already pay, since the lender adds those EMIs when it works out how much you can borrow.",
      ]],
      ["Property", [
        "Sale agreement, title documents, approved building plan and, for a new project, the builder's approvals. The lender's legal team checks these before it disburses.",
        "For a new project, the RERA registration and the builder's allotment letter. For a ready or resale home, the occupancy or completion certificate, the chain of earlier sale deeds and an encumbrance certificate showing there is no loan or charge on the property.",
        "For a flat in a housing society, a no-objection certificate from the society and the share certificate.",
      ]],
      ["Own contribution", [
        "Lenders fund only part of the property value, so you pay the rest yourself. Keep receipts for every payment made to the builder or seller, since the lender checks them before releasing its share.",
      ]],
      ["Tips to avoid delays", [
        "Use the same name spelling and date of birth on every document. Mismatches between PAN, Aadhaar and bank records are a common reason files are held up.",
        "Keep self-attested copies ready, and ask the lender for its full list at the start: requirements differ by lender and by property type.",
      ]],
    ],
    related: [["Home Loan Eligibility Calculator", "/marketplace/calculators/home-loan-eligibility"], ["Home Loan", "/marketplace/home-loan"]],
  },
  {
    slug: "secured-vs-unsecured-loans", title: "Secured and unsecured loans", category: "Loans", minutes: 4,
    summary: "Why a loan against security is usually cheaper, and what you put at stake.",
    sections: [
      ["Secured loans", [
        "Home loans, loans against property, gold loans and car loans are backed by an asset. Because the lender can recover the asset, rates are usually lower and tenures longer.",
        "The amount depends on the asset's value as well as your income. Lenders lend only a share of the value, called the loan-to-value ratio, so that the asset still covers the loan if prices fall.",
      ]],
      ["Unsecured loans", [
        "Personal loans and credit cards rely on your income and credit history alone, so rates are higher and amounts smaller.",
        "Approval can be quick because there is no property to value or title to check, but the rate depends heavily on your credit score and employer.",
      ]],
      ["How they compare", [
        "Cost: secured loans are usually cheaper. Unsecured loans and card balances carry some of the highest rates.",
        "Speed: unsecured loans are often faster. A loan against property can take weeks while the lender checks the papers.",
        "Tenure: home loans and loans against property can run for 15 years or more. Personal loans usually run for a few years.",
        "Risk: if you stop paying a secured loan, the lender can take and sell the asset after following the legal process.",
      ]],
      ["The trade-off", [
        "A secured loan costs less but puts the asset at risk if you cannot repay. Borrow against an asset only for a need you can plan repayments for.",
        "Using a cheap secured loan to pay off costly unsecured debt can make sense, but only if you stop running up the cards again.",
      ]],
    ],
    related: [["Loan Against Property", "/marketplace/loan-against-property"], ["Personal Loan", "/marketplace/personal-loan"]],
  },
  {
    slug: "avoid-loan-fraud", title: "How to spot a loan fraud", category: "Safety", minutes: 5,
    summary: "Warning signs of fake lenders and what to do if you are targeted.",
    sections: [
      ["Warning signs", [
        "Being asked to pay a 'processing' or 'insurance' fee before the loan is approved or disbursed.",
        "Approval promised without any check of income or credit history.",
        "Requests for OTPs, card PINs or remote access to your phone.",
        "Apps that ask to read your contacts and photos before showing an offer.",
        "Pressure to decide today, or a message saying an offer ends in minutes.",
        "A loan amount credited that you never applied for, followed by demands to repay far more.",
      ]],
      ["Check the lender", [
        "Lend only from a bank or an RBI-regulated NBFC. A lending app should name the regulated lender behind each loan and give you a key fact statement before you accept.",
        "Under RBI's digital lending rules, the loan must be paid into your own bank account and repaid to the lender's account, not to an agent or app operator. Fees must be shown in the key fact statement, and you may cancel within a cooling-off period by repaying the principal and the interest for those days.",
        "Look the lender up on its own website and on RBI's site. A logo on a social-media ad is not proof that an offer is real.",
      ]],
      ["Protect your details", [
        "Download apps only from the official app stores, and check the developer name against the lender's website.",
        "Never share an OTP, PIN or CVV. No genuine lender needs them to approve a loan.",
        "Do not send photos of your PAN or Aadhaar over chat to someone you have not verified.",
      ]],
      ["If you are targeted", [
        "Stop contact, keep the messages, and report it at the national cyber crime portal or helpline 1930. Tell your bank at once if money has left your account.",
        "You can also report fraud calls and messages through the Chakshu facility on the government's Sanchar Saathi portal. If an app is harassing you or your contacts, file a police complaint as well.",
      ]],
    ],
    related: [["CIBIL Score Check by PAN", "/marketplace/credit-score/cibil-score-check-by-pan"], ["Credit Card Bill Payment Guide", "/marketplace/bill-payments/credit-card-bill"]],
  },
];

export const articleCategories = [...new Set(articles.map(({ category }) => category))];
