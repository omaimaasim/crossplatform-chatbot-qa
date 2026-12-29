"""The summary report must hold every result, also when the tests run in parallel."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

CONFTEST = """
from pathlib import Path
from types import SimpleNamespace
from chatqa.reporting.collector import ResultCollector

def pytest_configure(config):
    off = dict(testrail_enabled=False, jira_enabled=False, gchat_enabled=False)
    settings = SimpleNamespace(reports_dir=Path("out"), **off)
    config.pluginmanager.register(ResultCollector(settings, "web", "demo", main=not hasattr(config, "workerinput")))
"""
TESTS = """
import os, pytest
def test_good(record_property): record_property("transcript", "USER: hi")
def test_bad(): assert 1 == 2
@pytest.mark.skip(reason="later")
def test_later(): pass
"""
CRASH = """
def test_crash(): os._exit(1)
"""


def _run(folder: Path, tests: str, *args: str) -> dict[str, dict[str, object]]:
    (folder / "conftest.py").write_text(CONFTEST)
    (folder / "test_x.py").write_text(tests)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args], cwd=folder, check=False,
                   env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")}, capture_output=True)
    return {r["name"]: r for r in json.loads((folder / "out" / "results-web.json").read_text())}


@pytest.mark.parametrize("args", [(), ("-n", "2")], ids=["one process", "parallel"])
def test_every_result_reaches_the_report(tmp_path: Path, args: tuple[str, ...]) -> None:
    results = _run(tmp_path, TESTS, *args)
    assert {n: r["outcome"] for n, r in results.items()} == {
        "test_good": "passed", "test_bad": "failed", "test_later": "skipped"}
    assert results["test_good"]["transcript"] == "USER: hi" and "assert 1 == 2" in str(results["test_bad"]["message"])


def test_a_crashed_worker_counts_as_a_failure(tmp_path: Path) -> None:
    assert _run(tmp_path, TESTS + CRASH, "-n", "1")["test_crash"]["outcome"] == "failed"
