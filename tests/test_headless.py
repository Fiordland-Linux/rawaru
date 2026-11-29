import json
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import headless
import web

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILmQJt3PgSnPV+ASY6vmuMNI7HeIVzKCuIcWpTuzs7lV me@pc"


def base(**kw):
    cfg = {"disk": "/dev/sda", "disk_size": 64 * 1024 ** 3, "hostname": "box", "username": "kiri",
           "password": "hunter22", "timezone": "UTC", "keymap": "us"}
    cfg.update(kw)
    return cfg


def test_server_config_defaults():
    cfg = headless.server_config(base())
    assert cfg["profile"] == "server"
    assert cfg["channel"] == "stable"
    assert cfg["kernel"] == "lts"
    assert cfg["ssh_password"] is True
    assert cfg["dashboard"] is True


def test_server_config_forces_server_profile():
    cfg = headless.server_config(base(profile="desktop", desktop="hyprland"))
    assert cfg["profile"] == "server"
    assert cfg["desktop"] == ""


def test_server_config_key_string():
    cfg = headless.server_config(base(ssh_keys=KEY + "\n# note\n"))
    assert cfg["ssh_keys"] == [KEY]
    assert cfg["ssh_password"] is False


def test_server_config_rejects_bad():
    with pytest.raises(ValueError):
        headless.server_config(["nope"])
    with pytest.raises(ValueError):
        headless.server_config(base(ssh_keys="ssh-ed25519 nope"))


def test_auto_disk(monkeypatch):
    monkeypatch.setattr(headless, "disks", lambda: [{"path": "/dev/vda", "size": 9 * 1024 ** 3, "label": "x"}])
    cfg = headless.server_config(base(disk="auto", disk_size=None))
    assert cfg["disk"] == "/dev/vda"
    monkeypatch.setattr(headless, "disks", lambda: [])
    with pytest.raises(ValueError):
        headless.server_config(base(disk="auto"))


def test_github_user_validated():
    for bad in ("", "a/b", "../x", "-x", None, "a" * 50):
        with pytest.raises(ValueError):
            headless.github_keys(bad)


def test_summary_has_no_password():
    cfg = headless.server_config(base(ssh_keys=[KEY]))
    text = repr(headless.summary(cfg))
    assert "hunter22" not in text
    assert "1 key, password login off" in text


def test_allowed_clients():
    for ip in ("127.0.0.1", "192.168.1.5", "10.0.0.2", "fe80::1", "::1", "::ffff:192.168.1.9"):
        assert web.allowed(ip)
    for ip in ("8.8.8.8", "2606:4700::1", "::ffff:1.1.1.1", "nope"):
        assert not web.allowed(ip)


def test_host_header():
    for h in ("192.168.1.5", "192.168.1.5:80", "[fe80::1]:80", "localhost:8080", "fiordland-install.local"):
        assert web.host_ok(h)
    for h in ("evil.com", "evil.com:80", "", None, "fiordland-install.local.evil.com"):
        assert not web.host_ok(h)


def test_reinstall_source(monkeypatch, tmp_path):
    f = tmp_path / "cmdline"
    monkeypatch.setattr("builtins.open", lambda p, *a, **k: (__import__("io").open(f, *a, **k) if p == "/proc/cmdline"
                                                            else __import__("io").open(p, *a, **k)))
    f.write_text("quiet img_dev=UUID=1b2c3d4e-aaaa-bbbb-cccc-111122223333 img_loop=/@/var/lib/fiordland/reinstall/fiordland-server.iso fiordland.reinstall=1\n")
    assert headless.reinstall_source() == ("1b2c3d4e-aaaa-bbbb-cccc-111122223333", "/@/var/lib/fiordland/reinstall/fiordland-server.iso")
    f.write_text("img_dev=UUID=1b2c3d4e img_loop=/x.iso\n")
    assert headless.reinstall_source() is None
    f.write_text("img_dev=/dev/sda1 img_loop=/x.iso fiordland.reinstall=1\n")
    assert headless.reinstall_source() is None
    f.write_text("img_dev=UUID=1b2c3d4e img_loop=/../$(x).iso fiordland.reinstall=1\n")
    assert headless.reinstall_source() is None


def test_install_log_is_private_and_not_followed(monkeypatch, tmp_path):
    log = tmp_path / "install.log"
    monkeypatch.setattr(headless, "LOG", str(log))
    log.write_text("old\n")
    os.chmod(log, 0o644)
    with headless.open_log() as f:
        f.write("new\n")
    assert stat.S_IMODE(os.stat(log).st_mode) == 0o600
    assert log.read_text() == "old\nnew\n"
    log.unlink()
    victim = tmp_path / "victim"
    victim.write_text("keep\n")
    log.symlink_to(victim)
    with headless.open_log() as f:
        f.write("evil\n")
    assert victim.read_text() == "keep\n"


def test_scan_mounts_are_read_only_and_inert(monkeypatch, tmp_path):
    lsblk = {"blockdevices": [{"path": "/dev/sdz", "fstype": None, "type": "disk", "children": [
        {"path": "/dev/sdz1", "fstype": "vfat", "type": "part"},
        {"path": "/dev/sdz2", "fstype": "ext4", "type": "part"},
        {"path": "/dev/sdz3", "fstype": "ntfs", "type": "part"}]}]}
    monkeypatch.setattr(headless, "sh", lambda cmd, timeout=30: json.dumps(lsblk))
    monkeypatch.setattr(headless.tempfile, "mkdtemp", lambda prefix="": str(tmp_path / "m"))
    (tmp_path / "m").mkdir()
    ran = []

    def fake_run(cmd, *a, **k):
        ran.append(cmd)
        return type("R", (), {"returncode": 32})()
    monkeypatch.setattr(headless.subprocess, "run", fake_run)
    assert headless.scan_partitions() is None
    mounts = {c[-2]: c[2].split(",") for c in ran if c[0] == "mount"}
    assert set(mounts) == {"/dev/sdz1", "/dev/sdz2", "/dev/sdz3"}
    for opts in mounts.values():
        assert {"ro", "nosuid", "nodev", "noexec"} <= set(opts)
    assert "noload" in mounts["/dev/sdz2"] and "noload" not in mounts["/dev/sdz1"]
