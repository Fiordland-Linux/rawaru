import json
import os
import stat
import subprocess
import sys

import pytest

import apps
import setuplib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KERNELS = [
    {"id": "fiord", "name": "Fiordland", "desc": "Default", "installed": True, "running": True, "default": True,
     "source": "fiordland", "nvidia_ok": True, "note": ""},
    {"id": "cachyos-eac", "name": "CachyOS for Fortnite", "desc": "EAC", "installed": False, "running": False,
     "default": False, "source": "cachyos", "nvidia_ok": False, "note": "No NVIDIA"},
    {"id": "Bad Id;rm", "name": "x"},
    "junk",
]

EAC = {"ready": False, "guide": "https://fiordlandlinux.org/docs/fortnite", "checks": [
    {"id": "kernel", "label": "Kernel", "ok": False, "detail": "default", "fix": "switch kernel"},
    {"id": "map", "label": "Maps", "ok": True, "detail": "1", "fix": ""}]}


def script(path, body):
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


@pytest.fixture
def bin(tmp_path, monkeypatch):
    d = tmp_path / "bin"
    d.mkdir()
    monkeypatch.setenv("PATH", f"{d}:/usr/bin:/bin")
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "calls.log"))
    script(d / "pkexec", 'echo "pkexec $*" >> "$FAKE_LOG"\np=$1; shift; exec "$(basename "$p")" "$@"\n')
    return d


def calls(tmp_path):
    p = tmp_path / "calls.log"
    return p.read_text().splitlines() if p.exists() else []


@pytest.fixture
def empty_path(tmp_path, monkeypatch):
    d = tmp_path / "empty"
    d.mkdir()
    monkeypatch.setenv("PATH", str(d))


def test_show_at_login_defaults_to_on(tmp_path):
    p = str(tmp_path / "fiordland" / "setup.toml")
    assert setuplib.show_at_login(p) is True
    setuplib.set_show_at_login(False, p)
    assert setuplib.show_at_login(p) is False
    assert open(p).read() == "show_at_login = false\n"
    setuplib.set_show_at_login(True, p)
    assert setuplib.show_at_login(p) is True


def test_show_at_login_keeps_other_settings(tmp_path):
    p = tmp_path / "setup.toml"
    p.write_text('name = "x"\n\n[extra]\nkey = 1\n')
    setuplib.set_show_at_login(False, str(p))
    text = p.read_text()
    assert text.index("show_at_login") < text.index("[extra]")
    assert 'name = "x"' in text and "key = 1" in text
    setuplib.set_show_at_login(True, str(p))
    assert p.read_text().count("show_at_login") == 1


def test_show_at_login_survives_a_broken_file(tmp_path):
    p = tmp_path / "setup.toml"
    p.write_text("show_at_login = = nope")
    assert setuplib.show_at_login(str(p)) is True
    p.write_text("show_at_login = false")
    assert setuplib.show_at_login(str(p)) is False


def test_config_path_follows_xdg(tmp_path):
    assert setuplib.config_path({"XDG_CONFIG_HOME": "/x"}) == "/x/fiordland/setup.toml"
    assert setuplib.config_path({"HOME": "/h"}) == "/h/.config/fiordland/setup.toml"


def test_autostart_respects_the_toggle_and_the_live_iso(tmp_path, monkeypatch):
    monkeypatch.setattr(setuplib.os, "geteuid", lambda: 1000)
    p = str(tmp_path / "setup.toml")
    assert setuplib.should_autostart(p, live=False) is True
    assert setuplib.should_autostart(p, live=True) is False
    setuplib.set_show_at_login(False, p)
    assert setuplib.should_autostart(p, live=False) is False


