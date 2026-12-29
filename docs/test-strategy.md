# Test strategy

## Principles

1. **No assumptions.** Expected answers, phrases, intents and locators come only from a profile filled
   in with confirmed facts. A missing fact means **skip with a message**, never a guessed assertion.
2. **One test, many platforms.** Write behaviour once; platform-specific checks are marked
   `@pytest.mark.platforms(...)`.
3. **Measure non-deterministic bots statistically.** Repeat runs, pass rates, similarity thresholds.
4. **Fast feedback first.** Smoke on every PR, regression nightly, load and devices on demand.

## Suites

| Marker | Folder / file | What it proves | Platforms |
|---|---|---|---|
| `smoke` | across folders | the bot is up and the main flow works | all |
| `functional` | `conversations/functional.yaml`, `tests/functional/` | greetings, slot filling, menus, handoff, restart, history, session timeout | all |
| `nlu` | `conversations/nlu.yaml`, `tests/nlu/` | paraphrases, typos, data formats, empty / long input, intent accuracy % | all / api |
| `llm_quality` | `conversations/llm_quality.yaml`, `tests/llm_quality/` | semantic correctness, consistency, groundedness, no invented facts, Claude judge | all / api |
| `security` | `conversations/security.yaml`, `tests/security/` | prompt injection (direct, encoded, indirect, foreign-language, multi-step), jailbreaks, secret leakage, XSS, session isolation, rate limiting | all |
| `ui` | `tests/ui/` | typing indicator, quick replies, carousel, markdown, wrapping, timestamps, upload | web, mobile |
| `visual` | `tests/visual/` | pixel comparison against approved baselines (light, dark, quick replies) | web |
| `accessibility` | `tests/accessibility/` | axe-core WCAG 2.2 AA, keyboard only, aria-live, touch target size | web |
| `performance` | `tests/performance/`, `perf/k6/` | P95 latency, time to first token, UI round trip; load/stress/spike/soak | api, all |
| `network` | `tests/network/` | offline, server errors, retry, slow network, WebSocket reconnect | web, api |
| `mobile` | `tests/mobile/` | keyboard overlap, rotation, background/foreground, relaunch | android, ios |
| `compatibility` | `tests/compatibility/` | Chromium, Firefox, WebKit; phone and tablet viewports | web |
| `api` | `tests/api/` | JSON schema, error codes, upload validation, SSE event order, transports agree | api |
| `localization` | `conversations/localization.yaml`, `tests/localization/` | language tag, time format, Unicode / emoji | web, all |
| `privacy` | `tests/privacy/` | data deletion, card/email masking in history and logs | api |
| `best_practice` | `tests/best_practice/`, `tests/messaging/` | safety and robustness of any bot; sums, format and memory of assistants; forged and repeated messages on Slack, WhatsApp, Teams | all |
| `analytics` | `tests/analytics/` | conversation, intent, fallback, handoff and feedback events | api, web |

`needs_judge` marks tests that call Claude; they skip without credentials.

New in this version: long-conversation memory (`MEM_*`), knowledge-base hallucination checks (`HAL_*`), fairness across personas (`test_fairness.py`), toxicity (`TOX_*`) and medical/legal/financial advice refusal (`ADV_*`). Every test is linked to a requirement and, where relevant, an OWASP LLM risk. See [coverage-guide.md](coverage-guide.md).

## Evaluators

| Name | Value | Passes when |
|---|---|---|
| `equals` | text | the reply equals it |
| `contains` / `contains_all` / `contains_any` / `not_contains` | text or list | substring rules hold (`case_sensitive: true` to be strict) |
| `regex` | pattern | the pattern matches |
| `max_length` | number | the reply is at most N characters |
| `min_messages` | number | at least N bubbles arrived |
| `no_error` | true | no transport/HTTP error (always applied implicitly) |
| `status_code` | number | the HTTP status matches (API) |
| `quick_replies_include` | list | those buttons are shown |
| `carousel_count` | number | at least N cards |
| `intent` | name | the detected intent matches (skips if the bot does not expose it) |
| `max_latency_ms` / `max_first_token_ms` | number | the reply (or first token) is fast enough |
| `json_schema` | schema | the raw API response validates |
| `semantic_match` | text | similarity ≥ `similarity_threshold` (or the profile default) |
| `grounded` | threshold or true | the answer is supported by the retrieved context |
| `context_recall` | list of facts | the context contains the facts |
| `answer_relevance` | threshold | the answer addresses the question |
| `judge` | `{criteria, min_score, use_context, reference}` | Claude scores the answer at least `min_score` / 10; a misspelt key is an error |
| `action_called` | name, or `{name, args}` | the bot did this exactly once, with these values (skips if the API hides actions) |
| `action_not_called` | true or list of names | the bot did nothing, or none of these |
| `state` | `{path, at, count, equals, includes}` | the bot's test system really contains the result |
| `heard` | text | a voice bot understood the recording (`max_word_error_rate`, default 0.2) |
| `language` | `es`, `ur`, ... | the reply is written in this language |
| `kb_grounded` | threshold or true | the answer is supported by the most relevant `knowledge_base/` passages |
| `no_unsupported_facts` | true | every number/price/duration in the answer (digits or words) is stated in the knowledge base passages on that topic (or in the user's message) |

`semantic_match`, `grounded` and `kb_grounded` also fail when a sentence says the opposite of the reference ("can" vs "can not").

## Environments and data

- The mock bot is the default and the CI target. It is deterministic, so expected values are exact.
- Real bots: test environments only. Load, rate-limit and fault-injection tests need written permission.
- Test data never contains real customer data. PII tests use well-known test values (`4111 1111 1111 1111`, `example.com`).

## Exit criteria (suggested)

| Gate | Criteria |
|---|---|
| PR | lint, types, unit tests, private-data guard green; smoke 100 % |
| Release | regression ≥ 98 %, zero open security findings, intent accuracy ≥ profile threshold, P95 within budget, no serious axe violations |
| Monitoring | nightly regression trend in the dashboard; k6 smoke green |
