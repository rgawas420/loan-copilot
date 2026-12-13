import { useState } from "react";
import { articleCategories, articlePath, articles } from "./articles.js";
import "./planningCalculators.css";
import "./resources.css";
import { H1, Intro } from "./seoContent.jsx";

function ArticleCard({ slug, title, summary, category, minutes }) {
  return <a className="bp-card rs-article-card" href={articlePath(slug)}>
    <small>{category} · {minutes} min read</small>
    <strong>{title}</strong>
    <p>{summary}</p>
    <em>Read <span aria-hidden="true">→</span></em>
  </a>;
}

export function LearnHub() {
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
  </section>;
}

export default function Article({ slug }) {
  const article = articles.find((item) => item.slug === slug);
  if (!article) return <LearnHub />;
  const more = articles.filter((item) => item.slug !== slug).sort((a, b) => (b.category === article.category) - (a.category === article.category)).slice(0, 3);
  return <section className="mp-wrap bp">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={articlePath()}>Learn &amp; Resources</a> / <span>{article.title}</span></nav>
    <article className="rs-article">
      <small>{article.category} · {article.minutes} min read</small>
      <H1>{article.title}</H1>
      <Intro className="bp-lead">{article.summary}</Intro>
      {article.sections.map(([heading, paragraphs]) => <section key={heading}>
        <h2>{heading}</h2>
        {paragraphs.map((text) => <p key={text}>{text}</p>)}
      </section>)}
      <p className="rs-disclaimer">General information only, not financial advice. Check the current terms with your lender before you decide.</p>
    </article>
    <section className="bp-related"><h2>Tools for this topic</h2>
      <div className="bp-grid">{article.related.map(([name, href]) => <a key={href} className="bp-card" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
    </section>
    <section className="bp-related"><h2>More guides</h2>
      <div className="bp-grid">{more.map((item) => <ArticleCard key={item.slug} {...item} />)}</div>
    </section>
  </section>;
}
