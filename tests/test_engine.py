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


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        assert isinstance(cmd, list) and all(isinstance(a, str) for a in cmd)
        assert kw.get("shell") is not True
        seen.append((cmd, kw.get("input")))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    monkeypatch.setattr(engine, "DRY", False)
    return seen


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


def test_packages_default_cachyos():
    pkgs = engine.build_packages(dict(CFG, shell=None, greeter=""), "amd", True, nvidia(), [])
    assert "linux-cachyos" in pkgs and "linux-cachyos-nvidia-open" in pkgs
    assert "fiordland-gaming" in pkgs and "amd-ucode" in pkgs and "efibootmgr" in pkgs
    assert len(pkgs) == len(set(pkgs))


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

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHk9zQ2mX4tH0b6yq9w1Yb6s7mJ2nq0bq1hX8m9fP3kA kiri@kea"
SERVER = {"disk": "/dev/vda", "username": "kiri", "password": "s3cret", "profile": "server"}


def test_server_config_defaults_to_lts_and_password_ssh():
    cfg = engine.checks.validate_config(dict(SERVER))
    assert cfg["kernel"] == "lts" and cfg["desktop"] == "" and cfg["ssh_password"] is True
    assert cfg["autologin"] is False and cfg["greeter"] == ""


def test_server_config_with_keys_turns_off_password_ssh():
    cfg = engine.checks.validate_config(dict(SERVER, ssh_keys=[KEY], kernel="fiord"))
    assert cfg["ssh_keys"] == [KEY] and cfg["ssh_password"] is False
    assert engine.checks.validate_config(dict(SERVER, ssh_keys=[KEY], ssh_password=True))["ssh_password"] is True


@pytest.mark.parametrize("bad", [["ssh-ed25519 AAAA\nroot"], ["not a key"], "ssh-ed25519 AAAA", [KEY + "\nssh-rsa x"]])
def test_server_config_rejects_bad_keys(bad):
    with pytest.raises(ValueError):
        engine.checks.validate_config(dict(SERVER, ssh_keys=bad))


def test_server_rejects_desktop_kernels():
    with pytest.raises(ValueError):
        engine.checks.validate_config(dict(SERVER, kernel="cachyos"))


def test_server_packages(monkeypatch):
    monkeypatch.setitem(engine.PROFILE, "server", True)
    cfg = engine.checks.validate_config(dict(SERVER))
    pkgs = engine.build_packages(cfg, "amd", True, ["mesa"], ["qemu-guest-agent", "spice-vdagent"])
    assert "linux-lts" in pkgs and "fiordland-server" in pkgs and "amd-ucode" in pkgs
    for p in ("linux", "mesa", "spice-vdagent", "firefox", "fiordland-desktop", "fiordland-base", "flatpak", "pipewire"):
        assert p not in pkgs
    fiord = engine.build_packages(dict(cfg, kernel="fiord"), "", False, [], [])
    assert "linux-fiord" in fiord and "linux-lts" in fiord


def test_sshd_config():
    assert "PasswordAuthentication no" in engine.sshd_config(False)
    assert "PermitRootLogin no" in engine.sshd_config(True)
    with pytest.raises(ValueError):
        engine.authorized_keys(["ssh-rsa x\ncommand=evil"])


def test_server_dashboard_is_default_on_and_lan_only(monkeypatch, calls):
    monkeypatch.setitem(engine.PROFILE, "server", True)
    cfg = engine.checks.validate_config(dict(SERVER))
    assert cfg["dashboard"] is True
    assert "cockpit" in engine.build_packages(cfg, "", True, [], [])
    off = engine.checks.validate_config(dict(SERVER, dashboard=False))
    assert "cockpit" not in engine.build_packages(off, "", True, [], [])
    assert engine.checks.validate_config(dict(CFG))["dashboard"] is False
    monkeypatch.setattr(engine, "SERVICES", [])
    monkeypatch.setattr(engine, "write", lambda *a, **k: None)
    monkeypatch.setattr(engine, "home", lambda *a, **k: None)
    engine.server(cfg, "kiri")
    ufw = [c for c, _ in calls if "ufw" in c]
    assert any("9090" in c and "192.168.0.0/16" in c for c in ufw)
    assert not any("9090" in c and "any" == c[c.index("from") + 1] for c in ufw if "from" in c)
    assert "cockpit.socket" in engine.SERVICES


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