def test_autostart_never_runs_as_root(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert setuplib.should_autostart(str(tmp_path / "x.toml"), live=False) is False


def test_live_iso_detection(tmp_path):
    cmd = tmp_path / "cmdline"
    cmd.write_text("quiet archisobasedir=arch")
    assert setuplib.on_live_iso(str(cmd), str(tmp_path / "none")) is True
    cmd.write_text("quiet root=/dev/sda1")
    assert setuplib.on_live_iso(str(cmd), str(tmp_path / "none")) is False
    assert setuplib.on_live_iso(str(cmd), str(tmp_path)) is True


def test_run_setup_refuses_root(monkeypatch, capsys):
    import rawaru
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert rawaru.run_setup(["--setup"]) == 1
    assert "not as root" in capsys.readouterr().err


def test_run_setup_autostart_exits_when_disabled(tmp_path, monkeypatch):
    import rawaru
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    setuplib.set_show_at_login(False)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert rawaru.run_setup(["--setup", "--autostart"]) == 0


def test_run_setup_autostart_shows_a_notification_instead_of_the_window(tmp_path, monkeypatch):
    import rawaru
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(setuplib, "should_autostart", lambda: True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "notify-send").write_text("#!/bin/sh\n")
    (bin_dir / "notify-send").chmod(0o755)
    calls = []
    env = {"PATH": str(bin_dir)}
    assert rawaru.run_setup(["--setup", "--autostart"], env=env, execvp=lambda *a: calls.append(a)) == 0
    assert calls and calls[0][0] == "sh"
    script = calls[0][1][2]
    assert "notify-send" in script and "exec rawaru --setup" in script
    assert "|| exec rawaru --setup" in script


def test_notify_first_falls_back_to_the_window():
    import rawaru
    assert rawaru.notify_first(["--autostart"], {"PATH": "/nonexistent"}, False) is False
    assert rawaru.notify_first(["--autostart", "--window"], {"PATH": "/usr/bin"}, False) is False
    assert rawaru.notify_first(["--autostart"], {"PATH": "/usr/bin", "RAWARU_SETUP_WINDOW": "1"}, False) is False
    assert rawaru.notify_first(["--autostart"], {"PATH": "/usr/bin"}, True) is False


def test_budgie_gets_the_window_because_it_expires_lasting_notifications():
    import rawaru
    assert rawaru.notify_first(["--autostart"], {"PATH": "/usr/bin", "XDG_CURRENT_DESKTOP": "Budgie:GNOME"}, False) is False


def test_welcome_script_opens_setup_only_when_asked(tmp_path):
    import rawaru
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    (bin_dir / "rawaru").write_text(f"#!/bin/sh\necho opened >> {log}\n")
    (bin_dir / "rawaru").chmod(0o755)
    for answer, code, opened in (("default", 0, True), ("open", 0, True), ("", 0, False), ("", 1, True)):
        log.write_text("")
        (bin_dir / "notify-send").write_text(f"#!/bin/sh\necho '{answer}'\nexit {code}\n")
        (bin_dir / "notify-send").chmod(0o755)
        subprocess.run(["sh", "-c", rawaru.WELCOME], env={"PATH": f"{bin_dir}:/usr/bin:/bin"}, check=False)
        assert (log.read_text() == "opened\n") is opened, (answer, code)


def test_setup_mode_does_not_import_install_code():
    code = ("import sys; sys.path.insert(0, %r); import rawaru, setuplib, setupbackend;"
            "print(sorted(m for m in ('engine','backend','disks','checks','desktops') if m in sys.modules))" % ROOT)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    assert out.stdout.strip() == "[]", out.stderr


def test_safe_url():
    assert setuplib.safe_url("https://fiordlandlinux.org/docs")
    assert not setuplib.safe_url("http://fiordlandlinux.org")
    assert not setuplib.safe_url("file:///etc/passwd")
    assert not setuplib.safe_url("https://a.org/x y")
    assert not setuplib.safe_url("https://a.org/;rm -rf")
    assert not setuplib.safe_url(None)
    assert setuplib.safe_url("https://discord.gg/abc")
    assert setuplib.safe_url("https://www.fiordlandlinux.org/docs/fortnite")
    assert not setuplib.safe_url("https://evil.example/docs")
    assert not setuplib.safe_url("https://fiordlandlinux.org.evil.example/")
    assert not setuplib.safe_url("https://evilfiordlandlinux.org/")


def test_welcome_lock_allows_one(tmp_path):
    code = ("import sys,setuplib,time;ok=setuplib.welcome_lock(sys.argv[1]);print(ok,flush=True);"
            "time.sleep(3) if ok else None")
    env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    first = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE, text=True, env=env)
    assert first.stdout.readline().strip() == "True"
    second = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, env=env)
    assert second.stdout.strip() == "False"
    first.kill()
    first.wait()
    third = subprocess.run([sys.executable, "-c", code.replace("time.sleep(3)", "None"), str(tmp_path)],
                           capture_output=True, text=True, env=env)
    assert third.stdout.strip() == "True"


