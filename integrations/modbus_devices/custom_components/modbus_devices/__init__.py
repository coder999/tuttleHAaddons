"""Modbus devices set up from the UI, on Home Assistant's shared Modbus connection."""

from __future__ import annotations

from datetime import timedelta
import logging

from modbus_connection import ModbusError

from homeassistant.components.modbus import async_get_unit
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from . import devices

_LOGGER = logging.getLogger(__name__)
DOMAIN = "modbus_devices"
PLATFORMS = {
    devices.RELAY: [Platform.SWITCH, Platform.BINARY_SENSOR],
    devices.TEMP: [Platform.SENSOR],
}


class Coordinator(DataUpdateCoordinator[dict]):
    """Polls one device. Setup only reads; nothing here ever switches a relay by itself."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.kind = entry.data["kind"]
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(seconds=devices.SCAN_SECONDS[self.kind]),
        )
        self.unit = async_get_unit(
            hass, entry, devices.params(self.kind, entry.data), entry.data["unit_id"]
        )

    async def _async_update_data(self) -> dict:
        try:
            return await devices.read(self.kind, self.unit, self.config_entry.data["found"])
        except ModbusError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"error": str(err)},
            ) from err


class ModbusDeviceEntity(CoordinatorEntity[Coordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: Coordinator, key: str, index: int) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        manufacturer, model = devices.MODELS[coordinator.kind]
        self._key = key
        self._index = index
        self._attr_translation_key = key
        self._attr_translation_placeholders = {"number": str(index + 1)}
        self._attr_unique_id = f"{entry.entry_id}_{key}_{index + 1}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=manufacturer,
            model=model,
            name=entry.title,
        )

    @property
    def _value(self):
        return self.coordinator.data[self._key][self._index]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS[coordinator.kind])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS[entry.data["kind"]])
