import os
import shutil
import subprocess
import threading

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

import apps
import setuplib

FAKE_KERNELS = [
    {"id": "fiord", "name": "Fiordland", "desc": "Tuned for desktops and games, with Fiordland's own patches.",
     "installed": True, "running": True, "default": True, "source": "fiordland", "nvidia_ok": True, "note": ""},
    {"id": "linux-lts", "name": "Linux LTS", "desc": "Long-term support kernel. Slower to change, steady as a rock.",
     "installed": True, "running": False, "default": False, "source": "arch", "nvidia_ok": True, "note": ""},
    {"id": "cachyos-eac", "name": "CachyOS for Fortnite", "desc": "CachyOS kernel with the options Easy Anti-Cheat needs.",
     "installed": False, "running": False, "default": False, "source": "cachyos", "nvidia_ok": False,
     "note": "Not for NVIDIA graphics cards yet."},
    {"id": "cachyos", "name": "CachyOS", "desc": "Scheduler and latency tweaks for smooth gaming.",
     "installed": False, "running": False, "default": False, "source": "cachyos", "nvidia_ok": True, "note": ""},
]

FAKE_EAC = {"state": "ready", "message": "", "ready": False, "guide": "https://fiordlandlinux.org/docs/fortnite", "checks": [
    {"id": "kernel", "label": "Kernel supports Easy Anti-Cheat", "ok": False,
     "detail": "You are running the default kernel.", "fix": "Switch to the CachyOS for Fortnite kernel on the Kernel page."},
    {"id": "vm_max_map_count", "label": "Enough memory maps for games", "ok": True, "detail": "1048576", "fix": ""},
    {"id": "steam", "label": "Steam is installed", "ok": True, "detail": "", "fix": ""},
    {"id": "secureboot", "label": "Secure Boot is off", "ok": True, "detail": "", "fix": ""},
]}

FAKE_INSTALLED = {"pacman:firefox": True, "pacman:vlc": True, "flatpak:com.spotify.Client": True,
                  "pacman:steam": True, "aur:visual-studio-code-bin": True}


