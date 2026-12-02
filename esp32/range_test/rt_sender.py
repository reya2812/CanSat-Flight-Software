# rt_sender.py - ESP-NOW link test, SENDER side. Runs on the FLIGHT board.
#
#     python3 -m mpremote connect <FLIGHT_PORT> run esp32/range_test/rt_sender.py     (Ctrl-C to stop)
#
# Sends test packets (pseudo-random filler, NO sensor data) to the GROUND board
# 10 times a second and prints, once a second, how many the radio confirmed as
# delivered (ESP-NOW's own link-level acknowledgement). Run rt_receiver.py on
# the ground board to see what actually arrives.
#
# Standalone: no project imports, so `mpremote run` works with nothing else on
# the board. It touches no pins and no sensors: radio only. Refuses to run on
# any board except FLIGHT.
# MACs and channel copied from esp32/config/radio_config.py: keep them in step.
import time

FLIGHT_MAC = "70:4b:ca:02:ce:30"
GROUND_MAC = "4c:c3:82:ec:c9:d8"
CHANNEL = 1
PERIOD_MS = 100          # 10 packets per second
PAYLOAD_LEN = 40
MAGIC = b"RT"


def mac_bytes(s):
    return bytes(int(x, 16) for x in s.split(":"))


def mac_str(b):
    return ":".join("%02x" % x for x in b)


def filler(seq, run_id, n=PAYLOAD_LEN):
    """Pseudo-random bytes the receiver can regenerate from seq and run_id to check the content."""
    x = (seq * 2654435761 + run_id) & 0x7FFFFFFF
    out = bytearray(n)
    for i in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        out[i] = (x >> 16) & 0xFF
    return bytes(out)


def sum16(b):
    return sum(b) & 0xFFFF


def make_packet(seq, run_id, t_ms):
    body = MAGIC + seq.to_bytes(4, "little") + (t_ms & 0xFFFFFFFF).to_bytes(4, "little") + \
        run_id.to_bytes(2, "little") + filler(seq, run_id)
    return body + sum16(body).to_bytes(2, "little")


def main():
    import network
    import espnow
    import os
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    try:
        sta.disconnect()
    except Exception:
        pass
    own = mac_str(sta.config("mac"))
    if own != FLIGHT_MAC:
        print("REFUSED: this board is %s, not the FLIGHT board %s. Run rt_receiver.py on the ground board." % (own, FLIGHT_MAC))
        return
    sta.config(channel=CHANNEL)
    try:
        sta.config(pm=sta.PM_NONE)
    except Exception:
        pass
    e = espnow.ESPNow()
    e.active(True)
    peer = mac_bytes(GROUND_MAC)
    try:
        e.add_peer(peer)
    except OSError:
        pass
    run_id = int.from_bytes(os.urandom(2), "little")
    print("== ESP-NOW link test: SENDER (FLIGHT %s) -> GROUND %s, channel %d, %d packets/s, %d bytes each, run %04x =="
          % (own, GROUND_MAC, CHANNEL, 1000 // PERIOD_MS, len(make_packet(0, 0, 0)), run_id))
    print("Test packets only: no sensor data. Ctrl-C to stop.")
    seq = sent = delivered = 0
    win_sent = win_ok = 0
    t0 = last = time.ticks_ms()
    try:
        while True:
            now = time.ticks_ms()
            try:
                ok = e.send(peer, make_packet(seq, run_id, time.ticks_diff(now, t0)), True)   # True: wait for the link-level ACK
            except OSError as ex:
                ok = False
                print("send error: %r" % (ex,))
            sent += 1
            win_sent += 1
            if ok:
                delivered += 1
                win_ok += 1
            seq += 1
            if time.ticks_diff(now, last) >= 1000:
                print("t=%4ds  last 1 s: %2d/%2d delivered | total sent %d, delivered %d (%.1f%%)"
                      % (time.ticks_diff(now, t0) // 1000, win_ok, win_sent, sent, delivered, 100.0 * delivered / sent))
                win_sent = win_ok = 0
                last = now
            wait = PERIOD_MS - time.ticks_diff(time.ticks_ms(), now)
            if wait > 0:
                time.sleep_ms(wait)
    except KeyboardInterrupt:
        pass
    finally:
        e.active(False)
        print("stopped: sent %d, delivered %d (%.1f%%)" % (sent, delivered, 100.0 * delivered / max(sent, 1)))


if __name__ == "__main__":
    main()
