import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { bureaus, creditGroups, creditPages, creditPath, scoreBands } from "./creditScorePages.js";
import { articlePath, articles } from "./articles.js";
import { CoverCard, GuideAside, Notice, ReadingProgress, glyph } from "./blogParts.jsx";
import "./loanEligibility.css";
import "./planningCalculators.css";
import "./resources.css";
import { FaqItems, H1, Intro, sectionId } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);

// Each group of pages: a line under its heading on the hub, and the symbol on its covers.
const GROUPS = {
  "Free credit reports": ["Every bureau gives you one free full report a year on its own website.", "↓"],
  "Check your score": ["Use your PAN safely when you check your own score.", "◎"],
  "Improve your score": ["The habits that raise a score over months, not days.", "↑"],
  "Score by product": ["What lenders look for before a personal loan or a credit card.", "★"],
  "Understand your report": ["Read every section and get wrong entries corrected.", "≡"],
};

function CreditNotice() {
  return <Notice title="9paisa does not check your credit score.">We do not pull bureau reports or ask for your PAN. Get your free report directly from a credit bureau's official website.</Notice>;
}

function ScoreBands() {
  return <section className="lr-block" aria-labelledby="rs-bands">
    <h2 id="rs-bands">What the score ranges usually mean</h2>
    <p>Bureau scores in India run from 300 to 900. These bands are a general guide; each lender sets its own cut-offs.</p>
    <div className="rs-bands">
      {scoreBands.map(({ range, label, note }, index) => <div key={range} className={`rs-band rs-band-${index}`}>
        <strong>{range}</strong><span>{label}</span><p>{note}</p>
      </div>)}
    </div>
  </section>;
}

function UtilisationTool() {
  const [limit, setLimit] = useState(200000);
  const [balance, setBalance] = useState(70000);
  const used = limit ? Math.min(100, balance / limit * 100) : 0;
  const target = limit * 0.3;
  const level = used <= 30 ? "Comfortable" : used <= 50 ? "Getting high" : "High";
  return <section className="lr-block" aria-labelledby="rs-util">
    <h2 id="rs-util">Credit utilisation check</h2>
    <p>Utilisation is the share of your total card limit that you are using. Lenders read a high share as a sign of stretched finances.</p>
    <div className="hle-panel">
      <div className="hle-controls">
        <CalculatorSlider label="Total limit on all cards" value={limit} min={10000} max={2000000} step={10000} format={money} onChange={(value) => {
          setLimit(value);
          setBalance((current) => Math.min(current, value));
        }} />
        <CalculatorSlider label="Current balance on all cards" value={balance} min={0} max={limit} step={1000} format={money} onChange={setBalance} />
      </div>
      <div className="hle-summary">
        <div className="hle-result">
          <div className="hle-chart" style={{ "--hle-covered": `${used}%` }} aria-hidden="true" />
          <div>
            <h2>Your utilisation</h2>
            <output aria-live="polite">{used.toFixed(0)}%</output>
            <p>{level}</p>
          </div>
        </div>
        <dl className="hle-breakdown">
          <div><dt>Balance at about 30% of the limit</dt><dd>{money(target)}</dd></div>
          <div><dt>Pay down to reach that</dt><dd>{money(Math.max(0, balance - target))}</dd></div>
        </dl>
        <p className="hle-assumptions"><strong>A guide, not a rule.</strong> Around 30% is a common rule of thumb. Bureaus do not publish exact thresholds, and paying in full each month matters more.</p>
      </div>
    </div>
  </section>;
}

function BureauLinks() {
  return <section className="lr-block" aria-labelledby="rs-bureaus">
    <h2 id="rs-bureaus">Official credit bureau websites</h2>
    <ul className="rs-bureaus">
      {bureaus.map(([name, href]) => <li key={name}><a href={href} target="_blank" rel="noopener noreferrer">{name}<span aria-hidden="true"> ↗</span></a></li>)}
    </ul>
  </section>;
}

function PageCard({ slug, name, summary, group }) {
  return <CoverCard href={creditPath(slug)} topic="lr-cat-credit" symbol={GROUPS[group]?.[1]} meta={group} title={name} summary={summary} action="Read more" />;
}

