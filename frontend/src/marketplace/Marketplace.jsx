import { lazy, Suspense, useEffect, useState } from "react";
import logoMark from "../assets/logo-mark.png";
import { loadSkinFonts } from "../skin.js";
import { api } from "../api.js";
import MarketplaceMenu from './MarketplaceMenu.jsx';
import MarketplaceMobileMenu from './MarketplaceMobileMenu.jsx';
import MarketplaceHome from './MarketplaceHome.jsx';
import MarketplaceFooter from './MarketplaceFooter.jsx';
import { productPages } from './productPages.js';
import { toolPages, toolPath } from "./toolPages.js";
import { creditPages, creditPath } from "./creditScorePages.js";
import { healthPages, healthPath } from "./loanHealthPages.js";
import { articlePath, articles } from "./articles.js";
import { calculatorGroups, calculatorPath, loanEmiProfiles } from "./calculators.js";
import { products, productUrl } from "./marketplaceProducts.js";
import { pageMeta, SITE_NAME, structuredData, withOverrides } from "./seo.js";
import { loanTopics } from "./loanNavigation.js";
import { longLoanPages } from "./longLoanPages.js";
import './marketplace.css';
import './marketplaceMobile.css';
import './marketplaceMobilePages.css';
import './marketplaceMobileCalculators.css';
import './marketplaceMobileContent.css';
import './marketplaceBrand.css';     // the 9paisa logo colours on every Marketplace page

// The header, menu, home page and footer load with the Marketplace; each kind of inner page loads when first opened.
const named = (load, name) => lazy(() => load().then((module) => ({ default: module[name] })));
import { H1, LearnContext, readLearn, readSeoOverrides, SeoContext } from "./seoContent.jsx";
const LoanLanding = lazy(() => import("./LoanLanding.jsx"));
const LoanEligibility = lazy(() => import("./LoanEligibility.jsx"));
const CalculatorGuide = lazy(() => import("./CalculatorGuide.jsx"));
const FixedDepositCalculator = lazy(() => import("./FixedDepositCalculator.jsx"));
const GstCalculator = lazy(() => import("./GstCalculator.jsx"));
const SipCalculator = lazy(() => import("./SipCalculator.jsx"));
const LoanEmiPage = lazy(() => import("./LoanEmiPage.jsx"));
const TractorLoanEmi = lazy(() => import("./TractorLoanEmi.jsx"));
const CompactLoanEmi = lazy(() => import("./CompactLoanEmi.jsx"));
const LoanPrepayment = lazy(() => import("./LoanPrepayment.jsx"));
const EmiCalculator = lazy(() => import("./EmiCalculator.jsx"));
const LoanProductPage = lazy(() => import("./LoanProductPage.jsx"));
const LongLoanPage = lazy(() => import("./LongLoanPage.jsx"));
const planning = () => import("./PlanningCalculators.jsx");
const MutualFundCalculator = named(planning, "MutualFundCalculator");
const RecurringDepositCalculator = named(planning, "RecurringDepositCalculator");
const NpsCalculator = named(planning, "NpsCalculator");
const CardRewardsCalculator = named(planning, "CardRewardsCalculator");
const toolsPages = () => import("./ToolPages.jsx");
const ToolPage = lazy(toolsPages);
const ToolsHub = named(toolsPages, "ToolsHub");
const credit = () => import("./CreditScore.jsx");
const CreditScorePage = lazy(credit);
const CreditScoreHub = named(credit, "CreditScoreHub");
const health = () => import("./LoanHealth.jsx");
const LoanHealthPage = lazy(health);
const LoanHealthHub = named(health, "LoanHealthHub");
const learn = () => import("./Learn.jsx");
const Article = lazy(learn);
const LearnHub = named(learn, "LearnHub");

const planningCalculators = { "mutual-fund": MutualFundCalculator, recurring: RecurringDepositCalculator, nps: NpsCalculator, rewards: CardRewardsCalculator };
const eligibilityKinds = { "personal-loan-eligibility": "personal", "business-loan-eligibility": "business", "loan-against-property-eligibility": "lap" };

const url = productUrl;

// <head> tags for the current page; restored to the app's own on leaving the Marketplace.
function headTag(selector, create) {
  let element = document.head.querySelector(selector);
  if (!element) {
    element = create();
    element.dataset.mp = "";
    document.head.append(element);
  }
  return element;
}

/** The page metadata of an article written in Admin > Learn articles (as the server's learn_articles.page_meta). */
function learnMeta(learn, path) {
  const a = learn?.article;
  if (!a || path !== articlePath(a.slug)) return null;
  return { path, title: `${a.title} | ${SITE_NAME}`, description: a.summary, breadcrumbs: [["Learn & Resources", articlePath()], [a.title, null]], faq: a.faq ?? [] };
}

