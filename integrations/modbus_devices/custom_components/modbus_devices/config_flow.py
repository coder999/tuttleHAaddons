from __future__ import annotations

from modbus_connection import ModbusError
import probatio as vol  # HA 2026.11 replaced voluptuous with probatio (same API)

from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SerialPortSelector,
)

from . import DOMAIN, devices



def number_box(highest: int):
    """A plain int range would show as a slider without its value."""
    box = NumberSelectorConfig(min=1, max=highest, step=1, mode=NumberSelectorMode.BOX)
    return vol.All(NumberSelector(box), vol.Coerce(int))


UNIT_ID = {vol.Required("unit_id", default=1): number_box(247)}
SCHEMAS = {
    devices.RELAY: vol.Schema(
        {
            vol.Required("host"): str,
            vol.Required("port", default=502): number_box(65535),
            **UNIT_ID,
        }
    ),
    devices.TEMP: vol.Schema({vol.Required("device"): SerialPortSelector(), **UNIT_ID}),
}
# Device name + entity name: "Waveshare Relay 1", "Temperature Probe 1"
TITLES = {devices.RELAY: "Waveshare", devices.TEMP: "Temperature"}


class ModbusDevicesFlow(ConfigFlow, domain=DOMAIN):
    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=list(SCHEMAS))

    async def async_step_waveshare_relay(self, user_input=None) -> ConfigFlowResult:
        return await self._connect(devices.RELAY, user_input)

    async def async_step_ds18b20(self, user_input=None) -> ConfigFlowResult:
        return await self._connect(devices.TEMP, user_input)

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        """New address or port, or a probe added: look at the device again."""
        kind = self._get_reconfigure_entry().data["kind"]
        return await getattr(self, f"async_step_{kind}")(user_input)

    async def _connect(self, kind: str, user_input: dict | None) -> ConfigFlowResult:
        reconfiguring = self.source == SOURCE_RECONFIGURE
        errors = {}
        if user_input is not None:
            self._async_abort_entries_match(user_input)
            try:
                async with async_get_temporary_unit(
                    self.hass, devices.params(kind, user_input), user_input["unit_id"]
                ) as unit:
                    found = await devices.probe(kind, unit)
            except ModbusError:
                errors["base"] = "cannot_connect"
            except HomeAssistantError:
                errors["base"] = "device_in_use"
            else:
                if found.get("slots") == []:
                    errors["base"] = "no_probes"
                else:
                    data = {"kind": kind, **user_input, "found": found}
                    if reconfiguring:
                        return self.async_update_reload_and_abort(
                            self._get_reconfigure_entry(), data=data
                        )
                    return self.async_create_entry(title=TITLES[kind], data=data)
        suggested = user_input or (self._get_reconfigure_entry().data if reconfiguring else None)
        return self.async_show_form(
            step_id=kind,
            data_schema=self.add_suggested_values_to_schema(SCHEMAS[kind], suggested),
            errors=errors,
        )
