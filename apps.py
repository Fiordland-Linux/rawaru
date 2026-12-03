import io
import json
import os
import re
import tarfile
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = ("pacman", "flatpak", "aur", "script")
NAME_RE = re.compile(r"^[a-z0-9@_+][a-z0-9@._+-]{0,99}$")
FLATPAK_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*(\.[A-Za-z0-9_][A-Za-z0-9_-]*){2,}$")
AUR_RPC = "https://aur.archlinux.org/rpc/v5/search/"
FLATHUB_SEARCH = "https://flathub.org/api/v2/search"
FIORD_DB = "https://fiordlandlinux.org/repo/x86_64/fiordland.db"
REPOS = ("core", "extra", "multilib")
MAX_PICKS = 60
ICON_DIRS = ("/usr/share/icons/Papirus/64x64/apps", "/usr/share/icons/hicolor/scalable/apps",
             "/usr/share/icons/hicolor/128x128/apps")

SCRIPTS = {
    "quadra": "curl -fsSL https://quadrahq.org/install.sh | bash",
}

SECTIONS = [
    {"id": "featured", "name": "Featured", "icon": "star"},
    {"id": "recommended", "name": "Recommended", "icon": "thumb_up"},
    {"id": "chat", "name": "Communication", "icon": "chat"},
    {"id": "web", "name": "Browsers", "icon": "language"},
    {"id": "media", "name": "Music and video", "icon": "music_note"},
    {"id": "games", "name": "Gaming", "icon": "sports_esports"},
    {"id": "terminal", "name": "Terminals", "icon": "terminal"},
    {"id": "dev", "name": "Development", "icon": "code"},
    {"id": "create", "name": "Creative", "icon": "palette"},
    {"id": "office", "name": "Office", "icon": "description"},
    {"id": "tools", "name": "Utilities", "icon": "build"},
]


def _a(key, name, desc, source, pkg, section, icons=(), rec=False, featured="", by=""):
    return {"key": key, "name": name, "desc": desc, "source": source, "pkg": pkg, "section": section,
            "icons": list(icons) or [pkg], "recommended": rec, "featured": featured, "by": by}


