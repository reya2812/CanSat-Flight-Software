# ESP-NOW link test (two boards, two laptops)

A short test of the radio link only. The flight board sends **test packets**
(pseudo-random filler, no sensor data) 10 times a second; the ground board
counts what arrives and shows packet loss and signal strength (RSSI).

| File | Runs on | Laptop |
|---|---|---|
| `rt_sender.py` | FLIGHT board, MAC `70:4b:ca:02:ce:30` | Laptop A |
| `rt_receiver.py` | GROUND board, MAC `4c:c3:82:ec:c9:d8` | Laptop B |

Each script checks the board's MAC and refuses to run on the wrong board.
Neither touches any pin or sensor: radio only. Nothing is installed on the
boards; `mpremote run` sends the script for this run only.

## One-time setup on Laptop B (the second laptop)

You need Python 3 and `mpremote`. In Terminal:

```
python3 --version
python3 -m pip install mpremote
```

Get the code, **either**:

- with git (the repo is public):
  ```
  git clone https://github.com/reya2812/CanSat-Flight-Software.git
  cd CanSat-Flight-Software
  ```
  (later, to update: `git pull`)
- **or** copy just this one file to Laptop B (AirDrop, USB stick, email):
  `esp32/range_test/rt_receiver.py`. Then run the command below from the
  folder where you saved it, using `rt_receiver.py` instead of the full path.

The ground board already has MicroPython on it. Nothing needs flashing.

## Running the test

1. **Laptop B, ground board plugged in.** Find its port and start the receiver:
   ```
   ls /dev/cu.usbserial*
   python3 -m mpremote connect /dev/cu.usbserial-XXXX run esp32/range_test/rt_receiver.py
   ```
   To also save the output to a file, add ` | tee range_log.txt` to the end of that command.
2. **Laptop A, flight board plugged in.** Start the sender:
   ```
   ls /dev/cu.usbserial*
   python3 -m mpremote connect /dev/cu.usbserial-XXXX run esp32/range_test/rt_sender.py
   ```
3. Both print one line per second. **Ctrl-C** stops either side.

On Windows, the port is `COM3`, `COM4`, ... (Device Manager → Ports) instead of
`/dev/cu.usbserial-...`, and the command is `python` or `py` instead of `python3`.

## Reading the output

Receiver (Laptop B):
```
t=  12s  last 1 s: 10/10 rx  RSSI  -48 dBm (min -51) | total rx 120, lost 1 (0.8%), bad 0
```
- `10/10 rx`: packets received / sent in the last second (10 = perfect).
- `RSSI`: signal strength. About -30 to -60 dBm is strong; -80 dBm and below is
  near the edge [ASSUMPTION, typical Wi-Fi figures].
- `lost`: packets that never arrived (counted from gaps in the sequence numbers).
- `bad`: packets that arrived corrupted (should stay 0).
- `!! nothing received for 3 s` means out of range, blocked, or the sender stopped.

Sender (Laptop A):
```
t=  12s  last 1 s: 10/10 delivered | total sent 120, delivered 119 (99.2%)
```
`delivered` = the ground board's radio confirmed it. It counts a packet as
failed if the confirmation was lost, so it can read slightly lower than the receiver.

## Doing a distance test

Start close together and check you see 10/10. Then move one board away in
steps (for example 10, 25, 50, 75, 100, 120 m) with a clear line of sight,
holding each spot for about 20 s, and write down the distance and the time
shown (`t=`). Target for the mission: **100 m** (user, 2026-11-28).
