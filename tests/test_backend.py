import json
import os
import stat
import subprocess

import pytest

pytest.importorskip("PySide6")

import backend


class Signal:
    def connect(self, fn):
        self.fn = fn


class FakeProcess:
    MergedChannels = 1
    started = []

    def __init__(self, parent=None):
        self.readyReadStandardOutput = Signal()
        self.finished = Signal()
        self.stdin = b""
        self.closed = False

    def setProcessChannelMode(self, mode):
        pass

    def start(self, program, args):
        FakeProcess.started.append([program, *args])

    def waitForStarted(self, ms):
        return True

    def write(self, data):
        self.stdin += bytes(data)

    def closeWriteChannel(self):
        self.closed = True


CFG = {"disk": "/dev/vda", "mode": "erase", "username": "kiri", "hostname": "kea", "password": "Very$ecret;`x`",
       "fullname": "", "locale": "en_US.UTF-8", "keymap": "us", "timezone": "UTC", "desktop": "plasma",
       "shell": "", "kernel": "fiord", "autologin": False, "lowend": True, "greeter": "", "disk_size": 0}


@pytest.fixture(scope="session")
def app():
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def be(monkeypatch, app):
    monkeypatch.setattr(backend, "read_disks", lambda: [])
    monkeypatch.setattr(backend, "QProcess", FakeProcess)
    FakeProcess.started = []
    return backend.Backend(dry_run=True)


def test_install_sends_config_on_stdin_only(be):
    be.install(dict(CFG))
    assert len(FakeProcess.started) == 1
    argv = FakeProcess.started[0]
    assert argv[-1] == "-" and "--dry-run" in argv
    assert not any("ecret" in a for a in argv)
    sent = json.loads(be._proc.stdin)
    assert sent["password"] == CFG["password"]
    assert sent["kernel"] == "arch"


def test_install_unavailable_fiord_falls_back_to_arch(be):
    be.install(dict(CFG, kernel="fiord"))
    assert json.loads(be._proc.stdin)["kernel"] == "arch"
    assert be._proc.closed


def test_install_refuses_bad_config(be):
    be.install(dict(CFG, username="kiri;reboot"))
    be.install(dict(CFG, disk="/dev/sdz"))
    assert FakeProcess.started == []


def test_real_engine_runs_through_sudo_without_shell():
    program, args = backend.engine_command("/usr/lib/rawaru/engine.py", False)
    assert program == "sudo" and args == ["-n", "python3", "/usr/lib/rawaru/engine.py", "-"]


def test_progress_lines(be):
    be._line(json.dumps({"progress": 0.5, "status": "Installing mesa", "log": "hello"}))
    be._line("plain text")
    be._line("[1, 2]")
    assert be.progress == 0.5 and be.status == "Installing mesa"
    assert be._log == ["hello", "plain text", "[1, 2]"]


def test_log_is_private(be, tmp_path, monkeypatch):
    path = tmp_path / "rawaru.log"
    monkeypatch.setattr(backend, "private_log_path", lambda: str(path))
    be._log = ["a", "b"]
    be.saveLog()
    assert path.read_text() == "a\nb\n"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        os.chmod(path, 0o644)
        be.saveLog()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_log_refuses_symlink(be, tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("posix only")
    target = tmp_path / "target"
    target.write_text("keep")
    link = tmp_path / "rawaru.log"
    link.symlink_to(target)
    monkeypatch.setattr(backend, "private_log_path", lambda: str(link))
    with pytest.raises(OSError):
        be.saveLog()
    assert target.read_text() == "keep"


def test_renderer_probe_with_core_application(monkeypatch):
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    monkeypatch.delenv("QT_QUICK_BACKEND", raising=False)
    assert backend.gl_renderer() == ""
    assert app is QCoreApplication.instance()


def test_low_end_detection():
    assert backend.detect_low_end({"RAWARU_LOW_END": "1"}, 64_000_000, "") is True
    assert backend.detect_low_end({"RAWARU_LOW_END": "0"}, 1_000_000, "llvmpipe") is False
    assert backend.detect_low_end({}, 2_000_000, "AMD Radeon") is True
    assert backend.detect_low_end({}, 16_000_000, "llvmpipe (LLVM 19.1.0, 256 bits)") is True
    assert backend.detect_low_end({}, 16_000_000, "AMD Radeon RX 7800 XT") is False
    assert backend.detect_low_end({"QT_QUICK_BACKEND": "software"}, 16_000_000, "") is True


def test_package_available(monkeypatch):
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if cmd[-1] == "linux-fiord" else 1, "", "")

    monkeypatch.setattr(backend.glob, "glob", lambda p: [])
    assert backend.package_available("linux-fiord", run) is True
    assert backend.package_available("crest-greeter", run) is False
    assert backend.package_available("x; reboot", run) is False
    assert all(c[:3] == ["pacman", "-Si", "--"] for c in seen)


