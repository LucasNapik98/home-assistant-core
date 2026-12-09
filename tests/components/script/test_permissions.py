"""Test script permissions for users with restricted entity access."""

from typing import Any

import pytest
from pytest_homeassistant.common import MockUser, async_capture_events

from homeassistant.components.script import DOMAIN, EVENT_SCRIPT_STARTED
from homeassistant.const import ATTR_ENTITY_ID, ENTITY_MATCH_ALL
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.setup import async_setup_component


@pytest.fixture
async def restricted_user(hass: HomeAssistant) -> MockUser:
    """Return a user that may only control script.allowed."""
    group = await hass.auth.async_create_group(
        "Script runner",
        {"entities": {"entity_ids": {"script.allowed": {"control": True}}}},
    )
    return MockUser(groups=[group]).add_to_hass(hass)


@pytest.fixture(autouse=True)
async def setup_scripts(hass: HomeAssistant) -> None:
    """Set up two scripts."""
    assert await async_setup_component(
        hass,
        DOMAIN,
        {
            DOMAIN: {
                "allowed": {"sequence": [{"event": "allowed_ran"}]},
                "denied": {"sequence": [{"event": "denied_ran"}]},
            }
        },
    )


@pytest.mark.parametrize("service", ["turn_on", "toggle", "turn_off"])
@pytest.mark.parametrize(
    "target",
    [
        pytest.param({ATTR_ENTITY_ID: "script.denied"}, id="denied"),
        pytest.param({ATTR_ENTITY_ID: ["script.allowed", "script.denied"]}, id="mixed"),
    ],
)
async def test_script_services_check_control(
    hass: HomeAssistant,
    restricted_user: MockUser,
    service: str,
    target: dict[str, Any],
) -> None:
    """Test a restricted user can't target scripts they may not control."""
    events = async_capture_events(hass, EVENT_SCRIPT_STARTED)

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            service,
            target,
            blocking=True,
            context=Context(user_id=restricted_user.id),
        )
    await hass.async_block_till_done()
    assert events == []


async def test_script_turn_on_allowed(
    hass: HomeAssistant, restricted_user: MockUser
) -> None:
    """Test a restricted user can run a script they may control."""
    events = async_capture_events(hass, "allowed_ran")

    await hass.services.async_call(
        DOMAIN,
        "turn_on",
        {ATTR_ENTITY_ID: "script.allowed"},
        blocking=True,
        context=Context(user_id=restricted_user.id),
    )
    await hass.async_block_till_done()
    assert len(events) == 1


async def test_script_turn_on_all_only_controllable(
    hass: HomeAssistant, restricted_user: MockUser
) -> None:
    """Test targeting all scripts only runs the ones the user may control."""
    allowed = async_capture_events(hass, "allowed_ran")
    denied = async_capture_events(hass, "denied_ran")

    await hass.services.async_call(
        DOMAIN,
        "turn_on",
        {ATTR_ENTITY_ID: ENTITY_MATCH_ALL},
        blocking=True,
        context=Context(user_id=restricted_user.id),
    )
    await hass.async_block_till_done()
    assert len(allowed) == 1
    assert denied == []


async def test_script_service_checks_control(
    hass: HomeAssistant, restricted_user: MockUser
) -> None:
    """Test calling script.<id> directly needs control on that script."""
    allowed = async_capture_events(hass, "allowed_ran")
    denied = async_capture_events(hass, "denied_ran")
    context = Context(user_id=restricted_user.id)

    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "denied", blocking=True, context=context)
    await hass.services.async_call(DOMAIN, "allowed", blocking=True, context=context)
    await hass.async_block_till_done()

    assert len(allowed) == 1
    assert denied == []


@pytest.mark.parametrize(
    ("service", "data"),
    [
        pytest.param("turn_on", {ATTR_ENTITY_ID: "script.denied"}, id="turn_on"),
        pytest.param("denied", {}, id="script_service"),
    ],
)
async def test_script_services_unrestricted_user(
    hass: HomeAssistant, service: str, data: dict[str, Any]
) -> None:
    """Test users with full entity control are not affected."""
    user = MockUser().add_to_hass(hass)
    await hass.auth.async_update_user(user, group_ids=["system-users"])
    denied = async_capture_events(hass, "denied_ran")

    await hass.services.async_call(
        DOMAIN, service, data, blocking=True, context=Context(user_id=user.id)
    )
    await hass.async_block_till_done()
    assert len(denied) == 1