function applyMeta(path, overrides, learn) {
  const found = learnMeta(learn, path) ?? pageMeta(path);
  const meta = found ? withOverrides(found, overrides) : { path, title: `Page not found | ${SITE_NAME}`, description: "", breadcrumbs: [], faq: [], missing: true };
  const origin = window.location.origin;
  const previous = { title: document.title, description: document.head.querySelector('meta[name="description"]')?.content };
  document.title = meta.title;
  const set = (attr, key, value) => headTag(`meta[${attr}="${key}"]`, () => {
    const element = document.createElement("meta");
    element.setAttribute(attr, key);
    return element;
  }).setAttribute("content", value);
  if (meta.description) set("name", "description", meta.description);
  set("name", "robots", meta.missing || meta.noindex ? "noindex" : "index, follow");
  if (meta.og_image) set("property", "og:image", meta.og_image);
  set("property", "og:title", meta.title);
  set("property", "og:description", meta.description);
  // Admin > SEO can point the canonical elsewhere (as the server's HTML does); otherwise the page's own address
  const canonicalUrl = meta.canonical ? (meta.canonical.startsWith("/") ? origin + meta.canonical : meta.canonical) : origin + path;
  set("property", "og:url", canonicalUrl);
  set("property", "og:type", meta.path.startsWith("/marketplace/learn/") ? "article" : "website");
  set("property", "og:site_name", SITE_NAME);
  const canonical = headTag('link[rel="canonical"]', () => Object.assign(document.createElement("link"), { rel: "canonical" }));
  canonical.href = canonicalUrl;
  // The server writes the JSON-LD with the page (with Admin > SEO edits and an article's Article data): keep it.
  const ld = headTag('script[type="application/ld+json"][data-mp]', () => Object.assign(document.createElement("script"), { type: "application/ld+json" }));
  if (!ld.textContent || meta.missing) ld.textContent = meta.missing ? "" : JSON.stringify(structuredData(meta, origin));
  return () => {
    document.title = previous.title;
    if (previous.description) document.head.querySelector('meta[name="description"]')?.setAttribute("content", previous.description);
    document.head.querySelectorAll("[data-mp]").forEach((element) => element.remove());
  };
}

