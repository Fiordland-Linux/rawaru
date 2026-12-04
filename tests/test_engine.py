import os
import inspect
import io
import json
import subprocess

import pytest

import engine

CFG = {
    "disk": "/dev/vda", "mode": "erase", "username": "kiri", "hostname": "kea", "password": "s3cret pass:word",
    "fullname": "Kiri", "locale": "en_US.UTF-8", "keymap": "us", "timezone": "Pacific/Auckland",
    "desktop": "plasma", "shell": "", "kernel": "cachyos", "autologin": True, "lowend": False,
}


def test_erase_commands_only_touch_the_target():
    for uefi in (True, False):
        cmds = engine.erase_cmds("/dev/nvme0n1", uefi)
        assert all(c[-1] == "/dev/nvme0n1" for c in cmds)
        assert cmds[0] == ["wipefs", "-af", "/dev/nvme0n1"]
    assert "-t1:ef00" in engine.erase_cmds("/dev/sda", True)[2]
    assert "-t1:ef02" in engine.erase_cmds("/dev/sda", False)[2]


def test_useradd_is_argv_and_validated():
    cmd = engine.useradd_cmd("kiri", "Kiri Te Wai")
    assert cmd[-2:] == ["--", "kiri"]
    assert "Kiri Te Wai" in cmd
    with pytest.raises(ValueError):
        engine.useradd_cmd("kiri; reboot", "")
    with pytest.raises(ValueError):
        engine.useradd_cmd("kiri", "a:b")


def test_chpasswd_input_rejects_line_injection():
    assert engine.chpasswd_input("kiri", "a:b c") == "kiri:a:b c\n"
    with pytest.raises(ValueError):
        engine.chpasswd_input("kiri", "x\nroot:x")


def test_password_goes_to_stdin_and_never_to_the_log(calls, capsys):
    engine.chroot("chpasswd", inp=engine.chpasswd_input("kiri", "topsecret"))
    cmd, inp = calls[-1]
    assert cmd == ["arch-chroot", engine.MNT, "chpasswd"]
    assert "topsecret" not in " ".join(cmd)
    assert inp == "kiri:topsecret\n"
    assert "topsecret" not in capsys.readouterr().out


def test_run_failure_raises_with_tail(monkeypatch):
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 3, "", "boom\n"))
    with pytest.raises(engine.CommandFailed) as e:
        engine.run(["false"])
    assert e.value.tail == ["boom"]


def test_pacstrap_cmd_rejects_odd_names():
    cmd = engine.pacstrap_cmd("/tmp/x.conf", ["base", "linux"])
    assert cmd[:4] == ["pacstrap", "-K", "-C", "/tmp/x.conf"]
    assert cmd[-2:] == ["base", "linux"]
    for bad in ["--overwrite=*", "a b", "$(x)", "-x"]:
        with pytest.raises(ValueError):
            engine.pacstrap_cmd("/tmp/x.conf", ["base", bad])


def nvidia():
    return engine.gpu_setup([("0x10de", 0x2684)])["pkgs"]


def test_packages_cachyos_kernel():
    pkgs = engine.build_packages(dict(CFG, shell=None, greeter=""), "amd", True, nvidia(), [])
    assert "linux-cachyos" in pkgs and "linux-cachyos-nvidia-open" in pkgs and "cachyos-keyring" in pkgs
    assert "fiordland-gaming" not in pkgs and "amd-ucode" in pkgs and "efibootmgr" in pkgs
    assert len(pkgs) == len(set(pkgs))


def test_packages_fiord_without_gaming_has_no_cachyos():
    cfg = dict(CFG, kernel="fiord", shell=None, greeter="")
    pkgs = engine.build_packages(cfg, "amd", True, nvidia(), [])
    assert not any("cachyos" in p for p in pkgs) and "fiordland-gaming" not in pkgs
    assert not engine.uses_cachyos(cfg)


def test_packages_gaming_opt_in():
    cfg = dict(CFG, kernel="fiord", gaming=True, shell=None, greeter="")
    pkgs = engine.build_packages(cfg, "", True, nvidia(), [])
    assert "fiordland-gaming" in pkgs and "cachyos-keyring" in pkgs and engine.uses_cachyos(cfg)
    low = dict(cfg, lowend=True)
    assert "fiordland-gaming" not in engine.build_packages(low, "", True, nvidia(), []) and not engine.uses_cachyos(low)


