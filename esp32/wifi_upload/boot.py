# boot.py - BENCH ONLY: wireless code upload (WebREPL) over an existing Wi-Fi.
#
# MicroPython runs boot.py automatically at every power-on. This one joins the
# Wi-Fi in wifi_secrets.py and starts WebREPL, so esp32/tools/wifi_upload.py
# on a laptop on the same network can upload and run files.
#
# NOT FOR FLIGHT. Remove it before flight:
#     python3 -m mpremote connect <PORT> rm :boot.py
#
# Notes:
#  * Joining a Wi-Fi network fixes the radio on that network's channel.
#    ESP-NOW tests use channel 1, so they only work while Wi-Fi is on the
#    same channel. The range-test scripts disconnect Wi-Fi, which ends the
#    wireless session until the next power-on.
#  * If Wi-Fi fails, nothing else is affected: the board just carries on
#    without wireless upload (USB still works).
#  * Touches no pins or sensors. Never raises: a failure here must not stop boot.
import time


def _start():
    try:
        import wifi_secrets as S
    except ImportError:
        print("WIFI-UPLOAD: no wifi_secrets.py on the board; wireless upload off")
        return
    import network
    try:
        network.hostname(getattr(S, "HOSTNAME", "cansat-flight"))
    except Exception:
        pass
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    if not sta.isconnected():
        print("WIFI-UPLOAD: joining '%s' ..." % S.WIFI_SSID)
        sta.connect(S.WIFI_SSID, S.WIFI_PASSWORD)
        t0 = time.ticks_ms()
        while not sta.isconnected() and time.ticks_diff(time.ticks_ms(), t0) < 15000:
            time.sleep_ms(200)
    if not sta.isconnected():
        print("WIFI-UPLOAD: could not join '%s' (status %r); wireless upload off" % (S.WIFI_SSID, sta.status()))
        sta.disconnect()
        return
    ip = sta.ifconfig()[0]
    import webrepl
    webrepl.start(password=S.WEBREPL_PASSWORD)
    print("WIFI-UPLOAD: ready at %s (ws://%s:8266), channel %s" % (ip, ip, sta.config("channel")))


try:
    _start()
except Exception as e:
    print("WIFI-UPLOAD: error %r; wireless upload off" % (e,))
