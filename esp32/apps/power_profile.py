# power_profile.py - bench tool: how much current each part of the flight board
# draws, measured with the INA219 (FLIGHT board).
#
# The INA219 only sees the TOTAL current through its shunt. This program
# switches parts on one at a time and measures the average current in each
# phase; the difference between phases is what that part adds:
#
#   A  baseline: radio off, IMU asleep, BMP280 asleep (ESP32 CPU + regulators,
#      LEDs, INA219, and anything else on the measured rail, e.g. the SD module)
#   B  + IMU awake (accelerometer + gyro running)
#   C  + BMP280 measuring continuously
#   D  + radio on (ESP-NOW active, listening)
#   E  + ESP-NOW sending 4 frames per second (as in flight)
#
# Only parts DOWNSTREAM of the INA219 (between VIN- and GND) are measured. If
# the INA219 is in series with the ESP32's own supply, the board must run from
# that supply with USB UNPLUGGED (USB would power it around the INA219). For
# that case install it as main.py; it saves the result to power_profile.txt
# and, on later boots, only prints the saved result (so plugging USB back in
# cannot overwrite it):
#
#     python3 -m mpremote connect <PORT> cp esp32/apps/power_profile.py :main.py
#     (unplug USB, power from the battery for 40 s, plug USB back in)
#     python3 -m mpremote connect <PORT> cat :power_profile.txt
#     python3 esp32/tools/deploy.py --role flight --port <PORT> --autorun     # restore the flight program
#
# If the INA219 measures something USB does not feed (e.g. only the sensors'
# supply), just run it:  python3 -m mpremote connect <PORT> run esp32/apps/power_profile.py
# To measure again, delete the saved result first:  mpremote ... rm :power_profile.txt
#
# Chip writes (all restored or harmless): IMU PWR_MGMT_1 sleep bit set/cleared;
# BMP280 ctrl_meas normal mode 0x27 then sleep 0x00. INA219: read only.
# Register values [ASSUMPTION], recalled from the datasheets.
import time

RESULT_FILE = "power_profile.txt"
PHASE_S = 5
SAMPLE_MS = 2
SEND_PERIOD_MS = 250
INA = 0x40
SHUNT_OHMS = 0.1
IMU_ADDRS = (0x68, 0x69)
BARO_ADDRS = (0x76, 0x77)
PHASES = (("A", "baseline (radio off, IMU + BMP280 asleep)"),
          ("B", "+ IMU awake"),
          ("C", "+ BMP280 measuring"),
          ("D", "+ radio on, listening"),
          ("E", "+ ESP-NOW sending 4/s"))
PARTS = (("ESP32 + rest of measured rail", None, "A"),
         ("IMU (MPU-6500)", "A", "B"),
         ("BMP280 (measuring)", "B", "C"),
         ("radio on, idle", "C", "D"),
         ("ESP-NOW sending 4/s", "D", "E"),
         ("TOTAL as in flight", None, "E"))


def table(res):
    """res: {phase: (avg_mA, peak_mA, bus_V, n)} -> report lines."""
    out = ["%-6s %-42s %9s %9s %7s" % ("phase", "", "avg mA", "peak mA", "bus V")]
    for k, name in PHASES:
        if k in res:
            a, p, v, n = res[k]
            out.append("%-6s %-42s %9.1f %9.1f %7.2f" % (k, name, a, p, v))
    out.append("")
    out.append("%-34s %10s" % ("part", "adds mA"))
    for name, lo, hi in PARTS:
        if hi in res and (lo is None or lo in res):
            val = res[hi][0] - (res[lo][0] if lo else 0.0)
            out.append("%-34s %10.1f" % (name, val))
    out.append("")
    out.append("Differences under about 0.5 mA are within noise (INA219 step 0.1 mA, "
               "radio current is bursty).")
    return out


