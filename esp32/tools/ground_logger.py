#!/usr/bin/env python3
"""ground_logger.py - save the ground station's telemetry to a CSV file (laptop).

The GROUND board runs ground_node.py (its main.py) and prints one "TLM,..."
line per received frame on USB. This tool listens to that port WITHOUT
resetting the board, writes every frame to a CSV file, shows live link
statistics, and writes a summary when you stop it.

    python3 esp32/tools/ground_logger.py --port /dev/cu.usbserial-XXXX
    python3 esp32/tools/ground_logger.py --port /dev/cu.usbserial-XXXX --minutes 30      # long bench run

Range test: type a label and press Enter at any time (for example 50m). Every
following row gets that label in the "marker" column, and the summary gives
loss, signal strength and longest gap per label. Ctrl-C stops and writes the
summary.

Output (folder logs/ at the repository root, created if missing):
    logs/ground_<date>_<time>.csv          one row per frame
    logs/ground_<date>_<time>_summary.txt  overall + per-marker table

Columns: pc_time (ISO), pc_elapsed_s, marker, then the ground station's TLM
fields (cs_display.CSV_HEADER): flight data in physical units, plus gs_rssi
(dBm, as heard by the ground) and gs_uptime_ms.
"""
import argparse
import datetime
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "esp32", "lib"))
from cs_csv import CSV_HEADER  # noqa: E402
import cs_proto as P  # noqa: E402

FIELDS = CSV_HEADER.split(",")[1:]          # without the "TLM" tag
PC_COLS = ["pc_time", "pc_elapsed_s", "marker"]
QUIET_HINT_S = 5.0


def parse_tlm(line):
    """'TLM,...' -> dict of the TLM fields (strings), or None if not a TLM line."""
    line = line.strip()
    if not line.startswith("TLM,"):
        return None
    parts = line.split(",")[1:]
    if len(parts) != len(FIELDS) or parts[0] == "seq":      # wrong shape, or the header line
        return None
    return dict(zip(FIELDS, parts))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


MAX_GAP_S = 1.0     # [PDR] slide 17/20: allowable link gap <= 1.0 s


def _stname(v):
    return P.ST_NAMES[v] if 0 <= v < len(P.ST_NAMES) else str(v)


def go_nogo(row, since_s):
    """Live GO / NO-GO from the latest frame. Returns (verdict, [(item, result, detail)]).
    result: OK, NO (makes NO-GO), SKIP (deliberately off). No invented thresholds:
    sensor checks use the flight board's own status codes; link uses the PDR gap."""
    if row is None:
        return "NO-GO", [("link", "NO", "no telemetry received")]
    items = [("link", "OK" if since_s is not None and since_s <= MAX_GAP_S else "NO",
              "last frame %.1f s ago" % since_s if since_s is not None else "-")]

    def st(col):
        try:
            return int(row[col])
        except (KeyError, ValueError):
            return P.ST_NOT_PRESENT
    for name, col in (("imu", "st_imu"), ("baro", "st_b1")):
        v = st(col)
        items.append((name, "OK" if v == P.ST_OK else "NO", _stname(v)))
    v = st("st_pow")
    if v == P.ST_OK and row.get("bus_v"):
        items.append(("power", "OK", _power(row)))
    else:
        items.append(("power", "NO", _stname(v)))
    v = st("st_sd")
    items.append(("sd", "OK" if v == P.ST_OK else "SKIP" if v == P.ST_DISABLED else "NO", _stname(v)))
    verdict = "GO" if all(r != "NO" for _, r, _ in items) else "NO-GO"
    return verdict, items


def _power(row):
    try:
        v = "%.2f V" % float(row["bus_v"])
    except (KeyError, TypeError, ValueError):
        v = "-- V"
    try:
        a = "%.1f mA" % float(row["current_ma"])
    except (KeyError, TypeError, ValueError):
        a = "-- mA"
    try:
        w = "%.0f mW" % (float(row["bus_v"]) * float(row["current_ma"]))
    except (KeyError, TypeError, ValueError):
        w = "-- mW"
    return v + " " + a + " " + w


def go_line(verdict, items):
    parts = []
    for i, r, d in items:
        parts.append("%s %s%s" % (i, r if r != "OK" else "ok", (" " + d) if i == "power" and r == "OK" else ""))
    return "%-5s | %s" % (verdict, " | ".join(parts))


class Bucket:
    def __init__(self, name):
        self.name = name
        self.frames = 0
        self.lost = 0
        self.rssi = []
        self.longest_gap_s = 0.0
        self.t_first = None
        self.t_last = None

    def row(self):
        expected = self.frames + self.lost
        loss = 100.0 * self.lost / expected if expected else 0.0
        dur = (self.t_last - self.t_first) if self.t_first is not None else 0.0
        if self.rssi:
            r = "%6.1f %5d %5d" % (sum(self.rssi) / len(self.rssi), min(self.rssi), max(self.rssi))
        else:
            r = "%6s %5s %5s" % ("-", "-", "-")
        return "%-12s %8.1f %7d %6d %6.2f%% %s %9.2f" % (self.name[:12], dur, self.frames, self.lost, loss, r,
                                                       self.longest_gap_s)


SUMMARY_HEAD = "%-12s %8s %7s %6s %7s %6s %5s %5s %9s" % ("marker", "dur_s", "frames", "lost", "loss", "rssi",
                                                          "min", "max", "max_gap_s")


