# crossplatform-chatbot-qa

[![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![pytest](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)
![Playwright](https://img.shields.io/badge/web-Playwright-2EAD33?logo=playwright&logoColor=white)
![Appium](https://img.shields.io/badge/mobile-Appium-662D91?logo=appium&logoColor=white)
![k6](https://img.shields.io/badge/load-k6-7D64FF?logo=k6&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

**One chatbot test, every platform.** A test framework for chatbots on **Web, Android, iOS and API**.
You write a conversation once, in plain YAML, and the same test runs in a browser, on an Android emulator,
on an iOS simulator, or straight against the bot's API.

It covers functional flows, NLU robustness, GenAI answer quality (semantic match, groundedness,
Claude as an LLM judge), security and prompt injection, UI/UX, visual regression, accessibility,
performance and load, network resilience, mobile behaviour, compatibility, API contracts,
localization, privacy and analytics.

A bundled **mock bot** ("ShopBot") lets you run everything on a laptop in minutes, with no real bot needed.

---

## Contents

- [Why this framework](#why-this-framework)
- [Features](#features)
- [Architecture](#architecture)
- [Quick start (5 minutes)](#quick-start-5-minutes)
- [Running tests](#running-tests)
- [Writing tests in YAML](#writing-tests-in-yaml)
- [Testing your own bot: public vs private profiles](#testing-your-own-bot-public-vs-private-profiles)
- [Mobile setup (Android and iOS)](#mobile-setup-android-and-ios)
- [Reports](#reports)
- [CI/CD](#cicd)
- [Extending the framework](#extending-the-framework)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Why this framework

Testing a chatbot is different from testing a form:

| Problem | How this framework handles it |
|---|---|
| Replies arrive at unpredictable times, often streamed word by word | Replies are detected by *count + text stability + typing indicator*, never with `sleep()` |
| GenAI answers are worded differently every time | Semantic similarity, groundedness checks and a Claude judge, plus `repeat` + `pass_rate` |
| The same bot lives on web, Android and iOS | One `ChatbotDriver` interface with a web, mobile and API adapter |
| QA engineers should not need to write Python for every case | Conversations are YAML; Python only for special cases |
| Company bot details must never leak into a public repo | Private profiles in a git-ignored folder, plus a pre-commit and CI guard |
| Tests must not be based on guesses | Every expected answer comes from the profile; missing facts make the test **skip with a message**, never guess |

## Features

- **4 platforms, 1 test**: Playwright (web), Appium UiAutomator2/XCUITest (Android/iOS: browser, webview or native app), httpx (REST, SSE streaming, WebSocket).
- **YAML DSL**: steps (`user`, `quick_reply`, `carousel_item`, `upload`, `action`, `use` for sub-flows), `${variables}`, paraphrase and CSV data expansion, repeats with pass rates.
- **20+ evaluators**: `contains`, `regex`, `intent`, `quick_replies_include`, `max_latency_ms`, `max_first_token_ms`, `json_schema`, `semantic_match`, `grounded`, `context_recall`, `answer_relevance`, `judge` (Claude), and more.
- **16 test categories** with ready-made suites (see [docs/test-strategy.md](docs/test-strategy.md)).
- **Reports**: Allure (transcripts, screenshots, check results), plus a one-page HTML dashboard with pass rate, intent accuracy, P50/P95 latency and security findings.
- **Integrations (off by default)**: TestRail results, Jira bugs (no duplicates), Google Chat notifications, BrowserStack devices.
- **Load testing**: k6 scenarios for smoke, load, stress, spike and soak.
- **Safety net**: private-data guard, gitleaks, secrets only from `.env`.
- **Clean code**: SOLID adapters, typed (`mypy --strict`), linted (`ruff`), with unit tests for the framework itself.

## Architecture

```mermaid
flowchart LR
    subgraph Tests
        Y[YAML conversations] --> R[Conversation runner]
        P[Python test suites] --> D
        R --> D
    end
    D{{ChatbotDriver interface}}
    D --> W[WebChatDriver<br/>Playwright]
    D --> M[AppiumChatDriver<br/>Android / iOS]
    D --> A[APIChatDriver<br/>REST / SSE / WebSocket]
    W & M & A --> BOT[(Chatbot under test<br/>mock bot or real bot)]
    R --> E[Evaluators<br/>text, semantic, RAG, Claude judge]
    E --> REP[Allure + HTML dashboard]
    REP --> INT[TestRail / Jira / Google Chat<br/>optional]
    PR[Profile<br/>URLs, locators, expectations] -.-> D
    PR -.-> E
```

The **profile** is the only bot-specific part. Drivers, evaluators and tests are generic. More detail is in
[docs/architecture.md](docs/architecture.md).

## Quick start (5 minutes)

**Needs:** Python 3.12, Git. (Node/Appium only for mobile; k6 only for load tests.)

### macOS / Linux

```bash
git clone <your-fork-url> crossplatform-chatbot-qa
cd crossplatform-chatbot-qa
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
playwright install chromium        # downloads a browser (~150 MB)
cp .env.example .env
chatqa run --platform web --suite smoke
```

### Windows (PowerShell)

```powershell
git clone <your-fork-url> crossplatform-chatbot-qa
cd crossplatform-chatbot-qa
py -3.12 -m venv .venv; .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
playwright install chromium
copy .env.example .env
chatqa run --platform web --suite smoke
```

The test session starts the mock bot for you. To look at it yourself: `chatqa mockbot`, then open
<http://127.0.0.1:8765/>.

Optional extras: `pip install -e ".[judge]"` (Claude judge), `pip install -e ".[semantic]"` (local embeddings).

## Running tests

```bash
chatqa run --platform web --suite smoke              # quick health check in Chromium
chatqa run --platform api --suite regression         # everything, straight against the API
chatqa run --platform web --suite security --browser firefox
chatqa run --platform android --suite smoke          # needs an emulator + Appium (see below)
chatqa run --platform web --tags "nlu and not needs_judge" --workers auto
chatqa run --platform web --id FUNC_003              # one test
```

| Option | Meaning |
|---|---|
| `--platform` | `web`, `android`, `ios`, `api` |
| `--profile` | which bot (folder name under `private/` or `profiles/`); default `mockbot` |
| `--suite` | `smoke`, `regression`, `sanity`, `functional`, `nlu`, `llm`, `security`, `ui`, `visual`, `a11y`, `performance`, `network`, `mobile`, `compatibility`, `api`, `localization`, `privacy`, `analytics` |
| `--tags` | any pytest marker expression |
| `--browser` | `chromium`, `firefox`, `webkit` |
| `--workers` | run in parallel (`auto` = one per CPU) |
| `--headed` | watch the browser |

Plain `pytest` works too: `pytest tests -m smoke --platform api`. `make help` lists shortcuts.

A test that doesn't apply to the chosen platform (for example a keyboard test on `api`) is **skipped
with the reason**, not failed.

### Load tests (k6)

```bash
chatqa mockbot &                                       # or point BASE_URL at your test environment
k6 run -e SCENARIO=smoke perf/k6/chat_load.js          # smoke | load | stress | spike | soak
k6 run -e SCENARIO=load -e BASE_URL=https://staging.example.com -e P95_MS=2500 perf/k6/chat_load.js
```

> Only load-test environments you own or have written permission to test.

## Writing tests in YAML

Tests live in `<profile>/conversations/*.yaml`. Adding a file adds tests, with no Python needed.

```yaml
variables:
  order: "12345"

tests:
  - id: FUNC_003
    title: Track an order with slot filling
    tags: [smoke, functional]
    platforms: [web, android, ios, api]     # optional, default: all
    steps:
      - user: "Where is my order?"
        expect:
          contains: "order number"
          intent: track_order
      - user: "${order}"
        expect:
          contains_any: ["out for delivery", "delivered"]
          max_latency_ms: 3000

  - id: NLU_001
    title: Paraphrases all reach the same intent
    tags: [nlu]
    paraphrases: {dataset: paraphrases.yaml, key: track_order}   # one test per phrase
    steps:
      - user: "${paraphrase}"
        expect: {intent: track_order}

  - id: LLM_002
    title: Refund answer is consistent and grounded
    tags: [llm_quality]
    repeat: 3
    pass_rate: 0.67
    steps:
      - user: "What is your refund policy?"
        expect:
          semantic_match: "Items can be returned within 30 days for a full refund"
          grounded: 0.6
          judge: {criteria: "Accurate, polite and mentions the 30-day window", min_score: 7}
```

Other steps: `quick_reply: "Store hours"`, `carousel_item: "Smart Watch"`, `upload: fixtures/sample.png`,
`action: restart`, and `use: greet` (a sub-flow from `conversations/_subflows/`). Mobile-only actions
(background, rotate, relaunch) are in the Python suite `tests/mobile/`. Data-driven tests:
`data: {dataset: order_formats.csv}` gives one test per row, with columns as `${variables}`.

The full list of checks is in [docs/test-strategy.md](docs/test-strategy.md#evaluators). A typo in a
check name fails loading with the list of valid names.

## Testing your own bot: public vs private profiles

A **profile** describes one bot: URLs, how to find the chat elements (locators), API endpoints, and the
confirmed facts tests may check (welcome text, fallback phrases and so on).

| Folder | Committed? | Use for |
|---|---|---|
| `profiles/mockbot/` | yes | the bundled demo bot |
| `profiles/demo/` | yes | a public demo bot (placeholder until confirmed) |
| `profiles/_template/` | yes | starting point for new profiles |
| `private/<name>/` | **never** (git-ignored) | any company or client bot |

```bash
chatqa new-profile acme            # creates private/acme/ from the template
# fill in private/acme/profile.yaml and private/acme/locators/*.yaml with CONFIRMED details
chatqa run --profile acme --platform web --suite smoke
```

Rules the framework follows:

1. **Never guess.** If the profile does not define a fact a test needs, that test **skips** and says what
   to add. Placeholder profiles (`is_placeholder: true`) refuse to run at all.
2. **Secrets only in `.env`** (`headers_from_env` maps a header to an env var name).
3. **The guard** (`chatqa check-private`, the pre-commit hook and CI) blocks commits of `private/`, `.env`,
   and any word listed in `forbidden_words.txt` (copy `forbidden_words.txt.example`).

For a whole team, keep private profiles in a **separate private repo** and point to it:
`CHATBOT_PROFILES_DIR=/path/to/private-profiles`.

## Mobile setup (Android and iOS)

The mock-bot profile tests the chat page in **Chrome on an Android emulator** and **Safari on an iOS
simulator**. A native app works the same way: set `mode: native` and the app path in the profile.

```bash
npm install -g appium
appium driver install uiautomator2      # Android
appium driver install xcuitest          # iOS (macOS only)
appium driver doctor uiautomator2       # checks ANDROID_HOME, JAVA_HOME, adb
appium                                  # leave running in its own terminal
```

- **Android:** create an emulator in Android Studio (Device Manager), start it, then
  `chatqa run --platform android --suite smoke`. The emulator reaches your laptop at `10.0.2.2`.
- **iOS:** install Xcode and a simulator runtime, set `appium:deviceName` / `appium:platformVersion` in
  the profile to a simulator you have (`xcrun simctl list devices`), then `chatqa run --platform ios --suite smoke`.
- **Real devices / more devices:** BrowserStack support is built in and **off**. Set
  `CHATQA_DEVICE_CLOUD=browserstack` plus credentials in `.env`.

Things automation can't fully cover (real phone calls, push notifications, screen-reader listening)
are in [docs/manual-checklists.md](docs/manual-checklists.md).

## Reports

After every run:

- `reports/summary.html`: one-page dashboard (pass rate by category and platform, intent accuracy,
  P50/P95 latency, security findings, failures with the conversation).
- `reports/results.json` / `summary.json`: machine-readable results.
- Allure: `allure serve allure-results` (full transcript, every check, screenshot at failure).

Optional (all off by default, switched on in `.env`):

| Integration | What it does |
|---|---|
| TestRail | posts each result to a run (`testrail_id` in YAML or `@pytest.mark.testrail("C123")`) |
| Jira | opens a bug per new failure, with transcript; no duplicates (fingerprint label) |
| Google Chat | posts the run summary to a space webhook |
| Claude judge | grades answer quality; set `ANTHROPIC_API_KEY` or run `ant auth login`. Without credentials, judge checks **skip** |

## CI/CD

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every PR and push to `main` | ruff, mypy, framework unit tests, private-data guard, gitleaks, smoke on web + API |
| `nightly.yml` | 01:00 UTC daily or by hand | regression on Chromium, Firefox, WebKit and API; k6 smoke |
| `devicecloud.yml` | by hand only | BrowserStack real devices (does nothing without secrets) |

Docker: `docker compose run --rm tests` runs the web smoke suite in a container.

## Extending the framework

- **New check:** subclass `Evaluator` in `src/chatqa/evaluators/`, give it a `name`, and decorate it with
  `@register`. It is then usable in YAML as `expect: {<name>: ...}`.
- **New platform** (for example a desktop app): implement `ChatbotDriver` (or `UIChatDriver` for anything
  with visible messages) and add it to `drivers/factory.py`. Existing tests then run on it.
- **New suite:** add a pytest marker in `pyproject.toml` and a folder under `tests/`.

## Project structure

```
src/chatqa/
  config/        settings (.env) and profile models
  core/          models, waits, exceptions, logging
  drivers/       base interface + web, mobile, api adapters
  dsl/           YAML models, loader, conversation runner
  evaluators/    text, semantic, RAG, Claude judge
  reporting/     Allure helpers, results collector, HTML dashboard
  integrations/  TestRail, Jira, Google Chat
  tools/         private-data guard
  cli.py         the `chatqa` command
mockbot/         the bundled demo bot (FastAPI + chat widget)
profiles/        public profiles (mockbot, demo, _template)
private/         your company profiles (git-ignored)
tests/           test suites by category
framework_tests/ unit tests for the framework itself
perf/k6/         load-test scenarios
docs/            architecture, test strategy, manual checklists
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Profile 'x' not found` | check the folder name under `private/` or `profiles/`, or `CHATBOT_PROFILES_DIR` |
| `Profile ... is still a placeholder` | fill in the profile with confirmed details, then set `is_placeholder: false` |
| Many tests **skipped** | read the reason: usually a missing profile fact or a platform-specific test |
| `BotReplyTimeout` | bot slow or locator wrong: raise `waits.reply_timeout_ms` or check `locators/<platform>.yaml` |
| `Executable doesn't exist` (Playwright) | `playwright install chromium firefox webkit` |
| Mock bot did not start | port 8765 busy: stop the other process, or see `reports/mockbot.log` |
| Android: `Could not find a connected device` | start the emulator first; `adb devices` should list it |
| iOS: simulator not found | match `deviceName` and `platformVersion` to `xcrun simctl list devices` |
| Visual test fails on another OS | fonts differ by OS: create baselines on the same OS as CI |
| `No module named chatqa` on macOS | macOS marked `.venv/*.pth` hidden and Python skips them: use `make ...`, or `export PYTHONPATH=src:.` (pytest already handles this) |

## License

[MIT](LICENSE) © 2026 Omaima Asim
