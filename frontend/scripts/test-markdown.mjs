// Tests for src/markdownBlocks.js (the answer Markdown parser). Run: node frontend/scripts/test-markdown.mjs
import assert from "node:assert/strict";
import { cells, isTableRule, parseBlocks, startsTable } from "../src/markdownBlocks.js";

let n = 0;
const t = (name, fn) => { fn(); n++; console.log(`ok - ${name}`); };
const types = (src) => parseBlocks(src).map((b) => b.type);

t("a table without outer pipes and with one-dash delimiters (the 2026-11-24 report)", () => {
  const src = ["Shortlist of suitable lenders", "Lender | Product | Key criteria | Customer meets? | Note", "|-|-|-|-|-|",
    "MAS Financial Services [S1] | Business Loan | Minimum CIBIL 650 | Yes | Both values approved",
    "Axis Bank [S2] | Business Loan | Minimum income ₹3 lakhs | Yes | Values from documents", "", "Next step: tell me the city."].join("\n");
  const b = parseBlocks(src);
  assert.deepEqual(b.map((x) => x.type), ["p", "table", "p"]);
  assert.deepEqual(b[1].head, ["Lender", "Product", "Key criteria", "Customer meets?", "Note"]);
  assert.equal(b[1].rows.length, 2);
  assert.equal(b[1].rows[1][0], "Axis Bank [S2]");
});

t("a standard table with outer pipes and alignment", () => {
  const b = parseBlocks("| Metric | Value |\n|:---|---:|\n| EMI | ₹18,202 |\n| FOIR | 36% |")[0];
  assert.equal(b.type, "table");
  assert.deepEqual(b.aligns, ["left", "right"]);
  assert.deepEqual(b.rows, [["EMI", "₹18,202"], ["FOIR", "36%"]]);
});

t("a row with fewer or more cells than the header is fitted to it", () => {
  const b = parseBlocks("| A | B | C |\n|---|---|---|\n| 1 | 2 |\n| x | y | z | extra |")[0];
  assert.deepEqual(b.rows, [["1", "2", ""], ["x", "y", "z | extra"]]);
});

t("an escaped pipe stays in its cell", () => {
  assert.deepEqual(cells("| a \\| b | c |"), ["a | b", "c"]);
});

t("a miscounted delimiter row, even one written like a bullet, still makes the table", () => {
  const b = parseBlocks("Lender | Product | Note\n- | - \nAxis Bank | Business Loan | ok")[0];
  assert.equal(b.type, "table");
  assert.deepEqual(b.rows, [["Axis Bank", "Business Loan", "ok"]]);
  assert.equal(startsTable("a | b | c", "|---|---|"), true);
  assert.equal(startsTable("a | b | c", "---"), false);           // a paragraph above a rule is not a table
});

t("a horizontal rule and a plain paragraph with a pipe are not tables", () => {
  assert.equal(isTableRule("---"), true);
  assert.deepEqual(types("Intro\n\n---\n\nMore"), ["p", "hr", "p"]);
  assert.deepEqual(types("Rates vary | confirm with the RM"), ["p"]);
});

t("a table right after a list, and a heading right after a list, end the list", () => {
  assert.deepEqual(types("- one\n- two\n| A | B |\n|---|---|\n| 1 | 2 |"), ["ul", "table"]);
  assert.deepEqual(types("1. step\n2. step\n### Result\nDone"), ["ol", "h", "p"]);
});

t("a table being streamed: header only, then the delimiter, then rows", () => {
  assert.deepEqual(types("| A | B |"), ["p"]);
  assert.deepEqual(types("| A | B |\n|---|---|"), ["table"]);
  assert.equal(parseBlocks("| A | B |\n|---|---|\n| 1 |")[0].rows[0][1], "");
});

t("a table ends at a blank line or a line without a pipe", () => {
  assert.deepEqual(types("| A | B |\n|---|---|\n| 1 | 2 |\nAfter the table"), ["table", "p"]);
});

t("headings, numbered lists, quotes and code still parse", () => {
  assert.deepEqual(types("### Eligibility\n1. EMI\n2. FOIR\n> **Note:** indicative\n```\ncode\n```"),
    ["h", "ol", "quote", "code"]);
  assert.equal(parseBlocks("## Title ##")[0].text, "Title");
});

console.log(`${n} passed`);
