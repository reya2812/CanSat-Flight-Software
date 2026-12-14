#!/usr/bin/env python3
"""ground_station.py - live ground-station dashboard (laptop, browser UI).

Reads the GROUND board's USB output (one "TLM,..." line per frame from
ground_node.py), shows everything live in a browser page, and logs exactly like
ground_logger.py (same CSV, markers and summary). No internet, nothing to install.

    python3 esp32/tools/ground_station.py --port /dev/cu.usbserial-XXXX
    python3 esp32/tools/ground_station.py --demo            # simulated data, no boards

Then open http://localhost:8080 (it opens automatically). Event buttons in the
page set the marker for every following row. Ctrl-C in the terminal stops it
and writes the summary.
"""
import argparse
import collections
import datetime
import json
import math
import os
import random
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ground_logger as GLG  # noqa: E402  (also puts esp32/lib on sys.path)
import cs_proto as P  # noqa: E402

UI_FILE = os.path.join(HERE, "ground_ui.html")
HISTORY_S = 120
FLAG_NAMES = ((P.F_FSW_RUNNING, "FSW running"), (P.F_FSW_REFUSED, "FSW refused"),
              (P.F_BARO_DUP_SUSPECT, "baro count low"), (P.F_IMU_SATURATED, "IMU saturated"),
              (P.F_ALT_REF_AUTO, "alt ref = power-on"), (P.F_POWER_GATED, "power gated"),
              (P.F_LINK_RECOVERING, "link recovering"))
NUM = {"seq", "boot_id", "uptime_ms", "state", "link", "valid", "flags", "fault", "st_b1", "st_b2", "st_imu",
       "st_pow", "st_sd", "p1_pa", "t1_c", "p2_pa", "t2_c", "alt_m", "ax_g", "ay_g", "az_g", "gx_dps", "gy_dps",
       "gz_dps", "imu_t_c", "bus_v", "current_ma", "acked_seq", "tx_fail", "ack_miss", "ack_rssi", "gs_uptime_ms",
       "gs_rssi"}


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _st(v):
    v = _f(v)
    return GLG._stname(int(v)) if v is not None else "--"