def test_packages_arch_kernel_drops_cachyos_modules():
    pkgs = engine.build_packages(dict(CFG, kernel="arch", shell=None, greeter=""), "", False, nvidia(), [])
    assert not any(p.startswith("linux-cachyos") for p in pkgs)
    assert "nvidia-open" in pkgs


def test_packages_fiord_kernel():
    pkgs = engine.build_packages(dict(CFG, kernel="fiord", shell=None, greeter=""), "", True, nvidia(), [])
    assert "linux-fiord" in pkgs and "linux-fiord-headers" in pkgs and "nvidia-open-dkms" in pkgs
    assert "nvidia-open" not in pkgs and "linux" in pkgs
    back = engine.fallback_packages(pkgs)
    assert not any(p.startswith(("linux-fiord", "linux-cachyos")) for p in back)
    assert "nvidia-open" in back and "nvidia-open-dkms" not in back and "fiordland-gaming" not in back


def test_packages_low_end():
    pkgs = engine.build_packages(dict(CFG, lowend=True, shell=None, greeter=""), "", True, nvidia(), [])
    assert "fiordland-gaming" not in pkgs
    assert not any(p.startswith("lib32-") for p in pkgs)


def test_packages_crest_greeter():
    cfg = dict(CFG, desktop="hyprland", shell="crest", greeter="crest")
    assert "crest-greeter" in engine.build_packages(cfg, "", True, [], [])
    assert "crest-greeter" not in engine.fallback_packages(engine.build_packages(cfg, "", True, [], []))


def test_greetd_config():
    plain = engine.greetd_config("start-hyprland", "kiri", False)
    assert "tuigreet" in plain and "initial_session" not in plain
    crest = engine.greetd_config("start-hyprland", "kiri", True, "crest")
    assert 'command = "crest-greeter"' in crest and "tuigreet" not in crest
    assert 'user = "kiri"' in crest


def test_read_config_from_stdin_validates():
    cfg = engine.read_config("-", io.StringIO(json.dumps(CFG)))
    assert cfg["username"] == "kiri"
    with pytest.raises(ValueError):
        engine.read_config("-", io.StringIO(json.dumps(dict(CFG, disk="/dev/sda1"))))
    with pytest.raises(ValueError):
        engine.read_config("-", io.StringIO("not json"))


def test_probe_refuses_bad_disk(monkeypatch, capsys):
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine.sys, "argv", ["engine.py", "--probe", "/dev/sda;reboot"])
    with pytest.raises(SystemExit):
        engine.main()


def test_main_rejects_bad_config(monkeypatch, capsys):
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine.sys, "argv", ["engine.py", "--dry-run", "-"])
    monkeypatch.setattr(engine.sys, "stdin", io.StringIO(json.dumps(dict(CFG, username="root"))))
    with pytest.raises(SystemExit):
        engine.main()
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert out[-1]["error"]


def test_dry_install_never_prints_the_password(monkeypatch, capsys):
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine.sys, "argv", ["engine.py", "--dry-run", "-"])
    monkeypatch.setattr(engine.sys, "stdin", io.StringIO(json.dumps(dict(CFG, password="Zebra-Unique-77"))))
    monkeypatch.setattr(engine, "SERVICES", list(engine.SERVICES))
    engine.main()
    out = capsys.readouterr().out
    assert "Zebra-Unique-77" not in out
    assert json.loads(out.splitlines()[-1])["done"] is True
    assert "useradd" in out


@pytest.mark.parametrize("wm,path", [
    ("sway", ".config/sway/config"), ("labwc", ".config/labwc/autostart"), ("i3", ".config/i3/config"),
    ("bspwm", ".config/bspwm/bspwmrc"), ("openbox", ".config/openbox/autostart"),
])
def test_window_managers_start_the_update_checker(monkeypatch, wm, path):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": wm, "shell": ""}, "kiri", "us")
    assert files[f"/home/kiri/{path}"].count("kuaka --tray") == 1


def test_niri_leaves_the_update_checker_to_xdg_autostart(monkeypatch):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": "niri", "shell": ""}, "kiri", "us")
    assert "kuaka" not in files["/home/kiri/.config/niri/config.kdl"]


