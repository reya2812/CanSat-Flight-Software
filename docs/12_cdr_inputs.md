# 12 — CDR inputs from the software repository

**Prepared 2026-12-02, final update 2026-12-04, for whoever is building the CDR deck.**
It answers the CDR question list section by section.

How to read it:
- **Answered** items come from this repository, the PDR (`references/CanSat_PDR.pdf`,
  28 Oct 2026) or bench runs logged in this project. Each gives its source.
- **[TEAM]** marks items the software repository cannot answer (mechanical,
  mass, budget, people, drone tests). Nothing there has been guessed.
- Test counts were re-run on 2026-12-04.

---

## Slides 1–3: Title, outline, team

| Item | Answer |
|---|---|
| Team | **Team 1, Can'tSit** (PDR title slide) |
| PDR date | 28 October 2026 |
| Course code, instructor, CDR date | [TEAM] |
| PDR presenters | Aditya Jaitly (team organisation, acronyms, mass budget, compliance, budget, conclusions); Gautam Ganesh (systems overview, requirements, CONOPS, flight software); Haridas Mahato (structure, solar panels, parachute); Mukund Arun (sensors, telemetry, power); Shikhraj Singh (mission summary, integration and test, risks); Krish Chhugani (drone mounting, layout, electrical / power budget) |
| Members who did not present at the PDR | The **software lead** (flight software, ESP32 bring-up and telemetry code). [TEAM: add name] |
| Owners named in the open-decision log | Mukund (electronics, power, GPIO, sensors); Haridas and Shikhraj (mechanisms: panel release, parachute, drone release); Gautam (flight thresholds, state machine); Krish (power architecture) |
| CDR presenter per section; flight-day roles (operator, ground station, recovery, observer); logo | [TEAM] |

---

## Slide 4: Changes since the PDR (software and electronics)

| # | Change | PDR said | Now | Reason | Record |
|---|---|---|---|---|---|
| 1 | Flight-software language | ESP-IDF (C/C++) in VS Code (slide 19) | **MicroPython v1.29.0** on both ESP32s. The C++ code is kept as a reference implementation | Team decision: faster iteration on the bench | D-017 (2026-11-18). Approver names [TBD] |
| 2 | Radio | ESP-NOW | **ESP-NOW, unchanged.** HC-12 modules were considered in between and dropped | Back to the PDR choice. No extra hardware | D-020 (2026-11-24) |
| 3 | Telemetry format | CSV text with mixed units (atm, %, µA, slide 17) | **Fixed 78-byte binary frame, SI-style units**, CRC-16, per-field validity bits, ground acknowledgements | Smaller, checkable, no unit ambiguity | OD-079 (provisionally approved for bench testing) |
| 4 | IMU | GY-91 with MPU-9250 | GY-91 board, but its chip reports **WHO_AM_I 0x70 = MPU-6500**: accelerometer and gyro only, **no magnetometer** | Measured on the bench 2026-11-24/25 | OD-076 |
| 5 | Pressure / temperature | GY-91 pressure sensor plus a **BME280** (humidity) | GY-91's on-board **BMP280** (chip ID 0x58). It has **no humidity**. The separate BMP280 module was removed | Bench identification. H% from the PDR example packet is no longer available | OD-019, OD-082 |
| 6 | Battery / power | iPowerUS IP9V-800, 9 V (slides 14, 18) | Baseline is **2 × 18650 1S cells, TP4056 + DW01 chargers, MT3608 boost converters** | Component baseline in `docs/03` | OD-053 / OD-063: topology still open |
| 7 | Onboard storage | "Onboard flash memory backup logging" | **Micro-SD module over SPI** (CS on GPIO5, VCC from VIN 5 V). Card read/write verified on the bench | User wiring | D-023 (2026-11-24) |
| 8 | Board roles | — | The two ESP32 DevKit boards swapped roles on 2026-11-28 (FLIGHT = MAC `70:4b:ca:02:ce:30`) | The user reassigned the boards | `radio_config.py`, `hardware/pinout.md` |
| 9 | Actuators | SG90 servo deploys the parachute actively (slide 6); servos listed in the baseline | **No servos.** Solar panels are released by a **nichrome burn wire**, switched by a MOSFET from **GPIO25** and powered from a separate battery. The **parachute comes out passively** | Team design change, stated by the software lead 2026-12-04 | D-027 (approvers [TBD]) |
| 10 | Power monitoring | INA219 planned | **INA219 wired and reading** on the flight board's 5 V rail; first measured power data (slides 16–17) | Bench 2026-12-03 | D-024 |

