import json
import os
import re
import shutil
import socket
import subprocess
import threading
import tomllib

import apps

VERSION = "2.6.11"
DOCS_URL = "https://fiordlandlinux.org/docs"
DISCORD_URL = "https://discord.gg/gy4ANH2Q9V"
URL_HOSTS = ("fiordlandlinux.org", "discord.gg")
SITE_URL = "https://fiordlandlinux.org"
URL_RE = re.compile(r"^https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?$")
KERNEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._+-]{0,63}$")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
SOURCES = ("fiordland", "arch", "cachyos")
EAC_KERNEL = "cachyos-eac"
KERNEL_USE = "/usr/lib/fiordland/kernel"
POLKIT_AGENT = "/usr/lib/fiordland/polkit-agent"
SCRIPT_BINS = {"quadra": ("quadra", "org.quadrahq.Quadra")}

AUR_SCRIPT = r'''
tawaki install --from aur "$@"
echo
read -rp "Press Enter to close this window. " _
'''
TERMINALS = (
    ("konsole", ["--nofork", "-e"]),
    ("kitty", []),
    ("alacritty", ["-e"]),
    ("foot", []),
    ("gnome-terminal", ["--wait", "--"]),
    ("ptyxis", ["--"]),
    ("xterm", ["-e"]),
)
PKG_RE = re.compile(r"^[a-z0-9@_+][a-z0-9@._+-]{0,127}$")


def config_path(env=None):
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".config")
    return os.path.join(base, "fiordland", "setup.toml")


def show_at_login(path=None):
    try:
        with open(path or config_path(), "rb") as f:
            return tomllib.load(f).get("show_at_login", True) is not False
    except (OSError, tomllib.TOMLDecodeError):
        return True


def set_show_at_login(value, path=None):
    path = path or config_path()
    line = f"show_at_login = {'true' if value else 'false'}\n"
    try:
        with open(path) as f:
            lines = f.read().splitlines(True)
    except OSError:
        lines = []
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    for i, l in enumerate(lines):
        if re.match(r"\s*show_at_login\s*=", l):
            lines[i] = line
            break
        if l.lstrip().startswith("["):
            lines.insert(i, line + "\n")
            break
    else:
        lines.append(line)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("".join(lines))
    os.replace(tmp, path)


def on_live_iso(cmdline="/proc/cmdline", marker="/run/archiso"):
    if os.path.exists(marker):
        return True
    try:
        with open(cmdline) as f:
            return "archisobasedir=" in f.read()
    except OSError:
        return False


