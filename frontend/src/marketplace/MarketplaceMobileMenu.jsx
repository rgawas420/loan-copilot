import { useEffect, useRef, useState } from "react";

import logoMark from "../assets/logo-mark.png";
import { calculatorGroups, calculatorPath, menuName } from "./calculators.js";
import { loanNavigation } from "./loanNavigation.js";
import { toolGroups, toolPages, toolPath } from "./toolPages.js";
import { creditGroups, creditPages, creditPath } from "./creditScorePages.js";
import { healthGroups, healthPages, healthPath } from "./loanHealthPages.js";
import { articlePath, articles } from "./articles.js";

// Phones (760px and below): ☰ opens a drawer from the left. Level 1 lists the sections; tapping one shows level 2: a
// header with ← back, an icon rail to jump between sections, and the section's links (grouped under +/− when the
// section has several groups). The desktop mega menu (MarketplaceMenu.jsx) is hidden at that width (marketplaceMobile.css).

// Our own outline icons, 24px, drawn with the current text colour.
const PATHS = {
  credit: "M4 17a8 8 0 1 1 16 0M12 17l4-5M3 17h2M19 17h2M12 7V5",
  health: "M3 12h4l2.5-6 4 12 2.5-6H21",
  "personal-loan": "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 21a7.5 7.5 0 0 1 15 0",
  "business-loan": "M3.5 8h17v11h-17zM9 8V5.5h6V8M3.5 13h17",
  "home-loan": "M4 11 12 4l8 7M6 9.5V20h12V9.5M10 20v-5h4v5",
  "loan-against-property": "M5 21V7l7-4 7 4v14M9 21v-4h6v4M9 9h.01M15 9h.01M9 13h.01M15 13h.01",
  calculators: "M6 3h12v18H6zM9 6.5h6v3H9zM9 13h.01M12 13h.01M15 13h.01M9 16.5h.01M12 16.5h.01M15 16.5h.01",
  tools: "M14.7 6.3a4 4 0 0 0-5.4 5.2L3.5 17.3a1.8 1.8 0 0 0 2.5 2.5l5.8-5.8a4 4 0 0 0 5.2-5.4l-2.6 2.6-2.4-.3-.3-2.4z",
  learn: "M3 5.5c3-1 6-1 9 1 3-2 6-2 9-1V19c-3-1-6-1-9 1-3-2-6-2-9-1zM12 6.5V20",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.7M12 17h.01",
};
const Icon = ({ name }) => <svg className="mpm-icon" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"
  fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name]} /></svg>;

const LOANS = [["personal-loan"], ["business-loan"], ["home-loan"], ["loan-against-property", "Other Loans"]];

