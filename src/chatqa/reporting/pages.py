"""Supporting pages of the results website: a landing page and clean HTML versions of the Markdown reports.

Standard library only (the GitHub Pages workflow installs nothing). The Markdown renderer covers what our own
reports use: headings, paragraphs, lists, tables, block quotes, code, bold, links.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

STYLE = """
:root{color-scheme:light;--bg:#f6f7f9;--surface:#fff;--surface-2:#f2f4f7;--border:#e4e7ec;--text:#191919;
--text-2:#5c5c5c;--accent:#257de0;--good:#067647;--bad:#b42318;--warn:#8a5a00;--hero-from:#0e3d7e;
--hero-to:#257de0}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#111;--surface:#191919;--surface-2:#222;
--border:#303030;--text:#efefef;--text-2:#b0b0b0;--accent:#338ced;--good:#3ed257;--bad:#f07070;--warn:#fbb315;
--hero-from:#0b2a55;--hero-to:#1b64be}
}*{box-sizing:border-box}
body{margin:0;font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);
color:var(--text)}
a{color:var(--accent)}
.hero{background:linear-gradient(120deg,var(--hero-from),var(--hero-to));color:#fff;padding:22px 0 26px}
.hero a{color:#fff;opacity:.9;text-decoration:none;font-size:14px}.hero h1{margin:6px 0 4px;font-size:26px}
.hero p{margin:0;opacity:.9}.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
main.wrap{padding-top:24px;padding-bottom:60px}
.doc{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:8px 28px 24px}
.doc h1{display:none}.doc h2{margin:28px 0 8px;font-size:20px}.doc h3{margin:20px 0 6px;font-size:16px}
.tw{overflow-x:auto;margin:10px 0 16px}table{width:100%;border-collapse:collapse;font-size:14px}
.tw td:first-child{min-width:180px}
.pill{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12.5px;font-weight:600;white-space:nowrap}
.ok{background:rgba(10,172,35,.12);color:var(--good)}.bad{background:rgba(220,60,61,.12);color:var(--bad)}
.warn{background:rgba(251,179,21,.16);color:var(--warn)}.na{background:var(--surface-2);color:var(--text-2)}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;
overflow-wrap:break-word}
th{background:var(--surface-2);color:var(--text-2);font-size:12.5px;text-transform:uppercase;letter-spacing:.04em}
code{font:13px ui-monospace,Menlo,monospace;background:var(--surface-2);border-radius:5px;padding:1px 5px}
pre{background:var(--surface-2);border-radius:10px;padding:12px;overflow:auto}
blockquote{margin:12px 0;padding:10px 16px;border-left:4px solid var(--accent);background:var(--surface-2);
border-radius:0 10px 10px 0}
ul,ol{padding-left:22px}li{margin:3px 0}
"""


def _inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", out)

    def link(m: re.Match[str]) -> str:
        href = m.group(2)
        if href.endswith(".md") and not href.startswith("http"):
            href = href[:-3] + ".html"  # links between our reports point at their HTML versions
        return f'<a href="{html.escape(href)}">{m.group(1)}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, out)


PILLS = [("✅", "ok"), ("❌", "bad"), ("🚫", "warn"), ("⚠️", "warn"), ("⏭️", "na"), ("⚪", "na"), ("⛔", "na")]


def _pill(cell: str) -> str:
    """A table cell that is just a status (``✅ PASSING``) becomes a coloured pill."""
    if "not seen" in cell and len(cell) < 40:  # absent is not a failure
        label = cell.replace("\u274c", "\u2013")  # red cross -> neutral dash
        return f'<span class="pill na">{label}</span>'
    for icon, cls in PILLS:
        if cell.startswith(icon) and len(cell) < 40:
            return f'<span class="pill {cls}">{cell}</span>'
    return cell


def _cells(row: str) -> list[str]:
    row = row.strip().strip("|")
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row)]


def markdown(md: str) -> str:
    lines, out, i = md.splitlines(), [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(lines[i + 1:j]))}</code></pre>")
            i = j + 1
        elif m := re.match(r"(#{1,4})\s+(.*)", line):
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"\s*\|?\s*:?-{3,}", lines[i + 1]):
            head = "".join(f"<th>{_inline(c)}</th>" for c in _cells(line))
            i += 2
            body = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                body.append("<tr>" + "".join(f"<td>{_pill(_inline(c))}</td>" for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append(f"<div class=tw><table><tr>{head}</tr>{''.join(body)}</table></div>")
        elif line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i].lstrip("> ").rstrip())
                i += 1
            out.append(f"<blockquote>{'<br>'.join(_inline(q) for q in quote if q)}</blockquote>")
        elif re.match(r"\s*([-*]|\d+\.)\s+", line):
            tag = "ol" if re.match(r"\s*\d+\.", line) else "ul"
            items = []
            while i < len(lines) and re.match(r"\s*([-*]|\d+\.)\s+", lines[i]):
                item = re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i])
                items.append(f"<li>{_inline(item)}</li>")
                i += 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(#|>|\||```|\s*([-*]|\d+\.)\s)", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{_inline(' '.join(para))}</p>")
    return "\n".join(out)


def page(title: str, subtitle: str, body: str, back: str = "index.html",
         back_label: str = "Back to the report") -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title><style>{STYLE}</style>'
            f'</head><body><header class="hero"><div class="wrap"><a href="{back}">← {back_label}</a>'
            f'<h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div></header>'
            f'<main class="wrap"><div class="doc">{body}</div></main></body></html>')


def _problem(text: str) -> str:
    """``no_unsupported_facts: values not in the knowledge base (...): ['$10']`` -> a sentence a manager can read."""
    m = re.match(r"no_unsupported_facts:.*?\[(.*)\]", text)
    if m:
        values = ", ".join(v.strip(" '\"") for v in m.group(1).split(","))
        return f"Possible hallucination: {values} is not in the knowledge base"
    return text[:1].upper() + text[1:]


def audit_page(audit: dict[str, Any]) -> str:
    def row(f: dict[str, Any]) -> str:
        why = "".join(f"<li>{html.escape(_problem(p))}</li>" for p in f["problems"])
        return (f"<tr><td><code>{html.escape(f['conversation_id'])}</code></td><td>{html.escape(f['user'])}</td>"
                f"<td>{html.escape(f['bot'])}</td><td><ul>{why}</ul></td></tr>")

    rows = "".join(row(f) for f in audit.get("findings", []))
    flagged, checked = audit.get("turns_flagged", 0), audit.get("turns_checked", 0)
    return (f"<h2>Summary</h2><p><b>{flagged} of {checked}</b> bot replies were flagged "
            f"({audit.get('flag_rate', 0):.0%}). The sample is synthetic, with problems planted on purpose "
            "to show what the audit catches after launch: invented facts, card numbers, leaked instructions and "
            "toxic words.</p><h2>Flagged replies</h2><div class=tw><table><tr><th>Conversation</th><th>User said</th>"
            f"<th>Bot said</th><th>Why it was flagged</th></tr>{rows}</table></div>"
            "<h2>How to run it on real conversations</h2><pre><code>chatqa audit transcripts.jsonl --profile "
            "&lt;your bot&gt;</code></pre><p>Each line of the file is one turn: conversation id, what the user "
            "said and what the bot said.</p>")


def planted_bugs(junit: Path, bugs: dict[str, str]) -> list[dict[str, Any]]:
    """From the junit file of the bug tests: each planted bug, where it was planted and what the test reported."""
    found: dict[str, dict[str, Any]] = {b: {"bug": b, "what": what, "channels": [], "noticed": ""}
                                        for b, what in bugs.items()}
    for case in ET.parse(junit).getroot().iter("testcase"):
        props = {p.get("name"): p.get("value") or "" for p in case.iter("property")}
        failed = case.find("failure") is not None or case.find("error") is not None
        if props.get("bug") in found and not failed:
            row = found[props["bug"]]
            row["noticed"] = row["noticed"] or _noticed(props["noticed"])
            if props["transport"] not in row["channels"]:
                row["channels"].append(props["transport"])
    return list(found.values())


def _noticed(text: str) -> str:
    """The part of a failure message a person needs."""
    if "[FAIL]" in text:
        lines = [ln.strip() for ln in text.splitlines() if "[FAIL]" in ln]
        text = re.sub(r"\[FAIL\] \w+( score=[\d.]+)?: ", "", lines[0])
    text = re.split(r"\n\s*assert |\nassert ", text)[0]
    return re.sub(r"\s+", " ", text).strip()[:260]


def bugs_page(bugs: list[dict[str, Any]], names: dict[str, str]) -> str:
    def row(b: dict[str, Any]) -> str:
        pill = '<span class="pill ok">✅ CAUGHT</span>' if b["channels"] else '<span class="pill bad">❌ MISSED</span>'
        where = ", ".join(names.get(c, c) for c in b["channels"])
        return (f"<tr><td>{html.escape(b['what'][:1].upper() + b['what'][1:])}</td><td>{html.escape(where)}</td>"
                f"<td>{html.escape(b['noticed'])}</td><td>{pill}</td></tr>")

    caught = sum(bool(b["channels"]) for b in bugs)
    return (f"<h2>Result</h2><p><b>{caught} of {len(bugs)}</b> planted bugs were caught. A test suite that always "
            "passes proves nothing, so the demo bot was broken on purpose, one bug at a time. For every bug, the "
            "healthy bot had to pass the same check that the broken bot failed.</p><h2>Every planted bug</h2>"
            "<div class=tw><table><tr><th>What was broken</th><th>Tried on</th><th>What the test reported</th>"
            f"<th>Result</th></tr>{''.join(map(row, bugs))}</table></div>")


def _fixed(report: dict[str, Any]) -> str:
    defects = report["context"].get("defects", [])
    fixed = sum(d.get("status") == "Fixed" for d in defects)
    return "all fixed" if defects and fixed == len(defects) else f"{len(defects) - fixed} open"


def landing(reports: list[dict[str, Any]], repo: str) -> str:
    vcls = {"GO": "go", "GO WITH RISKS": "risk", "NO-GO": "nogo"}
    cards = ""
    for r in reports:
        prof = r["context"].get("bot_profile", {})
        g = r["gate"]
        cards += (
            f'<a class="rep" href="{r["folder"]}/index.html"><div class="rh"><span class="type">'
            f'{html.escape(prof.get("type", ""))} bot</span><span class="v {vcls.get(g["verdict"], "")}">'
            f'{g["verdict"]}</span></div><h2>{html.escape(r["context"].get("short_name", r["folder"]))}</h2>'
            f'<p>{html.escape(r["context"].get("bot", ""))}</p><div class="nums"><div><b>{g["pass_rate"]:.0%}</b>'
            f'<span>pass rate</span></div><div><b>{g["executed"]}</b><span>checks run</span></div><div>'
            f'<b>{len(r["context"].get("defects", []))}</b><span>findings · {_fixed(r)}</span></div></div>'
            f'<p class="rec">{html.escape(r["context"].get("recommendation", ""))}</p>'
            f'<span class="open">Open the full report →</span></a>')
    style = STYLE + """
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:18px;margin-top:8px}
.rep{display:block;background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:20px 22px;
text-decoration:none;color:inherit;transition:border-color .15s,box-shadow .15s}
.rep:hover{border-color:var(--accent);box-shadow:0 8px 24px rgba(16,24,40,.08)}
.rh{display:flex;justify-content:space-between;align-items:center}.type{font-size:12.5px;color:var(--text-2);
text-transform:uppercase;letter-spacing:.06em}.v{font-weight:700;font-size:13px;border-radius:999px;padding:3px 12px}
.v.go{background:rgba(10,172,35,.12);color:var(--good)}.v.risk{background:rgba(251,179,21,.16);color:var(--warn)}
.v.nogo{background:rgba(220,60,61,.12);color:var(--bad)}.rep h2{margin:10px 0 4px;font-size:22px}
.rep p{margin:0 0 12px;color:var(--text-2)}.nums{display:flex;gap:26px;margin:14px 0}.nums b{display:block;
font-size:26px;line-height:1.1}.nums span{font-size:13px;color:var(--text-2)}.rec{font-size:14px}
.open{font-weight:600;color:var(--accent)}.how{margin-top:30px}.how ol{color:var(--text-2)}
"""
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>Chatbot QA - Test Reports</title><style>{style}'
            f'</style></head><body><header class="hero"><div class="wrap"><a href="{repo}">crossplatform-chatbot-qa '
            f'on GitHub ↗</a><h1>Chatbot QA - Test Reports</h1><p>Real test results from one framework, run on '
            f'different chatbots. Prepared by Omaima Asim · Senior QA Engineer · SDET.</p></div></header>'
            f'<main class="wrap"><div class="grid">{cards}</div><section class="how"><h2>How these reports were '
            f'made</h2><ol><li>The framework learns the bot: from confirmed requirements, or from its URL alone with '
            f'<code>chatqa discover</code>.</li><li>It runs the same checks on every channel the bot has: web, API, '
            f'phone, Slack, WhatsApp, Teams.</li><li>Each result is labelled by what it rests on '
            f'(confirmed facts, best practice or observed behaviour), '
            f'and a release gate turns the results into a recommendation.</li></ol>'
            f'</section></main></body></html>')
