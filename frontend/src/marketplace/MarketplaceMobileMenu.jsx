import { useEffect, useRef, useState } from "react";

import { calculatorGroups, calculatorPath } from "./calculators.js";
import { loanNavigation } from "./loanNavigation.js";
import { billPath, billPayments } from "./billPayments.js";
import { creditGroups, creditPages, creditPath } from "./creditScorePages.js";

// Phones (760px and below): a ☰ button opens a full-height panel with the same four menus as the desktop mega menu
// (MarketplaceMenu.jsx), each an expandable group. The desktop menu is hidden at that width (marketplaceMobile.css).
const LOANS = ["personal-loan", "business-loan", "home-loan", "loan-against-property"];

export default function MarketplaceMobileMenu({ products, productUrl, currentPath, quickLinks, account }) {
  const [open, setOpen] = useState(false);
  const button = useRef(null);
  const panel = useRef(null);
  const product = (slug) => products.find((p) => p.slug === slug);

  useEffect(() => {
    if (!open) return undefined;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel.current?.querySelector("button")?.focus();
    const onKey = (event) => {
      if (event.key === "Escape") { event.preventDefault(); close(); }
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

  useEffect(() => { setOpen(false); }, [currentPath]);

  function close() {
    setOpen(false);
    requestAnimationFrame(() => button.current?.focus());
  }

  const link = (href, label) => <a key={href} href={href} onClick={() => setOpen(false)}
    aria-current={href === currentPath ? "page" : undefined}>{label}</a>;
  // a group is open when the page shown is inside it
  const has = (hrefs) => hrefs.includes(currentPath);

  const credit = product("credit-score");
  const creditHrefs = [productUrl("credit-score"), ...creditPages.map(({ slug }) => creditPath(slug))];
  const calcHrefs = calculatorGroups.flatMap(({ tools }) => tools.map(({ slug }) => calculatorPath(slug)));
  const billHrefs = [productUrl("bill-payments"), ...billPayments.map(({ slug }) => billPath(slug))];
  const loanHrefs = (slug) => [productUrl(slug), ...loanNavigation[slug].flat().flatMap(({ items }) => items.map(({ href }) => href))];

  return <>
    <button ref={button} type="button" className="mpm-toggle" aria-expanded={open} aria-controls="mpm-panel"
      aria-label="Open menu" onClick={() => setOpen(true)}>
      <span aria-hidden="true" />
    </button>
    {open && <div className="mpm-backdrop" aria-hidden="true" onClick={close} />}
    <div id="mpm-panel" ref={panel} className="mpm-panel" role="dialog" aria-modal="true" aria-label="Menu"
      hidden={!open}>
      <div className="mpm-head">
        <span>Menu</span>
        <button type="button" className="mpm-close" aria-label="Close menu" onClick={close}>✕</button>
      </div>
      <nav className="mpm-body" aria-label="Marketplace products">
        {credit && <details className="mpm-group" open={has(creditHrefs) || undefined}>
          <summary>Credit Score</summary>
          <div className="mpm-items">
            {link(productUrl("credit-score"), credit.name)}
            {creditGroups.map((group) => <section key={group}>
              <h3>{group}</h3>
              {creditPages.filter((p) => p.group === group).map(({ slug, name }) => link(creditPath(slug), name))}
            </section>)}
          </div>
        </details>}

        <details className="mpm-group" open={LOANS.some((s) => has(loanHrefs(s))) || undefined}>
          <summary>Loans</summary>
          <div className="mpm-items">
            {LOANS.map((slug) => {
              const p = product(slug);
              if (!p) return null;
              return <details key={slug} className="mpm-sub" open={has(loanHrefs(slug)) || undefined}>
                <summary><span aria-hidden="true">{p.icon}</span>{slug === "loan-against-property" ? "Other Loans" : p.name}</summary>
                <div className="mpm-items">
                  {slug !== "loan-against-property" && link(productUrl(slug), `${p.name} overview`)}
                  {loanNavigation[slug].flat().map(({ title, items }) => <section key={title}>
                    <h3>{title}</h3>
                    {items.map(({ label, href }) => link(href, label))}
                  </section>)}
                </div>
              </details>;
            })}
          </div>
        </details>

        <details className="mpm-group" open={has(calcHrefs) || undefined}>
          <summary>Calculators</summary>
          <div className="mpm-items">
            {calculatorGroups.map(({ title, tools }) => <section key={title}>
              <h3>{title}</h3>
              {tools.map(({ slug, name }) => link(calculatorPath(slug), name))}
            </section>)}
          </div>
        </details>

        <details className="mpm-group" open={has(billHrefs) || undefined}>
          <summary>Bill Payments</summary>
          <div className="mpm-items">
            {link(productUrl("bill-payments"), "Bill Payments overview")}
            <section>
              <h3>Payment guides</h3>
              {billPayments.map(({ slug, name }) => link(billPath(slug), name))}
            </section>
          </div>
        </details>

        <div className="mpm-quick">
          {quickLinks.map(({ href, label }) => link(href, label))}
        </div>
      </nav>
      <div className="mpm-foot">
        <a className="mp-button" href={account.href} onClick={(event) => { setOpen(false); account.onClick?.(event); }}>{account.label}</a>
      </div>
    </div>
  </>;
}
