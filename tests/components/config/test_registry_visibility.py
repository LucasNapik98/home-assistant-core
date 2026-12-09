"""Test registry lists for users without full entity access."""

from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

from homeassistant.auth.permissions import PermissionLookup
from homeassistant.components.config import (
    area_registry as config_area_registry,
    category_registry as config_category_registry,
    device_registry as config_device_registry,
    entity_registry as config_entity_registry,
    floor_registry as config_floor_registry,
    label_registry as config_label_registry,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    category_registry as cr,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
    label_registry as lr,
)

READABLE = "light.bedroom_lamp"
HIDDEN = "light.kitchen_lamp"


@pytest.fixture
async def home(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
    label_registry: lr.LabelRegistry,
    category_registry: cr.CategoryRegistry,
) -> dict[str, str]:
    """Set up a bedroom upstairs and a kitchen downstairs, each with a lamp."""
    for module in (
        config_area_registry,
        config_category_registry,
        config_device_registry,
        config_entity_registry,
        config_floor_registry,
        config_label_registry,
    ):
        module.async_setup(hass)
    config_entry = MockConfigEntry(domain="test")
    config_entry.add_to_hass(hass)
    ids: dict[str, str] = {}

    for room, floor in (("bedroom", "upstairs"), ("kitchen", "downstairs")):
        floor_registry.async_create(floor)
        area_registry.async_create(room, floor_id=floor)
        device_label = label_registry.async_create(f"{room} device").label_id
        entity_label = label_registry.async_create(f"{room} entity").label_id
        category = category_registry.async_create(
            name=room, scope="automation"
        ).category_id
        device = device_registry.async_get_or_create(
            config_entry_id=config_entry.entry_id, identifiers={("test", room)}
        )
        device_registry.async_update_device(
            device.id, area_id=room, labels={device_label}
        )
        entry = entity_registry.async_get_or_create(
            "light",
            "test",
            room,
            device_id=device.id,
            suggested_object_id=f"{room}_lamp",
        )
        entity_registry.async_update_entity(
            entry.entity_id, labels={entity_label}, categories={"automation": category}
        )
        ids[f"{room}_device"] = device.id
        ids[f"{room}_category"] = category

    return ids


@pytest.fixture
async def client(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    home: dict[str, str],
) -> MockHAClientWebSocket:
    """Return a client for a user that may only read the bedroom."""
    # Mock users have no lookup, which area policies need
    hass_admin_user.perm_lookup = PermissionLookup(
        entity_registry, device_registry, area_registry
    )
    hass_admin_user.groups = [
        await hass.auth.async_create_group(
            "Bedroom", {"entities": {"area_ids": {"bedroom": {"read": True}}}}
        )
    ]
    return await hass_ws_client(hass)


async def _result(client: MockHAClientWebSocket, message: dict[str, Any]) -> Any:
    """Send a message and return its result."""
    await client.send_json_auto_id(message)
    msg = await client.receive_json()
    assert msg["success"], msg
    return msg["result"]


async def test_entity_registry_lists(
    client: MockHAClientWebSocket, home: dict[str, str]
) -> None:
    """Test entity registry lists only contain readable entities."""
    entries = await _result(client, {"type": "config/entity_registry/list"})
    assert [entry["entity_id"] for entry in entries] == [READABLE]

    display = await _result(client, {"type": "config/entity_registry/list_for_display"})
    assert [entry["ei"] for entry in display["entities"]] == [READABLE]

    display = await _result(
        client,
        {
            "type": "config/entity_registry/list_for_display",
            "include": {"domains": ["light"]},
        },
    )
    assert [entry["ei"] for entry in display["entities"]] == [READABLE]


