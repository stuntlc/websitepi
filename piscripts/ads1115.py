"""Shared, serialized ADS1115 conversions for the Pi sensor inputs."""
import time

LOCK_PATH = "/run/websitepi/adc.lock"
ADDRESS = 0x48
LSB = 4.096 / 32768.0
VOLTAGE_DIVIDER = (470000 + 39000) / 39000
VOLTAGE_CALIBRATION = 1.00864  # Approximate buck-display calibration; verify with a multimeter.


def read_raw(channel):
    if channel not in (0, 1):
        raise ValueError("Unsupported ADS1115 channel")

    import fcntl
    import smbus

    with open(LOCK_PATH, "r+") as lock:
        deadline = time.monotonic() + 2
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("ADS1115 is busy")
                time.sleep(0.01)
        bus = smbus.SMBus(1)
        try:
            config = 0x8000 | (0x4000 + channel * 0x1000) | 0x0200 | 0x0100 | 0x0080
            bus.write_i2c_block_data(ADDRESS, 0x01, [(config >> 8) & 0xFF, config & 0xFF])
            time.sleep(0.01)
            data = bus.read_i2c_block_data(ADDRESS, 0x00, 2)
        finally:
            bus.close()
        raw = (data[0] << 8) | data[1]
        return raw - 65536 if raw > 32767 else raw


def pack_voltage():
    return read_raw(0) * LSB * VOLTAGE_DIVIDER * VOLTAGE_CALIBRATION


def light_voltage():
    return read_raw(1) * LSB


def light_level(voltage):
    if voltage < 0.30:
        return "Dark"
    if voltage < 0.80:
        return "Medium dark"
    if voltage < 1.50:
        return "Normal light"
    if voltage < 2.50:
        return "Bright"
    return "Sunlight / very bright"