def test_welcome_lock_without_runtime_dir_does_not_block(tmp_path):
    assert setuplib.welcome_lock(str(tmp_path / "missing"))


def test_kernel_list_parses_the_contract(bin):
    script(bin / "fiordland", f'echo "fiordland $*" >> "$FAKE_LOG"\ncat <<\'EOF\'\n{json.dumps(KERNELS)}\nEOF\n')
    got = setuplib.kernel_list()
    assert got["state"] == "ready"
    assert [k["id"] for k in got["kernels"]] == ["fiord", "cachyos-eac"]
    eac = got["kernels"][1]
    assert eac["source"] == "cachyos" and eac["nvidia_ok"] is False and eac["installed"] is False
    assert got["kernels"][0]["running"] and got["kernels"][0]["default"]


def test_kernel_list_passes_the_right_arguments(bin, tmp_path):
    script(bin / "fiordland", 'echo "fiordland $*" >> "$FAKE_LOG"\necho "[]"\n')
    setuplib.kernel_list()
    assert calls(tmp_path) == ["fiordland kernel list --json"]


def test_kernel_list_degrades_without_the_cli(empty_path):
    got = setuplib.kernel_list()
    assert got["state"] == "missing" and got["kernels"] == []
    assert "not installed" in got["message"]


def test_kernel_list_reports_failures_and_garbage(bin):
    script(bin / "fiordland", 'echo "no network" >&2\nexit 3\n')
    got = setuplib.kernel_list()
    assert got["state"] == "error" and got["message"] == "no network"
    script(bin / "fiordland", "echo 'not json'\n")
    assert setuplib.kernel_list()["state"] == "error"
    script(bin / "fiordland", 'echo \'{"a": 1}\'\n')
    assert setuplib.kernel_list()["state"] == "error"


def test_kernel_use_command():
    assert setuplib.kernel_use_cmd("cachyos-eac") == ["pkexec", "/usr/lib/fiordland/kernel", "use", "cachyos-eac", "--yes"]
    for bad in ("", "-x", "a b", "a;b", "../x", None, "A"):
        with pytest.raises(ValueError):
            setuplib.kernel_use_cmd(bad)


def test_stream_collects_lines_and_exit_code(bin):
    script(bin / "tool", 'echo one\necho two >&2\nexit 4\n')
    got = []
    assert setuplib.stream(["tool"], got.append) == 4
    assert got == ["one", "two"]


def test_stream_handles_a_missing_program(empty_path):
    got = []
    assert setuplib.stream(["nothing-here"], got.append) == 127
    assert "not installed" in got[0]


def test_eac_check_parses_the_contract(bin, tmp_path):
    script(bin / "fiordland", f'echo "fiordland $*" >> "$FAKE_LOG"\ncat <<\'EOF\'\n{json.dumps(EAC)}\nEOF\n')
    got = setuplib.eac_check()
    assert calls(tmp_path) == ["fiordland gaming eac-check --json"]
    assert got["state"] == "ready" and got["ready"] is False
    assert [c["id"] for c in got["checks"]] == ["kernel", "map"]
    assert got["checks"][0]["fix"] == "switch kernel" and got["checks"][1]["ok"] is True
    assert got["guide"] == "https://fiordlandlinux.org/docs/fortnite"


