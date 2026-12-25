from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfTemperature

from . import ModbusDeviceEntity


async def async_setup_entry(hass, entry, add_entities):
    add_entities(
        Probe(entry.runtime_data, "temps", slot)
        for slot in entry.data["found"]["slots"]
    )


class Probe(ModbusDeviceEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    @property
    def available(self) -> bool:
        return super().available and self._value is not None  # None: probe unplugged

    @property
    def native_value(self) -> float | None:
        return self._value
