"""Settings > Devices & services > Modbus Devices > Download diagnostics."""

from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    settings = async_redact_data(dict(entry.data), {"host"})
    if (coordinator := getattr(entry, "runtime_data", None)) is None:  # setup never succeeded
        return {"settings": settings, "state": entry.state.value, "reason": entry.reason}
    return {
        "settings": settings,
        "last_poll_ok": coordinator.last_update_success,
        "last_error": type(coordinator.last_exception).__name__ if coordinator.last_exception else None,
        "last_values": coordinator.data,
    }
