"""Client-level remote-steering tests.

Issues #105 / #107 / #108 added remote control for the cyclonext family. Its
wire format differs from vr/vortrax, so both paths are locked here at the
``set_cleaner_state`` boundary — what actually goes to the cloud:

* vr / vortrax — enter remote mode once (``setCleanerState`` ``state=2``),
  then ``setRemoteSteeringControl`` ``rmt_ctrl=N``; stop sends ``rmt_ctrl=0``
  and exits with ``state=0``. Unchanged by the cyclonext work.
* cyclonext — one ``setCleanerState`` frame per press under ``robot.1``
  with ``mode=2`` + ``direction``; stop is the plain ``mode=0`` frame.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.vacuum import VacuumActivity


def _client(device_type: str) -> Any:
    from custom_components.iaqualink_robots.client import AqualinkClient

    c = AqualinkClient.__new__(AqualinkClient)
    c._id = "uid"
    c._auth_token = "tok"
    c._app_client_id = "app"
    c._serial = "SER"
    c._device_type = device_type
    c._remote_control_active = False
    c._last_remote_move = 0.0
    c._activity = VacuumActivity.IDLE
    c.set_cleaner_state = AsyncMock(return_value={})
    return c


def _sent(client: Any) -> list[tuple[str, dict[str, Any]]]:
    """(action, desired.equipment) for every frame sent, in order."""
    return [
        (
            call.args[0]["action"],
            call.args[0]["payload"]["state"]["desired"]["equipment"],
        )
        for call in client.set_cleaner_state.await_args_list
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,direction",
    [
        ("remote_forward", 1),
        ("remote_backward", 2),
        ("remote_rotate_right", 3),
        ("remote_rotate_left", 4),
    ],
)
async def test_cyclonext_steering_sends_single_mode_2_frame(
    method: str, direction: int
) -> None:
    client = _client("cyclonext")

    await getattr(client, method)()

    assert _sent(client) == [
        ("setCleanerState", {"robot.1": {"mode": 2, "direction": direction}})
    ]
    sent = client.set_cleaner_state.await_args.args[0]
    assert sent["namespace"] == "cyclonext"
    assert sent["target"] == "SER"
    assert client._remote_control_active is True


@pytest.mark.asyncio
async def test_cyclonext_repeated_presses_never_send_vr_frames() -> None:
    """No enter-remote-mode step and no ``rmt_ctrl`` on cyclonext, ever."""
    client = _client("cyclonext")

    await client.remote_forward()
    await client.remote_rotate_left()

    assert _sent(client) == [
        ("setCleanerState", {"robot.1": {"mode": 2, "direction": 1}}),
        ("setCleanerState", {"robot.1": {"mode": 2, "direction": 4}}),
    ]


@pytest.mark.asyncio
async def test_cyclonext_stop_sends_mode_0_and_leaves_remote_mode() -> None:
    client = _client("cyclonext")
    await client.remote_forward()
    client.set_cleaner_state.reset_mock()

    await client.remote_stop()

    assert _sent(client) == [("setCleanerState", {"robot.1": {"mode": 0}})]
    assert client._remote_control_active is False


@pytest.mark.asyncio
async def test_cyclonext_remote_stop_does_not_cancel_running_cycle() -> None:
    """``mode=0`` also ends a cleaning cycle. A Remote Stop while the robot is
    cleaning — and was not just steered — must send nothing, or an accidental
    press / a "make sure it's not moving" automation cancels a scheduled clean.
    """
    client = _client("cyclonext")
    client._activity = VacuumActivity.CLEANING

    await client.remote_stop()

    client.set_cleaner_state.assert_not_awaited()
    assert client._remote_control_active is False


@pytest.mark.asyncio
async def test_cyclonext_remote_stop_right_after_steering_is_sent() -> None:
    """Steer then stop before the next poll: the parsed activity may still say
    cleaning, but the robot is in remote mode, so the stop must go out."""
    client = _client("cyclonext")
    client._activity = VacuumActivity.CLEANING
    await client.remote_forward()
    client.set_cleaner_state.reset_mock()

    await client.remote_stop()

    assert _sent(client) == [("setCleanerState", {"robot.1": {"mode": 0}})]


@pytest.mark.asyncio
async def test_cyclonext_stale_steering_does_not_cancel_later_cycle() -> None:
    """Jogged long ago, then a cycle started: the old steering must not make
    Remote Stop kill the new cycle."""
    client = _client("cyclonext")
    await client.remote_forward()
    client._last_remote_move -= client._REMOTE_STOP_GRACE_SECONDS + 1
    client._activity = VacuumActivity.CLEANING
    client.set_cleaner_state.reset_mock()

    await client.remote_stop()

    client.set_cleaner_state.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("family", ["vr", "vortrax"])
async def test_vr_family_wire_sequence_unchanged(family: str) -> None:
    """Regression guard: folding the five methods into ``_remote_move`` must
    not change what vr/vortrax send."""
    client = _client(family)

    await client.remote_forward()
    await client.remote_backward()
    await client.remote_rotate_left()
    await client.remote_rotate_right()
    await client.remote_stop()

    assert _sent(client) == [
        ("setCleanerState", {"robot": {"state": 2}}),
        ("setRemoteSteeringControl", {"robot": {"rmt_ctrl": 1}}),
        ("setRemoteSteeringControl", {"robot": {"rmt_ctrl": 2}}),
        ("setRemoteSteeringControl", {"robot": {"rmt_ctrl": 4}}),
        ("setRemoteSteeringControl", {"robot": {"rmt_ctrl": 3}}),
        ("setRemoteSteeringControl", {"robot": {"rmt_ctrl": 0}}),
        ("setCleanerState", {"robot": {"state": 0}}),
    ]
    assert client._remote_control_active is False


@pytest.mark.asyncio
@pytest.mark.parametrize("family", ["cyclobat", "i2d_robot"])
@pytest.mark.parametrize(
    "method",
    ["remote_forward", "remote_backward", "remote_rotate_left",
     "remote_rotate_right", "remote_stop"],
)
async def test_unsupported_family_raises_and_sends_nothing(
    family: str, method: str
) -> None:
    """Pre-change these logged a warning and returned, which the button
    rendered as a successful press. Now they raise (the button wraps it in
    ``HomeAssistantError``) and nothing reaches the cloud."""
    client = _client(family)

    with pytest.raises(ValueError):
        await getattr(client, method)()

    client.set_cleaner_state.assert_not_awaited()
