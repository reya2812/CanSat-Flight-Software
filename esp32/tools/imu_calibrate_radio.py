#!/usr/bin/env python3
"""imu_calibrate_radio.py - two-position IMU calibration over TELEMETRY (laptop).

For when the flight board cannot be on USB with the IMU attached. The flight
board runs on battery (its normal flight_node), the GROUND board is on this
laptop's USB, and the IMU readings come in over ESP-NOW.

Step 1 - measure (flight board on battery, IMU attached, ground board on USB):
    python3 esp32/tools/imu_calibrate_radio.py --port <GROUND_PORT>
  prompts: board flat chip side UP -> Enter -> 15 s still;
           board UPSIDE DOWN       -> Enter -> 15 s still.
  Same maths and sanity limits as imu_calibrate.py. Saves the calibration file
  and a report in logs/. Writes NOTHING to any board.

Step 2 - upload (flight board on USB, IMU may be removed):
    python3 esp32/tools/imu_calibrate_radio.py --upload logs/imu_cal_radio_<stamp>.py --flight-port <FLIGHT_PORT>
  Checks it is the FLIGHT board (MAC), refuses if an imu_cal.py is already
  there (the measurement would then have been taken WITH an old calibration:
  remove it, reboot on battery and measure again), copies it, verifies it.

Step 3 - check (optional, back on battery):
    python3 esp32/tools/imu_calibrate_radio.py --port <GROUND_PORT> --check
  One position, prints the averages (calibrated values once imu_cal.py is on).

Limits: telemetry resolution is 0.001 g and 0.1 dps; 10 Hz gives about 150
frames per position. The IMU's WHO_AM_I is not in telemetry: --who (default
0x70, the MPU-6500 read on this GY-91, 2026-12-03) is written into the file,
and the flight board applies the file only if the chip's WHO_AM_I matches.
"""
import argparse
import datetime
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(REPO, "esp32", "lib"), os.path.join(REPO, "esp32", "config")):
    if p not in sys.path:
        sys.path.insert(0, p)
import cs_proto as P  # noqa: E402
import imu_calibrate as IC  # noqa: E402
from ground_logger import parse_tlm  # noqa: E402

SECONDS = 15
MIN_FRAMES = 30
DEFAULT_WHO = 0x70
KEYS = ("ax_g", "ay_g", "az_g", "gx_dps", "gy_dps", "gz_dps")


def stats(rows, who):
    """TLM rows -> the result dict imu_calibrate uses (who, n, mean, sd, note, boot). Raises CalError."""
    vals, boots = [], set()
    for r in rows:
        if r.get("st_imu") != str(P.ST_OK):
            continue
        try:
            v = [float(r[k]) for k in KEYS]
        except (KeyError, ValueError):
            continue
        vals.append(v)
        boots.add(r.get("boot_id"))
    if len(vals) < MIN_FRAMES:
        raise IC.CalError("only %d frames with IMU data (need %d): is the flight board on, the IMU "
                          "attached (imu ok), and the link up?" % (len(vals), MIN_FRAMES))
    if len(boots) > 1:
        raise IC.CalError("the flight board restarted during sampling; repeat")
    n = len(vals)
    mean = [sum(v[k] for v in vals) / n for k in range(6)]
    sd = [max(0.0, sum(v[k] ** 2 for v in vals) / n - mean[k] ** 2) ** 0.5 for k in range(6)]
    return {"who": who, "n": n, "mean": mean, "sd": sd, "note": "telemetry", "boot": boots.pop()}


def open_port(port):
    import serial
    s = serial.Serial()
    s.port, s.baudrate, s.timeout = port, 115200, 0.2
    s.dtr = False      # never reset the ground board
    s.rts = False
    s.open()
    return s


def collect(s, seconds):
    s.reset_input_buffer()
    rows, buf, end = [], b"", time.time() + seconds
    while time.time() < end:
        buf += s.read(4096)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            r = parse_tlm(line.decode("utf-8", "replace"))
            if r:
                rows.append(r)
        left = int(end - time.time())
        print("\r   %2d s left, %d frames" % (max(left, 0), len(rows)), end="", flush=True)
    print()
    return rows


def measure(s, prompt, who, seconds, countdown=None):
    if countdown:
        print(prompt + "  Starting in %d s ..." % countdown, flush=True)
        time.sleep(countdown)
    else:
        input(prompt + "  Press Enter when ready... ")
    print("   sampling %d s over the radio, keep it still ..." % seconds)
    return stats(collect(s, seconds), who)


