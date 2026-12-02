# cs_preflight.py - flight-board pre-flight self-check (GO / NO-GO).
#
# Runs once at power-on, after sensor discovery and a first few samples.
# Reports what is actually present and working; it invents no thresholds:
#   PASS  working       WARN  works, but something is not as intended
#   FAIL  missing/broken (makes the result NO-GO)
#   SKIP  deliberately not checked (e.g. SD logging gated off)
# The ground station shows its own live GO/NO-GO from telemetry
# (esp32/tools/ground_logger.py), so the result is visible without USB.
import cs_proto as P

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
_BROKEN = (P.ST_NOT_PRESENT, P.ST_INIT_FAILED, P.ST_UNKNOWN_CHIP)


def _sensor(ch, what):
    if ch.driver is None or ch.status in _BROKEN:
        return (what, FAIL, "%s (%s)" % (P.ST_NAMES[ch.status], ch.error or "no device answered"))
    if ch.status != P.ST_OK:
        return (what, WARN, "%s %s" % (P.ST_NAMES[ch.status], ch.error))
    return (what, PASS, ch.name())


def preflight(suite, channel, sd_logger, cal_note):
    """Returns (go, items); items = [(item, result, detail)]."""
    items = [("radio", PASS, "identity checked, ESP-NOW channel %s" % channel),
             _sensor(suite.imu, "IMU"),
             _sensor(suite.baro1, "barometer (GY-91)")]
    p = suite.power
    if p.driver is None or p.status in _BROKEN:
        items.append(("INA219 power", FAIL, P.ST_NAMES[p.status]))
    else:
        r = p.last
        if r is not None and getattr(r, "bus_valid", False):
            items.append(("INA219 power", PASS, "%.2f V, %.1f mA" % (r.bus_v, r.current_ma)
                          if getattr(r, "current_valid", False) else "%.2f V" % r.bus_v))
        elif p.status == P.ST_DISABLED:
            items.append(("INA219 power", WARN, "readings gated off in flight_config"))
        else:
            items.append(("INA219 power", WARN, "%s %s" % (P.ST_NAMES[p.status], p.error)))
    if sd_logger is None or sd_logger.status == P.ST_DISABLED:
        items.append(("SD logging", SKIP, sd_logger.error if sd_logger is not None else "not set up"))
    elif sd_logger.status == P.ST_OK:
        items.append(("SD logging", PASS, sd_logger.path))
    else:
        items.append(("SD logging", FAIL, sd_logger.error))
    items.append(("IMU calibration", PASS if cal_note.startswith("applied") else WARN, cal_note))
    go = not any(r == FAIL for _, r, _ in items)
    return go, items


def report_lines(go, items):
    out = ["PRE-FLIGHT CHECK: %s" % ("GO" if go else "NO-GO")]
    out += ["  %-18s %-4s  %s" % (i, r, d) for i, r, d in items]
    return out