def test_slots_use_shared_validators(be):
    assert be.usernameError("root")
    assert be.usernameError("") == ""
    assert be.hostnameError("bad host")
    assert be.passwordError("a\nb")
    assert be.fullnameError("a:b")

def test_parse_wifi_dedupes_and_sorts():
    text = "\n".join([
        " :40:WPA2:kea-house",
        " :82:WPA2:kea-house",
        "*:30:WPA2 WPA3:home\\:5g",
        " :55:--:cafe free wifi",
        " :90:WPA2:",
    ])
    nets = backend.parse_wifi(text)
    assert [n["ssid"] for n in nets] == ["home:5g", "kea-house", "cafe free wifi"]
    assert nets[0]["active"] and nets[0]["secure"]
    assert nets[1]["signal"] == 82
    assert not nets[2]["secure"]


def test_wifi_error_messages():
    assert backend.wifi_error("Error: Connection activation failed: Secrets were required, but not provided.").startswith("Wrong password")
    assert "out of range" in backend.wifi_error("Error: No network with SSID 'x' found.")
    assert backend.wifi_error("boom") == "Couldn't connect, try again"


def test_dry_run_starts_online(monkeypatch):
    monkeypatch.delenv("RAWARU_FAKE_OFFLINE", raising=False)
    b = backend.Backend(dry_run=True)
    assert b.online and b.netChecked and b.hasWifi


def test_dry_run_fake_offline(monkeypatch):
    monkeypatch.setenv("RAWARU_FAKE_OFFLINE", "1")
    b = backend.Backend(dry_run=True)
    assert not b.online


def test_wifi_device_prefers_idle_card():
    text = "enp0s1:ethernet:connected\nwlan1:wifi:connected\nwlan0:wifi:disconnected\np2p-dev-wlan0:wifi-p2p:disconnected"
    assert backend.wifi_device(text) == "wlan0"
    assert backend.wifi_device("wlan1:wifi:connected") == "wlan1"
    assert backend.wifi_device("enp0s1:ethernet:connected") == ""


def test_online_now_trusts_networkmanager(monkeypatch):
    calls = []
    monkeypatch.setattr(backend, "reach", lambda *a, **k: calls.append(1) or True)
    cases = (("full", "", True, 0), ("none", "", False, 0), ("limited", "", True, 1), ("portal", "", True, 1),
             ("unknown", "connected", True, 0), ("unknown", "disconnected", False, 0),
             ("unknown", "connected (local only)", False, 0), ("", "connected", True, 0))
    for conn, state, want, probed in cases:
        calls.clear()

        def fake(args, *a, c=conn, s=state, **k):
            out = c if "CONNECTIVITY" in args else s
            return subprocess.CompletedProcess(args, 0, out + "\n", "")
        monkeypatch.setattr(backend, "nmcli", fake)
        assert backend.online_now() is want
        assert len(calls) == probed


def test_online_now_without_nmcli_probes(monkeypatch):
    monkeypatch.setattr(backend, "reach", lambda *a, **k: True)

    def missing(*a, **k):
        raise FileNotFoundError("nmcli")
    monkeypatch.setattr(backend, "nmcli", missing)
    assert backend.online_now() is True


def test_reach_is_bounded(monkeypatch):
    import time as t
    monkeypatch.setattr(backend.socket, "create_connection", lambda *a, **k: t.sleep(5))
    start = t.monotonic()
    assert backend.reach(("x",), 0.3) is False
    assert t.monotonic() - start < 1


