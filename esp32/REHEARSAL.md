# Flight-day rehearsal

A full run of everything the CanSat electronics do on flight day **except the
flight decisions** (release detection → parachute → landing, which need team
thresholds, OD-057/080) and **the parachute servo** (no servo code, OD-050).
Panels are spring-loaded and need no software.

| Board | Program | Does |
|---|---|---|
| FLIGHT (`70:4b:ca:02:ce:30`), on battery | `flight_node.py` (its `main.py`, starts at power-on) | Pre-flight GO/NO-GO check, then 10 Hz telemetry with IMU, barometer, INA219; every frame also saved to SD (only once SD logging is unlocked) |
| GROUND (`4c:c3:82:ec:c9:d8`), on the laptop | `ground_node.py` (its `main.py`) | Receives, checks, acknowledges |
| Ground laptop | `esp32/tools/ground_station.py` (browser dashboard) or `ground_logger.py` (text) | Live GO/NO-GO, all values, charts, CSV log, event markers, summary |

## 0. Once, before the first rehearsal (USB)

```
python3 esp32/tools/deploy.py --role flight --port <FLIGHT_PORT> --autorun
python3 esp32/tools/deploy.py --role ground --port <GROUND_PORT> --autorun
python3 esp32/tools/imu_calibrate.py --port <FLIGHT_PORT>          # optional, recommended
```

## 1. Ground station

1. Ground board on the laptop USB. Find its port: `ls /dev/cu.usbserial*`
2. Start the dashboard (opens http://localhost:8080 in the browser; logs the same CSV):
   ```
   python3 esp32/tools/ground_station.py --port <GROUND_PORT>
   ```
   Event buttons in the page set the markers. Text-only alternative:
   `python3 esp32/tools/ground_logger.py --port <GROUND_PORT> --marker preflight`
   To try the dashboard without boards: `python3 esp32/tools/ground_station.py --demo` (nothing logged).

## 2. Flight board

Power it from the battery (USB unplugged). Within about 3 s the logger shows frames and, every second, a line like:
```
t=   12s  [preflight]  frames 44  lost 0 (0.0%)  rssi -45 dBm  max gap 0.27s
         GO    | link ok | imu ok | baro ok | power ok | sd SKIP
```

**GO** = frames arriving with no gap over 1.0 s (PDR link criterion), IMU, barometer
and INA219 all OK, and SD logging OK or deliberately off (SKIP).
**NO-GO** names what failed, for example `imu NO` = GY-91 not answering: restart the flight
board (sensors are only discovered at power-on) and check the GY-91 wiring.

## 3. Mark the events

Type in the logger window and press Enter at each event. Every row from then on
carries that label; the summary has loss, RSSI and longest gap per label:

`mounted` → `ascent` → `release` → `chute` → `descent` → `landed` → `recovered`

## 4. Stop and collect

- Ctrl-C in the logger. It saves `logs/ground_<date>_<time>.csv` and `_summary.txt`
  (overall, per event, and the last GO/NO-GO).
- **SD log** (once unlocked): one file per power-on, `F<boot>00.CSV`, same columns as
  the ground CSV, starting with the pre-flight report. Frames lost on the radio
  are still on the card.

## SD logging is locked until you check the module

It needs `SD_SUPPLY_CONFIRMED = True` in `esp32/config/flight_config.py`. The
module gets 5 V from VIN, which is correct **only** if the module has:
- a **3.3 V regulator** (small 3-legged chip, usually marked `AMS1117-3.3` or `662K`), **and**
- a **level-shifter chip** (14-pin, usually `74LVC125` or `74HC125`).

Both present: tell software, and SD logging gets unlocked. Either missing: the
module needs 3.3 V, not 5 V. Change the wiring first.

## What this does not test

- Flight state machine decisions (state stays `NO_FSW(bring-up)`): needs approved pins, thresholds and timers.
- Parachute servo: no servo code exists.
- Range: do that with markers per distance (see `esp32/tools/ground_logger.py`).
