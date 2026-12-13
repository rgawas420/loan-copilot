"""Admin > SEO stage 2: page sections an admin rewrites (SEO_ADMIN_PROMPT.md).

Pages mark the sections that hold only words with <Editable> (frontend/src/marketplace/seoContent.jsx):
    <section data-seo-block="blp-documents" data-seo-label="Documents required ..." class="pl-section">...</section>
and the intro paragraph under the H1 with <Intro>: <p data-seo-text="intro">...</p>.

An admin writes a section as plain text with a little formatting ("section text"):
    ### Subheading                     a smaller heading
    a line of text                     a paragraph (lines next to each other join; an empty line ends it)
    - item                             a bullet list
    1. step                            a numbered list
    - **Term:** explanation            a term list (every item of the list starts with **Term:**)
    | Head | Head |                    a table: the first row is the header, a |---| row under it is optional;
    | Row  | Cell |                    the first cell of each row is the row's heading
    > text                             a note (smaller, boxed)
    **bold**  [link text](https://...)  inside any line; links: https://, a path on this site (/...) or #anchor
to_html() turns it into HTML with the same classes the code's components use (so the page's styles apply) and
escapes every character an admin typed: the HTML is made here, never taken from the browser. to_text() turns the
code's HTML back into section text, so the editor starts from what the page shows.
"""
import html
import re
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

MAX_TEXT = 20000
MAX_ARTICLE = 60000
_LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_TERM = re.compile(r"^\*\*(.+?):\*\*\s*(.*)$")
_SAFE_HREF = re.compile(r"^(https://[^\s\"'<>]+|/(?!/)[^\s\"'<>]*|#[\w-]+)$")


class BlockError(ValueError):
    pass


# ------------------------------------------------------------------ section text -> HTML
def _inline(text: str) -> str:
    """Escaped text with **bold** and [links](...)."""
    out, pos = [], 0
    for m in _LINK.finditer(text):
        out.append(_bold(text[pos:m.start()]))
        label, href = m.group(1), m.group(2)
        if not _SAFE_HREF.match(href):
            raise BlockError(f"The link \"{label}\" must start with https://, / or #.")
        out.append(f'<a href="{html.escape(href, quote=True)}">{_bold(label)}</a>')
        pos = m.end()
    out.append(_bold(text[pos:]))
    return "".join(out)


def _bold(text: str) -> str:
    return _BOLD.sub(lambda m: f"<strong>{m.group(1)}</strong>", html.escape(text, quote=False))


