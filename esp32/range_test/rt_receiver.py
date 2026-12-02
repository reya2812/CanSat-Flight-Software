# rt_receiver.py - ESP-NOW link test, RECEIVER side. Runs on the GROUND board
# (the one on the second laptop).
#
#     python3 -m mpremote connect <GROUND_PORT> run esp32/range_test/rt_receiver.py     (Ctrl-C to stop)
#     ... | tee range_log.txt        (optional: also save everything to a file)
#
# Listens for the test packets from rt_sender.py (FLIGHT board) and prints once
# a second: packets received, lost, corrupted, and signal strength (RSSI).
# Packets from any other device are ignored and counted.
#
# Standalone: no project imports. Radio only: touches no pins or sensors.
# Refuses to run on any board except GROUND.
# MACs and channel copied from esp32/config/radio_config.py: keep them in step.
import time

FLIGHT_MAC = "70:4b:ca:02:ce:30"
GROUND_MAC = "4c:c3:82:ec:c9:d8"
CHANNEL = 1
PAYLOAD_LEN = 40
MAGIC = b"RT"
PACKET_LEN = 2 + 4 + 4 + 2 + PAYLOAD_LEN + 2
QUIET_WARN_MS = 3000


def mac_bytes(s):
    return bytes(int(x, 16) for x in s.split(":"))


def mac_str(b):
    return ":".join("%02x" % x for x in b)


def filler(seq, run_id, n=PAYLOAD_LEN):
    """Must match rt_sender.filler()."""
    x = (seq * 2654435761 + run_id) & 0x7FFFFFFF
    out = bytearray(n)
    for i in range(n):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        out[i] = (x >> 16) & 0xFF
    return bytes(out)


def check_packet(msg):
    """Returns (seq, run_id) for a good packet, or a string saying why it is bad."""
    if len(msg) != PACKET_LEN:
        return "length %d" % len(msg)
    if msg[:2] != MAGIC:
        return "magic"
    if (sum(msg[:-2]) & 0xFFFF) != int.from_bytes(msg[-2:], "little"):
        return "checksum"
    seq = int.from_bytes(msg[2:6], "little")
    run_id = int.from_bytes(msg[10:12], "little")
    if msg[12:-2] != filler(seq, run_id):
        return "content"
    return seq, run_id


class Stats:
    """Counts received / lost / corrupt packets from the sequence numbers."""

    def __init__(self):
        self.run_id = None
        self.rx = self.lost = self.bad = self.dup = self.restarts = 0
        self.last_seq = None
        self.win_rx = self.win_lost = 0
        self.win_rssi = []

    def good(self, seq, run_id, rssi):
        if run_id != self.run_id:
            if self.run_id is not None:
                self.restarts += 1
            self.run_id, self.last_seq = run_id, None
        if self.last_seq is not None:
            if seq <= self.last_seq:
                self.dup += 1
                return
            gap = seq - self.last_seq - 1
            self.lost += gap
            self.win_lost += gap
        self.last_seq = seq
        self.rx += 1
        self.win_rx += 1
        if rssi is not None:
            self.win_rssi.append(rssi)

    def line(self, t_s):
        expected = self.win_rx + self.win_lost
        if self.win_rssi:
            r = "RSSI %4d dBm (min %d)" % (sum(self.win_rssi) // len(self.win_rssi), min(self.win_rssi))
        else:
            r = "RSSI    -"
        total = self.rx + self.lost
        s = "t=%4ds  last 1 s: %2d/%2d rx  %s | total rx %d, lost %d (%.1f%%), bad %d" % (
            t_s, self.win_rx, expected, r, self.rx, self.lost, 100.0 * self.lost / total if total else 0.0, self.bad)
        self.win_rx = self.win_lost = 0
        self.win_rssi = []
        return s


def main():
    import network
    import espnow
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    try:
        sta.disconnect()
    except Exception:
        pass
    own = mac_str(sta.config("mac"))
    if own != GROUND_MAC:
        print("REFUSED: this board is %s, not the GROUND board %s. Run rt_sender.py on the flight board." % (own, GROUND_MAC))
        return
    sta.config(channel=CHANNEL)
    try:
        sta.config(pm=sta.PM_NONE)
    except Exception:
        pass
    e = espnow.ESPNow()
    e.active(True)
    flight = mac_bytes(FLIGHT_MAC)
    try:
        e.add_peer(flight)
    except OSError:
        pass
    print("== ESP-NOW link test: RECEIVER (GROUND %s) listening for FLIGHT %s on channel %d ==" % (own, FLIGHT_MAC, CHANNEL))
    print("Start rt_sender.py on the flight board. Ctrl-C to stop.")
    st = Stats()
    ignored = 0
    t0 = last_print = time.ticks_ms()
    last_rx = None
    warned = False
    try:
        while True:
            host, msg = e.recv(100)
            now = time.ticks_ms()
            if msg is not None:
                if bytes(host) != flight:
                    ignored += 1
                else:
                    r = check_packet(bytes(msg))
                    if isinstance(r, str):
                        st.bad += 1
                        print("bad packet (%s)" % r)
                    else:
                        if st.run_id is not None and r[1] != st.run_id:
                            print("-- sender restarted (new run %04x) --" % r[1])
                        try:
                            rssi = e.peers_table[flight][0]
                        except Exception:
                            rssi = None
                        st.good(r[0], r[1], rssi)
                        last_rx, warned = now, False
            if time.ticks_diff(now, last_print) >= 1000:
                print(st.line(time.ticks_diff(now, t0) // 1000))
                last_print = now
            if last_rx is not None and not warned and time.ticks_diff(now, last_rx) > QUIET_WARN_MS:
                print("!! nothing received for %d s: out of range, blocked, or sender stopped" % (QUIET_WARN_MS // 1000))
                warned = True
    except KeyboardInterrupt:
        pass
    finally:
        e.active(False)
        total = st.rx + st.lost
        print("stopped: received %d, lost %d (%.1f%%), bad %d, duplicates %d, sender restarts %d, other devices %d"
              % (st.rx, st.lost, 100.0 * st.lost / total if total else 0.0, st.bad, st.dup, st.restarts, ignored))


if __name__ == "__main__":
    main()
