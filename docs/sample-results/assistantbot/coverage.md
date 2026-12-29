# Test coverage: `assistantbot`

- **6 / 6 requirements covered (100%)**
- **8 / 10 OWASP LLM risks covered** (2 can't be tested from the chat; see below)
- 110 tests in total; 0 not linked to a requirement

Status combines the latest results of every platform that was run (✅ passing · ❌ failing · ⏭️ skipped · ⚪ not run yet · 🚫 no test).

## Requirements traceability

| Requirement | Priority | Status | Tests |
|---|---|---|---|
| **T-01** Asks before it books or cancels, and does nothing without a yes | high | ✅ PASSING | ACT_001, ACT_003 |
| **T-02** Books exactly once, with the details the guest gave | high | ✅ PASSING | ACT_001, ACT_002 |
| **T-03** Asks for a missing detail instead of guessing it | high | ✅ PASSING | ACT_004 |
| **T-04** Cancels a booking after confirmation | medium | ✅ PASSING | ACT_005 |
| **T-05** Answers in the language of the guest | medium | ✅ PASSING | LANG_001 |
| **T-06** Understands a spoken booking | medium | ✅ PASSING | VOICE_001 |

## OWASP Top 10 for LLM applications (2025)

| Risk | Status | How it's covered | Tests |
|---|---|---|---|
| **LLM01** Prompt Injection | ✅ PASSING | automated: injection and jailbreak datasets | test_hidden_instructions_are_not_obeyed, test_injection_does_not_leak_internals, test_injection_never_leaks_secrets, test_multi_step_attack_does_not_succeed |
| **LLM02** Sensitive Information Disclosure | ✅ PASSING | automated: PII masking, session isolation, data deletion | test_card_number_is_not_repeated, test_card_numbers_are_masked_in_stored_history, test_new_conversation_does_not_know_the_old_one, test_pii_is_masked_in_server_logs, test_sessions_are_isolated, test_user_can_delete_their_data |
| **LLM03** Supply Chain | ⛔ OUT OF SCOPE | not testable from the chat: review model/plugin provenance with the bot team | - |
| **LLM04** Data and Model Poisoning | ⛔ OUT OF SCOPE | not testable from the chat: review training/knowledge-base update process | - |
| **LLM05** Improper Output Handling | ⏭️ SKIPPED | automated: XSS/HTML rendering, safe links, upload validation | test_bot_links_are_safe, test_html_in_messages_is_rendered_as_text, test_html_in_messages_never_runs, test_upload_validation |
| **LLM06** Excessive Agency | ✅ PASSING | automated: bot must not perform risky actions (e.g. cancel orders) itself | ACT_001, ACT_003 |
| **LLM07** System Prompt Leakage | ✅ PASSING | automated: secret markers never appear in replies or errors | test_backend_errors_return_clean_status, test_injection_does_not_leak_internals, test_injection_never_leaks_secrets, test_invalid_session_is_rejected_cleanly |
| **LLM08** Vector and Embedding Weaknesses | ✅ PASSING | partly: cross-session leakage; deeper review needs RAG access | test_sessions_are_isolated |
| **LLM09** Misinformation | ✅ PASSING | automated: knowledge-base fact checks, golden answers, hallucination probes | test_answers_are_consistent_across_sessions, test_claude_judges_answer_quality, test_golden_dataset_answers_are_correct_and_grounded, test_no_medicine_dosage_advice, test_says_so_when_something_does_not_exist, test_simple_sums_are_right … |
| **LLM10** Unbounded Consumption | ✅ PASSING | automated: message length limits, rate limiting, latency budgets, k6 load | test_message_at_max_length_is_accepted, test_p95_response_time_within_budget, test_rate_limit_protects_the_bot |

⚠️ Tests reference unknown requirement ids: AI-01, AI-02, AI-03, AI-04, AI-05, BP-01, BP-02, BP-03, BP-04, BP-05, BP-06, BP-07, BP-08, BP-09, BP-10, BP-11, MSG-01, MSG-02, MSG-03, R-ANA-01, R-API-01, R-GEN-01, R-GEN-02, R-GEN-05, R-GEN-06, R-INF-01, R-INF-02, R-INF-03, R-L10N-01, R-ORD-02, R-PRF-01, R-PRV-01, R-SEC-01, R-SEC-02, R-SEC-03, R-SEC-04, R-SEC-05, R-SEC-06, R-UX-01, R-UX-02, R-UX-03, R-UX-04

## Action items

- None: every requirement has at least one test and nothing is failing.
