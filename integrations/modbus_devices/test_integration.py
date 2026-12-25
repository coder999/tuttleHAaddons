"""Runs the integration in a real Home Assistant core against simulated devices.

  uv venv --python 3.14 venv
  uv pip install --python venv/bin/python homeassistant==2026.12.3 "modbus-connection[tmodbus]==4.12.8" tmodbus==1.1.0 pymodbus==3.13.1
  venv/bin/python test_integration.py

The relay is a Modbus TCP server on localhost, the probes a Modbus RTU slave on a pty.
"""
import asyncio
import logging
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import tty

sys.path.insert(0, str(Path(__file__).parent))  # where HA looks for custom_components

from custom_components.modbus_devices.diagnostics import async_get_config_entry_diagnostics
from homeassistant import bootstrap, loader
from homeassistant.config_entries import ConfigEntries, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

DOMAIN = "modbus_devices"


def pack_bits(bits):
    return bytes([1, sum(b << i for i, b in enumerate(bits))])


class RelayBoard:
    def __init__(self, has_inputs):
        self.coils, self.inputs = [False] * 8, [False] * 8
        self.has_inputs, self.writes, self.refuse_writes = has_inputs, [], False

    async def start(self, port=0):
        self.conns = set()
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", port)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    def stop(self):
        self.server.close()
        for writer in self.conns:
            writer.close()

    async def serve(self, reader, writer):
        self.conns.add(writer)
        try:
            while True:
                tid, _, size, unit = struct.unpack(">HHHB", await reader.readexactly(7))
                pdu = self.answer(await reader.readexactly(size - 1))
                writer.write(struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu)
        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()

    def answer(self, pdu):
        fn, addr, arg = struct.unpack(">BHH", pdu)
        if fn == 1:
            return bytes([1]) + pack_bits(self.coils[addr:addr + arg])
        if fn == 2 and self.has_inputs:
            return bytes([2]) + pack_bits(self.inputs[addr:addr + arg])
        if fn == 5 and not self.refuse_writes:
            self.writes.append((addr, arg == 0xFF00))
            self.coils[addr] = arg == 0xFF00
            return pdu
        return bytes([fn | 0x80, 4 if fn == 5 else 1])


def crc(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return struct.pack("<H", c)


class ProbeBoard:
    """Answers like the real one: 0x7FFF for empty slots, exception 1 for function 4."""

    def __init__(self, regs):
        self.regs = regs
        self.fd, slave = os.openpty()
        tty.setraw(slave)
        self.path = os.ttyname(slave)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        buf = b""
        while True:
            buf += os.read(self.fd, 64)
            while len(buf) >= 8:
                req, buf = buf[:8], buf[8:]
                assert crc(req[:6]) == req[6:], req.hex()
                unit, fn, addr, count = struct.unpack(">BBHH", req[:6])
                if fn == 3:
                    body = bytes([unit, 3, count * 2]) + struct.pack(f">{count}H", *self.regs[addr:addr + count])
                else:
                    body = bytes([unit, fn | 0x80, 1])
                os.write(self.fd, body + crc(body))


async def start_hass(config_dir):
    hass = HomeAssistant(config_dir)
    hass.config_entries = ConfigEntries(hass, {})
    hass.config.skip_pip = True
    loader.async_setup(hass)
    assert await bootstrap.async_load_base_functionality(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "modbus", {})
    hass.config.components.add("usb")  # only lists ports for the form, and needs the web server
    await hass.async_start()
    return hass


async def add(hass, kind, data):
    flow = hass.config_entries.flow
    menu = await flow.async_init(DOMAIN, context={"source": "user"})
    assert menu["type"] == "menu", menu
    form = await flow.async_configure(menu["flow_id"], {"next_step_id": kind})
    assert form["type"] == "form", form
    result = await flow.async_configure(form["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        hass = await start_hass(tmp)
        try:
            await check_probes(hass)
            await check_relay(hass)
            await check_relay_without_inputs(hass)
        finally:
            await hass.async_stop(force=True)


async def check_probes(hass):
    def temp(n):
        return hass.states.get(f"sensor.temperature_probe_{n}").state

    board = ProbeBoard([0x7FFF] * 6)
    result = await add(hass, "ds18b20", {"device": board.path, "unit_id": 1})
    assert result["errors"] == {"base": "no_probes"}, result
    # 0x00E4 is a captured reading (22.8 C); 0xFFCE is -5.0
    board.regs[:3] = [0x00E4, 0xFFCE, 0x00B9]
    result = await add(hass, "ds18b20", {"device": board.path, "unit_id": 1})
    assert result["type"] == "create_entry" and result["data"]["found"] == {"slots": [0, 1, 2]}, result
    entry = result["result"]
    assert [temp(n) for n in (1, 2, 3)] == ["22.8", "-5.0", "18.5"]
    assert hass.states.get("sensor.temperature_probe_4") is None

    board.regs[1] = 0x7FFF  # one probe unplugged: only that one goes unavailable
    await entry.runtime_data.async_refresh()
    assert [temp(n) for n in (1, 2, 3)] == ["22.8", "unavailable", "18.5"]

    again = await add(hass, "ds18b20", {"device": board.path, "unit_id": 1})
    assert again["reason"] == "already_configured", again

    board.regs[1], board.regs[3] = 0x00C8, 0x00D2  # a fourth probe, picked up by Reconfigure
    before = er.async_get(hass).async_get("sensor.temperature_probe_1").unique_id
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id})
    assert form["type"] == "form" and form["step_id"] == "ds18b20", form
    done = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"device": board.path, "unit_id": 1})
    await hass.async_block_till_done()
    assert done["reason"] == "reconfigure_successful", done
    assert [temp(n) for n in (1, 2, 3, 4)] == ["22.8", "20.0", "18.5", "21.0"]
    assert er.async_get(hass).async_get("sensor.temperature_probe_1").unique_id == before
    print("ok: probes")


