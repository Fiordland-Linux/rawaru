#!/usr/bin/env python3
import os
import subprocess
import sys
import time

import checks
import engine
import headless

TITLE = "Fiordland Server"


class Back(Exception):
    pass


def dialog(*args, allow_back=True):
    cmd = ["dialog", "--stdout", "--backtitle", f"{TITLE} installer   (Esc goes back)", "--colors", *args]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    if p.returncode != 0:
        if allow_back:
            raise Back()
        return None
    return p.stdout


def msg(text, title=TITLE, height=14):
    subprocess.run(["dialog", "--backtitle", f"{TITLE} installer", "--title", title, "--msgbox", text, str(height),
                    "70"])


def ask(title, text, default=""):
    return dialog("--title", title, "--inputbox", text, "11", "70", default).strip()


def yes(title, text, default_no=False):
    args = ["--title", title] + (["--defaultno"] if default_no else []) + ["--yesno", text, "14", "72"]
    p = subprocess.run(["dialog", "--backtitle", f"{TITLE} installer", *args])
    if p.returncode == 255:
        raise Back()
    return p.returncode == 0


def menu(title, text, items, default=None):
    args = ["--title", title]
    if default:
        args += ["--default-item", default]
    args += ["--menu", text, "20", "76", "12"]
    for tag, label in items:
        args += [tag, label]
    return dialog(*args).strip()


def password():
    while True:
        a = dialog("--title", "Password", "--insecure", "--passwordbox",
                   "Password for your user. You need it for sudo, and for SSH if password login is on.", "10", "70")
        err = checks.password_error(a)
        if err:
            msg(err)
            continue
        b = dialog("--title", "Password", "--insecure", "--passwordbox", "Type it again.", "10", "70")
        if a != b:
            msg("The passwords don't match.")
            continue
        return a


def network():
    while not headless.online():
        if not yes("No internet", "Fiordland Server downloads its packages while installing, so it needs internet.\n\n"
                   "Ethernet usually just works. Open the network settings to connect to Wi-Fi?"):
            raise SystemExit(1)
        subprocess.run(["nmtui"])


def ssh_keys():
    keys = []
    while True:
        items = [("github", "Import my keys from GitHub"), ("paste", "Paste a public key")]
        if keys:
            items.insert(0, ("done", f"Done ({len(keys)} key{'s' if len(keys) != 1 else ''} added)"))
        else:
            items.append(("skip", "Skip, I'll log in with my password"))
        c = menu("SSH keys", "SSH keys let you log in from your PC without a password. They're the safest way in.",
                 items)
        if c in ("done", "skip"):
            return keys
        try:
            if c == "github":
                keys += headless.github_keys(ask("GitHub", "Your GitHub username:"))
            else:
                keys += headless.parse_keys(ask("Public key", "Paste one public key (the line from ~/.ssh/id_ed25519.pub):"))
        except ValueError as e:
            msg(str(e))
        except Back:
            pass


def welcome():
    code = headless.web_code()
    return ("Welcome! This installs Fiordland Server: a small, stable base with SSH, a firewall, btrfs snapshots "
            "and an optional web dashboard.\n\nNo monitor? Open one of these in a browser on another computer:\n\n"
            + "\n".join(f"  http://{a}" for a in headless.addresses()) + "\n  http://fiordland-install.local"
            + (f"\n\nIf the page says it's open on another device, enter this code: {code}" if code else ""))


