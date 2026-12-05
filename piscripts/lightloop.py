import time
from ads1115 import light_level, light_voltage

# Smoothing buffer
SMOOTH_COUNT = 10
buffer = []

# Auto-calibration
min_v = 99
max_v = 0

while True:
    voltage = light_voltage()

    # Update smoothing buffer
    buffer.append(voltage)
    if len(buffer) > SMOOTH_COUNT:
        buffer.pop(0)
    smooth = sum(buffer) / len(buffer)

    # Auto-calibration
    min_v = min(min_v, smooth)
    max_v = max(max_v, smooth)
    span = max(max_v - min_v, 0.001)
    percent = (smooth - min_v) / span * 100

    level = light_level(smooth)

    print(f"{smooth:.3f} V  |  {level:18} | {percent:5.1f}% calibrated")

    time.sleep(0.2)
