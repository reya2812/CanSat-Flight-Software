# Laptop tests for the bench wireless-upload tools: esp32/tools/wifi_upload.py
# (fake socket in place of the board) and esp32/wifi_upload/boot.py (fake
# network/webrepl modules). The real WebREPL protocol is [ASSUMPTION] until it
# runs against a board.
import io
import os
import runpy
import struct
import subprocess
import sys
import types
import unittest

import fakes

ROOT = os.path.dirname(fakes.ESP32)
W = runpy.run_path(os.path.join(fakes.ESP32, "tools", "wifi_upload.py"), run_name="wifi_upload")
BOOT = os.path.join(fakes.ESP32, "wifi_upload", "boot.py")


def frame(data, op=0x01):
    n = len(data)
    hdr = struct.pack(">BB", 0x80 | op, n) if n < 126 else struct.pack(">BBH", 0x80 | op, 126, n)
    return hdr + data


class FakeSock:
    """Plays back scripted board frames; records everything sent."""

    def __init__(self, incoming):
        self.incoming = incoming
        self.sent = b""

    def recv(self, n):
        out, self.incoming = self.incoming[:n], self.incoming[n:]
        return out

    def sendall(self, data):
        self.sent += data


def sent_frames(raw):
    out = []
    ws = W["WebSocket"](FakeSock(raw))
    while ws.s.incoming or ws.buf:
        out.append(ws.read_frame())
    return out


class WifiUpload(unittest.TestCase):
    def test_frames_round_trip_short_and_long(self):
        for n in (0, 5, 125, 126, 1024):
            sock = FakeSock(b"")
            W["WebSocket"](sock).write(b"x" * n, W["BIN"])
            self.assertEqual(sent_frames(sock.sent), [(0x02, b"x" * n)])

    def test_login_ok_and_wrong_password(self):
        ws = W["WebSocket"](FakeSock(frame(b"Password: ") + frame(b"\r\nWebREPL connected\r\n>>> ")))
        W["login"](ws, "cansat1")
        self.assertEqual(sent_frames(ws.s.sent), [(0x01, b"cansat1\r")])
        ws = W["WebSocket"](FakeSock(frame(b"Password: ") + frame(b"\r\nAccess denied\r\n")))
        with self.assertRaises(W["WebReplError"]):
            W["login"](ws, "nope")

    def test_put_file_sends_request_then_data(self):
        path = os.path.join(fakes.ESP32, "range_test", "rt_sender.py")
        with open(path, "rb") as f:
            data = f.read()
        ok = frame(b"WB\x00\x00", 0x02)
        ws = W["WebSocket"](FakeSock(ok + ok))
        self.assertEqual(W["put_file"](ws, path, "rt_sender.py"), len(data))
        fr = sent_frames(ws.s.sent)
        rec = fr[0][1] + fr[1][1]
        sig, op, _, _, size, nlen, name = struct.unpack(W["REQ"], rec)
        self.assertEqual((sig, op, size, name[:nlen]), (b"WA", 1, len(data), b"rt_sender.py"))
        self.assertEqual(b"".join(d for _, d in fr[2:]), data)

    def test_put_file_refused(self):
        ws = W["WebSocket"](FakeSock(frame(b"WB\x01\x00", 0x02)))
        with self.assertRaises(W["WebReplError"]):
            W["put_file"](ws, BOOT, "boot.py")

    def test_run_code_prints_output_and_error(self):
        board = (frame(b"raw REPL; CTRL-B to exit\r\n>") + frame(b"OK") + frame(b"hello\r\n") +
                 frame(b"world\r\n\x04Traceback: boom\r\n\x04>"))
        ws = W["WebSocket"](FakeSock(board))
        out = io.StringIO()
        W["run_code"](ws, "print('hello')", out)
        self.assertEqual(out.getvalue(), "hello\r\nworld\r\nTraceback: boom\r\n")
        sent = sent_frames(ws.s.sent)
        self.assertIn((0x01, b"\x01"), sent)
        self.assertIn((0x01, b"print('hello')"), sent)
        self.assertEqual(sent[-1], (0x01, b"\x02"))

    def test_secrets_file_is_gitignored_and_never_tracked(self):
        r = subprocess.run(["git", "check-ignore", "esp32/wifi_upload/wifi_secrets.py"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, "wifi_secrets.py must be in .gitignore")
        r = subprocess.run(["git", "ls-files", "esp32/wifi_upload/wifi_secrets.py"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "")


class BootPy(unittest.TestCase):
    def run_boot(self, secrets=True, connects=True):
        log = []
        net = types.ModuleType("network")
        net.STA_IF = 0
        net.hostname = lambda h: log.append(("hostname", h))

        class WLAN:
            def __init__(self, i):
                self.up = False

            def active(self, v=None):
                log.append(("active", v))

            def isconnected(self):
                return self.up

            def connect(self, ssid, pw):
                log.append(("connect", ssid))
                self.up = connects

            def disconnect(self):
                log.append(("disconnect",))

            def status(self):
                return 201

            def ifconfig(self):
                return ("10.0.0.7", "", "", "")

            def config(self, k):
                return 6
        net.WLAN = WLAN
        wr = types.ModuleType("webrepl")
        wr.start = lambda password=None: log.append(("webrepl", password))
        t = types.ModuleType("time")
        t.ticks_ms = lambda: 0
        t.ticks_diff = lambda a, b: 20000
        t.sleep_ms = lambda ms: None
        mods = {"network": net, "webrepl": wr, "time": t}
        if secrets:
            s = types.ModuleType("wifi_secrets")
            s.WIFI_SSID, s.WIFI_PASSWORD, s.WEBREPL_PASSWORD, s.HOSTNAME = "Uni", "pw", "cansat1", "cansat-flight"
            mods["wifi_secrets"] = s
        saved = {k: sys.modules.get(k) for k in list(mods) + ["wifi_secrets"]}
        sys.modules.update(mods)
        if not secrets:
            sys.modules["wifi_secrets"] = None       # import fails
        out = io.StringIO()
        try:
            sys.stdout, real = out, sys.stdout
            runpy.run_path(BOOT, run_name="boot")
        finally:
            sys.stdout = real
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        return log, out.getvalue()

    def test_connects_and_starts_webrepl(self):
        log, text = self.run_boot()
        self.assertIn(("connect", "Uni"), log)
        self.assertIn(("webrepl", "cansat1"), log)
        self.assertIn("ready at 10.0.0.7", text)

    def test_no_secrets_or_no_wifi_is_harmless(self):
        log, text = self.run_boot(secrets=False)
        self.assertEqual(log, [])
        self.assertIn("no wifi_secrets.py", text)
        log, text = self.run_boot(connects=False)
        self.assertNotIn("webrepl", [e[0] for e in log])
        self.assertIn("could not join 'Uni'", text)

    def test_boot_touches_no_pins(self):
        with open(BOOT) as f:
            src = f.read()
        for tok in ("Pin", "PWM", "I2C", "SPI", "machine"):
            self.assertNotIn(tok, src)


if __name__ == "__main__":
    unittest.main()