APPS = [
    _a("korimako", "Korimako", "Fiordland's own music player. Open source, quick and light on memory.",
       "pacman", "korimako", "media", ["korimako"], featured="Made by Fiordland", by="Fiordland"),
    _a("quadra", "Quadra", "Play Roblox on Linux. Signs in, joins games and keeps itself up to date.",
       "script", "quadra", "games", ["org.quadrahq.Quadra"], featured="Sponsored", by="QuadraHQ"),

    _a("discord", "Discord", "Voice, video and text chat with friends and communities.", "pacman", "discord", "chat", rec=True),
    _a("vesktop", "Vesktop", "Discord with Vencord built in and screen sharing with audio.", "flatpak", "dev.vencord.Vesktop", "chat", ["vesktop", "dev.vencord.Vesktop"]),
    _a("signal", "Signal", "Private messaging with end-to-end encryption.", "pacman", "signal-desktop", "chat"),
    _a("telegram", "Telegram", "Fast messaging with big groups and channels.", "pacman", "telegram-desktop", "chat", ["telegram"]),
    _a("element", "Element", "Chat on Matrix, the open and decentralised network.", "pacman", "element-desktop", "chat"),
    _a("thunderbird", "Thunderbird", "Email, calendar and contacts from Mozilla.", "pacman", "thunderbird", "chat"),

    _a("brave", "Brave", "Chromium-based browser that blocks ads and trackers.", "flatpak", "com.brave.Browser", "web", ["brave-browser"]),
    _a("chromium", "Chromium", "The open-source base of Google Chrome.", "pacman", "chromium", "web"),
    _a("zen", "Zen", "Calm, Firefox-based browser with vertical tabs.", "flatpak", "app.zen_browser.zen", "web", ["zen-browser"]),
    _a("librewolf", "LibreWolf", "Firefox tuned for privacy, with telemetry removed.", "flatpak", "io.gitlab.librewolf-community", "web", ["librewolf"]),

    _a("spotify", "Spotify", "Stream music and podcasts.", "flatpak", "com.spotify.Client", "media", ["spotify"], rec=True),
    _a("vlc", "VLC", "Plays almost any video or audio file.", "pacman", "vlc", "media", rec=True),
    _a("mpv", "mpv", "Minimal, fast video player.", "pacman", "mpv", "media"),
    _a("strawberry", "Strawberry", "Music player and library organiser for local files.", "pacman", "strawberry", "media"),
    _a("obs", "OBS Studio", "Record and stream your screen.", "pacman", "obs-studio", "media", ["obs"], rec=True),
    _a("kdenlive", "Kdenlive", "Video editor for everything from clips to films.", "pacman", "kdenlive", "media"),
    _a("audacity", "Audacity", "Record and edit audio.", "pacman", "audacity", "media"),

    _a("steam", "Steam", "Valve's game store and launcher, with Proton for Windows games.", "pacman", "steam", "games", rec=True),
    _a("heroic", "Heroic", "Games from Epic, GOG and Amazon.", "flatpak", "com.heroicgameslauncher.hgl", "games", ["heroic"]),
    _a("lutris", "Lutris", "One library for games from every store and emulator.", "pacman", "lutris", "games"),
    _a("prism", "Prism Launcher", "Minecraft launcher with mod packs and many instances.", "pacman", "prismlauncher", "games", ["org.prismlauncher.PrismLauncher"]),
    _a("bottles", "Bottles", "Run Windows apps in tidy, separate Wine prefixes.", "flatpak", "com.usebottles.bottles", "games", ["bottles_wine"]),
    _a("protonupqt", "ProtonUp-Qt", "Install Proton-GE and other compatibility tools.", "flatpak", "net.davidotek.pupgui2", "games", ["protonup-qt"]),

    _a("ghostty", "Ghostty", "Fast, native, GPU-accelerated terminal.", "pacman", "ghostty", "terminal", ["com.mitchellh.ghostty"], rec=True),
    _a("kitty", "kitty", "GPU terminal with tabs, splits and images.", "pacman", "kitty", "terminal"),
    _a("alacritty", "Alacritty", "Simple, very fast GPU terminal.", "pacman", "alacritty", "terminal", ["Alacritty", "com.alacritty.Alacritty"]),
    _a("wezterm", "WezTerm", "Terminal and multiplexer configured in Lua.", "pacman", "wezterm", "terminal", ["org.wezfurlong.wezterm"]),
    _a("foot", "foot", "Tiny, quick Wayland terminal.", "pacman", "foot", "terminal"),

    _a("vscode", "Visual Studio Code", "Microsoft's code editor, with the extension marketplace.", "aur", "visual-studio-code-bin", "dev", ["visual-studio-code"]),
    _a("codeoss", "Code - OSS", "The open-source build of VS Code.", "pacman", "code", "dev"),
    _a("vscodium", "VSCodium", "VS Code without Microsoft's telemetry.", "flatpak", "com.vscodium.codium", "dev", ["vscodium"]),
    _a("zed", "Zed", "Fast, collaborative code editor.", "pacman", "zed", "dev", ["dev.zed.Zed"], rec=True),
    _a("neovim", "Neovim", "Modern, extensible Vim.", "pacman", "neovim", "dev", ["nvim"]),
    _a("helix", "Helix", "Modal editor with language support built in.", "pacman", "helix", "dev"),
    _a("docker", "Docker", "Build and run containers.", "pacman", "docker", "dev", ["docker-desktop"]),
    _a("podman", "Podman", "Containers without a root daemon.", "pacman", "podman", "dev", ["podman-desktop"]),
    _a("distrobox", "Distrobox", "Use any Linux distro inside your terminal.", "pacman", "distrobox", "dev", ["utilities-terminal"]),
    _a("godot", "Godot", "Free and open-source game engine.", "pacman", "godot", "dev"),
    _a("ghdesktop", "GitHub Desktop", "Commit, branch and review without the command line.", "flatpak", "io.github.shiftey.Desktop", "dev", ["github-desktop"]),

    _a("gimp", "GIMP", "Photo editing and image manipulation.", "pacman", "gimp", "create"),
    _a("krita", "Krita", "Digital painting and illustration.", "pacman", "krita", "create"),
    _a("inkscape", "Inkscape", "Vector graphics and illustration.", "pacman", "inkscape", "create"),
    _a("blender", "Blender", "3D modelling, animation and rendering.", "pacman", "blender", "create"),

    _a("libreoffice", "LibreOffice", "Documents, spreadsheets and slides. Opens Office files.", "pacman", "libreoffice-fresh", "office", ["libreoffice-startcenter"], rec=True),
    _a("onlyoffice", "ONLYOFFICE", "Office suite that looks and works like Microsoft Office.", "flatpak", "org.onlyoffice.desktopeditors", "office", ["onlyoffice-desktopeditors"]),

    _a("bitwarden", "Bitwarden", "Open-source password manager that syncs everywhere.", "pacman", "bitwarden", "tools", rec=True),
    _a("keepassxc", "KeePassXC", "Offline password manager.", "pacman", "keepassxc", "tools"),
    _a("localsend", "LocalSend", "Send files to nearby phones and computers, no cloud.", "flatpak", "org.localsend.localsend_app", "tools", ["localsend"], rec=True),
    _a("qbittorrent", "qBittorrent", "Clean, ad-free torrent client.", "pacman", "qbittorrent", "tools"),
    _a("flatseal", "Flatseal", "Review and change Flatpak app permissions.", "flatpak", "com.github.tchx84.Flatseal", "tools"),
    _a("missioncenter", "Mission Center", "See CPU, memory, disk, GPU and app usage.", "flatpak", "io.missioncenter.MissionCenter", "tools"),
    _a("btop", "btop", "Good-looking resource monitor for the terminal.", "pacman", "btop", "tools"),
]

