# Laptop tests for the flight-day rehearsal pieces: SD logging (cs_sd.SdLogger),
# the pre-flight check (cs_preflight), the flight node writing every sent frame
# to SD, and the ground GO/NO-GO (tools/ground_logger.go_nogo). Fakes only.
import io
import os
import runpy
import types
import unittest

import fakes
from fakes import FakeI2C, flight_cfg, full_bus, mpu_regs, bmp280_regs, ina_regs
import cs_proto as P
from cs_csv import CSV_HEADER, csv_line
from cs_preflight import FAIL, PASS, SKIP, WARN, preflight
from cs_sd import SdLogger
from cs_sensors import SensorSuite

GL = runpy.run_path(os.path.join(fakes.ESP32, "tools", "ground_logger.py"), run_name="ground_logger")


def diff(a, b):
    return a - b


class FakeFile(io.StringIO):
    def __init__(self, store, path, fail_after=None):
        super().__init__()
        self.store, self.path, self.fail_after, self.writes = store, path, fail_after, 0

    def write(self, s):
        self.writes += 1
        if self.fail_after is not None and self.writes > self.fail_after:
            raise OSError(5)
        return super().write(s)

    def flush(self):
        self.store[self.path] = self.getvalue()

    def close(self):
        self.flush()


def sd_env(existing=(), mount_error=None, fail_after=None):
    store, calls = {}, []
    m = types.SimpleNamespace(Pin=lambda n: n,
                              SDCard=lambda **kw: calls.append(("sdcard", kw)) or "card")
    def mount(card, mp):
        if mount_error:
            raise mount_error
        calls.append(("mount", mp))
    os_mod = types.SimpleNamespace(mount=mount, listdir=lambda mp: list(existing))
    opened = []
    def open_fn(path, mode):
        f = FakeFile(store, path, fail_after)
        opened.append((path, mode))
        return f
    return m, os_mod, open_fn, store, calls, opened


class SdLogging(unittest.TestCase):
    def test_gate_off_touches_nothing(self):
        m, o, op, store, calls, opened = sd_env()
        lg = SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=False), 0xBEEF, CSV_HEADER, 0, diff, open_fn=op)
        self.assertEqual((lg.status, calls, opened), (P.ST_DISABLED, [], []))
        self.assertFalse(lg.log("x", 10))

    def test_new_file_per_boot_header_lines_and_4mhz(self):
        m, o, op, store, calls, opened = sd_env(existing=["FBEEF00.CSV"])
        lg = SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=True), 0xBEEF, CSV_HEADER, 0, diff, flush_ms=1000,
                      open_fn=op)
        self.assertEqual(lg.status, P.ST_OK)
        self.assertEqual(lg.path, "/sd/FBEEF01.CSV")            # never overwrites an existing log
        self.assertEqual(calls[0][1]["freq"], 4000000)
        self.assertEqual((opened[0][1]), "w")
        lg.note("PRE-FLIGHT CHECK: GO", 0)
        lg.log("TLM,1", 500)
        lg.log("TLM,2", 1200)                                    # >= 1 s since last flush
        lg.close()
        self.assertEqual(store["/sd/FBEEF01.CSV"].splitlines(), [CSV_HEADER, "# PRE-FLIGHT CHECK: GO", "TLM,1", "TLM,2"])

    def test_mount_or_write_failure_never_raises(self):
        m, o, op, *_ = sd_env(mount_error=OSError(19))
        lg = SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=True), 1, CSV_HEADER, 0, diff, open_fn=op)
        self.assertEqual(lg.status, P.ST_NOT_PRESENT)
        self.assertIn("mount failed", lg.error)
        m, o, op, *_ = sd_env(fail_after=2)
        lg = SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=True), 1, CSV_HEADER, 0, diff, open_fn=op)
        self.assertTrue(lg.log("a", 1))
        self.assertFalse(lg.log("b", 2))
        self.assertEqual(lg.status, P.ST_READ_ERROR)
        self.assertFalse(lg.log("c", 3))                         # stays off