export function CreditScoreHub() {
  return <section className="mp-wrap lr lr-hub">
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <span>Credit Score</span></nav>
    <header className="lr-hero">
      <div className="lr-hero-text">
        <p className="lr-eyebrow">9paisa Credit</p>
        <H1>Credit Score</H1>
        <Intro className="lr-lead">Your credit score is a three-digit summary of your credit report. Lenders use it with your income to decide whether to lend and at what rate. Learn how it works, how to get your free reports and how to improve it.</Intro>
        <ul className="lr-hero-points">
          <li>Free reports from the bureaus</li>
          <li>We never ask for your PAN</li>
          <li>Score ranges explained</li>
        </ul>
      </div>
      <div className="lr-hero-art lr-gauge-art" aria-hidden="true"><span className="lr-gauge" /><span className="lr-needle" /></div>
    </header>
    <CreditNotice />
    <ScoreBands />
    {creditGroups.map((group) => <section key={group} className="lr-group">
      <div className="lr-group-head"><h2>{group}</h2>{GROUPS[group] && <p>{GROUPS[group][0]}</p>}</div>
      <div className="lr-grid lr-grid-compact">{creditPages.filter((page) => page.group === group).map((page) => <PageCard key={page.slug} {...page} />)}</div>
    </section>)}
    <BureauLinks />
    <section className="lr-group">
      <div className="lr-group-head"><h2>Related reading</h2><p>Guides from Learn &amp; Resources on credit and staying safe.</p></div>
      <div className="lr-grid">{articles.filter(({ category }) => category === "Credit" || category === "Safety").map(({ slug, title, summary, category, minutes }) =>
        <CoverCard key={slug} href={articlePath(slug)} topic={`lr-cat-${sectionId(null, category)}`} meta={`${category} · ${minutes} min read`} title={title} summary={summary} action="Read" />)}</div>
    </section>
    <section className="lr-cta">
      <div>
        <h2>Get your free credit report</h2>
        <p>Every bureau gives you one free full report a year. Start with TransUnion CIBIL, the one most lenders check.</p>
      </div>
      <div className="lr-cta-actions">
        <a className="mp-button" href={creditPath("free-cibil-score")}>Free CIBIL Score</a>
        <a className="lr-cta-ghost" href={creditPath("how-to-increase-cibil-score")}>How to improve it</a>
      </div>
    </section>
  </section>;
}

const TOOLS = { utilisation: ["rs-util", "Credit utilisation check"], bands: ["rs-bands", "What the score ranges usually mean"] };

export default function CreditScorePage({ slug }) {
  const page = creditPages.find((item) => item.slug === slug);
  if (!page) return <CreditScoreHub />;
  const others = creditPages.filter((item) => item.slug !== slug && item.group === page.group);
  const more = [...others, ...creditPages.filter((item) => item.slug !== slug && item.group !== page.group)].slice(0, 3);
  const toc = [...page.sections.map(([heading]) => [sectionId(null, heading), heading]), TOOLS[page.tool],
    page.bureau && ["rs-bureaus", "Official credit bureau websites"], ["faqs", "FAQs"]].filter(Boolean);
  return <section className="mp-wrap lr lr-page">
    <ReadingProgress />
    <nav className="lr-crumbs" aria-label="Breadcrumb"><a href="/">Home</a> / <a href={creditPath()}>Credit Score</a> / <span>{page.name}</span></nav>
    <header className="lr-head lr-cat-credit" style={glyph(GROUPS[page.group]?.[1])}>
      <div className="lr-head-text">
        <p className="lr-kicker"><span className="lr-pill">{page.group}</span><span>Credit Score guide</span></p>
        <H1>{page.name}</H1>
        <Intro className="lr-lead">{page.intro}</Intro>
      </div>
      <span className="lr-cover lr-cover-lg" aria-hidden="true" />
    </header>
    <CreditNotice />
    <div className="lr-layout">
      <GuideAside toc={toc} card={{ title: "Read your report", text: "Know what each section and status word means before you apply.",
        href: articlePath("reading-your-credit-report"), action: "Reading your report" }} />
      <div className="lr-main">
        <article className="lr-body">
          {page.sections.map(([heading, items]) => <section key={heading}>
            <h2 id={sectionId(null, heading)}>{heading}</h2>
            <ul className="lr-checks">{items.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>)}
          {page.tool === "utilisation" && <UtilisationTool />}
          {page.tool === "bands" && <ScoreBands />}
          {page.bureau && <BureauLinks />}
          <section className="lr-faq"><h2 id="faqs">FAQs</h2><FaqItems items={page.faq} /></section>
        </article>
        {page.related?.length > 0 && <section className="lr-tools"><h2>Tools for this topic</h2>
          <div className="lr-tool-grid">{page.related.map(([name, href]) => <a key={href} className="lr-tool" href={href}><strong>{name}</strong><em>Open <span aria-hidden="true">→</span></em></a>)}</div>
        </section>}
      </div>
    </div>
    <section className="lr-more"><h2>Related pages</h2><div className="lr-grid">{more.map((item) => <PageCard key={item.slug} {...item} />)}</div></section>
  </section>;
}