// seoOverrides / learnData: given when rendering in Node (prerender.jsx, the render check); in the browser they come
// from what the server embedded in the page.
export default function Marketplace({ path, signedIn, seoOverrides, learnData }) {
  useEffect(loadSkinFonts, []);
  const [overrides] = useState(() => seoOverrides ?? readSeoOverrides());   // Admin > SEO edits for this page
  const [learn] = useState(() => learnData ?? readLearn());                  // Admin > Learn articles (Learn pages)
  useEffect(() => applyMeta(path, overrides, learn), [path]);   // eslint-disable-line react-hooks/exhaustive-deps
  const selected = products.find((product) => path === url(product.slug));
  const selectedCalculator = calculatorGroups.flatMap((group) => group.tools).find(({ slug }) => path === calculatorPath(slug));
  const guideCalculator = selectedCalculator ?? (selected?.slug === "emi-calculator" ? { ...selected, type: "emi" } : null);
  const topic = loanTopics.find(({ href }) => path === href);
  const parentLoan = topic && products.find(({ slug }) => slug === topic.category);
  const toolPage = toolPages.find(({ slug }) => path === toolPath(slug));
  const creditPage = creditPages.find(({ slug }) => path === creditPath(slug));
  const healthPage = healthPages.find(({ slug }) => path === healthPath(slug));
  const article = (learn?.article && path === articlePath(learn.article.slug) ? learn.article : null)
    ?? articles.find(({ slug }) => path === articlePath(slug));
  const PlanningCalculator = selectedCalculator && planningCalculators[selectedCalculator.type];
  const pageTitle = selectedCalculator?.name ?? selected?.name ?? topic?.label;
  const home = path === "/";
  const accountHref = signedIn ? "/copilot" : "/sign-in";       // page buttons: continue in Loan Copilot
  const authHref = signedIn ? "/" : "/sign-in";                // the header / menu / footer account button
  const accountLabel = signedIn ? "Sign Out" : "Sign In";
  // Signed in: the account button signs out, then reloads the Marketplace home signed out
  async function signOut(event) {
    event.preventDefault();
    try { await api.logout(); } catch { /* the session is gone either way */ }
    window.location.assign("/");
  }
  const onAccount = signedIn ? signOut : undefined;
  return <SeoContext.Provider value={overrides}><LearnContext.Provider value={learn}><div className="mp">
    <header className="mp-header">
      <div className="mp-utility">
        <nav className="mp-header-wrap mp-utility-links" aria-label="Quick links">
          <a href="/#marketplace-help"><span aria-hidden="true">?</span>Help &amp; FAQs</a>
          <a href={articlePath()}><span aria-hidden="true">✎</span>Learn</a>
        </nav>
      </div>
      <div className="mp-header-wrap mp-nav">
        {/* phones only (hidden above 760px): ☰ sits left of the logo */}
        <MarketplaceMobileMenu products={products} productUrl={url} currentPath={path}
          quickLinks={[{ href: "/#marketplace-help", label: "Help & FAQs" }]}
          account={{ href: authHref, label: accountLabel, onClick: onAccount }} />
        <a href="/" className="mp-brand mp-wordmark"><img src={logoMark} alt="" width="32" height="32" />9paisa</a>
        <MarketplaceMenu products={products} productUrl={url} currentPath={path} />
        <a className="mp-sign-in" href={authHref} onClick={onAccount}>{accountLabel}</a>
      </div>
    </header>
    <main>
      <Suspense fallback={<div className="mp-loading" aria-busy="true" style={{ minHeight: "70vh" }} />}>
      {home ? <MarketplaceHome products={products} productUrl={url} accountHref={accountHref} signedIn={signedIn} /> :
        selectedCalculator?.type === "deposit" ? <FixedDepositCalculator key={path} postOffice={selectedCalculator.slug === "post-office-fd"} /> :
        selectedCalculator?.slug === "gst" ? <GstCalculator /> :
        selectedCalculator?.slug === "tractor-loan-emi" ? <TractorLoanEmi accountHref={accountHref} /> :
        (selectedCalculator?.slug === "loan-against-property-emi" || selectedCalculator?.slug === "term-loan-emi") ?
          <CompactLoanEmi key={path} termLoan={selectedCalculator.slug === "term-loan-emi"} /> :
        (selectedCalculator && Object.hasOwn(loanEmiProfiles, selectedCalculator.slug)) ?
          <LoanEmiPage key={path} accountHref={accountHref} calculator={selectedCalculator.slug} /> :
        (selectedCalculator?.type === "sip" || selectedCalculator?.type === "daily") ?
          <SipCalculator key={path} daily={selectedCalculator.type === "daily"} /> :
        selectedCalculator?.type === "eligibility" ? <LoanEligibility key={path} accountHref={accountHref} kind={eligibilityKinds[selectedCalculator.slug] ?? "home"} /> :
        PlanningCalculator ? <PlanningCalculator key={path} /> :
        toolPage ? <ToolPage key={path} slug={toolPage.slug} signedIn={signedIn} /> :
        selected?.slug === "tools" ? <ToolsHub signedIn={signedIn} /> :
        creditPage ? <CreditScorePage key={path} slug={creditPage.slug} /> :
        selected?.slug === "credit-score" ? <CreditScoreHub /> :
        healthPage ? <LoanHealthPage key={path} slug={healthPage.slug} /> :
        selected?.slug === "loan-health" ? <LoanHealthHub /> :
        article ? <Article key={path} slug={article.slug} /> :
        selected?.slug === "learn" ? <LearnHub /> :
        selectedCalculator?.type === "prepayment" ? <LoanPrepayment key={path} accountHref={accountHref} personal={selectedCalculator.slug === "personal-loan-prepayment"} /> :
        Object.hasOwn(longLoanPages, path) ? <LongLoanPage key={path} page={longLoanPages[path]} accountHref={accountHref} signedIn={signedIn} /> :
        (selected && !topic && Object.hasOwn(productPages, selected.slug)) ?
          <LoanProductPage key={path} slug={selected.slug} accountHref={accountHref} /> :
        parentLoan || selected?.category === "Loans" ?
          <LoanLanding key={path} accountHref={accountHref} signedIn={signedIn} product={parentLoan ?? selected} topic={topic} /> : <section className="mp-wrap mp-section mp-detail">
        <nav aria-label="Breadcrumb"><a href="/">Home</a>{pageTitle && <span> / {pageTitle}</span>}</nav>
        <H1>{pageTitle ?? "Page not found"}</H1>
        {selectedCalculator?.type === "emi" ? <><p>Estimate the monthly payment and total interest from your loan amount, interest rate and tenure.</p><EmiCalculator /></> :
          selected ? <><p>{selected.details}</p>{selected.slug === "emi-calculator" ? <EmiCalculator /> :
          <a className="mp-button" href={url("emi-calculator")}>Estimate monthly payments</a>}</> : <a className="mp-button" href="/">Browse products</a>}
      </section>}
      {guideCalculator && guideCalculator.slug !== "personal-loan-eligibility" && <CalculatorGuide calculator={guideCalculator} />}
      </Suspense>
    </main>
    <MarketplaceFooter accountHref={authHref} signedIn={signedIn} onAccount={onAccount} />
  </div></LearnContext.Provider></SeoContext.Provider>;
}