**PDR evaluator feedback and responses:** [TEAM]. No written feedback is stored in the repository.

---

## Slide 5: Acronyms (software and telemetry ones to add)

ACK (acknowledgement), CRC (cyclic redundancy check), ESP-NOW (Espressif's connectionless peer-to-peer Wi-Fi protocol), FSW (flight software), GCS (ground control station), I²C / SPI (sensor and SD buses), IMU (inertial measurement unit), MAC (hardware address of each ESP32), RSSI (received signal strength, dBm), SD (Secure Digital card), OD-xxx (open-decision ID), D-xxx (decision ID).

---

## Slides 6–7: Requirements and configuration

PDR targets (slide 6) and their current software status:

| ID | PDR requirement / derived value | Status from software evidence |
|---|---|---|
| SR-1 | 2P PocketQube, 50 × 50 × 100 mm | [TEAM] (CAD, as-built) |
| SR-2 | Panels fold flat, deploy once airborne; time and angle by test | Panels held by a line that a **nichrome burn wire** cuts (2026-12-04). Driver: MOSFET on **GPIO25**, wire on a **separate battery**. **No burn-wire code yet**: burn current and time, trigger, retry and arming are not decided. Trials [TEAM] |
| SR-3 | Live telemetry, ≥ 2 sensors, ≥ 4 Hz | **Demonstrated on the bench**: pressure, temperature, altitude, IMU (accel and gyro), voltage and current received live at the ground, 4 Hz (**raised to 10 Hz on 2026-12-05**, D-029; not yet tested at 10 Hz). Longest logged run (2026-12-03, on battery): 715 frames, 1 lost, longest gap 0.61 s. **2026-12-05 drop test (lifted to ~42 m and dropped): 196 frames, 0 lost, live through the lift, the fall and the impact** (§ Telemetry). Not yet shown at 100 m |
| SR-4 | Parachute deployed actively by a servo, ~3 m/s, open ≤ ~2 s | **Changed: the parachute now deploys passively** (no servo, 2026-12-04). No software action is needed to open it; the software records descent. Opening time and descent rate by drop test [TEAM] |
| SR-5 | Operates release (100 m AGL) to recovery, ~30 s | State machine covers it in simulation only. Descent time: the PDR gives both ~20 s and 28.8 s (OD-031) |
| SR-6 | Fits drone release; 300–500 g | [TEAM] |
| Bonus feature | | [TEAM] |

CAD screenshots and as-built photos: [TEAM].

---

## Slide 8: CONOPS and timeline: telemetry state flags

State codes sent in every telemetry frame (`state` byte), as implemented in
`micropython/cansat/core/types.py` and `esp32/lib/cs_proto.py`:

| Code | State name in code | Trigger in the software design | Expected time / altitude |
|---|---|---|---|
| 0 | `NO_FSW(bring-up)` | Bench mode: flight software not running (what the boards send today) | — |
| 1 | `POWER_ON_SELF_CHECK` | Power-on; sensor self-check | On the ground |
| 2 | `READY_ON_DRONE` | Self-check passed | On the ground / mounted |
| 3 | `ASCENT` | Barometric altitude gain confirmed | Climb to 100 m AGL |
| 4 | `RELEASE_DETECTED` | Mount switch open **and** IMU free-fall and/or barometric drop, confirmed (PDR slide 19 logic) | ~100 m AGL |
| 5 | `PARACHUTE_DEPLOY` | Logic still has the interlocked deploy request from the servo design. With the passive parachute (2026-12-04) the state only records the event; **no output exists** | Shortly after release |
| 6 | `PANEL_DEPLOY` | Will fire the **nichrome burn wire**. Trigger, burn time and retry **TBD**; no output code exists | After release |
| 7 | `DESCENT` | Steady descent confirmed | ~3 m/s, 20–30 s (OD-031) |
| 8 | `LANDED` | Altitude near ground and no motion, confirmed | Ground |

**Every threshold and timer is still TBD** (OD-057, OD-060). The simulator uses
clearly labelled *synthetic* values only (for example free-fall below 0.3 g for
150 ms, barometric drop of 1 m in 500 ms, chute timeout 3 s), which must not be
quoted as flight values.

**Abort / refly:** after a reset the software restores the last saved state and
must never repeat a deployment command (PDR slide 19). How to recover when the
saved record is corrupt or missing mid-flight is an **open hazard** (OD-069).
Abort and refly procedure: [TEAM].

---

## Slide 9: Drone mount

[TEAM]: bracket and pin drawing, clearances, fit-check date and result. The
software does **not** control the drone's locking pin (OD-058: who triggers the
release is still open).

