"""Credential redaction for debug logging.

``clientToken`` is ``user_id|auth_token|app_client_id``: every
StateController request carries it, and the AWS-IoT-shaped cloud echoes it
back in command responses. Logging a raw response at DEBUG therefore wrote a
live auth token into a log the README asks users to attach to public GitHub
issues. Wrap any raw cloud payload in :class:`Redacted` before logging it.

(Diagnostics downloads use HA's ``async_redact_data`` with their own key set
in ``diagnostics.py``; this module is only for log records.)
"""

from __future__ import annotations

import json
from typing import Any

#: Keys whose values are credentials, wherever they appear in a payload.
LOG_REDACT_KEYS = frozenset({
    "clientToken", "authentication_token", "id_token", "IdToken",
    "refresh_token", "RefreshToken", "AccessToken", "access_token",
    "session_id", "password",
})


def redact_for_log(value: Any) -> Any:
    """Return a copy of ``value`` with credential-keyed values masked."""
    if isinstance(value, dict):
        return {
            k: "**REDACTED**" if k in LOG_REDACT_KEYS else redact_for_log(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_for_log(v) for v in value]
    if isinstance(value, str) and value[:1] in ("{", "["):
        # Raw websocket text frame: redact the parsed form when it is JSON.
        try:
            return redact_for_log(json.loads(value))
        except ValueError:
            return value
    return value


class Redacted:
    """Lazy log argument: redacts only if the record is actually emitted.

    ``_LOGGER.debug("x: %s", Redacted(payload))`` keeps the lazy-logging
    rule (CI's ruff G004): at a 3s poll an eager deep copy of every payload
    would cost CPU with debug logging off.
    """

    __slots__ = ("_value",)

    def __init__(self, value: Any) -> None:
        self._value = value

    def __str__(self) -> str:
        return str(redact_for_log(self._value))
