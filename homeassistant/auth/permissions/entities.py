"""Entity permissions."""

from collections import OrderedDict
from collections.abc import Callable, Mapping

import probatio

from homeassistant.helpers import area_registry as ar, device_registry as dr

from .const import POLICY_CONTROL, POLICY_EDIT, POLICY_READ, SUBCAT_ALL
from .models import PermissionLookup
from .types import CategoryType, SubCategoryDict, ValueType
from .util import SubCatLookupType, compile_policy, lookup_all

SINGLE_ENTITY_SCHEMA = probatio.Any(
    True,
    probatio.Schema(
        {
            probatio.Optional(POLICY_READ): True,
            probatio.Optional(POLICY_CONTROL): True,
            probatio.Optional(POLICY_EDIT): True,
        }
    ),
)

ENTITY_DOMAINS = "domains"
ENTITY_AREAS = "area_ids"
ENTITY_DEVICE_IDS = "device_ids"
ENTITY_ENTITY_IDS = "entity_ids"
ENTITY_FLOORS = "floor_ids"
ENTITY_LABELS = "label_ids"

ENTITY_VALUES_SCHEMA = probatio.Any(True, probatio.Schema({str: SINGLE_ENTITY_SCHEMA}))

ENTITY_POLICY_SCHEMA = probatio.Any(
    True,
    probatio.Schema(
        {
            probatio.Optional(SUBCAT_ALL): SINGLE_ENTITY_SCHEMA,
            probatio.Optional(ENTITY_AREAS): ENTITY_VALUES_SCHEMA,
            probatio.Optional(ENTITY_DEVICE_IDS): ENTITY_VALUES_SCHEMA,
            probatio.Optional(ENTITY_DOMAINS): ENTITY_VALUES_SCHEMA,
            probatio.Optional(ENTITY_ENTITY_IDS): ENTITY_VALUES_SCHEMA,
            probatio.Optional(ENTITY_FLOORS): ENTITY_VALUES_SCHEMA,
            probatio.Optional(ENTITY_LABELS): ENTITY_VALUES_SCHEMA,
        }
    ),
)


def _lookup_domain(
    perm_lookup: PermissionLookup, domains_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permissions by domain."""
    return domains_dict.get(entity_id.partition(".")[0])


def _effective_area_id(perm_lookup: PermissionLookup, entity_id: str) -> str | None:
    """Return the entity's own area, falling back to its device's area."""
    if (entity_entry := perm_lookup.entity_registry.async_get(entity_id)) is None:
        return None

    if entity_entry.area_id is not None:
        return entity_entry.area_id

    if entity_entry.device_id is None:
        return None

    device_registry = perm_lookup.device_registry
    if (device_entry := device_registry.async_get(entity_entry.device_id)) is None:
        return None

    return dr.async_get_effective_area_id(device_registry.hass, device_entry)


def _lookup_area(
    perm_lookup: PermissionLookup, area_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permissions by area."""
    if (area_id := _effective_area_id(perm_lookup, entity_id)) is None:
        return None

    return area_dict.get(area_id)


def _lookup_floor(
    perm_lookup: PermissionLookup, floor_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permissions by the floor of the entity's area."""
    if (area_id := _effective_area_id(perm_lookup, entity_id)) is None:
        return None

    area_registry = perm_lookup.area_registry or ar.async_get(
        perm_lookup.entity_registry.hass
    )
    if (area := area_registry.async_get_area(area_id)) is None or (
        area.floor_id is None
    ):
        return None

    return floor_dict.get(area.floor_id)


def _entity_label_ids(perm_lookup: PermissionLookup, entity_id: str) -> set[str]:
    """Return the labels of an entity and of its device."""
    if (entity_entry := perm_lookup.entity_registry.async_get(entity_id)) is None:
        return set()

    label_ids = set(entity_entry.labels)
    if entity_entry.device_id is not None and (
        device_entry := perm_lookup.device_registry.async_get(entity_entry.device_id)
    ):
        label_ids.update(device_entry.labels)

    return label_ids


def _lookup_label(
    perm_lookup: PermissionLookup, label_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permissions by label, merging the labels it carries."""
    merged: dict[str, bool] | None = None
    for label_id in _entity_label_ids(perm_lookup, entity_id):
        if (value := label_dict.get(label_id)) is None:
            continue
        if value is True:
            return True
        if not isinstance(value, Mapping):
            continue
        if merged is None:
            merged = {}
        for key, allowed in value.items():
            if allowed:
                merged[key] = True

    return merged


def _lookup_device(
    perm_lookup: PermissionLookup, devices_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permissions by device."""
    entity_entry = perm_lookup.entity_registry.async_get(entity_id)

    if entity_entry is None or entity_entry.device_id is None:
        return None

    return devices_dict.get(entity_entry.device_id)


def _lookup_entity_id(
    perm_lookup: PermissionLookup, entities_dict: SubCategoryDict, entity_id: str
) -> ValueType | None:
    """Look up entity permission by entity id."""
    return entities_dict.get(entity_id)


def compile_entities(
    policy: CategoryType, perm_lookup: PermissionLookup
) -> Callable[[str, str], bool]:
    """Compile policy into a function that tests policy."""
    subcategories: SubCatLookupType = OrderedDict()
    subcategories[ENTITY_ENTITY_IDS] = _lookup_entity_id
    subcategories[ENTITY_DEVICE_IDS] = _lookup_device
    subcategories[ENTITY_LABELS] = _lookup_label
    subcategories[ENTITY_AREAS] = _lookup_area
    subcategories[ENTITY_FLOORS] = _lookup_floor
    subcategories[ENTITY_DOMAINS] = _lookup_domain
    subcategories[SUBCAT_ALL] = lookup_all

    return compile_policy(policy, subcategories, perm_lookup)
