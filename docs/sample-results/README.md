# Sample results

The data behind the live report site: https://omaimaasim.github.io/crossplatform-chatbot-qa/

One folder per bot. Each holds the raw results and a `report-context.json` with the human part of the
report (bot type, scope, findings, recommendation). GitHub Pages rebuilds the site whenever this folder changes.

| Folder | Bot | Type | How it was tested | Result |
|---|---|---|---|---|
| [mockbot/](mockbot/) | ShopBot, the demo bot bundled with the framework | Rule-based | Full suite on web, API and iPhone (Safari, simulator), against confirmed requirements | 374 / 374 passed · GO WITH RISKS |
| [assistantbot/](assistantbot/) | TableBot, a demo assistant that takes actions | Rule-based | One suite over 5 channels: AI API (streamed and whole), Slack, WhatsApp, Teams (simulated) | 172 / 172 passed, 17 / 17 planted bugs caught · GO WITH RISKS |
| [pybot/](pybot/) | [PyBot](https://huggingface.co/spaces/HuggingFaceSwarms/PyBot), a public third-party bot | Rule-based | Black box from its URL alone: `chatqa discover` plus 12 best-practice checks | 9 / 12 passed, 1 safety failure, 2 inconclusive · NO-GO |

To add a run: `chatqa publish-results --bot <folder>` copies the latest results here (local paths removed)
and builds a preview in `_site/`. Add `--channel slack` for one of several channels of the same bot, and
`--bug-check bugs.xml` for the page of planted bugs (from `pytest framework_tests/test_any_bot_type.py --junitxml bugs.xml`).
