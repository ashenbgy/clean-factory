"""Clean Factory engine: scanning, safety checks and removal. No GUI code here.

Self-check: python3 engine.py
"""
import glob, hashlib, json, os, re, shlex, shutil, stat, subprocess, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

# Strict snap: HOME is the snap's private folder, SNAP_REAL_HOME is the user's. Our own settings and
# log stay in the private one (hidden folders of the real home are off limits there).
HOME = os.environ.get("SNAP_REAL_HOME") or str(Path.home())
OWN_HOME = str(Path.home())
SANDBOX = os.environ.get("CF_SANDBOX") == "1"   # set by the strict snap: no /tmp, Docker, pkexec or Trash folder
FULL_VERSION_URL = "https://github.com/ashenbgy/clean-factory/releases"
STATE_DIR = os.path.join(OWN_HOME, ".local/state/clean-factory")
LOG_FILE = os.path.join(STATE_DIR, "activity.log")
SETTINGS_FILE = os.path.join(OWN_HOME, ".config/clean-factory/settings.json")
DEFAULTS = {"projects_root": HOME, "large_mb": 200, "downloads_days": 90, "project_idle_days": 30, "exclude": []}

SAFE, CAUTION, REVIEW = "safe", "caution", "review"
DAY = 86400


@dataclass
class Cat:
    key: str
    title: str
    desc: str
    icon: str


CATS = [
    Cat("junk", "System Junk", "App caches, thumbnails, crash reports, old temp files, old snap versions, logs and Trash", "user-trash-symbolic"),
    Cat("packages", "Package Caches", "npm, pip, Yarn, uv, Gradle, Maven, Cargo and Flutter downloads", "package-x-generic-symbolic"),
    Cat("projects", "Old Projects", "Dependencies and build output your projects can recreate", "folder-documents-symbolic"),
    Cat("docker", "Docker", "Unused images, stopped containers, volumes and build cache", "network-server-symbolic"),
    Cat("large", "Large Files", "Big files in your home folder", "drive-harddisk-symbolic"),
    Cat("dupes", "Duplicates", "Files with identical contents. One copy is always kept", "edit-copy-symbolic"),
    Cat("downloads", "Old Downloads", "Downloads you haven't opened in a long time", "folder-download-symbolic"),
]
# Not junk: listed on its own page and never counted in "You can free up".
APPS = Cat("apps", "Installed Apps", "Apps you may no longer use. Reinstall any time from App Center", "view-app-grid-symbolic")
CAT = {c.key: c for c in CATS + [APPS]}


@dataclass
class Item:
    id: str
    cat: str
    title: str
    subtitle: str
    safety: str
    size: int = 0
    path: str | None = None          # a file or folder to remove
    cmd: list | None = None          # or a command to run instead
    apps: tuple = ()                 # process names that use this data
    keeper: str | None = None        # duplicates: the copy that stays
    hint: str = ""                   # extra info shown in the review dialog
    extra_confirm: str = ""          # ask again before running (e.g. Docker volumes)


# ---------------- helpers ----------------
def fmt_size(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if abs(n) < 1000:
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.2f} TB"


