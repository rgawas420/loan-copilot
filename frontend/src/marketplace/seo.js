// Search metadata for every public Marketplace route, built from the same data the pages render.
// Used in the browser (Marketplace.jsx sets <title>, description, canonical, Open Graph and JSON-LD) and at build
// time (scripts/seo-build.mjs writes dist/seo-pages.json; the server puts each page's title and description into
// the HTML it sends, and builds sitemap.xml from the list). Plain JS only: no JSX, CSS or images, so Node can load it.
import { products, productUrl } from "./marketplaceProducts.js";
import { productPages } from "./productPages.js";
import { longLoanPages } from "./longLoanPages.js";
import { personalEligibility } from "./personalEligibilityContent.js";
import { calculatorGroups, calculatorPath } from "./calculators.js";
import { guideFor } from "./calculatorGuideContent.js";
import { loanTopics } from "./loanNavigation.js";
import { topicContent } from "./topicContent.js";
import { billPayments, billPath } from "./billPayments.js";
import { creditPages, creditPath } from "./creditScorePages.js";
import { articles, articlePath } from "./articles.js";
import { homeFaq } from "./homeContent.js";

export const SITE_NAME = "9paisa";

const home = ["Home", "/"];
const short = (text, max = 158) => {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max - 1);
  return `${cut.slice(0, cut.lastIndexOf(" ")).replace(/[,;:]$/, "")}…`;
};

const calculatorCopy = {
  emi: (name) => `Estimate the monthly EMI, total interest and total repayment for a ${name.replace(" EMI Calculator", "").toLowerCase()} from the amount, rate and tenure.`,
  eligibility: (name) => `Estimate how much ${name.replace(" Eligibility Calculator", "")} you could get from your income, existing EMIs, rate and tenure.`,
  prepayment: (name) => `See how a part-prepayment changes your ${name.replace(" Prepayment Calculator", "").toLowerCase()} EMI, tenure and the interest you save.`,
  deposit: (name) => `Estimate the maturity value and interest on a ${name.replace(" Calculator", "")} with quarterly compounding or regular interest payouts.`,
  gst: () => "Add GST to a price or take it out of a GST-inclusive amount, and see the tax and pre-tax amounts.",
  sip: () => "Project a monthly, yearly or one-time investment, add a yearly step-up, or work out the SIP needed for a goal.",
  daily: () => "Project the value of a small daily investment at an expected annual return over the years you choose.",
  "mutual-fund": () => "Project a mutual fund SIP or lump sum and see how much the expense ratio takes out of the final value.",
  recurring: () => "Estimate the maturity value and interest on a recurring deposit from the monthly amount, rate and tenure.",
  nps: () => "Estimate your NPS corpus at 60, the lump sum you could withdraw and the monthly pension from the annuity.",
  rewards: () => "Work out what your credit card reward points are worth in a year, by spend category, after the annual fee.",
};

