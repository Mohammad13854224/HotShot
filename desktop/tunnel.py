"""The backup path to the phone, for when the phone cannot reach the computer by itself.

A VPN on the phone captures the app's outgoing connections, the local network included, but it leaves incoming
connections alone. So the computer dials the phone instead, over Wi-Fi or the hotspot (TCP 47802) or over
Bluetooth (RFCOMM), and the phone sends its HTTPS connections through that one link. TLS still runs end to end with
the pinned certificate and the pairing token; this layer only carries bytes, so it adds no trust of its own.

Link:  computer -> "HOTSHOT1 <certificate sha256> <name, %-encoded>\\n",  phone -> "OK\\n"
then frames both ways: type (1 byte), stream (4), length (4), payload. Each stream has a credit window, so one slow
download never holds up the others.
"""
import ctypes
import ipaddress
import queue
import select
import socket
import struct
import sys
import threading
import time
import uuid
from urllib.parse import quote

PORT = 47802
BT_UUID = uuid.UUID("c9a1f3b2-6e4d-4f7a-8b25-0d3e9f61a7c4")
OPEN, DATA, CLOSE, ACK, PING = 1, 2, 3, 4, 5
HEAD = struct.Struct(">BII")
CHUNK = 16384
WINDOW = 512 * 1024
END = object()


def read_exact(link, n):
    buf = bytearray()
    while len(buf) < n:
        b = link.recv(n - len(buf))
        if not b:
            raise OSError("link closed")
        buf += b
    return bytes(buf)


class Stream:
    def __init__(self, mux, sid, sock):
        self.mux, self.sid, self.sock = mux, sid, sock
        self.credit = WINDOW
        self.cv = threading.Condition()
        self.inbox = queue.Queue()
        self.done = False

    def start(self):
        threading.Thread(target=self.pump_out, daemon=True).start()
        threading.Thread(target=self.pump_in, daemon=True).start()

    def pump_out(self):
        """Local socket -> link."""
        try:
            while True:
                data = self.sock.recv(CHUNK)
                if not data:
                    break
                with self.cv:
                    while self.credit < len(data) and self.mux.alive and not self.done:
                        self.cv.wait(1)
                    if not self.mux.alive or self.done:
                        break
                    self.credit -= len(data)
                self.mux.send(DATA, self.sid, data)
        except OSError:
            pass
        self.ended()

    def pump_in(self):
        """Link -> local socket; pending bytes are written before the socket closes."""
        try:
            while True:
                data = self.inbox.get()
                if data is END:
                    break
                self.sock.sendall(data)
                self.mux.send(ACK, self.sid, struct.pack(">I", len(data)))
        except OSError:
            pass
        self.ended()
        self.done = True
        with self.cv:
            self.cv.notify_all()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def ended(self):
        if self.mux.streams.pop(self.sid, None) is not None:
            self.mux.send(CLOSE, self.sid)
        self.inbox.put(END)


class Mux:
    """One link carrying many streams. `connect` opens the local end of a stream the other side asked for."""

    def __init__(self, link, connect=None, via=""):
        self.link, self.connect, self.via = link, connect, via
        self.streams = {}
        self.wlock = threading.Lock()
        self.alive = True
        self.seen = time.monotonic()
        self.next_id = 1

    def send(self, kind, sid, payload=b""):
        try:
            with self.wlock:
                self.link.sendall(HEAD.pack(kind, sid, len(payload)) + payload)
        except OSError:
            self.close()

    def open(self, sock):
        """Carries a new local connection to the other side."""
        with self.wlock:
            sid, self.next_id = self.next_id, self.next_id + 2
        st = Stream(self, sid, sock)
        self.streams[sid] = st
        self.send(OPEN, sid)
        st.start()
        return st

    def run(self):
        threading.Thread(target=self.keepalive, daemon=True).start()
        try:
            while self.alive:
                kind, sid, n = HEAD.unpack(read_exact(self.link, HEAD.size))
                if n > 1 << 20:
                    break
                payload = read_exact(self.link, n) if n else b""
                self.seen = time.monotonic()
                st = self.streams.get(sid)
                if kind == DATA and st:
                    st.inbox.put(payload)
                elif kind == ACK and st:
                    with st.cv:
                        st.credit += struct.unpack(">I", payload)[0]
                        st.cv.notify_all()
                elif kind == CLOSE:
                    st = self.streams.pop(sid, None)
                    if st:
                        st.inbox.put(END)
                elif kind == OPEN:
                    self.accept(sid)
        except (OSError, struct.error):
            pass
        self.close()

    def accept(self, sid):
        try:
            sock = self.connect()
        except (OSError, TypeError):
            return self.send(CLOSE, sid)
        st = Stream(self, sid, sock)
        self.streams[sid] = st
        st.start()

    def keepalive(self):
        while self.alive:
            time.sleep(10)
            if time.monotonic() - self.seen > 35:
                self.close()
            else:
                self.send(PING, 0)

    def close(self):
        if not self.alive:
            return
        self.alive = False
        try:
            self.link.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.link.close()
        for st in list(self.streams.values()):
            st.inbox.put(END)
            with st.cv:
                st.cv.notify_all()
        self.streams.clear()