def time_ago(ts):
    s = time.time() - ts
    for secs, name in ((365 * DAY, "year"), (30 * DAY, "month"), (7 * DAY, "week"), (DAY, "day"), (3600, "hour")):
        if s >= secs:
            n = int(s // secs)
            return f"{n} {name}{'s' if n > 1 else ''} ago"
    return "just now"


def tilde(p):
    return "~" + p[len(HOME):] if p == HOME or p.startswith(HOME + "/") else p


def du(path):
    try:
        r = subprocess.run(["du", "-sb", "--", path], capture_output=True, text=True, timeout=300)
        return int(r.stdout.split()[0]) if r.stdout else 0
    except (subprocess.TimeoutExpired, ValueError):
        return 0


def run(cmd, timeout=30):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return {**DEFAULTS, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(s):
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    with open(SETTINGS_FILE, "w") as f:
        json.dump(s, f, indent=2)


def user_dirs():
    """XDG folders like Downloads/Documents, read from ~/.config/user-dirs.dirs."""
    dirs = {k: os.path.join(HOME, k.title()) for k in ("DOWNLOAD", "DOCUMENTS", "DESKTOP", "PICTURES", "VIDEOS", "MUSIC")}
    dirs["DOWNLOAD"] = os.path.join(HOME, "Downloads")
    try:
        for line in open(os.path.join(HOME, ".config/user-dirs.dirs")):
            m = re.match(r'XDG_(\w+)_DIR="(.*)"', line.strip())
            if m and m.group(1) in dirs:
                dirs[m.group(1)] = m.group(2).replace("$HOME", HOME)
    except OSError:
        pass
    return dirs


# ---------------- 1. System junk ----------------
PACKAGE_CACHES = [  # (title, path, how it comes back)
    ("npm cache", "~/.npm/_cacache", "npm"), ("pip cache", "~/.cache/pip", "pip"),
    ("Yarn cache", "~/.cache/yarn", "Yarn"), ("uv cache", "~/.cache/uv", "uv"),
    ("pnpm store", "~/.local/share/pnpm/store", "pnpm"), ("pnpm cache", "~/.cache/pnpm", "pnpm"),
    ("Bun cache", "~/.bun/install/cache", "Bun"), ("node-gyp headers", "~/.cache/node-gyp", "node-gyp"),
    ("TypeScript cache", "~/.cache/typescript", "TypeScript"), ("Go build cache", "~/.cache/go-build", "Go"),
    ("Composer cache", "~/.cache/composer", "Composer"), ("Gradle caches", "~/.gradle/caches", "Gradle"),
    ("Gradle wrapper downloads", "~/.gradle/wrapper/dists", "Gradle"),
    ("Maven repository", "~/.m2/repository", "Maven"), ("Cargo registry cache", "~/.cargo/registry/cache", "Cargo"),
    ("Flutter / Dart pub cache", "~/.pub-cache", "flutter pub get"),
]
HEAVY_CACHES = {"huggingface": "AI models", "torch": "AI models", "whisper": "AI models",
                "ms-playwright": "Browsers for Playwright", "ms-playwright-go": "Browsers for Playwright",
                "JetBrains": "IDE indexes"}
CACHE_APPS = {"google-chrome": ("chrome",), "chromium": ("chromium", "chrome"), "mozilla": ("firefox",),
              "Code": ("code",), "discord": ("Discord",), "spotify": ("spotify",), "Slack": ("slack",),
              "thunderbird": ("thunderbird",), "evolution": ("evolution",), "tracker3": ("tracker-miner-fs-3",),
              "JetBrains": ("java",), "Microsoft": ("msedge", "teams")}
CACHE_NAMES = {"thumbnails": "Thumbnails", "google-chrome": "Google Chrome", "mozilla": "Firefox",
               "pip": "pip", "fontconfig": "Font cache", "mesa_shader_cache": "Graphics shader cache",
               "mesa_shader_cache_db": "Graphics shader cache", "tracker3": "GNOME search index",
               "gstreamer-1.0": "GStreamer", "Code": "VS Code"}


def scan_junk():
    items = []
    claimed = {os.path.expanduser(p) for _, p, _ in PACKAGE_CACHES}
    cache = os.path.join(HOME, ".cache")
    for e in sorted(os.scandir(cache), key=lambda e: e.name.lower()) if os.path.isdir(cache) else []:
        if e.path in claimed:
            continue
        heavy = HEAVY_CACHES.get(e.name)
        items.append(Item(e.path, "junk", CACHE_NAMES.get(e.name, e.name),
                          f"{heavy}, downloaded again when needed" if heavy else "App cache, rebuilt automatically",
                          CAUTION if heavy else SAFE, path=e.path, apps=CACHE_APPS.get(e.name, ())))
    if SANDBOX:
        return items

    trash = os.path.join(HOME, ".local/share/Trash/files")
    if os.path.isdir(trash) and os.listdir(trash):
        items.append(Item("cmd:trash", "junk", "Trash", "Files you already deleted. Emptying is permanent",
                          SAFE, size=du(trash), cmd=["gio", "trash", "--empty"]))

    cutoff = time.time() - 3 * DAY
    for base in ("/tmp", "/var/tmp"):
        try:
            for e in os.scandir(base):
                st = e.stat(follow_symlinks=False)
                if st.st_uid == os.getuid() and st.st_mtime < cutoff and not e.is_symlink():
                    items.append(Item(e.path, "junk", e.name, f"Temporary file in {base}, last changed {time_ago(st.st_mtime)}",
                                      SAFE, path=e.path))
        except OSError:
            pass

    try:
        for e in os.scandir("/var/crash"):
            if e.name.endswith(".crash") and e.stat().st_uid == os.getuid():
                items.append(Item(e.path, "junk", e.name, "Crash report", SAFE, path=e.path))
    except OSError:
        pass

    if shutil.which("apt-get"):
        n = du("/var/cache/apt/archives")
        if n > 1_000_000:
            items.append(Item("cmd:apt", "junk", "APT package cache", "Downloaded .deb installers. Needs your password",
                              SAFE, size=n, cmd=["pkexec", "apt-get", "clean"]))
    old = _disabled_snaps(r.stdout) if shutil.which("snap") and (r := run(["snap", "list", "--all"])) else []
    if old:
        n = sum(os.path.getsize(f) for name, rev in old if os.path.exists(f := f"/var/lib/snapd/snaps/{name}_{rev}.snap"))
        items.append(Item("cmd:snaps", "junk", "Old snap versions",
                          f"{len(old)} older version{'s' if len(old) > 1 else ''} kept after updates. Needs your password",
                          SAFE, size=n, hint="Removes: " + ", ".join(f"{n} (rev {r})" for n, r in old),
                          cmd=["pkexec", "sh", "-c", " && ".join(
                              f"snap remove {shlex.quote(n)} --revision={shlex.quote(r)}" for n, r in old)]))
    r = run(["journalctl", "--disk-usage"]) if shutil.which("journalctl") else None
    m = r and re.search(r"take up ([\d.]+)([KMGT])", r.stdout + r.stderr)
    if m:
        total = float(m.group(1)) * {"K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}[m.group(2)]
        if total > 150e6:
            items.append(Item("cmd:journal", "junk", "System logs", "Keeps the newest 100 MB. Needs your password",
                              CAUTION, size=int(total - 100e6), cmd=["pkexec", "journalctl", "--vacuum-size=100M"]))
    return items


def _disabled_snaps(text):
    """(name, revision) of the old revisions in `snap list --all` output; snapd keeps them for rollback."""
    out = []
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 6 and "disabled" in f[-1].split(",") and re.fullmatch(r"[a-z0-9-]+", f[0]) \
                and re.fullmatch(r"x?\d+", f[2]):
            out.append((f[0], f[2]))
    return out


def scan_packages():
    items = []
    for title, p, tool in PACKAGE_CACHES:
        path = os.path.expanduser(p)
        if os.path.isdir(path):
            items.append(Item(path, "packages", title, f"{tilde(path)} · downloaded again by {tool} when needed",
                              CAUTION, path=path))
    return items


# ---------------- 2. Old projects ----------------
CACHE_ONLY = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".sass-cache", ".parcel-cache",
              ".turbo", ".nyc_output", ".tox"}
DEP_DIRS = CACHE_ONLY | {"node_modules", ".venv", "venv", ".next", ".nuxt", ".svelte-kit", ".angular",
                         ".dart_tool", ".gradle", "build", "dist", "out", "target", "coverage"}
NODE_LOCKS = [("pnpm-lock.yaml", "pnpm install --frozen-lockfile"), ("yarn.lock", "yarn install --frozen-lockfile"),
              ("bun.lockb", "bun install"), ("bun.lock", "bun install"), ("package-lock.json", "npm ci")]
PY_LOCKS = [("uv.lock", "uv sync"), ("poetry.lock", "poetry install"), ("Pipfile.lock", "pipenv install"),
            ("requirements.txt", "python3 -m venv {d} && {d}/bin/pip install -r requirements.txt")]


def _project_info(proj, cache):
    """Last activity, uncommitted Git changes. Cached per project folder."""
    if proj in cache:
        return cache[proj]
    last = 0.0
    try:
        for e in os.scandir(proj):
            if e.name not in DEP_DIRS and e.name != ".git":
                last = max(last, e.stat(follow_symlinks=False).st_mtime)
    except OSError:
        pass
    dirty = False
    if os.path.isdir(os.path.join(proj, ".git")):
        r = run(["git", "-C", proj, "log", "-1", "--format=%ct"])
        if r and r.stdout.strip().isdigit():
            last = max(last, float(r.stdout.strip()))
        r = run(["git", "-C", proj, "status", "--porcelain", "--untracked-files=no"])
        dirty = bool(r and r.stdout.strip())
    cache[proj] = (last, dirty)
    return cache[proj]


def classify(proj, name, idle_days=30, cache=None):
    """Decide if proj/name is regenerable output. Returns Item or None (= not ours to touch)."""
    has = lambda *fs: next((f for f in fs if os.path.exists(os.path.join(proj, f))), None)
    path = os.path.join(proj, name)
    rebuild, safety, why = None, SAFE, []

    if name in CACHE_ONLY:
        rebuild = "rebuilt automatically"
    elif name == "node_modules":
        if not has("package.json"):
            return None
        lock = has(*(l for l, _ in NODE_LOCKS))
        rebuild = dict(NODE_LOCKS)[lock] if lock else "npm install"
        if not lock:
            safety, why = CAUTION, ["no lockfile, may install newer versions"]
    elif name in (".venv", "venv"):
        if not os.path.exists(os.path.join(path, "pyvenv.cfg")):
            return None
        lock = has(*(l for l, _ in PY_LOCKS))
        if lock:
            rebuild = dict(PY_LOCKS)[lock].format(d=name)
        else:
            rebuild, safety, why = "reinstall packages by hand", REVIEW, ["no requirements or lockfile found"]
    elif name in (".next", ".nuxt", ".svelte-kit", ".angular"):
        if not has("package.json"):
            return None
        rebuild = "npm run build"
    elif name == ".dart_tool":
        if not has("pubspec.yaml"):
            return None
        rebuild = "flutter pub get"
    elif name == ".gradle":
        if not has("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
            return None
        rebuild = "rebuilt automatically by Gradle"
    elif name == "build":
        m = has("pubspec.yaml", "build.gradle", "build.gradle.kts", "CMakeLists.txt", "package.json", "pyproject.toml", "setup.py")
        if not m:
            return None
        rebuild = {"pubspec.yaml": "flutter build", "build.gradle": "./gradlew build", "build.gradle.kts": "./gradlew build",
                   "CMakeLists.txt": "cmake --build", "package.json": "npm run build"}.get(m, "python3 -m build")
    elif name in ("dist", "out"):
        m = has("package.json", "pyproject.toml", "setup.py")
        if not m:
            return None
        rebuild = "npm run build" if m == "package.json" else "python3 -m build"
        safety, why = CAUTION, ["may hold release files you shipped"]
    elif name == "target":
        m = has("Cargo.toml", "pom.xml")
        if not m:
            return None
        rebuild = "cargo build" if m == "Cargo.toml" else "mvn package"
    elif name == "coverage":
        if not has("package.json", "pyproject.toml", "setup.py"):
            return None
        rebuild = "run your tests again"
    else:
        return None

    last, dirty = _project_info(proj, {} if cache is None else cache)
    if name not in CACHE_ONLY:
        if last and time.time() - last < idle_days * DAY:
            why.append("still in active use")
            safety = CAUTION if safety == SAFE else safety
        if dirty:
            why.append("uncommitted Git changes")
            safety = CAUTION if safety == SAFE else safety
    when = f"Last worked on {time_ago(last)}" if last else "Project"
    sub = f"{tilde(proj)} · {when}" + (f" · {', '.join(why)}" if why else "")
    return Item(path, "projects", f"{os.path.basename(proj)} / {name}", sub, safety, path=path,
                hint=f"Recreate with: {rebuild}")


def scan_projects(root, idle_days=30):
    items, cache = [], {}
    for dirpath, dirnames, _ in os.walk(root):
        keep = []
        for d in dirnames:
            if d in DEP_DIRS:
                it = classify(dirpath, d, idle_days, cache)
                if it:
                    items.append(it)
                continue  # never descend into dependency/build folders
            if d.startswith(".") or (dirpath == HOME and d == "snap"):
                continue
            keep.append(d)
        dirnames[:] = keep
    return items


# ---------------- 3. Docker ----------------
def _docker_size(s):
    m = re.match(r"([\d.]+)\s*([kKMGT]?B)", s or "")
    return int(float(m.group(1)) * {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}[m.group(2)]) if m else 0


def scan_docker():
    """Returns (items, status message or '')."""
    if SANDBOX:
        return [], f"Docker cleanup is only in the full version (.deb): {FULL_VERSION_URL}"
    if not shutil.which("docker"):
        return [], "Docker isn't installed."
    r = run(["docker", "system", "df", "--format", "{{json .}}"], timeout=20)
    if not r or r.returncode:
        err = (r.stderr if r else "").strip().splitlines()
        return [], "Docker isn't running, or you don't have permission to use it." + (f"\n{err[-1]}" if err else "")
    rows = {}
    for line in r.stdout.splitlines():
        try:
            d = json.loads(line)
            rows[d["Type"]] = d
        except (ValueError, KeyError):
            pass
    spec = [("Build Cache", "cmd:docker-build", "Build cache", "Layers from earlier builds, recreated on the next build", SAFE,
             ["docker", "builder", "prune", "-af"], ""),
            ("Images", "cmd:docker-images", "Unused images", "Images no container uses. Pulled again when needed", CAUTION,
             ["docker", "image", "prune", "-af"], ""),
            ("Containers", "cmd:docker-containers", "Stopped containers", "Containers that aren't running, and their changes", CAUTION,
             ["docker", "container", "prune", "-f"], ""),
            ("Local Volumes", "cmd:docker-volumes", "Unused volumes", "May hold databases or other data you need", REVIEW,
             ["docker", "volume", "prune", "-af"],
             "Docker volumes often hold database data. Removing unused volumes can't be undone.")]
    items = []
    for typ, iid, title, sub, safety, cmd, confirm in spec:
        n = _docker_size(rows.get(typ, {}).get("Reclaimable"))
        if n > 0:
            items.append(Item(iid, "docker", title, sub, safety, size=n, cmd=cmd, extra_confirm=confirm,
                              hint=f"Runs: {' '.join(cmd)}"))
    return items, ""


# ---------------- 4. Large files, duplicates, old downloads ----------------
def _walk_files(root):
    """Regular files under root, skipping hidden folders, ~/snap and project dependency folders."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in DEP_DIRS
                       and not (dirpath == HOME and d == "snap")]
        for f in filenames:
            p = os.path.join(dirpath, f)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                yield p, st


def scan_large(min_mb=200, root=HOME):
    return [Item(p, "large", os.path.basename(p), f"{tilde(os.path.dirname(p))} · changed {time_ago(st.st_mtime)}",
                 REVIEW, size=st.st_size, path=p)
            for p, st in _walk_files(root) if st.st_size >= min_mb * 1_000_000]


def _digest(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if limit:
            h.update(f.read(limit))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def scan_dupes(roots=None, min_bytes=1_000_000):
    if roots is None:
        roots = [d for d in user_dirs().values() if os.path.isdir(d) and d != HOME]
    downloads = user_dirs()["DOWNLOAD"]
    by_size, seen = {}, set()
    for root in roots:
        for p, st in _walk_files(root):
            if st.st_size >= min_bytes and (st.st_dev, st.st_ino) not in seen:  # hard links aren't real copies
                seen.add((st.st_dev, st.st_ino))
                by_size.setdefault(st.st_size, []).append((p, st))
    items = []
    for size, files in by_size.items():
        if len(files) < 2:
            continue
        groups = {}
        for p, st in files:  # cheap check on the first 64 KB, then the full contents
            try:
                groups.setdefault(_digest(p, 65536), []).append((p, st))
            except OSError:
                pass
        for cands in groups.values():
            full = {}
            for p, st in cands if len(cands) > 1 else []:
                try:
                    full.setdefault(_digest(p), []).append((p, st))
                except OSError:
                    pass
            for same in full.values():
                if len(same) < 2:
                    continue
                # Keep the copy outside Downloads, else the oldest.
                same.sort(key=lambda x: (x[0].startswith(downloads + "/"), x[1].st_mtime))
                keeper = same[0][0]
                for p, st in same[1:]:
                    items.append(Item(p, "dupes", os.path.basename(p),
                                      f"{tilde(os.path.dirname(p))} · same as {tilde(keeper)}, which is kept",
                                      REVIEW, size=size, path=p, keeper=keeper))
    return items


def scan_old_downloads(days=90):
    d = user_dirs()["DOWNLOAD"]
    cutoff, items = time.time() - days * DAY, []
    try:
        for e in os.scandir(d):
            st = e.stat(follow_symlinks=False)
            last = max(st.st_atime, st.st_mtime)
            if last < cutoff and not e.is_symlink():
                items.append(Item(e.path, "downloads", e.name, f"Last opened {time_ago(last)}", REVIEW, path=e.path))
    except OSError:
        pass
    return items


def excluded(path, exclude):
    return bool(path) and any(path == e.rstrip("/") or path.startswith(e.rstrip("/") + "/") for e in exclude)


def folder_sizes(path):
    """[(bytes, child_path, is_dir)] for the direct children of path, biggest first, from one du pass."""
    r = run(["du", "-abx", "--max-depth=1", "--", path], timeout=900)
    out = []
    for line in (r.stdout if r else "").splitlines():
        size, _, p = line.partition("\t")
        if p and p != path and size.isdigit():
            out.append((int(size), p, os.path.isdir(p) and not os.path.islink(p)))
    return sorted(out, reverse=True)


# ---------------- installed apps ----------------
# Runtimes, bases and the store itself: other apps need them, so they are never offered for removal.
SNAP_KEEP = re.compile(r"^(core\d*|bare|snapd.*|gnome-.*|kf[56]-.*|mesa-.*|gtk-common-themes|wine-platform-.*|qt[56]-.*|"
                       r"snap-store|firmware-updater|prompting-client|clean-factory)$")


def _last_used(base, depth=5):
    """Newest file or folder change inside an app's own data folder, or 0 if it was never opened.
    The folder's own date is skipped: snapd changes it on every update and when old versions are removed."""
    best = 0
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) >= depth:
            dirs[:] = []
        for n in dirs + files:
            try:
                best = max(best, os.lstat(os.path.join(root, n)).st_mtime)
            except OSError:
                pass
    return best


def _app_item(iid, title, kind, size, last, cmd, hint, apps=()):
    """last: time of last use, 0 = never opened, None = can't tell (classic snaps keep data outside ~/snap)."""
    old = last is not None and (not last or time.time() - last > 90 * DAY)
    when = "Last use unknown" if last is None else "Never opened" if not last else f"Last opened {time_ago(last)}"
    return Item(iid, "apps", title, f"{kind} · {when}", CAUTION if old else REVIEW, size=size, cmd=cmd,
                apps=apps, hint=hint)


def _flatpak_size(text):
    m = re.match(r"([\d.,]+)\s*([kMGT]?B)", text.replace("\xa0", " "))
    return int(float(m.group(1).replace(",", ".")) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}[m.group(2)]) if m else 0


def scan_apps():
    """Returns (items, status message or '')."""
    if SANDBOX:
        return [], f"Managing installed apps is only in the full version (.deb): {FULL_VERSION_URL}"
    items = []
    r = run(["snap", "list"]) if shutil.which("snap") else None
    for line in (r.stdout.splitlines()[1:] if r and not r.returncode else []):
        f = line.split()
        if len(f) < 6 or SNAP_KEEP.match(f[0]) or {"base", "snapd", "core"} & set(f[-1].split(",")):
            continue
        size = sum(os.path.getsize(p) for p in glob.glob(f"/var/lib/snapd/snaps/{f[0]}_*.snap"))
        classic = "classic" in f[-1].split(",")
        items.append(_app_item(f"snap:{f[0]}", f[0], f"Snap {f[1]}", size,
                               None if classic else _last_used(os.path.join(HOME, "snap", f[0])), ["pkexec", "snap", "remove", f[0]],
                               "Reinstall from App Center. Your settings are kept as a snapshot for 31 days", (f[0],)))
    r = run(["flatpak", "list", "--app", "--columns=application,name,size,installation"]) if shutil.which("flatpak") else None
    for line in (r.stdout.splitlines() if r and not r.returncode else []):
        f = line.split("\t")
        if len(f) == 4:
            items.append(_app_item(f"flatpak:{f[0]}", f[1] or f[0], "Flatpak", _flatpak_size(f[2]),
                                   _last_used(os.path.join(HOME, ".var/app", f[0])),
                                   ["flatpak", "uninstall", "-y", "--noninteractive", f"--{f[3]}", f[0]],
                                   "Reinstall from App Center or Flathub. Your settings in ~/.var/app stay"))
    items.sort(key=lambda it: -it.size)
    return items, ""


# ---------------- startup apps ----------------
AUTOSTART_USER = os.path.join(HOME, ".config/autostart")
AUTOSTART_SYSTEM = ["/etc/xdg/autostart"]


def _desktop_entry(path):
    keys, inside = {}, False
    try:
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line.startswith("["):
                inside = line == "[Desktop Entry]"
            elif inside and "=" in line:
                k, v = line.split("=", 1)
                keys.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return keys


def autostart_entries(user_dir=None, system_dirs=None):
    """Apps that start when you log in: [{id, name, comment, exec, enabled, system}]. Your own copy in
    ~/.config/autostart overrides the system one, which is how GNOME's own startup settings work."""
    user_dir = user_dir or AUTOSTART_USER
    desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "GNOME").split(":"))
    found, system_names = {}, set()
    for d in [*(system_dirs or AUTOSTART_SYSTEM), user_dir]:  # user last, so it wins
        for path in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            found[os.path.basename(path)] = path
            if d != user_dir:
                system_names.add(os.path.basename(path))
    out = []
    for name, path in found.items():
        k = _desktop_entry(path)
        system = name in system_names
        only, never = set(filter(None, k.get("OnlyShowIn", "").split(";"))), set(filter(None, k.get("NotShowIn", "").split(";")))
        if (only and not only & desktops) or never & desktops:
            continue
        if system and path != os.path.join(user_dir, name) and k.get("NoDisplay") == "true":  # desktop internals
            continue
        out.append({"id": name, "name": k.get("Name", name), "comment": k.get("Comment", ""), "exec": k.get("Exec", ""),
                    "enabled": k.get("Hidden") != "true" and k.get("X-GNOME-Autostart-enabled") != "false",
                    "system": system, "path": path})
    return sorted(out, key=lambda e: e["name"].lower())