## Slides 10–11: Structure · Slide 12: Solar panels · Slide 13: Parachute · Slide 14: Mass budget

[TEAM]: material and print settings, load cases and drop tests, how parts are
secured, panel mechanism and trial log, canopy build, measured opening and
descent rates, weighed masses and centre of mass.

From the software side:
- The flight software can **log** canopy opening and descent rate from the
  barometer and IMU once logging exists (see slide 15), but has no measured
  drop data yet.
- PDR planning values for reference: canopy Ø 86.9 cm, 0.593 m², Cd 1.5 (assumed),
  500 g, predicted 3.0 m/s, 28.8 s; mass estimate 428 g. **None measured.**

---

## Slide 15: Sensors

| Sensor | Identified on the bench | Range / resolution in use | Sample rate | Calibration / checks done |
|---|---|---|---|---|
| IMU (on GY-91) | MPU-6500, I²C 0x68 | Accel ±2 g (16384 LSB/g); gyro ±250 °/s (131 LSB per °/s) [datasheet values, recalled] | Read every 50 ms (20 Hz); **moving average of the last 4 samples (200 ms)** since 2026-12-05 (D-029); sent at 10 Hz (4 Hz until 2026-12-05) | **Flip test (2026-11-28):** z = +1.14 g right way up, −0.84 g upside down: **fixed z offset ≈ +0.15 g**; gyro bias ≈ −2 °/s on x. 2026-12-03 over telemetry: z = +1.15 g chip up. **Calibrated over telemetry on 2026-12-03 03:17** (two-position: z offset +0.166 g, z scale 1.011, gyro bias −2.36 / −0.35 / −0.48 °/s; 61 frames per position) and applied on the board: at rest it now reads \|a\| ≈ 1.007 g. x/y accelerometer errors are not corrected (needs a six-position test). No chip filter or range change: the chip's power-up defaults (±2 g, ±250 °/s) are used, and both limits were hit in the drop test |
| Pressure / temp (on GY-91) | BMP280, chip ID 0x58, I²C 0x76 | 300–1100 hPa; sent as 0.1 Pa and 0.01 °C. Bring-up setting: x1 oversampling, forced mode | 20 Hz read, 10 Hz sent (4 Hz until 2026-12-05) | Readings stable to ±0.05 hPa (≈ ±0.4 m) at rest; ~986–990 hPa indoors. **No reference-barometer comparison yet** |
| Current / voltage | INA219, I²C 0x40, 0.1 Ω shunt | Bus 4 mV/LSB; shunt 10 µV/LSB, ±320 mV → ±3.2 A | 20 Hz read, 10 Hz sent (4 Hz until 2026-12-05) | **Wired on the 5 V rail and reading** (D-024). Measured data in slides 16–17. Reads ≈ 0 mA on USB power (USB bypasses the shunt), as expected |
| Micro-SD | 64 GB FAT32 card, SPI 4 MHz | — | — | Write → read-back → verify of 100 kB **passed (2026-11-25)**. 20 MHz gave CRC errors. Failed 2026-12-03/04 (card never answered at start-up; MISO read 0 V). **Fixed 2026-12-05: the SCK wire to the module was missing and has been added.** Since then the pre-flight check reports SD PASS on USB and on battery, and the drop test ran with SD logging on. **Working** |

**Raw CSV logs:** yes. The ground station saves every frame as CSV plus a summary
(`logs/ground_*.csv`, 1,826 frames with all sensors OK from 2026-12-03). The
flight board also writes the same CSV to the SD card (working since 2026-12-05).

---

## Slides 16–17: Electrical (bring-up wiring, user-reported, OD-077)

| Signal | ESP32 GPIO | Device |
|---|---|---|
| I²C SDA / SCL | 21 / 22, 100 kHz | GY-91, INA219 |
| SPI SCK / MISO / MOSI / CS | 18 / 19 / 23 / 5 | Micro-SD (VCC from VIN 5 V) |
| Nichrome burn wire (panel release) | **25** (MOSFET gate) | MOSFET-switched, wire powered from a **separate battery** (D-027). **No software drives it yet** |
| Limit switches, buzzers | **TBD** (OD-051/052) | not wired in software |

