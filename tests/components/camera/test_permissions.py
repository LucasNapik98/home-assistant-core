"""Test camera access for users with restricted entity access."""

from http import HTTPStatus
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockUser
from pytest_homeassistant.typing import ClientSessionGenerator, WebSocketGenerator

from homeassistant.components.media_player import BrowseMedia, MediaClass, SearchMedia
from homeassistant.components.websocket_api import ERR_UNAUTHORIZED
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

ALLOWED = "camera.demo_camera_png"
DENIED = "camera.demo_camera"


@pytest.fixture(autouse=True)
async def restricted_user(hass: HomeAssistant, hass_admin_user: MockUser) -> None:
    """Restrict the test user to reading a single camera."""
    hass_admin_user.groups = [
        await hass.auth.async_create_group(
            "Camera viewer", {"entities": {"entity_ids": {ALLOWED: {"read": True}}}}
        )
    ]


@pytest.mark.usefixtures("mock_camera")
@pytest.mark.parametrize(
    ("url", "status"),
    [
        pytest.param(f"/api/camera_proxy/{DENIED}", HTTPStatus.FORBIDDEN, id="denied"),
        pytest.param(
            f"/api/camera_proxy_stream/{DENIED}",
            HTTPStatus.FORBIDDEN,
            id="denied_stream",
        ),
        pytest.param(f"/api/camera_proxy/{ALLOWED}", HTTPStatus.OK, id="allowed"),
    ],
)
async def test_camera_proxy(
    hass_client: ClientSessionGenerator, url: str, status: HTTPStatus
) -> None:
    """Test the camera proxy needs read permission on the camera."""
    client = await hass_client()

    resp = await client.get(url)
    assert resp.status == status


@pytest.mark.usefixtures("mock_camera")
async def test_camera_proxy_access_token(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """Test the camera's access token still works for a restricted user."""
    client = await hass_client()
    token = hass.states.get(DENIED).attributes["access_token"]

    resp = await client.get(f"/api/camera_proxy/{DENIED}?token={token}")
    assert resp.status == HTTPStatus.OK


@pytest.mark.usefixtures("mock_camera")
@pytest.mark.parametrize(
    "message",
    [
        {"type": "camera/capabilities"},
        {"type": "camera/stream"},
        {"type": "camera/get_prefs"},
        {"type": "camera/webrtc/offer", "offer": "v=0\r\n"},
        {"type": "camera/webrtc/get_client_config"},
        {
            "type": "camera/webrtc/candidate",
            "session_id": "session",
            "candidate": {"candidate": "candidate"},
        },
    ],
)
async def test_websocket_denied(
    hass_ws_client: WebSocketGenerator, message: dict[str, Any]
) -> None:
    """Test camera websocket commands need read permission on the camera."""
    client = await hass_ws_client()

    await client.send_json_auto_id(message | {"entity_id": DENIED})

    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == ERR_UNAUTHORIZED


@pytest.mark.usefixtures("mock_camera")
async def test_websocket_allowed(hass_ws_client: WebSocketGenerator) -> None:
    """Test a restricted user can use a camera they may read."""
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {"type": "camera/capabilities", "entity_id": ALLOWED}
    )

    msg = await client.receive_json()
    assert msg["success"]


@pytest.mark.usefixtures("mock_camera_hls")
async def test_media_source_browse_filtered(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    """Test browsing cameras only lists the ones the user may read."""
    hass.config.components.add("stream")
    assert await async_setup_component(hass, "media_source", {})
    client = await hass_ws_client()

    await client.send_json_auto_id(
        {
            "type": "media_source/browse_media",
            "media_content_id": "media-source://camera",
        }
    )

    msg = await client.receive_json()
    assert msg["success"]
    assert [child["media_content_id"] for child in msg["result"]["children"]] == [
        f"media-source://camera/{ALLOWED}"
    ]


@pytest.mark.usefixtures("mock_camera")
@pytest.mark.parametrize(
    "message",
    [
        {"type": "media_source/browse_media"},
        {"type": "media_source/resolve_media"},
        {"type": "media_source/search_media", "search_query": "demo"},
    ],
)
async def test_media_source_denied(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, message: dict[str, Any]
) -> None:
    """Test media source commands need read permission on camera items."""
    assert await async_setup_component(hass, "media_source", {})
    client = await hass_ws_client()

    await client.send_json_auto_id(
        message | {"media_content_id": f"media-source://camera/{DENIED}"}
    )

    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == ERR_UNAUTHORIZED


@pytest.mark.usefixtures("mock_camera")
async def test_media_source_search_filtered(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator
) -> None:
    """Test search results leave out cameras the user may not read."""
    assert await async_setup_component(hass, "media_source", {})
    client = await hass_ws_client()
    results = SearchMedia(
        result=[
            BrowseMedia(
                media_class=MediaClass.VIDEO,
                media_content_id=f"media-source://camera/{entity_id}",
                media_content_type="video",
                title=entity_id,
                can_play=True,
                can_expand=False,
            )
            for entity_id in (ALLOWED, DENIED)
        ]
    )

    with patch(
        "homeassistant.components.media_source.http.async_search_media",
        return_value=results,
    ):
        await client.send_json_auto_id(
            {
                "type": "media_source/search_media",
                "media_content_id": "media-source://camera",
                "search_query": "demo",
            }
        )
        msg = await client.receive_json()

    assert msg["success"]
    assert [item["media_content_id"] for item in msg["result"]["result"]] == [
        f"media-source://camera/{ALLOWED}"
    ]