def main():
    try:
        with open(RESULT_FILE) as f:
            print("== power profile: saved result (delete %s to measure again) ==" % RESULT_FILE)
            print(f.read())
        return
    except OSError:
        pass
    import machine
    import network
    import espnow
    import flight_config as FC
    import radio_config as RC

    i2c = machine.I2C(FC.I2C_ID, scl=machine.Pin(FC.I2C_SCL), sda=machine.Pin(FC.I2C_SDA), freq=FC.I2C_FREQ_HZ)
    found = i2c.scan()
    if INA not in found:
        print("REFUSED: no INA219 at 0x40 (scan %s)" % [hex(a) for a in found])
        return
    imu = [a for a in IMU_ADDRS if a in found]
    baro = [a for a in BARO_ADDRS if a in found]
    imu = imu[0] if imu else None
    baro = baro[0] if baro else None

    def ina():
        b = i2c.readfrom_mem(INA, 0x01, 2)
        raw = (b[0] << 8) | b[1]
        if raw & 0x8000:
            raw -= 0x10000
        bus = i2c.readfrom_mem(INA, 0x02, 2)
        return raw * 0.01 / SHUNT_OHMS, (((bus[0] << 8) | bus[1]) >> 3) * 0.004

    def imu_sleep(on):
        if imu is None:
            return
        v = i2c.readfrom_mem(imu, 0x6B, 1)[0]
        i2c.writeto_mem(imu, 0x6B, bytes([(v | 0x40) if on else (v & ~0x40 & 0xFF)]))

    def baro_mode(normal):
        if baro is not None:
            i2c.writeto_mem(baro, 0xF4, bytes([0x27 if normal else 0x00]))

    sta = network.WLAN(network.STA_IF)
    e = None
    peer = bytes(int(x, 16) for x in RC.GROUND_MAC.split(":"))

    def measure(key, sending=False):
        print("phase %s: %s ..." % (key, dict(PHASES)[key]))
        time.sleep_ms(500)                          # let it settle
        total = peak = vsum = 0.0
        n = 0
        t0 = time.ticks_ms()
        next_send = t0
        while time.ticks_diff(time.ticks_ms(), t0) < PHASE_S * 1000:
            if sending and time.ticks_diff(time.ticks_ms(), next_send) >= 0:
                next_send = time.ticks_add(next_send, SEND_PERIOD_MS)
                try:
                    e.send(peer, b"PWR-PROFILE" + bytes(67), False)   # 78 bytes, like a telemetry frame
                except OSError:
                    pass
            ma, v = ina()
            total += ma
            vsum += v
            peak = max(peak, ma)
            n += 1
            time.sleep_ms(SAMPLE_MS)
        return (total / n, peak, vsum / n, n)

    res = {}
    try:
        sta.active(False)
        imu_sleep(True)
        baro_mode(False)
        res["A"] = measure("A")
        imu_sleep(False)
        res["B"] = measure("B")
        baro_mode(True)
        res["C"] = measure("C")
        sta.active(True)
        try:
            sta.disconnect()
        except Exception:
            pass
        sta.config(channel=RC.ESPNOW_CHANNEL)
        e = espnow.ESPNow()
        e.active(True)
        try:
            e.add_peer(peer)
        except OSError:
            pass
        res["D"] = measure("D")
        res["E"] = measure("E", sending=True)
    finally:
        baro_mode(False)
        imu_sleep(False)
        if e is not None:
            e.active(False)
        sta.active(False)
    lines = ["IMU %s, BMP280 %s, INA219 0x40, %d s per phase" % (
        "0x%02X" % imu if imu else "not found", "0x%02X" % baro if baro else "not found", PHASE_S), ""] + table(res)
    text = "\n".join(lines)
    with open(RESULT_FILE, "w") as f:
        f.write(text + "\n")
    print("\n" + text)
    print("\nsaved to %s on the board" % RESULT_FILE)


if __name__ == "__main__":
    main()
