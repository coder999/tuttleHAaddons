"""What each supported device looks like on the wire. No Home Assistant imports.

Reads return {"relays": [...], "inputs": [...]} or {"temps": {slot: degrees C or None}}.
"""

from __future__ import annotations

from modbus_connection import (
    ModbusExceptionError,
    ModbusSerialParams,
    ModbusTcpParams,
    ModbusUnit,
)

RELAY = "waveshare_relay"
TEMP = "ds18b20"
MODELS = {
    RELAY: ("Waveshare", "Modbus POE ETH Relay (8 channels)"),
    TEMP: (None, "DS18B20 USB (Modbus RTU)"),
}
SCAN_SECONDS = {RELAY: 2, TEMP: 30}

CHANNELS = 8
TEMP_SLOTS = 6  # the board answers for six probes, wired or not
NO_PROBE = 0x7FFF


def params(kind: str, data: dict) -> ModbusTcpParams | ModbusSerialParams:
    if kind == RELAY:
        return ModbusTcpParams(host=data["host"], port=data["port"])
    return ModbusSerialParams(device=data["device"])  # 9600 8N1 RTU is the default


def decode_temp(raw: int) -> float | None:
    """Signed tenths of a degree C."""
    if raw == NO_PROBE:
        return None
    return (raw - 0x10000 if raw & 0x8000 else raw) / 10


async def probe(kind: str, unit: ModbusUnit) -> dict:
    """Read-only: check the device answers and find out what it has."""
    if kind == RELAY:
        await unit.read_coils(0, CHANNELS)
        try:
            await unit.read_discrete_inputs(0, CHANNELS)
        except ModbusExceptionError:  # the board answered "I don't have those"
            return {"inputs": False}
        return {"inputs": True}
    slots = []
    for slot in range(TEMP_SLOTS):
        try:
            raw = (await unit.read_holding_registers(slot, 1))[0]
        except ModbusExceptionError:
            break  # a smaller board: no more slots
        if raw != NO_PROBE:
            slots.append(slot)
    return {"slots": slots}


async def read(kind: str, unit: ModbusUnit, found: dict) -> dict:
    if kind == RELAY:
        # Coils last: a switch command that lands between the two reads is then already
        # in the answer, so the poll can't flip the switch back for a moment.
        inputs = await unit.read_discrete_inputs(0, CHANNELS) if found["inputs"] else []
        return {"inputs": inputs[:CHANNELS], "relays": (await unit.read_coils(0, CHANNELS))[:CHANNELS]}
    raw = await unit.read_holding_registers(0, max(found["slots"]) + 1)
    return {"temps": {slot: decode_temp(raw[slot]) for slot in found["slots"]}}
