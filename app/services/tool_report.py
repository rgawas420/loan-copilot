"""Tools > Calculators as a PDF (POST /api/tools/calc/{tool}/pdf): the calculator's result (app/rag/tools_calc.py)
in Document Chat's report frame (app/services/doc_chat_report.py: the same fonts, logo, header and footer), with its
own tagline and footer. Built from the figures the code computed; nothing is written by a model."""
import re
import secrets
from datetime import datetime
from html import escape
from typing import Tuple

from app.rag.rules import rupees
from app.services import doc_chat_report as R

TAGLINE = "Tools | Loan calculator"
FOOTER = "9paisa.com  |  Calculated by code from the figures entered  |  Indicative only  |  Not a loan offer"


def _table(rows, head=None, cls="") -> str:
    out = [f'<table class="{cls}">' if cls else "<table>"]
    if head:
        out.append("<tr>" + "".join(f"<th>{escape(h)}</th>" for h in head) + "</tr>")
    for row in rows:
        k, *rest = row
        out.append(f'<tr><td class="k">{escape(str(k))}</td>' + "".join(f"<td>{escape(str(v))}</td>" for v in rest)
                   + "</tr>")
    return "".join(out + ["</table>"])


def body(r: dict) -> str:
    h = [f"<h1>{escape(r['title'])}</h1>",
         f'<p class="question">{escape(r["headline"]["label"])}: <b>{escape(r["headline"]["text"])}</b></p>',
         "<h2>Result</h2>", _table(r["rows"])]
    for s in r["sections"]:
        h += [f"<h2>{escape(s['title'])}</h2>", _table(s["rows"])]
    yearly = (r.get("extra") or {}).get("yearly")
    if yearly:
        h += ["<h2>Repayment schedule by year</h2>",
              _table([[f"Year {y['year']}", rupees(y["emi"]), rupees(y["principal"]), rupees(y["interest"]),
                       rupees(y["balance"])] for y in yearly],
                     head=["Year", "Paid", "Principal", "Interest", "Balance at year end"], cls="sm")]
    h += ["<h2>How it is worked out</h2>", f"<p>{escape(r['formula'])}</p>"]
    if r["assumptions"]:
        h += ["<h3>Assumptions</h3>", "<ul>" + "".join(f"<li>{escape(a)}</li>" for a in r["assumptions"]) + "</ul>"]
    if r["warnings"]:
        h.append('<div class="flag">' + "<br/>".join(escape(w) for w in r["warnings"]) + "</div>")
    h.append(f'<p class="important">{escape(r["disclaimer"])} Figures are worked out by 9paisa Loan Copilot from the '
             "inputs entered; check them with the lender's own sheet before quoting them to a customer.</p>")
    return "".join(h)


def build(r: dict) -> Tuple[bytes, str]:
    """(PDF bytes, file name) for one calculator result."""
    now = datetime.now(R.IST)
    report_id = f"9P-TL-{now:%y%m%d}-{secrets.token_hex(3).upper()}"
    pdf = R.render(body(r), r["title"], report_id, f"Prepared {now:%d %b %Y}", tagline=TAGLINE, footer=FOOTER,
                   creator="9paisa Tools")
    name = re.sub(r"[^A-Za-z0-9]+", "-", r["title"]).strip("-")
    return pdf, f"9paisa-{name}-{now:%Y-%m-%d}.pdf"