export default function MarketplaceMobileMenu({ products, productUrl, currentPath, quickLinks, account }) {
  const [open, setOpen] = useState(false);
  const [section, setSection] = useState(null);       // null: level 1; otherwise a section id
  const [expanded, setExpanded] = useState({});       // level-2 accordion state, "section/group" -> bool
  const button = useRef(null);
  const panel = useRef(null);
  const product = (slug) => products.find((p) => p.slug === slug);

  // Each section: its level-2 groups ({ title, links }) and the pages that belong to it.
  const link = (href, label) => ({ href, label });
  const sections = [];
  const credit = product("credit-score");
  if (credit) sections.push({ id: "credit", icon: "credit", label: "Credit Score", groups: [
    { title: null, links: [link(productUrl("credit-score"), `${credit.name} overview`)] },
    ...creditGroups.map((group) => ({ title: group,
      links: creditPages.filter((p) => p.group === group).map(({ slug, name }) => link(creditPath(slug), name)) })),
  ] });
  const loanHealth = product("loan-health");
  if (loanHealth) sections.push({ id: "loan-health", icon: "health", label: "Credit Health", groups: [
    { title: null, links: [link(productUrl("loan-health"), `${loanHealth.name} overview`)] },
    ...healthGroups.map((group) => ({ title: group,
      links: healthPages.filter((p) => p.group === group).map(({ slug, name }) => link(healthPath(slug), name)) })),
  ] });
  for (const [slug, label] of LOANS) {
    const p = product(slug);
    if (!p) continue;
    const groups = loanNavigation[slug].flat().map(({ title, items }) => ({ title, links: items.filter((item) => !item.hidden).map(({ label: text, href }) => link(href, text)) }));
    // the product page itself, unless one of its groups already links to it
    const listed = slug === "loan-against-property" || groups.some((g) => g.links.some((l) => l.href === productUrl(slug)));
    sections.push({ id: slug, icon: slug, label: label ?? p.name,
      groups: [...(listed ? [] : [{ title: null, links: [link(productUrl(slug), `${p.name} overview`)] }]), ...groups] });
  }
  sections.push({ id: "calculators", icon: "calculators", label: "Calculators", groups: calculatorGroups.map(({ title, tools }) =>
    ({ title, links: tools.map(({ slug, name }) => link(calculatorPath(slug), menuName(name))) })) });
  sections.push({ id: "tools", icon: "tools", label: "Tools", groups: [{ title: null, links: [link(productUrl("tools"), "Tools overview")] },
    ...toolGroups.map((group) => ({ title: group, links: toolPages.filter((t) => t.group === group).map(({ slug, name }) => link(toolPath(slug), name)) }))] });
  sections.push({ id: "learn", icon: "learn", label: "Learn", groups: [{ title: null, links: [
    link(articlePath(), "All guides"), ...articles.map(({ slug, title }) => link(articlePath(slug), title))] }] });

  const hrefs = (s) => s.groups.flatMap((g) => g.links.map((l) => l.href));
  const currentSection = sections.find((s) => hrefs(s).includes(currentPath))?.id ?? null;
  const shown = sections.find((s) => s.id === section);

  function openMenu() {
    setSection(currentSection);       // open on the current page's section
    setExpanded({});
    setOpen(true);
  }
  function close() {
    setOpen(false);
    requestAnimationFrame(() => button.current?.focus());
  }

  useEffect(() => {
    if (!open) return undefined;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event) => {
      if (event.key === "Escape") { event.preventDefault(); close(); return; }
      if (event.key !== "Tab" || !panel.current) return;
      // keep focus inside the drawer
      const items = [...panel.current.querySelectorAll("a[href], button:not([disabled])")].filter((el) => el.offsetParent);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    // a phone turned to landscape or a wider window: the desktop menu takes over
    const wide = window.matchMedia("(min-width: 761px)");
    const onWide = () => wide.matches && setOpen(false);
    document.addEventListener("keydown", onKey);
    wide.addEventListener?.("change", onWide);
    return () => {
      document.body.style.overflow = before;
      document.removeEventListener("keydown", onKey);
      wide.removeEventListener?.("change", onWide);
    };
  }, [open]);

  // focus the head of each level as it appears
  useEffect(() => {
    if (open) panel.current?.querySelector(".mpm-head button")?.focus();
  }, [open, section]);

  useEffect(() => { setOpen(false); }, [currentPath]);

  const anchor = ({ href, label }) => <a key={href} href={href} onClick={() => setOpen(false)}
    aria-current={href === currentPath ? "page" : undefined}>{label}</a>;

  // A group is open when the user opened it, or by default when it holds the current page (else the first group).
  function groupOpen(s, g, index) {
    const key = `${s.id}/${g.title}`;
    if (key in expanded) return expanded[key];
    const withCurrent = s.groups.findIndex((x) => x.title && x.links.some((l) => l.href === currentPath));
    return index === (withCurrent >= 0 ? withCurrent : s.groups.findIndex((x) => x.title));
  }

  const closeButton = <button type="button" className="mpm-close" aria-label="Close menu" onClick={close}>
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
  </button>;

  return <>
    <button ref={button} type="button" className="mpm-toggle" aria-expanded={open} aria-controls="mpm-panel"
      aria-label="Open menu" onClick={openMenu}>
      <span aria-hidden="true" />
    </button>
    {open && <div className="mpm-backdrop" aria-hidden="true" onClick={close} />}
    <div id="mpm-panel" ref={panel} className="mpm-panel" role="dialog" aria-modal="true"
      aria-label={shown ? `${shown.label} menu` : "Menu"} hidden={!open}>
      {!shown ? <>
        <div className="mpm-head mpm-head-top">
          <a href="/" className="mpm-logo" onClick={() => setOpen(false)}><img src={logoMark} alt="" width="28" height="28" />9paisa</a>
          {closeButton}
        </div>
        <nav className="mpm-body" aria-label="Marketplace sections">
          <ul className="mpm-sections">
            {sections.map((s) => <li key={s.id}>
              <button type="button" className={s.id === currentSection ? "mpm-row is-current" : "mpm-row"}
                onClick={() => setSection(s.id)}>
                <Icon name={s.icon} /><span>{s.label}</span><i className="mpm-chevron" aria-hidden="true" />
              </button>
            </li>)}
          </ul>
          <ul className="mpm-quick">
            {quickLinks.map(({ href, label }) => <li key={href}>
              <a href={href} onClick={() => setOpen(false)}><Icon name="help" /><span>{label}</span></a>
            </li>)}
          </ul>
        </nav>
      </> : <>
        <div className="mpm-head mpm-head-sub">
          <button type="button" className="mpm-back" aria-label="Back to all sections" onClick={() => setSection(null)}>
            <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round"><path d="M19 12H5M11 6l-6 6 6 6" /></svg>
          </button>
          <h2>{shown.label}</h2>
          {closeButton}
        </div>
        <div className="mpm-level2">
          <nav className="mpm-rail" aria-label="Sections">
            {sections.map((s) => <button key={s.id} type="button" aria-label={s.label}
              aria-current={s.id === shown.id ? "true" : undefined} onClick={() => setSection(s.id)}>
              <Icon name={s.icon} />
            </button>)}
          </nav>
          <nav className="mpm-links" aria-label={shown.label}>
            {shown.groups.map((g, index) => {
              if (!g.title) return <div key="main" className="mpm-list">{g.links.map(anchor)}</div>;
              const isOpen = groupOpen(shown, g, index);
              const id = `mpm-g-${shown.id}-${index}`;
              return <section key={g.title} className="mpm-acc">
                <h3>
                  <button type="button" aria-expanded={isOpen} aria-controls={id}
                    onClick={() => setExpanded((e) => ({ ...e, [`${shown.id}/${g.title}`]: !isOpen }))}>
                    <span>{g.title}</span><i aria-hidden="true">{isOpen ? "−" : "+"}</i>
                  </button>
                </h3>
                <div id={id} className="mpm-list" hidden={!isOpen}>{g.links.map(anchor)}</div>
              </section>;
            })}
          </nav>
        </div>
      </>}
      <div className="mpm-foot">
        <a className="mp-button" href={account.href} onClick={(event) => { setOpen(false); account.onClick?.(event); }}>{account.label}</a>
      </div>
    </div>
  </>;
}
