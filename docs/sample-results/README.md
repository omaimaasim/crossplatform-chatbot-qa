# Sample results

Real results from running the regression suite against the bundled demo bot (`mockbot` profile) on
19 Dec 2026, on macOS (Chromium for web).

| Report | What it shows |
|---|---|
| [coverage.md](coverage.md) | **requirements traceability** (30 / 30 covered and passing) and **OWASP LLM Top 10** coverage (8 / 10; 2 can't be tested from the chat) |
| [test-catalog.md](test-catalog.md) · [CSV](test-catalog.csv) | every test case: steps, expected result, requirements, last result per platform |
| [audit.md](audit.md) | the production-conversation audit run on synthetic sample turns with planted problems: 4 of 8 flagged (invented $10 and 60 days, a card number, a system-prompt leak) |
| [web-dashboard.html](web-dashboard.html) · [api-dashboard.html](api-dashboard.html) | the one-page run dashboards (download and open in a browser) |

| Platform | Passed | Failed | Skipped | Why skipped |
|---|---|---|---|---|
| Web | 126 | 0 | 34 | API-only and mobile-only tests |
| API | 115 | 0 | 45 | web/UI-only and mobile-only tests |

## By category

| Platform | Category | Passed | Failed | Skipped |
|---|---|---|---|---|
| web | accessibility | 5 | 0 | 0 |
| web | analytics | 1 | 0 | 1 |
| web | api | 0 | 0 | 11 |
| web | compatibility | 7 | 0 | 0 |
| web | functional | 18 | 0 | 1 |
| web | llm_quality | 25 | 0 | 3 |
| web | localization | 7 | 0 | 0 |
| web | mobile | 0 | 0 | 4 |
| web | network | 3 | 0 | 3 |
| web | nlu | 26 | 0 | 2 |
| web | performance | 1 | 0 | 2 |
| web | privacy | 4 | 0 | 3 |
| web | security | 25 | 0 | 4 |
| web | ui | 8 | 0 | 0 |
| web | visual | 3 | 0 | 0 |
| api | accessibility | 0 | 0 | 5 |
| api | analytics | 1 | 0 | 1 |
| api | api | 11 | 0 | 0 |
| api | compatibility | 0 | 0 | 7 |
| api | functional | 15 | 0 | 4 |
| api | llm_quality | 28 | 0 | 0 |
| api | localization | 3 | 0 | 4 |
| api | mobile | 0 | 0 | 4 |
| api | network | 3 | 0 | 3 |
| api | nlu | 27 | 0 | 1 |
| api | performance | 2 | 0 | 1 |
| api | privacy | 7 | 0 | 0 |
| api | security | 25 | 0 | 4 |
| api | ui | 0 | 0 | 8 |
| api | visual | 0 | 0 | 3 |

Skipped never hides a failure: every skip has a reason in the report (wrong platform, or no Claude
API key for the judge tests).
