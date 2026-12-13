// Builds a long-form loan page (LongLoanPage.jsx) from a loan's data, in the Home Loan page's order: what it is, at a
// glance, compare banner, sample offers, features, EMI calculator, types, an optional comparison table, interest
// rates, eligibility, amount, documents, how to apply, things to know, timeline, fees, extra sections, segments,
// choosing, improving approval, then FAQs and guides. Plain JS: seo.js reads the result too.
//
// Rules for every page built here: offers are SAMPLE profiles by type of lender, never live quotes from a named
// lender; rates, fees and scheme figures are indicative and point to the lender's Key Facts Statement or the official
// source; no invented customer counts, partner counts, testimonials or bylines.

export const standardPoints = [["☺", "Guided by Loan Copilot"], ["⚖", "Sample offers compared"], ["%", "Free calculators"], ["✓", "No credit check"]];

const promise = (label, extra) => ({
  title: "Compare before you commit", badge: "✓",
  copy: `${label} costs vary between lenders more than most borrowers expect. Compare offers for the same amount and tenure, and look at the full cost, not only the headline rate.`,
  points: [
    "Compare sample offers by type of lender in one place",
    "Check the APR and every fee in each lender’s Key Facts Statement",
    "Use every 9paisa calculator free, with no credit check",
  ],
  note: `Offers on this page are samples. Your rate depends on the lender, your credit profile${extra ? `, ${extra}` : ""} and the loan amount and tenure.`,
});

const section = (id, title, intro, blocks) => ({ kind: "section", ...(id ? { id } : {}), title, ...(intro ? { intro } : {}), blocks });

/** spec: see any loan file (e.g. personalLoanPage.js). `lower` is the name in running text ("personal loan");
 * plural / lowerPlural when adding "s" is wrong. */
export function buildLongLoanPage(spec) {
  const { label, lower } = spec;
  const plural = spec.plural ?? `${label}s`, lowerPlural = spec.lowerPlural ?? `${lower}s`;   // "Loans against property"
  const jump = [["blp-offers", "Compare offers"], ["blp-emi", "EMI calculator"], ["blp-types", "Types"], ["blp-rates", "Interest rates"],
    ["blp-eligibility", "Eligibility"], ["blp-documents", "Documents"], ["blp-fees", "Fees and charges"],
    ...(spec.extraJump ?? []), ["blp-faq", "FAQs"]];
  const body = [
    { kind: "what", title: `What is a ${lower}?`, paragraphs: spec.what, art: spec.art },
    { kind: "glance", title: `${label} at a glance`, intro: "Typical terms across lenders.", items: spec.glance },
    { kind: "promise", ...promise(lower.charAt(0).toUpperCase() + lower.slice(1), spec.promiseExtra) },
    { kind: "offers", title: `Compare ${lower} offers`, list: spec.offers,
      intro: `Sample offers by type of lender, to compare rate, fee and loan size. They are illustrations, not live quotes; your rate depends on ${spec.offersDepend ?? "your income and credit profile"}.` },
    { kind: "features", title: `Features of ${lowerPlural}`, intro: `The main terms to compare before you choose a ${lower}.`, items: spec.features },
    { kind: "section", id: "blp-emi", className: "pl-emi", title: `${label} EMI calculator`,
      intro: spec.emi.intro ?? "Enter the amount, interest rate and repayment period to see the monthly EMI and total interest.",
      blocks: [{ kind: "emi", presets: spec.emi.presets, start: spec.emi.start, example: spec.emi.example, note: spec.emi.note }] },
    section("blp-types", `Types of ${lowerPlural}`, spec.typesIntro ?? `Pick the ${lower} that matches what you need and how you want to repay it.`,
      [{ kind: "cards", items: spec.types }]),
    ...(spec.compare ? [section(null, spec.compare.title, spec.compare.intro,
      [{ kind: "table", caption: spec.compare.title, head: spec.compare.head, rows: spec.compare.rows }])] : []),
    section("blp-rates", `${label} interest rates`, spec.rateIntro, [
      { kind: "subtitle", text: "What affects your interest rate" }, { kind: "terms", items: spec.rateFactors },
      { kind: "subtitle", text: "Typical rates by type of lender" },
      { kind: "table", caption: `Typical ${lower} rates by type of lender`, head: ["Lender type", "Rate a year", "Notes"], rows: spec.rateRanges },
      { kind: "note", text: "Indicative ranges, not quotes. Every lender must give you a Key Facts Statement with the annual percentage rate (APR) and all charges before you sign: compare those." },
    ]),
    section("blp-eligibility", `${label} eligibility criteria`, "Criteria vary by lender. These are the most common.",
      [{ kind: "table", caption: `${label} eligibility`, head: ["Criteria", "Usual requirement"], rows: spec.eligibility }]),
    section(null, `How much ${lower} can I get?`, "The amount depends on several things together. The quick check at the top of this page gives a first estimate.", [
      { kind: "terms", items: spec.amountFactors },
      ...(spec.amountLink ? [{ kind: "link", href: spec.amountLink[0], label: spec.amountLink[1] }] : []),
    ]),
    section("blp-documents", `Documents required for a ${lower}`, spec.documentsIntro ?? "The exact list depends on the lender and your profile. Having these ready speeds up approval.",
      [{ kind: "table", caption: "Documents required", head: ["Requirement", "Documents"], rows: spec.documents }]),
    section(null, `How to apply for a ${lower}`, null, [{ kind: "steps", items: spec.apply }]),
    section(null, "Things to know before applying", null, [{ kind: "terms", items: spec.thingsToKnow }]),
    section(null, `How long does a ${lower} take?`, spec.timelineIntro, [{ kind: "timeline", steps: spec.timeline }]),
    section("blp-fees", `${label} fees and charges`, "Besides interest, these charges add to the cost. Ask for all of them in writing.",
      [{ kind: "table", caption: `${label} fees and charges`, head: ["Charge", "What to expect"], rows: spec.fees }]),
    ...(spec.extras ?? []),
    section(null, `${plural} for different borrowers`, null, [{ kind: "pointCards", items: spec.segments }]),
    section(null, `How to choose the right ${lower}`, null,
      [{ kind: "table", caption: `Choosing a ${lower}`, head: ["If your priority is", "Consider"], rows: spec.choose }]),
    section(null, "How to improve your approval chances", null, [{ kind: "terms", items: spec.improve }]),
  ];
  return {
    name: label.charAt(0) + label.slice(1).toLowerCase(), crumbs: spec.crumbs, seoTitle: spec.seoTitle,
    hero: { title: spec.title, copy: spec.copy, points: spec.points ?? standardPoints },
    heroButton: ["Check your eligibility", "#blp-quick"], quickCheck: spec.quickCheck, jump, body,
    faq: spec.faq, guides: spec.guides, bottom: `Planning a ${lower}?`,
    next: [`Ready to prepare your ${lower} application?`, spec.next ?? "Loan Copilot works through your numbers with you, lists the documents your lender will ask for and flags gaps before you apply."],
  };
}

export { section as longSection };
