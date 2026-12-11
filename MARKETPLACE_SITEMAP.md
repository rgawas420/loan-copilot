# Marketplace sitemap

The public Marketplace has **113 pages**. Every one has its own URL, opens directly and survives a refresh. The server answers any other `/marketplace/...` path with 404 (the app shows "Page not found").

The list is generated, not kept by hand: `frontend/src/marketplace/seo.js` builds it from the same data the pages render; `npm run build` writes it to `frontend/dist/seo-pages.json`, and the server uses that file for each page's title and description, for 404s and for `/sitemap.xml`. Regenerate the tables below from that file when pages are added.

## App routes (not in the sitemap)

| Route | Access | Page |
| --- | --- | --- |
| /sign-in | Public | Sign in and registration (AuthScreen) |
| /copilot | Signed in | The workspace, or the banking-partner review |
| /#/... | Account permissions | Workspace deep links (New Chat, Document Chat, admin ...) |
| /sitemap.xml | Public | The pages below (needs `PUBLIC_BASE_URL`) |
| /robots.txt | Public | Allows everything but the app and API paths |
## Home (1)

| Route | Title |
| --- | --- |
| / | 9paisa: compare loans, check eligibility and plan EMIs |

## Main pages (8)

| Route | Title |
| --- | --- |
| /marketplace/personal-loan | Personal Loan: rates, eligibility and EMI |
| /marketplace/business-loan | Business Loan: rates, eligibility and EMI |
| /marketplace/home-loan | Home Loan: rates, eligibility and EMI |
| /marketplace/loan-against-property | Loan Against Property: rates, eligibility and EMI |
| /marketplace/credit-score | Credit Score: free reports, ranges and how to improve |
| /marketplace/emi-calculator | EMI Calculator |
| /marketplace/bill-payments | Bill Payments: guides for card, loan and utility bills |
| /marketplace/learn | Learn & Resources: guides on loans and credit |

## Loan topic pages (55)

| Route | Title |
| --- | --- |
| /marketplace/loans/pre-approved-personal-loan | Pre-Approved Personal Loan |
| /marketplace/loans/personal-loan-app | Personal Loan App |
| /marketplace/loans/personal-loan-low-credit-score | Personal Loan for Low Credit Score |
| /marketplace/loans/personal-loan-balance-transfer | Personal Loan Balance Transfer |
| /marketplace/loans/loan-on-credit-card | Loan on Credit Card |
| /marketplace/loans/medical-loan | Medical Loan |
| /marketplace/loans/travel-loan | Travel Loan |
| /marketplace/loans/debt-consolidation-loan | Debt Consolidation Loan |
| /marketplace/loans/wedding-loan | Wedding Loan |
| /marketplace/loans/personal-overdraft | Overdraft Loan (Personal Loan) |
| /marketplace/loans/flexi-loan | Flexi Loan |
| /marketplace/loans/short-term-loan | Short Term Loan |
| /marketplace/loans/term-loan | Term Loan |
| /marketplace/loans/personal-loan-for-salaried | Loan for Salaried Employees |
| /marketplace/loans/personal-loan-for-self-employed | Loan for Self Employed |
| /marketplace/loans/personal-loan-for-seniors | Loan for Senior Citizens |
| /marketplace/loans/personal-loan-for-students | Loan for Students |
| /marketplace/loans/personal-loan-for-doctors | Loan for Doctors (Personal Loan) |
| /marketplace/loans/personal-loan-for-women | Loan for Women |
| /marketplace/loans/business-loan-interest-rates | Business Loan Interest Rates |
| /marketplace/loans/business-loan-low-credit-score | Business Loan for Low Credit Score |
| /marketplace/loans/msme-loan | MSME Loan |
| /marketplace/loans/business-loan-for-ca | Loan for CA |
| /marketplace/loans/business-loan-for-doctors | Loan for Doctors (Business Loan) |
| /marketplace/loans/dairy-farming-loan | Dairy Farming Loan |
| /marketplace/loans/small-business-loan | Small Business Loan |
| /marketplace/loans/goat-farming-loan | Goat Farming Loan |
| /marketplace/loans/startup-loan | Startup Loan |
| /marketplace/loans/poultry-farm-loan | Poultry Farm Loan |
| /marketplace/loans/professional-loan | Professional Loan |
| /marketplace/loans/mudra-loan | Mudra Loan |
| /marketplace/loans/pmegp-loan | PMEGP Loan |
| /marketplace/loans/letter-of-credit | Letter of Credit |
| /marketplace/loans/cgtmse-loan | CGTMSE Loan |
| /marketplace/loans/business-overdraft | Overdraft Loan (Business Loan) |
| /marketplace/loans/working-capital-loan | Working Capital Loan |
| /marketplace/loans/home-loan-interest-rates | Home Loan Interest Rates |
| /marketplace/loans/home-loan-balance-transfer | Home Loan Balance Transfer |
| /marketplace/loans/home-loan-low-credit-score | Home Loan for Low Credit Score |
| /marketplace/loans/home-loan-dsa | Home Loan DSA |
| /marketplace/loans/home-loan-for-salaried | Home Loan for Salaried Employees |
| /marketplace/loans/home-loan-for-self-employed | Home Loan for Self Employed |
| /marketplace/loans/home-loan-for-women | Home Loan for Women |
| /marketplace/loans/home-renovation-loan | Home Renovation Loan |
| /marketplace/loans/plot-loan | Plot Loan |
| /marketplace/loans/top-up-home-loan | Top-Up Home Loan |
| /marketplace/loans/home-construction-loan | Home Construction Loan |
| /marketplace/loans/nri-home-loan | NRI Home Loan |
| /marketplace/loans/home-extension-loan | Home Extension Loan |
| /marketplace/loans/loan-against-car | Loan Against Car |
| /marketplace/loans/micro-loan | Micro Loan |
| /marketplace/loans/two-wheeler-loan | Two Wheeler Loan |
| /marketplace/loans/gold-loan | Gold Loan |
| /marketplace/loans/education-loan | Education Loan |
| /marketplace/loans/car-loan | Car Loan |

