#!/usr/bin/env python3
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

SCENES = [
    ("01-welcome", "step = 0"),
    ("02-apps", "step = 1"),
    ("03-apps-picked", "togglePick(backend.apps.find(a => a.key === 'discord')); togglePick(backend.apps.find(a => a.key === 'ghostty'));"
                       " togglePick(backend.apps.find(a => a.key === 'vlc'))"),
    ("04-apps-search", "appsPage.setQuery('spotify')"),
    ("05-kernel", "appsPage.setQuery(''); step = 2"),
    ("06-kernel-focus", "showKernel('cachyos-eac')"),
    ("07-kernel-confirm", "kernelPage.ask(kernelPage.kernels.find(k => k.id === 'cachyos-eac'))"),
    ("08-gaming", "kernelPage.closeConfirm(); step = 3"),
    ("09-desktop", "step = 4"),
]


def pump(app, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="shots")
    ap.add_argument("--size", default="1100x760")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--scheme", default="dark")
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    from PySide6.QtCore import Qt
    os.environ["RAWARU_SCHEME"] = args.scheme
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlExpression
    from PySide6.QtQuickControls2 import QQuickStyle

    import rawaru
    from setupbackend import SetupBackend

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication(sys.argv[:1])
    backend = SetupBackend(dry_run=True)
    engine = rawaru.build_setup(backend)
    roots = engine.rootObjects()
    if not roots:
        print("SetupMain.qml failed to load", file=sys.stderr)
        os._exit(2)
    win = roots[0]
    context = engine.contextForObject(win)
    w, h = (int(x) for x in args.size.split("x"))
    win.setWidth(w)
    win.setHeight(h)
    os.makedirs(args.out, exist_ok=True)
    pump(app, 1.5)
    only = [s for s in args.only.split(",") if s]
    failures = 0
    for name, script in SCENES:
        expr = QQmlExpression(context, win, script)
        expr.evaluate()
        if expr.hasError():
            print(f"{name}: {expr.error().toString()}", file=sys.stderr)
            failures += 1
            continue
        pump(app, 1.2)
        if only and name not in only:
            continue
        img = win.grabWindow()
        path = os.path.join(args.out, f"{args.prefix}{name}.png")
        if img.isNull() or not img.save(path):
            print(f"{name}: grab failed", file=sys.stderr)
            failures += 1
        else:
            print(path, img.width(), img.height())
    sys.stdout.flush()
    os._exit(1 if failures else 0)


if __name__ == "__main__":
    main()
