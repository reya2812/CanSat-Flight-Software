# Laptop test for esp32/apps/power_profile.py: the report maths only.
import os
import runpy
import unittest

import fakes

PP = runpy.run_path(os.path.join(fakes.ESP32, "apps", "power_profile.py"), run_name="power_profile")


class PowerProfile(unittest.TestCase):
    def test_deltas_per_part(self):
        res = {"A": (40.0, 45.0, 4.98, 2000), "B": (43.5, 48.0, 4.98, 2000), "C": (44.2, 49.0, 4.98, 2000),
               "D": (110.0, 140.0, 4.95, 2000), "E": (118.0, 310.0, 4.94, 2000)}
        text = "\n".join(PP["table"](res))
        self.assertIn("IMU (MPU-6500)                            3.5", text)
        self.assertIn("BMP280 (measuring)                        0.7", text)
        self.assertIn("radio on, idle                           65.8", text)
        self.assertIn("ESP-NOW sending 4/s                       8.0", text)
        self.assertIn("TOTAL as in flight                      118.0", text)

    def test_partial_results_skip_missing_phases(self):
        text = "\n".join(PP["table"]({"A": (40.0, 41.0, 5.0, 10)}))
        self.assertIn("ESP32 + rest of measured rail", text)
        self.assertNotIn("IMU (MPU-6500)", text)


if __name__ == "__main__":
    unittest.main()
