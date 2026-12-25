from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity

from . import ModbusDeviceEntity
from .devices import CHANNELS


async def async_setup_entry(hass, entry, add_entities):
    if entry.data["found"]["inputs"]:
        add_entities(Input(entry.runtime_data, "inputs", i) for i in range(CHANNELS))


class Input(ModbusDeviceEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool:
        return self._value