BUNDLED = {"korimako": "korimako.svg", "org.quadrahq.Quadra": "quadra.png"}


def icon_url(names):
    for n in names:
        if n in BUNDLED:
            p = os.path.join(HERE, "qml", "apps", BUNDLED[n])
            if os.path.isfile(p):
                return "file://" + p
        for d in ICON_DIRS:
            for ext in (".svg", ".png"):
                p = os.path.join(d, n + ext)
                if os.path.isfile(p):
                    return "file://" + p
    return ""


def catalogue():
    out = []
    for a in APPS:
        item = {k: v for k, v in a.items() if k != "icons"}
        item["icon"] = icon_url(a["icons"])
        out.append(item)
    return out


def pick_key(source, pkg):
    return f"{source}:{pkg}"


def pick_error(p):
    if not isinstance(p, dict):
        return "An app choice is not valid"
    source, pkg, name = p.get("source"), p.get("pkg"), p.get("name", "")
    if source not in SOURCES or not isinstance(pkg, str) or not isinstance(name, str) or len(name) > 120:
        return "An app choice is not valid"
    if source == "script":
        return "" if pkg in SCRIPTS else f"Unknown app {pkg}"
    if source == "flatpak":
        return "" if FLATPAK_RE.match(pkg) and len(pkg) <= 200 else f"Not a Flatpak app id: {pkg}"
    return "" if NAME_RE.match(pkg) else f"Not a package name: {pkg}"


def clean_picks(picks):
    if picks is None:
        return []
    if not isinstance(picks, list) or len(picks) > MAX_PICKS:
        raise ValueError("The app choices are not valid")
    out, seen = [], set()
    for p in picks:
        err = pick_error(p)
        if err:
            raise ValueError(err)
        k = pick_key(p["source"], p["pkg"])
        if k in seen:
            continue
        seen.add(k)
        out.append({"source": p["source"], "pkg": p["pkg"], "name": (p.get("name") or p["pkg"]).strip()[:120]})
    return out


