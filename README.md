# Clean Factory

Free up disk space on Ubuntu safely. Clean Factory finds caches, temp files, old project
dependencies, Docker leftovers, large files, duplicates and old downloads. It labels each one
Safe, Caution or Review, and removes nothing until you confirm.

Developed by **ashenbgy**. MIT licensed.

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
| `data/` | Desktop entry, AppStream metadata and app icon |
| `snap/snapcraft.yaml` | Snap package recipe |
| `snap/local/launcher.sh` | Starts the app inside the snap |

## Publish to the Ubuntu App Center (Snap Store)

### 1. Install the build tools (one time)

```bash
sudo snap install snapcraft --classic
sudo snap install lxd
sudo lxd init --auto
sudo usermod -aG lxd "$USER"     # then log out and back in
```

### 2. Build and test locally

```bash
cd clean-factory
snapcraft                                       # creates clean-factory_1.0.0_amd64.snap
sudo snap install --classic --dangerous ./clean-factory_1.0.0_amd64.snap
clean-factory                                   # or open it from the app grid
```

### 3. Register the name and upload

```bash
snapcraft login                                 # needs an Ubuntu One account
snapcraft register clean-factory                # pick another name if it's taken, and change `name:` in snapcraft.yaml
snapcraft upload --release=edge clean-factory_1.0.0_amd64.snap
```

### 4. Ask for classic confinement

Classic snaps are reviewed by hand. Your upload stays "pending review" until Snap Store reviewers
approve classic access. Post in the **store-requests** category at <https://forum.snapcraft.io>, for example:

> **Classic confinement request for clean-factory**
>
> Clean Factory is a disk cleaner for Ubuntu. Its main job needs access that strict confinement
> doesn't allow: reading and removing app caches in hidden folders (`~/.cache`, `~/.npm`,
> `~/.gradle`, `~/.m2`), old files the user owns in `/tmp` and `/var/tmp`, running `docker` prune
> commands, and running `apt-get clean` and `journalctl --vacuum-size` through `pkexec`.
> Nothing is removed without the user reviewing and confirming it. Removal is limited to the
> user's home, `/tmp`, `/var/tmp` and `/var/crash`, and keys and keyrings are refused.

### 5. Store listing

After approval, open <https://snapcraft.io/clean-factory/listing> to add screenshots, then promote
the release to `stable`. Use screenshots of a test account, because real scans show your own file
paths.