def test_failed_wifi_join_keeps_profile_and_sends_secret_on_stdin(be, monkeypatch):
    from unittest.mock import Mock

    be._dry = False
    commands = []

    def nmcli(args, timeout, **kw):
        commands.append((args, kw))
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(backend, "nmcli", nmcli)
    monkeypatch.setattr(backend.threading, "Thread", lambda target, daemon: Mock(start=target))
    be.connectWifi("test-network", "dummy-secret")
    args, kw = commands[-1]
    assert kw["stdin"] == "dummy-secret\n"
    assert args[0] == "--ask"
    assert all("dummy-secret" not in cmd and "delete" not in cmd for cmd, _ in commands)


SHIM = """#!{py}
import json, os, sys
log = os.environ["SHIM_LOG"]
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
data = sys.stdin.read() if name == "nmcli" and "--ask" in args else ""
with open(os.path.join(log, "calls"), "a") as f:
    f.write(json.dumps({{"argv": [name, *args], "stdin": data}}) + "\\n")
if name == "sudo":
    assert args[0] == "-n"
    os.execvp(args[1], args[1:])
prof = os.path.join(log, "profiles")
rows = open(prof).read().splitlines()
if args[:4] == ["-t", "-f", "DEVICE,TYPE,STATE", "device"]:
    print("wlan0:wifi:disconnected")
elif args[:4] == ["-t", "-f", "UUID,TYPE", "connection"]:
    print("\\n".join(rows))
elif args[:4] == ["-t", "-f", "CONNECTIVITY", "general"]:
    print("full")
elif args[:3] == ["connection", "delete", "uuid"]:
    open(prof, "w").write("".join(r + "\\n" for r in rows if not r.startswith(args[3] + ":")))
elif "connect" in args:
    open(prof, "a").write("33333333-3333-3333-3333-333333333333:802-11-wireless\\n")
    sys.stdout.write("Password: " + "*" * len(data.strip()) + "\\n")
    if data.strip() != os.environ.get("SHIM_GOOD", ""):
        sys.stderr.write("Error: Connection activation failed: Secrets were required, but not provided.\\n")
        sys.exit(4)
"""


@pytest.fixture
def shim(tmp_path, monkeypatch):
    import sys
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name in ("sudo", "nmcli"):
        f = bindir / name
        f.write_text(SHIM.format(py=sys.executable))
        f.chmod(0o755)
    (tmp_path / "profiles").write_text(
        "11111111-1111-1111-1111-111111111111:802-11-wireless\n22222222-2222-2222-2222-222222222222:802-3-ethernet\n")
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setenv("SHIM_LOG", str(tmp_path))
    monkeypatch.setattr(backend.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(backend.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)})())

    def calls():
        f = tmp_path / "calls"
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []

    return tmp_path, calls


def join(be, ssid, password):
    got = []
    be._dry = False
    be.wifiConnected.connect(lambda ok, msg: got.append((ok, msg)))
    be.connectWifi(ssid, password)
    return got[-1]


def test_wifi_secret_never_reaches_any_argv_or_log(be, shim, monkeypatch):
    tmp, calls = shim
    monkeypatch.setattr(backend, "private_log_path", lambda: str(tmp / "rawaru.log"))
    secret = "Dummy-Secret-7fa1"
    assert join(be, "test-network", secret) == (False, "Wrong password, try again")
    seen = calls()
    assert seen and all(secret not in " ".join(c["argv"]) for c in seen)
    joins = [c for c in seen if "connect" in c["argv"]]
    assert [c["argv"][0] for c in joins] == ["sudo", "nmcli"]
    assert joins[0]["argv"][:3] == ["sudo", "-n", "nmcli"]
    assert joins[1]["stdin"] == secret + "\n"
    assert all(c["stdin"] == "" for c in seen if c is not joins[1])
    assert secret not in "\n".join(be._log)
    be.saveLog()
    assert secret not in (tmp / "rawaru.log").read_text()