@pytest.mark.parametrize("wm,path", [
    ("sway", ".config/sway/config"), ("labwc", ".config/labwc/autostart"), ("i3", ".config/i3/config"),
    ("bspwm", ".config/bspwm/bspwmrc"), ("openbox", ".config/openbox/autostart"),
])
def test_window_managers_start_live_wallpapers_only_when_installed(monkeypatch, wm, path):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": wm, "shell": ""}, "kiri", "us")
    text = files[f"/home/kiri/{path}"]
    assert text.count("kereru --autostart") == 1
    assert "test -x /usr/bin/kereru && kereru --autostart" in text
    assert ";" not in engine.KERERU and "," not in engine.KERERU


def test_niri_leaves_live_wallpapers_to_xdg_autostart(monkeypatch):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": "niri", "shell": ""}, "kiri", "us")
    assert "kereru" not in files["/home/kiri/.config/niri/config.kdl"]


def test_pacstrap_retries_network_errors(monkeypatch):
    tries = []

    def once(pkgs):
        tries.append(pkgs)
        if len(tries) < 3:
            raise engine.CommandFailed("pacstrap failed (1)", ["error: failed retrieving file 'core.db'"])

    monkeypatch.setattr(engine, "pacstrap_once", once)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    engine.pacstrap(["base"])
    assert len(tries) == 3


def test_pacstrap_gives_clear_error_when_offline(monkeypatch):
    def once(pkgs):
        raise engine.CommandFailed("pacstrap failed (1)", ["error: failed to synchronize all databases"])

    monkeypatch.setattr(engine, "pacstrap_once", once)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    with pytest.raises(engine.CommandFailed, match="internet connection") as e:
        engine.pacstrap(["base"])
    assert engine.net_failure(e.value)


def test_pacstrap_does_not_retry_other_errors(monkeypatch):
    tries = []

    def once(pkgs):
        tries.append(pkgs)
        raise engine.CommandFailed("pacstrap failed (1)", ["error: target not found: linux-fiord"])

    monkeypatch.setattr(engine, "pacstrap_once", once)
    with pytest.raises(engine.CommandFailed, match="pacstrap failed"):
        engine.pacstrap(["linux-fiord"])
    assert len(tries) == 1


def test_pacman_conf_disables_download_timeout(monkeypatch, tmp_path):
    src = tmp_path / "pacman.conf"
    src.write_text("[options]\n#ParallelDownloads = 5\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n")
    real_open = open
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: real_open(src if f == "/etc/pacman.conf" else f, *a, **k))
    path = engine.pacman_conf()
    try:
        text = real_open(path).read()
    finally:
        import os
        os.unlink(path)
    assert "[options]\nDisableDownloadTimeout\n" in text


def test_probe_excludes_operating_system_on_another_drive(monkeypatch):
    disks = engine.disks
    table = {"label": "gpt", "lastlba": 1000000, "partitions": [
        {"node": "/dev/a1", "type": disks.ESP_TYPE, "start": 2048, "size": 16384}]}
    monkeypatch.setattr(disks, "table", lambda _: table)
    monkeypatch.setattr(disks, "blkid", lambda _: {})
    monkeypatch.setattr(disks, "os_names", lambda: {"/dev/b1": "Windows 11"})
    assert disks.probe("/dev/a", True)["system"] == ""



def test_windows_on_disk_b_is_not_reported_on_disk_a(two_disks):
    disks, ran, _ = two_disks
    a = disks.probe("/dev/sda", True)
    assert a["system"] == ""
    shrink = [o for o in a["options"] if o["kind"] == "shrink"]
    assert [(o["part"], o["label"]) for o in shrink] == [("/dev/sda2", "NTFS partition")]
    assert all("windows" not in o["label"].lower() for o in a["options"])
    b = disks.probe("/dev/sdb", True)
    assert b["system"] == "Windows"
    assert [(o["part"], o["label"]) for o in b["options"] if o["kind"] == "shrink"] == [("/dev/sdb3", "Windows")]
    assert all(c[0] in ("sfdisk", "blkid", "os-prober", "ntfsresize") for c in ran)
    assert all("--info" in c for c in ran if c[0] == "ntfsresize")


def test_shrink_label_prefers_the_partition_label(two_disks, monkeypatch):
    disks, _, blkid = two_disks
    monkeypatch.setitem(blkid, "/dev/sda2", {"TYPE": "ntfs", "LABEL": "Games"})
    opts = disks.probe("/dev/sda", True)["options"]
    assert [o["label"] for o in opts if o["kind"] == "shrink"] == ["Games"]


