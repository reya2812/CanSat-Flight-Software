#!/usr/bin/env python3
"""imu_calibrate.py - two-position IMU calibration for the FLIGHT board (laptop).

    python3 esp32/tools/imu_calibrate.py --port /dev/cu.usbserial-XXXX

Steps (the tool prompts for each):
  1. board flat, IMU chip side UP, perfectly still   -> about 3 s of samples
  2. board flipped UPSIDE DOWN, still                 -> about 3 s of samples
It then computes, from those measurements only:
  * accelerometer z offset = (z_up + z_down) / 2, z scale = (z_up - z_down) / 2
  * gyro bias (x, y, z) = average reading at rest
checks them against sanity limits, writes imu_cal.py to the board, re-measures
both positions WITH the calibration (before/after table), and restarts the
board so the flight program picks it up. A report is saved in logs/.

Not corrected: x/y accelerometer offset and scale (needs a 6-position test).
To remove the calibration:  python3 -m mpremote connect <PORT> rm :imu_cal.py

The board must already have the current esp32 software (deploy.py --role flight).
It refuses to run on any board except FLIGHT (MAC check). No register writes
beyond what the IMU driver always does (clearing the sleep bit).
"""
import argparse
import datetime
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "esp32", "lib"))
sys.path.insert(0, os.path.join(REPO, "esp32", "config"))
import cs_mpu  # noqa: E402

SAMPLES = 300           # x 10 ms = about 3 s per position
MAX_GYRO_SD = 1.0       # dps: more than this = the board moved  [BENCH DEFAULT]
MAX_ACCEL_SD = 0.03     # g
MIN_ABS_Z = 0.7         # g: the position must clearly be up / down

BOARD_CODE = r'''
import time
from machine import I2C, Pin
import flight_config as FC
from cs_mpu import MpuImu, ADDRESSES, parse_cal
cal = None
if %(apply)d:
    import imu_cal
    cal, _ = parse_cal(imu_cal.CAL)
i2c = I2C(FC.I2C_ID, scl=Pin(FC.I2C_SCL), sda=Pin(FC.I2C_SDA), freq=FC.I2C_FREQ_HZ)
found = i2c.scan()
a = [x for x in ADDRESSES if x in found]
if not a:
    print("CAL_ERROR no IMU on the I2C bus (scan %%s)" %% found)
else:
    m = MpuImu(i2c, a[0], cal)
    if not m.begin():
        print("CAL_ERROR " + m.error)
    else:
        time.sleep_ms(200)
        s = [0.0] * 6
        q = [0.0] * 6
        n = 0
        for i in range(%(n)d):
            r = m.read(0)
            if r.valid:
                v = (r.ax_g, r.ay_g, r.az_g, r.gx_dps, r.gy_dps, r.gz_dps)
                for k in range(6):
                    s[k] += v[k]
                    q[k] += v[k] * v[k]
                n += 1
            time.sleep_ms(10)
        if n < %(n)d // 2:
            print("CAL_ERROR only %%d valid samples" %% n)
        else:
            mean = [x / n for x in s]
            sd = [max(0.0, q[k] / n - mean[k] ** 2) ** 0.5 for k in range(6)]
            print("CAL_RESULT %%d %%d %%s %%s %%s" %% (m.who, n, ",".join("%%.5f" %% x for x in mean),
                  ",".join("%%.5f" %% x for x in sd), m.cal_note))
'''


class CalError(Exception):
    pass


def parse_result(text):
    """Board output -> dict(who, n, mean[6], sd[6], note). Raises CalError."""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("CAL_ERROR"):
            raise CalError(line[len("CAL_ERROR"):].strip())
        if line.startswith("CAL_RESULT "):
            parts = line.split(" ", 5)
            return {"who": int(parts[1]), "n": int(parts[2]),
                    "mean": [float(x) for x in parts[3].split(",")],
                    "sd": [float(x) for x in parts[4].split(",")],
                    "note": parts[5] if len(parts) > 5 else ""}
    raise CalError("no result from the board:\n" + text[-600:])


def check_position(res, up):
    """Raises CalError if the board moved or is not in the requested position."""
    ax_sd, ay_sd, az_sd, gx_sd, gy_sd, gz_sd = res["sd"]
    if max(gx_sd, gy_sd, gz_sd) > MAX_GYRO_SD or max(ax_sd, ay_sd, az_sd) > MAX_ACCEL_SD:
        raise CalError("the board moved during sampling (gyro sd up to %.2f dps, accel sd up to %.3f g); "
                       "hold it still and repeat" % (max(gx_sd, gy_sd, gz_sd), max(ax_sd, ay_sd, az_sd)))
    z = res["mean"][2]
    if up and z < MIN_ABS_Z:
        raise CalError("z reads %.2f g: expected about +1 g with the chip side UP" % z)
    if not up and z > -MIN_ABS_Z:
        raise CalError("z reads %.2f g: expected about -1 g with the board UPSIDE DOWN" % z)


def compute_cal(up, down, date):
    if up["who"] != down["who"]:
        raise CalError("different IMU chips in the two positions")
    z_up, z_down = up["mean"][2], down["mean"][2]
    bias = [(up["mean"][3 + k] + down["mean"][3 + k]) / 2 for k in range(3)]
    obj = {"version": 1, "date": date, "who_am_i": up["who"],
           "accel_z_offset_g": round((z_up + z_down) / 2, 5),
           "accel_z_scale": round((z_up - z_down) / 2, 5),
           "gyro_bias_dps": [round(b, 4) for b in bias],
           "z_up_g": round(z_up, 5), "z_down_g": round(z_down, 5), "samples": min(up["n"], down["n"])}
    cal, why = cs_mpu.parse_cal(obj)
    if cal is None:
        raise CalError("calibration outside sanity limits, NOT saved: " + why)
    return obj


