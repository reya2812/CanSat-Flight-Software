# 12 — CDR inputs from the software repository

**Prepared 2026-12-02 for whoever is building the CDR deck.** It answers the CDR
question list section by section.

How to read it:
- **Answered** items come from this repository, the PDR (`references/CanSat_PDR.pdf`,
  28 Oct 2026) or bench runs logged in this project. Each gives its source.
- **[TEAM]** marks items the software repository cannot answer (mechanical,
  mass, budget, people, drone tests). Nothing there has been guessed.
- Test counts were re-run on 2026-12-02.

---

## Slides 1–3: Title, outline, team

| Item | Answer |
|---|---|
| Team | **Team 1, Can'tSit** (PDR title slide) |
| PDR date | 28 October 2026 |
| Course code, instructor, CDR date | [TEAM] |
| PDR presenters | Aditya Jaitly (team organisation, acronyms, mass budget, compliance, budget, conclusions); Gautam Ganesh (systems overview, requirements, CONOPS, flight software); Haridas Mahato (structure, solar panels, parachute); Mukund Arun (sensors, telemetry, power); Shikhraj Singh (mission summary, integration and test, risks); Krish Chhugani (drone mounting, layout, electrical / power budget) |
| Members who did not present at the PDR | The **software lead** (flight software, ESP32 bring-up and telemetry code). [TEAM: add name] |
| Owners named in the open-decision log | Mukund (electronics, power, GPIO, sensors); Haridas and Shikhraj (servos and mechanisms, drone release); Gautam (flight thresholds, state machine); Krish (power architecture) |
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
| SR-2 | Panels fold flat, deploy once airborne; time and angle by test | Spring-assisted (PDR); no software actuation. Trials [TEAM] |
| SR-3 | Live telemetry, ≥ 2 sensors, ≥ 4 Hz | **Demonstrated on the bench** (2026-11-28): pressure, temperature, altitude and IMU (accel and gyro) received live at the ground board, 4 Hz, 0 frames lost in the logged run. **Not yet shown at range or in flight** |
| SR-4 | Parachute deployed actively by a servo, ~3 m/s, open ≤ ~2 s | **No servo code exists** (D-017 scope: mock actuator only). Servo-to-mechanism mapping, pin and pulse limits not decided (OD-050, OD-059, OD-070) |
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
| 5 | `PARACHUTE_DEPLOY` | After a minimum separation time, through the deployment interlock | PDR: open ≤ ~2 s after the command |
| 6 | `PANEL_DEPLOY` | Panels are spring-assisted (passive). The state records the event | After release |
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
| IMU (on GY-91) | MPU-6500, I²C 0x68 | Accel ±2 g (16384 LSB/g); gyro ±250 °/s (131 LSB per °/s) [datasheet values, recalled] | Read every 50 ms (20 Hz), sent at 4 Hz | **Flip test (2026-11-28):** z = +1.14 g right way up, −0.84 g upside down. Scale correct (Δ 1.98 g vs 2.00); **fixed z offset ≈ +0.15 g**. Gyro bias ≈ −2 °/s on x at rest. **Not yet calibrated out** |
| Pressure / temp (on GY-91) | BMP280, chip ID 0x58, I²C 0x76 | 300–1100 hPa; sent as 0.1 Pa and 0.01 °C. Bring-up setting: x1 oversampling, forced mode | 20 Hz read, 4 Hz sent | Readings stable to ±0.05 hPa (≈ ±0.4 m) at rest; ~986–990 hPa indoors. **No reference-barometer comparison yet** |
| Current / voltage | INA219, I²C 0x40, 0.1 Ω shunt | Bus 4 mV/LSB; shunt 10 µV/LSB, ±320 mV → ±3.2 A | 20 Hz read, 4 Hz sent | Identified (power-on config 0x399F). **Not yet wired into a circuit**, so no meaningful readings |
| Micro-SD | 64 GB FAT32 card, SPI 4 MHz | — | — | Write → read-back → verify of 100 kB passed (2026-11-25). 20 MHz gave CRC errors |

