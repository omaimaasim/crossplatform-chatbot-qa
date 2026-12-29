# Architecture

## Layers

```mermaid
flowchart TB
    CLI[chatqa CLI / pytest] --> CF[tests/conftest.py<br/>options, fixtures, mock-bot autostart]
    CF --> T[Test suites + YAML runner]
    T --> DRV[ChatbotDriver]
    T --> EV[Evaluator registry]
    DRV --> UI[UIChatDriver<br/>shared reply detection]
    UI --> WEB[WebChatDriver - Playwright]
    UI --> MOB[AppiumChatDriver - Appium]
    DRV --> API[APIChatDriver - httpx REST / SSE / POST stream / WebSocket / voice]
    DRV --> MSG[MessagingDriver - Slack / WhatsApp / Teams]
    DRV --> OWN[SimpleChatDriver - your own file]
    CF --> PROF[Profile loader<br/>private/ > profiles/]
    CF --> COL[ResultCollector] --> DASH[summary.html / results.json]
    COL --> INT[TestRail / Jira / Google Chat]
```

| Layer | Package | Responsibility |
|---|---|---|
| Config | `chatqa.config` | `.env` settings (pydantic-settings) and typed profile models (`extra="forbid"`, so a typo fails fast) |
| Core | `chatqa.core` | data models (`BotTurn`, `Transcript`), polling waits, exceptions, correlation ids |
| Drivers | `chatqa.drivers` | one interface, one adapter per platform (adapter pattern) |
| DSL | `chatqa.dsl` | YAML models, loader (variables, sub-flows, expansions), runner |
| Evaluators | `chatqa.evaluators` | pluggable checks, registered by name (open/closed principle) |
| Reporting | `chatqa.reporting` | Allure attachments, results collector, HTML dashboard |
| Integrations | `chatqa.integrations` | TestRail, Jira, Google Chat; each off unless enabled |

## The driver contract

`ChatbotDriver` (in `drivers/base.py`) is what every test talks to:

`open_chat`, `close_chat`, `send_message`, `wait_for_bot_reply`, `ask` (send + wait), `click_quick_reply`,
`select_carousel_item`, `upload_file`, `restart_conversation`, `request_human_agent`, `get_last_bot_message`,
`get_conversation_transcript`, `screenshot`, `quit`.

Each driver declares **capabilities** (`QUICK_REPLIES`, `UPLOAD`, `SCREENSHOT`, `BACKGROUND_APP`...).
If a test asks for something the platform can't do, the driver raises `UnsupportedOperation`, and the
test is reported as **skipped with the reason**, not failed.

## Reply detection (no sleeps)

UI bots stream text and show typing indicators. `UIChatDriver.wait_for_bot_reply`:

1. remembers how many bot messages were on screen before sending;
2. polls until the count increases (timeout `waits.reply_timeout_ms`);
3. waits until the text of the new messages has not changed for `waits.stable_ms`
   **and** the typing indicator is gone;
4. returns a `BotTurn` with every new bubble, quick replies, cards, latency and time to first token.

Before the first question and right after a restart, the driver waits for the welcome message and for the
message count to settle, so a late greeting is never counted as part of an answer.

The API driver measures the same numbers from the HTTP response or the SSE/WebSocket stream.

## Profiles

```
<profile>/
  profile.yaml          platforms, URLs, API mapping, waits, thresholds, expectations, variables
  locators/<platform>.yaml
  conversations/*.yaml  (+ _subflows/)
  datasets/             paraphrases, attack prompts, golden answers, CSV data, JSON schemas
  fixtures/             files for upload tests
```

Lookup order: `CHATBOT_PROFILES_DIR`, then `private/`, then `profiles/`. A private profile with the same
name wins over a public one. `environments:` in a profile overrides URLs per `CHATQA_ENV`.

## Semantic matching and the judge

- `semantic_match` uses local **fastembed** embeddings when the model is already cached, or a
  dependency-free **lexical** similarity otherwise (`CHATQA_EMBEDDINGS_BACKEND=auto|fastembed|lexical`).
  Thresholds differ per backend, so they are set in the profile.
- `judge` sends the question, answer and optional context to Claude (`CHATQA_JUDGE_MODEL`, default
  `claude-opus-5-5`) with a strict JSON output schema, and passes when the score reaches `min_score`.
  Refusals and missing credentials give a **skip**, never a silent pass.

## Mock bot

`mockbot/` is a FastAPI app with deterministic logic (`brain.py`): fuzzy keyword NLU, slot filling,
multi-intent replies, quick replies, carousel, handoff, rate limiting, session timeout, PII masking,
analytics events, uploads, SSE and WebSocket, and fault injection (`X-Mock-Fault: 500|503|slow`).
Its chat widget has stable `data-testid` attributes, so it is a realistic, reproducible target.

`mockbot/assistant.py` is a second demo bot (TableBot): it takes actions, streams, speaks seven languages and answers
over Slack, WhatsApp, Teams and voice. The `X-Demo-Bug` header breaks it in 17 ways, and
`framework_tests/test_any_bot_type.py` proves that a real test catches each one.

## Discovery, evidence and history

- `chatqa/intake.py` lists every input a profile can have, its level (required / recommended / optional) and
  the tests it unlocks; `chatqa doctor` prints it with the question to ask the bot owner.
- `chatqa/discover.py` drives a real browser: it injects small JS helpers to find controls, watches DOM
  mutations to tell user and bot messages apart, and listens to network traffic. It writes only the URL
  and locators into the profile (`status: discovered`); everything else goes to `discovered/` for review.
- Locators may list `fallbacks`. Drivers try them only when the main locator finds nothing, and
  `drivers/healing.py` logs each use once, so a stale locator is fixed instead of silently patched.
- Each test carries an evidence label (`@pytest.mark.evidence`, or implied by `best_practice`), which is
  recorded in the results and shown in the dashboard.
- `reporting/history.py` appends one line per run to `reports/history/history.jsonl`; the dashboard shows the
  pass-rate trend and flaky tests (passed and failed in recent runs of the same profile and platform).
- `reporting/site.py` turns a results folder into a static site; `.github/workflows/pages.yml` publishes it.
