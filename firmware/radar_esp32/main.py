"""ESP32-C3 + DFRobot C4001. GET /api/presence returns one boolean."""

import asyncio
import network
from machine import I2C, Pin

WIFI_SSID = ""
WIFI_PASSWORD = ""
WIFI_TX_POWER_DBM = 12  # Set to None to compare against the firmware default.

RADAR_INTERFACE = "i2c"  # SEN0609: "out". SEN0610 with DIP set to IIC: "i2c".
OUT_GPIO = 4
OUT_ACTIVE_LEVEL = 1
I2C_SDA_GPIO = 4
I2C_SCL_GPIO = 5
I2C_ADDRESS = 0x2A
HTTP_PORT = 8080
WIFI_LED_GPIO = 8
WIFI_LED_ON = 0  # The typical C3 SuperMini blue LED is active low.
WIFI_LED_HALF_PERIOD_MS = 400

# C4001 presence-mode registers and commands from DFRobot_C4001.
REG_STATUS = 0x00
REG_CONTROL = 0x01
REG_MODE_CONTROL = 0x02
REG_PRESENCE = 0x10
SENSOR_INITIALIZED = 0x80
SENSOR_RUNNING = 0x01
RANGING_MODE = 0x02

presence = None


async def poll_i2c():
    global presence
    bus = I2C(0, scl=Pin(I2C_SCL_GPIO), sda=Pin(I2C_SDA_GPIO), freq=100_000)
    last_error = None

    while True:
        try:
            status = bus.readfrom_mem(I2C_ADDRESS, REG_STATUS, 1)[0]
            if not status & SENSOR_INITIALIZED:
                raise OSError("C4001 initializing")
            if status & RANGING_MODE:
                presence = None
                bus.writeto_mem(I2C_ADDRESS, REG_MODE_CONTROL, b"\x3b")
                await asyncio.sleep_ms(1500)
                continue
            if not status & SENSOR_RUNNING:
                presence = None
                bus.writeto_mem(I2C_ADDRESS, REG_CONTROL, b"\x55")
                await asyncio.sleep_ms(200)
                continue
            result = bus.readfrom_mem(I2C_ADDRESS, REG_PRESENCE, 1)[0]
            presence = bool(result & 1)
            last_error = None
        except OSError as error:
            presence = None
            if str(error) != last_error:
                last_error = str(error)
                print("C4001 I2C:", last_error)
        await asyncio.sleep_ms(250)


async def read_request(reader):
    data = bytearray()
    while len(data) < 2048:
        chunk = await reader.read(min(256, 2048 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
        if b"\r\n\r\n" in data:
            line_end = data.find(b"\r\n")
            first_line = bytes(data[:line_end]).split()
            if len(first_line) == 3 and first_line[2] in (b"HTTP/1.0", b"HTTP/1.1"):
                return first_line[:2]
            break
    return None


async def handle_client(reader, writer, out_pin):
    status = "400 Bad Request"
    body = b""
    try:
        request = await asyncio.wait_for_ms(read_request(reader), 1500)
        if request:
            method, path = request
            if path != b"/api/presence":
                status = "404 Not Found"
            elif method != b"GET":
                status = "405 Method Not Allowed"
            else:
                detected = presence
                if out_pin is not None:
                    detected = out_pin.value() == OUT_ACTIVE_LEVEL
                if detected is None:
                    status = "503 Service Unavailable"
                else:
                    status = "200 OK"
                    body = b'{"present":true}' if detected else b'{"present":false}'

        allow = "Allow: GET\r\n" if status.startswith("405") else ""
        header = (
            "HTTP/1.1 {}\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: {}\r\n"
            "Cache-Control: no-store\r\n"
            "{}Connection: close\r\n\r\n"
        ).format(status, len(body), allow)
        writer.write(header.encode() + body)
        await asyncio.wait_for_ms(writer.drain(), 1500)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def show_wifi_status(wlan):
    led = Pin(WIFI_LED_GPIO, Pin.OUT, value=1 - WIFI_LED_ON)
    blink_on = False
    while True:
        if wlan.isconnected():
            led.value(WIFI_LED_ON)
            blink_on = False
        else:
            blink_on = not blink_on
            led.value(WIFI_LED_ON if blink_on else 1 - WIFI_LED_ON)
        await asyncio.sleep_ms(WIFI_LED_HALF_PERIOD_MS)


def configure_tx_power(wlan):
    if WIFI_TX_POWER_DBM is not None:
        try:
            wlan.config(txpower=WIFI_TX_POWER_DBM)
        except (OSError, RuntimeError, ValueError) as error:
            print("Wi-Fi TX power setting failed:", error)
    try:
        print("Wi-Fi max TX power (dBm):", wlan.config("txpower"))
    except (OSError, RuntimeError, ValueError) as error:
        print("Wi-Fi TX power readback unavailable:", error)


async def main():
    if not WIFI_SSID:
        raise ValueError("Set WIFI_SSID and WIFI_PASSWORD before running.")

    out_pin = None
    if RADAR_INTERFACE == "out":
        out_pin = Pin(OUT_GPIO, Pin.IN)
        await asyncio.sleep_ms(3000)
    elif RADAR_INTERFACE == "i2c":
        asyncio.create_task(poll_i2c())
    else:
        raise ValueError('RADAR_INTERFACE must be "out" or "i2c".')

    async def serve_client(reader, writer):
        await handle_client(reader, writer, out_pin)

    wlan = network.WLAN(network.WLAN.IF_STA)
    wlan.active(False)
    wlan.active(True)
    configure_tx_power(wlan)
    asyncio.create_task(show_wifi_status(wlan))
    while True:
        try:
            if not wlan.isconnected():
                wlan.disconnect()
                wlan.connect(WIFI_SSID, WIFI_PASSWORD)
                for _ in range(60):
                    if wlan.isconnected():
                        break
                    await asyncio.sleep_ms(250)
            if wlan.isconnected():
                ip = wlan.ifconfig()[0]
                server = await asyncio.start_server(serve_client, ip, HTTP_PORT)
                try:
                    print("http://{}:{}/api/presence".format(ip, HTTP_PORT))
                    while wlan.isconnected() and wlan.ifconfig()[0] == ip:
                        await asyncio.sleep_ms(1000)
                finally:
                    server.close()
                    await server.wait_closed()
            else:
                print("Wi-Fi not connected. WLAN status:", wlan.status())
        except OSError as error:
            print("Wi-Fi/HTTP:", error)
        await asyncio.sleep_ms(3000)


if __name__ == "__main__":
    asyncio.run(main())

