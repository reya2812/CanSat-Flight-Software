# Hardware Pinout

**Status (2026-11-24):** bring-up pins are **user-reported and UNVERIFIED** (OD-077). No pin is team-approved (OD-054). The flight configuration `micropython/cansat/config/hardware_config.py` keeps every pin TBD, and the guard scan enforces that. The bring-up pins live only in `esp32/config/flight_config.py` and `bringup/esp32_hw_diag.py`.

Board: ESP32 DevKit, 30-pin, CP2102, USB-C (exact make/revision TBD). An earlier version of this file said ESP32-S3; that was superseded by D-006.

## Board identities (user-confirmed 2026-11-24; roles swapped by the user 2026-11-28)

- FLIGHT: MAC `70:4b:ca:02:ce:30` (ESP32-D0WD-V3 rev v3.1), the board on Laptop A. It was GROUND until 2026-11-28.
- GROUND: MAC `8c:94:df:6b:fd:3c` (third ESP32 DevKit, ground board since 2026-12-05, D-028). Previous ground board: `4c:c3:82:ec:c9:d8` (ESP32-D0WD-V3 rev v3.1), FLIGHT until 2026-11-28; the sensor and SD bench tests of 2026-11-24/25 ran on it.
- [TBD] which board the sensors and SD module are wired to now.

## Flight board (bring-up wiring as reported by the user)

| Signal | ESP32 GPIO | Connected component | Electrical notes | Status |
|---|---|---|---|---|
| I2C SDA | 21 | GY-91 (IMU + BMP280), INA219 (shared bus). Standalone BMP280 not used (D-025) | 3.3 V logic; pull-ups on the breakouts [UNVERIFIED] | user-reported, unverified |
| I2C SCL | 22 | same | same | user-reported, unverified |
| SD SPI SCK | 18 | micro-SD module | Module VCC from the ESP32 **VIN (5 V)** pin (user wiring, 2026-11-24). The module must be a 5 V-input type with its own 3.3 V regulator and level shifting; confirm that before enabling the SD test | user-reported, unverified |
| SD SPI MISO | 19 | micro-SD module | same | user-reported, unverified |
| SD SPI MOSI | 23 | micro-SD module | same | user-reported, unverified |
| SD SPI CS | 5 | micro-SD module | Moved from GPIO13 on 2026-11-24 (D-023). **GPIO5 is a strapping pin** (PHASE1 §2.5): it must not be held LOW at reset. An SD module normally keeps CS HIGH when idle [ASSUMPTION]. Check the board boots normally with the module connected | user-reported, unverified |
| Nichrome burn wire (solar panel release) | **25** (MOSFET gate) | MOSFET switching the nichrome wire, powered from a **separate battery** ("needs 3-4", unit TBD) | **Not driven by any software** (D-027). The pin only drives the MOSFET gate; the wire current never flows through the ESP32. The battery grounds must be common for a low-side MOSFET [ASSUMPTION: low-side]. A gate pull-down resistor is recommended so the wire cannot heat while the ESP32 is resetting (pins float then) | user-reported, unverified |
| Servo signal(s) | — | — | **No servos in the design** (D-027) | dropped |
| Limit switches | TBD | lever switches | — | TBD (OD-051) |
| Buzzers | TBD | active buzzers | — | TBD (OD-052) |
| Radio | — (internal) | ESP-NOW on the ESP32's own 2.4 GHz radio and PCB antenna | No pins; HC-12 not used (D-020) | software only |

Constraints to respect when pins are finalised (PHASE1_PROPOSAL §2.5): avoid strapping pins 0/2/5/12/15 (never pull GPIO12 high), flash pins 6–11, UART0 pins 1/3, and boot-glitching pins for anything that actuates. ADC2 pins cannot be read while Wi-Fi/ESP-NOW is active: use ADC1 (GPIO32–39) for any future analog input.

## Ground board

USB only (power and serial console). No external wiring.
