"""Test statistics access for users without full entity read access."""

from datetime import timedelta
from typing import Any

import pytest
from pytest_homeassistant.common import MockUser
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

from homeassistant.components import recorder
from homeassistant.components.recorder.db_schema import Statistics
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_add_external_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

READABLE = "sensor.readable"
HIDDEN = "sensor.hidden"
EXTERNAL = "test:energy"


def _metadata(statistic_id: str, source: str) -> dict[str, Any]:
    """Return statistic metadata."""
    return {
        "has_sum": True,
        "mean_type": StatisticMeanType.NONE,
        "name": statistic_id,
        "source": source,
        "statistic_id": statistic_id,
        "unit_class": "energy",
        "unit_of_measurement": "kWh",
    }


@pytest.fixture
async def client(
    recorder_mock: recorder.Recorder,
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
) -> MockHAClientWebSocket:
    """Return a client for a user that may only read sensor.readable."""
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(
        hours=2
    )
    stats = [
        {"start": start, "sum": 1.0},
        {"start": start + timedelta(hours=1), "sum": 2.0},
    ]
    for statistic_id in (READABLE, HIDDEN):
        recorder.get_instance(hass).async_import_statistics(
            _metadata(statistic_id, "recorder"), stats, Statistics
        )
    async_add_external_statistics(hass, _metadata(EXTERNAL, "test"), stats)
    await async_wait_recording_done(hass)

    hass_admin_user.groups = [
        await hass.auth.async_create_group(
            "Restricted", {"entities": {"entity_ids": {READABLE: {"read": True}}}}
        )
    ]
    return await hass_ws_client(hass)


async def _send(client: MockHAClientWebSocket, message: dict[str, Any]) -> dict:
    """Send a message and return the response."""
    await client.send_json_auto_id(message)
    return await client.receive_json()


async def test_list_statistic_ids(client: MockHAClientWebSocket) -> None:
    """Test only readable entity statistics are listed."""
    response = await _send(client, {"type": "recorder/list_statistic_ids"})
    assert response["success"]
    assert [item["statistic_id"] for item in response["result"]] == [READABLE]


async def test_get_statistics_metadata(client: MockHAClientWebSocket) -> None:
    """Test metadata is only returned for readable entity statistics."""
    response = await _send(
        client,
        {
            "type": "recorder/get_statistics_metadata",
            "statistic_ids": [READABLE, HIDDEN, EXTERNAL],
        },
    )
    assert response["success"]
    assert [item["statistic_id"] for item in response["result"]] == [READABLE]


async def test_statistics_during_period(client: MockHAClientWebSocket) -> None:
    """Test statistics are only returned for readable entities."""
    message = {
        "type": "recorder/statistics_during_period",
        "start_time": (dt_util.utcnow() - timedelta(days=1)).isoformat(),
        "period": "hour",
    }

    response = await _send(
        client, message | {"statistic_ids": [READABLE, HIDDEN, EXTERNAL]}
    )
    assert response["success"]
    assert list(response["result"]) == [READABLE]

    response = await _send(client, message | {"statistic_ids": [HIDDEN, EXTERNAL]})
    assert response["success"]
    assert response["result"] == {}


@pytest.mark.parametrize("statistic_id", [HIDDEN, EXTERNAL])
async def test_statistic_during_period_denied(
    client: MockHAClientWebSocket, statistic_id: str
) -> None:
    """Test a single unreadable statistic is refused."""
    response = await _send(
        client,
        {"type": "recorder/statistic_during_period", "statistic_id": statistic_id},
    )
    assert not response["success"]
    assert response["error"]["code"] == "unauthorized"


async def test_statistic_during_period_allowed(client: MockHAClientWebSocket) -> None:
    """Test a readable statistic is returned."""
    response = await _send(
        client,
        {"type": "recorder/statistic_during_period", "statistic_id": READABLE},
    )
    assert response["success"]


async def test_validate_and_update_issues(client: MockHAClientWebSocket) -> None:
    """Test validation results are filtered and updating issues is refused."""
    response = await _send(client, {"type": "recorder/validate_statistics"})
    assert response["success"]
    assert set(response["result"]) <= {READABLE}

    response = await _send(client, {"type": "recorder/update_statistics_issues"})
    assert not response["success"]
    assert response["error"]["code"] == "unauthorized"