- MCU: 2 × ESP32 DevKit (30-pin, CP2102 USB, USB-C), ESP32-D0WD-V3 rev 3.1.
- Flight-board power for the tests: VIN. It needs about 5 V from the boost converter.
  A single 18650 cell must not go straight onto the 3V3 pin.
- **IMU and USB:** the GY-91 is not detected when the flight board runs on USB alone; it works on battery. Cause not identified (power topology, OD-053/063).

**Measured power (INA219, flight board on battery through the boost converter, 2026-12-03).**
The INA219 measures the 5 V rail feeding the ESP32 (VIN) and the sensors.

Whole system as in flight (ESP32, GY-91, INA219, ESP-NOW telemetry at 4 Hz): 1,826 frames
over 567 s, 4 runs, 9 boots, every frame with IMU, barometer and INA219 OK:

| Quantity | Min | Average | Max |
|---|---|---|---|
| Rail voltage | 5.516 V | **5.533 V** | 5.548 V |
| Current | 121.9 mA | **129.2 mA** | 135.2 mA |
| Power | 675 mW | **715 mW** | 748 mW |

Current standard deviation 1.7 mA; 90% of samples between 126.4 and 131.9 mA.

Breakdown by function (`esp32/apps/power_profile.py`, 5 s per phase):

| Phase | Avg current | Peak | Adds |
|---|---|---|---|
| ESP32, radio off (baseline) | 54.9 mA | 64.8 mA | 54.9 mA |
| + Wi-Fi radio on, listening | 124.1 mA | 129.9 mA | **+69.3 mA** |
| + ESP-NOW sending at 4 Hz | 133.9 mA | **196.0 mA** | +9.9 mA |

The radio is the largest load (≈ 79 mA in total, against ≈ 55 mA for the ESP32).
Sending adds short peaks up to ≈ 196 mA.

Limits of these numbers:
- **Rail figures, not battery current.** Battery current = P ÷ (boost efficiency × battery
  voltage). Boost efficiency and battery capacity are not measured, so **battery current
  and run time are not calculated yet**.
- **Not included:** SD card (off or failing in these runs), buzzers. The **nichrome burn
  wire** runs from its own battery, so it does not load this rail.
- The GY-91's own draw could not be isolated: it was not detected during the power-profile
  run, so those rows were left out. It is included in the whole-system table.
- INA219 step 0.1 mA; differences of a few mA between runs are normal variation.

Sources: `logs/power_profile_2026-12-03.txt`; `logs/ground_20261203_005711.csv`,
`_010214.csv`, `_010625.csv`, `_011044.csv`.
- Schematic, regulators, switch/umbilical, connectors, photos: [TEAM].
- PDR power budget for reference: ~1.5 W peak, ~8 mWh over 28 s (estimate).

---

## Slide 18: Telemetry

