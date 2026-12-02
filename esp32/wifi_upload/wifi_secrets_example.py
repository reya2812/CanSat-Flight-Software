# wifi_secrets_example.py - TEMPLATE. Copy it to wifi_secrets.py (same folder)
# and fill in your values. wifi_secrets.py is in .gitignore: it must never be
# committed (the GitHub repo is public).
#
#     cp esp32/wifi_upload/wifi_secrets_example.py esp32/wifi_upload/wifi_secrets.py

WIFI_SSID = "your-network-name"
WIFI_PASSWORD = "your-network-password"

# Password for wireless upload (WebREPL). 4 to 9 characters [ASSUMPTION:
# MicroPython WebREPL limit]. Anyone on the same network who knows it can
# change the code on the board, so do not reuse a real password.
WEBREPL_PASSWORD = "changeme"

# Name the board announces on the network (reachable as <HOSTNAME>.local where
# the network allows it).
HOSTNAME = "cansat-flight"
