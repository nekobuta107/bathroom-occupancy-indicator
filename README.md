# Bathroom Occupancy Indicator

[中文](README.zh-CN.md) / **English**

A two-device MicroPython project for checking whether a shared bathroom is occupied. An ESP32-C3 reads a C4001 presence radar. A Raspberry Pi Pico 2 W shows the result on a local web page and a red/green indicator box. A foot switch requests a fresh reading.

[Bill of materials and wiring](BOM.md)

## How it works

| Component | Role |
| --- | --- |
| ESP32-C3 SuperMini + C4001 SEN0610 | Reads presence over I²C. Serves `GET /api/presence` on port `8080`. |
| Raspberry Pi Pico 2 W | Queries the radar about every 2 seconds after each completed request and serves a status page on port `80`. |
| Foot switch and Refresh button | Request an immediate read from the radar node. |
| Red/green LEDs | Red means occupied and green means vacant. Red blinks when the Pico has no Wi-Fi connection. |

The display retains the last successful reading if a query fails and labels that reading as stale on the web page. With Wi-Fi connected and no successful reading yet, both LEDs stay off. The system uses local IPv4 addresses and HTTP.

## Setup

1. Follow [BOM and wiring](BOM.md). With power off, set the SEN0610 to **IIC** and address **0x2A**. Then [configure the C4001](#configure-the-c4001).
2. On a local copy of each `main.py`, enter `WIFI_SSID` and `WIFI_PASSWORD`. Both boards need to be on networks that can reach each other. A DHCP reservation for the ESP32 keeps its address stable.
3. Copy the radar entry point to the ESP32 and open `http://ESP32_IP:8080/api/presence` on the LAN. In the Pico entry point, set `RADAR_HOST` to that IPv4 address without a scheme or port. The radar build is based on the ESP32-C3 Generic MicroPython 1.29.0 environment used for this project.
4. Use `mpremote connect list` to identify the ports. With the appropriate serial port substituted for each placeholder, run from the repo root:

   ```powershell
   mpremote connect COM_RADAR fs cp .\firmware\radar_esp32\main.py :main.py
   mpremote connect COM_RADAR reset
   mpremote connect COM_PICO fs cp .\firmware\display_pico\main.py :main.py
   mpremote connect COM_PICO reset
   ```

   If using configured copies outside the repository, substitute those file paths on the `fs cp` lines.

5. Use the address printed by the Pico to open the dashboard. Test presence, vacancy, the foot switch and the refresh button. Briefly disconnect the radar's power to check that the dashboard marks the last reading as stale, then reconnect it and check recovery.

## Configure the C4001

With the SEN0610 wired as shown in [BOM.md](BOM.md) and set to **IIC / 0x2A**, run the configuration script once on the ESP32-C3, with its USB serial port connected:

```powershell
mpremote connect COM_RADAR run .\tools\configure_c4001.py
```

The script switches the sensor to presence mode if needed, applies a **240 cm maximum range**, **240 cm trigger range**, and **15 second absence hold**, and checks the values by reading them back. It keeps the current minimum range, trigger delay and sensitivities. Changes are saved on the radar itself. If those three values are already set and the radar is already in presence mode, it skips the flash write. Look for `C4001 profile verified.` and then reset the ESP32-C3 to resume its installed program. The target values reproduce this project's SEN0610 profile as read over I²C. See the [DFRobot C4001 driver](https://github.com/DFRobot/DFRobot_C4001) for the register definitions.

## Print the enclosures

| Enclosure | Base | Lid |
| --- | --- | --- |
| Pico 2 W display box, V4 | [Base_V4.stl](enclosures/display_pico/Base_V4.stl) | [Lid_V4.stl](enclosures/display_pico/Lid_V4.stl) |
| C4001 + ESP32 radar node | [C4001_ESP32_Base.stl](enclosures/radar_esp32/C4001_ESP32_Base.stl) | [C4001_ESP32_Lid.stl](enclosures/radar_esp32/C4001_ESP32_Lid.stl) |

STLs are in millimetres. Print the radar lid with its outer face down. Fit-check your USB plugs and cables before final assembly.

## Local API

| Device | Request | Response |
| --- | --- | --- |
| Radar | `GET /api/presence` | `{"present":true}` or `{"present":false}`. HTTP 503 while the radar has no valid sample. |
| Display | `GET /api/status` | `{"state":"occupied","radar_ok":true}`; the other state values are `vacant` and `unknown`. After a failed query, `radar_ok` becomes false and the last valid state is retained. |
| Display | `POST /api/refresh` | Empty request body. Returns state and radar availability after requesting a reading. |

## Notes

- The system runs on the local network. Keep the two devices on networks that can reach each other, and use the radar's reserved IPv4 address in `RADAR_HOST`.
- The 15 second absence hold starts after the radar's last detection. Pressing Refresh reads the sensor immediately and still respects that timing. Check the actual mounting position and confirm detection with the enclosure closed.
- When the page says the radar is unavailable, the displayed state is the last successful reading. Check the radar node if this persists.

## Editable enclosure designs and licenses

- [Pico 2 W enclosure](enclosures/display_pico/Pico_Pedal_Case_V4.FCStd)
- [C4001 and ESP32 enclosure](enclosures/radar_esp32/C4001_ESP32_Radar_Enclosure.FCStd)

See [license scope](LICENSING.md) for firmware, enclosure files, documentation, and embedded status artwork.