| Item | Answer |
|---|---|
| Radio | ESP32's built-in 2.4 GHz radio, **ESP-NOW**, channel 1, direct board to board (no router) |
| Antenna | **On-board PCB antenna** of the DevKit on both ends. The team chose to stay with the DevKit boards (no external antenna). Position in the structure: [TEAM] |
| Transmit rate | **10 Hz** (one frame every 100 ms) since 2026-12-05 (D-029); all results in this section before that date were measured at 4 Hz. The ground acknowledges every frame |
| Ground-to-laptop link | USB serial, 115200 baud |
| Frame | 78 bytes: header, body, CRC-16. Spec: `docs/10_esp32_espnow_bringup.md` §4.2 |
| Range test | **Logged: 2026-12-05 drop test, ~42 m vertical.** The CanSat was lifted to a barometric height of 42–43 m above its power-on point (the team states 50 m; the barometer reads ~42 m) and dropped. **0 of 196 frames lost**, including the whole lift, the 3.5 s fall and the impact. Ground RSSI −97 to −70 dBm (average −84.7 dBm); at the top, −87 to −92 dBm. Slant range ≥ 42 m; horizontal distance from the ground station [TEAM]. **The signal at 42 m is already weak** (≈ −90 dBm; ESP32 receivers stop at roughly −95 to −98 dBm [ASSUMPTION: typical datasheet value]), so 100 m and the PDR target of 150 m are **not yet shown** and may need antenna orientation or ground-station placement work. Earlier informal use at ~100 m: team-reported, not logged. Log: `logs/ground_20261205_003604.csv` |
| Drop test 2026-12-05 (from the ground log) | Battery, all sensors OK, SD logging on. **Climb**: 0 → 42 m in about 30 s (≈ 1.5 m/s). **Release** at flight uptime 45.15 s: \|a\| fell to 0.08–0.09 g (free fall), then rose to 0.4–0.9 g as drag built up. **Fall**: 41.7 m → 1.1 m in 3.5 s (average 11.7 m/s). Gyro hit its ±250 °/s limit repeatedly: **the CanSat tumbled**. **Impact**: 1.9 g as sampled at 4 Hz (the real peak was probably higher and missed). **Telemetry stopped 0.6 s after impact** and did not return for the 7 min logged afterwards: cause unknown ([TEAM]: did the board reset or lose power on landing? The boot log on the flight board will show it). Parachute fitted? [TEAM] |
| Bench link results | 2026-11-24: 707 frames, 1 lost, round trip 28–41 ms, RSSI ≈ −50 dBm. 2026-11-28 (real sensor data): 73 frames, 0 lost. **2026-12-03 (flight board on battery, all sensors): 715 frames over 179 s, 1 lost (0.14%), longest gap 0.61 s, RSSI −62 to −36 dBm (avg −43.8)**. Bench only; not measured at range |

