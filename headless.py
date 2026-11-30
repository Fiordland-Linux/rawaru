import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import urllib.request

import checks

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "engine.py")
LOG = "/var/log/fiordland-install.log"
LOCK = "/run/fiordland-install.lock"
CODE_FILE = "/run/fiordland-install.code"
CONFIG_NAME = "fiordland-install.json"
GITHUB_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
CLAIM_RE = re.compile(r"[A-HJ-NP-Z2-9]{12}")
MIN_DISK = 8 * 1024 ** 3

KEYMAPS = [("us", "English (US)"), ("gb", "English (UK)"), ("de", "German"), ("fr", "French"), ("es", "Spanish"),
           ("it", "Italian"), ("pt", "Portuguese"), ("br", "Portuguese (Brazil)"), ("latam", "Spanish (Latin America)"),
           ("se", "Swedish"), ("no", "Norwegian"), ("dk", "Danish"), ("fi", "Finnish"), ("pl", "Polish"),
           ("cz", "Czech"), ("hu", "Hungarian"), ("nl", "Dutch"), ("be", "Belgian"), ("ch", "Swiss"),
           ("ru", "Russian"), ("ua", "Ukrainian"), ("tr", "Turkish"), ("jp", "Japanese")]

KERNELS = [
    ("lts", "linux-lts", "Long-term support. Changes the least, best for a box you set up once and forget. "
                         "Pick this if you're not sure."),
    ("fiord", "linux-fiord", "Fiordland's kernel. It follows the current kernel series, so it supports newer "
                             "hardware, but it updates more often. linux-lts is kept as a backup boot entry."),
]


def sh(cmd, timeout=30):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return str(n)


def disks():
    try:
        data = json.loads(sh(["lsblk", "-J", "-b", "-d", "-o", "PATH,SIZE,MODEL,TYPE,RO,TRAN,RM"]) or "{}")
    except ValueError:
        return []
    boot = checks.boot_disk()
    out = []
    for d in data.get("blockdevices", []):
        path = d.get("path") or ""
        if d.get("type") != "disk" or str(d.get("ro")) in ("1", "True", "true") or path == boot:
            continue
        if checks.disk_error(path):
            continue
        size = int(d.get("size") or 0)
        if size < MIN_DISK:
            continue
        model = (d.get("model") or "").strip() or "Disk"
        tran = (d.get("tran") or "").upper()
        out.append({"path": path, "size": size, "label": f"{model} {human(size)}" + (f" ({tran})" if tran else "")})
    return out