## Calculators (25)

| Route | Title |
| --- | --- |
| /marketplace/calculators/fixed-deposit | Fixed Deposit Calculator |
| /marketplace/calculators/gst | GST Calculator |
| /marketplace/calculators/sip | SIP Calculator |
| /marketplace/calculators/daily-sip | Daily SIP Calculator |
| /marketplace/calculators/mutual-fund | Mutual Fund Calculator |
| /marketplace/calculators/recurring-deposit | Recurring Deposit Calculator |
| /marketplace/calculators/nps | NPS Calculator |
| /marketplace/calculators/credit-card-rewards | Credit Card Rewards Calculator |
| /marketplace/calculators/personal-loan-emi | Personal Loan EMI Calculator |
| /marketplace/calculators/home-loan-emi | Home Loan EMI Calculator |
| /marketplace/calculators/business-loan-emi | Business Loan EMI Calculator |
| /marketplace/calculators/gold-loan-emi | Gold Loan EMI Calculator |
| /marketplace/calculators/two-wheeler-loan-emi | Two Wheeler Loan EMI Calculator |
| /marketplace/calculators/loan-against-property-emi | Loan Against Property EMI Calculator |
| /marketplace/calculators/term-loan-emi | Term Loan EMI Calculator |
| /marketplace/calculators/tractor-loan-emi | Tractor Loan EMI Calculator |
| /marketplace/calculators/mudra-loan-emi | Mudra Loan EMI Calculator |
| /marketplace/calculators/car-loan-emi | Car Loan EMI Calculator |
| /marketplace/calculators/education-loan-emi | Education Loan EMI Calculator |
| /marketplace/calculators/personal-loan-eligibility | Personal Loan Eligibility Calculator |
| /marketplace/calculators/home-loan-eligibility | Home Loan Eligibility Calculator |
| /marketplace/calculators/business-loan-eligibility | Business Loan Eligibility Calculator |
| /marketplace/calculators/loan-against-property-eligibility | Loan Against Property Eligibility Calculator |
| /marketplace/calculators/home-loan-prepayment | Home Loan Prepayment Calculator |
| /marketplace/calculators/personal-loan-prepayment | Personal Loan Prepayment Calculator |

## Credit Score pages (11)

| Route | Title |
| --- | --- |
| /marketplace/credit-score/free-cibil-score | Free CIBIL Score |
| /marketplace/credit-score/free-experian-score | Free Experian Score |
| /marketplace/credit-score/free-equifax-score | Free Equifax Score |
| /marketplace/credit-score/free-crif-score | Free CRIF Score |
| /marketplace/credit-score/cibil-score-check-by-pan | CIBIL Score Check by PAN |
| /marketplace/credit-score/how-to-increase-cibil-score | How to Increase CIBIL Score |
| /marketplace/credit-score/credit-score-for-personal-loan | Credit Score for Personal Loan |
| /marketplace/credit-score/credit-score-for-credit-card | Credit Score for Credit Card |
| /marketplace/credit-score/credit-report | Credit Report |
| /marketplace/credit-score/credit-score-dispute-resolution | Credit Score Dispute Resolution |
| /marketplace/credit-score/credit-health-improvement | Credit Health Improvement |

## Bill payment guides (5)

| Route | Title |
| --- | --- |
| /marketplace/bill-payments/credit-card-bill | Credit Card Bill Payment Guide |
| /marketplace/bill-payments/loan-emi-repayment | Loan EMI Repayment Payment Guide |
| /marketplace/bill-payments/electricity-bill | Electricity Bill Payment Guide |
| /marketplace/bill-payments/mobile-postpaid-bill | Mobile Postpaid Bill Payment Guide |
| /marketplace/bill-payments/broadband-bill | Broadband Bill Payment Guide |

## Learn & Resources articles (8)

| Route | Title |
| --- | --- |
| /marketplace/learn/how-emi-is-calculated | How your EMI is calculated |
| /marketplace/learn/fixed-vs-floating-interest-rate | Fixed or floating interest rate? |
| /marketplace/learn/what-lenders-check | What lenders check before approving a loan |
| /marketplace/learn/reading-your-credit-report | Reading your credit report in ten minutes |
| /marketplace/learn/prepay-or-invest | Prepay your loan or invest the money? |
| /marketplace/learn/home-loan-documents | Documents to keep ready for a home loan |
| /marketplace/learn/secured-vs-unsecured-loans | Secured and unsecured loans |
| /marketplace/learn/avoid-loan-fraud | How to spot a loan fraud |

