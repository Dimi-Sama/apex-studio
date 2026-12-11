#!/usr/bin/env python3
"""Write docs/index.html from TUTO_Apex_Studio.md: one offline page, no dependency.

Reads only the Markdown the tutorial uses: headings, paragraphs, lists, tables,
images, links, bold, italics, code and rules.
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STYLE = """
:root{color-scheme:light dark;--bg:#fafafa;--fg:#1c1c1e;--soft:#5f6368;--line:#dcdcde;--card:#fff;--link:#0b63c4}
@media(prefers-color-scheme:dark){:root{--bg:#151517;--fg:#e6e6e8;--soft:#9a9aa0;--line:#333338;--card:#1e1e21;
--link:#6cb2ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,sans-serif}
nav{position:fixed;inset:0 auto 0 0;width:17rem;overflow:auto;padding:1rem;border-right:1px solid var(--line)}
nav a{display:block;padding:.15rem 0;font-size:.9rem;color:var(--soft);text-decoration:none}
nav a:hover{color:var(--link)}
main{margin-left:17rem;max-width:62rem;padding:2rem 2.5rem 6rem}
@media(max-width:60rem){nav{position:static;width:auto;border:0}main{margin:0;padding:1rem}}
a{color:var(--link)}
h2{margin-top:3rem;border-bottom:1px solid var(--line);padding-bottom:.3rem}
img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:6px;display:block;margin:.8rem 0}
img.panel{max-width:min(100%,356px)}
table{border-collapse:collapse;display:block;overflow-x:auto}
th,td{border:1px solid var(--line);padding:.35rem .7rem;text-align:left}
th{background:var(--card)}
code{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:0 .3em;font-size:.9em}
"""


def slug(text):
    return re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")


def image(match):
    alt, source = match.group(1), match.group(2).removeprefix("docs/")
    kind = ' class="panel"' if source.startswith("images/p_") else ""
    return f'<img{kind} src="{source}" alt="{alt}" loading="lazy">'


def inline(text):
    parts = text.split("`")
    for i, part in enumerate(parts):
        part = html.escape(part, quote=False)
        if i % 2:
            parts[i] = f"<code>{part}</code>"
            continue
        part = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", image, part)
        part = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', part)
        part = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", part)
        parts[i] = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", part)
    return "".join(parts)


def blocks(lines):
    out, toc, i = [], [], 0
    item = re.compile(r"^(- |\d+\. )")
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            text = line[level:].strip()
            if level == 2:
                toc.append((slug(text), text))
            out.append(f'<h{level} id="{slug(text)}">{inline(text)}</h{level}>')
            i += 1
        elif line.strip() == "---":
            out.append("<hr>")
            i += 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            head, *body = rows
            out.append("<table><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</table>")
        elif item.match(line):
            tag = "ul" if line.startswith("-") else "ol"
            start = "" if tag == "ul" else f' start="{line.split(".")[0]}"'
            entries = []
            while i < len(lines) and (item.match(lines[i]) or lines[i].startswith("   ")):
                if item.match(lines[i]):
                    entries.append(item.sub("", lines[i]))
                else:
                    entries[-1] += " " + lines[i].strip()
                i += 1
            out.append(f"<{tag}{start}>" + "".join(f"<li>{inline(e)}</li>" for e in entries) + f"</{tag}>")
        elif line.startswith("!["):
            out.append(inline(line))
            i += 1
        else:
            text = []
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||!\[|- |\d+\. |---)", lines[i]):
                text.append(lines[i].strip())
                i += 1
            if not text:
                text, i = [line.strip()], i + 1
            out.append(f"<p>{inline(' '.join(text))}</p>")
    return out, toc


def main():
    source = (ROOT / "TUTO_Apex_Studio.md").read_text("utf-8")
    body, toc = blocks(source.splitlines())
    nav = "".join(f'<a href="#{anchor}">{html.escape(text)}</a>' for anchor, text in toc)
    page = (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Apex Studio : le tutoriel</title><style>{STYLE}</style></head><body>"
            f"<nav>{nav}</nav><main>{''.join(body)}</main></body></html>\n")
    (ROOT / "docs" / "index.html").write_text(page, "utf-8")
    missing = [s for s in re.findall(r'<img[^>]+src="([^"]+)"', page) if not (ROOT / "docs" / s).is_file()]
    anchors = set(re.findall(r' id="([^"]+)"', page))
    broken = [a for a in re.findall(r'href="#([^"]+)"', page) if a not in anchors]
    print(f"docs/index.html: {len(toc)} sections, missing pictures: {missing}, broken links: {broken}")
    return 1 if missing or broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
