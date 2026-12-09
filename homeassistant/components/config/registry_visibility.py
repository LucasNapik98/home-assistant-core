"""Registry entries a user without full entity access may see."""

from dataclasses import dataclass, field

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)


@dataclass(slots=True)
class VisibleRegistryIds:
    """IDs of the registry entries a user may see.

    Devices, areas, floors, labels and categories are visible when they hold an
    entity the user may read.
    """

    entity_ids: set[str] = field(default_factory=set)
    device_ids: set[str] = field(default_factory=set)
    area_ids: set[str] = field(default_factory=set)
    floor_ids: set[str] = field(default_factory=set)
    label_ids: set[str] = field(default_factory=set)
    category_ids: set[str] = field(default_factory=set)


@callback
def async_user_is_restricted(user: User) -> bool:
    """Return if the user may not read every entity."""
    return not user.is_admin and not user.permissions.access_all_entities(POLICY_READ)


@callback
def async_get_visible_registry_ids(
    hass: HomeAssistant, user: User
) -> VisibleRegistryIds | None:
    """Return the registry IDs the user may see, None if they may see everything."""
    if not async_user_is_restricted(user):
        return None

    check_entity = user.permissions.check_entity
    device_registry = dr.async_get(hass)
    area_registry = ar.async_get(hass)
    visible = VisibleRegistryIds()

    for entry in er.async_get(hass).entities.values():
        if not check_entity(entry.entity_id, POLICY_READ):
            continue
        visible.entity_ids.add(entry.entity_id)
        visible.label_ids.update(entry.labels)
        visible.category_ids.update(entry.categories.values())
        if entry.area_id is not None:
            visible.area_ids.add(entry.area_id)
        if entry.device_id is not None:
            visible.device_ids.add(entry.device_id)

    for device_id in visible.device_ids:
        if (device := device_registry.async_get(device_id)) is None:
            continue
        visible.label_ids.update(device.labels)
        if (area_id := dr.async_get_effective_area_id(hass, device)) is not None:
            visible.area_ids.add(area_id)

    for area_id in visible.area_ids:
        if (area := area_registry.async_get_area(area_id)) is None:
            continue
        visible.label_ids.update(area.labels)
        if area.floor_id is not None:
            visible.floor_ids.add(area.floor_id)

    return visible
