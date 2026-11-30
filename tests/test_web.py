import fcntl
import http.client
import json
import os
import re
import socket
import stat
import threading
import time

import pytest

import checks
import headless
import tui
import web

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILmQJt3PgSnPV+ASY6vmuMNI7HeIVzKCuIcWpTuzs7lV me@pc"
DISK = {"path": "/dev/vdz", "size": 64 * 1024 ** 3, "label": "Test disk 68.7 GB"}
CODE = "4821-0937"
CLAIM = "ABCDEFGHJKLM"


def cfg(**kw):
    c = {"disk": DISK["path"], "hostname": "box", "username": "kiri", "password": "hunter22",
         "ssh_keys": [KEY], "timezone": "UTC", "keymap": "us"}
    c.update(kw)
    return c


class FakeJob:
    def __init__(self):
        self.started = []
        self.state = {"running": False, "done": False, "error": "", "detail": "", "status": "", "progress": 0.0,
                      "log": []}

    def snapshot(self):
        return dict(self.state)

    def start(self, c, on_event=None):
        self.started.append(c)
        self.state["running"] = True


class FakeTimer:
    def __init__(self, delay, fn):
        self.fn = fn

    def start(self):
        self.fn()


class Client:
    def __init__(self, port):
        self.port = port
        self.cookie = ""

    def req(self, method, path, body=None, headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        h = {}
        if body is not None or raw is not None:
            h = {"Content-Type": "application/json", "X-Fiordland": "1"}
        if self.cookie:
            h["Cookie"] = f"{web.COOKIE}={self.cookie}"
        h.update(headers or {})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        text = r.read()
        set_cookie = r.getheader("Set-Cookie") or ""
        m = re.match(rf"{web.COOKIE}=([^;]+)", set_cookie)
        if m:
            self.cookie = m.group(1)
        c.close()
        try:
            j = json.loads(text)
        except ValueError:
            j = text
        return r.status, j, set_cookie

    def claim(self, code=""):
        return self.req("POST", "/api/claim", {"code": code} if code else {})


class Server4(web.Server):
    address_family = socket.AF_INET


@pytest.fixture
def srv(monkeypatch, tmp_path):
    calls = {"reboot": [], "cancel": [], "online": True}
    monkeypatch.setattr(headless, "LOCK", str(tmp_path / "install.lock"))
    monkeypatch.setattr(headless, "CODE_FILE", str(tmp_path / "install.code"))
    monkeypatch.setattr(headless, "disks", lambda: [dict(DISK)])
    monkeypatch.setattr(headless, "timezones", lambda: ["UTC"])
    monkeypatch.setattr(headless, "guess_timezone", lambda: "UTC")
    monkeypatch.setattr(headless, "online", lambda: calls["online"])
    monkeypatch.setattr(headless, "addresses", lambda: ["192.168.1.20"])
    monkeypatch.setattr(headless, "reinstall_source", lambda: ("1b2c3d4e-aaaa", "/@/var/lib/fiordland/x.iso"))
    monkeypatch.setattr(headless, "cancel_reinstall", lambda: calls["cancel"].append(True))
    monkeypatch.setattr(checks, "check_target", lambda disk, size=0, run=None: None)
    monkeypatch.setattr(web.threading, "Timer", FakeTimer)
    monkeypatch.setattr(web.subprocess, "run",
                        lambda cmd, *a, **k: calls["reboot"].append(cmd) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(headless.Install, "run", lambda self, c, on_event=None: None)
    monkeypatch.setattr(web, "JOB", FakeJob())
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE))
    monkeypatch.setattr(web, "REBOOT", {"fd": None, "lock": threading.Lock()})
    monkeypatch.setattr(web.Handler, "timeout", 2)
    s = Server4(("127.0.0.1", 0), web.Handler)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    calls["port"] = s.server_address[1]
    calls["server"] = s
    try:
        yield calls
    finally:
        s.shutdown()
        s.server_close()
        if web.REBOOT["fd"] is not None:
            os.close(web.REBOOT["fd"])


def owner(srv):
    c = Client(srv["port"])
    assert c.claim()[0] == 200
    return c


