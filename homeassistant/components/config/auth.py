"""Offer API to configure Home Assistant auth."""

from typing import Any

import probatio

from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.auth.models import Group, User
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback


@callback
def async_setup(hass: HomeAssistant) -> bool:
    """Enable the Home Assistant views."""
    websocket_api.async_register_command(hass, websocket_list)
    websocket_api.async_register_command(hass, websocket_delete)
    websocket_api.async_register_command(hass, websocket_create)
    websocket_api.async_register_command(hass, websocket_update)
    websocket_api.async_register_command(hass, websocket_role_list)
    websocket_api.async_register_command(hass, websocket_role_create)
    websocket_api.async_register_command(hass, websocket_role_update)
    websocket_api.async_register_command(hass, websocket_role_delete)
    return True


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "config/auth/list"})
@websocket_api.async_response
async def websocket_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return a list of users."""
    result = [_user_info(u) for u in await hass.auth.async_get_users()]

    connection.send_message(websocket_api.result_message(msg["id"], result))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {probatio.Required("type"): "config/auth/delete", probatio.Required("user_id"): str}
)
@websocket_api.async_response
async def websocket_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a user."""
    if msg["user_id"] == connection.user.id:
        connection.send_message(
            websocket_api.error_message(
                msg["id"], "no_delete_self", "Unable to delete your own account"
            )
        )
        return

    if not (user := await hass.auth.async_get_user(msg["user_id"])):
        connection.send_message(
            websocket_api.error_message(msg["id"], "not_found", "User not found")
        )
        return

    if user.system_generated:
        connection.send_message(
            websocket_api.error_message(
                msg["id"],
                "cannot_modify_system_generated",
                "Unable to delete system generated users.",
            )
        )
        return

    if user.is_owner:
        connection.send_message(
            websocket_api.error_message(
                msg["id"], "cannot_delete_owner", "Unable to delete the owner"
            )
        )
        return

    if await hass.auth.async_is_last_admin(user):
        connection.send_error(
            msg["id"], "last_admin", "Unable to delete the last administrator"
        )
        return

    await hass.auth.async_remove_user(user)

    connection.send_message(websocket_api.result_message(msg["id"]))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "config/auth/create",
        probatio.Required("name"): str,
        probatio.Optional("group_ids"): [str],
        probatio.Optional("local_only"): bool,
    }
)
@websocket_api.async_response
async def websocket_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Create a user."""
    user = await hass.auth.async_create_user(
        msg["name"], group_ids=msg.get("group_ids"), local_only=msg.get("local_only")
    )

    connection.send_message(
        websocket_api.result_message(msg["id"], {"user": _user_info(user)})
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "config/auth/update",
        probatio.Required("user_id"): str,
        probatio.Optional("name"): str,
        probatio.Optional("is_active"): bool,
        probatio.Optional("group_ids"): [str],
        probatio.Optional("local_only"): bool,
    }
)
@websocket_api.async_response
async def websocket_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update a user."""
    if not (user := await hass.auth.async_get_user(msg.pop("user_id"))):
        connection.send_message(
            websocket_api.error_message(
                msg["id"], websocket_api.ERR_NOT_FOUND, "User not found"
            )
        )
        return

    if user.system_generated:
        connection.send_message(
            websocket_api.error_message(
                msg["id"],
                "cannot_modify_system_generated",
                "Unable to update system generated users.",
            )
        )
        return

    if user.is_owner and msg.get("is_active") is False:
        connection.send_message(
            websocket_api.error_message(
                msg["id"],
                "cannot_deactivate_owner",
                "Unable to deactivate owner.",
            )
        )
        return

    if (
        (
            msg.get("is_active") is False
            or ("group_ids" in msg and GROUP_ID_ADMIN not in msg["group_ids"])
        )
        and not user.is_owner
        and await hass.auth.async_is_last_admin(user)
    ):
        connection.send_error(
            msg["id"],
            "last_admin",
            "Unable to remove admin rights from the last administrator",
        )
        return

    msg.pop("type")
    msg_id = msg.pop("id")

    try:
        await hass.auth.async_update_user(user, **msg)
    except ValueError as err:
        connection.send_error(msg_id, websocket_api.ERR_INVALID_FORMAT, str(err))
        return

    connection.send_message(
        websocket_api.result_message(msg_id, {"user": _user_info(user)})
    )


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "config/auth/role/list"})
@websocket_api.async_response
async def websocket_role_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return a list of roles."""
    users = await hass.auth.async_get_users()
    connection.send_result(
        msg["id"],
        [_role_info(group, users) for group in await hass.auth.async_get_groups()],
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "config/auth/role/create",
        probatio.Required("name"): probatio.All(str, probatio.Length(min=1)),
        probatio.Optional("role_id"): probatio.All(str, probatio.Length(min=1)),
        probatio.Optional("policy", default={}): dict,
        probatio.Optional("icon"): probatio.Any(str, None),
        probatio.Optional("description"): probatio.Any(str, None),
    }
)
@websocket_api.async_response
async def websocket_role_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Create a role."""
    try:
        group = await hass.auth.async_create_group(
            msg["name"],
            msg["policy"],
            group_id=msg.get("role_id"),
            icon=msg.get("icon"),
            description=msg.get("description"),
        )
    except ValueError as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return

    connection.send_result(
        msg["id"], {"role": _role_info(group, await hass.auth.async_get_users())}
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "config/auth/role/update",
        probatio.Required("role_id"): str,
        probatio.Optional("name"): probatio.All(str, probatio.Length(min=1)),
        probatio.Optional("policy"): dict,
        probatio.Optional("icon"): probatio.Any(str, None),
        probatio.Optional("description"): probatio.Any(str, None),
    }
)
@websocket_api.async_response
async def websocket_role_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update a role."""
    if (group := await _async_get_custom_group(hass, connection, msg)) is None:
        return

    changes = {
        key: msg[key] for key in ("name", "policy", "icon", "description") if key in msg
    }
    try:
        await hass.auth.async_update_group(group, **changes)
    except ValueError as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return

    connection.send_result(
        msg["id"], {"role": _role_info(group, await hass.auth.async_get_users())}
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "config/auth/role/delete",
        probatio.Required("role_id"): str,
    }
)
@websocket_api.async_response
async def websocket_role_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a role and take it off its users."""
    if (group := await _async_get_custom_group(hass, connection, msg)) is None:
        return

    await hass.auth.async_remove_group(group)
    connection.send_result(msg["id"])