def welcome_lock(runtime=None):
    import fcntl

    runtime = runtime or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    try:
        fd = os.open(os.path.join(runtime, "rawaru-setup.lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False
    os.set_inheritable(fd, True)
    return True


def should_autostart(path=None, live=None):
    if os.geteuid() == 0:
        return False
    if on_live_iso() if live is None else live:
        return False
    return show_at_login(path)


def safe_url(url):
    if not (isinstance(url, str) and len(url) <= 300 and URL_RE.match(url)):
        return False
    host = url[8:].split("/", 1)[0].split(":", 1)[0].lower()
    return any(host == h or host.endswith("." + h) for h in URL_HOSTS)


def open_url(url):
    if not safe_url(url) or not shutil.which("xdg-open"):
        return False
    try:
        subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def reach(hosts=("fiordlandlinux.org", "archlinux.org"), secs=5):
    hit = threading.Event()

    def probe(host):
        try:
            socket.create_connection((host, 443), 4).close()
            hit.set()
        except OSError:
            pass
    for h in hosts:
        threading.Thread(target=probe, args=(h,), daemon=True).start()
    return hit.wait(secs)


def online_now():
    def ask(field):
        try:
            return subprocess.run(["nmcli", "-t", "-f", field, "general"], capture_output=True, text=True, errors="replace",
                                  timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
    conn = ask("CONNECTIVITY")
    if conn is None:
        return reach()
    if conn in ("full", "none"):
        return conn == "full"
    if conn in ("unknown", ""):
        return ask("STATE") == "connected"
    return reach()


def stream(cmd, on_line, env=None, timeout=3600):
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors="replace", env=env, bufsize=1)
    except FileNotFoundError:
        on_line(f"{cmd[0]} is not installed")
        return 127
    except OSError as e:
        on_line(str(e))
        return 126
    def stop():
        try:
            p.kill()
        except OSError:
            pass

    timer = threading.Timer(timeout, stop)
    timer.start()
    try:
        for line in p.stdout:
            line = line.rstrip()
            if line:
                on_line(line)
        return p.wait()
    finally:
        timer.cancel()


def capture(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} is not installed"
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def fiordland_json(args, label, timeout=60):
    if not shutil.which("fiordland"):
        return {"state": "missing", "message": f"The fiordland command is not installed, so {label} is not available yet. "
                "Update your system and open Fiordland Setup again.", "data": None}
    code, out, err = capture(["fiordland", *args, "--json"], timeout)
    try:
        data = json.loads(out)
    except (TypeError, ValueError):
        data = None
    if isinstance(data, (dict, list)):
        return {"state": "ready", "message": "", "data": data}
    if code != 0:
        tail = (err or out or "").strip().splitlines()
        return {"state": "error", "message": tail[-1] if tail else f"fiordland exited with code {code}", "data": None}
    return {"state": "error", "message": f"{label} gave an answer Fiordland Setup could not read", "data": None}


def parse_kernels(data):
    if not isinstance(data, list):
        raise ValueError("not a list")
    out = []
    for k in data:
        if not isinstance(k, dict) or not isinstance(k.get("id"), str) or not KERNEL_ID_RE.match(k["id"]):
            continue
        out.append({
            "id": k["id"],
            "name": str(k.get("name") or k["id"]),
            "desc": str(k.get("desc") or ""),
            "installed": bool(k.get("installed")),
            "running": bool(k.get("running")),
            "default": bool(k.get("default")),
            "source": k["source"] if k.get("source") in SOURCES else "arch",
            "nvidia_ok": k.get("nvidia_ok") is not False,
            "note": str(k.get("note") or ""),
        })
    return out


def kernel_list():
    r = fiordland_json(["kernel", "list"], "kernel choice")
    if r["state"] != "ready":
        return {"state": r["state"], "message": r["message"], "kernels": []}
    try:
        return {"state": "ready", "message": "", "kernels": parse_kernels(r["data"])}
    except ValueError:
        return {"state": "error", "message": "Kernel choice gave an answer Fiordland Setup could not read", "kernels": []}


def ensure_agent():
    if not os.path.exists(POLKIT_AGENT):
        return
    try:
        subprocess.run([POLKIT_AGENT], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


def kernel_use_cmd(kid):
    if not isinstance(kid, str) or not KERNEL_ID_RE.match(kid):
        raise ValueError("Not a kernel id")
    return ["pkexec", KERNEL_USE, "use", kid, "--yes"]


def parse_eac(data):
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        raise ValueError("not a check report")
    checks = []
    for c in data["checks"]:
        if not isinstance(c, dict):
            continue
        checks.append({"id": str(c.get("id") or ""), "label": str(c.get("label") or c.get("id") or ""),
                       "ok": bool(c.get("ok")), "detail": str(c.get("detail") or ""), "fix": str(c.get("fix") or "")})
    guide = data.get("guide")
    return {"ready": bool(data.get("ready")) and all(c["ok"] for c in checks), "checks": checks,
            "guide": guide if safe_url(guide) else ""}


def eac_check():
    r = fiordland_json(["gaming", "eac-check"], "the Fortnite check")
    if r["state"] != "ready":
        return {"state": r["state"], "message": r["message"], "ready": False, "checks": [], "guide": ""}
    try:
        return {"state": "ready", "message": "", **parse_eac(r["data"])}
    except ValueError:
        return {"state": "error", "message": "The Fortnite check gave an answer Fiordland Setup could not read",
                "ready": False, "checks": [], "guide": ""}


def installed_keys(run=capture):
    keys = {}
    code, out, _ = run(["pacman", "-Qq"], 30)
    if code == 0:
        for n in out.split():
            keys["pacman:" + n] = True
            keys["aur:" + n] = True
    code, out, _ = run(["flatpak", "list", "--app", "--columns=application"], 30)
    if code == 0:
        for n in out.split():
            keys["flatpak:" + n] = True
    for pkg, (binary, fid) in SCRIPT_BINS.items():
        if shutil.which(binary) or keys.get("flatpak:" + fid):
            keys["script:" + pkg] = True
    return keys


def terminal(which=shutil.which):
    for name, args in TERMINALS:
        path = which(name)
        if path:
            return [path, *args]
    return None


def aur_cmd(pkgs, which=shutil.which):
    if not pkgs or not all(PKG_RE.match(p) for p in pkgs):
        raise ValueError("Not a package name")
    term = terminal(which)
    if not term:
        raise LookupError("No terminal app found")
    return [*term, "/bin/bash", "-c", AUR_SCRIPT, "rawaru-aur", *pkgs]


def is_installed(pkg, run=capture):
    return run(["pacman", "-Q", "--", pkg])[0] == 0


def current_user():
    return os.environ.get("USER") or os.environ.get("LOGNAME") or ""


def install_picks(picks, on_state, on_line, stream_fn=stream, installed_fn=None):
    installed_fn = installed_fn or is_installed
    picks = apps.clean_picks(picks)
    plan = apps.plan(picks)
    results = {}

    def done(p, ok, err=""):
        k = apps.pick_key(p["source"], p["pkg"])
        results[k] = {"ok": ok, "error": err}
        on_state(k, "done" if ok else "failed")

    for p in picks:
        on_state(apps.pick_key(p["source"], p["pkg"]), "queued")

    def run(cmd, env=None, timeout=3600):
        return stream_fn(cmd, on_line, env=env, timeout=timeout)

    def start(p):
        on_state(apps.pick_key(p["source"], p["pkg"]), "running")

    if plan["pacman"]:
        ensure_agent()
        for p in plan["pacman"]:
            start(p)
        names = [p["pkg"] for p in plan["pacman"]]
        on_line("Installing from the Fiordland and Arch repositories also brings the rest of your system up to date")
        if run(["pkexec", "/usr/bin/pacman", "-Syu", "--needed", "--noconfirm", *names]) == 0:
            for p in plan["pacman"]:
                done(p, True)
        elif len(names) == 1:
            done(plan["pacman"][0], False, "pacman could not install it")
        else:
            for p in plan["pacman"]:
                ok = run(["pkexec", "/usr/bin/pacman", "-Syu", "--needed", "--noconfirm", p["pkg"]]) == 0
                done(p, ok, "" if ok else "pacman could not install it")
    for p in plan["flatpak"]:
        start(p)
        ok = run(["flatpak", "install", "--system", "--noninteractive", "-y", "flathub", p["pkg"]], timeout=1800) == 0
        done(p, ok, "" if ok else "Flathub install failed")
    if plan["aur"]:
        for p in plan["aur"]:
            start(p)
        names = [p["pkg"] for p in plan["aur"]]
        try:
            on_line("Building " + ", ".join(names) + " in a terminal window. kea checks each package and sudo asks for your password there.")
            stream_fn(aur_cmd(names), on_line, timeout=7200)
        except ValueError:
            on_line("Skipped AUR packages with unexpected names")
        except LookupError:
            on_line("No terminal app found to build AUR packages in")
        for p in plan["aur"]:
            ok = installed_fn(p["pkg"])
            done(p, ok, "" if ok else "tawaki did not install it")
    for p in plan["script"]:
        start(p)
        ok = run(["bash", "-c", apps.SCRIPTS[p["pkg"]]], timeout=1800) == 0
        done(p, ok, "" if ok else "The install script failed")
    return results
