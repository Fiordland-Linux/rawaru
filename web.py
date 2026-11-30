#!/usr/bin/env python3
import hmac
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import checks
import headless

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "web", "index.html")
MAX_BODY = 256 * 1024
MAX_CONN = 32
MAX_TRIES = 10
COOKIE = "fiordland_session"
JOB = headless.Install()
CACHE = {}
LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
                                         "169.254.0.0/16", "::1/128", "fe80::/10", "fc00::/7")]
REBOOT = {"fd": None, "lock": threading.Lock()}


def allowed(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return any(a.version == n.version and a in n for n in LAN)


def host_ok(host):
    host = (host or "").strip().lower()
    if host.startswith("["):
        host = host[1:].split("]", 1)[0]
    elif host.count(":") == 1:
        host = host.split(":", 1)[0]
    if host in ("localhost", "fiordland-install.local", "fiordland-install", socket.gethostname().lower(),
                socket.gethostname().lower() + ".local"):
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


class Auth:
    def __init__(self, code="", claim=None):
        self.lock = threading.Lock()
        self.code = headless.norm_code(code)
        self.claim_code = claim
        self.token = ""
        self.tries = 0

    def valid(self, token):
        with self.lock:
            return bool(self.token and token) and hmac.compare_digest(self.token.encode(), token.encode())

    def matches(self, code):
        code = code.encode()
        hit = False
        for want in (self.code, self.claim_code or ""):
            if want and hmac.compare_digest(code, want.encode()):
                hit = True
        return hit

    def claim(self, token, code):
        with self.lock:
            if self.token and token and hmac.compare_digest(self.token.encode(), token.encode()):
                return self.token
            if self.token or self.claim_code is not None:
                code = headless.norm_code(code)
                if not code:
                    raise PermissionError(self.why())
                if self.tries >= MAX_TRIES:
                    raise PermissionError("Too many wrong codes. Restart the server to start over.")
                if not (self.code or self.claim_code):
                    raise PermissionError("No code can unlock the installer. Restart the server to start over.")
                if not self.matches(code):
                    self.tries += 1
                    raise PermissionError("That code isn't right")
            self.token = secrets.token_urlsafe(32)
            return self.token

    def why(self):
        if not self.token:
            return ("This reinstall was started from the dashboard. Enter the claim code shown on its Reinstall card "
                    "to continue.")
        if self.claim_code is not None:
            return ("The installer is already open on another device. Use that one, or enter the claim code from the "
                    "dashboard or the code shown on the server's screen.")
        return ("The installer is already open on another device. Use that one, or enter the code shown on the "
                "server's screen. No screen? Restart the server to start over.")


AUTH = Auth()


def info():
    if "zones" not in CACHE:
        CACHE["zones"] = headless.timezones()
    if "guess" not in CACHE:
        CACHE["guess"] = headless.guess_timezone()
    return {
        "disks": headless.disks(),
        "keymaps": headless.KEYMAPS,
        "kernels": headless.KERNELS,
        "timezones": CACHE["zones"],
        "timezone": CACHE["guess"],
        "online": headless.online(),
        "addresses": headless.addresses(),
        "install": JOB.snapshot(),
        "reinstall": bool(headless.reinstall_source()),
    }


def restarting():
    return REBOOT["fd"] is not None


def hold_for_reboot():
    with REBOOT["lock"]:
        if REBOOT["fd"] is not None:
            raise ValueError("The computer is already restarting")
        fd = headless.take_lock()
        if fd is None:
            raise ValueError("An install is running. Wait for it to finish")
        REBOOT["fd"] = fd


def release_reboot():
    with REBOOT["lock"]:
        fd, REBOOT["fd"] = REBOOT["fd"], None
    if fd is not None:
        os.close(fd)


def reboot_later():
    def go():
        try:
            ok = subprocess.run(["systemctl", "reboot"]).returncode == 0
        except OSError:
            ok = False
        if not ok:
            release_reboot()
    threading.Timer(2, go).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "fiordland-install"
    sys_version = ""
    timeout = 20
    deadline = 10

    def setup(self):
        super().setup()
        self.got = threading.Event()
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        if not self.got.wait(self.deadline):
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def finish(self):
        self.got.set()
        super().finish()

    def send(self, code, body, ctype="application/json", cookie=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'")
        if cookie:
            self.send_header("Set-Cookie", f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400")
        self.end_headers()
        self.wfile.write(body)

    def guard(self):
        if not allowed(self.client_address[0]):
            self.send(403, {"error": "Only computers on your local network can use the installer"})
            return False
        if not host_ok(self.headers.get("Host")):
            self.send(421, {"error": "Open the installer by its IP address or fiordland-install.local"})
            return False
        return True

    def session(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v.strip()
        return ""

    def authed(self):
        if AUTH.valid(self.session()):
            return True
        self.send(401, {"error": "This browser isn't connected to the installer. Reload the page", "locked": True})
        return False

    def do_GET(self):
        self.got.set()
        if not self.guard():
            return
        if self.path in ("/", "/index.html"):
            with open(PAGE, "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if self.path in ("/api/info", "/api/progress"):
            if not self.authed():
                return
            try:
                return self.send(200, info() if self.path == "/api/info" else JOB.snapshot())
            except Exception:
                traceback.print_exc()
                return self.send(500, {"error": "Something went wrong in the installer"})
        self.send(404, {"error": "Not found"})

    def body(self):
        if self.headers.get("X-Fiordland") != "1" or \
                not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise PermissionError()
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_BODY:
            raise ValueError("Request too large")
        raw = self.rfile.read(n) if n else b""
        self.got.set()
        if len(raw) != n:
            raise ValueError("Request cut short")
        try:
            data = json.loads(raw or b"{}")
        except RecursionError:
            raise ValueError("Request too deep") from None
        if not isinstance(data, dict):
            raise ValueError("Request must be an object")
        return data

    def do_POST(self):
        if not self.guard():
            return
        try:
            data = self.body()
        except PermissionError:
            return self.send(403, {"error": "Forbidden"})
        except (ValueError, OSError):
            return self.send(400, {"error": "Bad request"})
        if self.path == "/api/claim":
            try:
                token = AUTH.claim(self.session(), data.get("code", ""))
            except PermissionError as e:
                return self.send(403, {"error": str(e), "locked": True, "claim": AUTH.claim_code is not None,
                                       "first": not AUTH.token})
            return self.send(200, {"ok": True}, cookie=token)
        if self.path not in ("/api/keys", "/api/check", "/api/install", "/api/cancel", "/api/reboot"):
            return self.send(404, {"error": "Not found"})
        if not self.authed():
            return
        try:
            if self.path == "/api/keys":
                if data.get("github"):
                    return self.send(200, {"keys": headless.github_keys(data["github"])})
                text = data.get("text", "")
                return self.send(200, {"keys": headless.parse_keys(text if isinstance(text, str) else "")})
            if self.path == "/api/check":
                cfg = headless.server_config(data)
                checks.check_target(cfg["disk"], cfg["disk_size"])
                return self.send(200, {"summary": headless.summary(cfg)})
            if self.path == "/api/install":
                if restarting():
                    raise ValueError("The computer is restarting")
                cfg = headless.server_config(data)
                checks.check_target(cfg["disk"], cfg["disk_size"])
                if not headless.online():
                    raise ValueError("No internet. Fiordland Server downloads its packages while installing, so "
                                     "plug in ethernet and try again. Nothing has been erased")
                JOB.start(cfg)
                return self.send(200, {"ok": True})
            if self.path == "/api/cancel":
                s = JOB.snapshot()
                if s["running"] or s["done"]:
                    raise ValueError("The install already started")
                if not headless.reinstall_source():
                    raise ValueError("This isn't a reinstall from the dashboard")
                hold_for_reboot()
                try:
                    headless.cancel_reinstall()
                except Exception:
                    release_reboot()
                    raise
                reboot_later()
                return self.send(200, {"ok": True})
            if self.path == "/api/reboot":
                if JOB.snapshot()["running"]:
                    raise ValueError("Wait for the install to finish")
                hold_for_reboot()
                reboot_later()
                return self.send(200, {"ok": True})
        except ValueError as e:
            return self.send(400, {"error": str(e) or "The install settings are not valid"})
        except Exception:
            traceback.print_exc()
            return self.send(500, {"error": "Something went wrong in the installer"})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True

    def __init__(self, *args, **kw):
        self.slots = threading.BoundedSemaphore(MAX_CONN)
        super().__init__(*args, **kw)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def warm():
    CACHE["zones"] = headless.timezones()
    CACHE["guess"] = headless.guess_timezone()


def main():
    global AUTH
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 80
    AUTH = Auth(headless.web_code(), headless.reinstall_claim())
    threading.Thread(target=warm, daemon=True).start()
    Server(("::", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
