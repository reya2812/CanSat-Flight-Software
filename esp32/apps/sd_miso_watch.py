# sd_miso_watch.py - bench tool: live check of the SD MISO line (GPIO19) while
# you reseat the card / move wires. Runs up to 5 minutes; Ctrl-C to stop.
#
#     python3 -m mpremote connect <FLIGHT_PORT> run esp32/apps/sd_miso_watch.py
#
# Every 0.5 s: reads MISO with the ESP32 pull-up (input only, nothing driven).
#   "STUCK LOW"  = something holds MISO at 0 V -> SD cannot work.
#   "free"       = line released; then asks the SD driver to start the card
#                  and shows whether it answers (then run sd_test.py).
# Never writes to the card.
from machine import Pin
import time

MISO, SCK, MOSI, CS = 19, 18, 23, 5


def miso_level():
    p = Pin(MISO, Pin.IN, Pin.PULL_UP)
    time.sleep_ms(5)
    return p.value()


def card_check():
    # SD driver init only (reads the card's size); no write to the card.
    import machine
    sd = machine.SDCard(slot=2, sck=Pin(SCK), miso=Pin(MISO), mosi=Pin(MOSI), cs=Pin(CS), freq=4000000)
    try:
        info = sd.info()
        return True, "card answers, %d MB" % (info[0] // 1048576)
    except Exception as e:
        return False, "card not answering: %r (seated? FAT32 card?)" % (e,)
    finally:
        sd.deinit()


print("Watching SD MISO (GPIO19). Reseat the card / check the MISO wire now.")
last = None
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < 300000:
    lv = miso_level()
    if lv != last:
        if lv == 0:
            print("%5.1fs  MISO STUCK LOW (0 V) - SD cannot work like this" % (time.ticks_diff(time.ticks_ms(), t0) / 1000))
        else:
            ok, why = card_check()
            print("%5.1fs  MISO free. %s%s" % (time.ticks_diff(time.ticks_ms(), t0) / 1000, why,
                                                " -> now run sd_test.py" if ok else ""))
        last = lv
    time.sleep_ms(500)
print("done (5 min).")
