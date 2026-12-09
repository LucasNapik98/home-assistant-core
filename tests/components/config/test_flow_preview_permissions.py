"""Test config flow previews are only available to admins."""

import importlib

import pytest
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.config_entries import HANDLERS
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


@pytest.mark.parametrize(
    ("domain", "command"),
    [
        ("generic", "generic_camera/start_preview"),
        ("group", "group/start_preview"),
        ("history_stats", "history_stats/start_preview"),
        ("mold_indicator", "mold_indicator/start_preview"),
        ("statistics", "statistics/start_preview"),
        ("template", "template/start_preview"),
        ("threshold", "threshold/start_preview"),
        ("time_date", "time_date/start_preview"),
    ],
)
async def test_preview_requires_admin(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
    domain: str,
    command: str,
) -> None:
    """Test a non-admin can't start a config flow preview."""
    assert await async_setup_component(hass, "websocket_api", {})
    importlib.import_module(f"homeassistant.components.{domain}.config_flow")
    await HANDLERS[domain].async_setup_preview(hass)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    await client.send_json_auto_id(
        {
            "type": command,
            "flow_id": "abcd",
            "flow_type": "config_flow",
            "user_input": {},
        }
    )

    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "unauthorized"
