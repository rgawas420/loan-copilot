// Translation lookup for one dictionary (src/i18n.js uses it; kept free of React so a plain Node check can load it).
//
// An exact entry wins. Otherwise a key with {name} parts is a pattern: "Score {n}: most lenders' prime programs
// start at 750." matches the server's "Score 815: ..." and shows the translation with 815 put back. Each captured
// part is looked up too (so "Loan amount: enter an amount" translates both halves), and the longest pattern is tried
// first. A text nothing matches stays as it is: a missing translation is visible, never guessed.
const ESC = /[.*+?^${}()|[\]\\]/g;
const SLOT = /\{(\w+)\}/g;
const MIN_LITERAL = 4;            // "{a} {b}" and the like are too loose to be patterns
const compiled = new WeakMap();   // dictionary -> { patterns, memo }

function compile(dict) {
  let c = compiled.get(dict);
  if (c) return c;
  const patterns = [];
  for (const key of Object.keys(dict)) {
    if (!key.includes("{")) continue;
    const literal = key.replace(SLOT, "");
    if (literal.trim().length < MIN_LITERAL) continue;
    const names = [];
    const source = key.split(/(\{\w+\})/).map((part) => {
      const m = /^\{(\w+)\}$/.exec(part);
      if (m) { names.push(m[1]); return "([\\s\\S]+?)"; }
      return part.replace(ESC, "\\$&");
    }).join("");
    patterns.push({ re: new RegExp(`^${source}$`), names, out: dict[key], weight: literal.length });
  }
  patterns.sort((a, b) => b.weight - a.weight);
  c = { patterns, memo: new Map() };
  compiled.set(dict, c);
  return c;
}

export function translate(dict, text, depth = 0) {
  if (!dict || typeof text !== "string" || !text) return text;
  const exact = dict[text];
  if (exact) return exact;
  if (depth > 2 || !/[A-Za-z]{2}/.test(text)) return text;
  const { patterns, memo } = compile(dict);
  if (depth === 0 && memo.has(text)) return memo.get(text);
  let out = text;
  for (const p of patterns) {
    const m = p.re.exec(text);
    if (!m) continue;
    const vals = {};
    p.names.forEach((n, i) => { vals[n] = translate(dict, m[i + 1], depth + 1); });
    out = p.out.replace(SLOT, (s, k) => (vals[k] ?? s));
    break;
  }
  if (depth === 0) {
    if (memo.size > 3000) memo.clear();
    memo.set(text, out);
  }
  return out;
}
