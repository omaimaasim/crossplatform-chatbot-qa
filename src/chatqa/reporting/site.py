"""Build a small static website from a results folder, for GitHub Pages.

``python -m chatqa.reporting.site --src docs/sample-results --out _site`` writes ``index.html`` with the
headline numbers and links to every dashboard, the coverage report, the test catalog and the audit.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from pathlib import Path

LINKS = [
    ("coverage.html", "Coverage report", "Requirements traceability and OWASP LLM Top 10"),
    ("test-catalog.md", "Test catalog", "Every test case with steps, expected result and last result"),
    ("test-catalog.csv", "Test catalog (CSV)", "Opens in Excel; ready for TestRail import"),
    ("audit.md", "Conversation audit", "Real-conversation check on synthetic sample turns"),
    ("discovery-report.md", "Discovery report", "What `chatqa discover` learned from the bot's URL alone"),
]


def _cards(src: Path) -> str:
    out = ""
    for f in sorted(src.glob("*-summary.json")):
        t = json.loads(f.read_text(encoding="utf-8"))["totals"]
        name = f.name.removesuffix("-summary.json")
        dash = f"{name}-dashboard.html"
        rate = f"{t['pass_rate']:.0%}" if t.get("pass_rate") is not None else "-"
        out += (f"<a class='card' href='{dash}'><span>{html.escape(name.upper())}</span><b>{rate}</b>"
                f"<small>{t['passed']} passed · {t['failed']} failed · {t['skipped']} skipped</small></a>")
    return out


def _coverage_line(src: Path) -> str:
    md = src / "coverage.md"
    if not md.exists():
        return ""
    bullets = re.findall(r"^- \*\*(.+?)\*\*", md.read_text(encoding="utf-8"), re.M)
    return "".join(f"<li>{html.escape(b)}</li>" for b in bullets[:2])


def build(src: Path, out: Path, title: str = "Chatbot QA results") -> Path:
    out.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        if f.is_file() and f.name != "README.md":
            shutil.copy2(f, out / f.name)
    links = "".join(f"<li><a href='{href}'>{label}</a> - {html.escape(desc)}</li>"
                    for href, label, desc in LINKS if (out / href).exists())
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
.cards{{display:flex;gap:1rem;flex-wrap:wrap;margin:1.5rem 0}}.card{{border:1px solid #d0d5dd;border-radius:12px;
padding:1rem 1.25rem;min-width:12rem;text-decoration:none;color:inherit}}.card:hover{{border-color:#12b76a}}
.card span{{display:block;color:#555;font-size:.85rem}}.card b{{font-size:2rem;color:#067647}}
.card small{{display:block;color:#555}}li{{margin:.4rem 0}}</style></head><body>
<h1>{html.escape(title)}</h1>
<p>Real results from the <a href="https://github.com/omaimaasim/crossplatform-chatbot-qa">crossplatform-chatbot-qa</a>
framework, run against its bundled demo bot. Click a card for the full dashboard.</p>
<div class="cards">{_cards(out)}</div><ul>{_coverage_line(out)}</ul>
<h2>Reports</h2><ul>{links}</ul></body></html>"""
    index = out / "index.html"
    index.write_text(page, encoding="utf-8")
    return index


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, default=Path("docs/sample-results"))
    ap.add_argument("--out", type=Path, default=Path("_site"))
    args = ap.parse_args()
    print(build(args.src, args.out))


if __name__ == "__main__":
    main()