def set_autostart(entry, on, user_dir=None):
    """Turn a startup app on or off by writing your own copy, so system files are never touched."""
    user_dir = user_dir or AUTOSTART_USER
    dst = os.path.join(user_dir, entry["id"])
    os.makedirs(user_dir, exist_ok=True)
    lines = open(entry["path"] if not os.path.exists(dst) else dst, encoding="utf-8", errors="replace").read().splitlines()
    want = {"Hidden": "false" if on else "true", "X-GNOME-Autostart-enabled": "true" if on else "false"}
    out, inside, done = [], False, set()
    for line in lines:
        if line.strip().startswith("["):
            if inside:
                out += [f"{k}={v}" for k, v in want.items() if k not in done]
                done = set(want)
            inside = line.strip() == "[Desktop Entry]"
        elif inside and line.split("=", 1)[0].strip() in want:
            k = line.split("=", 1)[0].strip()
            line, _ = f"{k}={want[k]}", done.add(k)
        out.append(line)
    if inside:
        out += [f"{k}={v}" for k, v in want.items() if k not in done]
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    log_note(f"STARTUP   {'on ' if on else 'off'}  {entry['name']}")


# ---------------- restore from Trash ----------------
TRASH_DIR = os.path.join(HOME, ".local/share/Trash")


