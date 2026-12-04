#!/usr/bin/env python3
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def qt_app(name, display):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQuickControls2 import QQuickStyle

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(sys.argv)
    app.setApplicationName(name)
    app.setApplicationDisplayName(display)
    app.setDesktopFileName(name)
    app.setWindowIcon(QIcon.fromTheme("rawaru", QIcon(os.path.join(HERE, "qml", "fiordland.svg"))))
    return app


def load(main, backend):
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine

    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend})
    engine.load(QUrl.fromLocalFile(os.path.join(HERE, "qml", main)))
    return engine


def build(backend):
    return load("Main.qml", backend)


def build_setup(backend):
    return load("SetupMain.qml", backend)


WELCOME = (
    'a=$(notify-send -a "Fiordland Setup" -i rawaru -t 0 -A default="Open Setup" -A open="Open Setup" '
    '"Welcome to Fiordland" "Pick your apps, kernel and gaming setup whenever you are ready.") || exec rawaru --setup\n'
    'case "$a" in default|open) exec rawaru --setup ;; esac\n'
)


def notify_first(argv, env, dry):
    import shutil

    if dry or "--window" in argv or env.get("RAWARU_SETUP_WINDOW") == "1":
        return False
    if "budgie" in env.get("XDG_CURRENT_DESKTOP", "").lower():
        return False
    return shutil.which("notify-send", path=env.get("PATH")) is not None


def run_setup(argv, env=None, execvp=os.execvp):
    import setuplib

    env = os.environ if env is None else env
    dry = "--dry-run" in argv or env.get("RAWARU_DRY") == "1"
    if os.geteuid() == 0:
        print("Fiordland Setup runs as your normal user, not as root", file=sys.stderr)
        return 1
    if "--autostart" in argv:
        if not setuplib.should_autostart() or not setuplib.welcome_lock():
            return 0
        if notify_first(argv, env, dry):
            execvp("sh", ["sh", "-c", WELCOME])
            return 0
    app = qt_app("rawaru-setup", "Fiordland Setup")
    from setupbackend import SetupBackend

    backend = SetupBackend(dry_run=dry)
    engine = build_setup(backend)
    if not engine.rootObjects():
        return 1
    return app.exec()


USAGE = """usage: rawaru [--setup] [--dry-run] [--version]

  --setup     open Fiordland Setup (the default on an installed system)
  --dry-run   go through the steps without changing anything
  --version   print the version
"""


def installer_present():
    return os.path.exists(os.path.join(HERE, "backend.py"))


def main():
    argv = sys.argv[1:]
    if "-h" in argv or "--help" in argv:
        print(USAGE, end="")
        return
    if "--version" in argv:
        import setuplib
        print(setuplib.VERSION)
        return
    if "--setup" in argv or not installer_present():
        sys.exit(run_setup(argv))
    from backend import Backend

    dry = "--dry-run" in sys.argv or os.environ.get("RAWARU_DRY") == "1"
    app = qt_app("rawaru", "Install Fiordland")
    backend = Backend(dry_run=dry)
    engine = build(backend)
    if not engine.rootObjects():
        sys.exit(1)
    backend.watchFrames(engine.rootObjects()[0])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
