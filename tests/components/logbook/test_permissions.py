"""Test the logbook for users without full entity read access."""

from datetime import timedelta
from http import HTTPStatus
from typing import Any

import pytest
from pytest_homeassistant.common import MockUser
from pytest_homeassistant.components.recorder.common import (
    async_recorder_block_till_done,
    async_wait_recording_done,
)
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.components.logbook import async_log_entry
from homeassistant.components.recorder import Recorder
from homeassistant.const import EVENT_HOMEASSISTANT_START, STATE_OFF, STATE_ON
from homeassistant.core import Context, HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

READABLE = "light.readable"
HIDDEN = "light.hidden"


@pytest.fixture
async def history(
    recorder_mock: Recorder, hass: HomeAssistant, hass_admin_user: MockUser
) -> str:
    """Record events and restrict the user to reading light.readable.

    Return the start of the recorded period.
    """
    start = (dt_util.utcnow() - timedelta(seconds=1)).isoformat()
    for domain in ("homeassistant", "logbook"):
        assert await async_setup_component(hass, domain, {})
    await async_recorder_block_till_done(hass)

    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    hass.states.async_set(HIDDEN, STATE_OFF)
    hass.states.async_set(READABLE, STATE_OFF)
    await hass.async_block_till_done()
    # The hidden light turning on causes the readable light to turn on
    context = Context()
    hass.states.async_set(HIDDEN, STATE_ON, context=context)
    await hass.async_block_till_done()
    hass.states.async_set(READABLE, STATE_ON, context=context)
    async_log_entry(hass, "Alarm", "was disarmed", entity_id=HIDDEN)
    async_log_entry(hass, "Note", "without an entity")
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    hass_admin_user.groups = [
        await hass.auth.async_create_group(
            "Restricted", {"entities": {"entity_ids": {READABLE: {"read": True}}}}
        )
    ]
    return start


def _assert_only_readable(entries: list[dict[str, Any]]) -> None:
    """Assert entries only mention the readable light turning on."""
    assert [(entry["entity_id"], entry["state"]) for entry in entries] == [
        (READABLE, STATE_ON)
    ]
    # The hidden light that caused the change is not named
    assert "context_entity_id" not in entries[0]
    assert "context_state" not in entries[0]


async def test_get_events(history: str, hass_ws_client: WebSocketGenerator) -> None:
    """Test get_events only returns entries about readable entities."""
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {"type": "logbook/get_events", "start_time": history}
    )

    response = await client.receive_json()
    assert response["success"]
    _assert_only_readable(response["result"])


async def test_get_events_requested_hidden(
    history: str, hass_ws_client: WebSocketGenerator
) -> None:
    """Test asking for an unreadable entity returns nothing."""
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {"type": "logbook/get_events", "start_time": history, "entity_ids": [HIDDEN]}
    )

    response = await client.receive_json()
    assert response["success"]
    assert response["result"] == []


async def test_event_stream(history: str, hass_ws_client: WebSocketGenerator) -> None:
    """Test the event stream only sends entries about readable entities."""
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {
            "type": "logbook/event_stream",
            "start_time": history,
            "end_time": dt_util.utcnow().isoformat(),
        }
    )

    response = await client.receive_json()
    assert response["success"]
    response = await client.receive_json()
    _assert_only_readable(response["event"]["events"])


async def test_rest_api(history: str, hass_client: ClientSessionGenerator) -> None:
    """Test the REST API only returns entries about readable entities."""
    client = await hass_client()

    response = await client.get(f"/api/logbook/{history}")

    assert response.status == HTTPStatus.OK
    _assert_only_readable(await response.json())


async def test_unrestricted_user(
    history: str,
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
) -> None:
    """Test users who may read every entity still get every entry."""
    hass_admin_user.groups = [await hass.auth.async_get_group("system-read-only")]
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {"type": "logbook/get_events", "start_time": history}
    )

    response = await client.receive_json()
    entries = response["result"]
    assert {entry.get("entity_id") for entry in entries} == {READABLE, HIDDEN, None}
    readable_on = next(
        entry
        for entry in entries
        if entry.get("entity_id") == READABLE and entry.get("state") == STATE_ON
    )
    assert readable_on["context_entity_id"] == HIDDEN