def test_eac_check_reads_the_checklist_when_the_pc_is_not_ready(bin):
    script(bin / "fiordland", f"cat <<'EOF'\n{json.dumps(EAC)}\nEOF\nexit 1\n")
    got = setuplib.eac_check()
    assert got["state"] == "ready" and got["ready"] is False
    assert [c["id"] for c in got["checks"]] == ["kernel", "map"]


def test_fiordland_json_reports_a_crash_without_json(bin):
    script(bin / "fiordland", "echo 'boom: it broke' >&2\nexit 2\n")
    got = setuplib.eac_check()
    assert got["state"] == "error" and got["message"] == "boom: it broke"


def test_eac_ready_requires_every_check(bin):
    data = dict(EAC, ready=True)
    script(bin / "fiordland", f"cat <<'EOF'\n{json.dumps(data)}\nEOF\n")
    assert setuplib.eac_check()["ready"] is False
    data["checks"] = [dict(c, ok=True) for c in EAC["checks"]]
    script(bin / "fiordland", f"cat <<'EOF'\n{json.dumps(data)}\nEOF\n")
    assert setuplib.eac_check()["ready"] is True


def test_eac_drops_an_unsafe_guide_link(bin):
    data = dict(EAC, guide="javascript:alert(1)")
    script(bin / "fiordland", f"cat <<'EOF'\n{json.dumps(data)}\nEOF\n")
    assert setuplib.eac_check()["guide"] == ""


def test_eac_check_degrades_without_the_cli(empty_path):
    got = setuplib.eac_check()
    assert got["state"] == "missing" and got["checks"] == [] and got["ready"] is False


def test_installed_keys_reads_pacman_and_flatpak(bin):
    script(bin / "pacman", "printf 'steam\\nfirefox\\n'\n")
    script(bin / "flatpak", "printf 'com.heroicgameslauncher.hgl\\n'\n")
    keys = setuplib.installed_keys()
    assert keys["pacman:steam"] and keys["aur:firefox"] and keys["flatpak:com.heroicgameslauncher.hgl"]
    assert "pacman:vlc" not in keys and "script:quadra" not in keys


def test_installed_keys_notices_the_quadra_script(bin):
    script(bin / "pacman", "exit 1\n")
    script(bin / "flatpak", "exit 1\n")
    script(bin / "quadra", "exit 0\n")
    assert setuplib.installed_keys()["script:quadra"] is True


@pytest.fixture
def installer(bin, tmp_path, monkeypatch):
    monkeypatch.setattr(setuplib, "TERMINALS", (("faketerm", ["-e"]),))
    script(bin / "faketerm", 'echo "faketerm $*" >> "$FAKE_LOG"\nshift\nexec "$@"\n')
    script(bin / "pacman", 'echo "pacman $*" >> "$FAKE_LOG"\ncase "$*" in *broken*) exit 1;; esac\n')
    script(bin / "flatpak", 'echo "flatpak $*" >> "$FAKE_LOG"\ncase "$*" in *Bad*) exit 1;; esac\n')
    script(bin / "tawaki", 'echo "tawaki $*" >> "$FAKE_LOG"\nfor p; do case "$p" in -*|install|aur|badaur) ;; *) touch "$FAKE_DB/$p";; esac; done\n')
    (tmp_path / "db").mkdir()
    monkeypatch.setenv("FAKE_DB", str(tmp_path / "db"))
    return tmp_path


def pick(source, pkg):
    return {"source": source, "pkg": pkg, "name": pkg}


def run_install(picks):
    states, lines = {}, []
    db = os.environ.get("FAKE_DB", "")
    res = setuplib.install_picks(picks, lambda k, s: states.__setitem__(k, s), lines.append, installed_fn=lambda p: os.path.exists(os.path.join(db, p)))
    return res, states, lines


def test_install_pacman_batches_through_pkexec(installer):
    res, states, _ = run_install([pick("pacman", "steam"), pick("pacman", "lutris")])
    assert calls(installer) == ["pkexec /usr/bin/pacman -Syu --needed --noconfirm steam lutris", "pacman -Syu --needed --noconfirm steam lutris"]
    assert all(v["ok"] for v in res.values()) and set(states.values()) == {"done"}


