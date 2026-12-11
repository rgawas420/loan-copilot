# Urban Money public marketplace implementation prompt

Extend the existing responsive website. At `/`, show a browsable financial marketplace with original Urban Money branding. Use Paisabazaar as the reference for information architecture, product discovery, navigation, comparisons and calculators.

Keep public pages, search, comparisons and calculators available without sign-in. Link Sign In to the existing AuthScreen. After sign-in, load permissions from /api/auth/me and open the existing workspace or the authorized requested workspace deep link. Preserve current account types, banker approval, registration, admin authorization, feature flags, workspace hash links and protected APIs. Return to the public homepage after logout. Allow signed-in visitors to browse the marketplace and provide an Open Copilot link.

Use the attached inventory below to build a sitemap, implement public navigation and the homepage, deliver all detailed pages and calculators, then verify routes, responsive behavior, SEO and authentication. Reuse existing calculator logic where possible. Label sample data and demo flows clearly. Use real partner details, testimonials and links only when verified. Keep demo flows free of sensitive personal and payment information.

## Original reference brief

Study and use https://www.paisabazaar.com/ as the primary reference website.
I want to build a complete financial marketplace As HOME Page with a similar professional appearance, user experience, homepage structure, navigation system, product categories, landing pages, and responsive design.
The objective is NOT to create only a homepage.
Build a complete multi-page financial marketplace website where every menu item, submenu item, product card, promotional banner, and CTA navigates to its respective functional page.
Use Paisabazaar as a design and information-architecture reference
Reference:
https://www.paisabazaar.com/
2. First Phase: Study the Reference Website
Before writing code:
1.	Visit the complete reference website.
2.	Study its homepage from top to bottom.
3.	Inspect all navbar menus and dropdowns.
4.	Identify every main navigation category.
5.	Inspect submenu items and their destination URLs.
6.	Study product landing pages.
7.	Study product comparison pages.
8.	Study calculators and their interfaces.
9.	Study footer sections.
10.	Study desktop, tablet and mobile layouts.
Create a complete website sitemap before implementation.
Do not miss any important page linked from the homepage or navigation menu.
3. Main Navigation and Menu Structure
Create a professional mega-menu navigation system.
A. Credit Score
Create these pages:
•	Credit Score
•	Free CIBIL Score
•	Free Experian Score
•	Free Equifax Score
•	Free CRIF Score
•	CIBIL Score Check by PAN
•	How to Increase CIBIL Score
•	Credit Score for Personal Loan
•	Credit Score for Credit Card
•	Credit Report
•	Credit Score Dispute Resolution
•	Credit Health Improvement
B. Loans
Create separate product pages.
Personal Loan
•	Personal Loan
•	Pre-Approved Personal Loan
•	Personal Loan Interest Rates
•	Personal Loan Eligibility
•	Personal Loan for Salaried Employees
•	Personal Loan for Self-Employed
•	Personal Loan for Low CIBIL Score
•	Personal Loan Balance Transfer
•	Instant Personal Loan
•	Loan by Amount
•	Medical Loan
•	Wedding Loan
•	Travel Loan
•	Debt Consolidation Loan
•	Overdraft Loan
Business Loan
•	Business Loan
•	Business Loan Interest Rates
•	MSME Loan
•	Small Business Loan
•	Startup Business Loan
•	Working Capital Loan
•	Mudra Loan
•	PMEGP Loan
•	CGTMSE Loan
•	Machinery Loan
•	Business Loan for Doctors
•	Business Loan for CA
•	Business Loan Eligibility
Home Loan
•	Home Loan
•	Home Loan Interest Rates
•	Home Loan Eligibility
•	Home Loan Balance Transfer
•	Home Renovation Loan
•	Plot Loan
•	Home Construction Loan
•	Top-Up Home Loan
•	NRI Home Loan
•	Home Loan for Self-Employed
•	Home Loan for Women
Other Loans
•	Loan Against Property
•	Loan Against Car
•	Gold Loan
•	Education Loan
•	Car Loan
•	Two Wheeler Loan
•	Micro Loan
C. Calculators
Build fully functional financial calculators.
Loan EMI Calculators
•	Personal Loan EMI Calculator
•	Home Loan EMI Calculator
•	Business Loan EMI Calculator
•	Loan Against Property EMI Calculator
•	Gold Loan EMI Calculator
•	Education Loan EMI Calculator
•	Car Loan EMI Calculator
•	Mudra Loan EMI Calculator
Loan Eligibility
•	Personal Loan Eligibility Calculator
•	Home Loan Eligibility Calculator
•	Business Loan Eligibility Calculator
•	Loan Against Property Eligibility Calculator
Other Calculators
•	SIP Calculator
•	Mutual Fund Calculator
•	Daily SIP Calculator
•	Fixed Deposit Calculator
•	Recurring Deposit Calculator
•	NPS Calculator
•	GST Calculator
•	Home Loan Prepayment Calculator
•	Personal Loan Prepayment Calculator
•	Credit Card Rewards Calculator
All calculators must accept user inputs and display real-time calculated results with proper formulas.
4. Homepage Design
Build a complete homepage inspired by the reference.
Implement the following sections in the same general visual hierarchy:
1.	Top announcement/contact bar.
2.	Main header with logo, search, Sign In and navigation.
3.	Multi-column mega-menu.
4.	Main promotional hero banner with rotating slides.
5.	Credit score promotional section.
6.	Loans and Other product grid.
7.	Popular Personal Loan offers.
8.	Business Loan promotional section.
9.	Home Loan and Loan Against Property section.
10.	Credit Score and Credit Health section.
11.	Download Mobile App promotional section.
12.	Why Choose Us section.
13.	Bank and NBFC partner logos.
14.	Customer testimonials.
15.	Frequently Asked Questions.
16.	Financial education and latest articles.
17.	Complete multi-column footer.
Use realistic sample financial product data.
5. Mega Menu Design
The navigation menu is extremely important.
Desktop:
•	Horizontal navbar.
•	Hover and click-based dropdowns.
•	Large multi-column mega menus.
•	Group submenu links by category.
•	Product icons.
•	Featured promotional product card.
•	Popular product links.
•	Clear active menu indication.
Mobile:
•	Hamburger menu.
•	Expandable accordion categories.
•	Nested submenu navigation.
•	Touch-friendly interactions.
•	Smooth animations.
All navigation links must work.
6. Product Landing Page Template
Create a reusable landing page design for every financial product.
Each product landing page should contain:
1.	Breadcrumb navigation.
2.	Product-specific hero banner.
3.	Main heading and description.
4.	Primary CTA.
5.	Product benefits.
6.	Eligibility criteria.
7.	Interest rates or charges, where applicable.
8.	Required documents.
9.	Bank/NBFC comparison table.
10.	Product features.
11.	Application process.
12.	Frequently Asked Questions.
13.	Related calculators.
14.	Related financial articles.
15.	Related products.
16.	SEO content section.
Example:
Personal Loan page, Business Loan page, Home Loan page and Credit Card page must each have their own relevant content and sections.
Do not use identical generic content for every page.
7. Product Comparison Pages
Build comparison interfaces for:
•	Personal Loans
•	Business Loans
•	Home Loans
•	Credit Cards
•	Fixed Deposits
•	Bonds
Comparison tables should support:
•	Product name.
•	Bank/NBFC name.
•	Interest rate or yield.
•	Loan amount or investment amount.
•	Tenure.
•	Processing fee.
•	Eligibility.
•	Features.
•	Apply Now CTA.
Use clearly labelled sample data until live lender APIs are integrated. Never present sample rates as verified live offers.
8. Design System
Create a modern, professional Indian fintech design.
Design characteristics:
•	Clean white backgrounds.
•	Blue primary color palette.
•	Dark navy headings.
•	Light blue backgrounds for selected sections.
•	Subtle orange accent colors.
•	Rounded cards.
•	Soft shadows.
•	Modern typography.
•	Professional financial illustrations.
•	Consistent spacing.
•	Clean icons.
•	Well-structured layouts.
The overall visual quality should be comparable to a leading Indian fintech marketplace.
Avoid:
•	Generic AI-generated dashboard appearance.
•	Excessive gradients.
•	Excessive animations.
•	Oversized typography.
•	Inconsistent cards.
•	Empty placeholder sections.
•	Repeated generic content.
Architecture:
•	Reusable components.
•	Centralized route configuration.
•	Dynamic product page templates.
•	Reusable mega-menu.
•	Centralized product data.
•	Shared design tokens.
•	Reusable calculator components.
•	SEO-friendly page metadata.
•	Lazy loading.
•	Responsive image optimization.
Create a clean folder structure.
Suggested structure:
src/
components/
layout/
header/
navigation/
mega-menu/
footer/
cards/
banners/
tables/
forms/
pages/
home/
credit-score/
loans/
credit-cards/
investments/
insurance/
calculators/
bill-payments/
resources/
data/
navigation.ts
products.ts
lenders.ts
articles.ts
routes/
AppRoutes.tsx
hooks/
services/
utils/
theme/
assets/
10. Routing Requirements
Every page must have its own meaningful URL.
Examples:
/credit-score/
/cibil-score/
/personal-loan/
/personal-loan/interest-rates/
/business-loan/
/business-loan/msme-loan/
/home-loan/
/home-loan/balance-transfer/
/loan-against-property/

