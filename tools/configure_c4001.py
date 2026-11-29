"""Apply the project's verified C4001 SEN0610 profile over I2C once."""

from machine import I2C, Pin
from time import sleep_ms

I2C_ADDRESS = 0x2A
MAX_RANGE_CM = 240
TRIGGER_RANGE_CM = 240
HOLD_SECONDS = 15

REG_STATUS = 0x00
REG_CONTROL = 0x01
REG_MODE_CONTROL = 0x02
REG_TRIGGER_DELAY = 0x22
REG_KEEP_TIMEOUT = 0x23
REG_MIN_RANGE = 0x25
REG_MAX_RANGE = 0x27
REG_TRIGGER_RANGE = 0x29

INITIALIZED = 0x80
RUNNING = 0x01
RANGING_MODE = 0x02
START = b"\x55"
STOP = b"\x33"
CHANGE_MODE = b"\x3b"
SAVE = b"\x5c"


def read_status(bus):
    return bus.readfrom_mem(I2C_ADDRESS, REG_STATUS, 1)[0]


def read_word(bus, register):
    return int.from_bytes(bus.readfrom_mem(I2C_ADDRESS, register, 2), "little")


def read_profile(bus):
    return (
        read_word(bus, REG_MAX_RANGE),
        read_word(bus, REG_TRIGGER_RANGE),
        read_word(bus, REG_KEEP_TIMEOUT),
    )


def show_profile(label, minimum, profile):
    maximum, trigger, hold = profile
    print(label, "min_cm=", minimum, "max_cm=", maximum,
          "trigger_cm=", trigger, "hold_s=", hold / 2)


def wait_ready(bus):
    for _ in range(30):
        try:
            status = read_status(bus)
        except OSError:
            status = 0
        if status & INITIALIZED:
            return status
        sleep_ms(100)
    raise OSError("C4001 not ready. Check power, SDA/SCL, and IIC / 0x2A.")


def configure(bus):
    status = wait_ready(bus)
    if status & RANGING_MODE:
        bus.writeto_mem(I2C_ADDRESS, REG_MODE_CONTROL, CHANGE_MODE)
        sleep_ms(1500)
        status = wait_ready(bus)
        if status & RANGING_MODE:
            raise RuntimeError("C4001 did not enter presence mode.")
        mode_changed = True
    else:
        mode_changed = False

    minimum = read_word(bus, REG_MIN_RANGE)
    expected = (MAX_RANGE_CM, TRIGGER_RANGE_CM, HOLD_SECONDS * 2)
    current = read_profile(bus)
    show_profile("Before:", minimum, current)
    if minimum >= MAX_RANGE_CM:
        raise ValueError("Current minimum range must be below the requested maximum.")

    needs_save = mode_changed or current != expected
    resume = bool(status & RUNNING)
    if needs_save and resume:
        bus.writeto_mem(I2C_ADDRESS, REG_CONTROL, STOP)
        sleep_ms(200)
    try:
        if current != expected:
            # Use the vendor's contiguous writes while preserving the other fields.
            ranges = b"".join(value.to_bytes(2, "little") for value in (minimum, MAX_RANGE_CM, TRIGGER_RANGE_CM))
            bus.writeto_mem(I2C_ADDRESS, REG_MIN_RANGE, ranges)
            trigger_delay = bus.readfrom_mem(I2C_ADDRESS, REG_TRIGGER_DELAY, 1)
            bus.writeto_mem(I2C_ADDRESS, REG_TRIGGER_DELAY, trigger_delay + expected[2].to_bytes(2, "little"))
        if needs_save:
            bus.writeto_mem(I2C_ADDRESS, REG_MODE_CONTROL, SAVE)
            sleep_ms(500)
        resume = True
    finally:
        if resume and not read_status(bus) & RUNNING:
            bus.writeto_mem(I2C_ADDRESS, REG_CONTROL, START)
            sleep_ms(200)

    final = read_profile(bus)
    show_profile("After: ", read_word(bus, REG_MIN_RANGE), final)
    if final != expected or not read_status(bus) & RUNNING:
        raise RuntimeError("C4001 readback or restart check failed.")
    print("C4001 profile verified.", "Saved." if needs_save else "Already configured.")


if __name__ == "__main__":
    configure(I2C(0, scl=Pin(5), sda=Pin(4), freq=100_000))