def test_allowlist_only_admits_lan_sources():
    for ip in ("127.0.0.1", "10.1.2.3", "172.16.5.4", "192.168.1.5", "169.254.10.1", "::1", "fe80::1",
               "fe80::1%eth0", "fd12:3456::1", "::ffff:192.168.1.9", "::ffff:10.0.0.1"):
        assert web.allowed(ip), ip
    for ip in ("8.8.8.8", "2606:4700::1", "::ffff:1.1.1.1", "nope", "", "2002:c0a8:101::1", "2002:c000:204::1",
               "2001:0:4136:e378:8000:63bf:3fff:fdd2", "64:ff9b:1::a00:1", "64:ff9b::c0a8:101", "2001:db8::1",
               "100::1", "3fff::1", "192.0.0.8", "198.18.0.1", "240.0.0.1", "255.255.255.255", "0.0.0.0", "::",
               "::10.0.0.1", "::192.168.1.1", "100.64.0.1", "fec0::1", "ff02::1", "224.0.0.1"):
        assert not web.allowed(ip), ip


def test_non_lan_client_and_rebinding_are_refused(srv, monkeypatch):
    c = Client(srv["port"])
    assert c.req("GET", "/", headers={"Host": "evil.example"})[0] == 421
    assert c.req("POST", "/api/claim", {}, headers={"Host": "fiordland-install.local.evil.example"})[0] == 421
    monkeypatch.setattr(web, "allowed", lambda ip: False)
    assert c.req("GET", "/")[0] == 403
    assert c.claim()[0] == 403
    assert not c.cookie


def test_api_needs_a_session(srv):
    c = Client(srv["port"])
    assert c.req("GET", "/")[0] == 200
    for path in ("/api/info", "/api/progress"):
        code, j, _ = c.req("GET", path)
        assert code == 401 and j["locked"]
    for path in ("/api/keys", "/api/check", "/api/install", "/api/cancel", "/api/reboot"):
        assert c.req("POST", path, cfg())[0] == 401, path
    assert web.JOB.started == [] and srv["reboot"] == [] and srv["cancel"] == []
    c.cookie = "forged"
    assert c.req("GET", "/api/info")[0] == 401


def test_session_cookie_is_locked_down(srv):
    code, _, set_cookie = Client(srv["port"]).claim()
    assert code == 200
    for flag in ("HttpOnly", "SameSite=Strict", "Path=/"):
        assert flag in set_cookie


def test_first_browser_owns_the_installer_until_the_console_code(srv):
    a = owner(srv)
    assert a.claim()[0] == 200
    assert a.req("GET", "/api/info")[0] == 200
    b = Client(srv["port"])
    code, j, _ = b.claim()
    assert code == 403 and j["locked"] and not b.cookie
    assert b.req("POST", "/api/install", cfg())[0] == 401
    assert b.claim("0000-0000")[0] == 403
    assert b.claim(CODE.replace("-", " "))[0] == 200
    assert b.req("GET", "/api/info")[0] == 200
    assert a.req("GET", "/api/info")[0] == 401
    assert web.JOB.started == []


def test_wrong_codes_are_capped(srv):
    owner(srv)
    b = Client(srv["port"])
    for _ in range(web.MAX_TRIES):
        assert b.claim("1111-1111")[0] == 403
    code, j, _ = b.claim(CODE)
    assert code == 403 and "Too many" in j["error"]
    assert not b.cookie


def cmdline(monkeypatch, tmp_path, text):
    f = tmp_path / "cmdline"
    f.write_text(text)
    real = open
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: real(f, *a, **k) if p == "/proc/cmdline"
                        else real(p, *a, **k))


def test_reinstall_claim_from_cmdline(monkeypatch, tmp_path):
    base = "img_dev=UUID=1b2c3d4e img_loop=/x.iso fiordland.reinstall=1"
    cmdline(monkeypatch, tmp_path, base + "\n")
    assert headless.reinstall_claim() is None
    cmdline(monkeypatch, tmp_path, base + " fiordland.claim=abcd-efgh-jklm\n")
    assert headless.reinstall_claim() == CLAIM
    for bad in ("ABCD-EFGH-JKL1", "ABCD-EFGH-JKLO", "ABCD-EFGH", "", "ABCD-EFGH-JKLM-NPQR"):
        cmdline(monkeypatch, tmp_path, f"{base} fiordland.claim={bad}\n")
        assert headless.reinstall_claim() == "", bad