class Station:
    """All live state; fed one parsed TLM row at a time (thread-safe)."""

    def __init__(self, source):
        self.lock = threading.Lock()
        self.source = source
        self.t0 = time.time()
        self.stats = GLG.Stats()
        self.row = None
        self.marker = ""
        self.events = []                               # (elapsed_s, label)
        self.hist = collections.deque()                # (elapsed_s, alt, amag, current, rssi, volts)
        self.csv = None
        self.csv_path = None

    def open_log(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.csv_path = os.path.join(out_dir, "ground_%s.csv" % stamp)
        self.csv = open(self.csv_path, "w")
        self.csv.write(",".join(GLG.PC_COLS + GLG.FIELDS) + "\n")

    def set_marker(self, label):
        label = "".join(c for c in str(label) if c.isprintable() and c != ",")[:40].strip()
        with self.lock:
            self.marker = label
            self.events.append((round(time.time() - self.t0, 1), label or "(cleared)"))
        return label

    def add(self, row, now=None):
        now = time.time() if now is None else now
        with self.lock:
            self.stats.add(row, now, self.marker)
            self.row = row
            el = now - self.t0
            ax, ay, az = (_f(row.get(k)) for k in ("ax_g", "ay_g", "az_g"))
            amag = math.sqrt(ax * ax + ay * ay + az * az) if None not in (ax, ay, az) else None
            self.hist.append((round(el, 2), _f(row.get("alt_m")), amag, _f(row.get("current_ma")),
                              _f(row.get("gs_rssi")), _f(row.get("bus_v"))))
            while self.hist and el - self.hist[0][0] > HISTORY_S:
                self.hist.popleft()
            if self.csv:
                self.csv.write(",".join([datetime.datetime.now().isoformat(timespec="milliseconds"), "%.3f" % el,
                                         self.marker] + [row.get(k, "") for k in GLG.FIELDS]) + "\n")

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            st = self.stats
            since = (now - st.last_t) if st.last_t else None
            verdict, items = GLG.go_nogo(self.row, since)
            r = self.row or {}
            v = {k: _f(r.get(k)) for k in NUM}
            tot = st.total
            exp = tot.frames + tot.lost
            flags = int(v["flags"]) if v["flags"] is not None else 0
            if since is None:
                link = "NO DATA"
            elif since > 3.0:
                link = "LOST"
            elif since > GLG.MAX_GAP_S:
                link = "STALE"
            else:
                link = "OK"
            power_mw = v["bus_v"] * v["current_ma"] if v["bus_v"] is not None and v["current_ma"] is not None else None
            amag = None
            if None not in (v["ax_g"], v["ay_g"], v["az_g"]):
                amag = math.sqrt(v["ax_g"] ** 2 + v["ay_g"] ** 2 + v["az_g"] ** 2)
            return {
                "source": self.source, "elapsed_s": round(now - self.t0, 1), "verdict": verdict,
                "checks": [{"item": i, "result": res, "detail": d} for i, res, d in items],
                "link": {"status": link, "since_s": None if since is None else round(since, 2),
                         "frames": tot.frames, "lost": tot.lost,
                         "loss_pct": round(100.0 * tot.lost / exp, 2) if exp else 0.0,
                         "max_gap_s": round(tot.longest_gap_s, 2), "rssi": v["gs_rssi"], "ack_rssi": v["ack_rssi"],
                         "tx_fail": v["tx_fail"], "ack_miss": v["ack_miss"], "reboots": st.reboots,
                         "flight_link": P.LINK_NAMES[int(v["link"])] if v["link"] is not None
                         and 0 <= int(v["link"]) < len(P.LINK_NAMES) else "--"},
                "flight": {"state": P.state_name(int(v["state"])) if v["state"] is not None else "--",
                           "uptime_s": None if v["uptime_ms"] is None else round(v["uptime_ms"] / 1000.0, 1),
                           "seq": v["seq"], "boot_id": None if v["boot_id"] is None else "%04X" % int(v["boot_id"]),
                           "flags": [n for bit, n in FLAG_NAMES if flags & bit], "fault": v["fault"]},
                "baro": {"status": _st(r.get("st_b1")), "pressure_hpa": None if v["p1_pa"] is None
                         else round(v["p1_pa"] / 100.0, 2), "temp_c": v["t1_c"], "alt_m": v["alt_m"]},
                "imu": {"status": _st(r.get("st_imu")), "accel_g": [v["ax_g"], v["ay_g"], v["az_g"]],
                        "accel_mag_g": None if amag is None else round(amag, 3),
                        "gyro_dps": [v["gx_dps"], v["gy_dps"], v["gz_dps"]], "temp_c": v["imu_t_c"]},
                "power": {"status": _st(r.get("st_pow")), "volts": v["bus_v"], "current_ma": v["current_ma"],
                          "power_mw": None if power_mw is None else round(power_mw, 1)},
                "sd": {"status": _st(r.get("st_sd"))},
                "marker": self.marker, "events": self.events[-30:],
                "history": list(self.hist), "log": self.csv_path,
            }

    def summary(self):
        with self.lock:
            verdict, items = GLG.go_nogo(self.row, (time.time() - self.stats.last_t) if self.stats.last_t else None)
            ev = "\n".join("  %7.1f s  %s" % e for e in self.events) or "  (none)"
            return ("Ground station log %s (%s, %.0f s)\n\n%s\n\nevents:\n%s\n\nlast GO/NO-GO: %s\n%s\n" % (
                os.path.basename(self.csv_path or "-"), self.source, time.time() - self.t0, self.stats.summary(), ev,
                verdict, "\n".join("  %-6s %-4s %s" % it for it in items)))

    def close(self):
        if self.csv:
            self.csv.close()
            self.csv = None


# ---------------------------------------------------------------- sources
def serial_reader(station, port, stop, retry_s=1.0):
    """Reads TLM lines from the ground board. If the USB serial link drops (e.g. another
    USB device is plugged/unplugged), it reopens the SAME port and carries on instead of
    freezing; the page shows LOST meanwhile. Only the given port is ever opened."""
    import serial  # pyserial (installed with mpremote)
    dropouts = 0
    was_up = True
    while not stop.is_set():
        s = serial.Serial()
        s.port, s.baudrate, s.timeout = port, 115200, 0.2
        s.dtr = False      # never toggle reset/boot: the board keeps running
        s.rts = False
        try:
            s.open()
            was_up = True
            if dropouts:
                print("ground board serial reconnected (%s), dropout #%d" % (port, dropouts), flush=True)
            buf = b""
            while not stop.is_set():
                buf += s.read(4096)
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    row = GLG.parse_tlm(raw.decode("utf-8", "replace"))
                    if row is not None:
                        station.add(row)
        except (serial.SerialException, OSError) as e:
            if was_up:              # report each dropout once, not every retry
                dropouts += 1
                print("ground board serial lost (%s): %s - retrying every %.0f s" % (port, e, retry_s), flush=True)
            was_up = False
            stop.wait(retry_s)
        finally:
            try:
                s.close()
            except Exception:
                pass


def demo_row(i, boot=0x2A7C):
    """Simulated frame (clearly fake) for trying the UI without boards."""
    t = i * 0.25
    alt = max(0.0, 100.0 - 3.0 * max(0.0, t - 20)) if t > 20 else min(100.0, t * 5)
    vals = {k: "" for k in GLG.FIELDS}
    vals.update(seq=str(i), boot_id=str(boot), uptime_ms=str(int(t * 1000)), state="0", link="1", valid="511",
                flags=str(P.F_ALT_REF_AUTO), fault="0", st_b1="2", st_b2="0", st_imu="2", st_pow="2", st_sd="2",
                p1_pa="%.1f" % (98700 - alt * 12), t1_c="%.2f" % (26 + random.uniform(-.05, .05)),
                alt_m="%.2f" % alt, ax_g="%.3f" % random.uniform(-.05, .05), ay_g="%.3f" % random.uniform(-.05, .05),
                az_g="%.3f" % (1.0 + random.uniform(-.03, .03)), gx_dps="%.1f" % random.uniform(-1, 1),
                gy_dps="%.1f" % random.uniform(-1, 1), gz_dps="%.1f" % random.uniform(-1, 1), imu_t_c="28.5",
                bus_v="%.3f" % (5.53 + random.uniform(-.01, .01)),
                current_ma="%.1f" % (129 + random.uniform(-6, 6)), acked_seq=str(max(0, i - 1)), tx_fail="0",
                ack_miss="0", ack_rssi=str(random.randint(-50, -42)), gs_uptime_ms=str(int(t * 1000)),
                gs_rssi=str(random.randint(-50, -40)))
    return vals


def demo_reader(station, stop):
    i = 0
    while not stop.is_set():
        if random.random() > 0.01:              # ~1% simulated loss
            station.add(demo_row(i))
        i += 1
        time.sleep(0.25)


# ---------------------------------------------------------------- web
def make_handler(station):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/index"):
                with open(UI_FILE, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif self.path.startswith("/api/state"):
                self._send(200, json.dumps(station.snapshot()).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path.startswith("/api/marker"):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    label = json.loads(self.rfile.read(min(n, 1000)) or b"{}").get("label", "")
                except ValueError:
                    return self._send(400, b"bad json", "text/plain")
                label = station.set_marker(label)
                self._send(200, json.dumps({"marker": label}).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")
    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description="Live ground-station dashboard (see module docstring).")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--port", help="GROUND board serial port")
    g.add_argument("--demo", action="store_true", help="simulated data, no boards (NOT a real log)")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--out-dir", default=os.path.join(GLG.REPO, "logs"))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)

    station = Station("DEMO (simulated)" if a.demo else a.port)
    if not a.demo:
        station.open_log(a.out_dir)
    stop = threading.Event()
    reader = threading.Thread(target=demo_reader if a.demo else serial_reader,
                              args=(station, stop) if a.demo else (station, a.port, stop), daemon=True)
    reader.start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.http_port), make_handler(station))
    url = "http://localhost:%d" % a.http_port
    print("ground station: %s -> %s" % (station.source, url))
    if station.csv_path:
        print("logging to %s" % station.csv_path)
    print("Ctrl-C here to stop and write the summary")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    stop.set()
    srv.server_close()
    station.close()
    if station.csv_path:
        text = station.summary()
        path = station.csv_path.replace(".csv", "_summary.txt")
        with open(path, "w") as f:
            f.write(text)
        print("\n" + text + "\nsaved: %s\n       %s" % (station.csv_path, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
