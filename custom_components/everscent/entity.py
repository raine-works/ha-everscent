"""Base entity for EverScent."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EverScentConfigEntry, EverScentDataUpdateCoordinator


@callback
def async_add_as_found(
    entry: EverScentConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entities: Callable[[], Iterable[EverScentEntity]],
) -> None:
    """Add a platform's entities now, and those a later poll finds.

    ``entities`` returns every entity the coordinator's current data calls for; after
    each poll, the ones whose unique id hasn't been added yet are. It keeps a
    schedule or a diffuser added in the EverScent app from needing a reload.
    """
    added: set[str | None] = set()

    @callback
    def _add_new() -> None:
        new = [entity for entity in entities() if entity.unique_id not in added]
        if new:
            added.update(entity.unique_id for entity in new)
            async_add_entities(new)

    _add_new()
    entry.async_on_unload(entry.runtime_data.async_add_listener(_add_new))


class EverScentEntity(CoordinatorEntity[EverScentDataUpdateCoordinator]):
    """Base class for entities tied to a single EverScent device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EverScentDataUpdateCoordinator, device_id: int
    ) -> None:
        """Initialize the entity for a device id."""
        super().__init__(coordinator)
        self._device_id = device_id

    @property
    def _detail(self) -> dict[str, Any]:
        """Return the current device detail dict."""
        return self.coordinator.data[self._device_id]["detail"]

    @property
    def _schedules(self) -> list[dict[str, Any]]:
        """Return the current schedule list."""
        return self.coordinator.data[self._device_id]["schedules"]

    @property
    def available(self) -> bool:
        """Return True if the device is present in the latest poll."""
        return (
            super().available
            and self.coordinator.data is not None
            and self._device_id in self.coordinator.data
        )

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry info."""
        detail = self._detail
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._device_id))},
            name=detail.get("deviceName") or detail.get("displayName"),
            manufacturer="EverScent",
            model="Whole Home Diffuser",
            sw_version=detail.get("version"),
            connections=({("mac", detail["macId"])} if detail.get("macId") else set()),
        )
