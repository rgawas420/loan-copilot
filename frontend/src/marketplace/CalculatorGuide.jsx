import { articlePath, articles } from "./articles.js";
import { guideFor, inSentence, withArticle } from "./calculatorGuideContent.js";
import { Table, Terms } from "./LongLoanParts.jsx";
import "./personalEligibilityGuide.css";
import { Editable, FaqItems, sectionId } from "./seoContent.jsx";

// The long guide under every calculator, laid out like the Personal Loan Eligibility page: a main column and a
// sticky sidebar. Words and computed tables come from calculatorGuideContent.js.

export default function CalculatorGuide({ calculator }) {
  const g = guideFor(calculator);
  if (!g) return null;
  const { name } = g;
  const reading = (g.articles ?? []).map((slug) => articles.find((article) => article.slug === slug)).filter(Boolean);

  return <div className="mp-wrap">
    <div className="pl peg">
      <div className="peg-layout">
        <article className="peg-main" aria-label={`${name} guide`}>
          <Editable block="what-is" label="What is it?" className="pl-section">
            <h2>What is {withArticle(name)}?</h2>
            <p>{g.definition}</p>
            <p>Features of the 9paisa {inSentence(name)}:</p>
            <ul>{g.features.map((item) => <li key={item}>{item}</li>)}</ul>
          </Editable>

          <Editable block="what-it-shows" label="What it shows" className="pl-section">
            <h2>What Does the {name} Show?</h2>
            <p>{g.result}</p>
            <ul>{g.results.map((item) => <li key={item}>{item}</li>)}</ul>
          </Editable>

          <Editable block="how-to-use" label="How to use it" className="pl-section">
            <h2>How to Use the {name}</h2>
            <ol>{g.steps.map((step) => <li key={step}>{step}</li>)}</ol>
          </Editable>

          <Editable block="how-it-works" label="How it works" className="pl-section">
            <h2>How the {name} Works</h2>
            <p>{g.method}</p>
            <p className="blp-note"><strong>Example:</strong> {g.example}</p>
          </Editable>

          {g.table && <section className="pl-section">
            <h2>{g.table.title}</h2>
            <p>{g.table.intro}</p>
            <Table caption={g.table.title} head={g.table.head} rows={g.table.rows} />
            {g.table.note && <p className="blp-note">{g.table.note}</p>}
          </section>}

          {(g.extras ?? []).map((extra) => <section className="pl-section" key={extra.title}>
            <h2>{extra.title}</h2>
            {extra.intro && <p>{extra.intro}</p>}
            <Table caption={extra.title} head={extra.head} rows={extra.rows} />
          </section>)}

          <Editable block="factors" label="Factors that affect the result" className="pl-section">
            <h2>Factors That Affect the Result</h2>
            <Terms items={g.factors} />
          </Editable>

          {[g.tips, g.tips2].filter(Boolean).map((tips) => <Editable block={sectionId(null, tips.title)} label={tips.title} className="pl-section" key={tips.title}>
            <h2>{tips.title}</h2>
            <Terms items={tips.items} />
          </Editable>)}

          <Editable block="what-to-check" label="What to check when comparing results" className="pl-section">
            <h2>What to Check When Comparing Results</h2>
            <p>{g.limits}</p>
          </Editable>

          <section className="pl-faq pl-section">
            <h2>FAQs</h2>
            <FaqItems items={g.faq} />
          </section>

          {reading.length > 0 && <section className="pl-section">
            <h2>Related Guides</h2>
            <div className="pl-guides">{reading.map((article) => <a key={article.slug} href={articlePath(article.slug)}>
              <span aria-hidden="true">✎</span><h3>{article.title}</h3><p>{article.summary}</p>
            </a>)}</div>
          </section>}
        </article>

        <aside className="peg-side" aria-label="More from 9paisa">
          <section className="peg-card">
            <h2>Why plan with 9paisa?</h2>
            <ul className="peg-helps">{g.helps.map(([icon, title, text]) => <li key={title}><span aria-hidden="true">{icon}</span><div><strong>{title}</strong><p>{text}</p></div></li>)}</ul>
          </section>
          {g.cta && <section className="peg-card peg-cta">
            <h2>{g.cta.title}</h2>
            <ul>{g.cta.points.map((point) => <li key={point}>{point}</li>)}</ul>
            <a className="mp-button" href={g.cta.href}>{g.cta.label} <span aria-hidden="true">→</span></a>
          </section>}
          {g.related.length > 0 && <section className="peg-card">
            <h2>Other calculators</h2>
            <ul className="peg-links">{g.related.map(([label, href]) => <li key={href}><a href={href}>{label} <span aria-hidden="true">→</span></a></li>)}</ul>
          </section>}
        </aside>
      </div>
    </div>
  </div>;
}
