import { useEffect, useRef, useState } from "react";
import "./learn.css";

// Parts shared by the blog-style pages: Learn, Credit Score and Bill Payments (styles in learn.css, `lr-` classes).

/** A thin bar under the top of the window that fills as the page is read. */
export function ReadingProgress() {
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

/** The id of the section being read (the last of `ids` above the upper third of the window). */
export function useActiveHeading(ids) {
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

export function CopyLink() {
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(window.location.href).then(() => {
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }).catch(() => {});
  return <button type="button" className="lr-copy" onClick={copy}>{copied ? "Link copied" : "Copy link"}</button>;
}

/** The cover's symbol, set per card (a CSS string, so the page text stays clean). */
export const glyph = (symbol) => (symbol ? { "--lr-glyph": JSON.stringify(symbol) } : undefined);

/** A card with a cover: `topic` is an lr-cat-* class, `meta` the small label above the title. */
export function CoverCard({ href, topic, symbol, meta, title, summary, action = "Read guide" }) {
  return <a className={`lr-card ${topic}`} href={href} style={glyph(symbol)}>
    <span className="lr-cover" aria-hidden="true" />
    <span className="lr-card-body">
      {meta && <small>{meta}</small>}
      <strong>{title}</strong>
      {summary && <p>{summary}</p>}
      <em>{action} <span aria-hidden="true">→</span></em>
    </span>
  </a>;
}

/** The sticky sidebar of a guide: contents with the section being read, a call-to-action card and Copy link. */
export function GuideAside({ toc, card }) {
  const active = useActiveHeading(toc.map(([id]) => id));
  return <aside className="lr-aside">
    <nav className="lr-toc" aria-label="On this page">
      <p className="lr-aside-title">On this page</p>
      <ol>{toc.map(([id, text]) => <li key={id}><a href={`#${id}`} className={active === id ? "is-active" : undefined}>{text}</a></li>)}</ol>
    </nav>
    {card && <div className="lr-aside-card">
      <p className="lr-aside-title">{card.title}</p>
      <p>{card.text}</p>
      <a className="mp-button" href={card.href}>{card.action}</a>
    </div>}
    <CopyLink />
  </aside>;
}

/** The "9paisa does not ..." note under a page's header. */
export function Notice({ title, children }) {
  return <div className="lr-notice" role="note">
    <span aria-hidden="true" />
    <p><strong>{title}</strong> {children}</p>
  </div>;
}
