"""Test token lifetime limits for users without full entity read access."""

from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import CLIENT_ID, MockUser
from pytest_homeassistant.typing import WebSocketGenerator

from homeassistant.auth.models import Credentials
from homeassistant.components.auth import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


@pytest.fixture(autouse=True)
async def setup_auth(hass: HomeAssistant) -> None:
    """Set up the auth integration."""
    assert await async_setup_component(hass, DOMAIN, {"http": {}})


async def _restrict(hass: HomeAssistant, user: MockUser) -> None:
    """Restrict the user to reading a single entity."""
    user.groups = [await hass.auth.async_create_group("Restricted", RESTRICTED_POLICY)]


RESTRICTED_POLICY = {"entities": {"entity_ids": {"light.kitchen": True}}}


@pytest.mark.parametrize(
    ("policy", "lifespan", "expected"),
    [
        pytest.param(RESTRICTED_POLICY, 3650, timedelta(days=90), id="capped"),
        pytest.param(RESTRICTED_POLICY, 30, timedelta(days=30), id="below_cap"),
        pytest.param({"entities": True}, 3650, timedelta(days=3650), id="full_access"),
    ],
)
async def test_long_lived_access_token_lifespan(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    policy: dict[str, Any],
    lifespan: int,
    expected: timedelta,
) -> None:
    """Test restricted users get long-lived tokens of at most 90 days."""
    hass_admin_user.groups = [await hass.auth.async_create_group("Role", policy)]
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": "auth/long_lived_access_token",
            "client_name": "Tablet",
            "lifespan": lifespan,
        }
    )

    result = await client.receive_json()
    assert result["success"], result
    refresh_token = hass.auth.async_validate_access_token(result["result"])
    assert refresh_token.access_token_expiration == expected


@pytest.mark.parametrize(
    ("expires", "expected"),
    [
        pytest.param(30, timedelta(seconds=30), id="below_cap"),
        pytest.param(365 * 24 * 3600, timedelta(days=1), id="capped"),
    ],
)
async def test_sign_path_expiry(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    expires: int,
    expected: timedelta,
) -> None:
    """Test restricted users get signed paths that expire within a day."""
    await _restrict(hass, hass_admin_user)
    client = await hass_ws_client(hass)

    with patch(
        "homeassistant.components.auth.async_sign_path", return_value="signed"
    ) as mock_sign:
        await client.send_json_auto_id(
            {"type": "auth/sign_path", "path": "/api/hello", "expires": expires}
        )
        result = await client.receive_json()

    assert result["success"], result
    assert mock_sign.call_args.args[2] == expected


async def test_refresh_token_expiry_cannot_be_disabled(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    hass_admin_credential: Credentials,
) -> None:
    """Test restricted users can't turn off refresh token expiry."""
    refresh_token = await hass.auth.async_create_refresh_token(
        hass_admin_user, CLIENT_ID, credential=hass_admin_credential
    )
    await _restrict(hass, hass_admin_user)
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": "auth/refresh_token_set_expiry",
            "refresh_token_id": refresh_token.id,
            "enable_expiry": False,
        }
    )
    result = await client.receive_json()
    assert not result["success"]
    assert result["error"]["code"] == "unauthorized"
    assert refresh_token.expire_at is not None

    await client.send_json_auto_id(
        {
            "type": "auth/refresh_token_set_expiry",
            "refresh_token_id": refresh_token.id,
            "enable_expiry": True,
        }
    )
    result = await client.receive_json()
    assert result["success"], result