**Field order and units** (all little-endian; **this replaces the PDR's mixed units**):

`seq` · `uptime_ms` · `state` · `link` · `valid` bits · `flags` · `fault` ·
status ×5 (baro1, baro2, imu, power, sd) · `p1` (0.1 Pa) · `t1` (0.01 °C) ·
`p2` (0.1 Pa) · `t2` (0.01 °C) · `alt` (cm above the start reference) ·
`ax ay az` (milli-g) · `gx gy gz` (0.1 °/s) · `imu_t` (0.01 °C) · `bus` (mV) ·
`shunt` (10 µV) · `current` (µA) · `acked_seq` · `tx_fail` · `ack_miss` ·
`ack_rssi` (dBm) · CRC.

**Real frame as decoded at the ground station (2026-11-28 bench run):**
```
LINK OK  loss 0.0%  rssi -51 dBm   pkt 260  flight uptime 65.0s  STATE NO_FSW(bring-up)  flight-link UP
baro1 [OK]  P 99000.6 Pa  T 25.79 C  ALT 0.57 m
imu   [OK]  acc g +0.031 -0.109 -0.837  gyro dps -2.1 -0.2 -0.5  T 28.6 C
power [DISABLED]  sd [DISABLED]
```
(The board was upside down in this frame, so z is about −0.84 g.)

---

## Slide 19: Flight software

| Item | Answer |
|---|---|
| Language / framework | **MicroPython v1.29.0** (D-017). The C++ code is kept as a reference implementation (archived, never deleted, once the port is signed off) |
| States | 8 states, codes 1–8 (slide 8 table). Diagram: `docs/05_flight_state_machine.md` plus code in `micropython/cansat/core/flight_state_manager.py` |
| Transition conditions / backup timers | Logic implemented, but **all numeric thresholds and timers are TBD** (OD-057, OD-060). Values in the simulator are synthetic |
| Release detection | Mount switch opening (debounced) **plus** IMU free-fall and/or barometric descent within a confirmation window. A stuck switch versus sensor evidence is an open safety decision (OD-060) |
| Deploy trigger | Parachute: passive, no command needed. Panels: nichrome burn wire, **no code yet**; it will need an arming interlock, a fixed burn time and a fire-once rule. The existing deployment interlock (minimum separation time, one request only) is the starting point. **No physical output code exists** |
| Logging rate | Sensors 20 Hz; telemetry 10 Hz (4 Hz until 2026-12-05). **SD logging working** (since 2026-12-05): one CSV file per power-on, every sent frame, flushed each second, with the pre-flight report at the top. Ground CSV logging works |
| Reset mid-flight | Restores the persisted state record; deployment commands are idempotent. Corrupt or absent record mid-flight: **open hazard OD-069** |
| Watchdog | Not enabled (OD-071) |
| Pre-flight check | **Done (2026-12-03).** At power-on the flight board checks radio, IMU, barometer, INA219, SD and IMU calibration and prints GO / NO-GO. The ground station shows a live GO / NO-GO (link gap ≤ 1 s, all sensors OK) |

**Test status (re-run 2026-12-04):**

| Suite | Result | What it covers |
|---|---|---|
| Flight software (`micropython/tests`) | **275 / 275 pass** | Unit tests, 17 synthetic flight scenarios (simulated, bit-identical to the C++ reference), recovery and fault injection, interlock |
| Safety guard scan | **21 / 21 pass** | No actuator output code, pins TBD, and so on |
| ESP32 bring-up and telemetry (`esp32/tests`) | **200 / 200 pass** | Protocol, link, sensor drivers, SD logging, pre-flight check, ground station, calibration, tools |
| Bring-up diagnostic (`bringup/`) | **21 / 21 pass** | Standalone hardware diagnostic |
| On hardware | Sensors, SD and **live ESP-NOW telemetry with real sensor data**: bench only | **The flight software itself has not run on the hardware yet** (OD-080). No drop logs |

---

## Slide 20: Ground station

| Item | Answer |
|---|---|
| Hardware | Second ESP32 DevKit (ESP-NOW receiver) on laptop USB. PCB antenna (no high-gain antenna, despite the PDR plan) |
| Software today | **Browser dashboard** (`esp32/tools/ground_station.py`, runs offline on the laptop): GO / NO-GO, link status, RSSI, loss, longest gap, every sensor value, voltage / current / power, SD status, live charts (altitude, acceleration, current, RSSI over 2 min), one-click event markers (preflight, mounted, ascent, release, chute, descent, landed, recovered). Text logger as a backup (`ground_logger.py`) |
| CSV logging | **Done.** Every frame with the PC time and the current event marker, plus a summary (loss, RSSI, longest gap per event) |
| PDR plan not yet done | SIMULATION commands |
| Laptop battery life, overheating, auto-updates | [TEAM] |
| Screenshot / sample CSV | Dashboard screenshot: run it live, or `--demo` for a preview (simulated data, clearly not a test result). Sample CSV: `logs/ground_20261203_005711.csv` |

---

## Slides 21–22: Tests and verification (PDR plan, slide 20)

| PDR test | Planned | Actual | Result |
|---|---|---|---|
| Sensor / telemetry bench (100% at 4 Hz, no gap > 1 s) | Nov 05 | **2026-11-24**, **2026-11-28**, **2026-12-03** (on battery, all sensors) | **Pass on the bench**: 4 Hz, longest gap 0.61 s, 1 frame lost in 715 (0.14%). Longest run 3 min |
| Range test (≥ 150 m) | Nov 10 | 2026-12-05: logged at ~42 m vertical during the drop test, 0 % loss, RSSI down to −97 dBm. 100 m / 150 m not logged | **Partial** |
| Solar panel deploy (10/10) | Nov 15 | [TEAM] | |
| Parachute / drop test | Nov 20 | [TEAM] | |
| Integrated drop (100 m) | Nov 25 | 2026-12-05: **drop from ~42 m** (barometric) with telemetry and SD logging on. Fall of 40.6 m in 3.5 s (average 11.7 m/s; up to roughly 18–22 m/s near the ground, barometric), impact 1.9 g as sampled; **not the 3 m/s target**. Telemetry stopped 0.6 s after impact (cause not known). No flight software, no burn wire | **Partial** |
| Fit check on drone | Nov 28 | [TEAM] | |

Extra tests done (not in the PDR plan): sensor identification and live reads
(2026-11-24/25), Micro-SD write/read-back (2026-11-25), I²C bus fault diagnosis
(2026-11-24/25), firmware flashing and identity checks on both boards,
**power measurement with the INA219 (2026-12-03)**, **flight-day rehearsal with
pre-flight GO / NO-GO (2026-12-03)**, SD fault diagnosis (2026-12-03/04).

---

## Slides 23–25: Flight day, risks, compliance

**Risk updates (software and telemetry part):**

| PDR risk | Mitigation in the PDR | Status now |
|---|---|---|
| Telemetry dropout during descent | ESP-NOW, onboard logging, high-gain GCS antenna | ESP-NOW **done** (bench). Onboard SD logging **done and working** (fixed 2026-12-05). Ground CSV logging **done**. High-gain antenna: **dropped** (staying with the DevKit PCB antennas). Range: **logged to ~42 m vertical** (0 % loss, weak signal ≈ −90 dBm at the top); 100 m not logged |
| Premature or failed release detection | Switch plus multi-sensor check | Logic **implemented and tested in simulation**. Thresholds TBD. Not on hardware |
| Battery insufficient | 100% capacity margin | Battery changed (18650s). **Draw measured: 129 mA average, 196 mA peak at 5.53 V (≈ 0.72 W)** without SD; the burn wire has its own battery. Run time not calculated (boost efficiency and cell capacity not measured) |
| Burn wire fires early or stays on (new) | — | No code yet. Needs a physical arming switch / remove-before-flight pin, a fixed maximum burn time and fire-once logic before any bench firing |
| Others | | [TEAM] |

Likelihood and impact re-rating, spare parts and tools, checklist owners: [TEAM].

**Compliance (PDR slide 21), based only on what has been tested:**

| # | Requirement | Software view |
|---|---|---|
| 1 | Structure | [TEAM] |
| 2 | Solar panel deployment | **No** from the software side yet: burn-wire code and driver not done. Mechanism [TEAM] |
| 3 | Live telemetry, ≥ 2 sensors received at ground | **Partial**: real sensors at 4 Hz on the bench, and through a ~42 m lift and drop (2026-12-05, 0 of 196 frames lost); not yet at 100 m |
| 4 | Parachute deploys | Passive parachute: no software action needed. Drop test [TEAM] |
| 5 | 2P, 300–500 g | [TEAM] |
| 6 | ≈ 3 m/s descent; telemetry live | **Partial**: live telemetry works on the bench; descent not tested |

---

## Slide 26: Budget and schedule

Budget actuals: [TEAM]. The repository holds no receipts. The invoice photo is
kept private and is not proof of purchase or installation.

**Software and electronics dates (from the project records):**

| Date | Milestone |
|---|---|
| 2026-10-28 | PDR |
| 2026-11-18 | Switched flight software to MicroPython (D-017); state machine and simulator ported |
| 2026-11-19 | MicroPython port modules 1–3 match the C++ reference on all 17 scenarios (simulated) |
| 2026-11-24 | ESP-NOW chosen (D-020); both ESP32s flashed; bench link test 707 / 1 lost |
| 2026-11-24/25 | Sensors identified; I²C fault traced; SD card verified; SD wiring changed (D-023) |
| 2026-11-28 | Board roles swapped; **live telemetry with real sensor data**; wireless upload (bench only) added |
| 2026-12-03 | INA219 wired, **power measured**; ground CSV logging and browser dashboard; SD logging code; pre-flight GO / NO-GO; flight-day rehearsal on battery |
| 2026-12-04 | Design change: no servos, nichrome burn-wire panel release, passive parachute. SD fault traced to the MISO line / SD module |
| 2026-12-05 | SD fixed (missing SCK wire). New ground board (D-028). Drop test from ~42 m with live telemetry, 0 frames lost. Telemetry raised to 10 Hz and IMU moving-average filter added (D-029) |
| Next | Logged range test at 100 m; impact survival (telemetry stopped after landing); burn-wire driver and code; flight software on hardware |

Build, flight-readiness and flight-day dates: [TEAM].

---

## Slide 27: Conclusions (software view)

**Achievements since the PDR**
- Full flight software in MicroPython: 8-state machine, release detection,
  deployment interlock, reset recovery. Verified against the C++ reference on
  17 simulated flights; 275 tests.
- Working **ESP-NOW telemetry with real sensor data**, 4 Hz, 0% loss on the
  bench, with error-checked frames and acknowledgements.
- All sensors identified and read on the hardware, **including power: 129 mA /
  0.72 W measured as in flight**.
- **Ground station dashboard with CSV logging, event markers and live GO / NO-GO**;
  pre-flight self-check on the flight board; SD logging code.
- Tools for safe flashing, deployment, range testing, calibration and diagnostics.

**Still open**
- Range test (≥ 100 m, target 150 m).
- Flight software on the real board (needs approved pins, OD-054/080).
- All flight thresholds and timers (OD-057/060).
- Nichrome burn-wire driver, arming and code (panel release).
- Telemetry stopping after impact (drop test 2026-12-05); 10 Hz link not yet tested; x/y IMU calibration.
- Battery run time (needs boost efficiency and cell capacity).
- Team sign-off on the telemetry format (OD-079).