class Preflight(unittest.TestCase):
    def suite(self, devices, **cfg):
        s = SensorSuite(flight_cfg(**cfg)).discover(FakeI2C(devices), 0)
        s.sample(0, 0)
        s.sample(50, 50)
        return s

    def gated_sd(self):
        m, o, op, *_ = sd_env()
        return SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=False), 1, CSV_HEADER, 0, diff, open_fn=op)

    def test_all_present_is_go_with_sd_skipped(self):
        s = self.suite({0x68: mpu_regs(), 0x76: bmp280_regs(), 0x40: ina_regs()},
                       INA219_BUS_CONNECTED=True, INA219_SHUNT_CONNECTED=True, EXPECTED_BAROMETERS=1)
        go, items = preflight(s, 1, self.gated_sd(), "applied (measured 2026-12-03)")
        r = {i: res for i, res, _ in items}
        self.assertTrue(go)
        self.assertEqual((r["IMU"], r["barometer (GY-91)"], r["INA219 power"], r["SD logging"], r["IMU calibration"]),
                         (PASS, PASS, PASS, SKIP, PASS))

    def test_missing_gy91_is_no_go(self):
        s = self.suite({0x40: ina_regs()}, INA219_BUS_CONNECTED=True, INA219_SHUNT_CONNECTED=True)
        go, items = preflight(s, 1, self.gated_sd(), "none (no imu_cal.py on the board)")
        r = {i: res for i, res, _ in items}
        self.assertFalse(go)
        self.assertEqual((r["IMU"], r["barometer (GY-91)"], r["IMU calibration"]), (FAIL, FAIL, WARN))


class FlightNodeLogsToSd(unittest.TestCase):
    def test_every_sent_frame_is_logged_with_its_seq(self):
        from test_integration import Bench
        b = Bench()
        m, o, op, store, *_ = sd_env()
        lg = SdLogger(m, o, flight_cfg(SD_SUPPLY_CONFIRMED=True), 0x1234, CSV_HEADER, 0, diff, open_fn=op)
        b.node.sd_logger, b.node.csv_fn = lg, csv_line
        b.run(1000)
        lg.close()
        rows = [r for r in store[lg.path].splitlines()[1:]]
        self.assertGreaterEqual(len(rows), 3)
        self.assertEqual([int(r.split(",")[1]) for r in rows], list(range(len(rows))))   # seq 0,1,2...
        self.assertEqual(b.node.sd_status, P.ST_OK)


class GroundGoNoGo(unittest.TestCase):
    def row(self, **over):
        r = {"st_imu": "2", "st_b1": "2", "st_pow": "2", "st_sd": "7", "bus_v": "5.53", "current_ma": "133.9"}
        r.update(over)
        return r

    def test_go_when_all_ok_and_sd_skipped(self):
        verdict, items = GL["go_nogo"](self.row(), 0.3)
        self.assertEqual(verdict, "GO")
        line = GL["go_line"](verdict, items)
        self.assertIn("sd SKIP", line)
        self.assertIn("power ok 5.53 V 133.9 mA 740 mW", line)

    def test_no_go_cases(self):
        self.assertEqual(GL["go_nogo"](None, None)[0], "NO-GO")
        self.assertEqual(GL["go_nogo"](self.row(), 1.5)[0], "NO-GO")              # gap > 1.0 s (PDR)
        self.assertEqual(GL["go_nogo"](self.row(st_imu="0"), 0.2)[0], "NO-GO")
        self.assertEqual(GL["go_nogo"](self.row(st_pow="7", bus_v=""), 0.2)[0], "NO-GO")
        self.assertEqual(GL["go_nogo"](self.row(st_sd="3"), 0.2)[0], "NO-GO")      # SD enabled but failing


if __name__ == "__main__":
    unittest.main()
