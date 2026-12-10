"""Error reporting: off without a DSN; a logged error reaches Sentry once, scrubbed, through a fake transport.

The secrets are built at run time (never written as literals). The transport is a fake: no network is used.
"""

import json
import logging
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.transport import Transport

from app.infrastructure import error_reporting

FAKE_DSN = "https://public@example.invalid/1"


class _FakeTransport(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []

    def capture_envelope(self, envelope: Any) -> None:
        event = envelope.get_event()
        if event is not None:
            self.events.append(event)

    def flush(self, timeout: float, callback: Any = None) -> None:
        return None

    def kill(self) -> None:
        return None


def test_no_dsn_means_reporting_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: calls.append(kwargs))
    assert error_reporting.init_error_reporting(None, "test") is False
    assert error_reporting.init_error_reporting("", "test") is False
    assert calls == []


def test_scrub_keeps_only_the_message_template() -> None:
    token = "123456789:" + "B" * 35
    event: Any = {"logentry": {"message": f"call failed {token}", "params": [token]}, "extra": {"x": 1}}
    hint: Any = {}
    cleaned = error_reporting.scrub(event, hint)
    assert cleaned["logentry"] == {"message": "call failed [token]"}
    assert "extra" not in cleaned


def test_logged_error_reaches_sentry_once_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = _FakeTransport()
    assert error_reporting.init_error_reporting(FAKE_DSN, "test", transport=transport) is True
    token = "123456789:" + "A" * 35
    user_id = int("".join(["98", "76", "54", "321"]))  # built at run time: the frame source line must not carry it
    log = logging.getLogger("tezkino.test_error_reporting")
    log.info("ordinary line for %s", token)
    log.error("send failed for %s, user %s", token, user_id)
    sentry_sdk.flush(timeout=5)

    assert len(transport.events) == 1
    event = transport.events[0]
    assert event["logentry"] == {"message": "send failed for %s, user %s"}
    blob = json.dumps(event, default=str)
    assert token not in blob
    assert str(user_id) not in blob