def trash_dirs():
    """[(trash folder, folder its relative paths start from)]: your home Trash, plus the .Trash-UID folders
    that other drives use for files trashed there (freedesktop Trash spec)."""
    out, uid = [(TRASH_DIR, HOME)], os.getuid()
    for line in _read("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        mnt = re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1), 8)), parts[1])
        for t in (os.path.join(mnt, f".Trash-{uid}"), os.path.join(mnt, ".Trash", str(uid))):
            if os.path.isdir(os.path.join(t, "info")) and t not in (d for d, _ in out):
                out.append((t, mnt))
    return out


def trash_items(trash=None):
    """Items in every Trash, newest first: [{name, orig, deleted, file, info}]. trash: one folder (for tests)."""
    return sorted((e for t, top in ([(trash, HOME)] if trash else trash_dirs()) for e in _trash_folder(t, top)),
                  key=lambda e: -e["deleted"])


def _trash_folder(trash, top):
    out = []
    for info in glob.glob(os.path.join(trash, "info", "*.trashinfo")):
        k = {}
        try:
            for line in open(info, encoding="utf-8", errors="replace"):
                if "=" in line:
                    a, b = line.strip().split("=", 1)
                    k[a] = b
        except OSError:
            continue
        name = os.path.basename(info)[:-len(".trashinfo")]
        f = os.path.join(trash, "files", name)
        if "Path" not in k or not os.path.lexists(f):
            continue
        try:
            when = time.mktime(time.strptime(k.get("DeletionDate", ""), "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            when = 0
        orig = urllib.parse.unquote(k["Path"])
        out.append({"name": os.path.basename(orig), "orig": orig if orig.startswith("/") else os.path.join(top, orig),
                    "deleted": when, "file": f, "info": info})
    return out


def restore(entry):
    """Move a Trash item back where it was. Returns None, or why it couldn't."""
    if os.path.lexists(entry["orig"]):
        return "Something else is already in its old place"
    try:
        os.makedirs(os.path.dirname(entry["orig"]), exist_ok=True)
        shutil.move(entry["file"], entry["orig"])   # a plain rename fails when the Trash is on another drive
        os.remove(entry["info"])
    except OSError as e:
        return e.strerror or "Couldn't restore"
    log_note(f"RESTORE   {entry['orig']}")
    return None


# ---------------- system info ----------------
def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def system_info():
    """Everything the System page shows, read from /proc, /sys and a few tools. Missing parts are left out."""
    osr = _read("/var/lib/snapd/hostfs/etc/os-release") if SANDBOX else ""
    osr = osr or _read("/etc/os-release")
    pretty = re.search(r'^PRETTY_NAME="?([^"\n]*)', osr, re.M)
    mem = {k: int(v) * 1024 for k, v in re.findall(r"^(\w+):\s+(\d+) kB", _read("/proc/meminfo"), re.M)}
    cpu = re.search(r"^model name\s*:\s*(.*)$", _read("/proc/cpuinfo"), re.M)
    up = _read("/proc/uptime").split()
    info = {"os": pretty.group(1) if pretty else "Linux", "kernel": os.uname().release, "host": os.uname().nodename,
            "cpu": cpu.group(1).strip() if cpu else os.uname().machine, "cores": os.cpu_count() or 1,
            "load": os.getloadavg()[0], "uptime": float(up[0]) if up else 0,
            "mem_total": mem.get("MemTotal", 0), "mem_avail": mem.get("MemAvailable", 0),
            "swap_total": mem.get("SwapTotal", 0), "swap_free": mem.get("SwapFree", 0), "gpus": [], "disks": [],
            "battery": None}
    r = run(["lspci"], 10) if shutil.which("lspci") else None
    info["gpus"] = [l.split(": ", 1)[1] for l in (r.stdout.splitlines() if r else [])
                    if re.search(r"VGA|3D controller|Display controller", l) and ": " in l]
    seen = set()
    for line in _read("/proc/mounts").splitlines():
        dev, mnt, fs = (line.split() + ["", "", ""])[:3]
        mnt = mnt.replace("\\040", " ")
        if dev.startswith("/dev/") and fs in ("ext4", "btrfs", "xfs", "vfat", "exfat", "ntfs", "ntfs3", "f2fs") \
                and dev not in seen and not mnt.startswith(("/snap/", "/var/snap/", "/boot/efi")):
            seen.add(dev)
            try:
                du_ = shutil.disk_usage(mnt)
                info["disks"].append({"mount": mnt, "dev": dev, "fs": fs, "total": du_.total, "used": du_.used})
            except OSError:
                pass
    if not info["disks"]:
        du_ = shutil.disk_usage(HOME)
        info["disks"].append({"mount": HOME, "dev": "", "fs": "", "total": du_.total, "used": du_.used})
    for bat in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        cap = _read(os.path.join(bat, "capacity")).strip()
        if cap.isdigit():
            info["battery"] = (int(cap), _read(os.path.join(bat, "status")).strip())
            break
    return info


# ---------------- scanning everything ----------------
def measure(items):
    todo = [it for it in items if it.path and not it.size]
    with ThreadPoolExecutor(8) as ex:
        for it, n in zip(todo, ex.map(du, (it.path for it in todo))):
            it.size = n


def scan_all(settings, progress=lambda text, found: None):
    """Returns ({cat_key: [Item]}, docker_status). progress(text, bytes_found_so_far)."""
    out, found, docker_status = {}, 0, ""
    steps = [("junk", "Checking app caches and temp files", scan_junk),
             ("packages", "Checking package caches", scan_packages),
             ("projects", "Looking through your projects",
              lambda: scan_projects(settings["projects_root"], settings["project_idle_days"])),
             ("docker", "Asking Docker", None),
             ("large", "Looking for large files", lambda: scan_large(settings["large_mb"])),
             ("dupes", "Comparing files for duplicates", scan_dupes),
             ("downloads", "Checking old downloads", lambda: scan_old_downloads(settings["downloads_days"]))]
    for key, text, fn in steps:
        progress(text, found)
        try:
            if key == "docker":
                items, docker_status = scan_docker()
            else:
                items = fn()
            measure(items)
            items = [it for it in items if it.size > (512_000 if key == "junk" else 0)
                     and not excluded(it.path, settings.get("exclude", []))]
        except OSError:
            items = []
        items.sort(key=lambda it: -it.size)
        out[key] = items
        found += sum(it.size for it in items)
    progress("Done", found)
    return out, docker_status


# ---------------- safety ----------------
def _running(names):
    return [n for n in names if (r := run(["pgrep", "-x", n], 5)) and r.returncode == 0]


def _recently_changed(path, minutes=10):
    cutoff = time.time() - minutes * 60
    try:
        if os.lstat(path).st_mtime > cutoff:
            return True
        if os.path.isdir(path) and not os.path.islink(path):
            for i, e in enumerate(os.scandir(path)):
                if i > 500:
                    break
                if e.stat(follow_symlinks=False).st_mtime > cutoff:
                    return True
    except OSError:
        pass
    return False


def risks(items):
    """{item.id: reason} for items that deserve a second look before cleaning."""
    out = {}
    removing = {it.path for it in items if it.path}
    for it in items:
        reasons = []
        if it.apps and (r := _running(it.apps)):
            reasons.append(f"{r[0]} is running and may be using this. Quit it first")
        if it.path and _recently_changed(it.path):
            reasons.append("Changed in the last few minutes")
        if it.safety == REVIEW and it.cat in ("large", "dupes", "downloads"):
            reasons.append("Personal file. Check it's really unwanted")
        if it.keeper and it.keeper in removing:
            reasons.append("The copy that should be kept is also selected")
        if reasons:
            out[it.id] = "; ".join(reasons)
    return out


PROTECTED = {HOME, *(os.path.join(HOME, p) for p in (
    ".ssh", ".gnupg", ".config", ".local", ".local/share", ".local/share/keyrings", ".cache", ".pki",
    "Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "Public", "Templates"))}
NEVER_INSIDE = [os.path.join(HOME, p) for p in (".ssh", ".gnupg", ".local/share/keyrings", ".pki")]
ALLOWED_ROOTS = [HOME, "/tmp", "/var/tmp", "/var/crash"]


def verify(it):
    """Re-check right before removal. Returns None if OK, else why it's refused."""
    if it.cmd:
        return None
    p = it.path
    if not p or not os.path.lexists(p):
        return "Already gone"
    real = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
    if not any(real.startswith(r + "/") for r in ALLOWED_ROOTS):
        return "Outside the folders Clean Factory may touch"
    if real in PROTECTED or any(q.startswith(real + "/") for q in PROTECTED):
        return "Protected folder"
    if any(real == q or real.startswith(q + "/") for q in NEVER_INSIDE):
        return "Holds keys or passwords"
    return None


def log(action, it, msg=""):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        target = " ".join(it.cmd) if it.cmd else it.path
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {action:<9} {fmt_size(it.size):>9}  {target}"
                + (f"  ({msg})" if msg else "") + "\n")


def log_note(text):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")


def read_log(max_lines=2000):
    try:
        with open(LOG_FILE) as f:
            return "".join(f.readlines()[-max_lines:])
    except OSError:
        return ""


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        def unlock(fn, p, _exc):  # read-only files (e.g. Go modules): make writable, retry
            os.chmod(os.path.dirname(p), 0o755)
            if os.path.lexists(p) and not os.path.isdir(p):
                os.chmod(p, 0o644)
            fn(p)
        try:
            shutil.rmtree(path, onexc=unlock)        # Python 3.12+
        except TypeError:
            shutil.rmtree(path, onerror=unlock)
    else:
        os.remove(path)


def clean(items, mode="trash", dry=False, progress=lambda i, n, it: None):
    """mode: 'trash' or 'delete'. Commands always run. Returns [(item, ok, message)]."""
    results = []
    removing = {it.path for it in items if it.path}
    snaps = [it for it in items if it.cmd and it.cmd[:3] == ["pkexec", "snap", "remove"] and len(it.cmd) == 4]
    if len(snaps) > 1:   # one "snap remove a b c" asks for the password once instead of once per app
        items = [it for it in items if it not in snaps]
        if dry:
            results += [(it, True, "Would run") for it in snaps]
        else:
            progress(0, len(items) + 1, snaps[0])
            try:
                r = subprocess.run(["pkexec", "snap", "remove", *(it.cmd[3] for it in snaps)],
                                   capture_output=True, text=True, timeout=1800)
                err = ((r.stderr or r.stdout).strip().splitlines() or [f"Exited with code {r.returncode} (cancelled?)"])[-1]
            except (OSError, subprocess.TimeoutExpired) as e:
                err = str(e)
            for it in snaps:   # check each one: snapd may remove some and fail on others
                gone = not glob.glob(f"/var/lib/snapd/snaps/{it.cmd[3]}_*.snap")
                results.append((it, gone, "Done" if gone else err))
                log("RUN" if gone else "FAILED", it, "" if gone else err)
    for i, it in enumerate(items):
        progress(i, len(items), it)
        why = verify(it)
        if not why and it.keeper and it.keeper in removing:
            why = "Kept, because the other copy is being removed too"
        if why:
            results.append((it, False, why))
            if not dry:
                log("SKIPPED", it, why)
            continue
        verb = "RUN" if it.cmd else ("TRASH" if mode == "trash" else "DELETE")
        if dry:
            results.append((it, True, {"RUN": "Would run", "TRASH": "Would move to Trash", "DELETE": "Would delete"}[verb]))
            continue
        try:
            if it.cmd:
                r = subprocess.run(it.cmd, capture_output=True, text=True, timeout=600)
                if r.returncode:
                    raise OSError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip()
                                  else f"Exited with code {r.returncode} (cancelled?)")
            elif mode == "trash":
                from gi.repository import Gio, GLib   # GLib uses the Trash portal inside a snap
                try:
                    Gio.File.new_for_path(it.path).trash(None)
                except GLib.Error as e:
                    raise OSError(e.message or "Couldn't move to Trash")
            else:
                _remove(it.path)
            results.append((it, True, "Done"))
            log(verb, it)
        except (OSError, subprocess.TimeoutExpired) as e:
            msg = str(e).replace(str(it.path), "").strip(": ") or "Failed"
            results.append((it, False, msg))
            log("FAILED", it, msg)
    progress(len(items), len(items), None)
    return results


# ---------------- self-check ----------------
if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        STATE_DIR = os.path.join(t, "state")          # keep test runs out of the real Activity Log
        LOG_FILE = os.path.join(STATE_DIR, "activity.log")
        def mk(rel, data=None):
            p = os.path.join(t, rel)
            if data is None:
                os.makedirs(p, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                open(p, "w").write(data)
            return p
        old = time.time() - 90 * DAY
        mk("web/package.json", "{}"); mk("web/package-lock.json", "{}"); mk("web/node_modules/x/i.js", "1")
        mk("web/src/__pycache__/a.pyc", "x"); mk("web/dist/app.js", "x")
        for f in ("package.json", "package-lock.json", "src"):
            os.utime(os.path.join(t, "web", f), (old, old))
        mk("api/requirements.txt", "flask"); mk("api/.venv/pyvenv.cfg", "home=/usr")
        mk("notes/build/report.txt", "my notes")      # no build file: must NOT be touched
        mk("notes/venv/readme.txt", "not a venv")     # no pyvenv.cfg: must NOT be touched
        mk("web/node_modules/.git/x", "1")

        got = {os.path.relpath(it.path, t): it for it in scan_projects(t)}
        assert set(got) == {"web/node_modules", "web/src/__pycache__", "web/dist", "api/.venv"}, sorted(got)
        assert got["web/node_modules"].safety == SAFE and "npm ci" in got["web/node_modules"].hint
        assert got["web/dist"].safety == CAUTION
        assert got["api/.venv"].safety == CAUTION and "requirements.txt" in got["api/.venv"].hint  # fresh project

        big = "A" * 2_000_000
        a, b, c = mk("docs/a.bin", big), mk("dl/a copy.bin", big), mk("docs/c.bin", "B" * 2_000_000)
        os.link(a, os.path.join(t, "docs/hardlink.bin"))
        dup = scan_dupes([os.path.join(t, "docs"), os.path.join(t, "dl")])
        assert len(dup) == 1 and dup[0].keeper in (a, os.path.join(t, "docs/hardlink.bin")), dup

        measure(list(got.values()))
        assert all(it.size > 0 for it in got.values())
        dry = clean(list(got.values()), "delete", dry=True)
        assert all(ok for _, ok, _ in dry) and os.path.exists(os.path.join(t, "web/node_modules"))

        res = clean(list(got.values()), "delete")
        assert all(ok for _, ok, _ in res), res
        assert not os.path.exists(os.path.join(t, "web/node_modules"))
        assert os.path.exists(os.path.join(t, "notes/build/report.txt")) and os.path.exists(os.path.join(t, "web/package.json"))

        # Duplicate whose keeper is also being removed: the copy must survive.
        k = Item(dup[0].keeper, "large", "k", "", REVIEW, path=dup[0].keeper)
        res = dict((r[0].id, r[1]) for r in clean([k, dup[0]], "delete", dry=True))
        assert res[k.id] and not res[dup[0].id]

    for bad in (HOME, os.path.join(HOME, ".ssh"), os.path.join(HOME, ".ssh/id_rsa"), "/etc/passwd", os.path.join(HOME, ".local")):
        assert verify(Item(bad, "x", "", "", SAFE, path=bad)) or not os.path.lexists(bad), bad
    sample = ("Name  Version  Rev  Tracking  Publisher  Notes\n"
              "core22  2024  1380  latest/stable  canonical**  base,disabled\n"
              "core22  2024  1400  latest/stable  canonical**  base\n"
              "code  1.9  x1  -  -  classic,disabled\n"
              "firefox  130  4793  latest/stable  mozilla**  -\n")
    assert _disabled_snaps(sample) == [("core22", "1380"), ("code", "x1")], _disabled_snaps(sample)
    assert excluded("/h/a/b", ["/h/a"]) and excluded("/h/a", ["/h/a/"]) and not excluded("/h/ab", ["/h/a"])
    assert not excluded(None, ["/h"]) and not excluded("/h/a", [])
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "big"))
        open(os.path.join(t, "big", "x"), "w").write("x" * 50_000)
        open(os.path.join(t, "small.txt"), "w").write("y" * 10)
        fs = folder_sizes(t)
        assert [os.path.basename(p) for _, p, _ in fs] == ["big", "small.txt"] and fs[0][2] and not fs[1][2], fs
    with tempfile.TemporaryDirectory() as t:   # startup apps: turn off, back on, system file untouched
        sysd, user = os.path.join(t, "sys"), os.path.join(t, "user")
        os.makedirs(sysd)
        open(os.path.join(sysd, "a.desktop"), "w").write("[Desktop Entry]\nName=Alpha\nExec=alpha\n[Desktop Action x]\nName=X\n")
        open(os.path.join(sysd, "b.desktop"), "w").write("[Desktop Entry]\nName=Hidden part\nNoDisplay=true\n")
        open(os.path.join(sysd, "k.desktop"), "w").write("[Desktop Entry]\nName=KDE only\nOnlyShowIn=KDE;\n")
        es = autostart_entries(user, [sysd])
        assert [e["name"] for e in es] == ["Alpha"] and es[0]["enabled"] and es[0]["system"], es
        set_autostart(es[0], False, user)
        es = autostart_entries(user, [sysd])
        assert not es[0]["enabled"] and es[0]["path"].startswith(user), es
        assert "Hidden" not in open(os.path.join(sysd, "a.desktop")).read()
        assert open(es[0]["path"]).read().count("Hidden=") == 1 and "[Desktop Action x]" in open(es[0]["path"]).read()
        set_autostart(es[0], True, user)
        assert autostart_entries(user, [sysd])[0]["enabled"]
    with tempfile.TemporaryDirectory() as t:   # restore from Trash, and refuse to overwrite
        tr = os.path.join(t, "Trash")
        os.makedirs(os.path.join(tr, "files")); os.makedirs(os.path.join(tr, "info"))
        orig = os.path.join(t, "docs", "my file.txt")
        open(os.path.join(tr, "files", "my file.txt"), "w").write("hi")
        open(os.path.join(tr, "info", "my file.txt.trashinfo"), "w").write(
            f"[Trash Info]\nPath={urllib.parse.quote(orig)}\nDeletionDate=2026-12-20T10:00:00\n")
        (e,) = trash_items(tr)
        assert e["orig"] == orig and e["name"] == "my file.txt" and e["deleted"] > 0, e
        assert restore(e) is None and open(orig).read() == "hi" and not trash_items(tr)
        os.makedirs(os.path.join(tr, "files", "x")); open(os.path.join(tr, "info", "x.trashinfo"), "w").write(
            f"[Trash Info]\nPath={urllib.parse.quote(orig)}\nDeletionDate=2026-12-20T11:00:00\n")
        assert restore(trash_items(tr)[0]) and os.path.isdir(os.path.join(tr, "files", "x"))
    assert _flatpak_size("1.2\xa0GB") == 1_200_000_000 and _flatpak_size("812,5 MB") == 812_500_000
    si = system_info()
    assert si["mem_total"] > 0 and si["cores"] >= 1 and si["disks"], si
    assert _docker_size("1.234GB (50%)") == 1_234_000_000 and _docker_size("0B") == 0
    assert fmt_size(6_990_000_000) == "7.0 GB" and fmt_size(512) == "512 bytes"
    with tempfile.TemporaryDirectory() as d:   # last use ignores the folder's own date, and looks inside
        base = os.path.join(d, "app")
        os.makedirs(os.path.join(base, "12", ".config", "app"))
        assert _last_used(os.path.join(d, "none")) == 0
        for root, dirs, files in os.walk(base):
            for n in dirs:
                os.utime(os.path.join(root, n), (1000, 1000))
        assert _last_used(base) == 1000, _last_used(base)
    assert "Last use unknown" in _app_item("x", "x", "Snap 1", 1, None, [], "").subtitle
    with tempfile.TemporaryDirectory() as d:   # a drive's .Trash-UID folder stores paths relative to the drive
        t = os.path.join(d, ".Trash-1000")
        os.makedirs(os.path.join(t, "info")); os.makedirs(os.path.join(t, "files"))
        open(os.path.join(t, "files", "a.txt"), "w").close()
        with open(os.path.join(t, "info", "a.txt.trashinfo"), "w") as f:
            f.write("[Trash Info]\nPath=work/a%20b.txt\nDeletionDate=2026-12-01T10:00:00\n")
        (e,) = _trash_folder(t, d)
        assert e["orig"] == os.path.join(d, "work/a b.txt") and restore(e) is None and os.path.exists(e["orig"])
    calls, real_run, real_log = [], subprocess.run, log
    subprocess.run = lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")
    globals()["log"] = lambda *a: None
    two = [Item(f"snap:{n}", "apps", n, "", CAUTION, cmd=["pkexec", "snap", "remove", n]) for n in ("cf-test-a", "cf-test-b")]
    assert all(ok for _, ok, _ in clean(two)) and calls == [["pkexec", "snap", "remove", "cf-test-a", "cf-test-b"]]
    subprocess.run = real_run
    globals()["log"] = real_log
    print("engine self-check ok")
