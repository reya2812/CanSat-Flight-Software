# Laptop tests for ground CSV logging (tools/ground_logger.py, cs_display CSV
# columns) and IMU calibration (cs_mpu.parse_cal / MpuImu(cal), tools/imu_calibrate.py).
# Logic only: nothing here runs on a board.
import os
import runpy
import unittest

import fakes
from fakes import FakeI2C, mpu_regs
import cs_display
import cs_proto as P
from cs_mpu import MpuImu, parse_cal

GL = runpy.run_path(os.path.join(fakes.ESP32, "tools", "ground_logger.py"), run_name="ground_logger")
IC = runpy.run_path(os.path.join(fakes.ESP32, "tools", "imu_calibrate.py"), run_name="imu_calibrate")

GOOD_CAL = {"version": 1, "date": "2026-12-02 10:00", "who_am_i": 0x70, "accel_z_offset_g": 0.15,
            "accel_z_scale": 0.99, "gyro_bias_dps": [-2.0, -0.4, -0.5]}


def tlm_line(seq, boot="41117", gs_rssi="-50"):
    vals = {k: "" for k in GL["FIELDS"]}
    vals.update(seq=str(seq), boot_id=boot, gs_rssi=gs_rssi)
    return "TLM," + ",".join(vals[k] for k in GL["FIELDS"])


class GroundCsv(unittest.TestCase):
    def test_csv_line_has_ground_rssi_and_time(self):
        t = P.Telemetry()
        t.gs_rssi, t.gs_uptime_ms = -61, 12345
        line = cs_display.csv_line(t)
        cols = dict(zip(cs_display.CSV_HEADER.split(","), line.split(",")))
        self.assertEqual((cols["gs_rssi"], cols["gs_uptime_ms"]), ("-61", "12345"))

    def test_parse_tlm_skips_header_and_other_lines(self):
        self.assertIsNone(GL["parse_tlm"](cs_display.CSV_HEADER))
        self.assertIsNone(GL["parse_tlm"]("=== CanSat ground station  up 3s ==="))
        self.assertIsNone(GL["parse_tlm"]("TLM,1,2,3"))                     # wrong field count
        self.assertEqual(GL["parse_tlm"](tlm_line(7) + "\r")["seq"], "7")

    def test_stats_loss_gap_rssi_per_marker(self):
        st = GL["Stats"]()
        P_ = GL["parse_tlm"]
        st.add(P_(tlm_line(0, gs_rssi="-40")), 0.00, "0m")
        st.add(P_(tlm_line(1, gs_rssi="-44")), 0.25, "0m")
        st.add(P_(tlm_line(4, gs_rssi="-80")), 2.25, "100m")              # 2 lost, 2.0 s gap
        st.add(P_(tlm_line(5, gs_rssi="")), 2.50, "100m")                  # no RSSI
        st.add(P_(tlm_line(0, boot="9")), 3.00, "100m")                    # flight reboot: no false loss
        self.assertEqual((st.total.frames, st.total.lost, st.reboots), (5, 2, 1))
        self.assertAlmostEqual(st.total.longest_gap_s, 2.0)
        m100 = st.markers["100m"]
        self.assertEqual((m100.frames, m100.lost, m100.rssi), (3, 2, [-80, -50]))   # reboot frame has -50
        self.assertEqual(st.markers["0m"].rssi, [-40, -44])
        text = st.summary()
        self.assertIn("100m", text)
        self.assertIn("40.00%", text)                                      # 2 lost of 5 expected at 100m


