#!/usr/bin/env python3
"""wifi_upload.py - BENCH ONLY: upload and run code on an ESP32 over Wi-Fi (WebREPL).

The board must be running esp32/wifi_upload/boot.py (it prints its IP address
at power-on) and be on the same network as this laptop.

    python3 esp32/tools/wifi_upload.py <IP> put esp32/range_test/rt_sender.py        # copy a file
    python3 esp32/tools/wifi_upload.py <IP> put local.py remote_name.py
    python3 esp32/tools/wifi_upload.py <IP> run esp32/apps/sensors_test.py           # copy + run, show output
    python3 esp32/tools/wifi_upload.py <IP> exec "print(1+1)"                         # run one line
    python3 esp32/tools/wifi_upload.py <IP> ls                                        # list files on the board
    python3 esp32/tools/wifi_upload.py <IP> reset                                     # restart the board

<IP> can also be the board's name, e.g. cansat-flight.local, where the network
allows it. The WebREPL password is read from esp32/wifi_upload/wifi_secrets.py
(or give --password). Ctrl-C stops a running program on the board.

Standard library only. The WebREPL protocol here is [ASSUMPTION], recalled from
MicroPython's webrepl_cli.py: unmasked websocket frames, file transfer as a
"WA" request record followed by the data, each step answered with "WB" + status.
"""
import argparse
import base64
import os
import socket
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SECRETS = os.path.join(HERE, "..", "wifi_upload", "wifi_secrets.py")
PORT = 8266
REQ = "<2sBBQLH64s"
PUT_FILE = 1
TXT, BIN = 0x01, 0x02


class WebReplError(Exception):
    pass