def do_measure(a):
    date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    s = open_port(a.port)
    try:
        up = measure(s, "1/2  Flight board FLAT, IMU chip side UP, on a level table. Don't touch it.",
                     a.who, a.seconds, a.countdown)
        IC.check_position(up, True)
        down = measure(s, "2/2  Turn it UPSIDE DOWN, flat and still.", a.who, a.seconds, a.countdown)
        IC.check_position(down, False)
        if up["boot"] != down["boot"]:
            raise IC.CalError("the flight board restarted between the two positions; repeat")
        obj = IC.compute_cal(up, down, date)
        obj["source"] = "telemetry"
    finally:
        s.close()
    text = IC.report(up, down, None, None, obj)
    os.makedirs(os.path.join(REPO, "logs"), exist_ok=True)
    stamp = date.replace(" ", "_").replace(":", "")
    cal_path = os.path.join(REPO, "logs", "imu_cal_radio_%s.py" % stamp)
    with open(cal_path, "w") as f:
        f.write(IC.cal_file_text(obj))
    with open(os.path.join(REPO, "logs", "imu_cal_radio_%s.txt" % stamp), "w") as f:
        f.write(text + "\n")
    rel = os.path.relpath(cal_path, os.getcwd())
    print("\n" + text + "\n\nsaved: %s (nothing written to any board yet)\n\nNext: switch the flight board "
          "off, plug it into USB (IMU may be removed), then:\n  python3 esp32/tools/imu_calibrate_radio.py "
          "--upload %s --flight-port <FLIGHT_PORT>" % (rel, rel))
    return 0


def do_check(a):
    s = open_port(a.port)
    try:
        r = measure(s, "Put the flight board in any still position.", a.who, a.seconds, a.countdown)
    finally:
        s.close()
    m, d = r["mean"], r["sd"]
    print("%d frames  accel %.3f %.3f %.3f g (|a| %.3f)  gyro %.2f %.2f %.2f dps  (sd gyro %.2f, accel %.3f)" % (
        r["n"], m[0], m[1], m[2], (m[0] ** 2 + m[1] ** 2 + m[2] ** 2) ** 0.5, m[3], m[4], m[5],
        max(d[3:]), max(d[:3])))
    print("Ideal at rest: |a| = 1.000 g (az = +1.000 chip up / -1.000 upside down), gyro = 0.")
    return 0


def do_upload(a):
    with open(a.upload) as f:
        text = f.read()
    ns = {}
    exec(compile(text, a.upload, "exec"), ns)      # our own generated file: a single CAL = {...}
    cal, why = IC.cs_mpu.parse_cal(ns.get("CAL"))
    if cal is None:
        raise IC.CalError("file is not a valid calibration: " + why)
    IC.check_flight_board(a.flight_port)
    out = IC.run_board(a.flight_port, "import os\nprint('HAS', 'imu_cal.py' in os.listdir())")
    if "HAS False" not in out:
        raise IC.CalError("an imu_cal.py is already on the flight board (or the check failed: %s). The "
                          "measurement may include it. Remove it (python3 -m mpremote connect %s rm "
                          ":imu_cal.py), boot on battery, and measure again." % (out.strip()[-120:], a.flight_port))
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(text)
        tmp = f.name
    try:
        r = subprocess.run([sys.executable, "-m", "mpremote", "connect", a.flight_port, "cp", tmp, ":imu_cal.py"],
                           capture_output=True, text=True)
    finally:
        os.unlink(tmp)
    if r.returncode != 0:
        raise IC.CalError("copy failed: " + r.stderr.strip())
    out = IC.run_board(a.flight_port, "import imu_cal\nfrom cs_mpu import parse_cal\n"
                                      "print('VALID', parse_cal(imu_cal.CAL)[0] is not None)")
    if "VALID True" not in out:
        raise IC.CalError("copied, but the board does not accept it: " + out.strip()[-200:])
    print("imu_cal.py is on the flight board and valid. On the next battery boot the pre-flight check shows "
          "'IMU calibration PASS'. Optional check:\n  python3 esp32/tools/imu_calibrate_radio.py --port "
          "<GROUND_PORT> --check")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="IMU calibration over telemetry (see module docstring).")
    ap.add_argument("--port", help="GROUND board serial port (measure / --check)")
    ap.add_argument("--check", action="store_true", help="one-position check only")
    ap.add_argument("--upload", help="calibration file from logs/ to put on the flight board")
    ap.add_argument("--flight-port", help="FLIGHT board serial port (with --upload)")
    ap.add_argument("--who", type=lambda x: int(x, 0), default=DEFAULT_WHO, help="IMU WHO_AM_I (default 0x70)")
    ap.add_argument("--seconds", type=int, default=SECONDS)
    ap.add_argument("--countdown", type=int, help="wait this many seconds instead of Enter before each position")
    a = ap.parse_args(argv)
    try:
        if a.upload:
            if not a.flight_port:
                ap.error("--upload needs --flight-port")
            return do_upload(a)
        if not a.port:
            ap.error("--port <GROUND_PORT> is required")
        return do_check(a) if a.check else do_measure(a)
    except IC.CalError as e:
        print("\nCALIBRATION STOPPED: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
