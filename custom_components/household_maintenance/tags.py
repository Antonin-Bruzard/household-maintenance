"""Read-only access to the Home Assistant NFC tag registry.

Chosen source (documented in README and ARCHITECTURE): the backend reads the
``tag`` component's storage collection from ``hass.data`` and resolves each
tag's name from the entity registry (the same data the frontend ``tag/list``
WebSocket command returns). This works for every authenticated household user,
not only administrators, and avoids depending on the admin-only WebSocket.
"""
from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

TAG_DOMAIN = "tag"


def _tag_collection(hass: HomeAssistant) -> Any:
    data = getattr(hass, "data", None) or {}
    candidates = []
    try:
        from homeassistant.components import tag as tag_component
    except Exception:  # noqa: BLE001 - the tag component may be absent
        tag_component = None
    if tag_component is not None:
        candidates.extend(
            [
                getattr(tag_component, "TAG_DATA", TAG_DOMAIN),
                getattr(tag_component, "DOMAIN", TAG_DOMAIN),
            ]
        )
    candidates.append(TAG_DOMAIN)
    for key in candidates:
        try:
            collection = data.get(key)
        except TypeError:
            collection = None
        if collection is not None:
            return collection
    return None


def _tag_items_raw(collection: Any) -> list[dict[str, Any]]:
    items_getter = getattr(collection, "async_items", None)
    if not callable(items_getter):
        return []
    items = items_getter()
    if isinstance(items, dict):
        values = list(items.values())
    else:
        values = list(items or [])
    return [item for item in values if isinstance(item, dict)]


def tag_items(hass: HomeAssistant) -> list[dict[str, str]]:
    """Every known Home Assistant tag as ``{"id", "name"}`` (id when unnamed)."""
    collection = _tag_collection(hass)
    if collection is None:
        return []
    registry = er.async_get(hass)
    result: list[dict[str, str]] = []
    for item in _tag_items_raw(collection):
        tag_id = item.get("id")
        if not isinstance(tag_id, str) or not tag_id:
            continue
        name = item.get("name") if isinstance(item.get("name"), str) and item.get("name") else None
        entity_id = registry.async_get_entity_id(TAG_DOMAIN, TAG_DOMAIN, tag_id)
        if entity_id:
            entity = registry.async_get(entity_id)
            if entity is not None and entity.name:
                name = entity.name
        result.append({"id": tag_id, "name": name or tag_id})
    result.sort(key=lambda tag: (tag["name"].casefold(), tag["id"]))
    return result


def known_tag_ids(hass: HomeAssistant) -> set[str]:
    """Ids of the known Home Assistant tags, for task validation."""
    return {tag["id"] for tag in tag_items(hass)}
