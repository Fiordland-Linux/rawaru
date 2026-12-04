import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


GB = 1000**3
TWO_DISKS = {
    "/dev/sda": {"label": "gpt", "sectorsize": 512, "firstlba": 2048, "lastlba": 1000 * GB // 512, "partitions": [
        {"node": "/dev/sda1", "type": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "start": 2048, "size": 1048576},
        {"node": "/dev/sda2", "type": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7", "start": 1050624,
         "size": 1000 * GB // 512 - 1050624 - 2048}]},
    "/dev/sdb": {"label": "gpt", "sectorsize": 512, "firstlba": 2048, "lastlba": 500 * GB // 512, "partitions": [
        {"node": "/dev/sdb1", "type": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "start": 2048, "size": 1048576},
        {"node": "/dev/sdb2", "type": "E3C9E316-0B5C-4DB8-817D-F92DF00215AE", "start": 1050624, "size": 32768},
        {"node": "/dev/sdb3", "type": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7", "start": 1083392,
         "size": 500 * GB // 512 - 1083392 - 2048}]},
}
BLKID = {"/dev/sda1": {"TYPE": "vfat"}, "/dev/sda2": {"TYPE": "ntfs"},
         "/dev/sdb1": {"TYPE": "vfat"}, "/dev/sdb3": {"TYPE": "ntfs"}}
PROBER = "/dev/sdb1@/efi/Microsoft/Boot/bootmgfw.efi:Windows Boot Manager:Windows:efi\n"


@pytest.fixture
def two_disks(monkeypatch):
    import disks
    ran = []
    blkid = {k: dict(v) for k, v in BLKID.items()}

    def sh(cmd, inp=None, timeout=60):
        ran.append(cmd)
        if cmd[0] == "sfdisk" and cmd[1] == "-J":
            return 0, json.dumps({"partitiontable": TWO_DISKS[cmd[2]]}), ""
        if cmd[0] == "blkid":
            info = blkid.get(cmd[-1], {})
            return 0, "".join(f"{k}={v}\n" for k, v in info.items()), ""
        if cmd[0] == "os-prober":
            return 0, PROBER, ""
        if cmd[0] == "ntfsresize":
            return 0, "You might resize at 60000000000 bytes or 60000 MB (freeing 400000 MB).\n", ""
        raise AssertionError(cmd)

    monkeypatch.setattr(disks, "sh", sh)
    return disks, ran, blkid



@pytest.fixture
def calls(monkeypatch):
    import engine
    seen = []

    def fake_run(cmd, **kw):
        assert isinstance(cmd, list) and all(isinstance(a, str) for a in cmd)
        assert kw.get("shell") is not True
        seen.append((cmd, kw.get("input")))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    monkeypatch.setattr(engine, "DRY", False)
    return seen