async def test_entity_registry_get(
    client: MockHAClientWebSocket, home: dict[str, str]
) -> None:
    """Test unreadable entities look like they don't exist."""
    entry = await _result(
        client, {"type": "config/entity_registry/get", "entity_id": READABLE}
    )
    assert entry["entity_id"] == READABLE

    await client.send_json_auto_id(
        {"type": "config/entity_registry/get", "entity_id": HIDDEN}
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "not_found"

    entries = await _result(
        client,
        {
            "type": "config/entity_registry/get_entries",
            "entity_ids": [READABLE, HIDDEN],
        },
    )
    assert entries[READABLE]["entity_id"] == READABLE
    assert entries[HIDDEN] is None

    automatic = await _result(
        client,
        {
            "type": "config/entity_registry/get_automatic_entity_ids",
            "entity_ids": [READABLE, HIDDEN],
        },
    )
    assert automatic[HIDDEN] is None
    assert automatic[READABLE] is not None


async def test_device_registry_lists(
    client: MockHAClientWebSocket, home: dict[str, str]
) -> None:
    """Test devices are only listed when they hold a readable entity."""
    devices = await _result(client, {"type": "config/device_registry/list"})
    assert [device["id"] for device in devices] == [home["bedroom_device"]]

    linked = await _result(
        client,
        {
            "type": "config/device_registry/list_linked_devices",
            "device_id": home["bedroom_device"],
        },
    )
    assert linked == {"linked_devices": []}

    await client.send_json_auto_id(
        {
            "type": "config/device_registry/list_linked_devices",
            "device_id": home["kitchen_device"],
        }
    )
    msg = await client.receive_json()
    assert msg["error"]["code"] == "not_found"

    splits = await _result(
        client, {"type": "config/device_registry/list_composite_splits"}
    )
    assert splits == {}


@pytest.mark.parametrize(
    ("message", "key", "expected"),
    [
        pytest.param(
            {"type": "config/area_registry/list"}, "area_id", ["bedroom"], id="areas"
        ),
        pytest.param(
            {"type": "config/floor_registry/list"},
            "floor_id",
            ["upstairs"],
            id="floors",
        ),
        pytest.param(
            {"type": "config/label_registry/list"},
            "label_id",
            ["bedroom_device", "bedroom_entity"],
            id="labels",
        ),
    ],
)
async def test_layout_lists(
    client: MockHAClientWebSocket,
    message: dict[str, Any],
    key: str,
    expected: list[str],
) -> None:
    """Test areas, floors and labels are only listed when they hold readable entities."""
    entries = await _result(client, message)
    assert sorted(entry[key] for entry in entries) == expected


async def test_category_list(
    client: MockHAClientWebSocket, home: dict[str, str]
) -> None:
    """Test categories are only listed when a readable entity uses them."""
    categories = await _result(
        client, {"type": "config/category_registry/list", "scope": "automation"}
    )
    assert [category["category_id"] for category in categories] == [
        home["bedroom_category"]
    ]


async def test_admin_sees_everything(
    hass_ws_client: WebSocketGenerator, home: dict[str, str]
) -> None:
    """Test admins still get every registry entry."""
    client = await hass_ws_client()

    entries = await _result(client, {"type": "config/entity_registry/list"})
    assert sorted(entry["entity_id"] for entry in entries) == [READABLE, HIDDEN]
    devices = await _result(client, {"type": "config/device_registry/list"})
    assert len(devices) == 2
    areas = await _result(client, {"type": "config/area_registry/list"})
    assert len(areas) == 2


async def test_entity_registry_events_filtered(
    hass: HomeAssistant,
    client: MockHAClientWebSocket,
    entity_registry: er.EntityRegistry,
    home: dict[str, str],
) -> None:
    """Test entity registry update events only arrive for readable entities."""
    await _result(
        client, {"type": "subscribe_events", "event_type": "entity_registry_updated"}
    )

    entity_registry.async_update_entity(HIDDEN, name="Hidden")
    entity_registry.async_update_entity(READABLE, name="Readable")
    await hass.async_block_till_done()

    msg = await client.receive_json()
    assert msg["event"]["data"]["entity_id"] == READABLE
