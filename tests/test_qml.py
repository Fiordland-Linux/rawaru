import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlExpression
from PySide6.QtQuickControls2 import QQuickStyle
import rawaru
from backend import Backend
QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
req = json.loads(sys.stdin.read())
be = Backend(dry_run=True)
be._disks = req["disks"]
be.probe = lambda disk: None
engine = rawaru.build(be)
win = engine.rootObjects()[0]
ctx = engine.contextForObject(win)
def ev(code):
    e = QQmlExpression(ctx, win, code)
    v = e.evaluate()
    if e.hasError():
        raise SystemExit(e.error().toString())
    return v[0] if isinstance(v, (tuple, list)) else v
win.setProperty("disk", req["disk"])
app.processEvents()
ev("probe = " + json.dumps(req["probe"]) + "; probing = false; pickOption(0); step = 5")
app.processEvents()
print(json.dumps({k: ev(k) for k in ("confirmText", "diskSummary", "confirm.body", "probe.system")}))
"""

DISKS = [{"path": "/dev/sda", "model": "Disk A", "size": 1000 * 1000**3, "sizeText": "1 TB", "kind": "disk",
          "big": True, "parts": 2},
         {"path": "/dev/sdb", "model": "Disk B", "size": 500 * 1000**3, "sizeText": "500 GB", "kind": "disk",
          "big": True, "parts": 3}]


def ui_text(disk, probe):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    p = subprocess.run([sys.executable, "-c", SCRIPT, ROOT], input=json.dumps({"disk": disk, "disks": DISKS, "probe": probe}),
                       capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.strip().splitlines()[-1])


def test_shrink_confirmation_names_the_partition_on_the_selected_disk(two_disks):
    disks, _, _ = two_disks
    got = ui_text("/dev/sda", disks.probe("/dev/sda", True))
    assert got["probe.system"] == ""
    assert "/dev/sda2" in got["confirmText"] and "NTFS partition" in got["confirmText"]
    assert "/dev/sda2" in got["diskSummary"] and "Disk A" in got["diskSummary"]
    assert "/dev/sda2" in got["confirm.body"] and "Disk A" in got["confirm.body"]
    assert all("windows" not in v.lower() for v in got.values())


def test_shrink_confirmation_on_the_windows_disk(two_disks):
    disks, _, _ = two_disks
    got = ui_text("/dev/sdb", disks.probe("/dev/sdb", True))
    assert got["confirmText"] == "I have a backup of Windows on /dev/sdb3"
    assert "Windows (/dev/sdb3) on Disk B will be shrunk" in got["confirm.body"]
