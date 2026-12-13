import { useContext, useState } from "react";
import { articlePath, articles as codeArticles } from "./articles.js";
import "./planningCalculators.css";
import "./resources.css";
import { Editable, FaqItems, H1, Intro, LearnContext } from "./seoContent.jsx";

// Articles from Admin > Learn articles (embedded by the server) come first; one with a code article's slug replaces it.
function useArticles() {
  const learn = useContext(LearnContext);
  const written = learn?.articles ?? [];
  const slugs = new Set(written.map(({ slug }) => slug));
  const replaced = codeArticles.map((article) => (slugs.has(article.slug) ? { ...article, ...written.find(({ slug }) => slug === article.slug) } : article));
  const codeSlugs = new Set(codeArticles.map(({ slug }) => slug));
  return [...written.filter(({ slug }) => !codeSlugs.has(slug)), ...replaced];
}

const DISCLAIMER = "General information only, not financial advice. Check the current terms with your lender before you decide.";
// "5 Sep 2026" in UTC, exactly as the server writes it into the page (learn_articles.byline): browsers' own month
// names differ ("Sept"), so the parts are put together here.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const date = (ts) => {
  const d = ts ? new Date(ts) : null;
  return d && !Number.isNaN(d.getTime()) ? `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}` : "";
};

function ArticleCard({ slug, title, summary, category, minutes }) {
  return <a className="bp-card rs-article-card" href={articlePath(slug)}>
    <small>{category} · {minutes} min read</small>
    <strong>{title}</strong>
    <p>{summary}</p>
    <em>Read <span aria-hidden="true">→</span></em>
  </a>;
}

export function LearnHub() {
  const articles = useArticles();
  const articleCategories = [...new Set(articles.map((article) => article.category))];
  const [category, setCategory] = useState("All");
  const shown = category === "All" ? articles : articles.filter((article) => article.category === category);
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <span>Learn &amp; Resources</span></nav>
    <H1>Learn &amp; Resources</H1>
    <Intro className="bp-lead">Short, practical guides on loans, credit and planning, so you can compare offers and ask lenders the right questions.</Intro>
    <div className="rs-filters" role="group" aria-label="Filter guides by topic">
      {["All", ...articleCategories].map((name) => <button key={name} type="button" aria-pressed={category === name} onClick={() => setCategory(name)}>{name}</button>)}
    </div>
    <div className="bp-grid" aria-live="polite">{shown.map((article) => <ArticleCard key={article.slug} {...article} />)}</div>
    <div className="bp-sections">
      <Editable block="learn-start" label="Where to start">
        <h2>Where to start</h2>
        <ul>
          <li>Planning a loan: read <a href="/marketplace/learn/what-lenders-check">what lenders check</a> and <a href="/marketplace/learn/how-emi-is-calculated">how your EMI is calculated</a>, then try the <a href="/marketplace/emi-calculator">EMI Calculator</a> with your own figures.</li>
          <li>Buying a home: keep the <a href="/marketplace/learn/home-loan-documents">home loan documents</a> ready and decide between a <a href="/marketplace/learn/fixed-vs-floating-interest-rate">fixed or floating rate</a> before you compare offers.</li>
          <li>Fixing your credit: start with <a href="/marketplace/learn/reading-your-credit-report">reading your credit report</a>, then see the <a href="/marketplace/credit-score">Credit Score</a> section for free reports and disputes.</li>
          <li>Extra money to spare: weigh whether to <a href="/marketplace/learn/prepay-or-invest">prepay your loan or invest</a>.</li>
        </ul>
      </Editable>
      <Editable block="learn-about" label="About these guides">
        <h2>About these guides</h2>
        <p>Each guide explains one topic in plain language, with worked examples where numbers help. They describe how loans and credit usually work in India; every lender sets its own rates, fees and rules, so check the key fact statement and current terms before you sign.</p>
        <p>The guides do not recommend a lender or product. To compare options for your own situation, use the calculators, or ask Loan Copilot after you sign in.</p>
      </Editable>
    </div>
  </section>;
}

export default function Article({ slug }) {
  const learn = useContext(LearnContext);
  const articles = useArticles();
  const written = learn?.article?.slug === slug ? learn.article : null;      // from Admin > Learn articles
  const article = written ?? codeArticles.find((item) => item.slug === slug);
  if (!article) return <LearnHub />;
  const more = articles.filter((item) => item.slug !== slug).sort((a, b) => (b.category === article.category) - (a.category === article.category)).slice(0, 3);
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={articlePath()}>Learn &amp; Resources</a> / <span>{article.title}</span></nav>
    <article className="rs-article">
      <small>{article.category} · {article.minutes} min read</small>
      <H1>{article.title}</H1>
      <Intro className="bp-lead">{article.summary}</Intro>
      {written ? <>
        <p className="rs-byline">{[written.author ? `Written by ${written.author}` : "By 9paisa",
          written.reviewer && `Reviewed by ${written.reviewer}`, written.updated && `Updated ${date(written.updated)}`].filter(Boolean).join(" · ")}</p>
        {/* made by the server from the admin's text, every character escaped (app/services/seo_blocks.py) */}
        <div className="rs-article-body" dangerouslySetInnerHTML={{ __html: written.html }} />
        {written.faq?.length > 0 && <section><h2>FAQs</h2><FaqItems items={written.faq} /></section>}
      </> : article.sections.map(([heading, paragraphs]) => <section key={heading}>
        <h2>{heading}</h2>
        {paragraphs.map((text) => <p key={text}>{text}</p>)}
      </section>)}
      <p className="rs-disclaimer">{DISCLAIMER}</p>
    </article>
    {article.related?.length > 0 && <section className="bp-related"><h2>Tools for this topic</h2>
      <div className="bp-grid">{article.related.map(([name, href]) => <a key={href} className="bp-card" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
    </section>}
    <section className="bp-related"><h2>More guides</h2>
      <div className="bp-grid">{more.map((item) => <ArticleCard key={item.slug} {...item} />)}</div>
    </section>
  </section>;
}
