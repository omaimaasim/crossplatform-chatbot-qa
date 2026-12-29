"""``chatqa`` command line: run suites, create profiles, guard private data, start the mock bot."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from chatqa.config.profile import candidate_dirs, load_profile
from chatqa.config.settings import PROJECT_ROOT, Settings, get_settings

app = typer.Typer(help="crossplatform-chatbot-qa - one chatbot test, many platforms.", no_args_is_help=True)
console = Console()

SUITES = {
    "smoke": "smoke", "regression": "regression", "sanity": "sanity", "functional": "functional", "nlu": "nlu",
    "llm": "llm_quality", "security": "security", "ui": "ui", "visual": "visual", "a11y": "accessibility",
    "performance": "performance", "network": "network", "mobile": "mobile", "compatibility": "compatibility",
    "api": "api", "localization": "localization", "privacy": "privacy", "analytics": "analytics",
    "best_practice": "best_practice",
}


@app.command()
def run(
    platform: Annotated[str, typer.Option(help="web | android | ios | api")] = "web",
    profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot",
    transport: Annotated[str | None, typer.Option(
        help="API only: rest | sse | stream | websocket | slack | whatsapp | teams")] = None,
    suite: Annotated[str | None, typer.Option(help=f"one of: {', '.join(SUITES)}")] = None,
    tags: Annotated[str | None, typer.Option(help="raw pytest -m expression, e.g. 'smoke and not visual'")] = None,
    test_id: Annotated[str | None, typer.Option("--id", help="run tests whose name contains this")] = None,
    browser: Annotated[str, typer.Option(help="chromium | firefox | webkit")] = "chromium",
    workers: Annotated[str, typer.Option(help="parallel workers (pytest-xdist), e.g. 4 or auto")] = "1",
    headed: Annotated[bool, typer.Option(help="show the browser")] = False,
    allure: Annotated[bool, typer.Option(help="write Allure results")] = True,
) -> None:
    """Run tests, e.g. ``chatqa run --platform api --suite smoke``."""
    args = [sys.executable, "-m", "pytest", "tests", f"--platform={platform}", f"--profile={profile}",
            f"--browser-name={browser}"]
    marker = " and ".join(f"({m})" for m in [SUITES[suite] if suite else None, tags] if m)
    if marker:
        args += ["-m", marker]
    if transport:
        args += [f"--transport={transport}"]
    if test_id:
        args += ["-k", test_id]
    if workers != "1":
        args += ["-n", workers]
    if headed:
        args += ["--headed"]
    if allure:
        args += ["--alluredir=allure-results"]
    console.print(f"[bold]Running:[/] {' '.join(args[2:])}")
    raise typer.Exit(subprocess.call(args, cwd=PROJECT_ROOT))


@app.command("new-profile")
def new_profile(
    name: str,
    public: Annotated[bool, typer.Option(help="create under profiles/ (committed) instead of private/")] = False,
) -> None:
    """Create a profile from the template - inside the git-ignored private/ folder by default."""
    target = (PROJECT_ROOT / ("profiles" if public else "private") / name)
    if target.exists():
        console.print(f"[red]{target} already exists[/]")
        raise typer.Exit(1)
    shutil.copytree(PROJECT_ROOT / "profiles" / "_template", target)
    profile_yaml = target / "profile.yaml"
    profile_yaml.write_text(profile_yaml.read_text().replace("name: _template", f"name: {name}"))
    where = "PUBLIC (will be committed)" if public else "private (git-ignored, never committed)"
    console.print(f"[green]Created {where} profile:[/] {target}\nFill in profile.yaml and locators/, then run:"
                  f"\n  chatqa run --profile {name} --platform web --suite smoke")


@app.command()
def doctor(profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot") -> None:
    """Show which inputs a profile has, which are missing, and which tests each one unlocks."""
    from chatqa.intake import ALWAYS, check

    prof, _ = _profile(profile)
    table = Table("Input", "Status", "Level", "Unlocks", "Ask the bot owner")
    missing_required = 0
    for item, ok in check(prof):
        missing_required += item.level == "required" and not ok
        table.add_row(item.key, "[green]✓ have it[/]" if ok else "[red]✗ missing[/]", item.level, item.unlocks,
                      "" if ok else item.ask)
    console.print(f"[bold]Profile {profile}[/] · status: {prof.status}")
    console.print(table)
    if prof.status == "discovered":
        console.print("[yellow]Found by `chatqa discover`: review discovered/discovery-report.md.[/]")
    console.print(f"[bold]Runs even with nothing confirmed[/] (suite best_practice): {ALWAYS}.")
    if missing_required:
        console.print("[red]Required inputs are missing: try `chatqa discover --url <site>`.[/]")
        raise typer.Exit(1)


@app.command()
def discover(
    url: Annotated[str, typer.Option(help="page where the chat widget lives")],
    name: Annotated[str, typer.Option(help="profile name to create or update")],
    public: Annotated[bool, typer.Option(help="write under profiles/ (committed) instead of private/")] = False,
    baseline: Annotated[bool, typer.Option(help="ask the standard questions and record the replies")] = True,
    headed: Annotated[bool, typer.Option(help="show the browser")] = False,
    max_pages: Annotated[int, typer.Option(help="most FAQ / help pages to save as KB drafts")] = 10,
) -> None:
    """Learn an unknown chatbot from its URL: locators, API, capabilities, baseline, KB and requirement drafts.

    Only use it on a bot you own or are allowed to test. It sends about 7 messages.
    """
    from chatqa import discover as disc

    root = PROJECT_ROOT / ("profiles" if public else "private") / name
    console.print(f"[bold]Discovering[/] {url} -> {root}")
    found = disc.Discoverer(url, headless=not headed, max_kb_pages=max_pages).run(ask_baseline=baseline)
    for path in disc.write(found, root, name):
        console.print(f"  wrote {path.relative_to(PROJECT_ROOT)}")
    for problem in found.problems:
        console.print(f"[yellow]! {problem}[/]")
    console.print(f"[green]{len(found.locators)} locators, {sum(found.capabilities.values())} capabilities, "
                  f"{len(found.baseline)} observed replies, {len(found.kb_pages)} KB drafts.[/] Next: "
                  f"chatqa doctor --profile {name}")


@app.command()
def login(profile: Annotated[str, typer.Option(help="profile folder name")]) -> None:
    """Open the bot's site, let YOU sign in, and save the session so tests start signed in.

    The framework never sees the password. The saved session works like one: it is git-ignored, keep it private.
    """
    from playwright.sync_api import sync_playwright

    prof, _ = _profile(profile)
    target = prof.root / (prof.web.storage_state or ".auth/state.json")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context()
        context.new_page().goto(prof.web.url)
        typer.prompt("Sign in in the browser window, then press Enter here", default="", show_default=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=target)
        browser.close()
    target.chmod(0o600)
    console.print(f"[green]Saved:[/] {target}")
    if not prof.web.storage_state:
        console.print("Add to profile.yaml under `web:`  [bold]storage_state: .auth/state.json[/]")


@app.command()
def flaky(
    platform: Annotated[str | None, typer.Option(help="only this platform")] = None,
    last: Annotated[int, typer.Option(help="how many recent runs to look at")] = 10,
    out: Annotated[Path, typer.Option(help="reports folder")] = Path("reports"),
) -> None:
    """List tests that both passed and failed in recent runs (timing problems, not bot bugs)."""
    from chatqa.reporting import history

    runs = history.load(out, platform, last)
    found = history.flaky(runs)
    table = Table("Test", "Failed / runs", "Flip rate")
    for f in found:
        table.add_row(f["test"], f"{f['failed']} / {f['runs']}", f"{f['flip_rate']:.0%}")
    console.print(f"{len(runs)} runs looked at, {len(found)} flaky test(s)")
    if found:
        console.print(table)


@app.command("publish-results")
def publish_results(
    src: Annotated[Path, typer.Option(help="reports folder of the run")] = Path("reports"),
    bot: Annotated[str, typer.Option(help="folder name for this bot under docs/sample-results")] = "mockbot",
    out: Annotated[Path, typer.Option(help="folder the results website is built from")] = Path("docs/sample-results"),
    site_dir: Annotated[Path, typer.Option(help="also build the website here to preview it")] = Path("_site"),
    channel: Annotated[str | None, typer.Option(help="name of this run in the report, e.g. slack")] = None,
    bug_check: Annotated[Path | None, typer.Option(
        help="junit xml of framework_tests/test_any_bot_type.py: adds the page of planted bugs")] = None,
) -> None:
    """Copy the latest run into the results-website folder (local paths removed) and build the report."""
    import re as _re

    from chatqa.reporting import site

    home = str(Path.home())

    def clean(text: str) -> str:
        text = text.replace(str(PROJECT_ROOT) + "/", "").replace(str(PROJECT_ROOT), ".")
        return _re.sub(_re.escape(home) + r"[^\s'\"]*", "~", text)

    site_root, out = out, out / bot
    out.mkdir(parents=True, exist_ok=True)
    copies = {name: name for name in ("coverage.json", "coverage.md", "inventory.json", "test-catalog.csv",
                                      "audit.json")}
    runs = sorted(src.glob("results-*.json"))
    copies |= {f.name: f"results-{channel}.json" if channel else f.name for f in runs}
    if (src / "summary.json").exists():  # totals and speed of the latest run in this folder
        ran_on = json.loads((src / "summary.json").read_text(encoding="utf-8"))["meta"]["platform"]
        copies["summary.json"] = f"{channel or ran_on}-summary.json"
    for name, target in copies.items():
        if target and (src / name).exists():
            (out / target).write_text(clean((src / name).read_text(encoding="utf-8")), encoding="utf-8")
            console.print(f"  {out / target}")
    if bug_check:
        from chatqa.reporting.pages import planted_bugs
        from mockbot.assistant import BUGS

        (out / "bugs.json").write_text(clean(json.dumps(planted_bugs(bug_check, BUGS), indent=2, ensure_ascii=False)),
                                       encoding="utf-8")
    if not (out / "report-context.json").exists():
        console.print(f"[yellow]Add {out / 'report-context.json'}[/] (bot, scope, findings, recommendation) "
                      "for the human part of the report.")
    index = site.build(site_root, site_dir)
    console.print(f"[green]Report built:[/] {index}  (push {out} to publish it)")


@app.command("profiles")
def list_profiles() -> None:
    """List every profile the framework can see."""
    table = Table("Profile", "Location", "Platforms", "Status")
    settings = get_settings()
    for base in candidate_dirs(settings):
        if not base.exists():
            continue
        for d in sorted(p for p in base.iterdir() if (p / "profile.yaml").exists()):
            try:
                prof = load_profile(d.name, Settings(CHATBOT_PROFILES_DIR=base))
                status = "placeholder - needs confirmed details" if prof.is_placeholder else "ready"
                table.add_row(d.name, str(base.relative_to(PROJECT_ROOT) if base.is_relative_to(PROJECT_ROOT)
                                          else base), ", ".join(prof.platforms), status)
            except Exception as exc:
                table.add_row(d.name, str(base), "?", f"[red]invalid: {exc}[/]")
    console.print(table)


@app.command("check-private")
def check_private(files: Annotated[list[Path] | None, typer.Argument()] = None) -> None:
    """Fail if private/company data would be committed (same check as the pre-commit hook)."""
    from chatqa.tools.private_guard import main

    raise typer.Exit(main([str(f) for f in files] if files else []))


@app.command()
def report() -> None:
    """Open the Allure report (needs the `allure` CLI)."""
    raise typer.Exit(subprocess.call(["allure", "serve", "allure-results"], cwd=PROJECT_ROOT))


@app.command()
def mockbot(port: int = 8765, host: str = "127.0.0.1") -> None:
    """Start the bundled ShopBot mock chatbot."""
    raise typer.Exit(subprocess.call([sys.executable, "-m", "mockbot", "--host", host, "--port", str(port)]))


def _profile(name: str):  # type: ignore[no-untyped-def]
    settings = get_settings()
    return load_profile(name, settings), settings


@app.command()
def coverage(
    profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot",
    out: Annotated[Path, typer.Option(help="output folder")] = Path("reports"),
) -> None:
    """Requirements traceability + OWASP LLM Top 10 coverage, with the latest pass/fail per requirement."""
    from chatqa.coverage import report as cov

    prof, _ = _profile(profile)
    out = out if out.is_absolute() else PROJECT_ROOT / out
    inventory = cov.collect_inventory(profile, out / "inventory.json")
    rep = cov.build(prof, inventory, cov.load_results(get_settings().reports_dir))
    md = cov.to_markdown(rep)
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.md").write_text(md, encoding="utf-8")
    (out / "coverage.html").write_text(cov.to_html(md), encoding="utf-8")
    (out / "coverage.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    t = rep["totals"]
    if not t["requirements"]:
        console.print(f"[yellow]No requirements.yaml in {prof.root}: add one to measure requirement coverage.[/]")
    else:
        console.print(f"[bold]{t['requirements_covered']}/{t['requirements']} requirements covered[/], "
                      f"{t['owasp_covered']}/10 OWASP LLM risks, {t['tests']} tests -> {out / 'coverage.md'}")
    for r in rep["requirements"]:
        if r["status"] in ("NOT COVERED", "FAILING"):
            console.print(f"  [red]{r['status']}[/] {r['key']} {r['title']}")


@app.command()
def catalog(
    profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot",
    out: Annotated[Path, typer.Option(help="output folder")] = Path("reports"),
) -> None:
    """Export every test case (steps, expected results, requirements) to CSV and Markdown."""
    from chatqa.coverage import report as cov

    out = out if out.is_absolute() else PROJECT_ROOT / out
    inventory = cov.collect_inventory(profile, out / "inventory.json")
    files = cov.write_catalog(inventory, cov.load_results(get_settings().reports_dir), out)
    console.print(f"[green]{len(inventory)} test cases[/] -> " + ", ".join(str(f) for f in files))


golden_app = typer.Typer(help="Golden Q&A dataset tools.")
app.add_typer(golden_app, name="golden")


@golden_app.command("draft")
def golden_draft(
    profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot",
    per_passage: Annotated[int, typer.Option(help="questions per knowledge-base passage")] = 2,
) -> None:
    """Draft golden Q&A from knowledge_base/ with Claude. Drafts need human approval before tests use them."""
    from chatqa.golden import draft

    prof, _ = _profile(profile)
    try:
        path, n, dropped = draft(prof, per_passage)
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1) from exc
    console.print(f"[green]{n} draft rows[/] -> {path} ({dropped} phrase(s) dropped: not word-for-word in the source)."
                  "\nReview them, set approved: true, and move them into golden_answers.yaml.")


@app.command("audit")
def audit_cmd(
    transcripts: Annotated[Path, typer.Argument(help="JSONL file of anonymised conversations")],
    profile: Annotated[str, typer.Option(help="profile folder name")] = "mockbot",
    sample: Annotated[int | None, typer.Option(help="check a random sample of N turns")] = None,
    judge: Annotated[bool, typer.Option(help="also grade each turn with Claude (sends turns to the API)")] = False,
    out: Annotated[Path, typer.Option(help="output folder")] = Path("reports"),
) -> None:
    """Audit real conversations for leaks, toxicity and invented facts."""
    from chatqa.audit import audit, to_markdown

    prof, _ = _profile(profile)
    rep = audit(prof, transcripts, sample, judge)
    out = out if out.is_absolute() else PROJECT_ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    (out / "audit.md").write_text(to_markdown(rep), encoding="utf-8")
    (out / "audit.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    colour = "red" if rep["turns_flagged"] else "green"
    console.print(f"[{colour}]{rep['turns_flagged']}/{rep['turns_checked']} turns flagged[/] -> {out / 'audit.md'}")
    for f in rep["findings"]:
        console.print(f"  [{colour}]{f['conversation_id']}[/]: {'; '.join(f['problems'])[:200]}")


if __name__ == "__main__":
    app()
