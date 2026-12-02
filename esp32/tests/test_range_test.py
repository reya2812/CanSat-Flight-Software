# Laptop tests for esp32/range_test/ (packet format and loss counting only).
# The radio part is NOT tested here; it only runs on the boards.
import os
import runpy
import unittest

import fakes

D = os.path.join(fakes.ESP32, "range_test")
TX = runpy.run_path(os.path.join(D, "rt_sender.py"), run_name="rt_sender")
RX = runpy.run_path(os.path.join(D, "rt_receiver.py"), run_name="rt_receiver")


class RangeTest(unittest.TestCase):
    def test_sender_packets_pass_receiver_check(self):
        for seq in (0, 1, 999, 2 ** 31):
            p = TX["make_packet"](seq, 0xBEEF, 12345)
            self.assertEqual(len(p), RX["PACKET_LEN"])
            self.assertEqual(RX["check_packet"](p), (seq, 0xBEEF))

    def test_same_settings_both_sides(self):
        for k in ("FLIGHT_MAC", "GROUND_MAC", "CHANNEL", "PAYLOAD_LEN", "MAGIC"):
            self.assertEqual(TX[k], RX[k], k)
        import radio_config
        self.assertEqual(TX["FLIGHT_MAC"], radio_config.FLIGHT_MAC)
        self.assertEqual(TX["GROUND_MAC"], radio_config.GROUND_MAC)
        self.assertEqual(TX["CHANNEL"], radio_config.ESPNOW_CHANNEL)

    def test_corruption_detected(self):
        p = bytearray(TX["make_packet"](7, 1, 0))
        self.assertEqual(RX["check_packet"](bytes(p[:-1])), "length 53")   # packets are 54 bytes
        q = bytearray(p)
        q[0] = 0
        self.assertEqual(RX["check_packet"](bytes(q)), "magic")
        q = bytearray(p)
        q[20] ^= 0xFF
        self.assertEqual(RX["check_packet"](bytes(q)), "checksum")

    def test_loss_duplicates_and_restart_counted(self):
        st = RX["Stats"]()
        for seq in (0, 1, 2, 5, 5, 6):           # 3 and 4 lost, one duplicate
            st.good(seq, 1, -50)
        self.assertEqual((st.rx, st.lost, st.dup), (5, 2, 1))
        line = st.line(1)
        self.assertIn("5/ 7 rx", line)
        self.assertIn("lost 2 (28.6%)", line)
        st.good(0, 2, -60)                        # sender restarted: no false loss
        self.assertEqual((st.lost, st.restarts), (2, 1))


if __name__ == "__main__":
    unittest.main()