def test_bitlocker_blocks_shrink_and_gives_correct_advice(two_disks, monkeypatch):
    disks, ran, blkid = two_disks
    monkeypatch.setitem(blkid, "/dev/sdb3", {"TYPE": "BitLocker"})
    res = disks.probe("/dev/sdb", True)
    assert not [o for o in res["options"] if o["kind"] == "shrink"]
    assert not any(c[0] == "ntfsresize" for c in ran)
    text = " ".join(res["notes"])
    assert "/dev/sdb3 is encrypted with BitLocker" in text
    assert "Disk Management" in text and "turn off BitLocker" in text and "Device encryption" in text
    assert "decryption finishes" in text
    assert "recovery key" in text
    assert not any("suspend" in n.lower() and "shrink" in n.lower() for n in res["notes"])


def test_ntfsresize_bitlocker_message_does_not_suggest_suspending(monkeypatch):
    disks = engine.disks
    monkeypatch.setattr(disks, "sh", lambda cmd, **kw: (1, "", "ERROR: BitLocker encrypted volume\n"))
    low, why = disks.ntfs_min("/dev/x1")
    assert low == 0 and "turn off BitLocker" in why and "suspend" not in why.lower()


def test_alongside_refuses_bitlocker_partition_even_if_requested(two_disks, monkeypatch, calls):
    disks, _, blkid = two_disks
    monkeypatch.setitem(blkid, "/dev/sdb3", {"TYPE": "BitLocker"})
    with pytest.raises(RuntimeError):
        engine.alongside({"disk": "/dev/sdb", "shrink": "/dev/sdb3", "size": 40 * 1000**3})
    assert not any(c[0] in ("ntfsresize", "sfdisk") for c, _ in calls)


def test_release_mnt_leaves_agents_alone_without_a_target(monkeypatch, calls):
    monkeypatch.setattr(engine, "mounted", lambda p: False)
    engine.release_mnt()
    assert calls == []


def test_release_mnt_only_stops_the_target_keyring_agent(monkeypatch, calls, tmp_path):
    (tmp_path / "etc/pacman.d/gnupg").mkdir(parents=True)
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    state = {"n": 0}

    def mounted(p):
        state["n"] += 1
        return state["n"] == 1

    monkeypatch.setattr(engine, "mounted", mounted)
    engine.release_mnt()
    cmds = [c for c, _ in calls]
    assert ["gpgconf", "--homedir", f"{tmp_path}/etc/pacman.d/gnupg", "--kill", "all"] in cmds
    assert ["fuser", "-kmM", str(tmp_path)] in cmds
    assert not any(c[0] in ("pkill", "killall") for c in cmds)
    assert all(c[0] != "gpgconf" or c[2].startswith(str(tmp_path)) for c in cmds)


def test_release_mnt_skips_gpgconf_when_keyring_missing(monkeypatch, calls, tmp_path):
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    state = {"n": 0}

    def mounted(p):
        state["n"] += 1
        return state["n"] == 1

    monkeypatch.setattr(engine, "mounted", mounted)
    engine.release_mnt()
    assert not any(c[0] == "gpgconf" for c, _ in calls)


@pytest.mark.parametrize("name,server,want,written", [
    ("rolling", engine.STABLE_SERVER, "rolling", []),
    ("stable", engine.STABLE_SERVER, "stable", []),
    ("stable", "https://m.example/stable", "stable", ["/etc/pacman.d/fiordland-stable"]),
])
def test_set_channel_records_the_choice(monkeypatch, tmp_path, name, server, want, written):
    ran, files = [], []
    (tmp_path / "usr" / "bin").mkdir(parents=True)
    (tmp_path / "usr" / "bin" / "fiordland-channel").touch()
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(engine, "write", lambda path, text, mode=0o644: files.append(path))
    monkeypatch.setattr(engine, "CHANNEL", {"name": name, "server": server})
    engine.set_channel()
    assert ran == [("fiordland-channel", want)]
    assert files == written