async def _async_get_custom_group(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> Group | None:
    """Return the custom group a message refers to, or send an error."""
    if (group := await hass.auth.async_get_group(msg["role_id"])) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Role not found")
        return None

    if group.system_generated:
        connection.send_error(
            msg["id"],
            "cannot_modify_system_generated",
            "Unable to modify built-in roles.",
        )
        return None

    return group


def _role_info(group: Group, users: list[User]) -> dict[str, Any]:
    """Format a role."""
    return {
        "id": group.id,
        "name": group.name,
        "icon": group.icon,
        "description": group.description,
        "policy": group.policy,
        "system_generated": group.system_generated,
        "user_count": sum(
            1 for user in users if any(grp.id == group.id for grp in user.groups)
        ),
    }


def _user_info(user: User) -> dict[str, Any]:
    """Format a user."""

    ha_username = next(
        (
            cred.data.get("username")
            for cred in user.credentials
            if cred.auth_provider_type == "homeassistant"
        ),
        None,
    )

    return {
        "id": user.id,
        "username": ha_username,
        "name": user.name,
        "is_owner": user.is_owner,
        "is_active": user.is_active,
        "local_only": user.local_only,
        "system_generated": user.system_generated,
        "group_ids": [group.id for group in user.groups],
        "credentials": [{"type": c.auth_provider_type} for c in user.credentials],
    }
