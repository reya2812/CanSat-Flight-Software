# Python simulator facts that do not need the C++ reference (kept when the C++ comparison tests
# were removed with the C++ tree, D-031).
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cansat.sim import sim_math  # noqa: E402
from cansat.sim.scenarios import every_synthetic_scenario  # noqa: E402


class SimulatorScenarios(unittest.TestCase):
    def test_scenario_set_is_the_17(self):
        self.assertEqual(len(every_synthetic_scenario()), 17)

    def test_powf_comes_from_the_c_library(self):
        self.assertEqual(sim_math.POWF_SOURCE, "C library powf (ctypes)")


if __name__ == "__main__":
    unittest.main()
