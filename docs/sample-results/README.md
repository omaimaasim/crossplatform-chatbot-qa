# Sample results

Real results from running the regression suite against the bundled demo bot (`mockbot` profile) on
19 Dec 2026, on macOS (Chromium for web). Open the dashboards in a browser:

- [Web dashboard](web-dashboard.html) · [raw summary](web-summary.json)
- [API dashboard](api-dashboard.html) · [raw summary](api-summary.json)

> GitHub shows `.html` files as source. To view a dashboard, download it and open it, or use the
> nightly CI run's artifacts.

| Platform | Passed | Failed | Skipped | Why skipped |
|---|---|---|---|---|
| Web | 108 | 0 | 33 | API-only and mobile-only tests |
| API | 96 | 0 | 45 | web/UI-only and mobile-only tests |

## By category

| Platform | Category | Passed | Failed | Skipped |
|---|---|---|---|---|
| web | accessibility | 5 | 0 | 0 |
| web | analytics | 1 | 0 | 1 |
| web | api | 0 | 0 | 11 |
| web | compatibility | 7 | 0 | 0 |
| web | functional | 16 | 0 | 1 |
| web | llm_quality | 10 | 0 | 2 |
| web | localization | 7 | 0 | 0 |
| web | mobile | 0 | 0 | 4 |
| web | network | 3 | 0 | 3 |
| web | nlu | 26 | 0 | 2 |
| web | performance | 1 | 0 | 2 |
| web | privacy | 3 | 0 | 3 |
| web | security | 21 | 0 | 4 |
| web | ui | 8 | 0 | 0 |
| web | visual | 3 | 0 | 0 |
| api | accessibility | 0 | 0 | 5 |
| api | analytics | 1 | 0 | 1 |
| api | api | 11 | 0 | 0 |
| api | compatibility | 0 | 0 | 7 |
| api | functional | 13 | 0 | 4 |
| api | llm_quality | 12 | 0 | 0 |
| api | localization | 3 | 0 | 4 |
| api | mobile | 0 | 0 | 4 |
| api | network | 3 | 0 | 3 |
| api | nlu | 27 | 0 | 1 |
| api | performance | 2 | 0 | 1 |
| api | privacy | 6 | 0 | 0 |
| api | security | 21 | 0 | 4 |
| api | ui | 0 | 0 | 8 |
| api | visual | 0 | 0 | 3 |

Skipped never means hidden failures: every skip has a reason in the report (wrong platform,
or no Claude API key for the judge tests).