# ───────────────────────── reaching the phone ─────────────────────────
def handshake(sock, fp, name):
    """Returns True when the phone takes the link: it refuses a computer it is not paired with."""
    sock.settimeout(6)
    sock.sendall(f"HOTSHOT1 {fp} {quote(name, safe='')}\n".encode())
    line = b""
    while not line.endswith(b"\n") and len(line) < 64:
        b = sock.recv(1)
        if not b:
            return False
        line += b
    sock.settimeout(None)
    return line.strip() == b"OK"


def scan(hosts, port, timeout=1.2):
    """Connections to whatever among `hosts` listens on `port`, made in one batch."""
    pending, found = {}, []
    for ip in hosts:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setblocking(False)
        if s.connect_ex((ip, port)) in (0, 10035, 115, 36):     # done, or WSAEWOULDBLOCK / EINPROGRESS
            pending[s] = ip
        else:
            s.close()
    end = time.monotonic() + timeout
    while pending and time.monotonic() < end:
        socks = list(pending)[:500]
        _, ok, bad = select.select([], socks, socks, max(0.05, end - time.monotonic()))
        for s in set(ok) | set(bad):
            ip = pending.pop(s)
            if s in ok and not s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                s.setblocking(True)
                found.append(s)
            else:
                s.close()
    for s in pending:
        s.close()
    return found


def neighbours(ips):
    """Every other address in the /24 around each private address of this computer."""
    out = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if not a.is_private or a.is_loopback or a.is_link_local:
            continue
        net = ipaddress.ip_network(f"{ip}/24", strict=False)
        out += [str(h) for h in net.hosts() if str(h) != ip]
    return out


class SOCKADDR_BTH(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("family", ctypes.c_ushort), ("addr", ctypes.c_ulonglong),
                ("service", ctypes.c_ubyte * 16), ("port", ctypes.c_ulong)]


def bt_phones():
    """Bluetooth addresses of the phones paired with this computer (headsets and the like are left alone)."""
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices")
    except OSError:
        return []
    with root:
        i = 0
        while True:
            try:
                name = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, name) as k:
                    cod = int(winreg.QueryValueEx(k, "COD")[0])
                if (cod >> 8) & 0x1F == 2:
                    out.append(int(name, 16))
            except (OSError, ValueError):
                pass
    return out


def bt_connect(addr, timeout=15):
    """RFCOMM to HotShot on the phone. Windows finds the channel itself from the service id (port 0)."""
    if sys.platform != "win32" or not hasattr(socket, "AF_BLUETOOTH"):
        return None
    try:
        s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    except OSError:
        return None
    sa = SOCKADDR_BTH(socket.AF_BLUETOOTH, addr, (ctypes.c_ubyte * 16).from_buffer_copy(BT_UUID.bytes_le), 0)
    ws2 = ctypes.WinDLL("ws2_32")
    ws2.connect.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_int]
    timer = threading.Timer(timeout, s.close)
    timer.start()
    try:
        r = ws2.connect(s.fileno(), ctypes.byref(sa), ctypes.sizeof(sa))
    except (OSError, ValueError):
        r = -1
    timer.cancel()
    if r != 0:
        s.close()
        return None
    return s


class Dialer:
    """While no phone is online, keeps trying to reach one: hotspot gateway and known addresses first, then the rest
    of the local network, then paired phones over Bluetooth."""

    def __init__(self, fp, name, lan_port, wanted, hosts, subnet_ips, port=PORT, bluetooth=True):
        self.fp, self.name, self.lan_port = fp, name, lan_port
        self.wanted, self.hosts, self.subnet_ips = wanted, hosts, subnet_ips
        self.port, self.bluetooth = port, bluetooth
        self.mux = None
        self.lock = threading.Lock()
        self.bt_busy = False

    def up(self):
        return bool(self.mux and self.mux.alive)

    def local(self):
        return socket.create_connection(("127.0.0.1", self.lan_port), timeout=5)

    def adopt(self, sock, via):
        with self.lock:
            if self.up():
                sock.close()
                return
            try:
                if not handshake(sock, self.fp, self.name):
                    sock.close()
                    return
            except OSError:
                sock.close()
                return
            if via == "wifi":
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.mux = Mux(sock, self.local, via)
        threading.Thread(target=self.mux.run, daemon=True).start()

    def try_tcp(self, ips, timeout):
        for s in scan(list(dict.fromkeys(ips)), self.port, timeout):
            if self.up():
                s.close()
            else:
                self.adopt(s, "wifi")

    def try_bt(self):
        try:
            for addr in bt_phones():
                if self.up():
                    return
                s = bt_connect(addr)
                if s:
                    self.adopt(s, "bluetooth")
        finally:
            self.bt_busy = False

    def run(self):
        tick = 0
        while True:
            time.sleep(2)
            if self.up() or not self.wanted():
                tick = 0
                continue
            try:
                self.try_tcp(self.hosts(), 1.5)
                if not self.up() and tick % 10 == 0:
                    self.try_tcp(neighbours(self.subnet_ips()), 1.5)
                if not self.up() and self.bluetooth and tick % 10 == 5 and not self.bt_busy:
                    self.bt_busy = True
                    threading.Thread(target=self.try_bt, daemon=True).start()
            except Exception:       # a broken network adapter must never end the dialer
                pass
            tick += 1