class Stats:
    """Loss from sequence gaps (per flight boot), ground RSSI, and the longest
    time between received frames, overall and per marker."""

    def __init__(self):
        self.total = Bucket("ALL")
        self.markers = {}
        self.order = []
        self.boot = None
        self.last_seq = None
        self.last_t = None
        self.reboots = 0

    def bucket(self, marker):
        if marker not in self.markers:
            self.markers[marker] = Bucket(marker)
            self.order.append(marker)
        return self.markers[marker]

    def add(self, row, t, marker):
        seq = int(row["seq"])
        boot = row["boot_id"]
        gap_lost = 0
        if boot != self.boot:
            if self.boot is not None:
                self.reboots += 1
            self.boot, self.last_seq = boot, None
        if self.last_seq is not None and seq > self.last_seq:
            gap_lost = seq - self.last_seq - 1
        if self.last_seq is None or seq > self.last_seq:
            self.last_seq = seq
        rssi = _num(row.get("gs_rssi"))
        for b in (self.total, self.bucket(marker)):
            b.frames += 1
            b.lost += gap_lost
            if rssi is not None:
                b.rssi.append(int(rssi))
            if b.t_first is None:
                b.t_first = t
            if b.t_last is not None:
                b.longest_gap_s = max(b.longest_gap_s, t - b.t_last)
            b.t_last = t
        self.last_t = t

    def summary(self):
        lines = [SUMMARY_HEAD, self.total.row()]
        if len(self.order) > 1 or (self.order and self.order[0] != ""):
            lines.append("-" * len(SUMMARY_HEAD))
            lines += [self.markers[m].row() for m in self.order]
        if self.reboots:
            lines.append("flight board reboots seen: %d" % self.reboots)
        lines.append("loss = gaps in the flight sequence numbers; rssi = dBm as heard by the ground; "
                     "max_gap_s = longest time between two received frames")
        return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Save ground-station telemetry to CSV (see module docstring).")
    ap.add_argument("--port", required=True, help="GROUND board serial port")
    ap.add_argument("--minutes", type=float, help="stop automatically after this many minutes")
    ap.add_argument("--out-dir", default=os.path.join(REPO, "logs"))
    ap.add_argument("--marker", default="", help="initial marker label (e.g. 0m)")
    a = ap.parse_args(argv)
    import serial  # pyserial (installed with mpremote)

    os.makedirs(a.out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(a.out_dir, "ground_%s.csv" % stamp)
    sum_path = os.path.join(a.out_dir, "ground_%s_summary.txt" % stamp)

    s = serial.Serial()
    s.port, s.baudrate, s.timeout = a.port, 115200, 0.2
    s.dtr = False      # do not toggle the reset / boot lines: the board keeps running
    s.rts = False
    s.open()

    marker = [a.marker]

    def read_markers():
        for text in sys.stdin:
            marker[0] = text.strip()
            print(">> marker: %r" % marker[0])
    threading.Thread(target=read_markers, daemon=True).start()

    st = Stats()
    last_row = [None]
    t0 = time.time()
    last_print = t0
    buf = b""
    print("logging %s -> %s" % (a.port, csv_path))
    print("type a marker (e.g. 25m) + Enter at any time; Ctrl-C to stop")
    with open(csv_path, "w") as f:
        f.write(",".join(PC_COLS + FIELDS) + "\n")
        try:
            while a.minutes is None or time.time() - t0 < a.minutes * 60:
                buf += s.read(4096)
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    row = parse_tlm(raw.decode("utf-8", "replace"))
                    if row is None:
                        continue
                    now = time.time()
                    st.add(row, now, marker[0])
                    last_row[0] = row
                    f.write(",".join([datetime.datetime.now().isoformat(timespec="milliseconds"),
                                      "%.3f" % (now - t0), marker[0]] + [row[k] for k in FIELDS]) + "\n")
                now = time.time()
                if now - last_print >= 1.0:
                    last_print = now
                    f.flush()
                    tot = st.total
                    exp = tot.frames + tot.lost
                    since = (now - st.last_t) if st.last_t else None
                    rssi = st.total.rssi[-1] if st.total.rssi else None
                    print("t=%5.0fs  [%s]  frames %d  lost %d (%.1f%%)  rssi %s dBm  max gap %.2fs%s"
                          % (now - t0, marker[0] or "-", tot.frames, tot.lost, 100.0 * tot.lost / exp if exp else 0,
                             rssi if rssi is not None else "--", tot.longest_gap_s,
                             "" if since is None or since < QUIET_HINT_S else
                             "   !! nothing for %.0fs" % since))
                    verdict, items = go_nogo(last_row[0], since)
                    print("         " + go_line(verdict, items))
                    if st.last_t is None and now - t0 > QUIET_HINT_S:
                        print("   no TLM lines yet: is ground_node running on this board with CSV_OUTPUT = True? "
                              "Press the board's EN button to restart it.")
        except KeyboardInterrupt:
            pass
    s.close()
    verdict, items = go_nogo(last_row[0], (time.time() - st.last_t) if st.last_t else None)
    text = "Ground log %s (%s, %.0f s)\n\n%s\n\nlast GO/NO-GO: %s\n%s\n" % (
        os.path.basename(csv_path), a.port, time.time() - t0, st.summary(), verdict,
        "\n".join("  %-6s %-4s %s" % it for it in items))
    with open(sum_path, "w") as f:
        f.write(text)
    print("\n" + text)
    print("saved: %s\n       %s" % (csv_path, sum_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