class SetupBackend(QObject):
    onlineChanged = Signal()
    appResults = Signal(str, "QVariantList")
    installedChanged = Signal()
    installChanged = Signal()
    installLog = Signal(str)
    appsFinished = Signal(int, int)
    kernelsChanged = Signal()
    kernelBusyChanged = Signal()
    kernelLog = Signal(str)
    kernelDone = Signal(bool, str)
    eacChanged = Signal()
    wekaChanged = Signal()
    showAtLoginChanged = Signal()
    schemeChanged = Signal()
    _installedReady = Signal("QVariantMap")
    _kernelsReady = Signal("QVariantMap")
    _eacReady = Signal("QVariantMap")
    _onlineReady = Signal(bool)
    _stateReady = Signal(str, str)
    _finished = Signal("QVariantMap")

    def __init__(self, dry_run=False, config=None):
        super().__init__()
        self._dry = dry_run
        self._config = config
        self._pac_index = apps.PacmanIndex()
        self._search_gen = 0
        self._online = dry_run and os.environ.get("RAWARU_FAKE_OFFLINE") != "1"
        self._net_checked = dry_run
        self._net_busy = False
        self._installed = dict(FAKE_INSTALLED) if dry_run else {}
        self._states = {}
        self._installing = False
        self._kernels = {"state": "loading", "message": "", "kernels": []}
        self._kernel_busy = False
        self._eac = {"state": "loading", "message": "", "ready": False, "checks": [], "guide": ""}
        self._show = setuplib.show_at_login(config)
        self._weka = shutil.which("weka") is not None
        self._installedReady.connect(self._set_installed)
        self._kernelsReady.connect(self._set_kernels)
        self._eacReady.connect(self._set_eac)
        self._onlineReady.connect(self._set_online)
        self._stateReady.connect(self._set_state)
        self._finished.connect(self._set_finished)
        hints = QGuiApplication.styleHints()
        if hints is not None:
            hints.colorSchemeChanged.connect(lambda _: self.schemeChanged.emit())
        self._net_timer = QTimer(self)
        self._net_timer.setInterval(10000)
        self._net_timer.timeout.connect(self.checkOnline)
        self._net_timer.start()
        self.checkOnline()
        self.refreshInstalled()

    @Property(bool, notify=schemeChanged)
    def dark(self):
        forced = os.environ.get("RAWARU_SCHEME")
        if forced in ("light", "dark"):
            return forced == "dark"
        hints = QGuiApplication.styleHints()
        return hints is None or hints.colorScheme() != Qt.ColorScheme.Light

    @Property(bool, constant=True)
    def dryRun(self):
        return self._dry

    @Property(bool, notify=onlineChanged)
    def online(self):
        return self._online

    @Property(bool, notify=onlineChanged)
    def netChecked(self):
        return self._net_checked

    @Property("QVariantList", constant=True)
    def apps(self):
        return apps.catalogue()

    @Property("QVariantList", constant=True)
    def appSections(self):
        return apps.SECTIONS

    @Property("QVariantMap", notify=installedChanged)
    def installed(self):
        return self._installed

    @Property("QVariantMap", notify=installChanged)
    def appStates(self):
        return self._states

    @Property(bool, notify=installChanged)
    def installing(self):
        return self._installing

    @Property("QVariantMap", notify=kernelsChanged)
    def kernelInfo(self):
        return self._kernels

    @Property(bool, notify=kernelBusyChanged)
    def kernelBusy(self):
        return self._kernel_busy

    @Property("QVariantMap", notify=eacChanged)
    def eac(self):
        return self._eac

    @Property(bool, notify=wekaChanged)
    def hasWeka(self):
        return self._weka

    @Property(bool, notify=showAtLoginChanged)
    def showAtLogin(self):
        return self._show

    @Property(str, constant=True)
    def version(self):
        return setuplib.VERSION

    @Property(str, constant=True)
    def docsUrl(self):
        return setuplib.DOCS_URL

    @Property(str, constant=True)
    def discordUrl(self):
        return setuplib.DISCORD_URL

    @Slot()
    def checkOnline(self):
        if self._dry or self._net_busy:
            return
        self._net_busy = True

        def work():
            ok = False
            try:
                ok = setuplib.online_now()
            finally:
                self._net_busy = False
                self._onlineReady.emit(ok)
        threading.Thread(target=work, daemon=True).start()

    def _set_online(self, ok):
        changed = ok != self._online or not self._net_checked
        self._online, self._net_checked = ok, True
        if changed:
            self.onlineChanged.emit()

    @Slot()
    def refreshInstalled(self):
        if self._dry:
            return

        def work():
            self._installedReady.emit(setuplib.installed_keys())
        threading.Thread(target=work, daemon=True).start()

    def _set_installed(self, keys):
        self._installed = keys
        self.installedChanged.emit()

    @Slot()
    def warmAppSearch(self):
        if self._dry:
            return
        threading.Thread(target=self._pac_index.load, daemon=True).start()

    @Slot(str)
    def searchApps(self, query):
        self._search_gen += 1
        gen = self._search_gen

        def work():
            rows = apps.fake_search(query) if self._dry else apps.search(query, self._pac_index)
            if gen == self._search_gen:
                self.appResults.emit(query, rows)
        threading.Thread(target=work, daemon=True).start()

    @Slot("QVariantList")
    def installApps(self, picks):
        if self._installing:
            return
        if self._kernel_busy:
            self.installLog.emit("Wait for the kernel change to finish, then install apps")
            return
        try:
            clean = apps.clean_picks(picks)
        except ValueError as e:
            self.installLog.emit(str(e))
            return
        if not clean:
            return
        self._installing = True
        self._states = {}
        self.installChanged.emit()

        def work():
            if self._dry:
                results = self._fake_install(clean)
            else:
                results = setuplib.install_picks(clean, lambda k, s: self._stateReady.emit(k, s), self.installLog.emit)
            self._finished.emit(results)
        threading.Thread(target=work, daemon=True).start()

    def _fake_install(self, clean):
        results = {}
        for p in clean:
            k = apps.pick_key(p["source"], p["pkg"])
            self._stateReady.emit(k, "running")
            self.installLog.emit(f"installing {p['pkg']}")
            results[k] = {"ok": True, "error": ""}
            self._stateReady.emit(k, "done")
        return results

    def _set_state(self, key, state):
        self._states = {**self._states, key: state}
        self.installChanged.emit()

    def _set_finished(self, results):
        ok = [k for k, v in results.items() if v["ok"]]
        bad = [k for k, v in results.items() if not v["ok"]]
        self._installing = False
        if self._dry:
            self._installed = {**self._installed, **{k: True for k in ok}}
            self.installedChanged.emit()
        else:
            self.refreshInstalled()
        self.installChanged.emit()
        self.appsFinished.emit(len(ok), len(bad))

    @Slot()
    def clearInstallStates(self):
        if not self._installing:
            self._states = {}
            self.installChanged.emit()

    @Slot()
    def refreshKernels(self):
        self._kernels = {"state": "loading", "message": "", "kernels": []}
        self.kernelsChanged.emit()

        def work():
            self._kernelsReady.emit(self._fake_kernels() if self._dry else setuplib.kernel_list())
        threading.Thread(target=work, daemon=True).start()

    def _fake_kernels(self):
        if os.environ.get("RAWARU_FAKE_NO_FIORDLAND") == "1":
            return setuplib.kernel_list()
        return {"state": "ready", "message": "", "kernels": [dict(k) for k in FAKE_KERNELS]}

    def _set_kernels(self, info):
        self._kernels = info
        self.kernelsChanged.emit()

    @Slot(str)
    def useKernel(self, kid):
        if self._kernel_busy:
            return
        if self._installing:
            self.kernelDone.emit(False, "Wait for the app installs to finish, then change the kernel")
            return
        try:
            cmd = setuplib.kernel_use_cmd(kid)
        except ValueError as e:
            self.kernelDone.emit(False, str(e))
            return
        self._kernel_busy = True
        self.kernelBusyChanged.emit()

        def work():
            if self._dry:
                self.kernelLog.emit(f"switching to {kid}")
                code = 0
            else:
                setuplib.ensure_agent()
                code = setuplib.stream(cmd, self.kernelLog.emit, timeout=3600)
            msg = "" if code == 0 else "The system asked for a password and did not get it" if code in (126, 127) \
                else f"The kernel change stopped with code {code}"
            self._kernel_busy = False
            self.kernelBusyChanged.emit()
            self.kernelDone.emit(code == 0, msg)
            if code == 0:
                self._kernelsReady.emit(self._fake_kernels() if self._dry else setuplib.kernel_list())
        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def restart(self):
        if self._dry:
            return
        subprocess.Popen(["systemctl", "reboot"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)

    @Slot()
    def checkEac(self):
        self._eac = {"state": "loading", "message": "", "ready": False, "checks": [], "guide": ""}
        self.eacChanged.emit()

        def work():
            self._eacReady.emit(dict(FAKE_EAC) if self._dry and os.environ.get("RAWARU_FAKE_NO_FIORDLAND") != "1"
                                else setuplib.eac_check())
        threading.Thread(target=work, daemon=True).start()

    def _set_eac(self, info):
        self._eac = info
        self.eacChanged.emit()

    @Slot(str, result=bool)
    def openUrl(self, url):
        return setuplib.open_url(url)

    @Slot(result=str)
    def openWeka(self):
        exe = shutil.which("weka")
        if not exe:
            self._weka = False
            self.wekaChanged.emit()
            return "Weka is not installed. Install the weka package with tawaki and try again."
        if self._dry:
            return ""
        try:
            subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as e:
            return f"Weka could not start: {e}"
        return ""

    @Slot(bool)
    def setShowAtLogin(self, value):
        if not (self._dry and self._config is None):
            try:
                setuplib.set_show_at_login(value, self._config)
            except OSError:
                return
        self._show = value
        self.showAtLoginChanged.emit()

    @Slot()
    def quit(self):
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.quit()