def test_reinstall_needs_the_dashboard_code_for_the_first_claim(srv, monkeypatch):
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE, CLAIM))
    a = Client(srv["port"])
    code, j, _ = a.claim()
    assert code == 403 and j["locked"] and j["claim"] and j["first"] and "dashboard" in j["error"]
    assert not a.cookie
    assert a.req("GET", "/api/info")[0] == 401
    assert a.req("POST", "/api/install", cfg())[0] == 401
    assert a.claim("ABCD-EFGH-JKLN")[0] == 403
    assert not a.cookie
    assert a.claim("abcd efgh-jklm")[0] == 200
    assert a.req("GET", "/api/info")[0] == 200
    b = Client(srv["port"])
    code, j, _ = b.claim()
    assert code == 403 and j["claim"] and not j["first"] and "another device" in j["error"]
    assert b.claim(CLAIM)[0] == 200
    assert a.req("GET", "/api/info")[0] == 401
    assert a.claim(CODE)[0] == 200
    assert b.req("GET", "/api/info")[0] == 401
    assert web.JOB.started == []


def test_reinstall_claim_shares_the_wrong_code_cap(srv, monkeypatch):
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE, CLAIM))
    c = Client(srv["port"])
    for _ in range(web.MAX_TRIES):
        assert c.claim("ZZZZ-ZZZZ-ZZZZ")[0] == 403
    for good in (CLAIM, CODE):
        code, j, _ = c.claim(good)
        assert code == 403 and "Too many" in j["error"]
    assert not c.cookie


def test_wrong_code_cap_survives_a_successful_claim(srv, monkeypatch):
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE, CLAIM))
    a = Client(srv["port"])
    for _ in range(web.MAX_TRIES - 1):
        assert a.claim("ZZZZ-ZZZZ-ZZZZ")[0] == 403
    assert a.claim(CLAIM)[0] == 200
    b = Client(srv["port"])
    assert b.claim("ZZZZ-ZZZZ-ZZZZ")[0] == 403
    code, j, _ = b.claim(CODE)
    assert code == 403 and "Too many" in j["error"]


def test_malformed_reinstall_claim_fails_closed(srv, monkeypatch):
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE, ""))
    c = Client(srv["port"])
    assert c.claim()[0] == 403
    assert c.claim("")[0] == 403
    assert not c.cookie
    assert c.claim(CODE)[0] == 200
    monkeypatch.setattr(web, "AUTH", web.Auth("", ""))
    c = Client(srv["port"])
    code, j, _ = c.claim("ABCD-EFGH-JKLM")
    assert code == 403 and not c.cookie


def test_without_a_claim_arg_the_first_claim_stays_free(srv, monkeypatch):
    monkeypatch.setattr(web, "AUTH", web.Auth(CODE, None))
    c = Client(srv["port"])
    assert c.claim()[0] == 200
    code, j, _ = Client(srv["port"]).claim()
    assert code == 403 and not j["claim"] and "server's screen" in j["error"]


def test_main_wires_the_reinstall_claim(monkeypatch):
    class Stop(Exception):
        pass

    class FakeServer:
        def __init__(self, addr, handler):
            pass

        def serve_forever(self):
            raise Stop()
    monkeypatch.setattr(web, "AUTH", web.AUTH)
    monkeypatch.setattr(web, "Server", FakeServer)
    monkeypatch.setattr(web, "warm", lambda: None)
    monkeypatch.setattr(headless, "web_code", lambda: CODE)
    monkeypatch.setattr(headless, "reinstall_claim", lambda: CLAIM)
    monkeypatch.setattr(web.sys, "argv", ["web.py", "8080"])
    with pytest.raises(Stop):
        web.main()
    assert web.AUTH.claim_code == CLAIM and web.AUTH.code == "48210937"


def test_claim_and_actions_need_the_csrf_header(srv):
    c = Client(srv["port"])
    assert c.req("POST", "/api/claim", raw=b"{}", headers={"X-Fiordland": ""})[0] == 403
    assert c.req("POST", "/api/claim", raw=b"{}", headers={"Content-Type": "text/plain"})[0] == 403
    assert not c.cookie
    c = owner(srv)
    assert c.req("POST", "/api/install", raw=json.dumps(cfg()).encode(), headers={"Content-Type": "text/plain"})[0] == 403
    assert web.JOB.started == []


