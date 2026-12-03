# rawaru

<p><a href="https://donate.stripe.com/8x25kFfe96fn0WL6X12wU00"><img src=".github/donate.svg" alt="Donate to Fiordland"></a> <a href="https://discord.gg/gy4ANH2Q9V"><img src=".github/discord.svg" alt="Join the Fiordland Discord"></a></p>

Created by [Apollo](https://apollo44.lat) ([3cfl](https://github.com/3cfl) on GitHub, u5sk on Discord), as part of [Fiordland Linux](https://github.com/Fiordland-Linux/fiordland).

The graphical installer for [Fiordland Linux](https://fiordlandlinux.org), built with PySide6 and QML.

- Pick from 11 desktops and 13 window managers, with optional dotfiles
- Btrfs with snapper snapshots you can boot from the GRUB menu (grub-btrfs), zram swap
- Whole disk, alongside Windows (shrinks NTFS or uses free space, UEFI + GPT), or partitions you pick, with KDE Partition Manager one click away
- GRUB on UEFI and BIOS, with os-prober
- GPU driver detection, CachyOS or Arch kernel
- VM guest tools installed automatically

The GUI runs as the live user and drives `engine.py` as root through `sudo -n`, passing a temporary JSON config. Disk detection for dual boot lives in `disks.py` (`engine.py --probe DISK` prints it as JSON). The engine reports progress as JSON lines.

## Fiordland Setup

`rawaru --setup` opens Fiordland Setup, the friendly first stop on an installed system. It runs as your normal user, never as root, and has no disk or install code in reach. Pages can be opened in any order:

- Welcome: what Setup does, plus the docs and the Discord
- Apps: the same catalogue and search as the installer (pacman, the AUR and Flathub), installed on the running system. pacman packages go through `pkexec pacman -S --needed --noconfirm`, AUR packages open in a terminal window running `tawaki install --from aur` as you, so kea scans them and sudo asks for your password there (Setup never grants itself root for AUR builds), Flathub apps with `flatpak install --system`, and script apps the same way the installer runs them. Installed apps are shown as installed, and search says when you are offline
- Kernel: cards from `fiordland kernel list --json`, with Running and Default badges. "Use this kernel" runs `pkexec /usr/lib/fiordland/kernel use ID --yes`, streams the output and offers Restart now or Later
- Gaming and Fortnite: the checklist from `fiordland gaming eac-check --json` with Re-check, the Fortnite guide and a shortcut to the `cachyos-eac` kernel card, plus one-click Steam, Heroic and Lutris
- Desktop: how theming works and a button that opens `weka`

The footer toggle "Show this at login" writes `show_at_login` to `~/.config/fiordland/setup.toml`. `/etc/xdg/autostart/rawaru-setup.desktop` runs `rawaru --setup --autostart`, which exits straight away when that is `false`, when running as root and on the live ISO. If `fiordland` or `weka` is missing the page says so instead of failing.

The colour scheme follows the system, and `RAWARU_SCHEME=light` or `dark` overrides it. `--dry-run` uses sample data, and `tools/setup_shots.py` takes screenshots of every page offscreen.

Packaging: the `rawaru-setup` package ships Setup and everything it shares with the installer (`apps.py`, the QML, `/usr/bin/rawaru`) and is installed on every Fiordland system. The `rawaru` package is the installer and depends on it.

## Run

```
python3 rawaru.py            # real install, live ISO only
python3 rawaru.py --dry-run  # walk through without touching disks
python3 rawaru.py --setup    # Fiordland Setup, on an installed system
```

Needs `python`, `pyside6`, `qt6-wayland`, `arch-install-scripts`, `gptfdisk`, `btrfs-progs`, `dosfstools`, `parted`, `psmisc`.

## License

GPL-3.0. See [LICENSE](LICENSE).