/calculators/personal-loan-emi-calculator/
/calculators/home-loan-emi-calculator/
/bill-payments/credit-card-bill/
All pages must support direct URL access, browser refresh and navigation.
No broken routes or dead buttons.
11. Responsive Requirements
Desktop:
•	Full mega-menu.
•	Multi-column sections.
•	Professional comparison tables.
Tablet:
•	Adaptive grids.
•	Proper navigation.
•	Optimized spacing.
Mobile:
•	Responsive hamburger menu.
•	Stacked product cards.
•	Mobile-friendly forms.
•	Horizontal scrolling comparison tables where appropriate.
•	Sticky bottom CTA when useful.
•	No horizontal overflow.
Test common mobile screen widths.
12. SEO Requirements
Implement:
•	Unique page titles.
•	Meta descriptions.
•	Canonical URLs.
•	Open Graph metadata.
•	Structured data where applicable.
•	Breadcrumbs.
•	Internal linking.
•	SEO-friendly URLs.
•	Heading hierarchy.
•	FAQ schema where eligible.
•	Sitemap.
•	Robots.txt.
Each product page must have unique and useful content.
13. Functional Requirements
The following must actually work:
•	Navbar and mega-menu.
•	Product navigation.
•	Search interface.
•	Hero carousel.
•	Product filters.
•	Comparison tables.
•	Calculators.
•	Application forms.
•	Login and registration entry points.
•	FAQ accordions.
•	Mobile menu.
•	CTA buttons.
•	Related product navigation.
Use realistic sample data for the frontend prototype.
Do not pretend that loan applications, credit bureau checks, payments or lender approvals are live integrations unless APIs and backend services are actually connected.
14. Execution Strategy
Do not attempt to create all pages as one generic component.
Build in phases:
Phase 1: Reference research, sitemap and design system.
Phase 2: Header, navbar, mega-menu and homepage.
Phase 3: Personal Loan, Business Loan, Home Loan and other loan pages.
Phase 4: Calculators and bill payment pages.
Phase 5: Learn & Resources and footer.
Phase 6: Responsive testing, SEO and performance optimization.
After each phase, test every route and interaction.
15. Final Deliverables
I expect:
1.	Complete website sitemap.
2.	Complete navbar and mega-menu.
3.	Full homepage.
4.	All listed product landing pages.
5.	All calculator pages.
6.	Responsive mobile and desktop design.
7.	Reusable component architecture.
8.	Functional navigation.
9.	Realistic sample data.
10.	SEO implementation.
11.	Final testing report.
MOST IMPORTANT INSTRUCTIONS
•	First study the actual Paisabazaar website.
•	Do not create only a homepage.
•	Include every important page visible in the homepage and navigation menus.
•	Do not skip submenu pages.
•	Every menu item must open its respective page.
•	Every page must have unique relevant content.
•	Focus on design accuracy, professional fintech UI and complete page coverage.
•	Do not break or unnecessarily replace existing project functionality.
•	If the existing project already has components or routes, inspect and reuse them.
•	Work phase by phase and verify the result before moving to the next phase.
Start by producing the complete sitemap and page inventory. Then begin implementation.


