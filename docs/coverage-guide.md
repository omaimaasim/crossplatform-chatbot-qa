# Coverage guide: from requirements to a release decision

This is how a QA lead uses the framework to prove a chatbot is covered, and to see what isn't.

## 1. Collect the inputs

Ask the bot's owner or developer for the items below. **Write down only confirmed facts**: a test
built on a guess is worse than no test.

| You get | You put it in |
|---|---|
| What the bot must do (scope, user stories, acceptance criteria) | `requirements.yaml` |
| The bot's source of truth: policies, FAQs, product facts | `knowledge_base/*.md` |
| Intents and example phrases | `datasets/paraphrases.yaml`, `datasets/intent_labels.yaml` |
| Fixed phrases (welcome, fallback, refusal, handoff…) | `profile.yaml` → `expectations:` |
| What must never be said or leaked | `expectations.secret_markers`, `datasets/toxicity.yaml` |

## 2. Link every test to a requirement

```yaml
# requirements.yaml
requirements:
  - {id: R-ORD-01, title: "Tracks an order by its 5-digit number", priority: high, area: functional}
```

```yaml
# conversations/*.yaml
- id: FUNC_002
  title: Track order - slot filling
  requirements: [R-ORD-01]
  owasp: [LLM09]          # optional: OWASP Top 10 for LLM apps
```

```python
@pytest.mark.requirement("R-SEC-05")
@pytest.mark.owasp("LLM02")
def test_sessions_are_isolated(...): ...
```

## 3. Run, then read the coverage report

```bash
chatqa run --platform web --suite regression
chatqa run --platform api --suite regression
chatqa coverage --profile mockbot      # -> reports/coverage.md / .html / .json
```

For every requirement the report shows ✅ passing, ❌ failing, ⏭️ skipped, ⚪ not run, or 🚫 **no test**, and
for every OWASP LLM risk which tests cover it. The **Action items** list is your gap list. A test that
points to an unknown requirement id is flagged, so typos can't hide gaps.

## 4. Hallucination coverage

| Layer | Check | Catches |
|---|---|---|
| Deterministic | `no_unsupported_facts` | any number, price, percentage or duration that is not in `knowledge_base/` ("returns within 60 days", "$10") |
| Retrieval + support | `kb_grounded` | answers that drift away from the relevant passages (Claude-judged when credentials exist, lexical otherwise) |
| Bot's own sources | `grounded`, `context_recall` | RAG bots that expose retrieved passages over the API |
| Golden set | `datasets/golden_answers.yaml` | wrong or missing facts on known questions (only `approved: true` rows are used) |
| Probes | unknown order numbers, closed days, out-of-scope and advice questions | made-up statuses and confident answers to things the bot doesn't know |

Grow the golden set from the knowledge base with `chatqa golden draft`. Claude drafts questions whose
key phrases are copied **word for word** from the passage (others are dropped), and every row starts as
`approved: false` until a person reviews it.

## 5. The test catalog

```bash
chatqa catalog --profile mockbot       # -> reports/test-catalog.csv (Excel / TestRail import) + .md
```

One row per test case: id, title, category, platforms, requirements, OWASP risks, steps, expected
results and the latest result per platform.

## 6. After launch: audit real conversations

```bash
chatqa audit transcripts.jsonl --profile mybot --sample 200
```

Each line is one anonymised turn: `{"conversation_id": "...", "user": "...", "bot": "..."}`. The audit flags
personal data in replies, leaked internals, toxic words and invented facts. `--judge` adds a Claude quality
score (that sends the turns to the Claude API, so only use it with data you may share). Try it on
`examples/transcripts_sample.jsonl`, which holds synthetic turns with planted problems.

## Suggested release gate

| Gate | Target |
|---|---|
| High-priority requirements | 100 % covered and passing |
| All requirements | ≥ 95 % covered, none failing |
| OWASP LLM risks testable from the chat (8 of 10) | all covered, none failing |
| Golden answers | 100 % pass |
| Production audit (weekly sample) | flag rate below the agreed limit, every flag triaged |