def test_check_and_install_work_for_the_owner(srv):
    c = owner(srv)
    code, j, _ = c.req("POST", "/api/check", cfg())
    assert code == 200 and "hunter22" not in json.dumps(j)
    assert c.req("POST", "/api/install", cfg())[0] == 200
    assert web.JOB.started[0]["disk"] == DISK["path"]
    assert web.JOB.started[0]["profile"] == "server"


def test_install_is_refused_offline_before_anything_runs(srv):
    srv["online"] = False
    c = owner(srv)
    code, j, _ = c.req("POST", "/api/install", cfg())
    assert code == 400 and "No internet" in j["error"] and "Nothing has been erased" in j["error"]
    assert web.JOB.started == []


@pytest.mark.parametrize("raw", [b"[" * 200000, b"[1, 2]", b'"x"', b"null", b"\xff\xfe", b"{bad"])
def test_bad_bodies_get_400_and_the_server_survives(srv, raw):
    c = owner(srv)
    assert c.req("POST", "/api/check", raw=raw)[0] == 400
    assert c.req("GET", "/api/progress")[0] == 200


def test_oversized_and_short_bodies(srv):
    c = owner(srv)
    assert c.req("POST", "/api/check", raw=b"{}", headers={"Content-Length": str(web.MAX_BODY + 1)})[0] == 400
    s = socket.create_connection(("127.0.0.1", srv["port"]), timeout=10)
    s.sendall(b"POST /api/check HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nX-Fiordland: 1\r\n"
              b"Cookie: " + f"{web.COOKIE}={c.cookie}".encode() + b"\r\nContent-Length: 100\r\n\r\n{\"a\":")
    s.shutdown(socket.SHUT_WR)
    data = b""
    while chunk := s.recv(4096):
        data += chunk
    s.close()
    assert data.startswith(b"HTTP/1.0 400")


def test_wrong_typed_fields_are_400_not_500(srv):
    c = owner(srv)
    assert c.req("POST", "/api/keys", {"text": ["x"]})[0] == 200
    assert c.req("POST", "/api/keys", {"github": ["x"]})[0] == 400
    assert c.req("POST", "/api/check", cfg(ssh_keys={"a": 1}))[0] == 400
    assert c.req("POST", "/api/check", cfg(password=5))[0] == 400


def test_internal_errors_do_not_leak_details(srv, monkeypatch, capsys):
    def boom():
        raise RuntimeError("detail from /etc/shadow")
    monkeypatch.setattr(headless, "disks", boom)
    c = owner(srv)
    code, j, _ = c.req("GET", "/api/info")
    assert code == 500 and "shadow" not in json.dumps(j)
    code, j, _ = c.req("POST", "/api/check", cfg())
    assert code == 500 and "shadow" not in json.dumps(j)
    assert c.req("GET", "/api/progress")[0] == 200