def test_set_channel_skips_old_base(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(engine, "CHANNEL", {"name": "rolling", "server": engine.STABLE_SERVER})
    engine.set_channel()
    assert ran == []


def test_installed_system_keeps_fiordland_setup():
    assert "rawaru-setup" in engine.PACKAGES
    assert "rawaru" not in engine.PACKAGES


def test_offline_sync_db_is_dropped_so_the_first_update_fetches_a_matching_pair(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    sync = tmp_path / "var/lib/pacman/sync"
    sync.mkdir(parents=True)
    for n in ("fiordland.db", "fiordland.db.sig", "fiordland.files", "core.db", "extra.db"):
        (sync / n).write_text("x")
    ran = []
    monkeypatch.setattr(engine, "chroot", lambda *c, **k: ran.append(c) or "synced\n")
    engine.drop_offline_sync_db()
    assert sorted(p.name for p in sync.iterdir()) == ["core.db", "extra.db"]
    assert ran == [("sh", "-c", "pacman -Syu --noconfirm >/dev/null 2>&1 && echo synced")]


def test_offline_sync_db_refresh_failure_is_not_fatal(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    logged = []
    monkeypatch.setattr(engine, "log", logged.append)
    monkeypatch.setattr(engine, "chroot", lambda *c, **k: "")
    engine.drop_offline_sync_db()
    assert any("first update" in m for m in logged)


def test_offline_sync_db_is_dropped_after_the_apps_are_installed():
    src = open(engine.__file__).read()
    body = src[src.index("def configure("):]
    body = body[:body.index("\ndef ", 1)]
    assert body.index("install_apps(") < body.index("drop_offline_sync_db()")


def test_install_waits_for_the_live_keyring_before_pacstrap(monkeypatch):
    calls = []
    monkeypatch.setattr(engine, "run", lambda cmd, **k: calls.append(cmd) or "")
    monkeypatch.setattr(engine, "status", lambda *a: None)
    real = os.path.exists
    monkeypatch.setattr(engine.os.path, "exists", lambda p: True if p.endswith("pacman-init.service") else real(p))
    engine.wait_for_keyring()
    assert calls == [["sh", "-c", "timeout 300 systemctl start pacman-init.service && echo ready"]]


def test_keyring_wait_is_called_before_pacstrap():
    src = inspect.getsource(engine.pacstrap_once)
    assert src.index("wait_for_keyring()") < src.index("pacstrap_cmd(")


@pytest.mark.parametrize("wm,path", [
    ("sway", ".config/sway/config"), ("labwc", ".config/labwc/autostart"), ("i3", ".config/i3/config"),
    ("bspwm", ".config/bspwm/bspwmrc"), ("openbox", ".config/openbox/autostart"),
    ("awesome", ".xprofile"), ("qtile", ".xprofile"), ("xmonad", ".xprofile"),
    ("herbstluftwm", ".xprofile"), ("fluxbox", ".xprofile"), ("icewm", ".xprofile"), ("enlightenment", ".xprofile"),
])
def test_window_managers_without_xdg_autostart_open_the_setup_welcome(monkeypatch, wm, path):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": wm, "shell": ""}, "kiri", "us")
    text = files[f"/home/kiri/{path}"]
    assert text.count("rawaru --setup --autostart") == 1
    assert text.count("kuaka --tray") == 1


@pytest.mark.parametrize("wm", ["niri", "xfce", "plasma"])
def test_sessions_with_xdg_autostart_get_no_extra_welcome(monkeypatch, wm):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": wm, "shell": ""}, "kiri", "us")
    assert not any("rawaru --setup" in t for t in files.values())


def test_finish_drops_the_passwordless_pacman_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    monkeypatch.setattr(engine, "status", lambda *a: None)
    monkeypatch.setattr(engine, "release_mnt", lambda: None)
    rule = tmp_path / "etc/sudoers.d/99-rawaru-apps"
    rule.parent.mkdir(parents=True)
    rule.write_text("x ALL=(root) NOPASSWD: /usr/bin/pacman\n")
    engine.finish()
    assert not rule.exists()


def test_a_signal_mid_install_drops_the_rule_and_unmounts(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "DRY", False)
    rule = tmp_path / "etc/sudoers.d/99-rawaru-apps"
    rule.parent.mkdir(parents=True)
    rule.write_text("x ALL=(root) NOPASSWD: /usr/bin/pacman\n")
    released = []
    sent = []
    monkeypatch.setattr(engine, "release_mnt", lambda: released.append(1))
    monkeypatch.setattr(engine, "emit", lambda **k: sent.append(k))
    monkeypatch.setattr(engine, "read_config", lambda a: {"disk": "/dev/vda", "disk_size": 0})
    monkeypatch.setattr(engine.checks, "check_target", lambda *a: None)

    def boom(cfg):
        engine.on_signal(15, None)
    monkeypatch.setattr(engine, "partition", boom)
    monkeypatch.setattr(engine.sys, "argv", ["engine.py", "cfg.json"])
    with pytest.raises(SystemExit):
        engine.main()
    assert not rule.exists() and released and sent[-1]["error"] == "The install was stopped"


@pytest.mark.parametrize("name", ["video", "audio", "input", "kvm", "sys", "tty", "disk"])
def test_usernames_that_are_system_groups_are_refused_up_front(name):
    assert engine.checks.username_error(name)


def test_console_keymap_falls_back_to_kbd_then_us(monkeypatch):
    monkeypatch.setattr(engine.glob, "glob", lambda pat, recursive=False: ["x"] if "/ca.map.gz" in pat else [])
    assert engine.console_keymap("gb") == "uk"
    assert engine.console_keymap("ca") == "ca"
    assert engine.console_keymap("zz") == "us"


def test_as_user_uses_a_private_runtime_dir(monkeypatch, tmp_path):
    (tmp_path / "tmp").mkdir()
    calls = []
    monkeypatch.setattr(engine, "MNT", str(tmp_path))
    monkeypatch.setattr(engine, "_RUNTIME", {})
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: calls.append(a))
    engine.as_user("ana", "true")
    engine.as_user("ana", "true")
    rt = calls[0][2]
    assert calls[0][:2] == ("chown", "ana:") and rt.startswith("/tmp/rawaru-rt-")
    assert oct(os.stat(str(tmp_path) + rt).st_mode & 0o777) == "0o700"
    assert f"XDG_RUNTIME_DIR={rt}" in calls[1] and f"XDG_RUNTIME_DIR={rt}" in calls[2]
    assert len([c for c in calls if c[0] == "chown"]) == 1


def test_lxqt_first_login_has_a_window_manager(monkeypatch):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "sddm")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": "lxqt", "shell": ""}, "kiri", "us")
    assert "window_manager=openbox" in files["/etc/xdg/lxqt/session.conf"]
    lxqt = next(d for d in engine.desktops.DESKTOPS if d["id"] == "lxqt")
    assert "openbox" in lxqt["pkgs"]


def test_watermark_scale_matches_the_kernel_default():
    src = inspect.getsource(engine.configure)
    assert "vm.watermark_scale_factor = 10\\n" in src


@pytest.mark.parametrize("wm,shell,hidden", [("niri", "noctalia", True), ("hyprland", "crest", True), ("niri", "none", False), ("hyprland", "hyde", False)])
def test_shells_with_network_widget_hide_nm_applet(monkeypatch, wm, shell, hidden):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "greetd")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": wm, "shell": shell}, "kiri", "us")
    entry = files.get("/home/kiri/.config/autostart/nm-applet.desktop", "")
    assert ("Hidden=true" in entry) is hidden


