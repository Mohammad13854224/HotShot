"""End-to-end test of the server as the phone sees it: real TLS, pairing, resume, range, live events, speed.

Run:  python tests/test_server.py
"""
import hashlib, hmac, http.client, json, os, re, secrets, shutil, socket, ssl, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "desktop"))
import hotshot
import tunnel

LOCAL, LAN, TUNNEL = 47899, 47900, 47902
tmp = tempfile.mkdtemp(prefix="hotshot-test-")
ok_count = 0
EVENTS = []     # the phone's open event streams; closing them is the phone going offline


def check(cond, what):
    global ok_count
    if not cond:
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title=test::{what}")
        raise SystemExit(f"FAILED: {what}")
    ok_count += 1
    print("  ok ", what)


class Local:
    def __init__(self, url):
        self.cookie = None
        c = http.client.HTTPConnection("127.0.0.1", LOCAL)
        c.request("GET", url[url.index("/?"):])
        r = c.getresponse()
        r.read()
        check(r.status == 303, "launch link sets the local session")
        self.cookie = r.getheader("Set-Cookie").split(";")[0]

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", LOCAL)
        h = {"Cookie": self.cookie, **(headers or {})}
        c.request(method, path, json.dumps(body) if isinstance(body, dict) else body, h)
        r = c.getresponse()
        data = r.read()
        return r.status, (json.loads(data) if data[:1] in (b"{", b"[") else data)


class Phone:
    def __init__(self, token=None):
        self.token = token
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def conn(self):
        return http.client.HTTPSConnection("127.0.0.1", LAN, context=self.ctx, timeout=30)

    def fingerprint(self):
        with socket.create_connection(("127.0.0.1", LAN)) as s, self.ctx.wrap_socket(s) as t:
            return hashlib.sha256(t.getpeercert(True)).hexdigest()

    def call(self, method, path, body=None, headers=None):
        c = self.conn()
        h = dict(headers or {})
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        c.request(method, path, json.dumps(body) if isinstance(body, dict) else body, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if data[:1] in (b"{", b"[") else data)


def files_in(folder):
    return [n for n in os.listdir(folder) if not n.startswith(hotshot.CHAT_FILE)]


def soon(test, seconds=8):
    """Slow machines deliver events and write files later; a fixed sleep would make the checks flaky."""
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(.05)
    return bool(test())


def hotshot_thumb(fid):
    return os.path.join(tmp, "data", "thumbs", fid + ".jpg")


def check_translations():
    """Every string the page shows must exist in English, or that screen would fall back to Persian."""
    print("translations")
    web = os.path.join(ROOT, "desktop", "web")
    with open(os.path.join(web, "app.js"), encoding="utf-8") as f:
        js = f.read()
    with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
        page = f.read()
    block = re.search(r"const EN=(\{.*?\n\});", js, re.S)
    en = json.loads(block.group(1))
    keys = set(re.findall(r"tr\('([^'\n]*)'", js))
    keys |= set(re.findall(r'(?:aria-label|title|placeholder)="([^"]*[؀-ۿ][^"]*)"', page))
    keys |= set(re.findall(r"data-t>([^<]+)<", page))
    missing = keys - set(en)
    check(not missing, f"all {len(keys)} strings have English {sorted(missing)[:5]}")
    persian = [v for v in en.values() if re.search(r"[؀-ۿ]", v)]
    check(not persian, f"no Persian left in the English text {persian[:3]}")
    glued = re.findall(r"\b\w+tr\('", js)
    check(not glued, f"tr() is a call of its own, not glued to a keyword {glued[:3]}")
    rest = js.replace(block.group(0), "")
    bare = [b for b in re.findall(r"(?<!tr\()'[^'\n]*[؀-ۿ][^'\n]*'", rest) if "فارسی" not in b]
    check(not bare, f"no untranslated literals {bare[:3]}")


def main():
    check_translations()
    env = dict(os.environ, PYTHONUTF8="1")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "desktop", "hotshot.py"), "--no-window",
                             "--data", os.path.join(tmp, "data"), "--local-port", str(LOCAL), "--lan-port", str(LAN),
                             "--tunnel-port", str(TUNNEL), "--tunnel-hosts", "127.0.0.1", "--no-bluetooth"],
                            stdout=subprocess.PIPE, text=True, env=env)
    try:
        url = proc.stdout.readline().strip()
        run(url)
        print(f"\nall {ok_count} checks passed")
    finally:
        proc.kill()
        time.sleep(.3)
        shutil.rmtree(tmp, ignore_errors=True)


