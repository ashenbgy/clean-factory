# Clean Factory

![Clean Factory](screenshots/banner.png)

Free up disk space on Ubuntu safely. Clean Factory finds caches, temp files, old project
dependencies, Docker leftovers, large files, duplicates and old downloads. It labels each one
Safe, Caution or Review, and removes nothing until you confirm.

Developed by **ashenbgy**. MIT licensed.

[![Get it from the Snap Store](https://snapcraft.io/static/images/badges/en/snap-store-black.svg)](https://snapcraft.io/clean-factory)
or download the full version (.deb) from [Releases](https://github.com/ashenbgy/clean-factory/releases).

![Old projects](screenshots/deb/2-old-projects.png)

| Installed Apps | Startup Apps |
|---|---|
| ![Installed Apps](screenshots/deb/6-installed-apps.png) | ![Startup Apps](screenshots/deb/7-startup-apps.png) |
| **Restore from Trash** | **System Info** |
| ![Restore](screenshots/deb/8-restore.png) | ![System Info](screenshots/snap/5-system-info.png) |
| **සිංහල** | |
| ![Sinhala](screenshots/snap/6-sinhala.png) | |

## Run from source

Needs Ubuntu 24.04 or newer (GTK 4.14 and libadwaita 1.5):

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
python3 app.py
```

Check the engine with `python3 engine.py` (runs in a temp folder and touches nothing else).

| Shortcut | Action |
|---|---|
| Ctrl+R / F5 | Scan again |
| Ctrl+F | Search the current category |
| Ctrl+, | Preferences |
| Ctrl+Q | Quit |

## Files

| Path | What it is |
|---|---|
| `app.py` | The interface (GTK 4 + libadwaita) |
| `engine.py` | Scanning, safety checks and removal, no GUI |
| `si.py` | Sinhala translation |
| `data/` | Desktop entry, AppStream metadata and app icon |
| `snap/snapcraft.yaml` | Snap package recipe |
| `snap/local/launcher.sh` | Starts the app inside the snap |
| `build-deb.sh` | Builds the full version as a `.deb` |

## Two versions

| | Snap Store (App Center) | `.deb` (GitHub Releases) |
|---|---|---|
| Projects, large files, duplicates, old downloads | ✅ | ✅ |
| Disk Usage view, always-skip list, System Info | ✅ | ✅ |
| English and Sinhala (සිංහල) | ✅ | ✅ |
| Installed Apps (uninstall), Startup Apps, Restore from Trash | ❌ sandbox | ✅ |
| App and package caches (`~/.cache`, `~/.npm`…) | ❌ sandbox | ✅ |
| `/tmp`, crash reports, APT cache, system logs, Trash, old snap versions | ❌ sandbox | ✅ |
| Docker | ❌ sandbox | ✅ |

The snap is strictly confined (the store declined classic confinement), so `CF_SANDBOX=1`
makes the engine skip what the sandbox can't reach.

### Build the .deb

```bash
./build-deb.sh                                   # creates clean-factory_<version>_all.deb
sudo apt install ./clean-factory_1.3.0_all.deb
```

Upload the `.deb` to a GitHub release at <https://github.com/ashenbgy/clean-factory/releases>.

### Build and upload the snap

```bash
sudo snap install snapcraft --classic
sudo snap install lxd && sudo lxd init --auto && sudo usermod -aG lxd "$USER"   # then log out and in
snapcraft pack                                   # creates clean-factory_1.3.0_amd64.snap
sudo snap install --dangerous ./clean-factory_1.3.0_amd64.snap
snapcraft upload --release=stable clean-factory_1.3.0_amd64.snap
```
