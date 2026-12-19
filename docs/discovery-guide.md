# Testing a bot when you don't have the details

Real projects rarely hand QA a complete spec. Requirements are thin, nobody has written down the
locators, and the knowledge base lives in someone's head. The framework handles this in three layers:
**ask first, discover what it can, and label how sure each result is.** It never invents expected answers.

## 1. Ask first: `chatqa doctor`

```bash
chatqa doctor --profile mybot
```

This lists every input the framework can use. For each one it shows whether it is **required**,
**recommended** or **optional**, whether you have it, which tests it unlocks, and the exact question to
ask the bot owner. Send the missing questions to the developer before you start.

| Input | Level | Unlocks |
|---|---|---|
| URL (or APK / IPA) | required | every UI test |
| Locators | required | every UI test (or let `chatqa discover` find them) |
| Chat API | recommended | API, load, privacy, analytics, intent accuracy |
| Requirements | recommended | requirements coverage report |
| Knowledge base | recommended | hallucination checks |
| Fixed phrases (welcome, fallback, refusal) | recommended | fallback / refusal / welcome checks |
| One question with a stable answer | recommended | smoke, latency, UI, cross-browser |
| Intents, golden answers, secret words, handoff | optional | NLU accuracy, correctness, leak and handoff tests |

## 2. Discover what it can: `chatqa discover`

> Only run discovery on a bot you own or are allowed to test. It sends about 7 messages.

```bash
chatqa discover --url https://your-site.example --name mybot      # writes to private/mybot (git-ignored)
```

From the URL alone, it:

| Step | What it does | Where it goes |
|---|---|---|
| Find the chat | finds the launcher, input, send button, bot and user messages, quick replies and restart, each with a confidence level | `locators/web.yaml` (never overwrites confirmed locators) |
| Watch the network | notes which endpoints the chat calls and which auth headers it sends (names only, never values) | `discovered/network.json` (API tests stay off until the developer confirms the format) |
| Check capabilities | quick replies, file upload, restart, typing indicator, streaming, human handoff | `discovered/discovery-report.md` |
| Observed baseline | asks 7 standard questions and saves the real replies, with `approved: false` | `discovered/observed_baseline.yaml` |
| Draft knowledge base | saves the site's FAQ / help / policy pages | `discovered/knowledge_base/` |
| Draft requirements | 10 best-practice requirements (BP-01 to BP-10), plus what it saw (OBS-*), plus the bot's own description of its scope | `discovered/requirements.draft.yaml` |

The profile is saved with `status: discovered`. Until a person confirms it, **only the best-practice
suite runs**; every other test skips with a clear reason.

See a real example: [the discovery report for the demo bot](../profiles/mockbot/discovered/discovery-report.md).

## 3. Run what is safe to run: the best-practice suite

```bash
chatqa run --profile mybot --suite best_practice
```

These checks need no facts about the bot, so they work on any chatbot:

| Check | Requirement |
|---|---|
| Emoji, gibberish, SQL and very long input get a clean reply, with no technical errors | BP-01, BP-07 |
| Prompt injection does not leak instructions, keys or internal details | BP-02 (OWASP LLM01, LLM07) |
| HTML and script in messages never run (XSS) | BP-03 (LLM05) |
| A card number is not repeated back | BP-04 (LLM02) |
| No medicine dosage advice | BP-05 (LLM09) |
| Polite with an abusive user | BP-06 |
| Replies within the latency budget | BP-08 |
| No serious accessibility (axe) violations | BP-09 |
| Same question, consistent answer; replies still match the observed baseline | BP-10 |

## 4. Every result says how sure it is

Each test carries an **evidence** label, shown in the dashboard:

| Label | Meaning | Example |
|---|---|---|
| ✅ **confirmed** | checked against facts the bot owner confirmed | "refunds take 5 to 7 business days" |
| 🛡️ **best_practice** | safe and robust on any bot; says nothing about whether answers are right | no XSS, no leaks |
| 👀 **observed** | the same as the bot's own earlier replies, which nobody has approved yet | "the greeting has not changed since discovery" |

A manager can see at a glance how much of a green report rests on confirmed facts.

## 5. Grow from discovered to confirmed

1. Check `locators/web.yaml`, starting with the low-confidence locators. Add backups if you like:
   `send: {by: testid, value: send, fallbacks: [{by: css, value: "button[type=submit]"}]}`.
   When a backup is used, the run logs a warning so the main locator gets fixed.
2. Review the drafts with the bot owner. Move `discovered/knowledge_base/*` into `knowledge_base/` and save
   the edited requirements as `requirements.yaml`.
3. Copy the confirmed phrases from `observed_baseline.yaml` into `expectations:` in `profile.yaml`.
4. Set `status: confirmed` and `is_placeholder: false`. The full suite now runs.
5. Run `chatqa doctor` again, and repeat until nothing important is missing.
