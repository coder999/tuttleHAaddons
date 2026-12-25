from __future__ import annotations

from modbus_connection import ModbusError

from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import HomeAssistantError

from . import DOMAIN, ModbusDeviceEntity
from .devices import CHANNELS


async def async_setup_entry(hass, entry, add_entities):
    add_entities(Relay(entry.runtime_data, "relays", i) for i in range(CHANNELS))


class Relay(ModbusDeviceEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return self._value

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)

    async def _set(self, on: bool) -> None:
        try:
            await self.coordinator.unit.write_coil(self._index, on)
        except ModbusError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_switched",
                translation_placeholders={"relay": str(self._index + 1), "error": str(err)},
            ) from err
        # The board confirmed the write; the next poll reads the real state back.
        self.coordinator.data["relays"][self._index] = on
        self.async_write_ha_state()
