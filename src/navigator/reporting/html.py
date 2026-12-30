"""Einfache Umwandlung der Markdown-Berichte in lesbares HTML (ohne Zusatzbibliothek)."""

from __future__ import annotations

import html
import re

STYLE = """
body{font-family:system-ui,"Segoe UI",sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;
line-height:1.5;color:#1f2328;background:#fff}
h1{font-size:1.6rem}h2{font-size:1.2rem;margin-top:2rem;border-bottom:1px solid #d0d7de}
table{border-collapse:collapse;font-size:.9rem;margin:.8rem 0;display:block;overflow-x:auto}
th,td{border-bottom:1px solid #e3e6ea;padding:.35rem .6rem;text-align:left;vertical-align:top}
th{background:#f6f8fa}td.num,th.num{text-align:right;white-space:nowrap}
blockquote{border-left:4px solid #c9510c;margin:1rem 0;padding:.4rem 1rem;background:#fff6ee}
.gruen{color:#1a7f37;font-weight:600}.rot{color:#b42318;font-weight:600}.gelb{color:#8a6100}
code{background:#f3f4f6;padding:0 .25rem}
@media print{@page{size:A4;margin:15mm}body{max-width:none;margin:0;padding:0;font-size:9.5pt}
table{display:table;width:100%;font-size:8pt;overflow:visible}thead{display:table-header-group}
tr,blockquote{break-inside:avoid}thead,tbody tr:first-child{break-after:avoid}
h2{break-after:avoid;margin-top:1.2rem}
th,.gruen,.rot,.gelb{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""
_NUMBER = re.compile(r"^[−+-]?[\d.]*\d(,\d+)?( %)?$")


def _inline(text: str) -> str:
    out = html.escape(text.replace("\\|", "|"), quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", out)


def _cell(text: str, tag: str) -> str:
    value = text.strip()
    if tag == "td" and value.split(" ")[0] in ("grün", "gelb", "rot"):
        return f'<td class="{value.split(" ")[0].replace("ü", "ue")}">{_inline(value)}</td>'
    numeric = ' class="num"' if tag == "td" and _NUMBER.match(value) else ""
    return f"<{tag}{numeric}>{_inline(value)}</{tag}>"


def _table(rows: list[str]) -> str:
    cells = [re.split(r"(?<!\\)\|", r.strip())[1:-1] for r in rows]
    head = "".join(_cell(c, "th") for c in cells[0])
    body = "".join("<tr>" + "".join(_cell(c, "td") for c in r) + "</tr>" for r in cells[2:])
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(markdown: str, title: str, before: str = "") -> str:
    """Ganze Seite aus dem Markdown der Berichte; ``before`` ist fertiges HTML (z. B. SVG)."""
    parts: list[str] = []
    for block in re.split(r"\n\s*\n", markdown):
        # Überschriften, Tabellen und Listen können ohne Leerzeile aneinandergrenzen
        lines = [line for line in block.splitlines() if line.strip()]
        i = 0
        while i < len(lines):
            line = lines[i]
            kind = line[0]
            j = i + 1
            if kind in "|->":
                while j < len(lines) and lines[j][0] == kind:
                    j += 1
            chunk = lines[i:j]
            if match := re.match(r"(#{1,4}) (.*)", line):
                level = len(match.group(1))
                parts.append(f"<h{level}>{_inline(match.group(2))}</h{level}>")
            elif kind == "|" and len(chunk) >= 2:
                parts.append(_table(chunk))
            elif line.startswith("- "):
                items = "".join(f"<li>{_inline(c[2:])}</li>" for c in chunk)
                parts.append(f"<ul>{items}</ul>")
            elif kind == ">":
                parts.append(f"<blockquote>{_inline(' '.join(c[1:] for c in chunk))}</blockquote>")
            else:
                parts.append(f"<p>{_inline(line)}</p>")
            i = j
    return (
        "<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width'>"
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head>"
        f"<body>{before}{''.join(parts)}</body></html>"
    )
