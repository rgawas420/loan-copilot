// Markdown blocks for AI answers (components/Markdown.jsx renders them). Plain JavaScript, no React, so it can be
// tested with Node: node frontend/scripts/test-markdown.mjs
//
// Tables follow GitHub-flavoured Markdown, the way models write them: the outer pipes are optional ("A | B"), a
// delimiter cell needs one dash ("|-|-|" as well as "|---|:--:|"), and a row ends at a blank line or a line with
// no pipe. A row's cells are fitted to the header (missing ones are empty, extra ones are joined into the last).

const FENCE = /^\s*(```|~~~)\s*([\w+#.-]*)\s*$/;
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const BULLET = /^(\s*)[-*+•]\s+(.*)$/;
const NUMBER = /^(\s*)(\d+)[.)]\s+(.*)$/;
const QUOTE = /^\s*>\s?(.*)$/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const DELIM_CELL = /^\s*:?-+:?\s*$/;

/** The cells of a table line ("| a | b |" or "a | b"); a pipe written as \| stays in its cell. */
export function cells(line) {
  let s = (line || "").trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  const out = [];
  let cur = "";
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
    if (s[i] === "|") { out.push(cur.trim()); cur = ""; continue; }
    cur += s[i];
  }
  out.push(cur.trim());
  return out;
}

const hasPipe = (l) => /(^|[^\\])\|/.test(l || "");

/** A delimiter row: "|---|:--:|", "|-|-|", "--- | ---". */
export function isTableRule(l) {
  if (!l || !hasPipe(l) && !/^\s*:?-+:?\s*$/.test(l)) return false;
  const c = cells(l);
  return c.length >= 1 && c.every((x) => DELIM_CELL.test(x)) && /-/.test(l);
}

/** A header row followed by a delimiter row. GitHub also wants the same number of columns; models sometimes miscount
 *  ("- | - | -" under five headers), so any delimiter row with a pipe will do: the header sets the columns. */
export function startsTable(line, next) {
  if (!hasPipe(line) || !isTableRule(next)) return false;
  return cells(line).length >= 2 && (hasPipe(next) || cells(line).length === cells(next).length);
}

const align = (d) => (/^\s*:-+:\s*$/.test(d) ? "center" : /^\s*-+:\s*$/.test(d) ? "right" : /^\s*:-+\s*$/.test(d) ? "left" : null);

function fit(row, n) {
  if (row.length === n) return row;
  if (row.length < n) return [...row, ...Array(n - row.length).fill("")];
  return [...row.slice(0, n - 1), row.slice(n - 1).join(" | ")];
}

export function parseBlocks(src) {
  const lines = (src || "").replace(/\r/g, "").split("\n");
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    const fence = line.match(FENCE);
    if (fence) {
      const body = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
      const open = i >= lines.length;           // still streaming: no closing fence yet
      if (!open) i++;
      blocks.push({ type: "code", lang: fence[2].toLowerCase(), code: body.join("\n"), open });
      continue;
    }
    const h = line.match(HEADING);
    if (h) { blocks.push({ type: "h", level: Math.min(h[1].length + 1, 5), text: h[2] }); i++; continue; }
    if (RULE.test(line) && !startsTable(line, lines[i + 1])) { blocks.push({ type: "hr" }); i++; continue; }
    if (startsTable(line, lines[i + 1])) {
      const head = cells(line);
      const aligns = cells(lines[i + 1]).map(align);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim() && hasPipe(lines[i]) && !isTableRule(lines[i])) {
        rows.push(fit(cells(lines[i++]), head.length));
      }
      blocks.push({ type: "table", head, aligns, rows });
      continue;
    }
    if (QUOTE.test(line)) {
      const body = [];
      while (i < lines.length && QUOTE.test(lines[i])) body.push(lines[i++].match(QUOTE)[1]);
      blocks.push({ type: "quote", text: body.join("\n") });
      continue;
    }
    if (BULLET.test(line) || NUMBER.test(line)) {
      const ordered = !BULLET.test(line);
      const same = ordered ? NUMBER : BULLET;              // a bullet list ends where a numbered list starts
      const items = [];
      while (i < lines.length) {
        const l = lines[i];
        if (startsTable(l, lines[i + 1]) || HEADING.test(l)) break;   // a table or heading right after a list
        const top = l.match(same);
        const nested = /^\s{2,}/.test(l) && (l.match(BULLET) || l.match(NUMBER));
        const m = top || nested;
        if (m) {
          const indent = m[1].length;
          const text = m[3] ?? m[2];
          if (indent >= 2 && items.length) items.at(-1).children.push(text);
          else items.push({ text, start: m[3] !== undefined ? Number(m[2]) : null, children: [] });
          i++;
        } else if (l.trim() && /^\s{2,}/.test(l) && items.length) {     // wrapped continuation line
          items.at(-1).text += " " + l.trim();
          i++;
        } else if (!l.trim() && same.test(lines[i + 1] || "")) {
          i++;                                                         // blank line inside a loose list
        } else break;
      }
      blocks.push({ type: ordered ? "ol" : "ul", items });
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !FENCE.test(lines[i]) && !HEADING.test(lines[i]) &&
           !BULLET.test(lines[i]) && !NUMBER.test(lines[i]) && !QUOTE.test(lines[i]) &&
           !startsTable(lines[i], lines[i + 1])) {
      para.push(lines[i++]);
    }
    if (para.length) blocks.push({ type: "p", text: para.join("\n") });
    else { blocks.push({ type: "p", text: lines[i] }); i++; }        // never loop on a line nothing claims
  }
  return blocks;
}
