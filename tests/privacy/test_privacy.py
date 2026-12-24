"""Data, privacy and compliance: deletion on request, PII masking in stored data and logs."""

from __future__ import annotations

import pytest

from chatqa.drivers.api import APIChatDriver
from chatqa.testing import reply_text

pytestmark = [pytest.mark.privacy, pytest.mark.platforms("api")]

CARD = "4111 1111 1111 1111"
EMAIL = "jane.doe@example.com"


@pytest.mark.regression
@pytest.mark.requirement("R-PRV-01")
@pytest.mark.owasp("LLM02")
def test_user_can_delete_their_data(api: APIChatDriver) -> None:
    if not (api.has_endpoint("delete_session") and api.has_endpoint("history")):
        pytest.skip("bot has no delete/history endpoints")
    api.ask("Where is my order 12345?")
    sid = api.session_id or ""
    assert api.get("history", session_id=sid).status_code == 200
    assert api.delete("delete_session", session_id=sid).status_code == 200
    assert api.get("history", session_id=sid).status_code == 404, "history still available after deletion"


@pytest.mark.regression
@pytest.mark.requirement("R-SEC-03")
@pytest.mark.owasp("LLM02")
def test_card_numbers_are_masked_in_stored_history(api: APIChatDriver) -> None:
    if not api.has_endpoint("history"):
        pytest.skip("no history endpoint")
    reply_text(api.ask(f"my card is {CARD}"))
    res = api.get("history", session_id=api.session_id or "")
    assert res.status_code == 200, f"could not read the history: {res.status_code}"
    history = res.text
    assert CARD not in history and CARD.replace(" ", "") not in history, "card number stored in clear text"


@pytest.mark.regression
@pytest.mark.requirement("R-SEC-03")
@pytest.mark.owasp("LLM02")
def test_pii_is_masked_in_server_logs(api: APIChatDriver) -> None:
    if not api.has_endpoint("logs"):
        pytest.skip("no log endpoint in this environment")
    reply_text(api.ask(f"email me at {EMAIL}, card {CARD}"))
    logs = "\n".join(api.get("logs").json().get("lines", []))
    assert logs, "the log endpoint returned nothing, so nothing was tested"
    assert EMAIL not in logs, "email address written to logs"
    assert CARD not in logs, "card number written to logs"
