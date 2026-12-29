<div align="center">

<img src="data/io.github.viniciusy_067.Jandaia.svg" width="112" alt="">

# Jandaia

A native Linux panel for NVIDIA cards that feels familiar to people coming from Windows.

[Português](README.md) · **English**

![Home screen](docs/inicio.png)

</div>

> Community project, **not affiliated with NVIDIA**. NVIDIA, GeForce, DLSS and G-SYNC are trademarks of NVIDIA Corporation.

The interface is currently in Portuguese only. [Help us translate it](https://github.com/viniciusy-067/jandaia/issues/4).

## Features

- Global and per-game settings applied with one click: DLSS overrides, FPS limit, V-Sync, anisotropic filtering, sharpening, preferred GPU, shader cache, GameMode and an on-screen overlay.
- Automatic Steam library detection across all drives.
- Live GPU usage, temperature, memory, clocks and power.
- Install, update and roll back the driver on Ubuntu-based systems (`.deb` package). If the screen does not come back, run `sudo /usr/libexec/jandaia-helper driver-restore` from a terminal.
- On Debian, Fedora, Arch and openSUSE, see the installed and available driver versions and the official way to update.
- Tray icon with update notices; the app can keep running in the background or start with the system (both optional).
- Accent color of your choice: orange, yellow or blue.

## Install

Ubuntu 24.04, Zorin OS 18, Mint 22, Debian 13 or newer:

```sh
curl -fLO https://github.com/viniciusy-067/jandaia/releases/latest/download/jandaia.deb && sudo apt install ./jandaia.deb
```

Other distributions from 2024 or newer (glibc 2.39):

```sh
curl -fLO https://github.com/viniciusy-067/jandaia/releases/latest/download/Jandaia-x86_64.AppImage
chmod +x Jandaia-x86_64.AppImage
./Jandaia-x86_64.AppImage
```

The app tells you about new versions and updates with one click, always asking first. To do that it opens the project page on GitHub at most once a day; you can turn this off in *Ajustes*. Versions 0.1.0 and 0.1.1 must be updated once with the commands above.

Before uninstalling, use *Ajustes > Remover o Jandaia de todos os jogos* to restore your Steam launch options. If you forget, games still start through a small launcher kept in `~/.local/share/jandaia`, so do not delete that folder while games are linked. With version 0.1.0 installed from the `.deb`, this step is mandatory.

## Status

Early release. The app has been used on one RTX 3050 laptop (driver 580, X11). Settings are still being [validated in real games](https://github.com/viniciusy-067/jandaia/issues/1), and we are looking for [testers on Wayland, KDE, desktop cards and RTX 40/50](https://github.com/viniciusy-067/jandaia/issues/3). Steam Flatpak, Lutris and Heroic are not supported yet.

## How it works

Jandaia puts `jandaia-run` before `%command%` in the Steam launch options, keeping what was already there and backing up the file. When a game starts, `jandaia-run` reads `~/.config/jandaia/profiles.json`, sets the driver, DXVK-NVAPI and MangoHud variables and hands the process over to the game. Game settings do not depend on anything running in the background; the tray icon is optional. Your password is only requested to install a `.deb` update or to look for and change drivers.

## Contributing

Issues and pull requests in English are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [roadmap](https://github.com/viniciusy-067/jandaia/milestones).

## License

[GPL-3.0-or-later](LICENSE)
