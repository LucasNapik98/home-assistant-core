"""Tests for entity permissions."""

import probatio
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    RegistryEntryWithDefaults,
    mock_device_registry,
    mock_registry,
)

from homeassistant.auth.permissions.entities import (
    ENTITY_POLICY_SCHEMA,
    compile_entities,
)
from homeassistant.auth.permissions.models import PermissionLookup
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
    label_registry as lr,
)
from homeassistant.helpers.device_registry import ChildDeviceEntry, DeviceEntry


def test_entities_none() -> None:
    """Test entity ID policy."""
    policy = None
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is False


def test_entities_empty() -> None:
    """Test entity ID policy."""
    policy = {}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is False


def test_entities_false() -> None:
    """Test entity ID policy."""
    policy = False
    with pytest.raises(probatio.Invalid):
        ENTITY_POLICY_SCHEMA(policy)


def test_entities_true() -> None:
    """Test entity ID policy."""
    policy = True
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True


def test_entities_domains_true() -> None:
    """Test entity ID policy."""
    policy = {"domains": True}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True


def test_entities_domains_domain_true() -> None:
    """Test entity ID policy."""
    policy = {"domains": {"light": True}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("switch.kitchen", "read") is False


def test_entities_domains_domain_false() -> None:
    """Test entity ID policy."""
    policy = {"domains": {"light": False}}
    with pytest.raises(probatio.Invalid):
        ENTITY_POLICY_SCHEMA(policy)


def test_entities_entity_ids_true() -> None:
    """Test entity ID policy."""
    policy = {"entity_ids": True}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True


def test_entities_entity_ids_false() -> None:
    """Test entity ID policy."""
    policy = {"entity_ids": False}
    with pytest.raises(probatio.Invalid):
        ENTITY_POLICY_SCHEMA(policy)


def test_entities_entity_ids_entity_id_true() -> None:
    """Test entity ID policy."""
    policy = {"entity_ids": {"light.kitchen": True}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("switch.kitchen", "read") is False


def test_entities_entity_ids_entity_id_false() -> None:
    """Test entity ID policy."""
    policy = {"entity_ids": {"light.kitchen": False}}
    with pytest.raises(probatio.Invalid):
        ENTITY_POLICY_SCHEMA(policy)


def test_entities_control_only() -> None:
    """Test policy granting control only."""
    policy = {"entity_ids": {"light.kitchen": {"read": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is False
    assert compiled("light.kitchen", "edit") is False


def test_entities_read_control() -> None:
    """Test policy granting control only."""
    policy = {"domains": {"light": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is True
    assert compiled("light.kitchen", "edit") is False


def test_entities_all_allow() -> None:
    """Test policy allowing all entities."""
    policy = {"all": True}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is True
    assert compiled("switch.kitchen", "read") is True


def test_entities_all_read() -> None:
    """Test policy applying read to all entities."""
    policy = {"all": {"read": True}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is False
    assert compiled("switch.kitchen", "read") is True


def test_entities_all_control() -> None:
    """Test entity ID policy applying control to all."""
    policy = {"all": {"control": True}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is False
    assert compiled("light.kitchen", "control") is True
    assert compiled("switch.kitchen", "read") is False
    assert compiled("switch.kitchen", "control") is True


def test_entities_device_id_boolean(hass: HomeAssistant) -> None:
    """Test entity ID policy applying control on device id."""
    entity_registry = mock_registry(
        hass,
        {
            "test_domain.allowed": RegistryEntryWithDefaults(
                entity_id="test_domain.allowed",
                unique_id="1234",
                platform="test_platform",
                device_id="mock-allowed-dev-id",
            ),
            "test_domain.not_allowed": RegistryEntryWithDefaults(
                entity_id="test_domain.not_allowed",
                unique_id="5678",
                platform="test_platform",
                device_id="mock-not-allowed-dev-id",
            ),
        },
    )
    device_registry = mock_device_registry(hass)

    policy = {"device_ids": {"mock-allowed-dev-id": {"read": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(
        policy, PermissionLookup(entity_registry, device_registry)
    )
    assert compiled("test_domain.allowed", "read") is True
    assert compiled("test_domain.allowed", "control") is False
    assert compiled("test_domain.not_allowed", "read") is False
    assert compiled("test_domain.not_allowed", "control") is False


def test_entities_areas_true() -> None:
    """Test entity ID policy for areas."""
    policy = {"area_ids": True}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, None)
    assert compiled("light.kitchen", "read") is True


def test_entities_areas_area_true(hass: HomeAssistant) -> None:
    """Test entity ID policy for areas with specific area."""
    entity_registry = mock_registry(
        hass,
        {
            "light.kitchen": RegistryEntryWithDefaults(
                entity_id="light.kitchen",
                unique_id="1234",
                platform="test_platform",
                device_id="mock-dev-id",
            )
        },
    )
    device_registry = mock_device_registry(
        hass,
        {
            "mock-dev-id": DeviceEntry(
                config_entry_id="mock-config-entry",
                id="mock-dev-id",
                area_id="mock-area-id",
            )
        },
    )

    policy = {"area_ids": {"mock-area-id": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(
        policy, PermissionLookup(entity_registry, device_registry)
    )
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is True
    assert compiled("light.kitchen", "edit") is False
    assert compiled("switch.kitchen", "read") is False


def test_entities_areas_area_inherited_from_parent(hass: HomeAssistant) -> None:
    """Test area policy for an entity on a child inheriting the parent's area."""
    entity_registry = mock_registry(
        hass,
        {
            "light.kitchen": RegistryEntryWithDefaults(
                entity_id="light.kitchen",
                unique_id="1234",
                platform="test_platform",
                device_id="mock-child-id",
            )
        },
    )
    device_registry = mock_device_registry(
        hass,
        {
            "mock-parent-id": DeviceEntry(
                config_entry_id="mock-config-entry",
                id="mock-parent-id",
                area_id="mock-area-id",
            )
        },
        # The child has no area of its own and inherits the parent's area.
        {
            "mock-child-id": ChildDeviceEntry(
                config_entry_id="mock-config-entry",
                id="mock-child-id",
                parent_device_id="mock-parent-id",
            )
        },
    )

    policy = {"area_ids": {"mock-area-id": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(
        policy, PermissionLookup(entity_registry, device_registry)
    )
    assert compiled("light.kitchen", "read") is True
    assert compiled("light.kitchen", "control") is True
    assert compiled("light.kitchen", "edit") is False
    assert compiled("switch.kitchen", "read") is False


def test_entities_areas_device_not_found(hass: HomeAssistant) -> None:
    """Test area policy denies when the entity's device is missing from the registry."""
    entity_registry = mock_registry(
        hass,
        {
            "light.kitchen": RegistryEntryWithDefaults(
                entity_id="light.kitchen",
                unique_id="1234",
                platform="test_platform",
                device_id="mock-dev-id",
            )
        },
    )
    device_registry = mock_device_registry(hass, {})

    policy = {"area_ids": {"mock-area-id": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(
        policy, PermissionLookup(entity_registry, device_registry)
    )
    assert compiled("light.kitchen", "read") is False


def test_entities_areas_device_without_effective_area(hass: HomeAssistant) -> None:
    """Test area policy denies when the entity's device has no effective area."""
    entity_registry = mock_registry(
        hass,
        {
            "light.kitchen": RegistryEntryWithDefaults(
                entity_id="light.kitchen",
                unique_id="1234",
                platform="test_platform",
                device_id="mock-dev-id",
            )
        },
    )
    device_registry = mock_device_registry(
        hass,
        {
            "mock-dev-id": DeviceEntry(
                config_entry_id="mock-config-entry",
                id="mock-dev-id",
                area_id=None,
            )
        },
    )

    policy = {"area_ids": {"mock-area-id": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(
        policy, PermissionLookup(entity_registry, device_registry)
    )
    assert compiled("light.kitchen", "read") is False


@pytest.fixture
def perm_lookup(
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
) -> PermissionLookup:
    """Return a permission lookup backed by the real registries."""
    return PermissionLookup(entity_registry, device_registry, area_registry)


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry to attach devices to."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    ("entity_area", "device_area", "expected"),
    [
        pytest.param("kitchen", None, True, id="entity_area_without_device_area"),
        pytest.param("kitchen", "garage", True, id="entity_area_overrides_device"),
        pytest.param(None, "kitchen", True, id="inherits_device_area"),
        pytest.param("garage", "kitchen", False, id="entity_area_elsewhere"),
    ],
)
def test_entities_areas_effective_area(
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    perm_lookup: PermissionLookup,
    config_entry: MockConfigEntry,
    entity_area: str | None,
    device_area: str | None,
    expected: bool,
) -> None:
    """Test area policy uses the entity's own area before the device's area."""
    area_registry.async_create("Kitchen")
    area_registry.async_create("Garage")
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={("test", "1")}
    )
    device_registry.async_update_device(device.id, area_id=device_area)
    entry = entity_registry.async_get_or_create(
        "light", "test", "1", device_id=device.id, original_name="Lamp"
    )
    entity_registry.async_update_entity(entry.entity_id, area_id=entity_area)

    policy = {"area_ids": {"kitchen": {"read": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, perm_lookup)
    assert compiled(entry.entity_id, "read") is expected


def test_entities_areas_entity_without_device(
    entity_registry: er.EntityRegistry,
    area_registry: ar.AreaRegistry,
    perm_lookup: PermissionLookup,
) -> None:
    """Test area policy matches an entity that has no device."""
    area_registry.async_create("Kitchen")
    entry = entity_registry.async_get_or_create("light", "test", "1")
    entity_registry.async_update_entity(entry.entity_id, area_id="kitchen")

    policy = {"area_ids": {"kitchen": {"read": True}}}
    compiled = compile_entities(policy, perm_lookup)
    assert compiled(entry.entity_id, "read") is True
    assert compiled(entry.entity_id, "control") is False


def test_entities_floors(
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
    perm_lookup: PermissionLookup,
    config_entry: MockConfigEntry,
) -> None:
    """Test floor policy matches the floor of the effective area."""
    floor_registry.async_create("Upstairs")
    floor_registry.async_create("Downstairs")
    area_registry.async_create("Bedroom", floor_id="upstairs")
    area_registry.async_create("Kitchen", floor_id="downstairs")
    area_registry.async_create("Attic")
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={("test", "1")}
    )
    device_registry.async_update_device(device.id, area_id="bedroom")
    upstairs = entity_registry.async_get_or_create(
        "light", "test", "1", device_id=device.id
    )
    downstairs = entity_registry.async_get_or_create("light", "test", "2")
    entity_registry.async_update_entity(downstairs.entity_id, area_id="kitchen")
    no_floor = entity_registry.async_get_or_create("light", "test", "3")
    entity_registry.async_update_entity(no_floor.entity_id, area_id="attic")
    no_area = entity_registry.async_get_or_create("light", "test", "4")

    policy = {"floor_ids": {"upstairs": {"read": True, "control": True}}}
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, perm_lookup)
    assert compiled(upstairs.entity_id, "control") is True
    assert compiled(downstairs.entity_id, "read") is False
    assert compiled(no_floor.entity_id, "read") is False
    assert compiled(no_area.entity_id, "read") is False
    assert compiled("light.not_registered", "read") is False


def test_entities_labels(
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    label_registry: lr.LabelRegistry,
    perm_lookup: PermissionLookup,
    config_entry: MockConfigEntry,
) -> None:
    """Test label policy matches entity and device labels and merges them."""
    for name in ("Guest read", "Guest control", "Full", "Other"):
        label_registry.async_create(name)
    device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={("test", "1")}
    )
    device_registry.async_update_device(device.id, labels={"guest_control"})
    on_device = entity_registry.async_get_or_create(
        "light", "test", "1", device_id=device.id
    )
    both = entity_registry.async_get_or_create("light", "test", "2")
    entity_registry.async_update_entity(
        both.entity_id, labels={"guest_read", "guest_control"}
    )
    read_only = entity_registry.async_get_or_create("light", "test", "3")
    entity_registry.async_update_entity(read_only.entity_id, labels={"guest_read"})
    unlabelled = entity_registry.async_get_or_create("light", "test", "4")
    full = entity_registry.async_get_or_create("light", "test", "5")
    entity_registry.async_update_entity(full.entity_id, labels={"full", "other"})

    policy = {
        "label_ids": {
            "guest_read": {"read": True},
            "guest_control": {"control": True},
            "full": True,
        }
    }
    ENTITY_POLICY_SCHEMA(policy)
    compiled = compile_entities(policy, perm_lookup)
    assert compiled(on_device.entity_id, "control") is True
    assert compiled(on_device.entity_id, "read") is False
    assert compiled(both.entity_id, "read") is True
    assert compiled(both.entity_id, "control") is True
    assert compiled(read_only.entity_id, "read") is True
    assert compiled(read_only.entity_id, "control") is False
    assert compiled(unlabelled.entity_id, "read") is False
    assert compiled(full.entity_id, "edit") is True
    assert compiled("light.not_registered", "read") is False


def test_entities_area_registry_fallback(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    area_registry: ar.AreaRegistry,
    floor_registry: fr.FloorRegistry,
) -> None:
    """Test floor lookup works when the lookup was built without an area registry."""
    floor_registry.async_create("Upstairs")
    area_registry.async_create("Bedroom", floor_id="upstairs")
    entry = entity_registry.async_get_or_create("light", "test", "1")
    entity_registry.async_update_entity(entry.entity_id, area_id="bedroom")

    compiled = compile_entities(
        {"floor_ids": {"upstairs": True}},
        PermissionLookup(entity_registry, device_registry),
    )
    assert compiled(entry.entity_id, "read") is True