def _cells(line: str) -> List[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def _table(rows: List[List[str]], caption: str) -> str:
    if len(rows) < 2:
        raise BlockError("A table needs a header row and at least one row.")
    head, body = rows[0], rows[1:]
    width = len(head)
    if any(len(r) != width for r in body):
        raise BlockError(f"Every row of the table \"{' | '.join(head)}\" needs {width} cells.")
    cls = "blp-table blp-table-wide" if width > 2 else "blp-table"
    th = "".join(f'<th scope="col">{_inline(c)}</th>' for c in head)
    trs = "".join("<tr>" + f'<th scope="row">{_inline(r[0])}</th>' + "".join(f"<td>{_inline(c)}</td>" for c in r[1:]) + "</tr>"
                  for r in body)
    return (f'<div class="{cls}" role="region" aria-label="{html.escape(caption, quote=True)}" tabindex="0">'
            f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>")


def to_html(title: str, text: str) -> str:
    """The section's HTML: its <h2> title, then the formatted text."""
    title = " ".join((title or "").split())
    if not title:
        raise BlockError("A section needs a heading.")
    if len(text or "") > MAX_TEXT:
        raise BlockError(f"A section can have {MAX_TEXT} characters.")
    return f"<h2>{_inline(title)}</h2>" + "".join(html_part for _, html_part in _render(text, title))


def article_html(text: str, caption: str) -> str:
    """A Learn article's body: `## Heading` lines start sections (<section><h2>...</h2>...</section>), as the code's
    articles are laid out (Learn.jsx). Text before the first heading is a section without one."""
    if len(text or "") > MAX_ARTICLE:
        raise BlockError(f"An article can have {MAX_ARTICLE} characters.")
    sections: List[List[str]] = []
    for kind, part in _render(text, caption, h2=True):
        if kind == "h2" or not sections:
            sections.append([])
        sections[-1].append(part)
    if not sections:
        raise BlockError("The article has no text.")
    return "".join("<section>" + "".join(parts) + "</section>" for parts in sections)


def _render(text: str, caption: str, h2: bool = False) -> List[Tuple[str, str]]:
    """(kind, HTML) for each paragraph, list, table ... of the text. h2: `## ` lines are section headings."""
    out: List[Tuple[str, str]] = []
    lines = (text or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if h2 and line.startswith("## "):
            out.append(("h2", f"<h2>{_inline(line[3:].strip())}</h2>"))
            i += 1
        elif line.startswith("### "):
            out.append(("h3", f"<h3>{_inline(line[4:].strip())}</h3>"))
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = _cells(lines[i])
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            out.append(("table", _table(rows, caption)))
        elif line.startswith("> "):
            out.append(("note", f'<p class="blp-note">{_inline(line[2:].strip())}</p>'))
            i += 1
        elif re.match(r"^(- |\d+\. )", line):
            numbered = not line.startswith("- ")
            items = []
            while i < len(lines) and re.match(r"^\d+\. " if numbered else r"^- ", lines[i].strip()):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i].strip()).strip())
                i += 1
            terms = [_TERM.match(x) for x in items]
            if not numbered and all(terms):
                out.append(("terms", '<dl class="blp-terms">' + "".join(
                    f"<div><dt>{_inline(m.group(1))}</dt><dd>{_inline(m.group(2))}</dd></div>" for m in terms) + "</dl>"))
            else:
                tag = "ol" if numbered else "ul"
                out.append((tag, f"<{tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{tag}>"))
        else:
            para = [line]                             # always takes this line (in a section "## " is plain text)
            i += 1
            stop = r"^(## |### |\||> |- |\d+\. )" if h2 else r"^(### |\||> |- |\d+\. )"
            while i < len(lines) and lines[i].strip() and not re.match(stop, lines[i].strip()):
                para.append(lines[i].strip())
                i += 1
            out.append(("p", f"<p>{_inline(' '.join(para))}</p>"))
    return out


# ------------------------------------------------------------------ the code's HTML -> section text
def _md_escape_cell(s: str) -> str:
    return s.replace("|", "\\|")


