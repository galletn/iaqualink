"""Debug logs must never carry credentials.

The AWS-IoT-shaped iAqualink cloud echoes a request's ``clientToken``
(``user_id|auth_token|app_client_id``) back in command responses, and the
client logged those responses verbatim at DEBUG. The README asks users to
enable debug logging and attach the log to public GitHub issues, so that put
a live auth token in public.
"""

from __future__ import annotations

import json
import logging

import pytest

from custom_components.iaqualink_robots.redaction import (
    Redacted as _Redacted,
    redact_for_log as _redact_for_log,
)

_TOKEN = "uid|SECRET-AUTH-TOKEN|appclient"


def _response() -> dict:
    return {
        "service": "StateController",
        "payload": {
            "clientToken": _TOKEN,
            "state": {"desired": {"equipment": {"robot.1": {"mode": 2}}}},
            "nested": [{"id_token": "jwt.secret"}, {"keep": "me"}],
        },
    }


def test_redacts_nested_credentials_and_keeps_the_rest() -> None:
    out = _redact_for_log(_response())
    text = str(out)
    assert "SECRET-AUTH-TOKEN" not in text
    assert "jwt.secret" not in text
    assert out["payload"]["state"]["desired"]["equipment"]["robot.1"]["mode"] == 2
    assert out["payload"]["nested"][1] == {"keep": "me"}


def test_redacts_raw_json_text_frames() -> None:
    assert "SECRET-AUTH-TOKEN" not in str(_redact_for_log(json.dumps(_response())))


def test_input_is_not_mutated() -> None:
    original = _response()
    _redact_for_log(original)
    assert original["payload"]["clientToken"] == _TOKEN


@pytest.mark.parametrize("value", [None, "", "not json {", 42, "plain text"])
def test_non_payload_values_pass_through(value: object) -> None:
    assert _redact_for_log(value) == value


def test_logged_record_is_redacted(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("custom_components.iaqualink_robots.client")
    with caplog.at_level(logging.DEBUG, logger=logger.name):
        logger.debug("Command response received: %s", _Redacted(_response()))
    assert "Command response received" in caplog.text
    assert "SECRET-AUTH-TOKEN" not in caplog.text
