// Page-specific content for the 63 loan topic pages (LoanLanding.jsx). Every page gets its own "who it suits",
// "what lenders look at", "what to check" and two FAQs, as MARKETPLACE_PROMPT.md §6 asks. Claims stay general:
// scheme limits, subsidy rates and lender policies change, so pages send readers to the current official terms.

const t = (suits, lenders, check, faq) => ({ suits, lenders, check, faq });

export const topicContent = {
  // Personal loan
  "pre-approved-personal-loan": t(
    "Existing customers of a bank or NBFC who see a ready offer in their app, net banking or a message, and want funds quickly with little paperwork.",
    ["Your history with the lender: salary credits, balances and past repayments", "Your current credit report, checked again before disbursal", "Whether your income and existing EMIs still support the offered amount"],
    ["The offer is an invitation, not an approval: confirm the final rate, fee and amount in the Key Facts Statement", "Compare it with at least one other lender for the same amount and tenure", "Make sure the offer came through the lender’s own app or website, not a forwarded link"],
    [["Does a pre-approved offer guarantee the loan?", "No. The lender still verifies your details and credit report and can change or withdraw the offer before disbursal."],
     ["Is a pre-approved rate always the best rate?", "Not necessarily. It reflects that lender’s view of you; another lender may quote less for the same amount and tenure."]]),
  "personal-loan-app": t(
    "Borrowers who prefer to apply, sign and repay on a phone, often for smaller amounts and quick disbursal.",
    ["KYC and bank details verified digitally", "Your credit report and the account where your income arrives", "Device and identity checks to prevent fraud"],
    ["Find the regulated lender behind the app: RBI requires digital lenders to name the bank or NBFC that actually lends", "Read the Key Facts Statement for the APR and every fee before you accept", "Check the permissions the app asks for; a loan app should not need your contacts or photos"],
    [["How do I know a loan app is genuine?", "Check that it names an RBI-regulated bank or NBFC as the lender, gives a grievance officer’s contact, and sends the loan agreement and Key Facts Statement before disbursal."],
     ["Can an app take my contacts?", "It should ask only for permissions it needs for KYC and the loan. Refuse access to contacts and media, and report apps that threaten or harass borrowers."]]),
  "personal-loan-low-credit-score": t(
    "Borrowers whose credit score is low because of missed payments, high card balances or a thin credit history.",
    ["The reason behind the score: late payments, settlements or heavy card use", "Stable income and how much of it already goes to EMIs", "Recent applications; many enquiries in a short time can lower your chances further"],
    ["Get your credit report first and dispute any entry that is wrong", "Expect a higher rate or a smaller amount, and compare the total cost carefully", "Consider a co-applicant or a secured option such as a gold loan or a loan against a fixed deposit"],
    [["Will applying to many lenders help?", "Usually not. Each application adds an enquiry to your report. Apply where your profile best matches the lender’s criteria."],
     ["How long does it take to improve a score?", "Paying every EMI and card bill on time and keeping card use low usually shows up over several months of reporting."]]),
  "personal-loan-balance-transfer": t(
    "Borrowers paying a high rate on an existing personal loan whose credit profile has improved since they borrowed.",
    ["Your repayment record on the current loan", "The outstanding amount and remaining tenure", "Your income and credit score today"],
    ["Add the foreclosure charge on the old loan and the processing fee on the new one", "Compare the interest left to pay over the same remaining tenure, not a longer one", "Ask your current lender for a lower rate first; some will match"],
    [["When is a balance transfer worth it?", "When the interest saved over the remaining tenure is clearly larger than the foreclosure and processing costs. It helps most early in the loan, when more of each EMI is interest."],
     ["Can I take extra money with the transfer?", "Some lenders offer a top-up. It adds to the amount you repay, so treat it as a separate borrowing decision."]]),
  "loan-on-credit-card": t(
    "Credit card holders who need cash quickly and have unused credit on their card.",
    ["Your card’s available limit and repayment record", "How long you have held the card", "The issuer’s own eligibility for its card-loan product"],
    ["Ask whether the loan blocks part of your card limit until repaid", "Compare its rate with a personal loan; card loans can cost more", "A cash withdrawal on the card is different: it attracts interest from day one and a fee"],
    [["Is a loan on a credit card the same as a cash advance?", "No. A card loan is repaid in fixed EMIs at an agreed rate; a cash advance is a withdrawal that is charged interest daily until the bill is paid."],
     ["Does it affect my credit score?", "It is reported like other borrowing. Paying the EMIs on time helps; a lower available card limit can raise your credit use."]]),
  "medical-loan": t(
    "Patients and families paying for treatment, surgery or hospital stays that insurance does not fully cover.",
    ["Your income and existing EMIs, as for any personal loan", "Sometimes the hospital estimate, if the lender pays the hospital directly", "Your credit history"],
    ["Check first how much your health insurance will pay and what it will not", "Ask the hospital about its own instalment plans or tie-ups", "Compare the rate and fees; speed matters, but so does the total cost"],
    [["Can the loan be paid directly to the hospital?", "Some lenders and hospital-linked plans do this. Others disburse to your account. Ask which applies before you rely on the timing."],
     ["Should I borrow before the insurance claim is settled?", "If treatment cannot wait, borrow only the gap you expect to remain after the claim, and use any settlement to prepay."]]),
  "travel-loan": t(
    "Travellers financing a planned holiday, pilgrimage or family visit who prefer instalments to paying upfront.",
    ["Income and existing repayments", "Credit history", "The amount against your monthly budget after the trip"],
    ["Add bookings, visas, insurance and spending money to the budget", "Check cancellation terms: the EMIs continue even if the trip does not", "Compare the cost with saving for a few months first"],
    [["Is a travel loan different from a personal loan?", "Usually it is a personal loan used for travel. Some travel companies offer their own EMI plans; compare their total cost."],
     ["What if my trip is cancelled?", "The loan still has to be repaid. Use any refund to prepay, after checking the prepayment terms."]]),
  "debt-consolidation-loan": t(
    "Borrowers juggling several card balances and loans who want one EMI at a lower overall cost.",
    ["Your total outstanding debt and EMIs", "Your repayment record across all accounts", "Whether your income supports the new single EMI"],
    ["List every balance, its rate and its closure charge before you compare", "Make sure the new rate is lower than the weighted rate you pay now", "Close or limit the cleared cards so the balances do not build again"],
    [["Will consolidating lower my EMI?", "Often, but a lower EMI over a longer tenure can cost more in total. Compare the total repayment, not only the monthly figure."],
     ["Does consolidation affect my credit score?", "Closing card balances lowers your credit use, which can help. The new loan adds an enquiry and an account."]]),
  "wedding-loan": t(
    "Families paying for a wedding’s venue, catering, jewellery or travel who want to spread the cost.",
    ["Income and existing EMIs", "Credit history", "A clear amount; lenders do not usually need invoices for a personal loan"],
    ["Set the budget before you borrow, and borrow for the gap, not the whole event", "Check what EMI is left after normal monthly expenses for the new household", "Compare with a gold loan if you are pledging jewellery anyway"],
    [["How much should I borrow for a wedding?", "Borrow the shortfall after savings and family contributions, at an EMI that still leaves room for regular expenses."],
     ["Can two family members borrow together?", "Some lenders allow a co-applicant, which can raise the eligible amount. Both are responsible for repayment."]]),
  "personal-overdraft": t(
    "Borrowers with irregular needs who want a limit to draw from and pay interest only on what they use.",
    ["Income stability and banking history", "Credit score and existing limits", "Sometimes a fixed deposit, insurance policy or property as security"],
    ["Check how interest is charged: daily on the balance used, or on the full limit", "Ask about the annual renewal fee and any charge for unused limit", "Plan how you will clear the balance; an overdraft has no fixed EMI to force repayment"],
    [["Is an overdraft cheaper than a personal loan?", "It can be, if you draw small amounts for short periods. If you keep it fully drawn for months, a term loan may cost less."],
     ["Can an overdraft be against a fixed deposit?", "Yes. Many banks give an overdraft against a fixed deposit, usually at a small margin over the deposit rate."]]),
  "flexi-loan": t(
    "Borrowers who want a sanctioned limit to withdraw and repay in parts, with interest only on the amount used.",
    ["Income, credit score and existing EMIs, as for a personal loan", "The size of the limit you request", "Your repayment record"],
    ["Check whether early EMIs are interest-only, and when principal repayment starts", "Ask about drawdown and part-payment charges", "Compare the total cost with a regular personal loan for your likely usage"],
    [["How does a flexi loan differ from an overdraft?", "A flexi loan usually has a fixed tenure with a reducing limit or a scheduled principal repayment; an overdraft is often renewed every year."],
     ["Do I pay interest on the whole limit?", "Usually only on the amount withdrawn. Confirm how the lender calculates it in the loan terms."]]),
  "short-term-loan": t(
    "Borrowers who need a smaller amount for a few weeks or months and can repay quickly.",
    ["Income and bank account activity", "Credit history", "The repayment date against your next income"],
    ["Compare the APR, not only the fee; a small fee over a short time can mean a very high annual cost", "Check the penalty for a late or missed payment", "Avoid rolling one short loan into the next"],
    [["Why can a short-term loan be expensive?", "Fees are charged over a short period, so the annual cost can be high even when the fee looks small. The APR in the Key Facts Statement shows this."],
     ["Is it better than a credit card?", "Paying a card bill in full within the interest-free period costs nothing. Compare that and a regular personal loan before choosing a short-term loan."]]),
  "term-loan": t(
    "Borrowers who want a fixed amount repaid in regular instalments over a set period.",
    ["Income and existing EMIs", "Credit history", "The purpose and the tenure you ask for"],
    ["Check whether the rate is fixed or floating, and how a change affects the EMI", "Compare the total repayment across tenures", "Read the prepayment and foreclosure terms"],
    [["What makes a loan a term loan?", "A fixed amount, a fixed tenure and a repayment schedule. Most personal, car and business loans are term loans."],
     ["Is a longer tenure better?", "It lowers the EMI but raises the total interest. Pick the shortest tenure whose EMI you can pay comfortably."]]),
  "personal-loan-for-salaried": t(
    "Salaried employees with a regular monthly salary credited to a bank account.",
    ["Net monthly salary and how long you have worked, in total and with this employer", "Your employer’s profile", "Existing EMIs as a share of your salary"],
    ["Have three to six months of salary slips and bank statements ready", "Ask whether your salary account bank has a better rate for you", "Keep total EMIs within a share of salary that leaves room for expenses"],
    [["How much can a salaried person borrow?", "Lenders size the loan so that all your EMIs stay within a share of your take-home pay, and also cap it at a multiple of salary."],
     ["Does changing jobs affect my application?", "Lenders look at stability. Apply after the new salary has started arriving, or expect questions about the change."]]),
  "personal-loan-for-self-employed": t(
    "Business owners and professionals whose income comes from their business rather than a salary.",
    ["Income-tax returns, usually for the last two years", "Business bank statements and the stability of receipts", "How long the business has operated"],
    ["File returns on time; lenders read income from them", "Keep business and personal accounts separate so income is easy to show", "Compare with a business loan if the money is for the business"],
    [["Can I get a personal loan without income-tax returns?", "Some lenders accept bank statements, but the amount may be lower and the rate higher. Returns make income much easier to prove."],
     ["Is a personal loan or a business loan better for me?", "If the funds are for the business, a business loan may allow a larger amount and a tenure that matches business cash flow."]]),
  "personal-loan-for-seniors": t(
    "Retired people and senior citizens with pension or other regular income.",
    ["Pension or rental income and its regularity", "Age at the end of the tenure; lenders set maximum ages", "Credit history and existing EMIs"],
    ["Ask whether your pension-paying bank offers a pension loan", "Choose a tenure that ends within the lender’s age limit", "Add a younger earning co-applicant if the amount needs to be higher"],
    [["Can pensioners get a personal loan?", "Yes. Many banks offer pension loans to pensioners who draw their pension through them, sized on the pension amount."],
     ["Is there an age limit?", "Most lenders set a maximum age at loan maturity. It differs by lender, so ask before you apply."]]),
  "personal-loan-for-nri": t(
    "Non-resident Indians who need funds in India, for family needs, a home repair or other expenses, and want to repay from abroad.",
    ["Your overseas income, employment and visa or work permit", "An NRE or NRO account in India for repayments", "Often an Indian resident co-applicant, such as a close family member", "Credit history in India, and abroad where the lender can check it"],
    ["Many lenders do not offer unsecured personal loans to NRIs: ask first, and compare a loan against property or deposits if they do not", "Check which documents need attestation and whether you must visit in person", "Plan repayments in rupees: currency movements change what each EMI costs you"],
    [["Can an NRI get a personal loan in India?", "Some banks offer them, usually with an Indian resident co-applicant and repayment from an NRE or NRO account. Fewer lenders offer them than to residents."],
     ["Can I repay from my overseas bank account?", "Usually repayments run from an NRE or NRO account in India, which you can fund from abroad. Ask the lender which accounts it accepts."]]),
  "personal-loan-for-students": t(
    "Students who need funds for study-related costs, usually with a parent or guardian as co-applicant.",
    ["A co-applicant’s income and credit history", "The student’s admission and course details for education loans", "Any part-time income the student has"],
    ["Compare an education loan: it may offer a study-period moratorium and tax benefits", "Borrow only for the shortfall after scholarships and family support", "Check who is responsible if the student cannot repay"],
    [["Can a student get a personal loan alone?", "Without income, usually not. Lenders ask for an earning co-applicant, or offer an education loan for course costs."],
     ["Is an education loan better?", "For fees and study costs it often is: repayment can start after the course and the interest may be tax-deductible under the old tax regime."]]),
  "personal-loan-for-doctors": t(
    "Doctors in practice or employment who need funds for personal needs or their practice.",
    ["Medical registration and qualifications", "Practice receipts or salary, and years of experience", "Credit history and existing EMIs"],
    ["Keep your registration certificate and recent income proof ready", "If the money is for the clinic or equipment, compare a professional or business loan", "Compare rates; some lenders run programmes for medical professionals"],
    [["Do lenders treat doctors differently?", "Many have programmes for doctors that consider qualifications and registration alongside income. Compare the total cost with a regular loan."],
     ["Can a resident or newly qualified doctor apply?", "Some lenders accept a stipend or a new appointment letter; the amount may be lower until income builds."]]),
  "personal-loan-for-women": t(
    "Women borrowers comparing personal loans, including offers some lenders publish for women.",
    ["Income, credit history and existing EMIs, as for any applicant", "Employment or business stability", "The amount and tenure requested"],
    ["Compare any rate or fee benefit against the total cost of the best regular offer", "Read the conditions attached to the benefit", "Build your own credit history: repayments in your name count toward your score"],
    [["Do women get lower interest rates?", "Some lenders offer small concessions to women borrowers. Check the published terms and compare the total cost."],
     ["Can I apply with my spouse as co-applicant?", "Yes, many lenders allow it. Both incomes may count, and both people are responsible for repayment."]]),

  // Business loan
  "business-loan-interest-rates": t(
    "Business owners comparing loan offers who want to understand what drives the rate.",
    ["Turnover, profit and how long the business has run", "Banking behaviour and existing debt", "Security offered and the owners’ credit history"],
    ["Ask whether the rate is fixed or linked to a benchmark, and how often it resets", "Compare the APR and total repayment, including all fees", "Check prepayment charges before you accept"],
    [["Why do business loan rates vary so much?", "Rates reflect risk: vintage, turnover, credit history, security and the industry all matter, as does the lender’s own policy."],
     ["Is a secured business loan cheaper?", "Usually. Security lowers the lender’s risk, so the rate is often lower than for an unsecured loan."]]),
  "business-loan-low-credit-score": t(
    "Business owners whose own or whose business’s credit report shows missed payments or high debt.",
    ["Business cash flow in bank statements", "The reason for past delays and what has changed", "Security or a guarantor"],
    ["Check both your personal and your business credit reports, and correct errors", "Show recent months of regular receipts and on-time payments", "Consider a smaller amount, a secured loan or a credit-guarantee-backed loan"],
    [["Can a business with a low score get a loan?", "Some lenders consider strong recent cash flow or security, usually at a higher rate. A guarantee scheme may also help an eligible MSE."],
     ["Does my personal score affect a business loan?", "Yes, for proprietorships, partnerships and small companies lenders check the owners’ or directors’ credit reports too."]]),
  "msme-loan": t(
    "Micro, small and medium enterprises funding stock, machinery, expansion or day-to-day costs.",
    ["Udyam registration and business vintage", "Turnover, GST returns and bank statements", "Existing credit and the owners’ credit history"],
    ["Register on Udyam if you have not; many lenders and schemes ask for it", "Separate term needs from working capital needs; they are funded differently", "Ask whether the loan can be covered under CGTMSE, which may avoid collateral"],
    [["What is Udyam registration?", "The government’s free online registration that classifies a business as micro, small or medium. Lenders and schemes use it to confirm MSME status."],
     ["Do MSME loans need collateral?", "Not always. Eligible loans to micro and small enterprises can be covered by a CGTMSE guarantee instead of collateral."]]),
  "business-loan-for-ca": t(
    "Chartered accountants funding an office, technology, staff or a practice expansion.",
    ["Certificate of practice and years in practice", "Professional receipts and income-tax returns", "Credit history and existing EMIs"],
    ["Keep your ICAI certificate and two years of returns ready", "Separate one-time costs, like an office fit-out, from recurring ones", "Compare professional loans with a regular business loan"],
    [["Are there loans just for CAs?", "Many lenders have professional loans for CAs that weigh qualifications and practice income. Compare their total cost."],
     ["Can a newly qualified CA apply?", "Some lenders accept a short practice history with lower amounts; others ask for a minimum number of years."]]),
  "business-loan-for-doctors": t(
    "Doctors setting up or expanding a clinic, buying equipment or funding working capital.",
    ["Medical registration and qualifications", "Practice receipts, returns and bank statements", "Equipment quotes or project costs"],
    ["Get quotations for equipment and fit-out before you apply", "Allow time for patient numbers to build after an expansion", "Compare equipment finance, where the equipment itself secures the loan"],
    [["Can I finance medical equipment separately?", "Yes. Equipment finance is often secured on the equipment and can run for its useful life."],
     ["Does a new clinic qualify?", "Some lenders fund new clinics on qualifications and experience, often with a smaller amount or a co-applicant."]]),
  "dairy-farming-loan": t(
    "Farmers and entrepreneurs starting or expanding a dairy unit.",
    ["A project plan: animals, shed, feed and expected milk sales", "Land or lease for the shed, and access to a milk collection centre", "Experience in dairy and existing loans"],
    ["Budget for feed and care until milk income is steady", "Ask about insurance for the animals; lenders often require it", "Check current government schemes for dairy through your bank or the animal husbandry department"],
    [["Are there government schemes for dairy loans?", "There are central and state schemes for dairy and animal husbandry. Check current eligibility and benefits with your bank or the department."],
     ["Do I need land to get a dairy loan?", "Lenders want a suitable place for the shed, owned or leased. Ask what documents prove it."]]),
  "small-business-loan": t(
    "Shops, traders and small service businesses funding stock, equipment or a new location.",
    ["Bank statements showing regular receipts", "Business registration and how long you have traded", "Your credit history and existing EMIs"],
    ["Test the EMI against your slowest months", "Keep receipts in your business account so turnover is visible", "Compare Mudra loans for smaller amounts"],
    [["What is the smallest business loan I can get?", "Many lenders and the Mudra scheme fund small amounts. Smaller loans often need fewer documents."],
     ["Can I get a loan without GST registration?", "If your business is not required to register, lenders may accept other proof of turnover, like bank statements."]]),
  "goat-farming-loan": t(
    "Farmers and rural entrepreneurs starting or expanding a goat-rearing unit.",
    ["A project plan with breed, herd size, shed and feed costs", "Land or lease for the shed and grazing", "Experience and existing loans"],
    ["Plan cash for feed and care until the first sales", "Insure the animals; lenders may require it", "Ask your bank about current animal husbandry schemes"],
    [["How do lenders assess a goat farming loan?", "Mainly on the project report: costs, the breeding cycle and expected sales, plus your experience and repayment capacity."],
     ["Is insurance needed?", "Often yes. Livestock insurance protects you and the lender against loss of animals."]]),
  "startup-loan": t(
    "New businesses with a limited trading history that need funding to launch or grow.",
    ["A business plan with realistic projections", "The founders’ experience and credit history", "Your own contribution and any security"],
    ["Separate launch costs from monthly running costs", "Use conservative revenue estimates when testing the EMI", "Look at government schemes and startup programmes alongside loans"],
    [["Can a startup with no revenue get a loan?", "It is hard without security or a scheme. Lenders look for founders’ income, collateral, or government-backed schemes such as Mudra or PMEGP."],
     ["Is equity funding better than a loan?", "A loan must be repaid on schedule; equity does not, but gives away ownership. Many startups use both at different stages."]]),
  "poultry-farm-loan": t(
    "Farmers and entrepreneurs setting up or expanding broiler or layer poultry units.",
    ["A project report: sheds, equipment, birds, feed and expected sales", "Land and access to buyers or an integrator", "Experience and existing loans"],
    ["Match repayments to production cycles and sales timing", "Budget for disease risk and biosecurity", "Ask your bank about current poultry and animal husbandry schemes"],
    [["Does a contract with an integrator help?", "It can: a buyer arrangement makes expected income clearer to the lender."],
     ["What does a poultry project report include?", "Shed and equipment costs, bird numbers, feed and medicine, mortality assumptions, production cycles and expected sale prices."]]),
  "professional-loan": t(
    "Doctors, CAs, architects, lawyers and other professionals funding their practice.",
    ["Professional qualification and registration", "Practice income, returns and years in practice", "Credit history"],
    ["Keep your registration and two years of returns ready", "Decide whether you need a term loan or an overdraft for working capital", "Compare professional programmes with regular business loans"],
    [["Who counts as a professional for these loans?", "Typically doctors, CAs, company secretaries, architects and other registered professionals. Each lender lists the professions it covers."],
     ["Are professional loans unsecured?", "Many are, sized on income and qualifications. Larger amounts may need security."]]),
  "mudra-loan": t(
    "Micro enterprises in manufacturing, trading, services and allied activities that need smaller loans.",
    ["A viable business activity and a simple plan for the funds", "KYC and business proof", "Your repayment capacity"],
    ["Mudra loans come in categories by amount; ask the lender which fits your need", "Apply through a bank, NBFC or MFI that lends under the scheme", "Check current limits and terms on the official Mudra website"],
    [["Is Mudra a lender?", "No. Mudra loans are given by banks, NBFCs and microfinance institutions under the government’s Pradhan Mantri Mudra Yojana."],
     ["Do Mudra loans need collateral?", "Loans under the scheme are generally given without collateral. Confirm the terms with the lending institution."]]),
  "pmegp-loan": t(
    "First-time entrepreneurs setting up a new manufacturing or service unit with a government subsidy.",
    ["A project report and the project cost", "Eligibility under the scheme’s criteria", "Your own contribution to the project"],
    ["Apply on the official PMEGP portal; the application goes to a bank for appraisal", "Check the current subsidy rate, project limits and your contribution", "Budget for training requirements under the scheme"],
    [["Who runs PMEGP?", "It is a central government scheme run through KVIC and state agencies, with loans from participating banks."],
     ["Is the subsidy paid to me directly?", "The margin money subsidy is held by the bank and adjusted against the loan after conditions are met. Check the current rules on the portal."]]),
  "letter-of-credit": t(
    "Importers, exporters and traders who need a bank’s payment assurance in a trade deal.",
    ["Your banking relationship and credit limits", "The trade contract and the parties", "Margin money or security"],
    ["Agree the documents and deadlines with your trading partner before the LC is issued", "Ask the bank about issuance, amendment and discrepancy fees", "Understand what happens if documents do not match the LC’s terms"],
    [["Is a letter of credit a loan?", "Not directly. It is the bank’s undertaking to pay the seller when the stated documents are presented; you then repay the bank."],
     ["What is a discrepancy?", "A mismatch between the presented documents and the LC’s terms. It can delay or stop payment and usually carries a fee."]]),
  "cgtmse-loan": t(
    "Micro and small enterprises that need credit but cannot offer collateral.",
    ["Eligibility of the business and the facility for guarantee cover", "The viability of the business", "Your repayment capacity"],
    ["Ask the lender whether the facility can be covered under CGTMSE", "Check the guarantee fee and whether it is passed on to you", "Check current coverage limits on the official CGTMSE website"],
    [["What is CGTMSE?", "The Credit Guarantee Fund Trust for Micro and Small Enterprises guarantees eligible loans, so lenders can lend without collateral."],
     ["Do I apply to CGTMSE directly?", "No. You apply to a member lender, which seeks the guarantee cover for your loan."]]),
  "business-overdraft": t(
    "Businesses with uneven cash flow that need a limit to draw from when payments run ahead of receipts.",
    ["Turnover and banking behaviour", "Credit history", "Security, such as property, a fixed deposit or stock and receivables"],
    ["Check how interest is calculated on the amount used", "Ask about renewal, processing and unused-limit charges", "Keep the account active and within its limit; lenders review usage at renewal"],
    [["Overdraft or cash credit?", "Both are running limits. Cash credit is usually set against stock and receivables; an overdraft may be against other security or unsecured."],
     ["Is an overdraft renewed automatically?", "Usually it is reviewed each year. The lender may change the limit based on your turnover and usage."]]),
  "working-capital-loan": t(
    "Businesses funding stock, receivables and day-to-day expenses between paying suppliers and getting paid.",
    ["Your operating cycle: stock days, credit given and credit taken", "Turnover, GST returns and bank statements", "Security and existing limits"],
    ["Estimate the funding gap in your busiest month, not an average one", "Compare a term loan with a revolving limit like cash credit", "Check renewal terms and stock-statement requirements"],
    [["How is the working capital limit worked out?", "Lenders estimate your funding gap from turnover and your operating cycle, minus what you fund yourself."],
     ["Can invoices be financed?", "Yes. Invoice discounting and platforms like TReDS let businesses get paid early against invoices raised on eligible buyers."]]),

  // Home loan
  "home-loan-interest-rates": t(
    "Home buyers comparing lenders and trying to understand how home loan rates are set and change.",
    ["Your credit score and income", "The loan-to-value ratio and loan amount", "The property type and the lender’s benchmark and spread"],
    ["Compare the spread over the benchmark, not only today’s rate", "Ask how often the rate resets and whether a change alters the EMI or the tenure", "Include the processing fee and other charges in your comparison"],
    [["What is an external benchmark?", "Most floating-rate home loans are linked to an external benchmark such as the RBI repo rate. Your rate is the benchmark plus the lender’s spread."],
     ["Can my rate go down later?", "Yes, when the benchmark falls; it is passed on at the next reset. You can also ask your lender to lower your spread, often for a fee."]]),
  "home-loan-balance-transfer": t(
    "Home loan borrowers paying a higher rate than new customers get, often several years into the loan.",
    ["Your repayment record on the current loan", "Outstanding amount and remaining tenure", "The property’s current value and your income"],
    ["Subtract the new lender’s processing, legal and valuation costs from the interest you save", "Compare over the same remaining tenure", "Ask your current lender to reduce your rate first"],
    [["When does a balance transfer make sense?", "When the rate gap is meaningful and plenty of tenure remains. Late in the loan, most of each EMI is principal and the saving is smaller."],
     ["Can I get a top-up with the transfer?", "Many lenders offer one. It is new borrowing, so decide on it separately."]]),
  "home-loan-low-credit-score": t(
    "Home buyers whose credit report shows delays, settlements or high card balances.",
    ["The reasons for past delays and recent repayment record", "Income stability and existing EMIs", "The down payment and loan-to-value ratio"],
    ["Correct any errors in your credit report before you apply", "A larger down payment or an earning co-applicant can help", "Expect a higher spread; plan to refinance once your score improves"],
    [["Can I get a home loan with a low score?", "Some lenders, especially housing finance companies, consider lower scores at a higher rate, particularly with a larger down payment."],
     ["Should I wait to improve my score?", "If you can, a few months of on-time payments and lower card balances may get you a better rate for the whole loan."]]),
  "home-loan-dsa": t(
    "Buyers using a direct selling agent to compare lenders and handle the application.",
    ["The lender still assesses your income, credit and property; the agent does not decide", "Your documents, collected by the agent for the lender", "The agent’s authorisation by the lender"],
    ["Ask the agent for the lender’s authorisation letter or ID", "Do not pay the agent any fee the lender has not disclosed in writing", "Read the sanction letter and Key Facts Statement from the lender yourself"],
    [["Do I pay the DSA?", "DSAs are usually paid by the lender. Be cautious if an agent asks you for a fee; confirm with the lender."],
     ["Is the rate different through a DSA?", "It should match the lender’s own rate for your profile. Check the sanction letter, which comes from the lender."]]),
  "home-loan-for-salaried": t(
    "Salaried employees buying a home with a regular salary credited to their account.",
    ["Net salary, employment stability and employer", "Existing EMIs and credit history", "Age and remaining working years, which limit the tenure"],
    ["Gather salary slips, Form 16 and six months of bank statements", "Add an earning co-applicant if you need a larger amount", "Keep all EMIs within a share of take-home pay that leaves room for expenses"],
    [["How is my eligibility calculated?", "Lenders take your income, subtract existing EMIs, and size the loan so the new EMI fits within their limit, subject to the property’s value."],
     ["Does my employer matter?", "Some lenders offer better terms to employees of companies they rate well. Stable employment helps with any lender."]]),
  "home-loan-for-self-employed": t(
    "Business owners and professionals buying a home on business or professional income.",
    ["Income-tax returns and audited or certified financials, usually for two to three years", "Business vintage and bank statements", "Credit history and existing loans"],
    ["File returns on time and keep them consistent with your bank statements", "Expect lenders to use income from returns, not gross turnover", "Consider a co-applicant to strengthen the application"],
    [["Why do lenders ask for more documents?", "Self-employed income varies, so lenders read it from returns and financials over several years."],
     ["Can I get a home loan without returns?", "Some lenders assess income from banking and business records, usually at a higher rate and a lower amount."]]),
  "home-loan-for-women": t(
    "Women buying a home alone or as co-owner, and families adding a woman as co-borrower.",
    ["Income and credit history of every applicant", "Ownership share in the property", "The property itself"],
    ["Check whether any rate benefit requires the woman to be an owner or the primary applicant", "Ask about lower stamp duty for women owners, which some states offer", "Compare the total cost; a small rate concession can be outweighed by fees"],
    [["Do women get cheaper home loans?", "Some lenders offer a small rate concession to women borrowers or co-owners. Check the conditions and compare the total cost."],
     ["Does a woman co-owner reduce stamp duty?", "In some states, yes. Rules differ by state, so check with the registration office."]]),
  "home-renovation-loan": t(
    "Homeowners repairing, renovating or upgrading a home they already own.",
    ["Ownership documents for the home", "The contractor’s estimate for the work", "Income and existing EMIs"],
    ["Get a written estimate and ask which works the lender will finance", "Compare with a top-up on your existing home loan", "Plan for costs above the estimate"],
    [["Is a renovation loan cheaper than a personal loan?", "Often yes, because it is linked to your home. Compare the rate, fees and paperwork."],
     ["What work is covered?", "Usually repairs, flooring, painting, plumbing and similar improvements. Furniture and appliances may not be. Ask the lender."]]),
  "plot-loan": t(
    "Buyers purchasing a residential plot, often to build a home on it later.",
    ["Clear title and approvals for the plot", "Location, usually within approved residential limits", "Income and credit history"],
    ["Confirm the land is approved for residential use", "Ask whether you must start construction within a set time", "Expect a lower share of the value financed than for a ready home"],
    [["Is a plot loan the same as a home loan?", "No. Lenders treat plots differently, often lending a smaller share and setting conditions on construction."],
     ["Can I combine a plot and construction loan?", "Many lenders offer a composite loan that funds the plot and then the construction in stages."]]),
  "top-up-home-loan": t(
    "Existing home loan borrowers who need more funds and have built equity in their home.",
    ["Repayment record on your current home loan", "The property’s current value and the outstanding balance", "Income and credit score"],
    ["Compare the top-up rate with a personal loan", "Check the purpose rules; some lenders restrict use", "Remember the top-up extends your total debt against the home"],
    [["Why is a top-up cheaper than a personal loan?", "It is secured by your home and you have a repayment record with the lender."],
     ["How much top-up can I get?", "It depends on the property’s current value, the balance outstanding, your income and the lender’s policy."]]),
  "home-construction-loan": t(
    "Owners of a plot who want to build a house on it.",
    ["Approved building plan and plot ownership", "A cost estimate for the construction", "Income and credit history"],
    ["Understand the stage-wise disbursement schedule", "Ask whether you pay interest only during construction", "Keep a buffer for cost increases"],
    [["How is a construction loan disbursed?", "In stages, as construction progresses. The lender may inspect the site before each release."],
     ["When do full EMIs start?", "Many lenders charge interest only on the amount released until the final disbursement, then full EMIs begin."]]),
  "nri-home-loan": t(
    "Non-resident Indians buying a home in India.",
    ["Overseas income proof and employment contract", "Passport, visa and residence documents", "Credit history in India, and abroad where available"],
    ["Repay through an NRE or NRO account or permitted inward remittances", "Plan a power of attorney for someone in India to handle the paperwork", "Check the lender’s rules on loan amount, tenure and country of residence"],
    [["Can NRIs get home loans in India?", "Yes. Many banks and housing finance companies lend to NRIs within RBI’s rules."],
     ["Who manages the paperwork if I am abroad?", "You can appoint a power of attorney holder in India to handle documents and registration."]]),
  "home-extension-loan": t(
    "Homeowners adding a floor, room or other space to an existing home.",
    ["Ownership and approved plans for the extension", "The cost estimate", "Income and existing EMIs"],
    ["Get approval for the extension from the local authority", "Compare with a top-up on your existing home loan", "Budget for cost overruns"],
    [["Do I need approval to extend my home?", "Usually yes. Lenders want an approved plan before funding the extension."],
     ["Extension or renovation loan?", "An extension loan funds new space; a renovation loan funds improvements to existing space. Lenders treat them a little differently."]]),

  // Other loans
  "loan-against-car": t(
    "Car owners who need funds and want to borrow against a vehicle they own.",
    ["Ownership and registration in your name", "The car’s age, model and market value", "Income and credit history"],
    ["Check how the lender values the car", "Understand that the car is security; missed payments put it at risk", "Compare the rate with a personal loan"],
    [["Can I borrow against a car that still has a loan?", "Some lenders allow it with a top-up from the existing financier. Ask both lenders."],
     ["Do I keep using the car?", "Yes. The lender records its interest in the registration until the loan is repaid."]]),
  "micro-loan": t(
    "Low-income households and small businesses that need small loans, often through microfinance institutions.",
    ["Household income and existing borrowing", "Group membership for group loans", "KYC"],
    ["Check the total cost and repayment frequency", "Make sure total household repayments stay affordable", "Borrow from RBI-regulated lenders and ask for written terms"],
    [["What is a microfinance loan?", "A small loan, often without collateral, given to low-income households by regulated microfinance lenders."],
     ["Are there limits on how much I can borrow?", "RBI rules ask lenders to keep total household repayments within a share of household income. Lenders assess this before lending."]]),
  "two-wheeler-loan": t(
    "Buyers financing a new or used scooter or motorcycle.",
    ["Income and credit history", "The vehicle’s on-road price and your down payment", "Address proof and KYC"],
    ["Compare dealer finance with offers from banks", "Look at the total repayment, not only the EMI", "Check charges for early closure"],
    [["How much down payment do I need?", "It depends on the lender and model. A larger down payment lowers the EMI and the interest."],
     ["Does the loan include insurance and registration?", "Some lenders finance the on-road price, which includes them. Ask what is covered."]]),
  "gold-loan": t(
    "Borrowers who own gold jewellery and need funds quickly with little paperwork.",
    ["The purity and weight of the gold", "KYC", "The amount requested against the gold’s value, within RBI’s limits"],
    ["Ask how the gold is valued and stored", "Check the repayment options: regular EMIs, interest-only or bullet repayment", "Know the auction process if you miss payments"],
    [["How much can I borrow against gold?", "RBI caps the loan at a share of the gold’s value; lenders may offer less. Ask for the valuation in writing."],
     ["What happens if I cannot repay?", "After notice, the lender may auction the gold. Read the auction terms before you borrow."]]),
  "education-loan": t(
    "Students and parents funding studies in India or abroad.",
    ["Admission letter and fee structure", "Co-applicant’s income and credit history", "Security for larger amounts"],
    ["Check what costs are covered: fees, living costs, travel, equipment", "Ask about the moratorium and whether interest is charged during it", "The interest may be tax-deductible under Section 80E under the old tax regime"],
    [["When does repayment start?", "Usually after the course plus a moratorium period. Interest may build during the moratorium, so paying it early can lower the total."],
     ["Is collateral needed?", "Smaller loans may be unsecured; larger ones may need security or a guarantor. It depends on the lender."]]),
  "car-loan": t(
    "Buyers financing a new or used car.",
    ["Income and credit history", "The car’s on-road price and your down payment", "Your existing EMIs"],
    ["Compare dealer finance with offers from banks", "Choose a tenure that matches how long you will keep the car", "Check charges for early closure"],
    [["New or used car loan: which is cheaper?", "New car loans usually have lower rates. Used car loans may cost more and run shorter."],
     ["Does a longer tenure make sense?", "It lowers the EMI but raises total interest, and you may owe more than the car is worth for longer."]]),

  // Business and project loans (listed under Other Loans)
  "commercial-vehicle-loan": t(
    "Transporters, fleet owners and first-time operators buying a truck, bus, tempo or other goods or passenger vehicle for business use.",
    ["Your driving or transport experience and any existing fleet", "Income from contracts, freight or routes, shown in bank statements", "The vehicle’s price, body cost and your down payment", "Your credit history and existing vehicle EMIs"],
    ["Ask what share of the on-road price and body building is funded", "Match the EMI to months when the vehicle actually earns, including slow seasons", "Check insurance, permit and fitness costs you must keep current while the loan runs"],
    [["Can a first-time buyer get a commercial vehicle loan?", "Some lenders fund first-time users, often with a larger down payment, a guarantor or proof of an assured contract."],
     ["Is a used commercial vehicle financed?", "Many lenders fund used vehicles after a valuation, usually for a shorter tenure and a lower share of the value."]]),
  "construction-equipment-loan": t(
    "Contractors and rental operators buying excavators, backhoe loaders, cranes, rollers or other construction machines.",
    ["Your contracting or equipment-rental track record", "Work orders or contracts the machine will be used on", "The equipment quotation, make and model", "Bank statements, tax returns and existing equipment loans"],
    ["Check the share of the invoice funded and whether accessories and insurance are included", "Plan for monsoon or idle months when the machine earns less", "Ask about charges for part-prepayment if a large contract pays early"],
    [["Is the machine itself the security?", "Usually the equipment is hypothecated to the lender until the loan closes. Some lenders ask for extra security for new businesses."],
     ["Can I finance used construction equipment?", "Many lenders do after a valuation, usually for a lower amount and shorter tenure than for a new machine."]]),
  "construction-finance": t(
    "Builders and developers who need funds to build a residential or commercial project, usually repaid from sales or the project’s receivables.",
    ["The developer’s past projects and delivery record", "Land title, approved plans and RERA registration where it applies", "Project cost, funding plan and expected sales", "How much of the cost the promoter brings in"],
    ["Ask how money is released: most lenders disburse in stages against construction progress", "Check whether sale proceeds must pass through an escrow account", "Make sure the repayment schedule fits realistic sales timelines, not best-case ones"],
    [["Is construction finance the same as a home construction loan?", "No. A home construction loan is for an individual building their own home. Construction finance funds a developer’s project for sale."],
     ["Why do lenders check RERA registration?", "Registration and its escrow rules show the project is approved and that buyer money is used for that project."]]),
  "lease-rental-discounting": t(
    "Owners of commercial property let to businesses (offices, shops, warehouses) who want a loan repaid from the rent.",
    ["The lease agreement: rent, remaining lock-in and term", "The tenant’s standing, such as a listed company, bank or large chain", "The property’s title and market value", "Whether rent can be paid straight into an account the lender controls"],
    ["Ask how the amount is set: it usually depends on the rent for the remaining lease, less a margin", "Check what happens if the tenant leaves before the loan ends", "Compare the rate with a loan against property on the same building"],
    [["How is LRD different from a loan against property?", "LRD is sized and repaid from the rent a tenant pays. A loan against property is based on the property value and your own income."],
     ["Can I get LRD on a residential flat?", "Most lenders offer LRD only on commercial property leased to businesses, not on homes let to individuals."]]),
  "machinery-loan": t(
    "Manufacturers and MSMEs buying new or used plant and machinery to add capacity, cut costs or start a new product line.",
    ["The supplier quotation and the machine’s purpose in your business", "Business vintage, turnover and bank statements", "Financial statements and tax returns", "Whether the purchase qualifies for a credit guarantee such as CGTMSE"],
    ["Ask what share of the machine’s cost is funded and whether installation is included", "Plan for the time between installing the machine and earning from it", "Check if the machine alone is the security or if other collateral is asked for"],
    [["Is a machinery loan available without collateral?", "Some loans for MSMEs can be covered by a credit guarantee scheme. Ask the lender whether your loan qualifies."],
     ["Can I fund imported machinery?", "Many lenders do. Ask how they handle customs duty, foreign-currency invoices and any letter of credit needed."]]),
  "medical-equipment-loan": t(
    "Doctors, clinics, diagnostic centres and hospitals buying equipment such as X-ray, ultrasound or MRI machines, dental chairs or lab analysers.",
    ["Your medical registration and years of practice", "Practice or hospital income in bank statements and tax returns", "The equipment quotation and supplier", "Existing loans on the practice"],
    ["Estimate how many patients or tests a month the equipment needs to cover its EMI", "Check whether service contracts, installation and accessories are funded", "Compare a loan with leasing for equipment that becomes outdated quickly"],
    [["Is the equipment used as security?", "Usually yes: the equipment is hypothecated to the lender. Larger amounts may need extra security."],
     ["Can a newly qualified doctor get this loan?", "Some lenders fund new practitioners based on qualifications, often for smaller amounts or with a co-applicant."]]),
  "project-finance": t(
    "Businesses and promoters setting up a new unit or expanding a large one, such as a factory, hotel, hospital, warehouse or renewable energy plant.",
    ["A detailed project report with costs, timelines and projected cash flow", "The promoter’s own contribution and track record", "Approvals, land and the security offered", "Whether projected earnings cover repayments with a comfortable margin"],
    ["Keep cost estimates realistic and include a buffer for overruns", "Ask about a moratorium on repayments until the project starts earning", "Check the conditions you must meet before each disbursement"],
    [["What is a moratorium in project finance?", "A period, often until the project starts operating, when you pay only interest or nothing, before regular repayments begin."],
     ["How much must the promoter contribute?", "It depends on the lender and project. Many lenders expect a meaningful share of the cost as promoter equity before they disburse."]]),
};