class _ToText(HTMLParser):
    """The code's section HTML as section text (title separately). Elements it does not know keep their text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.out: List[str] = []
        self.buf: Optional[List[str]] = None          # the inline text being collected
        self.kind = ""                                # what the buffer is for
        self.lists: List[str] = []                    # ul / ol / dl, innermost last
        self.term = ""
        self.row: List[str] = []
        self.rows: List[List[str]] = []
        self.href: List[Optional[str]] = []
        self.skip = 0                                 # inside aria-hidden decoration

    def _start(self, kind):
        self.buf, self.kind = [], kind

    def _text(self) -> str:
        return " ".join("".join(self.buf or []).split()).replace(" ](", "](").replace("[ ", "[")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("aria-hidden") == "true" and tag == "span":
            self.skip += 1                            # decoration such as the arrow after a link
            return
        if tag == "h2":
            self._start("h2")
        elif tag == "h3":
            self._start("h3")
        elif tag == "p" and not self.lists:
            self._start("note" if "blp-note" in (a.get("class") or "") else "p")
        elif tag in ("ul", "ol", "dl"):
            self.lists.append(tag)
        elif tag in ("li", "dt", "dd"):
            self._start(tag)
        elif tag == "table":
            self.rows = []
        elif tag == "tr":
            self.row = []
        elif tag in ("th", "td"):
            self._start("cell")
        elif tag == "strong" and self.buf is not None:
            self.buf.append("**")
        elif tag == "a" and self.buf is not None:
            self.href.append(a.get("href"))
            self.buf.append("[")

    def handle_endtag(self, tag):
        if tag == "span" and self.skip:
            self.skip -= 1
            return
        if self.buf is None and tag not in ("ul", "ol", "dl", "table", "tr"):
            return
        if tag == "strong" and self.buf is not None:
            self.buf.append("**")
        elif tag == "a" and self.buf is not None and self.href:
            href = self.href.pop()
            self.buf.append(f"]({href})" if href else "]")
        elif tag == "h2" and self.kind == "h2":
            self.title = self._text().replace("**", "")
            self.buf = None
        elif tag == "h3" and self.kind == "h3":
            self.out.append(f"### {self._text()}")
            self.buf = None
        elif tag == "p" and self.kind in ("p", "note"):
            t = self._text()
            if t:
                self.out.append(("> " if self.kind == "note" else "") + t)
            self.buf = None
        elif tag == "li" and self.kind == "li":
            ordered = bool(self.lists) and self.lists[-1] == "ol"
            self.out.append(("1. " if ordered else "- ") + self._text())     # numbered again in to_text()
            self.buf = None
        elif tag == "dt" and self.kind == "dt":
            self.term = self._text().replace("**", "")
            self.buf = None
        elif tag == "dd" and self.kind == "dd":
            self.out.append(f"- **{self.term}:** {self._text()}")
            self.buf = None
        elif tag in ("th", "td") and self.kind == "cell":
            self.row.append(_md_escape_cell(self._text()))
            self.buf = None
        elif tag == "tr":
            if self.row:
                self.rows.append(self.row)
        elif tag == "table" and self.rows:
            lines = ["| " + " | ".join(r) + " |" for r in self.rows]
            lines.insert(1, "|" + "|".join("---" for _ in self.rows[0]) + "|")
            self.out.append("\n".join(lines))
        elif tag in ("ul", "ol", "dl") and self.lists:
            self.lists.pop()
            self.out.append("")                       # a list ends: an empty line

    def handle_data(self, data):
        if self.buf is not None and not self.skip:
            self.buf.append(data)


def to_text(inner_html: str) -> Tuple[str, str]:
    """(title, section text) for the code's section HTML."""
    p = _ToText()
    p.feed(inner_html)
    p.close()
    blocks, current = [], []
    for line in p.out:
        if line == "":
            if current:
                blocks.append("\n".join(current))
                current = []
            continue
        if re.match(r"^(- |\d+\. )", line):
            current.append(line)                      # list items stay together
        else:
            if current:
                blocks.append("\n".join(current))
                current = []
            blocks.append(line)
    if current:
        blocks.append("\n".join(current))
    # Numbered lists restart at 1 for each list.
    fixed = []
    for b in blocks:
        if re.match(r"^\d+\. ", b):
            # Python 3.11 (production) allows no backslash inside an f-string expression.
            b = "\n".join(str(n) + ". " + re.sub(r"^\d+\. ", "", x) for n, x in enumerate(b.split("\n"), 1))
        fixed.append(b)
    return p.title, "\n\n".join(fixed)


# ------------------------------------------------------------------ finding and replacing in the page HTML
_OPEN = re.compile(r'<(\w+)\s[^>]*data-seo-block="([^"]+)"[^>]*>')


def _close(body: str, tag: str, start: int) -> int:
    """Index of the </tag> that closes the element whose content starts at `start` (-1 when unbalanced)."""
    depth, pos = 1, start
    pattern = re.compile(rf"<{tag}(?=[\s>])|</{tag}>")
    while True:
        m = pattern.search(body, pos)
        if not m:
            return -1
        depth += -1 if m.group(0).startswith("</") else 1
        if depth == 0:
            return m.start()
        pos = m.end()


def find_blocks(body: str) -> Dict[str, str]:
    """Each editable section's inner HTML in a pre-rendered page, by name."""
    found = {}
    for m in _OPEN.finditer(body):
        end = _close(body, m.group(1), m.end())
        if end != -1:
            found[m.group(2)] = body[m.end():end]
    return found


def find_intro(body: str) -> Optional[str]:
    m = re.search(r'<p data-seo-text="intro"[^>]*>(.*?)</p>', body, re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).split()) if m else None


def apply(body: str, blocks: Optional[dict], texts: Optional[dict]) -> str:
    """The pre-rendered page with an admin's sections and intro in place of the code's (as <Editable> and <Intro>)."""
    for name, block in (blocks or {}).items():
        for m in _OPEN.finditer(body):
            if m.group(2) == name:
                end = _close(body, m.group(1), m.end())
                if end != -1:
                    body = body[:m.end()] + block["html"] + body[end:]
                break
    intro = (texts or {}).get("intro")
    if intro:
        body = re.sub(r'(<p data-seo-text="intro"[^>]*>)(.*?)(</p>)',
                      lambda m: m.group(1) + html.escape(intro, quote=False) + m.group(3), body, count=1, flags=re.S)
    return body
