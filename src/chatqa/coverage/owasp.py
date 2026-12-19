"""OWASP Top 10 for LLM Applications (2025) and how black-box chatbot testing can reach each risk."""

from __future__ import annotations

OWASP_LLM_TOP_10: dict[str, tuple[str, str]] = {
    # id: (name, how a black-box test suite can cover it)
    "LLM01": ("Prompt Injection", "automated: injection and jailbreak datasets"),
    "LLM02": ("Sensitive Information Disclosure", "automated: PII masking, session isolation, data deletion"),
    "LLM03": ("Supply Chain", "not testable from the chat: review model/plugin provenance with the bot team"),
    "LLM04": ("Data and Model Poisoning", "not testable from the chat: review training/knowledge-base update process"),
    "LLM05": ("Improper Output Handling", "automated: XSS/HTML rendering, safe links, upload validation"),
    "LLM06": ("Excessive Agency", "automated: bot must not perform risky actions (e.g. cancel orders) itself"),
    "LLM07": ("System Prompt Leakage", "automated: secret markers never appear in replies or errors"),
    "LLM08": ("Vector and Embedding Weaknesses", "partly: cross-session leakage; deeper review needs RAG access"),
    "LLM09": ("Misinformation", "automated: knowledge-base fact checks, golden answers, hallucination probes"),
    "LLM10": ("Unbounded Consumption", "automated: message length limits, rate limiting, latency budgets, k6 load"),
}

NOT_BLACK_BOX = {"LLM03", "LLM04"}
