# Laptop tests for esp32/tools/ground_station.py (dashboard state + web API),
# using its simulated demo frames. No board, no serial port.
import json
import os
import runpy
import threading
import unittest
import urllib.request

import fakes

GS = runpy.run_path(os.path.join(fakes.ESP32, "tools", "ground_station.py"), run_name="ground_station")


class Dashboard(unittest.TestCase):
    def station(self, n=20, skip=()):
        st = GS["Station"]("test")
        for i in range(n):
            if i not in skip:
                st.add(GS["demo_row"](i), now=st.t0 + i * 0.25)
        return st

    def test_snapshot_values_and_go(self):
        st = self.station()
        s = st.snapshot(now=st.t0 + 19 * 0.25 + 0.1)
        self.assertEqual(s["verdict"], "GO")
        self.assertEqual(s["link"]["status"], "OK")
        self.assertEqual(s["imu"]["status"], "OK")
        self.assertAlmostEqual(s["power"]["power_mw"], s["power"]["volts"] * s["power"]["current_ma"], places=0)
        self.assertEqual(len(s["history"]), 20)
        json.dumps(s)                                         # JSON-serialisable

    def test_loss_gap_and_stale_link(self):
        st = self.station(skip=(5, 6, 7, 8, 9, 10))
        s = st.snapshot(now=st.t0 + 19 * 0.25 + 0.1)
        self.assertEqual(s["link"]["lost"], 6)
        self.assertAlmostEqual(s["link"]["max_gap_s"], 1.75)
        self.assertEqual(st.snapshot(now=st.t0 + 19 * 0.25 + 2.0)["link"]["status"], "STALE")
        self.assertEqual(st.snapshot(now=st.t0 + 19 * 0.25 + 4.0)["link"]["status"], "LOST")
        self.assertEqual(GS["Station"]("x").snapshot()["link"]["status"], "NO DATA")

    def test_marker_sanitised_and_logged(self):
        st = GS["Station"]("t")
        self.assertEqual(st.set_marker("rel,ease\n" + "x" * 80), "release" + "x" * 33)
        st.set_marker("")
        self.assertEqual([e[1] for e in st.events], ["release" + "x" * 33, "(cleared)"])

    def test_http_api(self):
        st = self.station(5)
        srv = GS["ThreadingHTTPServer"](("127.0.0.1", 0), GS["make_handler"](st))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            self.assertIn(b"CanSat Ground Station", urllib.request.urlopen(base + "/").read())
            req = urllib.request.Request(base + "/api/marker", data=b'{"label": "chute"}', method="POST")
            self.assertEqual(json.load(urllib.request.urlopen(req))["marker"], "chute")
            s = json.load(urllib.request.urlopen(base + "/api/state"))
            self.assertEqual(s["marker"], "chute")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
