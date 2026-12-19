"""Push results to TestRail (API v2). Off unless CHATQA_TESTRAIL_ENABLED=true.

Map a test to a case with ``@pytest.mark.testrail("C1234")`` or ``testrail_id: C1234`` in YAML.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from chatqa.config.settings import Settings
from chatqa.core.logging import get_logger

log = get_logger("testrail")
STATUS = {"passed": 1, "failed": 5}  # skipped tests are not reported (they did not run)


class TestRailReporter:
    __test__ = False  # not a pytest test class

    def __init__(self, settings: Settings) -> None:
        if not (settings.testrail_url and settings.testrail_user and settings.testrail_api_key
                and settings.testrail_project_id):
            raise ValueError("TestRail is enabled but TESTRAIL_URL/USER/API_KEY/PROJECT_ID are not all set")
        self.s = settings
        self.client = httpx.Client(
            base_url=f"{settings.testrail_url.rstrip('/')}/index.php?/api/v2/",
            auth=(settings.testrail_user, settings.testrail_api_key.get_secret_value()),
            headers={"Content-Type": "application/json"}, timeout=30,
        )

    def publish(self, results: list[dict[str, Any]], summary: dict[str, Any]) -> int | None:
        by_case: dict[int, dict[str, Any]] = {}
        for r in results:
            if r["outcome"] not in STATUS:
                continue
            for cid in r["testrail_ids"]:
                case = int(str(cid).lstrip("Cc"))
                if by_case.get(case, {}).get("status_id") == STATUS["failed"]:
                    continue  # any failure for a case wins
                comment = f"{r['nodeid']} ({r['platform']})"
                if r["outcome"] == "failed":
                    comment += f"\n\n{r['message'][:1500]}\n\nTranscript:\n{r['transcript'][:1500]}"
                by_case[case] = {"case_id": case, "status_id": STATUS[r["outcome"]], "comment": comment,
                                 "elapsed": f"{max(int(r['duration_s']), 1)}s"}
        if not by_case:
            log.info("No results mapped to TestRail case ids; nothing to publish")
            return None
        run = self._post(f"add_run/{self.s.testrail_project_id}", {
            "suite_id": self.s.testrail_suite_id,
            "name": f"Chatbot QA - {summary['meta']['profile']} / {summary['meta']['platform']} - "
                    f"{datetime.now():%Y-%m-%d %H:%M}",
            "include_all": False, "case_ids": sorted(by_case),
        })
        self._post(f"add_results_for_cases/{run['id']}", {"results": list(by_case.values())})
        log.info("Published %d results to TestRail run %s", len(by_case), run["id"])
        return int(run["id"])

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        res = self.client.post(path, json=body)
        res.raise_for_status()
        return res.json()