class WebSocket:
    def __init__(self, sock):
        self.s = sock
        self.buf = b""

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(4096)
            if not chunk:
                raise WebReplError("connection closed by the board")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def write(self, data, frame=TXT):
        n = len(data)
        if n < 126:
            hdr = struct.pack(">BB", 0x80 | frame, n)
        else:
            hdr = struct.pack(">BBH", 0x80 | frame, 126, n)
        self.s.sendall(hdr + data)

    def read_frame(self):
        """Returns (opcode, payload)."""
        b0, b1 = self._recv_exact(2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._recv_exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if b1 & 0x80 else None
        data = self._recv_exact(n)
        if mask:
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
        return b0 & 0x0F, data

    def read_binary(self, n):
        out = b""
        while len(out) < n:
            op, data = self.read_frame()
            if op == BIN:
                out += data
            elif op == 0x08:
                raise WebReplError("connection closed by the board")
        return out


def handshake(sock, host):
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(("GET / HTTP/1.1\r\nHost: %s\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                  "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (host, key)).encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = sock.recv(1024)
        if not chunk:
            raise WebReplError("no websocket handshake reply")
        resp += chunk
    head, rest = resp.split(b"\r\n\r\n", 1)
    if b" 101 " not in head.split(b"\r\n")[0]:
        raise WebReplError("handshake refused: %r" % head[:80])
    ws = WebSocket(sock)
    ws.buf = rest
    return ws


def read_text_until(ws, marker, timeout_s=5.0):
    end = time.time() + timeout_s
    got = b""
    while marker not in got:
        if time.time() > end:
            raise WebReplError("timed out waiting for %r (got %r)" % (marker, got[-80:]))
        op, data = ws.read_frame()
        if op == TXT:
            got += data
    return got


def login(ws, password):
    read_text_until(ws, b"Password:")
    ws.write(password.encode() + b"\r")
    got = read_text_until(ws, b"\n")
    while b">>>" not in got and b"Access denied" not in got:
        got += read_text_until(ws, b"\n")
    if b"Access denied" in got:
        raise WebReplError("wrong WebREPL password")


def read_status(ws):
    sig, code = struct.unpack("<2sH", ws.read_binary(4))
    if sig != b"WB":
        raise WebReplError("unexpected reply %r" % sig)
    return code


def put_file(ws, local, remote):
    with open(local, "rb") as f:
        data = f.read()
    name = remote.encode()
    if len(name) > 64:
        raise WebReplError("remote file name longer than 64 bytes")
    rec = struct.pack(REQ, b"WA", PUT_FILE, 0, 0, len(data), len(name), name)
    ws.write(rec[:10], BIN)
    ws.write(rec[10:], BIN)
    if read_status(ws) != 0:
        raise WebReplError("board refused the upload of %s" % remote)
    for i in range(0, len(data), 1024):
        ws.write(data[i:i + 1024], BIN)
    if read_status(ws) != 0:
        raise WebReplError("upload of %s failed on the board" % remote)
    return len(data)


def run_code(ws, code, out=sys.stdout):
    """Runs code in the board's raw REPL (as mpremote does) and prints its
    output as it arrives. Ctrl-C here is forwarded to the board."""
    ws.write(b"\r\x03\x03")             # stop anything running
    time.sleep(0.2)
    ws.write(b"\x01")                     # raw REPL
    read_text_until(ws, b"raw REPL; CTRL-B to exit\r\n>")
    data = code.encode()
    for i in range(0, len(data), 256):
        ws.write(data[i:i + 256])
        time.sleep(0.01)
    ws.write(b"\x04")                     # execute
    got = read_text_until(ws, b"OK").split(b"OK", 1)[1]
    # raw REPL reply: <stdout> 0x04 <error text> 0x04 '>'
    section, err = 0, b""
    try:
        while section < 2:
            text = b""
            for c in got:
                c = bytes([c])
                if c == b"\x04":
                    section += 1
                elif section == 0:
                    text += c
                elif section == 1:
                    err += c
            if text:
                out.write(text.decode("utf-8", "replace"))
                out.flush()
            if section < 2:
                op, got = ws.read_frame()
                if op != TXT:
                    got = b""
        if err.strip():
            msg = err.decode("utf-8", "replace")
            out.write(msg if msg.endswith("\n") else msg + "\n")
    except KeyboardInterrupt:
        ws.write(b"\x03")
        out.write("\n[Ctrl-C sent to the board]\n")
        time.sleep(0.3)
    ws.write(b"\x02")                     # back to the normal REPL


def load_password(given):
    if given:
        return given
    if os.path.exists(SECRETS):
        ns = {}
        with open(SECRETS) as f:
            exec(f.read(), ns)
        if ns.get("WEBREPL_PASSWORD"):
            return ns["WEBREPL_PASSWORD"]
    raise SystemExit("no WebREPL password: create esp32/wifi_upload/wifi_secrets.py or give --password")


def connect(host, password, timeout=10):
    try:
        sock = socket.create_connection((host, PORT), timeout=timeout)
    except OSError as e:
        raise SystemExit("cannot reach %s:%d (%s). Same network? Board powered and showing "
                         "'WIFI-UPLOAD: ready'? Some university networks block device-to-device "
                         "traffic; a phone hotspot avoids that." % (host, PORT, e))
    sock.settimeout(None)
    ws = handshake(sock, host)
    login(ws, password)
    return ws


def main(argv=None):
    ap = argparse.ArgumentParser(description="BENCH ONLY: upload/run code on the ESP32 over Wi-Fi (WebREPL).")
    ap.add_argument("host", help="board IP address (printed at power-on) or name.local")
    ap.add_argument("cmd", choices=["put", "run", "exec", "ls", "reset"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--password", help="WebREPL password (default: from wifi_secrets.py)")
    a = ap.parse_args(argv)
    ws = connect(a.host, load_password(a.password))
    if a.cmd == "put":
        if not a.args:
            raise SystemExit("put needs a local file")
        local = a.args[0]
        remote = a.args[1] if len(a.args) > 1 else os.path.basename(local)
        n = put_file(ws, local, remote)
        print("uploaded %s -> :%s (%d bytes)" % (local, remote, n))
    elif a.cmd == "run":
        if not a.args:
            raise SystemExit("run needs a local file")
        local = a.args[0]
        remote = os.path.basename(local)
        put_file(ws, local, remote)
        print("uploaded %s -> :%s; running (Ctrl-C to stop) ..." % (local, remote))
        run_code(ws, "exec(open(%r).read(), {'__name__': '__main__'})" % remote)
    elif a.cmd == "exec":
        run_code(ws, " ".join(a.args))
    elif a.cmd == "ls":
        run_code(ws, "import os\nfor n in sorted(os.listdir()): print(n)")
    elif a.cmd == "reset":
        ws.write(b"import machine; machine.reset()\r")
        print("reset sent; the board restarts and rejoins Wi-Fi in a few seconds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