def test_budgie_labwc_errors_go_to_the_journal_not_an_overlay(monkeypatch):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "lightdm")
    monkeypatch.setattr(engine, "from_system", lambda p: '<labwc_config version="1">\n\t<desktops number="4" />\n</labwc_config>\n' if p.endswith("rc.xml") else "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": "budgie", "shell": ""}, "kiri", "us")
    rc = files["/home/kiri/.config/budgie-desktop/labwc/rc.xml"]
    assert rc.startswith('<labwc_config version="1">\n\t<core>\n\t\t<errorCommand>systemd-cat -t labwc-config</errorCommand>\n\t</core>\n\t<desktops')
    import xml.etree.ElementTree as ET
    assert ET.fromstring(rc).find("core/errorCommand").text == "systemd-cat -t labwc-config"


def test_budgie_without_its_rc_xml_writes_nothing(monkeypatch):
    files = {}
    monkeypatch.setattr(engine, "write", lambda p, text, mode=0o644: files.__setitem__(p, text))
    monkeypatch.setattr(engine, "chroot", lambda *a, **k: None)
    monkeypatch.setattr(engine, "login_manager", lambda d, user, autologin: "lightdm")
    monkeypatch.setattr(engine, "from_system", lambda p: "")
    monkeypatch.setattr(engine, "SERVICES", [])
    engine.desktop({"desktop": "budgie", "shell": ""}, "kiri", "us")
    assert not any("budgie-desktop" in p for p in files)