def timezones():
    zones = []
    root = "/usr/share/zoneinfo"
    for region in ("Africa", "America", "Antarctica", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific"):
        base = os.path.join(root, region)
        for dirpath, _, files in os.walk(base):
            for f in files:
                z = os.path.relpath(os.path.join(dirpath, f), root)
                if not checks.timezone_error(z):
                    zones.append(z)
    return ["UTC"] + sorted(zones)


def guess_timezone():
    try:
        with urllib.request.urlopen("https://ipapi.co/timezone/", timeout=4) as r:
            z = r.read(64).decode().strip()
        if not checks.timezone_error(z) and os.path.isfile(f"/usr/share/zoneinfo/{z}"):
            return z
    except Exception:
        pass
    return "UTC"


def online():
    try:
        return subprocess.run(["curl", "-fsI", "-m", "6", "-o", "/dev/null", "https://fiordlandlinux.org"],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def addresses():
    out = []
    try:
        data = json.loads(sh(["ip", "-j", "-4", "addr", "show", "scope", "global"]) or "[]")
    except ValueError:
        return out
    for link in data:
        for a in link.get("addr_info", []):
            if a.get("local"):
                out.append(a["local"])
    return out


def github_keys(user):
    if not isinstance(user, str) or not GITHUB_RE.fullmatch(user):
        raise ValueError("That isn't a GitHub username")
    try:
        with urllib.request.urlopen(f"https://github.com/{user}.keys", timeout=10) as r:
            text = r.read(256 * 1024).decode("utf-8", "replace")
    except Exception:
        raise ValueError("Couldn't reach GitHub") from None
    keys = [k.strip() for k in text.splitlines() if k.strip() and not checks.ssh_key_error(k)]
    if not keys:
        raise ValueError(f"{user} has no SSH keys on GitHub")
    return [f"{k} github:{user}" if len(k.split()) == 2 else k for k in keys]


def parse_keys(text):
    keys = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        err = checks.ssh_key_error(line)
        if err:
            raise ValueError(err)
        keys.append(line)
    return keys


def resolve_auto_disk(cfg):
    if cfg.get("disk") != "auto":
        return cfg
    found = disks()
    if len(found) != 1:
        raise ValueError(f'"disk": "auto" needs exactly one install disk, found {len(found)}')
    return dict(cfg, disk=found[0]["path"], disk_size=found[0]["size"])


def server_config(raw):
    if not isinstance(raw, dict):
        raise ValueError("The install settings are not valid")
    raw = resolve_auto_disk(dict(raw, profile="server"))
    if isinstance(raw.get("ssh_keys"), str):
        raw["ssh_keys"] = parse_keys(raw["ssh_keys"])
    gh = raw.pop("github", "") or ""
    if gh:
        raw["ssh_keys"] = list(raw.get("ssh_keys") or []) + github_keys(gh)
    if not raw.get("disk_size"):
        for d in disks():
            if d["path"] == raw.get("disk"):
                raw["disk_size"] = d["size"]
    if not raw.get("channel"):
        raw["channel"] = "stable"
    return checks.validate_config(raw)


def cmdline_config():
    try:
        with open("/proc/cmdline") as f:
            args = f.read().split()
    except OSError:
        return None
    for a in args:
        if a.startswith("fiordland.install="):
            src = a.split("=", 1)[1]
            if src.startswith("https://"):
                with urllib.request.urlopen(src, timeout=20) as r:
                    return json.loads(r.read(1 << 20)), src
            if src.startswith("/") and os.path.isfile(src):
                with open(src) as f:
                    return json.loads(f.read(1 << 20)), src
    return None


def scan_partitions():
    try:
        data = json.loads(sh(["lsblk", "-J", "-p", "-o", "PATH,FSTYPE,TYPE,MOUNTPOINT"]) or "{}")
    except ValueError:
        return None
    parts = []

    def walk(devs):
        for d in devs:
            if d.get("fstype") in ("vfat", "exfat", "ext4", "iso9660", "ntfs") and d.get("type") in ("part", "disk"):
                parts.append(d)
            walk(d.get("children") or [])
    walk(data.get("blockdevices", []))
    for p in parts:
        mp = p.get("mountpoint")
        if mp:
            f = os.path.join(mp, CONFIG_NAME)
            if os.path.isfile(f):
                with open(f) as fh:
                    return json.loads(fh.read(1 << 20)), f"{p['path']}:/{CONFIG_NAME}"
            continue
        tmp = tempfile.mkdtemp(prefix="fiord-scan-")
        try:
            opts = "ro,nosuid,nodev,noexec" + (",noload" if p.get("fstype") == "ext4" else "")
            if subprocess.run(["mount", "-o", opts, p["path"], tmp], capture_output=True, timeout=20).returncode:
                continue
            try:
                f = os.path.join(tmp, CONFIG_NAME)
                if os.path.isfile(f):
                    with open(f) as fh:
                        return json.loads(fh.read(1 << 20)), f"{p['path']}:/{CONFIG_NAME}"
            finally:
                subprocess.run(["umount", tmp], capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
        finally:
            try:
                os.rmdir(tmp)
            except OSError:
                pass
    return None


def find_unattended():
    try:
        return cmdline_config() or scan_partitions()
    except Exception as e:
        return {"__error__": str(e)}, "config"


def reinstall_source():
    try:
        with open("/proc/cmdline") as f:
            args = f.read().split()
    except OSError:
        return None
    opts = dict(a.split("=", 1) for a in args if "=" in a)
    if opts.get("fiordland.reinstall") != "1":
        return None
    dev, loop = opts.get("img_dev", ""), opts.get("img_loop", "")
    if not re.fullmatch(r"UUID=[0-9a-fA-F-]{8,64}", dev) or not re.fullmatch(r"/[A-Za-z0-9@._/-]+\.iso", loop) \
            or ".." in loop.split("/"):
        return None
    return dev[5:], loop


def norm_code(code):
    return re.sub(r"[^A-Z0-9]", "", code.upper()) if isinstance(code, str) else ""


def reinstall_claim():
    try:
        with open("/proc/cmdline") as f:
            args = f.read().split()
    except OSError:
        return None
    for a in args:
        if a.startswith("fiordland.claim="):
            code = norm_code(a.split("=", 1)[1])
            return code if CLAIM_RE.fullmatch(code) else ""
    return None


def cancel_reinstall():
    src = reinstall_source()
    if not src:
        raise ValueError("This isn't a reinstall from the dashboard")
    uuid, loop = src
    tmp = tempfile.mkdtemp(prefix="fiord-old-")
    try:
        if subprocess.run(["mount", "-o", "subvolid=5", f"UUID={uuid}", tmp], capture_output=True,
                          timeout=30).returncode:
            raise ValueError("Couldn't open the old system's disk")
        try:
            armed = os.path.join(tmp, os.path.dirname(loop).lstrip("/"), "armed")
            if os.path.exists(armed):
                os.remove(armed)
        finally:
            subprocess.run(["umount", tmp], capture_output=True, timeout=30)
    finally:
        try:
            os.rmdir(tmp)
        except OSError:
            pass


def web_code():
    code = f"{secrets.randbelow(10000):04d}-{secrets.randbelow(10000):04d}"
    tmp = ""
    try:
        fd, tmp = tempfile.mkstemp(prefix=".fiordland-code-", dir=os.path.dirname(CODE_FILE))
        with os.fdopen(fd, "w") as f:
            f.write(code + "\n")
        os.link(tmp, CODE_FILE)
        return code
    except FileExistsError:
        pass
    except OSError:
        return ""
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    try:
        fd = os.open(CODE_FILE, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as f:
            st = os.fstat(f.fileno())
            code = f.read(64).strip()
    except OSError:
        return ""
    if st.st_uid != os.geteuid() or st.st_mode & 0o077 or not re.fullmatch(r"\d{4}-\d{4}", code):
        return ""
    return code


def take_lock():
    try:
        fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def open_log():
    try:
        fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, "a")
    except OSError:
        return open(os.devnull, "w")


def summary(cfg):
    keys = len(cfg["ssh_keys"])
    return [
        ("Disk", f"{cfg['disk']} (everything on it is erased)" if cfg["mode"] == "erase" else cfg["disk"]),
        ("Computer name", cfg["hostname"]),
        ("User", cfg["username"]),
        ("SSH", f"{keys} key{'s' if keys != 1 else ''}, password login {'on' if cfg['ssh_password'] else 'off'}"),
        ("Kernel", "linux-lts" if cfg["kernel"] == "lts" else "linux-fiord (linux-lts as backup)"),
        ("Updates", f"{cfg['channel']} channel, manual, snapshot before each update"),
        ("Dashboard", "on, port 9090" if cfg.get("dashboard", True) else "off"),
        ("Time zone", cfg["timezone"]),
        ("Keyboard", cfg["keymap"]),
    ]


class Install:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.done = False
        self.error = ""
        self.detail = ""
        self.status = ""
        self.progress = 0.0
        self.lines = []
        self.lockfd = -1

    def snapshot(self):
        with self.lock:
            return {"running": self.running, "done": self.done, "error": self.error, "detail": self.detail,
                    "status": self.status, "progress": self.progress, "log": self.lines[-12:]}

    def start(self, cfg, on_event=None):
        with self.lock:
            if self.running or self.done:
                raise ValueError("An install already ran. Reboot to start again")
            fd = take_lock()
            if fd is None:
                raise ValueError("Another install is already running, on the screen or in a browser")
            self.lockfd = fd
            self.running = True
            self.error = self.detail = ""
            self.progress = 0.0
        t = threading.Thread(target=self.run, args=(cfg, on_event), daemon=True)
        t.start()
        return t

    def run(self, cfg, on_event=None):
        text = json.dumps(cfg)
        cfg["password"] = ""
        log = open_log()
        try:
            p = subprocess.Popen([sys.executable, ENGINE, "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, bufsize=1)
            p.stdin.write(text)
            p.stdin.close()
            text = ""
            for raw in p.stdout:
                try:
                    ev = json.loads(raw)
                except ValueError:
                    ev = {"log": raw.rstrip()}
                with self.lock:
                    if "log" in ev:
                        log.write(ev["log"] + "\n")
                        log.flush()
                        self.lines = (self.lines + [ev["log"]])[-200:]
                    if "status" in ev:
                        self.status = ev["status"]
                    if "progress" in ev:
                        self.progress = float(ev["progress"])
                    if "error" in ev:
                        self.error = ev["error"]
                        self.detail = ev.get("detail", "")
                    if ev.get("done"):
                        self.done = True
                if on_event:
                    on_event(ev)
            p.wait()
            with self.lock:
                if p.returncode and not self.error:
                    self.error = f"The installer stopped ({p.returncode})"
        except Exception as e:
            with self.lock:
                self.error = str(e)
        finally:
            log.close()
            with self.lock:
                self.running = False
                if self.error:
                    self.done = False
                try:
                    os.close(self.lockfd)
                except OSError:
                    pass