function build() {
  const pages = new Map();
  const add = (path, title, description, crumbs, faq = []) =>
    pages.set(path, { path, title: path === "/" ? title : `${title} | ${SITE_NAME}`, description: short(description), breadcrumbs: [home, ...crumbs], faq });

  // Long-form loan pages: their own title, description, breadcrumbs and FAQs (longLoanPages.js).
  const addLong = (path) => {
    const page = longLoanPages[path];
    add(path, page.seoTitle, page.hero.copy, page.crumbs.map(([label, href]) => [label, href ?? path]), page.faq);
  };

  add("/", `${SITE_NAME}: compare loans, check eligibility and plan EMIs`,
    "Explore personal, business and home loans, estimate EMIs and eligibility with free calculators, and understand your credit score.", [], homeFaq);

  for (const product of products) {
    const page = productPages[product.slug];
    const path = productUrl(product.slug);
    if (longLoanPages[path]) addLong(path);
    else if (page) add(path, `${product.name}: rates, eligibility and EMI`, page.hero.copy, [[product.name, path]], page.faq);
    else if (product.slug === "credit-score") add(path, "Credit Score: free reports, ranges and how to improve", "How credit scores work in India, what the 300 to 900 ranges mean, how to get your free bureau reports and how to raise your score.", [[product.name, path]]);
    else if (product.slug === "bill-payments") add(path, "Bill Payments: guides for card, loan and utility bills", "Where to pay credit card, loan EMI, electricity, postpaid and broadband bills, and what to check before you pay.", [[product.name, path]]);
    else if (product.slug === "learn") add(path, "Learn & Resources: guides on loans and credit", "Short, practical guides on EMIs, interest rates, credit reports, prepayment, home loan documents and avoiding loan fraud.", [[product.name, path]]);
    else add(path, product.name, `${product.description} ${product.details}`, [[product.name, path]],
      product.slug === "emi-calculator" ? guideFor({ slug: product.slug, name: product.name, type: "emi" }).faq : []);
  }

  for (const { title, tools } of calculatorGroups) {
    for (const { slug, name, type } of tools) {
      const path = calculatorPath(slug);
      if (slug === "personal-loan-eligibility") {       // the long guide under this calculator has its own FAQs
        add(path, "Personal Loan Eligibility Calculator: Check Eligibility Online", calculatorCopy[type](name),
          [[title, null], [name, path]], personalEligibility.faq);
        continue;
      }
      add(path, name, calculatorCopy[type](name), [[title, null], [name, path]], guideFor({ slug, name, type })?.faq ?? []);    // no calculators index page
    }
  }

  const labelUses = loanTopics.reduce((counts, { label }) => counts.set(label, (counts.get(label) ?? 0) + 1), new Map());
  for (const topic of loanTopics) {
    const parent = products.find(({ slug }) => slug === topic.category);
    const slug = topic.href.split("/").pop();
    const title = labelUses.get(topic.label) > 1 ? `${topic.label} (${parent.name})` : topic.label;   // same name in two loan families
    if (longLoanPages[topic.href]) { addLong(topic.href); continue; }
    add(topic.href, title,`${topic.label}: ${topic.description}`, [[parent.name, productUrl(parent.slug)], [topic.label, topic.href]], topicContent[slug]?.faq ?? []);
  }

  for (const bill of billPayments) {
    add(billPath(bill.slug), `${bill.name} Payment Guide`, `${bill.summary} ${bill.intro}`, [["Bill Payments", billPath()], [bill.name, billPath(bill.slug)]], bill.faq);
  }
  for (const page of creditPages) {
    add(creditPath(page.slug), page.name, `${page.summary} ${page.intro}`, [["Credit Score", creditPath()], [page.name, creditPath(page.slug)]], page.faq);
  }
  for (const article of articles) {
    add(articlePath(article.slug), article.title, article.summary + " " + article.sections[0][1][0], [["Learn & Resources", articlePath()], [article.title, articlePath(article.slug)]]);
  }
  return pages;
}

let cache;
const all = () => (cache ??= build());

/** Every public Marketplace route with its metadata, in sitemap order. */
export const marketplacePages = () => [...all().values()];

/** The metadata for one path, or null for a path that is not a Marketplace page. */
export const pageMeta = (path) => all().get(path) ?? null;

/** A page's metadata with the Admin > SEO edits applied (SEO_ADMIN_PROMPT.md stage 1). The server applies the same
 * rules in app/services/seo_admin.py; keep the two in step. */
export function withOverrides(meta, overrides) {
  if (!overrides) return meta;
  const faq = overrides.faq?.length ? (overrides.faq_mode === "replace" ? overrides.faq : [...meta.faq, ...overrides.faq]) : meta.faq;
  return { ...meta, title: overrides.title || meta.title, description: overrides.description || meta.description, faq,
    noindex: !!overrides.noindex, og_image: overrides.og_image || "" };
}

/** JSON-LD for a page: breadcrumbs everywhere but the home page, FAQPage where the page shows FAQs. */
export function structuredData(meta, origin) {
  const items = [];
  if (meta.path !== "/") items.push({
    "@context": "https://schema.org", "@type": "BreadcrumbList",
    itemListElement: meta.breadcrumbs.map(([name, path], index) => ({
      "@type": "ListItem", position: index + 1, name, ...(path ? { item: origin + path } : {}),
    })),
  });
  else items.push({ "@context": "https://schema.org", "@type": "WebSite", name: SITE_NAME, url: origin + "/" });
  if (meta.faq.length) items.push({
    "@context": "https://schema.org", "@type": "FAQPage",
    mainEntity: meta.faq.map(([question, answer]) => ({ "@type": "Question", name: question, acceptedAnswer: { "@type": "Answer", text: answer } })),
  });
  return items;
}