**Raw CSV logs:** none yet. The ground station prints to the terminal but does
not save CSV yet (planned). The bench console output is available as text on
request.

---

## Slides 16–17: Electrical (bring-up wiring, user-reported, OD-077)

| Signal | ESP32 GPIO | Device |
|---|---|---|
| I²C SDA / SCL | 21 / 22, 100 kHz | GY-91, INA219 |
| SPI SCK / MISO / MOSI / CS | 18 / 19 / 23 / 5 | Micro-SD (VCC from VIN 5 V) |
| Servo, limit switches, buzzers | **TBD** (OD-050/051/052) | not wired in software |

- MCU: 2 × ESP32 DevKit (30-pin, CP2102 USB, USB-C), ESP32-D0WD-V3 rev 3.1.
- Flight-board power for the tests: VIN. It needs about 5 V from the boost converter.
  A single 18650 cell must not go straight onto the 3V3 pin.
- **Measured current draw and battery run time: none yet.**
- Schematic, regulators, switch/umbilical, connectors, photos: [TEAM].
- PDR power budget for reference: ~1.5 W peak, ~8 mWh over 28 s (estimate).

---

## Slide 18: Telemetry

| Item | Answer |
|---|---|
| Radio | ESP32's built-in 2.4 GHz radio, **ESP-NOW**, channel 1, direct board to board (no router) |
| Antenna | **On-board PCB antenna** of the DevKit on both ends. The team chose to stay with the DevKit boards (no external antenna). Position in the structure: [TEAM] |
| Transmit rate | **4 Hz** (one frame every 250 ms). The ground acknowledges every frame |
| Ground-to-laptop link | USB serial, 115200 baud |
| Frame | 78 bytes: header, body, CRC-16. Spec: `docs/10_esp32_espnow_bringup.md` §4.2 |
| Range test | **Not done yet** (PDR target ≥ 150 m; mission ≥ 100 m). Tools ready: `esp32/range_test/` |
| Bench link results | 2026-11-24: 707 frames, 1 lost, round trip 28–41 ms, RSSI ≈ −50 dBm. 2026-11-28 (real sensor data): 73 frames, **0 lost**, RSSI −43 to −55 dBm, link UP. Test-packet run: 41/41 delivered. **Longest gap: no gap > 1 s seen in these short bench runs**; not measured at range |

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
| Deploy trigger | Parachute request passes a deployment interlock (minimum separation time; one request only). **Physical output disabled**: no servo code; mock actuator only (OD-059, OD-070) |
| Logging rate | Sensors 20 Hz; telemetry 4 Hz. **SD logging not implemented yet** (card hardware verified) |
| Reset mid-flight | Restores the persisted state record; deployment commands are idempotent. Corrupt or absent record mid-flight: **open hazard OD-069** |
| Watchdog | Not enabled (OD-071) |

**Test status (re-run 2026-12-02):**

| Suite | Result | What it covers |
|---|---|---|
| Flight software (`micropython/tests`) | **275 / 275 pass** | Unit tests, 17 synthetic flight scenarios (simulated, bit-identical to the C++ reference), recovery and fault injection, interlock |
| Safety guard scan | **21 / 21 pass** | No actuator output code, pins TBD, and so on |
| ESP32 bring-up and telemetry (`esp32/tests`) | **174 / 174 pass** | Protocol, link, sensor drivers, tools, test apps |
| Bring-up diagnostic (`bringup/`) | **20 / 20 pass** | Standalone hardware diagnostic |
| On hardware | Sensors, SD and **live ESP-NOW telemetry with real sensor data**: bench only | **The flight software itself has not run on the hardware yet** (OD-080). No drop logs |

---

## Slide 20: Ground station