def run(url):
    desk = Local(url)
    phone = Phone()
    print("security")
    check(phone.call("GET", "/api/state")[0] == 401, "phone without a token is refused")
    check(phone.call("GET", "/")[0] == 401, "the page itself needs a token")
    check(Phone("x" * 40).call("GET", "/api/state")[0] == 401, "a made-up token is refused")
    c = http.client.HTTPConnection("127.0.0.1", LOCAL)
    c.request("GET", "/api/state")
    check(c.getresponse().status == 401, "local port without the launch cookie is refused")
    st, _ = desk.call("GET", "/api/state", headers={"Host": "evil.example"})
    check(st == 403, "DNS rebinding Host is refused")
    st, _ = desk.call("POST", "/api/chats", {"name": "x"}, {"Origin": "http://evil.example"})
    check(st == 403, "cross-site POST is refused")

    print("pairing")
    code = desk.call("GET", "/api/local/pair")[1]["code"]
    fp = phone.fingerprint()
    key = hotshot.pair_key(code, fp)
    nonce = secrets.token_hex(16)
    wrong = hotshot.pair_key("00000000" if code != "00000000" else "11111111", fp)
    st, _ = phone.call("POST", "/api/pair", {"nonce": nonce, "proof": hotshot.pair_mac(wrong, "client", nonce, fp)})
    check(st == 403, "wrong code is refused")
    forged = hotshot.pair_key(code, "ab" * 32)  # right code, but the proof is bound to another certificate
    st, _ = phone.call("POST", "/api/pair", {"nonce": nonce, "proof": hotshot.pair_mac(forged, "client", nonce, "ab" * 32)})
    check(st == 403, "a certificate swapped in the middle is detected")
    st, r = phone.call("POST", "/api/pair", {"nonce": nonce, "device": "گوشی تست",
                                             "proof": hotshot.pair_mac(key, "client", nonce, fp)})
    check(st == 200 and r["proof"] == hotshot.pair_mac(key, "server", nonce, fp), "right code pairs, server proves itself")
    phone.token = r["token"]
    check(phone.call("GET", "/api/state")[0] == 200, "token works")
    st, _ = Phone().call("POST", "/api/pair", {"nonce": nonce, "proof": hotshot.pair_mac(key, "client", nonce, fp)})
    check(st == 403, "a code works only once")

    print("chats")
    folder = os.path.join(tmp, "chat files")
    st, chat = desk.call("POST", "/api/chats", {"name": "کار", "folder": folder})
    check(st == 200 and chat["folder"] == folder and chat["folderSet"], "chat keeps its name and folder")
    st, c2 = phone.call("POST", "/api/chats", {"name": "از گوشی", "folder": "C:\\Windows"})
    check(st == 200 and not c2["folderSet"] and "Windows" not in c2["folder"], "phone cannot pick a laptop path")
    check(c2["folder"] == "", "a chat from the phone has no laptop folder until one is chosen")
    st, _ = phone.call("PATCH", f"/api/chats/{chat['id']}", {"folder": "C:\\Windows"})
    check(st == 403, "phone cannot move a chat's folder")
    check(phone.call("GET", "/api/local/pair")[0] == 403, "phone cannot read the pairing code")

    print("live events")
    got = []
    ready = threading.Event()

    def listen():
        c = phone.conn()
        c.connect()
        EVENTS.append(c.sock)
        c.request("GET", "/api/events", headers={"Authorization": "Bearer " + phone.token})
        r = c.getresponse()
        ready.set()
        while True:
            line = r.readline()
            if not line:
                return
            if line.startswith(b"data: "):
                got.append((time.perf_counter(), json.loads(line[6:])))

    threading.Thread(target=listen, daemon=True).start()
    ready.wait(5)
    time.sleep(.3)
    t0 = time.perf_counter()
    desk.call("POST", f"/api/chats/{chat['id']}/messages", {"text": "سلام"})
    for _ in range(100):
        if any(e["t"] == "msg" for _, e in got):
            break
        time.sleep(.01)
    hit = [(t, e) for t, e in got if e["t"] == "msg"]
    check(bool(hit), "phone gets a new message without asking")
    print(f"       delivered in {(hit[0][0] - t0) * 1000:.0f} ms")
    check(hit[0][1]["msg"]["sender"]["id"] == "desktop", "sender comes from the session, not the client")

    print("files")
    data = os.urandom(5 << 20)
    st, f = phone.call("POST", "/api/files", {"chat": chat["id"], "name": "../..\\CON:ev<il>.jpg", "size": len(data), "mime": "image/jpeg"})
    fid = f["id"]
    st, r = phone.call("PUT", f"/api/files/{fid}/data?offset=0", data[:1 << 20])
    check(st == 200 and r["received"] == 1 << 20, "first part stored")
    st, r = phone.call("PUT", f"/api/files/{fid}/data?offset=999", b"xx")
    check(st == 409 and r["received"] == 1 << 20, "wrong offset tells the client where to resume")
    check(phone.call("POST", f"/api/files/{fid}/done")[0] == 400, "incomplete file cannot be finished")
    st, r = phone.call("GET", f"/api/files/{fid}/status")
    check(r["received"] == 1 << 20, "status reports resume point")
    phone.call("PUT", f"/api/files/{fid}/data?offset={1 << 20}", data[1 << 20:])
    check(phone.call("POST", f"/api/files/{fid}/done")[0] == 200, "resumed upload finishes")
    st, ev = phone.call("POST", f"/api/chats/{chat['id']}/messages", {"text": "عکس", "files": [fid]})
    sent = ev["msg"]["files"][0]
    names = files_in(folder)
    check(len(names) == 1 and ".." not in names[0] and ":" not in names[0], f"name made safe, inside the folder: {names}")
    with open(os.path.join(folder, names[0]), "rb") as fh:
        check(hashlib.sha256(fh.read()).digest() == hashlib.sha256(data).digest(), "bytes on disk are identical")
    st, body = phone.call("GET", f"/api/files/{fid}", headers={"Range": "bytes=100-199"})
    check(st == 206 and body == data[100:200], "range request (seek/resume) works")
    check(sent["got"], "phone → laptop counts as delivered at once")

    st, f2 = desk.call("POST", "/api/files", {"chat": chat["id"], "name": names[0], "size": 3})
    desk.call("PUT", f"/api/files/{f2['id']}/data?offset=0", b"abc")
    desk.call("POST", f"/api/files/{f2['id']}/done")
    st, ev = desk.call("POST", f"/api/chats/{chat['id']}/messages", {"files": [f2["id"]]})
    check(len(files_in(folder)) == 2, "same name does not overwrite")
    check(not ev["msg"]["files"][0]["got"], "laptop → phone waits for delivery")
    phone.call("POST", f"/api/files/{f2['id']}/got")
    time.sleep(.1)
    check(any(e["t"] == "got" for _, e in got), "delivery tick reaches both sides")
    st, r = desk.call("GET", "/api/search?q=" + "%D8%B9%DA%A9%D8%B3")
    check(len(r["results"]) == 1, "search finds the message")

    print("keep-alive")
    c = phone.conn()
    auth = {"Authorization": "Bearer " + phone.token, "Content-Type": "application/json"}
    c.request("POST", f"/api/files/{'0' * 16}/done", "{}", auth)
    c.getresponse().read()
    c = phone.conn()
    for _ in range(2):      # a body the route ignores must not leak into the next request
        c.request("POST", f"/api/files/{f2['id']}/got", "{}", auth)
        r = c.getresponse()
        r.read()
        check(r.status == 200, "ignored request body does not break the connection")

    print("delete")
    mid = ev["msg"]["id"]
    desk.call("DELETE", f"/api/chats/{chat['id']}/messages/{mid}")
    check(len(files_in(folder)) == 2, "deleting a message keeps the file unless asked")
    mid0 = [m for m in desk.call("GET", f"/api/chats/{chat['id']}/messages")[1]["messages"] if m["files"]][0]["id"]
    desk.call("DELETE", f"/api/chats/{chat['id']}/messages/{mid0}?files=1")
    check(len(files_in(folder)) == 1, "asked to, it deletes the file too")

    print("held files")
    data = os.urandom(300000)

    def hold(chat_id, can=True):
        st, f = phone.call("POST", "/api/files", {"chat": chat_id, "name": "held.jpg", "size": len(data), "mime": "image/jpeg", "canHold": can})
        return f

    f = hold(chat["id"])
    check(not f["hold"], "with automatic receiving on, the laptop takes the file")
    phone.call("DELETE", f"/api/files/{f['id']}")
    st, s2 = desk.call("PATCH", f"/api/chats/{chat['id']}", {"autoPc": False})
    check(st == 200 and not s2["autoPc"] and s2["auto"], "the computer's switch is separate from the phone's")
    f = hold(chat["id"], can=False)
    check(not f["hold"], "a file the phone cannot reopen later still goes at once")
    phone.call("DELETE", f"/api/files/{f['id']}")
    f = hold(chat["id"])
    hid = f["id"]
    check(f["hold"], "automatic receiving off: the phone keeps the file")
    before = set(files_in(folder))
    st, r = phone.call("PUT", f"/api/files/{hid}/data?offset=0", b"xx")
    check(st == 400, "a held file takes no bytes until the laptop asks")
    phone.call("PUT", f"/api/files/{hid}/thumb", b"\xff\xd8thumb")
    check(phone.call("POST", f"/api/files/{hid}/done")[0] == 200, "only the thumbnail travels")
    st, ev = phone.call("POST", f"/api/chats/{chat['id']}/messages", {"files": [hid]})
    held = ev["msg"]["files"][0]
    check(held["held"] and not held["gone"] and not held["got"] and held["thumb"], "the message shows the file as waiting")
    check(set(files_in(folder)) == before, "nothing was written to the laptop")
    check(desk.call("GET", f"/api/files/{hid}")[0] == 404, "the bytes really are not there yet")
    st, _ = phone.call("POST", f"/api/local/fetch/{hid}")
    check(st == 403, "only the laptop's window can ask for a held file")
    st, r = desk.call("POST", f"/api/local/fetch/{hid}")
    check(st == 200, "the laptop asks for the file")
    check(soon(lambda: any(e["t"] == "fetch" and e["id"] == hid for _, e in got)), "the phone is told to send it")
    desk.call("POST", f"/api/local/fetch/{hid}/stop")
    check(soon(lambda: any(e["t"] == "fetchstop" for _, e in got) and any(e["t"] == "fetchend" for _, e in got)), "the laptop can stop it")
    check(desk.call("GET", f"/api/chats/{chat['id']}/messages")[1]["messages"][-1]["files"][0]["held"], "stopping keeps the message")
    check(os.path.exists(hotshot_thumb(hid)), "stopping keeps the thumbnail")
    desk.call("POST", f"/api/local/fetch/{hid}")
    phone.call("POST", f"/api/files/{hid}/failed")
    check(soon(lambda: any(e["t"] == "fetchend" and e.get("failed") for _, e in got)), "a phone that lost the file says so")
    desk.call("POST", f"/api/local/fetch/{hid}")
    phone.call("PUT", f"/api/files/{hid}/data?offset=0", data[:1000])
    check(phone.call("GET", f"/api/files/{hid}/status")[1]["received"] == 1000, "the transfer can resume")
    phone.call("PUT", f"/api/files/{hid}/data?offset=1000", data[1000:])
    check(phone.call("POST", f"/api/files/{hid}/done")[0] == 200, "the phone finishes")
    soon(lambda: any(e["t"] == "file" and e["file"]["id"] == hid for _, e in got))
    fin = [e for _, e in got if e["t"] == "file" and e["file"]["id"] == hid]
    check(fin and not fin[0]["file"]["held"] and fin[0]["file"]["got"], "both sides learn the file has arrived")
    st, body = desk.call("GET", f"/api/files/{hid}")
    check(st == 200 and body == data, "the laptop has the exact bytes")
    desk.call("PATCH", f"/api/chats/{chat['id']}", {"autoPc": True})

    print("chat folder")
    f = phone.call("POST", "/api/files", {"chat": c2["id"], "name": "a.jpg", "size": 3, "canHold": True})[1]
    check(f["hold"], "a chat with no laptop folder keeps files on the phone")
    phone.call("POST", f"/api/files/{f['id']}/done")
    phone.call("POST", f"/api/chats/{c2['id']}/messages", {"text": "از گوشی", "files": [f["id"]]})
    check(desk.call("POST", f"/api/local/fetch/{f['id']}")[0] == 409, "no fetching before a folder is chosen")
    history = os.path.join(folder, hotshot.CHAT_FILE)
    check(soon(lambda: os.path.exists(history)), "the history file is written")
    time.sleep(2.5)     # let the latest change land too
    with open(history, encoding="utf-8") as fh:
        saved = json.load(fh)
    check(saved["app"] == "HotShot" and any(m["text"] == "سلام" for m in saved["messages"]), "the chat's folder holds its history")
    check(phone.call("GET", f"/api/chats/{chat['id']}/export")[1]["name"] == saved["name"], "the phone can read the same history")
    folder2 = os.path.join(tmp, "from phone")
    st, s2 = desk.call("PATCH", f"/api/chats/{c2['id']}", {"folder": folder2})
    check(st == 200 and s2["folderSet"], "choosing a folder opens the chat")
    check(soon(lambda: os.path.exists(os.path.join(folder2, hotshot.CHAT_FILE))), "the history file appears in the chosen folder")
    st, c3 = desk.call("POST", "/api/chats", {"name": "برگشته", "folder": folder})
    rows = desk.call("GET", f"/api/chats/{c3['id']}/messages?limit=200")[1]["messages"]
    check(c3["count"] == len(saved["messages"]) and rows[0]["text"] == saved["messages"][0]["text"], "a folder with a history brings it back")
    with_file = [m for m in rows if m["files"] and not m["files"][0]["gone"]]
    check(bool(with_file), "restored messages find their files in the folder")
    time.sleep(2.5)     # the restored chat's own write is out of the way
    desk.call("DELETE", f"/api/chats/{c3['id']}")
    check(not os.path.exists(history), "deleting a chat removes its history file")
    desk.call("PATCH", f"/api/chats/{chat['id']}", {"pinned": False})
    check(soon(lambda: os.path.exists(history)), "the remaining chat writes its history again")

    print("speed (loopback: shows the program's own ceiling, not Wi-Fi)")
    size = 512 << 20
    block = os.urandom(1 << 20)
    st, f = phone.call("POST", "/api/files", {"chat": chat["id"], "name": "big.bin", "size": size})
    c = phone.conn()
    t0 = time.perf_counter()
    c.putrequest("PUT", f"/api/files/{f['id']}/data?offset=0")
    c.putheader("Authorization", "Bearer " + phone.token)
    c.putheader("Content-Length", str(size))
    c.endheaders()
    for _ in range(size >> 20):
        c.send(block)
    r = c.getresponse()
    r.read()
    up = size / (1 << 20) / (time.perf_counter() - t0)
    check(r.status == 200, f"upload over TLS: {up:.0f} MB/s")
    phone.call("POST", f"/api/files/{f['id']}/done")
    phone.call("POST", f"/api/chats/{chat['id']}/messages", {"files": [f["id"]]})
    c = phone.conn()
    t0 = time.perf_counter()
    c.request("GET", f"/api/files/{f['id']}", headers={"Authorization": "Bearer " + phone.token})
    r = c.getresponse()
    n = 0
    while True:
        b = r.read(1 << 20)
        if not b:
            break
        n += len(b)
    down = n / (1 << 20) / (time.perf_counter() - t0)
    check(n == size, f"download over TLS: {down:.0f} MB/s")

    print("link from the computer (the phone's VPN blocks its own way out)")
    check_link(phone, chat, f, block)


