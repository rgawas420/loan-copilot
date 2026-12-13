import AccountBand from "./AccountBand.jsx";
import EmiCalculator from "./EmiCalculator.jsx";
import { BottomBar, Cards, Closing, EmiExamples, FeaturesWithHelps, Glance, GoldCheck, Hero, JumpNav, Offers, PointCards, Promise,
  QuickCheck, Table, Terms, Timeline, WhatIs, defaultHelps } from "./LongLoanParts.jsx";
import copilotArt from "./loan-copilot-feature.webp";
import personalArt from "./personal-loan-hero.webp";
import { Editable, sectionId } from "./seoContent.jsx";

// Every long-form loan page (Home, Business, Personal, Loan Against Property, Car, Two Wheeler, Gold, Education,
// Loan Against Car, Micro): one layout, the Home Loan page's design. Each loan is a content file listed in
// longLoanPages.js; this component only renders it. Content shape (see homeLoanPage.js for a full example):
//   name, crumbs, hero, heroButton, quickCheck, jump, body: [{ kind: what|glance|promise|offers|features|section, ... }],
//   faq, guides, next, bottom.
// A "section" has an id (optional), title, intro and blocks: terms, table, cards, pointCards, steps, timeline, list,
// highlight, schemeCards, emi, link, note, subtitle.

const arts = { copilot: copilotArt, personal: personalArt };
// Sections an admin can rewrite in Admin > SEO: words only. Cards, timelines and calculators stay in code.
const TEXT_BLOCKS = new Set(["subtitle", "terms", "table", "steps", "list", "link", "note"]);

function Block({ block }) {
  switch (block.kind) {
    case "subtitle": return <h3>{block.text}</h3>;
    case "terms": return <Terms items={block.items} />;
    case "table": return <Table caption={block.caption ?? block.head[0]} head={block.head} rows={block.rows} />;
    case "cards": return <Cards items={block.items} />;
    case "pointCards": return <PointCards items={block.items} />;
    case "steps": return <ol>{block.items.map((step) => <li key={step}>{step}</li>)}</ol>;
    case "timeline": return <Timeline steps={block.steps} />;
    case "list": return <ul>{block.items.map((item) => <li key={item}>{item}</li>)}</ul>;
    case "link": return <p><a href={block.href}>{block.label} <span aria-hidden="true">→</span></a></p>;
    case "note": return <p className="blp-note">{block.text}</p>;
    case "highlight": return <div className="blp-schemes blp-schemes-single"><article>
      <h3>{block.title}</h3>{block.copy && <p>{block.copy}</p>}
      <ul>{block.list.map((item) => <li key={item}>{item}</li>)}</ul>
      {block.note && <p className="blp-note">{block.note}</p>}
    </article></div>;
    case "schemeCards": return <div className="blp-schemes">
      {block.items.map(({ title, copy, list }) => <article key={title}>
        <h3>{title}</h3><p>{copy}</p><ul>{list.map((item) => <li key={item}>{item}</li>)}</ul>
      </article>)}
    </div>;
    case "emi": return <>
      <EmiCalculator presets={block.presets} start={block.start} />
      {block.example && <><h3>EMI examples at {block.example.rate}% a year</h3><EmiExamples {...block.example} /></>}
      <p className="blp-note">{block.note ?? "Illustration only, excluding fees and taxes."}</p>
    </>;
    default: throw new Error(`Unknown long loan page block: ${block.kind}`);
  }
}

function Part({ part, accountHref }) {
  switch (part.kind) {
    case "what": return <WhatIs title={part.title} paragraphs={part.paragraphs} art={arts[part.art ?? "copilot"]} />;
    case "glance": return <Glance title={part.title} intro={part.intro} items={part.items} />;
    case "promise": return <Promise {...part} />;
    case "offers": return <Offers title={part.title} intro={part.intro} offers={part.list} />;
    case "features": return <FeaturesWithHelps title={part.title} intro={part.intro} features={part.items}
      helps={part.helps ?? defaultHelps} accountHref={accountHref} />;
    case "section": {
      const className = `pl-section${part.className ? ` ${part.className}` : ""}`;
      const body = <>
        <h2>{part.title}</h2>
        {part.intro && <p>{part.intro}</p>}
        {part.blocks.map((block, index) => <Block key={index} block={block} />)}
      </>;
      return part.blocks.every((block) => TEXT_BLOCKS.has(block.kind))
        ? <Editable block={sectionId(part.id, part.title)} label={part.title} id={part.id} className={className}>{body}</Editable>
        : <section id={part.id} className={className}>{body}</section>;
    }
    default: throw new Error(`Unknown long loan page part: ${part.kind}`);
  }
}

export default function LongLoanPage({ page, accountHref, signedIn }) {
  const [buttonLabel, buttonHref] = page.heroButton ?? ["Check your eligibility", "#blp-quick"];
  return <div className="pl blp">
    <Hero hero={page.hero} buttonLabel={buttonLabel} buttonHref={buttonHref}>
      {page.quickCheck.kind === "gold" ? <GoldCheck accountHref={accountHref} config={page.quickCheck} />
        : <QuickCheck accountHref={accountHref} config={page.quickCheck} />}
    </Hero>
    <JumpNav links={page.jump} />
    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a>
        {page.crumbs.map(([label, href]) => <span key={label}> / {href ? <a href={href}>{label}</a> : label}</span>)}
      </nav>
      <AccountBand signedIn={signedIn} loan={page.name} />
      {page.body.map((part, index) => <Part key={part.id ?? `${part.kind}-${index}`} part={part} accountHref={accountHref} />)}
      <Closing name={page.name} accountHref={accountHref} faq={page.faq} guides={page.guides} next={page.next} />
    </div>
    <BottomBar text={page.bottom} />
  </div>;
}
