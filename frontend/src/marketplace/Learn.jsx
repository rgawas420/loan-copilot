import { useContext, useEffect, useRef, useState } from "react";
import { articlePath, articles as codeArticles } from "./articles.js";
import "./resources.css";
import "./learn.css";
import { Editable, FaqItems, H1, Intro, LearnContext, sectionId } from "./seoContent.jsx";

// The Learn hub and article pages, laid out like a blog. The server draws the same pages for an article written in
// Admin > Learn articles and patches the hub's filters and cards (app/services/learn_articles.py: _card_html,
// _main_html, hub_page, code_article_page): change the markup there too, then run tests/test_seo_render_parity.py.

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

/** The class that gives a topic its cover colour and symbol (learn.css), e.g. "lr-cat-loans". */
export const topicClass = (category) => `lr-cat-${sectionId(null, category)}`;

const ENTITIES = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": "\"", "&#x27;": "'", "&#39;": "'" };
const plain = (fragment) => fragment.replace(/<[^>]+>/g, "").replace(/&(amp|lt|gt|quot|#x27|#39);/g, (e) => ENTITIES[e]);

/** An admin-written body with an id on every <h2>, and its table of contents [[id, text]]. As learn_articles._with_ids. */
export function withHeadingIds(html) {
  const seen = {};
  const toc = [];
  const out = (html || "").replace(/<h2>(.*?)<\/h2>/gs, (_, inner) => {
    const text = plain(inner);
    const base = sectionId(null, text) || "section";
    seen[base] = (seen[base] || 0) + 1;
    const id = seen[base] > 1 ? `${base}-${seen[base]}` : base;
    toc.push([id, text]);
    return `<h2 id="${id}">${inner}</h2>`;
  });
  return { html: out, toc };
}

function ArticleCard({ slug, title, summary, category, minutes }) {
  return <a className={`lr-card ${topicClass(category)}`} href={articlePath(slug)}>
    <span className="lr-cover" aria-hidden="true" />
    <span className="lr-card-body">
      <small>{category} · {minutes} min read</small>
      <strong>{title}</strong>
      <p>{summary}</p>
      <em>Read guide <span aria-hidden="true">→</span></em>
    </span>
  </a>;
}

export function LearnHub() {
  const articles = useArticles();
  const articleCategories = [...new Set(articles.map((article) => article.category))];
  const [category, setCategory] = useState("All");
  const [query, setQuery] = useState("");
  const words = query.trim().toLowerCase();
  const shown = articles.filter((article) => (category === "All" || article.category === category)
    && (!words || `${article.title} ${article.summary} ${article.category}`.toLowerCase().includes(words)));
  return <section className="mp-wrap lr lr-hub">
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <span>Learn &amp; Resources</span></nav>
    <header className="lr-hero">
      <div className="lr-hero-text">
        <p className="lr-eyebrow">9paisa Learn</p>
        <H1>Learn &amp; Resources</H1>
        <Intro className="lr-lead">Short, practical guides on loans, credit and planning, so you can compare offers and ask lenders the right questions.</Intro>
        <ul className="lr-hero-points">
          <li>Plain-language guides</li>
          <li>Worked examples in rupees</li>
          <li>Free, no sign-in</li>
        </ul>
      </div>
      <div className="lr-hero-art" aria-hidden="true">
        <span className="lr-cover lr-cat-loans" /><span className="lr-cover lr-cat-credit" /><span className="lr-cover lr-cat-planning" />
      </div>
    </header>
    <div className="lr-toolbar">
      <div className="lr-filters" role="group" aria-label="Filter guides by topic">
        {["All", ...articleCategories].map((name) => <button key={name} type="button" aria-pressed={category === name} onClick={() => setCategory(name)}>{name}</button>)}
      </div>
      <input className="lr-search" type="search" aria-label="Search guides" placeholder="Search guides: EMI, CIBIL, fraud…" value={query} onChange={(event) => setQuery(event.target.value)} />
    </div>
    <div className="lr-grid lr-grid-hub" aria-live="polite">{shown.map((article) => <ArticleCard key={article.slug} {...article} />)}</div>
    {shown.length === 0 && <p className="lr-empty">No guides match “{query.trim() || category}”. Try another word or topic.</p>}
    <div className="lr-panels">
      <Editable block="learn-start" label="Where to start" className="lr-panel">
        <h2>Where to start</h2>
        <ul>
          <li>Planning a loan: read <a href="/marketplace/learn/what-lenders-check">what lenders check</a> and <a href="/marketplace/learn/how-emi-is-calculated">how your EMI is calculated</a>, then try the <a href="/marketplace/emi-calculator">EMI Calculator</a> with your own figures.</li>
          <li>Buying a home: keep the <a href="/marketplace/learn/home-loan-documents">home loan documents</a> ready and decide between a <a href="/marketplace/learn/fixed-vs-floating-interest-rate">fixed or floating rate</a> before you compare offers.</li>
          <li>Fixing your credit: start with <a href="/marketplace/learn/reading-your-credit-report">reading your credit report</a>, then see the <a href="/marketplace/credit-score">Credit Score</a> section for free reports and disputes.</li>
          <li>Extra money to spare: weigh whether to <a href="/marketplace/learn/prepay-or-invest">prepay your loan or invest</a>.</li>
        </ul>
      </Editable>
      <Editable block="learn-about" label="About these guides" className="lr-panel">
        <h2>About these guides</h2>
        <p>Each guide explains one topic in plain language, with worked examples where numbers help. They describe how loans and credit usually work in India; every lender sets its own rates, fees and rules, so check the key fact statement and current terms before you sign.</p>
        <p>The guides do not recommend a lender or product. To compare options for your own situation, use the calculators, or ask Loan Copilot after you sign in.</p>
      </Editable>
    </div>
    <section className="lr-cta">
      <div>
        <h2>Ready to run your own numbers?</h2>
        <p>Use the free calculators, or see how lenders read your credit report.</p>
      </div>
      <div className="lr-cta-actions">
        <a className="mp-button" href="/marketplace/emi-calculator">EMI Calculator</a>
        <a className="lr-cta-ghost" href="/marketplace/credit-score">Credit Score guides</a>
      </div>
    </section>
  </section>;
}

/** A thin bar under the top of the window that fills as the article is read. */
function ReadingProgress() {
  const bar = useRef(null);
  useEffect(() => {
    const update = () => {
      const page = document.documentElement;
      const max = page.scrollHeight - page.clientHeight;
      bar.current?.style.setProperty("--lr-read", String(max > 0 ? Math.min(1, Math.max(0, page.scrollTop / max)) : 0));
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => { window.removeEventListener("scroll", update); window.removeEventListener("resize", update); };
  }, []);
  return <div className="lr-progress" aria-hidden="true"><span ref={bar} /></div>;
}

/** The id of the section being read (the last heading above the upper third of the window). */
function useActiveHeading(ids) {
  const [active, setActive] = useState(ids[0]);
  const key = ids.join(" ");
  useEffect(() => {
    const update = () => {
      let current = ids[0];
      for (const id of ids) {
        const heading = document.getElementById(id);
        if (heading && heading.getBoundingClientRect().top < window.innerHeight * 0.3) current = id;
      }
      setActive(current);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return active;
}

function CopyLink() {
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(window.location.href).then(() => {
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }).catch(() => {});
  return <button type="button" className="lr-copy" onClick={copy}>{copied ? "Link copied" : "Copy link"}</button>;
}

export default function Article({ slug }) {
  const learn = useContext(LearnContext);
  const articles = useArticles();
  const written = learn?.article?.slug === slug ? learn.article : null;      // from Admin > Learn articles
  const article = written ?? codeArticles.find((item) => item.slug === slug);
  const body = written ? withHeadingIds(written.html)
    : { html: null, toc: (article?.sections ?? []).map(([heading]) => [sectionId(null, heading), heading]) };
  const active = useActiveHeading(body.toc.map(([id]) => id));
  if (!article) return <LearnHub />;
  const more = articles.filter((item) => item.slug !== slug).sort((a, b) => (b.category === article.category) - (a.category === article.category)).slice(0, 3);
  const byline = written ? [written.author ? `Written by ${written.author}` : "By 9paisa", written.reviewer && `Reviewed by ${written.reviewer}`,
    written.updated && `Updated ${date(written.updated)}`].filter(Boolean).join(" · ") : "By 9paisa";
  return <section className="mp-wrap lr lr-page">
    <ReadingProgress />
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <a href={articlePath()}>Learn &amp; Resources</a> / <span>{article.title}</span></nav>
    <header className={`lr-head ${topicClass(article.category)}`}>
      <div className="lr-head-text">
        <p className="lr-kicker"><span className="lr-pill">{article.category}</span><span>{article.minutes} min read</span></p>
        <H1>{article.title}</H1>
        <Intro className="lr-lead">{article.summary}</Intro>
        <p className="rs-byline lr-byline"><span className="lr-avatar" aria-hidden="true" />{byline}</p>
      </div>
      <span className="lr-cover lr-cover-lg" aria-hidden="true" />
    </header>
    <div className="lr-layout">
      <aside className="lr-aside">
        <nav className="lr-toc" aria-label="On this page">
          <p className="lr-aside-title">On this page</p>
          <ol>{body.toc.map(([id, text]) => <li key={id}><a href={`#${id}`} className={active === id ? "is-active" : undefined}>{text}</a></li>)}</ol>
        </nav>
        <div className="lr-aside-card">
          <p className="lr-aside-title">Plan with real numbers</p>
          <p>Try your own amount, rate and tenure before you talk to a lender.</p>
          <a className="mp-button" href="/marketplace/emi-calculator">Open EMI Calculator</a>
        </div>
        <CopyLink />
      </aside>
      <div className="lr-main">
        <article className="rs-article lr-body">
          {written ? <>
            {/* made by the server from the admin's text, every character escaped (app/services/seo_blocks.py) */}
            <div className="rs-article-body" dangerouslySetInnerHTML={{ __html: body.html }} />
            {written.faq?.length > 0 && <section className="lr-faq"><h2>FAQs</h2><FaqItems items={written.faq} /></section>}
          </> : article.sections.map(([heading, paragraphs]) => <section key={heading}>
            <h2 id={sectionId(null, heading)}>{heading}</h2>
            {paragraphs.map((text) => <p key={text}>{text}</p>)}
          </section>)}
          <p className="rs-disclaimer lr-disclaimer">{DISCLAIMER}</p>
        </article>
        {article.related?.length > 0 && <section className="lr-tools"><h2>Tools for this topic</h2>
          <div className="lr-tool-grid">{article.related.map(([name, href]) => <a key={href} className="lr-tool" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
        </section>}
      </div>
    </div>
    <section className="lr-more"><h2>More guides</h2><div className="lr-grid">{more.map((item) => <ArticleCard key={item.slug} {...item} />)}</div></section>
  </section>;
}
