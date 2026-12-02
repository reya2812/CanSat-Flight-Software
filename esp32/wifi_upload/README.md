# Wireless code upload (BENCH ONLY)

Upload and run code on the ESP32 over Wi-Fi instead of USB, while the board is
powered externally. Meant to save time on the bench. **Not for flight**: remove
`boot.py` from the board before flight (last section).

How it works: `boot.py` on the board runs at every power-on, joins the Wi-Fi
network you name in `wifi_secrets.py`, and starts MicroPython's WebREPL. Your
laptop, on the same network, uses `esp32/tools/wifi_upload.py` to send files and
run them. The laptop keeps its normal internet access.

| File | Where it lives | Purpose |
|---|---|---|
| `boot.py` | copied onto the board | joins Wi-Fi, starts WebREPL |
| `wifi_secrets.py` | copied onto the board; **local only, never committed** | network name, passwords |
| `wifi_secrets_example.py` | repo | template for `wifi_secrets.py` |
| `../tools/wifi_upload.py` | laptop | upload / run / list / reset over Wi-Fi |

## Will it work on the university Wi-Fi? Check first

- **The network must use a plain password (WPA2-Personal).** Networks where you
  log in with a username + password (eduroam, "WPA2-Enterprise") or through a web
  login page usually do not work with the ESP32 in MicroPython [ASSUMPTION].
- **The network must let devices reach each other.** Many campus networks block
  device-to-device traffic ("client isolation"). Then the board joins fine but
  the laptop cannot connect to it.
- **If either is a problem: use a phone hotspot.** Put both the board and the
  laptop on the hotspot. The laptop still has internet through the phone.
- The network should be 2.4 GHz (the ESP32 cannot use 5 GHz).

## One-time setup (USB, once per board)

1. Create your secrets file from the template and fill it in:
   ```
   cp esp32/wifi_upload/wifi_secrets_example.py esp32/wifi_upload/wifi_secrets.py
   ```
   Edit `WIFI_SSID`, `WIFI_PASSWORD`, `WEBREPL_PASSWORD` (4-9 characters).
2. Copy both files onto the board over USB, then restart it:
   ```
   python3 -m mpremote connect /dev/cu.usbserial-XXXX cp esp32/wifi_upload/wifi_secrets.py :wifi_secrets.py
   python3 -m mpremote connect /dev/cu.usbserial-XXXX cp esp32/wifi_upload/boot.py :boot.py
   python3 -m mpremote connect /dev/cu.usbserial-XXXX reset
   python3 -m mpremote connect /dev/cu.usbserial-XXXX repl
   ```
   Press the board's EN/RST button while `repl` is open and look for:
   ```
   WIFI-UPLOAD: ready at 10.x.x.x (ws://10.x.x.x:8266), channel 6
   ```
   **Write down that IP address.** Ctrl-X leaves `repl`. Unplug USB.

## Every time after that (no USB)

Power the board externally, wait about 10 s, then from the project folder:

```
python3 esp32/tools/wifi_upload.py <IP> put esp32/range_test/rt_sender.py    # copy a file
python3 esp32/tools/wifi_upload.py <IP> run esp32/apps/sensors_test.py      # copy + run, live output
python3 esp32/tools/wifi_upload.py <IP> exec "print('hello')"               # run one line
python3 esp32/tools/wifi_upload.py <IP> ls                                  # files on the board
python3 esp32/tools/wifi_upload.py <IP> reset                               # restart the board
```

Ctrl-C stops a program started with `run`. The IP can change if the network
gives the board a new address; `cansat-flight.local` may work instead where the
network allows it.

## Limits

- **ESP-NOW tests and Wi-Fi do not mix well.** Joining a network locks the radio
  to that network's channel, while ESP-NOW uses channel 1. The range-test scripts
  also disconnect Wi-Fi, so running them over Wi-Fi ends the wireless session
  until the next power-on. Use wireless upload to **copy** them, then run them
  over USB or after removing `boot.py`.
- Anyone on the same network with the WebREPL password can change the code.
  Use a throwaway password.

## Before flight: remove it

```
python3 -m mpremote connect /dev/cu.usbserial-XXXX rm :boot.py
python3 -m mpremote connect /dev/cu.usbserial-XXXX rm :wifi_secrets.py
```
