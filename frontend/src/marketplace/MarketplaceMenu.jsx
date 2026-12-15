import { useRef, useState } from "react";

import { calculatorGroups, calculatorPath, menuName } from "./calculators.js";
import { loanCategory, loanNavigation } from "./loanNavigation.js";
import { toolGroups, toolPages, toolPath } from "./toolPages.js";
import { creditGroups, creditPages, creditPath } from "./creditScorePages.js";
import { healthGroups, healthPages, healthPath } from "./loanHealthPages.js";

const navigation = [
  { key: "credit-score", label: "Credit Score", products: ["credit-score"] },
  { key: "loan-health", label: "Credit Health", products: ["loan-health"] },
  { key: "loans", label: "Loans", products: ["personal-loan", "business-loan", "home-loan", "loan-against-property"] },
  { key: "calculators", label: "Calculators", products: ["emi-calculator"] },
  { key: "tools", label: "Tools", products: ["tools"] },
];

export default function MarketplaceMenu({ products, productUrl, currentPath }) {
  const [open, setOpen] = useState(null);
  const [activeLoan, setActiveLoan] = useState(null);
  const [panelOffset, setPanelOffset] = useState(0);
  const trigger = useRef(null);
  const panel = useRef(null);
  const currentMenu = navigation.find((item) => item.key === open);
  const isLoans = open === "loans";
  const isCredit = open === "credit-score";
  const isHealth = open === "loan-health";
  const isCalculators = open === "calculators" || isCredit || isHealth;
  const menuProducts = currentMenu ? currentMenu.products.map((slug) => products.find((product) => product.slug === slug)) : [];
  const selected = menuProducts.find((product) => product.slug === activeLoan) ?? menuProducts[0];
  const otherLoans = isLoans && selected?.slug === "loan-against-property";
  const related = products.filter((product) => ["credit-score", "personal-loan", "emi-calculator"].includes(product.slug) && product !== selected);

  function close(restoreFocus = false) {
    setOpen(null);
    if (restoreFocus) trigger.current?.focus();
  }

  function show(item, button) {
    trigger.current = button;
    setPanelOffset(button.offsetLeft);
    setOpen(item.key);
    setActiveLoan(item.key === "loans" ? loanCategory(currentPath) ??
      item.products.find((slug) => productUrl(slug) === currentPath) ?? null : null);
  }

  function creditLink({ slug, name }) {
    const href = creditPath(slug);
    return <a key={slug} href={href} aria-current={href === currentPath ? "page" : undefined}>{name}</a>;
  }

  function healthLink({ slug, name }) {
    const href = healthPath(slug);
    return <a key={slug} href={href} aria-current={href === currentPath ? "page" : undefined}>{name}</a>;
  }

  function toolLink({ slug, name }) {
    const href = toolPath(slug);
    return <a key={slug} href={href} aria-current={href === currentPath ? "page" : undefined}>{name}</a>;
  }

  function pageLink(product) {
    const href = productUrl(product.slug);
    return <a key={product.slug} href={href} aria-current={href === currentPath ? "page" : undefined}>{product.name}</a>;
  }

  return <nav className="mp-mega" aria-label="Marketplace products"
    onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) close();
    }}
    onKeyDown={(event) => {
      if (event.key === "Escape" && open) {
        event.preventDefault();
        close(true);
      }
    }}>
    <div className="mp-mega-triggers">
      {navigation.map((item) => <button key={item.key} type="button"
        aria-expanded={open === item.key} aria-controls={open === item.key ? "mp-mega-panel" : undefined}
        onClick={(event) => open === item.key ? close() : show(item, event.currentTarget)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            show(item, event.currentTarget);
            requestAnimationFrame(() => panel.current?.querySelector("button, a")?.focus());
          }
        }}>
        {item.label}<span className="mp-chevron" aria-hidden="true" />
      </button>)}
    </div>
    {selected && <>
      <div className="mp-mega-backdrop" aria-hidden="true" onPointerDown={(event) => {
        event.preventDefault();
        close(true);
      }} />
      <div id="mp-mega-panel" ref={panel}
        className={`mp-mega-panel${isCalculators ? " mp-mega-calculators" : isLoans ? ` mp-mega-loans${otherLoans ? " mp-mega-other-loans" : ""}` : " mp-mega-compact"}`}
        style={isCalculators ? undefined : { "--mp-panel-offset": `${panelOffset}px` }}
        aria-label={currentMenu.label}>
        {isLoans && <div className="mp-mega-sidebar" aria-label="Loan categories">
          {menuProducts.map((product) => <button key={product.slug} type="button"
            aria-pressed={selected === product}
            onPointerEnter={(event) => {
              if (event.pointerType === "mouse") setActiveLoan(product.slug);
            }}
            onClick={() => setActiveLoan(product.slug)}>
            <span aria-hidden="true">{product.icon}</span>{product.slug === "loan-against-property" ? "Other Loans" : product.name}
          </button>)}
        </div>}
        {isLoans ? <div className="mp-mega-columns">
          {loanNavigation[selected.slug].map((column) => <div key={column[0].title} className="mp-loan-menu-column">
            {column.map(({ title, icon, items }) => <section key={title}>
              <h2><span className="mp-calculator-icon" aria-hidden="true">{icon}</span>{title}</h2>
              {items.filter((item) => !item.hidden).map(({ label, href }) => <a key={href} href={href} aria-current={href === currentPath ? "page" : undefined}>{label}</a>)}
            </section>)}
          </div>)}
        </div> : isCredit ? <div className="mp-mega-columns">
          <section>
            <h2><span className="mp-calculator-icon" aria-hidden="true">◎</span>Know your score</h2>
            {pageLink(selected)}
            {creditPages.filter(({ group }) => group === creditGroups[0]).map(creditLink)}
          </section>
          {creditGroups.slice(1).reduce((columns, group, index) => {
            columns[index % 2].push(group);
            return columns;
          }, [[], []]).map((groups) => <section key={groups[0]}>
            {groups.map((group) => <div key={group} className="mp-mega-group">
              <h2>{group}</h2>
              {creditPages.filter((page) => page.group === group).map(creditLink)}
            </div>)}
          </section>)}
        </div> : isHealth ? <div className="mp-mega-columns">
          {healthGroups.map((group, index) => <section key={group}>
            <h2>{index === 0 && <span className="mp-calculator-icon" aria-hidden="true">✓</span>}{group}</h2>
            {index === 0 && pageLink(selected)}
            {healthPages.filter((page) => page.group === group).map(healthLink)}
          </section>)}
        </div> : isCalculators ? <div className="mp-mega-columns">
          {calculatorGroups.map(({ title, icon, tools }) => <section key={title}>
            <h2><span className="mp-calculator-icon" aria-hidden="true">{icon}</span>{title}</h2>
            {tools.map(({ slug, name }) => {
              const href = calculatorPath(slug);
              return <a key={slug} href={href} aria-current={currentPath === href ? "page" : undefined}>{menuName(name)}</a>;
            })}
          </section>)}
        </div> : open === "tools" ? <div className="mp-mega-columns">
          <section>
            <h2>{toolGroups[0]}</h2>
            <a href={productUrl("tools")} aria-current={productUrl("tools") === currentPath ? "page" : undefined}>All tools</a>
            {toolPages.filter(({ group }) => group === toolGroups[0]).map(toolLink)}
          </section>
          <section>
            {toolGroups.slice(1).map((group) => <div key={group} className="mp-mega-group">
              <h2>{group}</h2>
              {toolPages.filter((page) => page.group === group).map(toolLink)}
            </div>)}
          </section>
        </div> : <div className="mp-mega-columns">
          <section><h2>{open === "credit-score" ? "Know your score" : "Overview"}</h2>{pageLink(selected)}</section>
          <section><h2>Explore more</h2>
            {related.map(pageLink)}
          </section>
        </div>}
      </div>
    </>}
  </nav>;
}