def _get(url, data=None, timeout=10, headers=None):
    h = {"User-Agent": "rawaru"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def mirror(path="/etc/pacman.d/mirrorlist"):
    try:
        with open(path) as f:
            for line in f:
                m = re.match(r"\s*Server\s*=\s*(\S+)", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return "https://geo.mirror.pkgbuild.com/$repo/os/$arch"


def parse_db(blob, repo):
    out = []
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as t:
        for m in t:
            if not m.isfile() or not m.name.endswith("/desc"):
                continue
            f = t.extractfile(m)
            if f is None:
                continue
            fields, key = {}, None
            for line in f.read().decode(errors="replace").splitlines():
                if line.startswith("%") and line.endswith("%"):
                    key = line.strip("%")
                elif line and key and key not in fields:
                    fields[key] = line
            if "NAME" in fields:
                out.append({"pkg": fields["NAME"], "desc": fields.get("DESC", ""), "repo": repo,
                            "version": fields.get("VERSION", "")})
    return out


class PacmanIndex:
    def __init__(self, fetch=_get, mirror_url=None):
        self._fetch = fetch
        self._mirror = mirror_url
        self._pkgs = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._pkgs is not None:
                return self._pkgs
            base = self._mirror or mirror()
            urls = [(r, base.replace("$repo", r).replace("$arch", "x86_64") + f"/{r}.db") for r in REPOS]
            urls.append(("fiordland", FIORD_DB))
            pkgs = []

            def one(item):
                repo, url = item
                try:
                    return parse_db(self._fetch(url, timeout=30), repo)
                except Exception:
                    return []

            with ThreadPoolExecutor(4) as ex:
                for part in ex.map(one, urls):
                    pkgs += part
            if pkgs:
                self._pkgs = pkgs
            return pkgs

    def search(self, q, limit=20):
        q = q.lower().strip()
        if not q:
            return []
        scored = []
        for p in self.load():
            n = p["pkg"].lower()
            if n == q:
                s = 0
            elif n.startswith(q):
                s = 1
            elif q in n:
                s = 2
            elif q in p["desc"].lower():
                s = 3
            else:
                continue
            if any(n.endswith(x) for x in ("-debug", "-docs", "-headers")):
                s += 2
            scored.append((s, len(n), p))
        scored.sort(key=lambda x: (x[0], x[1]))
        return [{"source": "pacman", "pkg": p["pkg"], "name": p["pkg"], "desc": p["desc"], "repo": p["repo"],
                 "icon": icon_url([p["pkg"]]), "rank": s} for s, _, p in scored[:limit]]


def search_aur(q, fetch=_get, limit=15):
    url = AUR_RPC + urllib.parse.quote(q.strip()) + "?by=name-desc"
    try:
        res = json.loads(fetch(url)).get("results", [])
    except Exception:
        return []
    res.sort(key=lambda r: -(r.get("Popularity") or 0))
    ql = q.lower().strip()
    out = []
    for r in res[:limit]:
        n = r.get("Name", "")
        if not NAME_RE.match(n):
            continue
        out.append({"source": "aur", "pkg": n, "name": n, "desc": r.get("Description") or "", "repo": "AUR",
                    "icon": icon_url([n, n.removesuffix("-bin")]), "rank": 0 if n.lower() == ql else 2,
                    "votes": r.get("NumVotes", 0)})
    return out


def search_flathub(q, fetch=_get, limit=15):
    try:
        data = fetch(FLATHUB_SEARCH, data=json.dumps({"query": q.strip()}).encode(),
                     headers={"Content-Type": "application/json"})
        hits = json.loads(data).get("hits", [])
    except Exception:
        return []
    ql = q.lower().strip()
    out = []
    for h in hits[:limit]:
        aid = h.get("app_id", "")
        if not FLATPAK_RE.match(aid):
            continue
        icon = h.get("icon") or ""
        out.append({"source": "flatpak", "pkg": aid, "name": h.get("name") or aid, "desc": h.get("summary") or "",
                    "repo": "Flathub", "icon": icon if icon.startswith("https://") else "",
                    "rank": 0 if (h.get("name") or "").lower() == ql else 1,
                    "verified": bool(h.get("verification_verified"))})
    return out


def search_catalogue(q):
    ql = q.lower().strip()
    out = []
    for a in catalogue():
        hay = f"{a['name']} {a['pkg']} {a['desc']}".lower()
        if ql and ql in hay:
            out.append({"source": a["source"], "pkg": a["pkg"], "name": a["name"], "desc": a["desc"],
                        "repo": "Fiordland pick", "icon": a["icon"], "rank": -1 if a["name"].lower() == ql else 0,
                        "featured": a["featured"]})
    return out


def merge(*groups, limit=40):
    seen, out = set(), []
    rows = [r for g in groups for r in g]
    order = {"pacman": 0, "flatpak": 1, "aur": 2, "script": -1}
    rows.sort(key=lambda r: (r["rank"], order.get(r["source"], 3)))
    for r in rows:
        k = pick_key(r["source"], r["pkg"])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out[:limit]


def search(q, index, fetch=_get):
    q = q.strip()
    if len(q) < 2:
        return []
    with ThreadPoolExecutor(3) as ex:
        fp = ex.submit(index.search, q)
        fa = ex.submit(search_aur, q, fetch)
        ff = ex.submit(search_flathub, q, fetch)
        return merge(search_catalogue(q), fp.result(), ff.result(), fa.result())


def fake_search(q):
    q = q.strip().lower()
    if len(q) < 2:
        return []
    rows = search_catalogue(q)
    extra = [
        {"source": "flatpak", "pkg": "com.spotify.Client", "name": "Spotify", "desc": "Online music streaming service", "repo": "Flathub", "rank": 1},
        {"source": "pacman", "pkg": "spotify-launcher", "name": "spotify-launcher", "desc": "Client for spotify's apt repository in Rust for Arch Linux", "repo": "extra", "rank": 1},
        {"source": "pacman", "pkg": "spotifyd", "name": "spotifyd", "desc": "Lightweight spotify streaming daemon with spotify connect support", "repo": "extra", "rank": 2},
        {"source": "aur", "pkg": "spotify", "name": "spotify", "desc": "A proprietary music streaming service", "repo": "AUR", "rank": 0},
        {"source": "aur", "pkg": "spicetify-cli", "name": "spicetify-cli", "desc": "Command-line tool to customize Spotify client", "repo": "AUR", "rank": 2},
        {"source": "flatpak", "pkg": "dev.diegovsky.Riff", "name": "Riff", "desc": "Stream Spotify without distraction", "repo": "Flathub", "rank": 2},
        {"source": "flatpak", "pkg": "io.github.hrkfdn.ncspot", "name": "ncspot", "desc": "Cross-platform ncurses Spotify client", "repo": "Flathub", "rank": 2},
    ]
    for r in extra:
        if q in (r["name"] + r["desc"] + r["pkg"]).lower():
            r = dict(r)
            r["icon"] = icon_url([r["pkg"], r["name"].lower()])
            rows.append(r)
    return merge(rows)


def plan(picks):
    out = {s: [] for s in SOURCES}
    for p in picks:
        out[p["source"]].append(p)
    return out

