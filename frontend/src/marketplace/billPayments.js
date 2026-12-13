// Bill payment guides. 9paisa does not collect or process payments: every page
// explains how to pay through the biller or the customer's own bank, and what to check.
export const billPath = (slug) => slug ? `/marketplace/bill-payments/${slug}` : "/marketplace/bill-payments";

export const billPayments = [
  {
    slug: "credit-card-bill", name: "Credit Card Bill", icon: "▭",
    summary: "Understand total due, minimum due and what carrying a balance costs.",
    intro: "Your card statement shows a total amount due, a minimum amount due and a payment due date. Paying the total due by the due date keeps the interest-free period on new purchases; paying less starts interest on the balance carried forward.",
    how: [
      "Open the latest statement and note the total due, the minimum due and the due date.",
      "Pay from your card issuer's own app or net banking, your bank's bill-pay section, or a Bharat Connect (formerly Bharat BillPay) channel.",
      "If you pay by NEFT or IMPS to the card number, use only the details your issuer publishes and allow time for the credit to show.",
      "Keep the payment reference until the amount appears on your card account.",
    ],
    checks: [
      "Whether the payment will be credited before the due date, not just sent.",
      "The full statement balance versus the minimum due: the gap is what attracts interest.",
      "Any EMI conversions, fees or GST already added to this statement.",
      "Whether an auto-debit is set for the minimum or the total due.",
    ],
    faq: [
      ["Does paying only the minimum due hurt my credit score?", "Paying at least the minimum by the due date avoids a missed payment. Carrying a large balance keeps your credit utilisation high, which lenders also look at."],
      ["When is a late card payment reported?", "Under RBI rules, issuers report a card as past due only after it has been overdue for more than three days. Late fees and interest can still apply from the due date, so check your issuer's terms."],
      ["Why did I pay interest after paying most of the bill?", "Once the full amount is not paid, many issuers charge interest on purchases from their transaction date and remove the interest-free period on new spends until the balance is cleared."],
    ],
    related: [["Credit Card Rewards Calculator", "/marketplace/calculators/credit-card-rewards"], ["Personal Loan EMI Calculator", "/marketplace/calculators/personal-loan-emi"]],
    calculator: true,
  },
  {
    slug: "loan-emi-repayment", name: "Loan EMI Repayment", icon: "₹",
    summary: "Keep EMIs on time, avoid bounce charges and plan part-payments.",
    intro: "Most loan EMIs are collected by auto-debit (NACH) from your bank account on a fixed date. A missed EMI can bring a bounce charge from the lender, a return charge from your bank and a late-payment entry in your credit report.",
    how: [
      "Check the EMI date and the account registered for auto-debit in your loan agreement or the lender's app.",
      "Keep the EMI amount in that account a day or two before the debit date.",
      "If an EMI bounces, pay it from the lender's official app, website or branch as soon as possible, and ask for a receipt.",
      "Download the repayment schedule each year to confirm that every EMI was received.",
    ],
    checks: [
      "Whether the auto-debit mandate moved with you if you changed bank accounts.",
      "Bounce and penal charges in the key fact statement.",
      "For a floating-rate loan, whether a rate change altered the EMI or the tenure.",
      "Part-payment rules and charges before you pay extra toward the principal.",
    ],
    faq: [
      ["Can I pay an EMI before the due date?", "Many lenders accept an advance or part-payment, but it may be adjusted against the principal rather than the next EMI. Ask the lender how it will be applied."],
      ["Will one late EMI affect my credit score?", "Lenders report repayment status to credit bureaus each month, so a delayed EMI can appear in your report. Paying it quickly and keeping later EMIs on time limits the impact."],
    ],
    related: [["Home Loan Prepayment Calculator", "/marketplace/calculators/home-loan-prepayment"], ["Personal Loan Prepayment Calculator", "/marketplace/calculators/personal-loan-prepayment"]],
  },
  {
    slug: "electricity-bill", name: "Electricity Bill", icon: "ϟ",
    summary: "Find your consumer number, read your bill and pay your power distributor on time.",
    intro: "Your electricity bill comes from your state or private power distribution company. It lists a consumer or account number, the meter reading for the period, the units used and the charges by slab.",
    how: [
      "Find the consumer number and the biller name printed on your bill.",
      "Pay on the distributor's own website or app, through your bank's bill-pay section, or on a Bharat Connect channel.",
      "For a prepaid smart meter, recharge the meter balance in the distributor's app before it runs low.",
      "Save the receipt and check that the next bill shows the payment.",
    ],
    checks: [
      "The previous and current meter readings, and whether the bill is marked as estimated.",
      "Any arrears, late-payment surcharge or security deposit added to this bill.",
      "Rebates your distributor gives for early or digital payment, if any.",
    ],
    faq: [
      ["Where do I find my consumer number?", "It is printed near the top of the bill and in the distributor's app after you register. Some distributors call it the account number or service connection number."],
      ["What if the meter reading looks wrong?", "Raise a complaint with your distributor and keep a dated photo of the meter. Ask whether to pay the undisputed part while the bill is reviewed."],
    ],
    related: [["Credit Card Rewards Calculator", "/marketplace/calculators/credit-card-rewards"]],
  },
  {
    slug: "mobile-postpaid-bill", name: "Mobile Postpaid Bill", icon: "▯",
    summary: "Check plan rental, add-ons and roaming before paying your postpaid bill.",
    intro: "A postpaid bill combines your monthly plan rental with anything used beyond the plan, such as add-on packs, international roaming or premium services, plus GST.",
    how: [
      "Open the bill in your operator's app or the email you receive each month.",
      "Pay through the operator's app or website, your bank's bill-pay section, or a Bharat Connect channel.",
      "Set up auto-pay from your own bank or card only if you review the bill each month.",
    ],
    checks: [
      "Charges outside the plan, such as roaming, value-added services or add-on data.",
      "Whether family or add-on connections are billed on this account.",
      "The due date, as unpaid bills can lead to outgoing services being suspended.",
      "Whether you moved to a new plan mid-cycle, which can add pro-rata rental for both plans on one bill.",
      "Late-payment fees or GST shown on charges you already disputed with the operator.",
    ],
    faq: [
      ["Why is my bill higher than the plan price?", "GST is added to the plan rental, and any usage beyond the plan or add-on packs is billed separately. The itemised bill shows each charge."],
      ["How do I stop a service I did not ask for?", "Ask your operator to deactivate it and refund the charge. If that does not resolve it, use the operator's appellate or grievance channel listed on its website."],
      ["Can I move to another operator with a bill unpaid?", "Clear the outstanding postpaid bill first. Unpaid dues are a common reason a request to port your number to another operator is rejected."],
      ["Is it safe to pay a bill through a link sent by SMS?", "Pay only in the operator's own app or website, your bank's app or a Bharat Connect channel. Fake 'bill overdue, service will stop tonight' messages are a common fraud; do not open their links or share an OTP."],
    ],
    related: [["GST Calculator", "/marketplace/calculators/gst"]],
  },
  {
    slug: "broadband-bill", name: "Broadband Bill", icon: "≋",
    summary: "Match your broadband bill to your plan and renew before the cycle ends.",
    intro: "Broadband plans are billed monthly or paid in advance for several months. The bill shows your account ID, plan speed and data limit, the billing period and GST.",
    how: [
      "Note the account or customer ID from the bill or the provider's app.",
      "Pay or renew in the provider's app or website, your bank's bill-pay section, or a Bharat Connect channel where your provider is listed.",
      "For an advance plan, check when it ends so the connection is not paused.",
    ],
    checks: [
      "One-time charges such as installation, router rent or a static IP.",
      "Whether a long-term plan discount still applies after renewal.",
      "Pro-rata charges if you changed plans in the middle of a cycle.",
      "Whether bundled OTT subscriptions or a landline are billed separately.",
      "Credits promised for past outages, which should show as an adjustment.",
    ],
    faq: [
      ["Is paying for several months in advance cheaper?", "Providers often discount longer plans, but the money is locked in. Compare the discount with the chance you will move or change providers."],
      ["What if my speed is lower than the plan?", "Run a speed test on a wired connection, then raise a complaint with the provider and ask for a credit if the service stays below the plan."],
      ["What happens if I pay after the due date?", "Many providers pause the connection once the billing cycle ends unpaid and may add a late fee. Some also charge to restore the service, so renew a day or two early."],
      ["How do I close a broadband connection?", "Ask the provider in writing, return the router if it was rented, and get a final bill and closure reference. Cancel any auto-pay mandate so you are not charged again."],
    ],
    related: [["Credit Card Rewards Calculator", "/marketplace/calculators/credit-card-rewards"]],
  },
];