def check_link(phone, chat, f, block):
    """Plays the phone's side of tunnel.py: takes the computer's call, then sends its HTTPS through it."""
    for c in EVENTS:
        try:
            c.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    srv = socket.create_server(("127.0.0.1", TUNNEL))
    srv.settimeout(40)     # the server notices the phone is gone at its next ping
    try:
        link, _ = srv.accept()
    except OSError:
        return check(False, "the computer dials the phone when it is not online")
    finally:
        srv.close()
    link.settimeout(5)
    hello = b""
    while not hello.endswith(b"\n"):
        hello += link.recv(1)
    parts = hello.decode().split()
    check(parts[:2] == ["HOTSHOT1", phone.fingerprint()], "the computer dials the phone and names its certificate")
    link.sendall(b"OK\n")
    link.settimeout(None)
    mux = tunnel.Mux(link)
    threading.Thread(target=mux.run, daemon=True).start()
    local = socket.create_server(("127.0.0.1", 0))
    port = local.getsockname()[1]

    def carry():
        while True:
            try:
                s, _ = local.accept()
            except OSError:
                return
            mux.open(s)
    threading.Thread(target=carry, daemon=True).start()

    def conn():
        return http.client.HTTPSConnection("127.0.0.1", port, context=phone.ctx, timeout=30)
    auth = {"Authorization": "Bearer " + phone.token}
    c = conn()
    c.request("GET", "/api/state", headers=auth)
    r = c.getresponse()
    r.read()
    check(r.status == 200, "TLS and the token work through the link")
    c = conn()
    c.request("POST", f"/api/chats/{chat['id']}/messages", json.dumps({"text": "از راه تونل"}),
              dict(auth, **{"Content-Type": "application/json"}))
    r = c.getresponse()
    r.read()
    check(r.status == 200, "a message goes through the link")
    size = 8 << 20
    t0 = time.perf_counter()
    results = []

    def fetch(start):
        cc = conn()
        cc.request("GET", f"/api/files/{f['id']}", headers=dict(auth, Range=f"bytes={start}-{start + size - 1}"))
        rr = cc.getresponse()
        results.append(rr.read())
    ts = [threading.Thread(target=fetch, args=(i << 20,)) for i in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    rate = 3 * size / (1 << 20) / (time.perf_counter() - t0)
    check(len(results) == 3 and all(b == block * 8 for b in results), f"three downloads at once through the link: {rate:.0f} MB/s")
    mux.close()
    local.close()



if __name__ == "__main__":
    main()
