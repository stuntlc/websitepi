import time
from ads1115 import LSB, VOLTAGE_DIVIDER, read_raw

while True:
    raw = read_raw(0)
    v_meas = raw * LSB
    v_in = v_meas * VOLTAGE_DIVIDER

    print(f"ADC pin: {v_meas:.3f} V   |   Input: {v_in:.2f} V")
    time.sleep(0.5)
