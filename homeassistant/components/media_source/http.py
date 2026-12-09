"""HTTP views and WebSocket commands for media sources."""

from collections.abc import Callable
import dataclasses
from typing import Any

import probatio

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import frontend, websocket_api
from homeassistant.components.media_player import (
    CONTENT_AUTH_EXPIRY_TIME,
    BrowseError,
    MediaClass,
    SearchMediaQuery,
    async_process_play_media_url,
)
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized

from .const import URI_SCHEME_REGEX
from .error import Unresolvable
from .helper import async_browse_media, async_resolve_media, async_search_media
from .models import _async_get_media_sources


def async_setup(hass: HomeAssistant) -> None:
    """Set up the HTTP views and WebSocket commands for media sources."""
    websocket_api.async_register_command(hass, websocket_browse_media)
    websocket_api.async_register_command(hass, websocket_search_media)
    websocket_api.async_register_command(hass, websocket_resolve_media)
    frontend.async_register_built_in_panel(
        hass, "media-browser", "media_browser", "mdi:play-box-multiple"
    )


async def _async_get_unreadable_check(
    hass: HomeAssistant, user: User
) -> Callable[[str], bool] | None:
    """Return a check for media IDs the user may not read, None if all are readable."""
    if user.is_admin or user.permissions.access_all_entities(POLICY_READ):
        return None

    sources = await _async_get_media_sources(hass)
    check_entity = user.permissions.check_entity

    def is_unreadable(media_content_id: str) -> bool:
        """Return if the media ID is an entity the user may not read."""
        if not (match := URI_SCHEME_REGEX.match(media_content_id)):
            return False
        source = sources.get(match.group("domain"))
        identifier = match.group("identifier")
        return (
            source is not None
            and source.entity_identifiers
            and identifier is not None
            and not check_entity(identifier, POLICY_READ)
        )

    return is_unreadable


async def _async_check_readable(
    hass: HomeAssistant, user: User, media_content_id: str
) -> Callable[[str], bool] | None:
    """Raise if the user may not read the media ID and return the check."""
    is_unreadable = await _async_get_unreadable_check(hass, user)
    if is_unreadable is not None and is_unreadable(media_content_id):
        raise Unauthorized(user_id=user.id, permission=POLICY_READ)
    return is_unreadable


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "media_source/browse_media",
        probatio.Optional("media_content_id", default=""): str,
    }
)
@websocket_api.async_response
async def websocket_browse_media(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Browse available media."""
    is_unreadable = await _async_check_readable(
        hass, connection.user, msg["media_content_id"]
    )
    try:
        media = await async_browse_media(hass, msg["media_content_id"])
        if is_unreadable is not None and media.children:
            media.children = [
                child
                for child in media.children
                if not is_unreadable(child.media_content_id)
            ]
        connection.send_result(
            msg["id"],
            media.as_dict(),
        )
    except BrowseError as err:
        connection.send_error(msg["id"], "browse_media_failed", str(err))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "media_source/search_media",
        probatio.Optional("media_content_id", default=""): str,
        probatio.Required("search_query"): str,
        probatio.Optional("media_filter_classes"): [probatio.Coerce(MediaClass)],
    }
)
@websocket_api.async_response
async def websocket_search_media(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Search available media."""
    is_unreadable = await _async_check_readable(
        hass, connection.user, msg["media_content_id"]
    )
    try:
        result = await async_search_media(
            hass,
            msg["media_content_id"],
            SearchMediaQuery(
                search_query=msg["search_query"],
                media_filter_classes=msg.get("media_filter_classes"),
            ),
        )
    except BrowseError as err:
        connection.send_error(msg["id"], "search_media_failed", str(err))
        return

    if is_unreadable is not None:
        result = dataclasses.replace(
            result,
            result=[
                item
                for item in result.result
                if not is_unreadable(item.media_content_id)
            ],
        )
    connection.send_result(msg["id"], result.as_dict())


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "media_source/resolve_media",
        probatio.Required("media_content_id"): str,
        probatio.Optional("expires", default=CONTENT_AUTH_EXPIRY_TIME): int,
    }
)
@websocket_api.async_response
async def websocket_resolve_media(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Resolve media."""
    await _async_check_readable(hass, connection.user, msg["media_content_id"])
    try:
        media = await async_resolve_media(hass, msg["media_content_id"], None)
    except Unresolvable as err:
        connection.send_error(msg["id"], "resolve_media_failed", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "url": async_process_play_media_url(
                hass, media.url, allow_relative_url=True
            ),
            "mime_type": media.mime_type,
        },
    )