def test_install_pacman_falls_back_to_one_by_one(installer):
    res, states, _ = run_install([pick("pacman", "steam"), pick("pacman", "broken")])
    assert res["pacman:steam"]["ok"] and not res["pacman:broken"]["ok"]
    assert states["pacman:broken"] == "failed" and states["pacman:steam"] == "done"
    assert "pkexec /usr/bin/pacman -Syu --needed --noconfirm steam" in calls(installer)


def test_install_flatpak_is_system_wide(installer):
    res, states, _ = run_install([pick("flatpak", "com.heroicgameslauncher.hgl"), pick("flatpak", "com.Bad.App")])
    assert "flatpak install --system --noninteractive -y flathub com.heroicgameslauncher.hgl" in calls(installer)
    assert res["flatpak:com.heroicgameslauncher.hgl"]["ok"] and not res["flatpak:com.Bad.App"]["ok"]


def test_install_aur_runs_tawaki_in_a_terminal_without_root(installer):
    res, states, lines = run_install([pick("aur", "visual-studio-code-bin"), pick("aur", "badaur")])
    log = calls(installer)
    assert any(l.startswith("faketerm -e /bin/bash -c") for l in log)
    assert "tawaki install --from aur visual-studio-code-bin badaur" in log
    assert not any("pkexec" in l or "sudoers" in l for l in log)
    assert res["aur:visual-studio-code-bin"]["ok"] and not res["aur:badaur"]["ok"]


def test_install_aur_rejects_odd_names(installer):
    with pytest.raises(ValueError):
        run_install([pick("aur", "foo;rm")])
    with pytest.raises(ValueError):
        setuplib.aur_cmd(["-rf"])
    assert not any(l.startswith("faketerm") for l in calls(installer))


def test_install_aur_without_a_terminal(installer, monkeypatch):
    monkeypatch.setattr(setuplib, "TERMINALS", (("no-such-term-here", []),))
    res, states, lines = run_install([pick("aur", "foo")])
    assert res["aur:foo"]["ok"] is False
    assert any("terminal" in l for l in lines)


def test_install_script_source_matches_the_installer(installer, bin):
    script(bin / "bash", 'echo "bash $*" >> "$FAKE_LOG"\n')
    res, _, _ = run_install([pick("script", "quadra")])
    assert f"bash -c {apps.SCRIPTS['quadra']}" in calls(installer)
    assert res["script:quadra"]["ok"]


def test_install_rejects_invalid_picks(installer):
    with pytest.raises(ValueError):
        run_install([pick("pacman", "x; rm -rf /")])
    with pytest.raises(ValueError):
        run_install([pick("script", "unknown")])
    assert calls(installer) == []


def test_install_reports_a_missing_pkexec(installer, bin):
    os.unlink(bin / "pkexec")
    os.environ["PATH"] = str(bin)
    res, _, lines = run_install([pick("pacman", "steam")])
    assert res["pacman:steam"]["ok"] is False
    assert any("pkexec" in l for l in lines)