class ImuCalDriver(unittest.TestCase):
    def test_parse_cal_accepts_good_and_rejects_bad(self):
        cal, why = parse_cal(GOOD_CAL)
        self.assertIsNone(why)
        for change in ({"accel_z_offset_g": 0.5}, {"accel_z_scale": 1.3}, {"gyro_bias_dps": [0, 0, 25]},
                       {"version": 2}, {"gyro_bias_dps": [0, 0]}, {"who_am_i": "x"}):
            bad = dict(GOOD_CAL, **change)
            self.assertIsNone(parse_cal(bad)[0], change)

    def test_calibration_applied_only_to_the_same_chip(self):
        cal, _ = parse_cal(GOOD_CAL)
        # raw: az = 1.14 g (18678 counts), gyro x = -2.0 dps (-262 counts)
        regs = mpu_regs(who=0x70, accel=(0, 0, 18678), gyro=(-262, 0, 0))
        m = MpuImu(FakeI2C({0x68: regs}), 0x68, cal)
        self.assertTrue(m.begin())
        r = m.read(0)
        self.assertAlmostEqual(r.az_g, (18678 / 16384.0 - 0.15) / 0.99, places=4)
        self.assertAlmostEqual(r.gx_dps, -262 / 131.0 + 2.0, places=4)
        self.assertIn("applied", m.cal_note)
        m2 = MpuImu(FakeI2C({0x68: mpu_regs(who=0x71, accel=(0, 0, 18678))}), 0x68, cal)
        m2.begin()
        self.assertAlmostEqual(m2.read(0).az_g, 18678 / 16384.0, places=4)   # different chip: not applied
        self.assertIn("IGNORED", m2.cal_note)

    def test_no_calibration_means_raw_values(self):
        m = MpuImu(FakeI2C({0x68: mpu_regs(who=0x70, accel=(0, 0, 18678))}), 0x68)
        m.begin()
        self.assertAlmostEqual(m.read(0).az_g, 18678 / 16384.0, places=4)
        self.assertEqual(m.cal_note, "none")


def res(z, gyro=(-2.0, -0.4, -0.5), sd=(0.004, 0.004, 0.004, 0.1, 0.1, 0.1), who=0x70):
    return {"who": who, "n": 300, "mean": [0.03, -0.1, z] + list(gyro), "sd": list(sd), "note": "none"}


class ImuCalTool(unittest.TestCase):
    def test_compute_from_flip_measurements(self):
        obj = IC["compute_cal"](res(1.14), res(-0.84), "2026-12-02 10:00")
        self.assertAlmostEqual(obj["accel_z_offset_g"], 0.15)
        self.assertAlmostEqual(obj["accel_z_scale"], 0.99)
        self.assertEqual(obj["gyro_bias_dps"], [-2.0, -0.4, -0.5])
        ns = {}
        exec(IC["cal_file_text"](obj), ns)                       # the board file imports cleanly
        self.assertIsNotNone(parse_cal(ns["CAL"])[0])

    def test_refuses_movement_wrong_position_and_out_of_limits(self):
        CE = IC["CalError"]
        with self.assertRaises(CE):
            IC["check_position"](res(1.0, sd=(0.004, 0.004, 0.004, 3.0, 0.1, 0.1)), True)   # moved
        with self.assertRaises(CE):
            IC["check_position"](res(-1.0), True)                                         # not up
        with self.assertRaises(CE):
            IC["check_position"](res(1.0), False)                                         # not down
        IC["check_position"](res(1.0), True)
        with self.assertRaises(CE):
            IC["compute_cal"](res(1.6), res(-0.4), "d")                                   # offset 0.6 g
        with self.assertRaises(CE):
            IC["compute_cal"](res(1.0), res(-1.0, who=0x71), "d")                         # two chips

    def test_parse_result_and_board_code(self):
        r = IC["parse_result"]("noise\nCAL_RESULT 112 300 0.1,0.2,1.1,-2,0,0 0.01,0.01,0.01,0.1,0.1,0.1 applied (x)\n")
        self.assertEqual((r["who"], r["n"], r["mean"][2], r["note"]), (112, 300, 1.1, "applied (x)"))
        with self.assertRaises(IC["CalError"]):
            IC["parse_result"]("CAL_ERROR no IMU on the I2C bus (scan [64])")
        for apply in (0, 1):
            compile(IC["BOARD_CODE"] % {"apply": apply, "n": 300}, "board", "exec")   # valid Python


if __name__ == "__main__":
    unittest.main()
