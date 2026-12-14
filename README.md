# CanSat Flight Software

Onboard flight software and ground-station software for a CanSat, team 1 "Can'tSit". **MicroPython only** (D-017, D-031).

## Current baseline
- Flight computer: ESP32 DevKit, 30-pin, CP2102, Type-C. Ground station: a second ESP32 DevKit on laptop USB.
- Software: MicroPython v1.29.0 on both boards.
- Radio: ESP-NOW directly between the two ESP32s (D-020). HC-12 modules not used. Telemetry at 10 Hz (D-029).
- Sensors: GY-91 (MPU-6500 accelerometer and gyro, BMP280 barometer) and INA219 current monitor, on I2C.
- Data logging: Micro-SD module over SPI, plus the ground station's CSV log.
- Panel release: nichrome burn wire switched by a MOSFET on GPIO25 (D-027). No servos. **No burn-wire firing code exists.**
- Status: bring-up and telemetry flown and logged (final flight 2026-12-05). The guarded flight-state software in `micropython/` is **not** flight-validated and does not run on the boards yet.

## Folder map
- `esp32/`: the MicroPython that runs on the boards (sensors, ESP-NOW telemetry, SD logging, pre-flight check), laptop tools (`deploy.py`, `ground_station.py`, calibration, flashing) and its tests. See `docs/10_esp32_espnow_bringup.md`.
- `micropython/`: the guarded flight-state software (`cansat/`), simulator, source scanner and tests. See `micropython/README.md`.
- `bringup/`: standalone hardware diagnostic script and its test.
- `docs/`: project documentation, requirements, CDR inputs, `decisions/DECISIONS.md` (decision log), `flight_reports/` (final flight CSV, Excel and PDF) and `images/`.
- `hardware/`: pinout and wiring.
- `logs/`: ground-station telemetry logs (CSV and summaries) and the power profile.
- `references/`: the original PDR.

## Run the tests (laptop, nothing to install)
```sh
python3 -m unittest discover -s esp32/tests                 # board code and tools
cd micropython && python3 -m unittest discover -s tests -t .  # flight software and simulator
python3 micropython/tools/scan_guards.py                    # source safety scan
```

## Start here
1. Read `CLAUDE.md`.
2. Read `docs/01_project_overview.md` and `docs/02_system_requirements.md`.
3. Read `docs/10_esp32_espnow_bringup.md` for the working system.
4. Read `docs/12_cdr_inputs.md` for current status and results.

## Source discipline
The latest available PDR remains the mission/design reference. The user's explicit hardware baseline supersedes selected PDR component choices. Clearly label Confirmed, PDR proposal, Assumption and TBD. Never invent hardware details or claim tests have passed without evidence.
