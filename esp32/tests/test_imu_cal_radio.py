# Laptop tests for tools/imu_calibrate_radio.py: calibration from telemetry rows. No hardware.
import unittest

import fakes  # noqa: F401  (sets sys.path)
import cs_proto as P
import imu_calibrate as IC
import imu_calibrate_radio as R


def rows(az, n=60, boot="ABCD", gyro=(0.5, -0.3, 0.2), st=None):
    out = []
    for i in range(n):
        j = (i % 3 - 1) * 0.001                    # small noise
        out.append({"st_imu": str(P.ST_OK if st is None else st), "boot_id": boot,
                    "ax_g": "%.3f" % (0.01 + j), "ay_g": "%.3f" % (-0.02 + j), "az_g": "%.3f" % (az + j),
                    "gx_dps": "%.1f" % gyro[0], "gy_dps": "%.1f" % gyro[1], "gz_dps": "%.1f" % gyro[2]})
    return out


class CalFromTelemetry(unittest.TestCase):
    def test_two_positions_give_offset_scale_and_bias(self):
        up, down = R.stats(rows(1.03), 0x70), R.stats(rows(-0.99), 0x70)
        IC.check_position(up, True)
        IC.check_position(down, False)
        obj = IC.compute_cal(up, down, "2026-12-03 12:00")
        self.assertAlmostEqual(obj["accel_z_offset_g"], 0.02, places=3)
        self.assertAlmostEqual(obj["accel_z_scale"], 1.01, places=3)
        self.assertEqual([round(b, 2) for b in obj["gyro_bias_dps"]], [0.5, -0.3, 0.2])
        self.assertEqual(obj["who_am_i"], 0x70)

    def test_refuses_bad_data(self):
        with self.assertRaises(IC.CalError):
            R.stats(rows(1.0, n=10), 0x70)                         # too few frames
        with self.assertRaises(IC.CalError):
            R.stats(rows(1.0, n=40) + rows(1.0, n=40, boot="FFFF"), 0x70)   # rebooted
        with self.assertRaises(IC.CalError):
            R.stats(rows(1.0, st=P.ST_NOT_PRESENT), 0x70)          # IMU not ok
        with self.assertRaises(IC.CalError):
            IC.check_position(R.stats(rows(-1.0), 0x70), True)     # wrong way up


if __name__ == "__main__":
    unittest.main()