def test_reboot_waits_for_an_install_on_the_console(srv):
    c = owner(srv)
    held = os.open(headless.LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        code, j, _ = c.req("POST", "/api/reboot", {})
        assert code == 400 and "install is running" in j["error"]
        code, j, _ = c.req("POST", "/api/cancel", {})
        assert code == 400
        assert srv["reboot"] == [] and srv["cancel"] == []
    finally:
        os.close(held)
    assert c.req("POST", "/api/reboot", {})[0] == 200
    assert srv["reboot"] == [["systemctl", "reboot"]]


def test_reboot_keeps_the_lock_so_no_install_can_start(srv):
    c = owner(srv)
    assert c.req("POST", "/api/reboot", {})[0] == 200
    assert headless.take_lock() is None
    code, j, _ = c.req("POST", "/api/install", cfg())
    assert code == 400 and "restarting" in j["error"]
    assert web.JOB.started == []
    with pytest.raises(ValueError):
        headless.Install().start(cfg())


def test_failed_reboot_releases_the_lock(srv, monkeypatch):
    monkeypatch.setattr(web.subprocess, "run", lambda cmd, *a, **k: type("R", (), {"returncode": 1})())
    c = owner(srv)
    assert c.req("POST", "/api/reboot", {})[0] == 200
    assert web.REBOOT["fd"] is None
    fd = headless.take_lock()
    assert fd is not None
    os.close(fd)


def test_cancel_reinstall_rules(srv, monkeypatch):
    c = owner(srv)
    web.JOB.state["running"] = True
    assert c.req("POST", "/api/cancel", {})[0] == 400
    web.JOB.state["running"] = False
    monkeypatch.setattr(headless, "reinstall_source", lambda: None)
    assert c.req("POST", "/api/cancel", {})[0] == 400
    assert srv["cancel"] == [] and srv["reboot"] == []
    monkeypatch.setattr(headless, "reinstall_source", lambda: ("1b2c3d4e-aaaa", "/@/x.iso"))

    def fail():
        raise ValueError("Couldn't open the old system's disk")
    monkeypatch.setattr(headless, "cancel_reinstall", fail)
    code, j, _ = c.req("POST", "/api/cancel", {})
    assert code == 400 and "old system" in j["error"]
    assert web.REBOOT["fd"] is None and srv["reboot"] == []
    monkeypatch.setattr(headless, "cancel_reinstall", lambda: srv["cancel"].append(True))
    assert c.req("POST", "/api/cancel", {})[0] == 200
    assert srv["cancel"] == [True] and srv["reboot"] == [["systemctl", "reboot"]]


def test_connection_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "MAX_CONN", 2)
    monkeypatch.setattr(web.Handler, "timeout", 1)
    s = Server4(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    port = s.server_address[1]
    try:
        idle = [socket.create_connection(("127.0.0.1", port), timeout=5) for _ in range(2)]
        time.sleep(0.3)
        extra = socket.create_connection(("127.0.0.1", port), timeout=5)
        assert extra.recv(100) == b""
        extra.close()
        for x in idle:
            x.close()
        time.sleep(1.5)
        assert Client(port).req("GET", "/")[0] == 200
    finally:
        s.shutdown()
        s.server_close()


def test_web_code_file_is_private_and_shared(monkeypatch, tmp_path):
    path = tmp_path / "code"
    monkeypatch.setattr(headless, "CODE_FILE", str(path))
    code = headless.web_code()
    assert re.fullmatch(r"\d{4}-\d{4}", code)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert headless.web_code() == code
    assert sorted(os.listdir(tmp_path)) == ["code"]
    os.chmod(path, 0o644)
    assert headless.web_code() == ""
    path.unlink()
    target = tmp_path / "elsewhere"
    target.write_text("1234-5678\n")
    os.chmod(target, 0o600)
    path.symlink_to(target)
    assert headless.web_code() == ""
    assert target.read_text() == "1234-5678\n"


def test_tui_shows_the_code_and_survives_a_browser_install(monkeypatch, tmp_path):
    monkeypatch.setattr(headless, "LOCK", str(tmp_path / "install.lock"))
    monkeypatch.setattr(headless.Install, "run", lambda self, c, on_event=None: None)
    monkeypatch.setattr(headless, "web_code", lambda: CODE)
    monkeypatch.setattr(headless, "addresses", lambda: ["192.168.1.20"])
    text = tui.welcome()
    assert CODE in text and "http://192.168.1.20" in text
    shown = []
    monkeypatch.setattr(tui, "msg", lambda text, title="", height=14: shown.append(text))

    class Gauge:
        stdin = open(os.devnull, "w")

        def wait(self):
            return 0
    monkeypatch.setattr(tui.subprocess, "Popen", lambda *a, **k: Gauge())
    held = headless.take_lock()
    try:
        assert tui.install(cfg()) is False
    finally:
        os.close(held)
    assert "already running" in shown[0]


def test_slow_request_is_cut_off_at_the_deadline(srv, monkeypatch):
    monkeypatch.setattr(web.Handler, "deadline", 1)
    s = socket.create_connection(("127.0.0.1", srv["port"]), timeout=5)
    closed = False
    try:
        s.sendall(b"GET / HTTP/1.1\r\n")
        end = time.monotonic() + 3
        while time.monotonic() < end:
            s.sendall(b"X")
            time.sleep(0.3)
        s.settimeout(1)
        closed = s.recv(100) == b""
    except (BrokenPipeError, ConnectionResetError):
        closed = True
    except socket.timeout:
        closed = False
    finally:
        s.close()
    assert closed
    assert Client(srv["port"]).req("GET", "/")[0] == 200
