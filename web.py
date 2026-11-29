#!/usr/bin/env python3
import ipaddress
import json
import os
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import checks
import headless

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "web", "index.html")
MAX_BODY = 256 * 1024
JOB = headless.Install()
CACHE = {}
LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
                                         "169.254.0.0/16", "::1/128", "fe80::/10", "fc00::/7")]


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


class Handler(BaseHTTPRequestHandler):
    server_version = "fiordland-install"
    sys_version = ""

    def send(self, code, body, ctype="application/json"):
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

    def do_GET(self):
        if not self.guard():
            return
        if self.path in ("/", "/index.html"):
            with open(PAGE, "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/info":
            return self.send(200, info())
        if self.path == "/api/progress":
            return self.send(200, JOB.snapshot())
        self.send(404, {"error": "Not found"})

    def body(self):
        if self.headers.get("X-Fiordland") != "1" or \
                not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise PermissionError()
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > MAX_BODY:
            raise ValueError("Request too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        if not self.guard():
            return
        try:
            data = self.body()
        except PermissionError:
            return self.send(403, {"error": "Forbidden"})
        except (ValueError, OSError):
            return self.send(400, {"error": "Bad request"})
        try:
            if self.path == "/api/keys":
                if data.get("github"):
                    return self.send(200, {"keys": headless.github_keys(data["github"])})
                return self.send(200, {"keys": headless.parse_keys(data.get("text", ""))})
            if self.path == "/api/check":
                cfg = headless.server_config(data)
                checks.check_target(cfg["disk"], cfg["disk_size"])
                return self.send(200, {"summary": headless.summary(cfg)})
            if self.path == "/api/install":
                cfg = headless.server_config(data)
                checks.check_target(cfg["disk"], cfg["disk_size"])
                JOB.start(cfg)
                return self.send(200, {"ok": True})
            if self.path == "/api/cancel":
                if JOB.snapshot()["running"] or JOB.snapshot()["done"]:
                    raise ValueError("The install already started")
                headless.cancel_reinstall()
                threading.Timer(2, lambda: subprocess.run(["systemctl", "reboot"])).start()
                return self.send(200, {"ok": True})
            if self.path == "/api/reboot":
                s = JOB.snapshot()
                if s["running"]:
                    raise ValueError("Wait for the install to finish")
                threading.Timer(2, lambda: subprocess.run(["systemctl", "reboot"])).start()
                return self.send(200, {"ok": True})
        except ValueError as e:
            return self.send(400, {"error": str(e) or "The install settings are not valid"})
        except Exception as e:
            return self.send(500, {"error": str(e)})
        self.send(404, {"error": "Not found"})

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def warm():
    CACHE["zones"] = headless.timezones()
    CACHE["guess"] = headless.guess_timezone()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 80
    threading.Thread(target=warm, daemon=True).start()
    Server(("::", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