def test_failed_wifi_join_only_removes_the_profile_it_created(be, shim):
    tmp, calls = shim
    join(be, "test-network", "wrong-pass-1")
    deletes = [c["argv"] for c in calls() if "delete" in c["argv"]]
    assert [d[-4:] for d in deletes if d[0] == "nmcli"] == [["connection", "delete", "uuid", "33333333-3333-3333-3333-333333333333"]]
    left = (tmp / "profiles").read_text()
    assert "11111111-1111-1111-1111-111111111111" in left
    assert "22222222-2222-2222-2222-222222222222" in left
    assert "33333333" not in left


def test_successful_wifi_join_keeps_its_profile(be, shim, monkeypatch):
    tmp, calls = shim
    monkeypatch.setenv("SHIM_GOOD", "right-pass-1")
    assert join(be, "test-network", "right-pass-1") == (True, "")
    assert not any("delete" in c["argv"] for c in calls())
    assert "33333333" in (tmp / "profiles").read_text()


def test_wifi_cleanup_is_skipped_when_profiles_cannot_be_listed(monkeypatch):
    commands = []

    def nmcli(args, timeout=30, **kw):
        commands.append(args)
        return subprocess.CompletedProcess(args, 8, "", "Error: NetworkManager is not running.")

    monkeypatch.setattr(backend, "nmcli", nmcli)
    assert backend.forget_new_profiles(None) == []
    assert backend.forget_new_profiles({"a"}) == []
    assert not any("delete" in c for c in commands)


@pytest.mark.parametrize("ssid", ["-a", "--as", "-ask", "--ask"])
def test_ssid_that_nmcli_reads_as_an_option_is_not_passed(be, shim, ssid):
    tmp, calls = shim
    ok, msg = join(be, ssid, "dummy-secret")
    assert not ok and msg
    assert not any("connect" in c["argv"] for c in calls())


@pytest.mark.parametrize("ssid", ["-dash", "--asking", "-A", "--"])
def test_other_dash_ssids_still_reach_nmcli(be, shim, ssid):
    tmp, calls = shim
    join(be, ssid, "dummy-secret")
    joins = [c["argv"] for c in calls() if "connect" in c["argv"] and c["argv"][0] == "nmcli"]
    assert joins and joins[0][joins[0].index("connect") + 1] == ssid


def test_slow_frames_switch_to_low_end(monkeypatch, be):
    b = be
    seen = []
    b.slowGfxChanged.connect(lambda: seen.append(b.slowGfx))
    clock = [100.0]
    monkeypatch.setattr(backend.time, "monotonic", lambda: clock[0])
    for _ in range(backend.SLOW_FRAME_SAMPLES + 1):
        clock[0] += 0.016
        b._frame()
    assert b.slowGfx is False
    for _ in range(backend.SLOW_FRAME_SAMPLES + 1):
        clock[0] += 0.08
        b._frame()
    assert b.slowGfx is True and seen == [True]


def test_idle_gaps_are_not_slow_frames(monkeypatch, be):
    b = be
    clock = [100.0]
    monkeypatch.setattr(backend.time, "monotonic", lambda: clock[0])
    for _ in range(backend.SLOW_FRAME_SAMPLES * 3):
        clock[0] += 2.0
        b._frame()
    assert b.slowGfx is False


def test_soft_wallpaper_is_small_and_opaque(tmp_path, app):
    from PySide6.QtGui import QColor, QImage
    src = tmp_path / "w.png"
    img = QImage(400, 200, QImage.Format_ARGB32)
    img.fill(QColor("#4080c0"))
    img.save(str(src))
    out = backend.soft_wallpaper(str(src), "#1b1c1e", 48)
    assert out.startswith("file://")
    small = QImage(out[len("file://"):])
    assert small.width() == 48 and not small.hasAlphaChannel()
    assert backend.soft_wallpaper(str(tmp_path / "missing.png"), "#1b1c1e", 48) == ""


def test_install_fills_missing_disk_size(be):
    be.install(dict(CFG))
    sent = json.loads(be._proc.stdin)
    assert sent["disk_size"] == 32 * 1000**3


def test_install_keeps_given_disk_size(be):
    be.install(dict(CFG, disk_size=5))
    sent = json.loads(be._proc.stdin)
    assert sent["disk_size"] == 5