def cal_file_text(obj):
    return ("# imu_cal.py - IMU calibration MEASURED by esp32/tools/imu_calibrate.py on %s.\n"
            "# Applied by flight_node.py only if the chip's WHO_AM_I matches. Delete this file to disable.\n"
            "CAL = %r\n" % (obj["date"], obj))


def report(before_up, before_down, after_up, after_down, obj):
    def row(name, r):
        m = r["mean"]
        return "%-22s %7.3f %7.3f %7.3f   %6.2f %6.2f %6.2f" % (name, m[0], m[1], m[2], m[3], m[4], m[5])
    lines = ["IMU calibration %s (WHO_AM_I 0x%02X, %d samples per position)" % (obj["date"], obj["who_am_i"],
                                                                                 obj["samples"]),
             "",
             "accel z offset %+.4f g, z scale %.4f, gyro bias %+.3f %+.3f %+.3f dps" % (
                 obj["accel_z_offset_g"], obj["accel_z_scale"], *obj["gyro_bias_dps"]),
             "",
             "%-22s %7s %7s %7s   %6s %6s %6s" % ("", "ax g", "ay g", "az g", "gx", "gy", "gz dps"),
             row("BEFORE  chip up", before_up), row("BEFORE  upside down", before_down)]
    if after_up is not None:
        lines += [row("AFTER   chip up", after_up), row("AFTER   upside down", after_down)]
    lines += ["", "Ideal: az = +1.000 (up) / -1.000 (down); gyro = 0. "
              "x/y accelerometer not corrected (needs a 6-position test)."]
    return "\n".join(lines)


def run_board(port, code, timeout=60):
    p = subprocess.run([sys.executable, "-m", "mpremote", "connect", port, "exec", code],
                       capture_output=True, text=True, timeout=timeout)
    return p.stdout + p.stderr


def measure(port, apply_cal, prompt):
    input(prompt + "  Press Enter when ready... ")
    print("   sampling for about %d s, keep it still ..." % (SAMPLES // 100))
    return parse_result(run_board(port, BOARD_CODE % {"apply": 1 if apply_cal else 0, "n": SAMPLES}))


def check_flight_board(port):
    import radio_config
    code = ("import network,binascii;w=network.WLAN(network.STA_IF);w.active(True);"
            "print('MAC', binascii.hexlify(w.config('mac'),':').decode())\n"
            "import cs_mpu\nprint('HASCAL', hasattr(cs_mpu, 'parse_cal'))")
    out = run_board(port, code)
    mac = [ln.split()[1] for ln in out.splitlines() if ln.startswith("MAC ")]
    if not mac or mac[0] != radio_config.FLIGHT_MAC.lower():
        raise CalError("not the FLIGHT board (%s, expected %s)" % (mac[0] if mac else out.strip()[-200:],
                                                                    radio_config.FLIGHT_MAC))
    if "HASCAL True" not in out:
        raise CalError("the board's software is too old for calibration: run "
                       "python3 esp32/tools/deploy.py --role flight --port %s --autorun first" % port)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Two-position IMU calibration (see module docstring).")
    ap.add_argument("--port", required=True)
    a = ap.parse_args(argv)
    date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        check_flight_board(a.port)
        print("FLIGHT board confirmed. Calibration in two positions.\n")
        up = measure(a.port, False, "1/2  Lay the board FLAT, IMU chip side UP, on a level table. Don't touch it.")
        check_position(up, True)
        down = measure(a.port, False, "2/2  Turn the board UPSIDE DOWN, flat and still.")
        check_position(down, False)
        obj = compute_cal(up, down, date)
        print("\n" + report(up, down, None, None, obj) + "\n")
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(cal_file_text(obj))
            tmp = f.name
        r = subprocess.run([sys.executable, "-m", "mpremote", "connect", a.port, "cp", tmp, ":imu_cal.py"],
                           capture_output=True, text=True)
        os.unlink(tmp)
        if r.returncode != 0:
            raise CalError("could not copy imu_cal.py to the board: " + r.stderr.strip())
        print("saved imu_cal.py on the board. Now the AFTER check:\n")
        a_down = measure(a.port, True, "A/2  Leave it UPSIDE DOWN.")
        a_up = measure(a.port, True, "B/2  Turn it back, chip side UP.")
        text = report(up, down, a_up, a_down, obj)
    except CalError as e:
        print("\nCALIBRATION STOPPED: %s" % e)
        return 1
    finally:
        subprocess.run([sys.executable, "-m", "mpremote", "connect", a.port, "reset"], capture_output=True)
    os.makedirs(os.path.join(REPO, "logs"), exist_ok=True)
    path = os.path.join(REPO, "logs", "imu_cal_%s.txt" % date.replace(" ", "_").replace(":", ""))
    with open(path, "w") as f:
        f.write(text + "\n")
    print("\n" + text + "\n\nreport saved: %s\nthe board restarted; flight_node prints "
          "'IMU calibration: applied ...' at start-up." % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
