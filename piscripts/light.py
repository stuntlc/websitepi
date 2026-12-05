from ads1115 import light_level, light_voltage

voltage = light_voltage()
level = light_level(voltage)

print(f"{voltage:.3f} V  →  {level}")
