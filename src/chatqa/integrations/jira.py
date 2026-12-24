"""Create Jira bugs for failed tests, without duplicates. Off unless CHATQA_JIRA_ENABLED=true.

Each failure gets a stable fingerprint label (``chatqa-<hash>`` of test id + platform). If an open
issue with that label exists, a comment is added instead of a new bug.
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx

from chatqa.config.settings import Settings
from chatqa.core.logging import get_logger

log = get_logger("jira")


def fingerprint(result: dict[str, Any]) -> str:
    return "chatqa-" + hashlib.sha1(f"{result['nodeid']}|{result['platform']}".encode()).hexdigest()[:12]


class JiraBugReporter:
    def __init__(self, settings: Settings) -> None:
        if not (settings.jira_url and settings.jira_user and settings.jira_api_token and settings.jira_project_key):
            raise ValueError("Jira is enabled but JIRA_URL/USER/API_TOKEN/PROJECT_KEY are not all set")
        self.project = settings.jira_project_key
        self.client = httpx.Client(base_url=f"{settings.jira_url.rstrip('/')}/rest/api/2/",
                                   auth=(settings.jira_user, settings.jira_api_token.get_secret_value()),
                                   timeout=30)

    def report_failures(self, results: list[dict[str, Any]]) -> list[str]:
        keys = []
        for r in (r for r in results if r["outcome"] == "failed"):
            label = fingerprint(r)
            existing = self._find_open(label)
            if existing:
                self.client.post(f"issue/{existing}/comment",
                                 json={"body": f"Failed again on {r['platform']}.\n\n{{noformat}}"
                                               f"{r['message'][:3000]}{{noformat}}"}).raise_for_status()
                keys.append(existing)
                continue
            keys.append(self._create(r, label))
        return keys

    def _find_open(self, label: str) -> str | None:
        jql = f'project = "{self.project}" AND labels = "{label}" AND statusCategory != Done'
        params: dict[str, str | int] = {"jql": jql, "maxResults": 1, "fields": "key"}
        res = self.client.get("search/jql", params=params)  # Jira Cloud
        if res.status_code == 404:  # Jira Server / Data Center only has the older endpoint
            res = self.client.get("search", params=params)
        res.raise_for_status()
        issues = res.json().get("issues", [])
        return str(issues[0]["key"]) if issues else None

    def _create(self, r: dict[str, Any], label: str) -> str:
        description = (
            f"*Automated chatbot test failure*\n\n*Test:* {r['nodeid']}\n*Platform:* {r['platform']}\n"
            f"*Categories:* {', '.join(r['categories']) or '-'}\n\n*Failure:*\n{{noformat}}{r['message'][:5000]}"
            f"{{noformat}}\n\n*Conversation transcript:*\n{{noformat}}{r['transcript'][:5000]}{{noformat}}"
        )
        res = self.client.post("issue", json={"fields": {
            "project": {"key": self.project}, "issuetype": {"name": "Bug"},
            "summary": f"[Chatbot][{r['platform']}] {r['name']} failed"[:250],
            "description": description, "labels": ["chatbot-qa", label],
        }})
        res.raise_for_status()
        key = str(res.json()["key"])
        log.info("Created Jira bug %s for %s", key, r["nodeid"])
        return key