| Item | Answer |
|---|---|
| Hardware | Second ESP32 DevKit (ESP-NOW receiver) on laptop USB. PCB antenna (no high-gain antenna, despite the PDR plan) |
| Software today | Text console, updates every second (`esp32/apps/ground_node.py`): link status, loss %, RSSI, all sensor values, sensor status |
| PDR plan not yet done | Python GUI with live plots, **CSV logging**, SIMULATION commands |
| Laptop battery life, overheating, auto-updates | [TEAM] |
| Screenshot / sample CSV | The console output above can be screenshotted. CSV: not available until ground logging is added |

---

## Slides 21–22: Tests and verification (PDR plan, slide 20)

| PDR test | Planned | Actual | Result |
|---|---|---|---|
| Sensor / telemetry bench (100% at 4 Hz, no gap > 1 s) | Nov 05 | **2026-11-24** (link) and **2026-11-28** (live sensor data) | **Pass on the bench** for 4 Hz and no gap > 1 s in short runs (707 frames / 1 lost; 73 / 0 lost). Not a long-duration test |
| Range test (≥ 150 m) | Nov 10 | Not done. Tools ready | **Open** |
| Solar panel deploy (10/10) | Nov 15 | [TEAM] | |
| Parachute / drop test | Nov 20 | [TEAM] | |
| Integrated drop (100 m) | Nov 25 | Not possible yet for software: no flight software on hardware, no SD logging, no servo | **Open** |
| Fit check on drone | Nov 28 | [TEAM] | |

Extra tests done (not in the PDR plan): sensor identification and live reads
(2026-11-24/25), Micro-SD write/read-back (2026-11-25), I²C bus fault diagnosis
(2026-11-24/25), firmware flashing and identity checks on both boards.

---

## Slides 23–25: Flight day, risks, compliance

**Risk updates (software and telemetry part):**

| PDR risk | Mitigation in the PDR | Status now |
|---|---|---|
| Telemetry dropout during descent | ESP-NOW, onboard logging, high-gain GCS antenna | ESP-NOW **done** (bench). Onboard logging: SD hardware **verified**, logging code **not done**. High-gain antenna: **dropped** (staying with the DevKit PCB antennas). Range: **untested** |
| Premature or failed release detection | Switch plus multi-sensor check | Logic **implemented and tested in simulation**. Thresholds TBD. Not on hardware |
| Battery insufficient | 100% capacity margin | Battery changed (18650s). **No measured draw or run time** |
| Others | | [TEAM] |

Likelihood and impact re-rating, spare parts and tools, checklist owners: [TEAM].

**Compliance (PDR slide 21), based only on what has been tested:**

| # | Requirement | Software view |
|---|---|---|
| 1 | Structure | [TEAM] |
| 2 | Solar panel deployment | [TEAM] |
| 3 | Live telemetry, ≥ 2 sensors received at ground | **Partial**: shown on the bench with real sensors at 4 Hz; not at range or in flight |
| 4 | Parachute deploys | **No** from the software side: no servo code; mechanism TBD |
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
| Next | Range test; ground CSV logging; SD logging; IMU calibration; flight software on hardware; servo bench test |

Build, flight-readiness and flight-day dates: [TEAM].

---

## Slide 27: Conclusions (software view)

**Achievements since the PDR**
- Full flight software in MicroPython: 8-state machine, release detection,
  deployment interlock, reset recovery. Verified against the C++ reference on
  17 simulated flights; 275 tests.
- Working **ESP-NOW telemetry with real sensor data**, 4 Hz, 0% loss on the
  bench, with error-checked frames and acknowledgements.
- All sensors identified and read on the hardware; SD card verified; tools
  for safe flashing, deployment, range testing and diagnostics.

**Still open**
- Range test (≥ 100 m, target 150 m).
- Flight software on the real board (needs approved pins, OD-054/080).
- All flight thresholds and timers (OD-057/060).
- Servo control and the parachute deployment path (OD-050/059/070).
- SD and ground CSV logging; IMU calibration.
- Power system and measured run time.
- Team sign-off on the telemetry format (OD-079).