QT_SCRIPT = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
import rawaru
from setupbackend import SetupBackend
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
be = SetupBackend(dry_run=False, config=sys.argv[2])
engine = rawaru.build_setup(be)
win = engine.rootObjects()[0]
ctx = engine.contextForObject(win)
def pump(s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
def ev(code):
    e = QQmlExpression(ctx, win, code)
    v = e.evaluate()
    if e.hasError():
        raise SystemExit(e.error().toString())
    return v[0] if isinstance(v, (tuple, list)) else v
out = {}
win.setProperty("step", 2)
pump(1.5)
out["kernel_state"] = ev("backend.kernelInfo.state")
out["kernel_ids"] = ev("backend.kernelInfo.kernels.map(k => k.id).join(',')")
win.setProperty("step", 3)
pump(1.5)
out["eac_state"] = ev("backend.eac.state")
out["has_eac_kernel"] = ev("backend.kernelInfo.kernels.some(k => k.id === 'cachyos-eac')")
ev("showKernel('cachyos-eac')")
pump(0.3)
out["step_after_shortcut"] = ev("step")
out["focus"] = ev("kernelFocus")
be.useKernel("cachyos-eac")
pump(2)
out["busy_after"] = ev("backend.kernelBusy")
be.setShowAtLogin(False)
out["show"] = ev("backend.showAtLogin")
print("RESULT" + json.dumps(out))
"""


def run_qt(tmp_path, env=None):
    cfg = tmp_path / "setup.toml"
    p = subprocess.run([sys.executable, "-c", QT_SCRIPT, ROOT, str(cfg)], capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen", **(env or {})), cwd=ROOT)
    assert p.returncode == 0, p.stderr
    line = [l for l in p.stdout.splitlines() if l.startswith("RESULT")][-1]
    return json.loads(line[6:]), cfg


def test_ui_wires_kernel_gaming_and_footer_to_the_backend(bin, tmp_path):
    script(bin / "fiordland", 'case "$1 $2" in\n"kernel list") cat <<\'EOF\'\n' + json.dumps(KERNELS) + '\nEOF\n;;\n'
           '"gaming eac-check") cat <<\'EOF\'\n' + json.dumps(EAC) + '\nEOF\n;;\nesac\n')
    script(bin / "pkexec", 'echo "pkexec $*" >> "$FAKE_LOG"\necho switching\n')
    out, cfg = run_qt(tmp_path, {"PATH": os.environ["PATH"], "FAKE_LOG": os.environ["FAKE_LOG"]})
    assert out["kernel_state"] == "ready" and out["kernel_ids"] == "fiord,cachyos-eac"
    assert out["eac_state"] == "ready" and out["has_eac_kernel"] is True
    assert out["step_after_shortcut"] == 2 and out["focus"] == "cachyos-eac"
    assert out["busy_after"] is False
    assert "pkexec /usr/lib/fiordland/kernel use cachyos-eac --yes" in calls(tmp_path)
    assert out["show"] is False and "show_at_login = false" in cfg.read_text()


def test_ui_degrades_when_fiordland_is_missing(tmp_path):
    empty = tmp_path / "nothing"
    empty.mkdir()
    out, _ = run_qt(tmp_path, {"PATH": str(empty), "FAKE_LOG": str(tmp_path / "x")})
    assert out["kernel_state"] == "missing" and out["eac_state"] == "missing"


def test_setup_online_check_never_probes_hosts_when_networkmanager_answers(monkeypatch):
    probes = []
    monkeypatch.setattr(setuplib, "reach", lambda *a, **k: probes.append(1) or True)
    answers = {"CONNECTIVITY": "unknown", "STATE": "connected"}

    def fake(cmd, **k):
        return subprocess.CompletedProcess(cmd, 0, answers[cmd[3]] + "\n", "")
    monkeypatch.setattr(setuplib.subprocess, "run", fake)
    assert setuplib.online_now() is True
    answers["STATE"] = "disconnected"
    assert setuplib.online_now() is False
    answers["CONNECTIVITY"] = "full"
    assert setuplib.online_now() is True
    assert probes == []


def test_rawaru_help_and_version_print_without_starting_qt(monkeypatch, capsys):
    import rawaru
    monkeypatch.setattr(rawaru, "run_setup", lambda argv: pytest.fail("setup started"))
    monkeypatch.setattr(sys, "argv", ["rawaru", "--help"])
    rawaru.main()
    assert "--setup" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["rawaru", "--version"])
    rawaru.main()
    assert capsys.readouterr().out.strip() == setuplib.VERSION


def test_rawaru_opens_setup_when_the_installer_is_not_installed(monkeypatch):
    import rawaru
    seen = []
    monkeypatch.setattr(rawaru, "installer_present", lambda: False)
    monkeypatch.setattr(rawaru, "run_setup", lambda argv: seen.append(argv) or 0)
    monkeypatch.setattr(sys, "argv", ["rawaru"])
    with pytest.raises(SystemExit) as e:
        rawaru.main()
    assert e.value.code == 0 and seen == [[]]