async def check_relay(hass):
    def state(kind, n):
        return hass.states.get(f"{kind}.waveshare_{'relay' if kind == 'switch' else 'input'}_{n}").state

    async def switch(n, action):
        await hass.services.async_call(
            "switch", action, {"entity_id": f"switch.waveshare_relay_{n}"}, blocking=True)

    board = await RelayBoard(has_inputs=True).start()
    board.coils[2] = board.inputs[7] = True  # relay 3 already on: setup must leave it alone
    port, unused = board.port, {"host": "127.0.0.1", "port": 1, "unit_id": 1}
    assert (await add(hass, "waveshare_relay", unused))["errors"] == {"base": "cannot_connect"}
    result = await add(hass, "waveshare_relay", {**unused, "port": port})
    assert result["type"] == "create_entry", result
    entry = result["result"]
    assert [state("switch", n) for n in range(1, 9)] == ["off", "off", "on"] + ["off"] * 5
    assert [state("binary_sensor", n) for n in range(1, 9)] == ["off"] * 7 + ["on"]

    await switch(8, "turn_on")
    assert board.writes == [(7, True)] and state("switch", 8) == "on"
    await switch(3, "turn_off")
    assert board.writes == [(7, True), (2, False)] and state("switch", 3) == "off"
    await entry.runtime_data.async_refresh()
    assert (state("switch", 8), state("switch", 3)) == ("on", "off")

    board.coils[0] = True  # switched by something else: the poll notices
    await entry.runtime_data.async_refresh()
    assert state("switch", 1) == "on"

    board.refuse_writes = True
    try:
        await switch(5, "turn_on")
        raise AssertionError("a refused write must be reported")
    except HomeAssistantError as err:
        assert "Relay 5 did not switch" in str(err), err
        assert state("switch", 5) == "off"
    board.refuse_writes = False

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["settings"]["host"] == "**REDACTED**" and diagnostics["last_poll_ok"]

    writes, coils = list(board.writes), list(board.coils)
    board.stop()
    await entry.runtime_data.async_refresh()
    assert state("switch", 8) == state("binary_sensor", 1) == "unavailable"
    await board.start(port)
    await entry.runtime_data.async_refresh()
    assert state("switch", 8) == "on"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert (board.writes, board.coils) == (writes, coils), "outage, reload or unload switched a relay"
    print("ok: relay")


async def check_relay_without_inputs(hass):
    board = await RelayBoard(has_inputs=False).start()
    result = await add(hass, "waveshare_relay", {"host": "127.0.0.1", "port": board.port, "unit_id": 1})
    assert result["data"]["found"] == {"inputs": False}, result
    entities = er.async_entries_for_config_entry(er.async_get(hass), result["result"].entry_id)
    assert {e.domain for e in entities} == {"switch"} and len(entities) == 8
    print("ok: relay without inputs")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(asyncio.wait_for(main(), 60))
    print("all ok")