def interactive():
    msg(welcome(), "Fiordland Server", 20)
    network()
    cfg = {}
    steps = ["keymap", "disk", "hostname", "username", "password", "keys", "sshpw", "kernel", "channel",
             "dashboard", "timezone"]
    i = 0
    while i < len(steps):
        s = steps[i]
        try:
            if s == "keymap":
                cfg["keymap"] = menu("Keyboard", "Keyboard layout:", headless.KEYMAPS, cfg.get("keymap", "us"))
                subprocess.run(["loadkeys", engine.console_keymap(cfg["keymap"])], capture_output=True)
            elif s == "disk":
                found = headless.disks()
                if not found:
                    msg("No disk found that Fiordland can install to (it needs at least 8 GB).")
                    raise SystemExit(1)
                c = menu("Disk", "Install to which disk? \\ZbEverything on it will be erased.\\Zn",
                         [(d["path"], d["label"]) for d in found], cfg.get("disk"))
                cfg["disk"] = c
                cfg["disk_size"] = next(d["size"] for d in found if d["path"] == c)
            elif s == "hostname":
                v = ask("Computer name", "Name this server (how it shows up on your network):",
                        cfg.get("hostname", "fiordland"))
                err = checks.hostname_error(v)
                if err:
                    msg(err)
                    continue
                cfg["hostname"] = v
            elif s == "username":
                v = ask("User", "Your username (lowercase):", cfg.get("username", ""))
                err = checks.username_error(v)
                if err:
                    msg(err)
                    continue
                cfg["username"] = v
            elif s == "password":
                cfg["password"] = password()
            elif s == "keys":
                cfg["ssh_keys"] = ssh_keys()
            elif s == "sshpw":
                cfg["ssh_password"] = not cfg["ssh_keys"] or yes(
                    "Password login", "You added SSH keys. Also allow logging in over SSH with just your password?\n\n"
                    "Saying no is safer.", default_no=True)
            elif s == "kernel":
                cfg["kernel"] = menu("Kernel", "\n".join(f"{n}: {d}\n" for _, n, d in headless.KERNELS),
                                     [(k, n + (" (recommended)" if k == "lts" else "")) for k, n, _ in headless.KERNELS],
                                     cfg.get("kernel", "lts"))
            elif s == "channel":
                cfg["channel"] = menu("Updates", "Updates are manual and every update takes a btrfs snapshot first, "
                                      "so you can roll back from the boot menu. Which packages?",
                                      [("stable", "Stable: Arch snapshot, moved forward by hand (default)"),
                                       ("rolling", "Rolling: Arch packages the day they come out")],
                                      cfg.get("channel", "stable"))
            elif s == "dashboard":
                cfg["dashboard"] = yes("Dashboard", "Turn on the web dashboard? Manage the server from a browser "
                                       "(terminal, logs, services, updates, reinstall) at port 9090. "
                                       "It only answers on your local network.")
            elif s == "timezone":
                guess = cfg.get("timezone") or headless.guess_timezone()
                v = ask("Time zone", "Time zone (like Europe/London or America/New_York):", guess)
                if checks.timezone_error(v) or not os.path.isfile(f"/usr/share/zoneinfo/{v}"):
                    msg("Unknown time zone.")
                    continue
                cfg["timezone"] = v
            i += 1
        except Back:
            i = max(0, i - 1)
    return cfg


def confirm(cfg):
    lines = "\n".join(f"{k:14} {v}" for k, v in headless.summary(cfg))
    return yes("Ready to install", lines + "\n\n\\ZbInstall now and erase " + cfg["disk"] + "?\\Zn", default_no=True)


def install(cfg):
    gauge = subprocess.Popen(["dialog", "--backtitle", f"{TITLE} installer", "--title", "Installing",
                              "--gauge", "Starting", "10", "72", "0"], stdin=subprocess.PIPE, text=True)
    job = headless.Install()

    def on_event(ev):
        if "status" in ev or "progress" in ev:
            s = job.snapshot()
            try:
                gauge.stdin.write(f"XXX\n{int(s['progress'] * 100)}\n{s['status']}\nXXX\n")
                gauge.stdin.flush()
            except OSError:
                pass
    try:
        t = job.start(cfg, on_event)
    except ValueError as e:
        gauge.stdin.close()
        gauge.wait()
        msg(str(e), "Install")
        return False
    t.join()
    try:
        gauge.stdin.close()
    except OSError:
        pass
    gauge.wait()
    s = job.snapshot()
    if s["error"]:
        msg(f"{s['error']}\n\n{s['detail'][-600:]}\n\nFull log: {headless.LOG}", "Install failed")
        return False
    return True


def main():
    if os.geteuid() != 0:
        os.execvp("sudo", ["sudo", sys.executable, os.path.abspath(__file__), *sys.argv[1:]])
    found = headless.find_unattended()
    cfg = None
    if found:
        raw, src = found
        try:
            if "__error__" in raw:
                raise ValueError(raw["__error__"])
            cfg = headless.server_config(raw)
            checks.check_target(cfg["disk"], cfg["disk_size"])
        except Exception as e:
            msg(f"Found {src} but couldn't use it:\n\n{e}", "Unattended install")
            cfg = None
        if cfg:
            lines = "\n".join(f"{k:14} {v}" for k, v in headless.summary(cfg))
            p = subprocess.run(["dialog", "--backtitle", f"{TITLE} installer", "--title", "Unattended install",
                                "--pause", f"Using {src}\n\n{lines}\n\nInstalling in 20 seconds. Press Esc to cancel.",
                                "20", "74", "20"])
            if p.returncode != 0:
                cfg = None
            else:
                network()
    while cfg is None:
        try:
            raw = interactive()
            cfg = headless.server_config(raw)
            if not confirm(cfg):
                cfg = None
        except Back:
            cfg = None
        except ValueError as e:
            msg(str(e))
            cfg = None
    if install(cfg):
        if yes("Done", f"Fiordland Server is installed.\n\nAfter the reboot, log in over SSH:\n  ssh {cfg['username']}@"
               f"{cfg['hostname']}.local\n" + ("\nDashboard: https://" + cfg["hostname"] + ".local:9090\n"
               if cfg["dashboard"] else "") + "\nRemove the USB and reboot now?"):
            subprocess.run(["systemctl", "reboot"])
    else:
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except SystemExit as e:
        sys.exit(e.code)
    finally:
        subprocess.run(["clear"])
