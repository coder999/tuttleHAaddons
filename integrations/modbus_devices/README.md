# Modbus Devices (Home Assistant custom integration)

Sets up two Modbus devices from Home Assistant's UI instead of a `modbus:` block in
`configuration.yaml`. It is a custom integration, not an add-on, so the add-on store does not
list it.

| Device | Connection | Entities |
| --- | --- | --- |
| Waveshare Modbus POE ETH Relay, 8 channels | Modbus TCP | 8 switches, plus 8 binary sensors if the board has digital inputs |
| DS18B20 board with a CH340 USB port | Modbus RTU, 9600 8N1 | One temperature sensor per connected probe, up to 6 |

![The relay's device page](screenshot.png)

It needs Home Assistant 2026.11 or later. Home Assistant's own `modbus` integration holds the
connection, so there is nothing extra to install.

- Setup, polling, restarts and outages only read from the relay board. A relay switches only when
  its switch entity is used.
- A probe that is unplugged makes its own sensor unavailable; the others keep working.

## Install

Copy it into Home Assistant and restart fully; custom code only loads at startup:

```sh
tar -C custom_components -c --exclude=__pycache__ modbus_devices | ssh <ha-host> 'tar -C /config/custom_components -x'
```

Then go to **Settings > Devices & services > Add integration > Modbus Devices**.

To change an address or USB port, or after you add a probe, use **Reconfigure** on the device's
entry. Entities keep their IDs.

## Replacing a `modbus:` YAML block

1. Remove the device's block from the YAML and restart. A USB port has one user at a time, so the
   probes cannot be set up while the block is there.
2. Add the device here.
3. Delete the old entities (**Settings > Devices & services > Entities**, status "Not provided"),
   then give their entity IDs to the new ones. Dashboards and automations then keep working.

## Code

`devices.py` holds the registers, polling intervals and decoding. A new device type starts there,
then needs a form in `config_flow.py` and `translations/en.json`, and its platforms in
`__init__.py`.

`test_integration.py` runs the integration in a real Home Assistant core against simulated
devices. Its header says how to run it.
