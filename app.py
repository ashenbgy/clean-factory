#!/usr/bin/env python3
"""Clean Factory: a cleaner for Ubuntu. Run: python3 app.py"""
import os, sys

# VS Code (snap) terminals leak snap paths that crash GTK 4. Restart once with the normal desktop env.
if not os.environ.get("CF_ENV_FIXED") and os.environ.get("SNAP_NAME") != "clean-factory" and any("/snap/" in os.environ.get(k, "") for k in ("GTK_PATH", "GSETTINGS_SCHEMA_DIR", "GTK_EXE_PREFIX")):
    env = {k: v for k, v in os.environ.items() if k not in (
        "GSETTINGS_SCHEMA_DIR", "GTK_PATH", "GTK_EXE_PREFIX", "GIO_MODULE_DIR", "GTK_IM_MODULE_FILE",
        "GDK_PIXBUF_MODULE_FILE", "GDK_PIXBUF_MODULEDIR", "LOCPATH")}
    env["XDG_DATA_DIRS"] = env.get("XDG_DATA_DIRS_VSCODE_SNAP_ORIG") or "/usr/share/ubuntu:/usr/share/gnome:/usr/local/share:/usr/share"
    env["XDG_CONFIG_DIRS"] = env.get("XDG_CONFIG_DIRS_VSCODE_SNAP_ORIG") or "/etc/xdg/xdg-ubuntu:/etc/xdg"
    env["CF_ENV_FIXED"] = "1"
    os.execve(sys.executable, [sys.executable, *sys.argv], env)

import math, shutil, threading
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("Graphene", "1.0"); gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk, Pango

if os.environ.get("SNAP_NAME") == "clean-factory":
    # Inside the snap: libraries are loaded now (the loader keeps its startup paths), so stop leaking the
    # snap's paths into everything we launch: du, git, gio, docker, pkexec, and Files via "Show in Files".
    for _k in ("LD_LIBRARY_PATH", "PYTHONPATH", "GI_TYPELIB_PATH"):
        os.environ.pop(_k, None)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E
import si
from si import _
si.set_language(E.load_settings().get("language", "auto"))

CSS = b"""
.badge { border-radius: 999px; padding: 2px 10px; font-size: 0.78em; font-weight: 700; }
.badge.safe    { color: @success_color; background-color: alpha(@success_color, 0.14); }
.badge.caution { color: @warning_color; background-color: alpha(@warning_color, 0.16); }
.badge.review  { color: @error_color;   background-color: alpha(@error_color, 0.13); }
.hero-size  { font-size: 46px; font-weight: 800; }
.ring-pct   { font-size: 30px; font-weight: 800; }
.cat-card   { padding: 18px; }
.cat-card .card-size { font-size: 1.45em; font-weight: 700; }
.legend-dot { min-width: 10px; min-height: 10px; border-radius: 999px; }
.legend-dot.used { background: #3584e4; }
.legend-dot.free-up { background: #2ec27e; }
.legend-dot.empty { background: alpha(currentColor, 0.15); }
.mono { font-family: monospace; font-size: 0.9em; }
.numeric { font-feature-settings: "tnum"; }
progressbar.usage trough, progressbar.usage progress { min-height: 8px; border-radius: 999px; }
progressbar.usage progress { background-color: #3584e4; }
"""
SAFETY_TEXT = {E.SAFE: ("Safe", "Rebuilt automatically. Ticked for you"),
               E.CAUTION: ("Caution", "Usually fine, may need re-downloading"),
               E.REVIEW: ("Review", "Could be personal. Check each item")}
PAGE_CHUNK = 150
APP_ID = "io.github.ashenbgy.CleanFactory"
VERSION = "1.3.1"
HERE = os.path.dirname(os.path.abspath(__file__))


def label(text="", css=(), **kw):
    lb = Gtk.Label(label=_(text), **kw)
    for c in css:
        lb.add_css_class(c)
    return lb


def arow(title="", subtitle="", **kw):
    """ActionRow with markup off *before* text is set, so paths with '&' show correctly."""
    kw.pop("use_markup", None)
    r = Adw.ActionRow(use_markup=False, **kw)
    r.set_title(title)
    r.set_subtitle(subtitle or "")
    return r


def badge(safety):
    return label(SAFETY_TEXT[safety][0], ("badge", safety), valign=Gtk.Align.CENTER)


def button(text, cb, css=(), **kw):
    b = Gtk.Button(label=_(text), **kw)
    for c in css:
        b.add_css_class(c)
    b.connect("clicked", lambda *_: cb())
    return b


def vbox(spacing=0, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kw)


def hbox(spacing=0, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, **kw)


def total(items):
    return sum(it.size for it in items)


# ---------------- disk ring ----------------
class Ring(Gtk.Widget):
    """Disk usage ring: blue = used, green = part of used you can free."""
    def __init__(self):
        super().__init__()
        self.set_size_request(210, 210)
        self.used = self.freeable = 0.0

    def set(self, used, freeable):
        self.used, self.freeable = used, min(freeable, used)
        self.queue_draw()

    def _arc(self, snap, cx, cy, r, a0, a1, rgba, width):
        if a1 - a0 <= 0.002:
            return
        b = Gsk.PathBuilder.new()
        if a1 - a0 >= 0.999:
            b.add_circle(Graphene.Point().init(cx, cy), r)
        else:
            t0, t1 = -math.pi / 2 + a0 * 2 * math.pi, -math.pi / 2 + a1 * 2 * math.pi
            b.move_to(cx + r * math.cos(t0), cy + r * math.sin(t0))
            b.svg_arc_to(r, r, 0, (a1 - a0) > 0.5, True, cx + r * math.cos(t1), cy + r * math.sin(t1))
        stroke = Gsk.Stroke.new(width)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        snap.append_stroke(b.to_path(), stroke, rgba)

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        width = 18
        r, cx, cy = min(w, h) / 2 - width, w / 2, h / 2
        fg = self.get_color()
        track = Gdk.RGBA(); track.red, track.green, track.blue, track.alpha = fg.red, fg.green, fg.blue, 0.10
        blue, green = Gdk.RGBA(), Gdk.RGBA()
        blue.parse("#3584e4"); green.parse("#2ec27e")
        self._arc(snap, cx, cy, r, 0, 1, track, width)
        self._arc(snap, cx, cy, r, 0, self.used, blue, width)
        self._arc(snap, cx, cy, r, self.used - self.freeable, self.used, green, width)


# ---------------- category page ----------------
class CategoryPage(Gtk.Stack):
    def __init__(self, win, cat):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.win, self.cat, self.items, self.view, self.checks, self.shown = win, cat, [], [], {}, 0

        self.add_named(Adw.StatusPage(icon_name=cat.icon, title=_(cat.title),
                                      description=_("Run a scan to see what can be cleaned here."),
                                      child=button("Start Scan", win.start_scan, ("pill", "suggested-action"),
                                                   halign=Gtk.Align.CENTER)), "noscan")
        self.empty = Adw.StatusPage(icon_name="emblem-ok-symbolic", title=_("All clean"),
                                    description=_("Nothing to clean in this category."))
        self.add_named(self.empty, "empty")

        body = vbox(18, margin_top=24, margin_bottom=32, margin_start=24, margin_end=24)
        head = hbox(12)
        titles = vbox(4, hexpand=True)
        titles.append(label(cat.title, ("title-1",), xalign=0))
        titles.append(label(cat.desc, ("dim-label",), xalign=0, wrap=True))
        head.append(titles)
        if cat.key == "projects":
            self.folder_btn = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("Choose which folder to search for projects"))
            self.folder_btn.add_css_class("pill")
            self.folder_btn.connect("clicked", lambda *_: win.choose_projects_folder())
            head.append(self.folder_btn)
        body.append(head)

        bar = hbox(8)
        self.summary = label("", ("heading", "numeric"), xalign=0, hexpand=True)
        bar.append(self.summary)
        self.search = Gtk.SearchEntry(placeholder_text=_("Search"), width_chars=16, valign=Gtk.Align.CENTER)
        self.search.connect("search-changed", lambda *_: self.apply_filter())
        bar.append(self.search)
        sel = hbox(0, css_classes=["linked"])
        for text, pick in (("Select Safe", lambda it: it.safety == E.SAFE),
                           ("Select All", lambda it: True), ("Select None", None)):
            sel.append(button(text, lambda p=pick: win.bulk_select(self.view, p),
                              tooltip_text=_("Applies to the items matching your search")))
        bar.append(sel)
        body.append(bar)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        body.append(self.listbox)
        self.no_match = Adw.StatusPage(icon_name="system-search-symbolic", title=_("No matches"),
                                       description=_("Try a different search."), css_classes=["compact"])
        body.append(self.no_match)
        self.more = button("", self.show_more, ("pill",), halign=Gtk.Align.CENTER)
        body.append(self.more)

        clamp = Adw.Clamp(maximum_size=920, tightening_threshold=700, child=body)
        self.add_named(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        self.refresh_folder_label()

    def refresh_folder_label(self):
        if self.cat.key == "projects":
            self.folder_btn.set_label(_(f"Folder: {E.tilde(self.win.settings['projects_root'])}"))

    def populate(self, items, status=""):
        self.items = items
        if status:
            self.empty.set_icon_name(self.cat.icon)
            self.empty.set_title(_(f"{self.cat.title} unavailable"))
            self.empty.set_description(_(status))
        else:
            self.empty.set_icon_name("emblem-ok-symbolic")
            self.empty.set_title(_("All clean"))
            self.empty.set_description(_("Nothing to clean in this category."))
        self.apply_filter()
        self.set_visible_child_name("list" if items else "empty")

    def apply_filter(self):
        q = self.search.get_text().strip().lower()
        self.view = [it for it in self.items if not q or q in it.title.lower() or q in it.subtitle.lower()
                     or (it.path and q in it.path.lower())]
        self.checks, self.shown = {}, 0
        while (row := self.listbox.get_first_child()):
            self.listbox.remove(row)
        n, size = len(self.view), E.fmt_size(total(self.view))
        self.summary.set_label(_(f"{n} of {len(self.items)} items · {size}" if q else
                                 f"{n} item{'s' if n != 1 else ''} · {size}"))
        self.listbox.set_visible(bool(self.view))
        self.no_match.set_visible(not self.view)
        self.show_more()

    def show_more(self):
        for it in self.view[self.shown:self.shown + PAGE_CHUNK]:
            self.listbox.append(self.make_row(it))
        self.shown = min(len(self.view), self.shown + PAGE_CHUNK)
        left = len(self.view) - self.shown
        self.more.set_visible(left > 0)
        self.more.set_label(_(f"Show {min(left, PAGE_CHUNK)} more of {left} smaller items"))

    def make_row(self, it):
        row = arow(title=_(it.title), subtitle=_(it.subtitle) + (f"\n{_(it.hint)}" if it.hint else ""),
                            use_markup=False, subtitle_lines=3, title_lines=1)
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER, active=it.id in self.win.selected)
        check.connect("toggled", lambda c: self.win.set_selected(it, c.get_active()))
        self.checks[it.id] = check
        row.add_prefix(check)
        row.set_activatable_widget(check)
        row.add_suffix(badge(it.safety))
        row.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label"), width_chars=9, xalign=1))
        if it.path:
            b = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Show in Files"),
                           css_classes=["flat", "circular"])
            b.connect("clicked", lambda *_: self.win.reveal(it.path))
            row.add_suffix(b)
            skip = Gtk.Button(icon_name="action-unavailable-symbolic", valign=Gtk.Align.CENTER,
                              tooltip_text=_("Always skip this (add to excluded folders)"), css_classes=["flat", "circular"])
            skip.connect("clicked", lambda *_: self.win.exclude(it.path))
            row.add_suffix(skip)
        return row

    def sync_checks(self):
        for iid, chk in self.checks.items():
            want = iid in self.win.selected
            if chk.get_active() != want:
                chk.set_active(want)


# ---------------- disk usage explorer ----------------
class UsagePage(Gtk.Stack):
    """Read-only folder size browser, starting at home. Each folder is measured with one du pass, then cached."""
    LIMIT = 200

    def __init__(self, win):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.win, self.path, self.cache, self.loading = win, E.HOME, {}, None

        body = vbox(18, margin_top=24, margin_bottom=32, margin_start=24, margin_end=24)
        titles = vbox(4)
        titles.append(label("Disk Usage", ("title-1",), xalign=0))
        titles.append(label("See which folders take the most space. Open a folder to look inside. Nothing is changed here.",
                            ("dim-label",), xalign=0, wrap=True))
        body.append(titles)
        bar = hbox(8)
        self.up = Gtk.Button(icon_name="go-up-symbolic", tooltip_text=_("Up one folder"), valign=Gtk.Align.CENTER)
        self.up.connect("clicked", lambda *_: self.open(os.path.dirname(self.path)))
        bar.append(self.up)
        self.where = label("", ("heading",), xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.START)
        bar.append(self.where)
        bar.append(button("Show in Files", lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(self.path)).launch(
            self.win, None, None), ("pill",)))
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Measure again"), valign=Gtk.Align.CENTER)
        refresh.connect("clicked", lambda *_: (self.cache.clear(), self.open(self.path)))
        bar.append(refresh)
        body.append(bar)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.listbox.connect("row-activated", lambda _lb, row: getattr(row, "dir", None) and self.open(row.dir))
        body.append(self.listbox)
        self.note = label("", ("dim-label", "caption"), halign=Gtk.Align.CENTER)
        body.append(self.note)
        clamp = Adw.Clamp(maximum_size=920, tightening_threshold=700, child=body)
        self.add_named(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")

        busy = vbox(12, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        spin = Gtk.Spinner(spinning=True)
        spin.set_size_request(32, 32)
        busy.append(spin)
        self.busy_label = label("", ("title-3",))
        busy.append(self.busy_label)
        busy.append(label("Big folders can take a minute.", ("dim-label",)))
        self.add_named(busy, "busy")

    def open(self, path):
        path = path if path == E.HOME or path.startswith(E.HOME + "/") else E.HOME
        self.path, self.loading = path, path
        self.where.set_label(E.tilde(path))
        self.up.set_sensitive(path != E.HOME)
        if path in self.cache:
            return self.show(path, self.cache[path])
        self.busy_label.set_label(_(f"Measuring {E.tilde(path)}…"))
        self.set_visible_child_name("busy")

        def work():
            entries = E.folder_sizes(path)
            GLib.idle_add(lambda: self.show(path, entries) and False)
        threading.Thread(target=work, daemon=True).start()

    def show(self, path, entries):
        self.cache[path] = entries
        if path != self.loading:  # the user moved on while this was measuring
            return
        while (row := self.listbox.get_first_child()):
            self.listbox.remove(row)
        whole = max(1, sum(n for n, _, _ in entries))
        for n, p, is_dir in entries[:self.LIMIT]:
            pct = 100 * n / whole
            row = arow(title=os.path.basename(p), subtitle=_(f"{pct:.0f}% of this folder" if pct >= 1 else "Less than 1%"),
                       activatable=is_dir)
            row.dir = p if is_dir else None
            row.add_prefix(Gtk.Image(icon_name="folder-symbolic" if is_dir else "text-x-generic-symbolic"))
            bar = Gtk.ProgressBar(fraction=n / whole, valign=Gtk.Align.CENTER, css_classes=["usage"])
            bar.set_size_request(120, -1)
            row.add_suffix(bar)
            row.add_suffix(label(E.fmt_size(n), ("numeric", "dim-label"), width_chars=9, xalign=1))
            if is_dir:
                row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            else:
                b = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Show in Files"),
                               css_classes=["flat", "circular"])
                b.connect("clicked", lambda *_, q=p: self.win.reveal(q))
                row.add_suffix(b)
            self.listbox.append(row)
        self.listbox.set_visible(bool(entries))
        left = len(entries) - self.LIMIT
        self.note.set_label(_("This folder is empty, or Clean Factory can't read it." if not entries else
                              f"{E.fmt_size(whole)} in all" + (f" · {left} smaller items not shown" if left > 0 else "")))
        self.set_visible_child_name("list")


def scaffold(title, desc, *suffixes):
    """Standard page: big title and description, optional header buttons. Returns (scrolled page, body box)."""
    body = vbox(18, margin_top=24, margin_bottom=32, margin_start=24, margin_end=24)
    head = hbox(8)
    titles = vbox(4, hexpand=True)
    titles.append(label(title, ("title-1",), xalign=0))
    titles.append(label(desc, ("dim-label",), xalign=0, wrap=True))
    head.append(titles)
    for w in suffixes:
        w.set_valign(Gtk.Align.CENTER)
        head.append(w)
    body.append(head)
    clamp = Adw.Clamp(maximum_size=920, tightening_threshold=700, child=body)
    return Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), body


def full_version_page(icon, title):
    return Adw.StatusPage(icon_name=icon, title=_(f"{_(title)} is in the full version"),
                          description=_("The Snap Store version runs in a sandbox and can't reach this. "
                                        f"Get the full version (.deb) from {E.FULL_VERSION_URL}"))


def usage_bar(fraction):
    bar = Gtk.ProgressBar(fraction=max(0.0, min(1.0, fraction)), valign=Gtk.Align.CENTER, css_classes=["usage"])
    bar.set_size_request(160, -1)
    return bar


class StartupPage(Gtk.Stack):
    """Apps that start when you log in. Switching one off writes your own copy in ~/.config/autostart."""
    def __init__(self, win):
        super().__init__()
        self.win = win
        if E.SANDBOX:
            self.add_named(full_version_page("system-run-symbolic", "Startup Apps"), "sandbox")
            return
        page, body = scaffold("Startup Apps", "Apps that start by themselves when you log in. Turning one off makes "
                              "login faster. Nothing is uninstalled, and you can turn it back on any time.",
                              button("Open Folder", lambda: (os.makedirs(E.AUTOSTART_USER, exist_ok=True),
                                     self.win.open_uri(Gio.File.new_for_path(E.AUTOSTART_USER).get_uri())), ("pill",)))
        self.group = Adw.PreferencesGroup()
        body.append(self.group)
        self.rows = []
        self.add_named(page, "list")

    def refresh(self):
        if E.SANDBOX:
            return
        for r in self.rows:
            self.group.remove(r)
        self.rows = []
        entries = E.autostart_entries()
        for e in entries:
            r = Adw.SwitchRow(title=e["name"], subtitle=e["comment"] or e["exec"], use_markup=False, subtitle_lines=2)
            r.set_active(e["enabled"])
            if e["system"]:
                r.add_prefix(badge(E.CAUTION))
                r.set_tooltip_text(_("Comes with Ubuntu or a system package. Turn off only if you know you don't need it"))
            r.connect("notify::active", lambda row, _p, e=e: self.toggle(e, row))
            self.group.add(r)
            self.rows.append(r)
        if not entries:
            r = arow(title=_("No startup apps"), subtitle=_("Nothing starts by itself when you log in."))
            self.group.add(r)
            self.rows.append(r)
        self.group.set_description(_(f"{sum(e['enabled'] for e in entries)} of {len(entries)} turned on. "
                                     "Caution means it came with Ubuntu or a system package.") if entries else None)

    def toggle(self, e, row):
        try:
            E.set_autostart(e, row.get_active())
            self.win.toast(f"{e['name']} will {'start' if row.get_active() else 'no longer start'} when you log in")
        except OSError as err:
            self.win.toast(f"Couldn't change {e['name']}: {err.strerror}")
        self.refresh()


class RestorePage(Gtk.Stack):
    """Everything in your Trash, newest first, with a Restore button that puts it back where it was."""
    LIMIT = 300

    def __init__(self, win):
        super().__init__()
        self.win = win
        if E.SANDBOX:
            self.add_named(full_version_page("edit-undo-symbolic", "Restore"), "sandbox")
            return
        page, body = scaffold("Restore", "Put things you moved to the Trash back where they were. Items deleted "
                              "permanently can't be restored.",
                              button("Open Trash", lambda: self.win.open_uri("trash:///"), ("pill",)),
                              button("Empty Trash", lambda: self.win.empty_trash(), ("pill", "destructive-action")))
        self.group = Adw.PreferencesGroup()
        body.append(self.group)
        self.rows = []
        self.add_named(page, "list")
        self.add_named(Adw.StatusPage(icon_name="user-trash-symbolic", title=_("Trash is empty"),
                                      description=_("There's nothing to restore.")), "empty")

    def refresh(self):
        if E.SANDBOX:
            return
        for r in self.rows:
            self.group.remove(r)
        self.rows = []
        entries = E.trash_items()
        for e in entries[:self.LIMIT]:
            r = arow(title=e["name"], subtitle=_(f"From {E.tilde(os.path.dirname(e['orig']))}"
                                                 + (f" · moved to the Trash {E.time_ago(e['deleted'])}" if e["deleted"] else "")))
            r.add_suffix(button("Restore", lambda e=e: self.restore([e]), ("flat",), valign=Gtk.Align.CENTER))
            self.group.add(r)
            self.rows.append(r)
        more = len(entries) - self.LIMIT
        self.group.set_description(_(f"{len(entries)} item{'s' if len(entries) != 1 else ''} in the Trash"
                                     + (f" · showing the newest {self.LIMIT}" if more > 0 else "")))
        self.set_visible_child_name("list" if entries else "empty")

    def restore(self, entries):
        errors = [(e, why) for e in entries if (why := E.restore(e))]
        ok = len(entries) - len(errors)
        if errors:
            self.win.toast(f"{errors[0][0]['name']}: {_(errors[0][1])}" if len(entries) == 1 else
                           f"Restored {ok}, {len(errors)} couldn't be restored")
        else:
            self.win.toast(f"Restored {entries[0]['name'] if ok == 1 else f'{ok} items'}. Scan again to update the lists")
        self.refresh()


class SystemPage(Gtk.Stack):
    """Read-only overview of the computer: system, processor, graphics, memory, battery and drives."""
    def __init__(self, win):
        super().__init__()
        self.win = win
        page, self.body = scaffold("System Info", "Your computer at a glance. Nothing is changed here.")
        self.groups = []
        self.add_named(page, "list")

    def refresh(self):
        threading.Thread(target=lambda: GLib.idle_add(self.show, E.system_info()), daemon=True).start()

    def show(self, si):
        for g in self.groups:
            self.body.remove(g)
        self.groups = []

        def group(title, rows):
            g = Adw.PreferencesGroup(title=_(title))
            for r in rows:
                g.add(r)
            self.body.append(g)
            self.groups.append(g)

        def row(title, subtitle, icon, bar=None):
            r = arow(title=_(title), subtitle=_(subtitle), subtitle_lines=2)
            r.add_prefix(Gtk.Image(icon_name=icon))
            if bar is not None:
                r.add_suffix(usage_bar(bar))
            return r

        up = int(si["uptime"])
        uptime = f"{up // 86400} d {up % 86400 // 3600} h" if up >= 86400 else f"{up // 3600} h {up % 3600 // 60} min"
        group("System", [row(si["os"], f"{si['host']} · Linux {si['kernel']}", "computer-symbolic"),
                         row("Running for", uptime, "alarm-symbolic")])
        hw = [row("Processor", f"{si['cpu']} · {si['cores']} threads · load {si['load']:.2f}", "system-run-symbolic",
                  min(1.0, si["load"] / si["cores"]))]
        for gpu in si["gpus"]:
            hw.append(row("Graphics", gpu, "video-display-symbolic"))
        used = si["mem_total"] - si["mem_avail"]
        hw.append(row("Memory", f"{E.fmt_size(used)} of {E.fmt_size(si['mem_total'])} in use",
                      "media-flash-symbolic", used / si["mem_total"] if si["mem_total"] else 0))
        if si["swap_total"]:
            su = si["swap_total"] - si["swap_free"]
            hw.append(row("Swap", f"{E.fmt_size(su)} of {E.fmt_size(si['swap_total'])} in use",
                          "media-flash-symbolic", su / si["swap_total"]))
        if si["battery"]:
            pct, state = si["battery"]
            hw.append(row("Battery", f"{pct}% · {state}", "battery-symbolic", pct / 100))
        group("Hardware", hw)
        disks = []
        for d in si["disks"]:
            sub = f"{E.fmt_size(d['used'])} of {E.fmt_size(d['total'])} used, {E.fmt_size(d['total'] - d['used'])} free"
            sub += f" · {d['fs']} · {d['dev']}" if d["dev"] else ""
            disks.append(row(E.tilde(d["mount"]) if d["mount"] != "/" else "System drive (/)", sub,
                             "drive-harddisk-symbolic", d["used"] / d["total"] if d["total"] else 0))
        group("Storage", disks)
        return False


# ---------------- review & clean dialog ----------------
class ReviewDialog(Adw.Dialog):
    def __init__(self, win, items):
        super().__init__(title=_("Review & Clean"), content_width=660, content_height=680)
        self.win, self.items, self.flagged = win, items, {}
        has_files = any(it.path for it in items)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        tv = Adw.ToolbarView(content=self.stack)
        tv.add_top_bar(Adw.HeaderBar())

        # --- review page ---
        page = vbox(20, margin_top=12, margin_bottom=24, margin_start=24, margin_end=24)
        page.append(label(f"{len(items)} item{'s' if len(items) != 1 else ''} · {E.fmt_size(total(items))}",
                          ("title-1", "numeric"), xalign=0))
        page.append(label("Nothing changes until you choose an option below.", ("dim-label",), xalign=0))

        self.risk_group = Adw.PreferencesGroup(title=_("Risk check"))
        self.risk_wait = arow(title=_("Checking for open apps and recent changes…"), use_markup=False)
        self.risk_wait.add_prefix(Gtk.Spinner(spinning=True))
        self.risk_group.add(self.risk_wait)
        page.append(self.risk_group)

        group = Adw.PreferencesGroup(title=_("What will be cleaned"))
        for it in items[:60]:
            r = arow(title=_(it.title), subtitle=_(it.hint or it.subtitle), use_markup=False, subtitle_lines=2)
            r.add_suffix(badge(it.safety))
            r.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label"), width_chars=9, xalign=1))
            group.add(r)
        if len(items) > 60:
            group.add(arow(title=_(f"…and {len(items) - 60} more, {E.fmt_size(total(items[60:]))}")))
        page.append(group)

        notes = (["Move to Trash lets you restore items later, but the space is only freed after you empty the Trash."]
                 * has_files
                 + ["APT cache, system logs, Docker and emptying the Trash always run directly."]
                 * any(it.cmd and it.cat != "apps" for it in items)
                 + ["Apps are uninstalled, not moved to the Trash. You can reinstall them from App Center."]
                 * any(it.cat == "apps" for it in items))
        page.append(label(" ".join(_(n) for n in notes), ("dim-label", "caption"), xalign=0, wrap=True))
        self.stack.add_named(Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER), "review")

        # --- progress page ---
        prog = vbox(14, valign=Gtk.Align.CENTER, margin_start=48, margin_end=48)
        spin = Gtk.Spinner(spinning=True, halign=Gtk.Align.CENTER)
        spin.set_size_request(40, 40)
        prog.append(spin)
        self.prog_title = label("Cleaning…", ("title-2",))
        self.prog_bar = Gtk.ProgressBar()
        self.prog_item = label("", ("dim-label",), ellipsize=Pango.EllipsizeMode.END)
        for w in (self.prog_title, self.prog_bar, self.prog_item):
            prog.append(w)
        self.stack.add_named(prog, "progress")

        # --- dry run page ---
        self.dry_group = Adw.PreferencesGroup(title=_("Dry run"), description=_("Nothing was changed. This is what would happen."))
        dry = vbox(12, margin_top=12, margin_bottom=24, margin_start=24, margin_end=24)
        dry.append(self.dry_group)
        self.stack.add_named(Gtk.ScrolledWindow(child=dry, hscrollbar_policy=Gtk.PolicyType.NEVER), "dry")

        # --- buttons ---
        self.actions = hbox(8, margin_top=12, margin_bottom=12, margin_start=16, margin_end=16)
        self.dry_btn = button("Dry Run", self.dry_run, ("pill",))
        self.back_btn = button("Back", lambda: self.show_page("review"), ("pill",), visible=False)
        self.actions.append(self.dry_btn)
        self.actions.append(self.back_btn)
        self.actions.append(Gtk.Box(hexpand=True))
        if has_files:
            self.actions.append(button("Delete Permanently", lambda: self.confirm("delete"), ("pill", "destructive-action")))
        only_apps = all(it.cat == "apps" for it in items)
        self.actions.append(button("Move to Trash" if has_files else "Uninstall" if only_apps else "Clean",
                                   lambda: self.confirm("trash"),
                                   ("pill", "suggested-action")))
        tv.add_bottom_bar(self.actions)
        self.set_child(tv)

        threading.Thread(target=lambda: GLib.idle_add(self.show_risks, E.risks(items)), daemon=True).start()

    def show_risks(self, flagged):
        self.flagged = flagged
        self.risk_group.remove(self.risk_wait)
        if not flagged:
            self.risk_group.set_description(None)
            r = arow(title=_("No risks found"), subtitle=_("Nothing is in use by an open app or changed in the last few minutes."))
            r.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic", css_classes=["success"]))
            self.risk_group.add(r)
            return
        self.risk_group.set_description(_(f"{len(flagged)} item{'s' if len(flagged) != 1 else ''} worth a second look."))
        self.skip = Adw.SwitchRow(title=_("Skip these items"), subtitle=_("Recommended"), active=True)
        self.risk_group.add(self.skip)
        by_id = {it.id: it for it in self.items}
        for iid, why in list(flagged.items())[:40]:
            r = arow(title=_(by_id[iid].title), subtitle=_(why), use_markup=False, subtitle_lines=2)
            r.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
            self.risk_group.add(r)
        if len(flagged) > 40:
            self.risk_group.add(arow(title=_(f"…and {len(flagged) - 40} more")))

    def final_items(self):
        skip = getattr(self, "skip", None)
        return [it for it in self.items if not (skip and skip.get_active() and it.id in self.flagged)]

    def show_page(self, name):
        self.stack.set_visible_child_name(name)
        self.back_btn.set_visible(name == "dry")
        self.dry_btn.set_visible(name == "review")
        self.actions.set_sensitive(name != "progress")

    def dry_run(self):
        items = self.final_items()
        self.show_page("progress")
        self.prog_title.set_label(_("Running dry run…"))

        def done(results):
            # rebuild the group each time
            parent = self.dry_group.get_parent()
            parent.remove(self.dry_group)
            self.dry_group = Adw.PreferencesGroup(title=_("Dry run"), description=_("Nothing was changed. This is what would happen."))
            skipped = [it for it in self.items if it not in items]
            for it, ok, msg in results:
                r = arow(title=_(it.title), subtitle=_(msg), use_markup=False)
                r.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic" if ok else "dialog-warning-symbolic",
                                       css_classes=["success" if ok else "warning"]))
                r.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label")))
                self.dry_group.add(r)
            for it in skipped:
                r = arow(title=_(it.title), subtitle=_("Would skip: flagged by the risk check"), use_markup=False)
                r.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
                self.dry_group.add(r)
            parent.append(self.dry_group)
            self.show_page("dry")
        threading.Thread(target=lambda: GLib.idle_add(done, E.clean(items, dry=True)), daemon=True).start()

    def confirm(self, mode):
        items = self.final_items()
        if not items:
            self.win.toast("Nothing left to clean after skipping flagged items.")
            return
        asks = []
        if mode == "delete" and any(it.path for it in items):
            n = sum(1 for it in items if it.path)
            asks.append((_("Delete permanently?"),
                         _(f"{n} item{'s' if n != 1 else ''} ({E.fmt_size(total(i for i in items if i.path))}) will be deleted "
                           "and can't be recovered."), _("Delete Permanently")))
        apps = [it.title for it in items if it.cat == "apps"]
        if apps:
            names = ", ".join(apps[:12])
            asks.append((_(f"Uninstall {len(apps)} app{'s' if len(apps) != 1 else ''}?"),
                         (_(f"{names} and {len(apps) - 12} more") if len(apps) > 12 else names) +
                         ". " + _("You may be asked for your password."), _("Uninstall")))
        for it in items:
            if it.extra_confirm:
                asks.append((_(f"Remove {_(it.title).lower()}?"), _(it.extra_confirm), _("Remove")))

        def ask(i):
            if i == len(asks):
                return self.start(items, mode)
            heading, body, ok = asks[i]
            d = Adw.AlertDialog(heading=heading, body=body)
            d.add_response("cancel", _("Cancel"))
            d.add_response("ok", ok)
            d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
            d.set_default_response("cancel")
            d.set_close_response("cancel")
            d.connect("response", lambda _d, resp: ask(i + 1) if resp == "ok" else None)
            d.present(self)
        ask(0)

    def start(self, items, mode):
        self.show_page("progress")
        self.prog_title.set_label(_("Moving to Trash…" if mode == "trash" and any(i.path for i in items) else "Cleaning…"))

        def prog(i, n, it):
            GLib.idle_add(lambda: (self.prog_bar.set_fraction(i / max(n, 1)),
                                   self.prog_item.set_label(f"{i + 1}/{n} · {_(it.title)}" if it else _("Finishing…"))) and False)

        def work():
            results = E.clean(items, mode, progress=prog)
            GLib.idle_add(lambda: (self.close(), self.win.after_clean(results, mode)) and False)
        self.set_can_close(False)
        threading.Thread(target=work, daemon=True).start()

    def close(self):
        self.set_can_close(True)
        super().close()


# ---------------- main window ----------------
class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Clean Factory", default_width=1200, default_height=780,
                         width_request=360, height_request=480)
        self.settings = E.load_settings()
        self.results, self.docker_status, self.selected, self.scanning = {}, "", {}, False

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=150)
        self.stack.add_named(self.build_overview(), "overview")
        self.pages = {}
        for cat in E.CATS:
            self.pages[cat.key] = CategoryPage(self, cat)
            self.stack.add_named(self.pages[cat.key], cat.key)
        self.usage = UsagePage(self)
        self.stack.add_named(self.usage, "usage")
        self.system_page = SystemPage(self)
        self.stack.add_named(self.system_page, "system")
        self.pages["apps"] = CategoryPage(self, E.APPS)
        loading = self.pages["apps"].get_child_by_name("noscan")
        loading.set_title(_("Finding installed apps…"))
        loading.set_description(None)
        loading.set_child(Gtk.Spinner(spinning=True, width_request=32, height_request=32))
        self.stack.add_named(self.pages["apps"], "apps")
        self.startup = StartupPage(self)
        self.stack.add_named(self.startup, "startup")
        self.restore_page = RestorePage(self)
        self.stack.add_named(self.restore_page, "restore")
        self.stack.add_named(self.build_log(), "log")

        # content side
        self.title = Adw.WindowTitle(title=_("Overview"))
        header = Adw.HeaderBar(title_widget=self.title)
        menu = Gio.Menu()
        menu.append(_("Scan Again"), "app.scan")
        menu.append(_("Preferences"), "app.preferences")
        menu.append(_("Open Activity Log File"), "app.open-log")
        menu.append(_("About Clean Factory"), "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text=_("Main menu")))
        self.rescan_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Scan again"))
        self.rescan_btn.connect("clicked", lambda *_: self.start_scan())
        header.pack_end(self.rescan_btn)

        self.sel_label = label("Nothing selected", ("numeric",))
        self.clean_btn = button("Review & Clean…", self.open_review, ("pill", "suggested-action"), sensitive=False)
        self.action_bar = Gtk.ActionBar()
        self.action_bar.pack_start(self.sel_label)
        self.action_bar.pack_end(self.clean_btn)

        self.toasts = Adw.ToastOverlay(child=self.stack)
        content = Adw.ToolbarView(content=self.toasts)
        content.add_top_bar(header)
        content.add_bottom_bar(self.action_bar)

        # sidebar
        self.side = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.side_sizes, self.side_rows = {}, {}
        entries = [("overview", "Overview", "go-home-symbolic"), "Cleanup",
                   *((c.key, c.title, c.icon) for c in E.CATS), "Explore",
                   ("usage", "Disk Usage", "folder-symbolic"), ("system", "System Info", "computer-symbolic"),
                   "Manage", (E.APPS.key, E.APPS.title, E.APPS.icon), ("startup", "Startup Apps", "system-run-symbolic"),
                   "History", ("restore", "Restore", "edit-undo-symbolic"),
                   ("log", "Activity Log", "document-open-recent-symbolic")]
        for e in entries:
            if isinstance(e, str):
                self.side.append(Gtk.ListBoxRow(selectable=False, activatable=False, child=label(
                    e, ("caption-heading", "dim-label"), xalign=0, margin_top=14, margin_bottom=2, margin_start=8)))
                continue
            key, text, icon = e
            box = hbox(12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
            box.append(Gtk.Image(icon_name=icon))
            box.append(label(text, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            size = label("", ("dim-label", "caption", "numeric"))
            box.append(size)
            row = Gtk.ListBoxRow(child=box, name=key)
            self.side_sizes[key], self.side_rows[key] = size, row
            self.side.append(row)
        self.side.connect("row-selected", lambda _lb, row: row and self.navigate(row.get_name()))
        side_tv = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.side, hscrollbar_policy=Gtk.PolicyType.NEVER))
        side_tv.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Clean Factory")))

        self.split = Adw.NavigationSplitView(min_sidebar_width=230, max_sidebar_width=290,
                                             sidebar=Adw.NavigationPage(title="Clean Factory", child=side_tv),
                                             content=Adw.NavigationPage(title=_("Overview"), child=content))
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 760sp"))
        bp.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(bp)
        self.set_content(self.split)

        self.side.select_row(self.side_rows["overview"])
        self.update_disk()
        GLib.idle_add(lambda: self.start_scan() and False)  # scanning is read-only, like opening a folder

    # ----- overview -----
    def build_overview(self):
        body = vbox(28, margin_top=28, margin_bottom=36, margin_start=24, margin_end=24)

        hero = hbox(40, halign=Gtk.Align.CENTER)
        self.ring = Ring()
        ring_center = vbox(0, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.ring_pct = label("–", ("ring-pct", "numeric"))
        ring_center.append(self.ring_pct)
        ring_center.append(label("disk used", ("dim-label", "caption")))
        overlay = Gtk.Overlay(child=self.ring)
        overlay.add_overlay(ring_center)
        ring_col = vbox(14)
        ring_col.append(overlay)
        legend = hbox(14, halign=Gtk.Align.CENTER)
        for css, text in (("used", "Used"), ("free-up", "Can free"), ("empty", "Free")):
            item = hbox(6)
            item.append(Gtk.Box(css_classes=["legend-dot", css], valign=Gtk.Align.CENTER))
            item.append(label(text, ("caption", "dim-label")))
            legend.append(item)
        ring_col.append(legend)
        hero.append(ring_col)

        self.hero_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, valign=Gtk.Align.CENTER,
                                    vhomogeneous=False, hhomogeneous=False)
        scanning = vbox(10)
        spin = Gtk.Spinner(spinning=True, halign=Gtk.Align.START)
        spin.set_size_request(32, 32)
        scanning.append(spin)
        scanning.append(label("Scanning your computer…", ("title-2",), xalign=0))
        self.scan_step = label("", ("dim-label",), xalign=0)
        self.scan_found = label("", ("title-4", "numeric"), xalign=0)
        scanning.append(self.scan_step)
        scanning.append(self.scan_found)
        scanning.append(label("Scanning only reads. Nothing is changed.", ("caption", "dim-label"), xalign=0))
        self.hero_stack.add_named(scanning, "scanning")

        done = vbox(8)
        done.append(label("You can free up", ("heading", "dim-label"), xalign=0))
        self.hero_size = label("", ("hero-size", "numeric"), xalign=0)
        done.append(self.hero_size)
        self.hero_safe = label("", xalign=0, wrap=True, max_width_chars=44)
        done.append(self.hero_safe)
        btns = hbox(10, margin_top=12)
        self.quick_btn = button("Clean Safe Items…", self.quick_clean, ("pill", "suggested-action"))
        btns.append(self.quick_btn)
        btns.append(button("Scan Again", self.start_scan, ("pill",)))
        done.append(btns)
        self.hero_stack.add_named(done, "done")
        hero.append(self.hero_stack)
        body.append(hero)

        self.disk_label = label("", ("dim-label", "numeric"), halign=Gtk.Align.CENTER)
        body.append(self.disk_label)

        body.append(label("Categories", ("title-4",), xalign=0, margin_top=8))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=3,
                           min_children_per_line=1, column_spacing=14, row_spacing=14)
        self.cards = {}
        for cat in E.CATS:
            card = vbox(6)
            top = hbox(8)
            top.append(Gtk.Image(icon_name=cat.icon, pixel_size=26, halign=Gtk.Align.START, hexpand=True))
            card_badges = hbox(4)
            top.append(card_badges)
            card.append(top)
            card.append(label(cat.title, ("heading",), xalign=0, margin_top=6))
            size = label("–", ("card-size", "numeric"), xalign=0)
            card.append(size)
            sub = label(cat.desc, ("caption", "dim-label"), xalign=0, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END)
            card.append(sub)
            b = Gtk.Button(child=card, css_classes=["card", "cat-card"])
            b.connect("clicked", lambda *_, k=cat.key: self.side.select_row(self.side_rows[k]))
            self.cards[cat.key] = (size, sub, card_badges)
            flow.append(b)
        body.append(flow)

        legend_group = Adw.PreferencesGroup(title=_("Safety labels"), margin_top=8)
        for s in (E.SAFE, E.CAUTION, E.REVIEW):
            r = arow(title=_(SAFETY_TEXT[s][1]))
            r.add_prefix(badge(s))
            legend_group.add(r)
        body.append(legend_group)

        self.hero_stack.set_visible_child_name("scanning")
        return Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=1000, child=body), hscrollbar_policy=Gtk.PolicyType.NEVER)

    def update_disk(self):
        du = shutil.disk_usage(E.HOME)
        found = total(it for c in E.CATS for it in self.results.get(c.key, []))
        self.ring.set(du.used / du.total, found / du.total)
        self.ring_pct.set_label(f"{round(100 * du.used / du.total)}%")
        self.disk_label.set_label(_(f"{E.fmt_size(du.used)} used of {E.fmt_size(du.total)} · {E.fmt_size(du.free)} free"))

    def refresh_overview(self):
        everything = [it for c in E.CATS for it in self.results.get(c.key, [])]
        safe = [it for it in everything if it.safety == E.SAFE]
        self.hero_size.set_label(E.fmt_size(total(everything)))
        self.hero_safe.set_label(_(f"{E.fmt_size(total(safe))} of that is marked Safe and can be cleaned right away. "
                                   "Check the rest by category."))
        self.quick_btn.set_sensitive(bool(safe))
        for cat in E.CATS:
            items = self.results.get(cat.key, [])
            size, sub, badges = self.cards[cat.key]
            size.set_label(E.fmt_size(total(items)) if items else _("Nothing found"))
            if cat.key == "docker" and self.docker_status:
                sub.set_label(_(self.docker_status.splitlines()[0]))
            else:
                sub.set_label(_(f"{len(items)} item{'s' if len(items) != 1 else ''} · {cat.desc}" if items else cat.desc))
            while (c := badges.get_first_child()):
                badges.remove(c)
            for s in (E.SAFE, E.CAUTION, E.REVIEW):
                if any(it.safety == s for it in items):
                    badges.append(badge(s))
            self.side_sizes[cat.key].set_label(E.fmt_size(total(items)) if items else "")
        self.update_disk()

    # ----- activity log -----
    def build_log(self):
        body = vbox(14, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
        head = hbox(8)
        titles = vbox(4, hexpand=True)
        titles.append(label("Activity Log", ("title-1",), xalign=0))
        titles.append(label("Every scan and removal, newest first, with the reason when something was skipped or failed.",
                            ("dim-label",), xalign=0, wrap=True))
        head.append(titles)
        head.append(button("Open File", lambda: self.open_uri(Gio.File.new_for_path(E.LOG_FILE).get_uri()),
                           ("pill",), valign=Gtk.Align.CENTER))
        body.append(head)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.NONE,
                                     top_margin=12, bottom_margin=12, left_margin=14, right_margin=14)
        sw = Gtk.ScrolledWindow(child=self.log_view, vexpand=True, css_classes=["card"])
        body.append(sw)
        return Adw.Clamp(maximum_size=1100, child=body)

    def refresh_log(self):
        text = E.read_log()
        lines = text.splitlines()[::-1]
        self.log_view.get_buffer().set_text("\n".join(lines) if lines else _("No activity yet."))

    # ----- navigation -----
    def navigate(self, key):
        self.stack.set_visible_child_name(key)
        cat = E.CAT.get(key)
        self.title.set_title(_(cat.title if cat else {"log": "Activity Log", "usage": "Disk Usage", "system": "System Info",
                                                    "startup": "Startup Apps", "restore": "Restore"}.get(key, "Overview")))
        items = self.results.get(key, [])
        self.title.set_subtitle(_(f"{len(items)} items · {E.fmt_size(total(items))}") if cat and items else "")
        self.action_bar.set_revealed(key not in ("log", "usage", "system", "startup", "restore"))
        if key == "log":
            self.refresh_log()
        if key == "usage" and not self.usage.loading:
            self.usage.open(E.HOME)
        if key == "apps" and "apps" not in self.results:
            self.load_apps()
        if (page := {"system": self.system_page, "startup": self.startup, "restore": self.restore_page}.get(key)):
            page.refresh()
        self.split.set_show_content(True)

    # ----- scanning -----
    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.rescan_btn.set_sensitive(False)
        self.hero_stack.set_visible_child_name("scanning")
        self.side.select_row(self.side_rows["overview"])
        self.scan_step.set_label(_("Starting…"))
        self.scan_found.set_label("")
        settings = dict(self.settings)

        def progress(text, found):
            GLib.idle_add(lambda: (self.scan_step.set_label(f"{_(text)}…" if text != "Done" else _("Finishing…")),
                                   self.scan_found.set_label(_(f"Found {E.fmt_size(found)} so far"))) and False)

        def work():
            res, status = E.scan_all(settings, progress)
            GLib.idle_add(self.scan_done, res, status)
        threading.Thread(target=work, daemon=True).start()

    def scan_done(self, res, status):
        self.scanning = False
        reload_apps = "apps" in self.results
        self.results, self.docker_status = res, status
        # Safe items start ticked, except project folders: reinstalling those costs time, so you opt in.
        self.selected = {it.id: it for k, v in res.items() if k != "projects" for it in v if it.safety == E.SAFE}
        for key, page in self.pages.items():
            if key != "apps":
                page.populate(res.get(key, []), status if key == "docker" else "")
        self.pages["apps"].sync_checks()
        n = sum(len(res.get(c.key, [])) for c in E.CATS)
        E.log_note(f"SCAN      found {n} items, {E.fmt_size(total(it for v in res.values() for it in v))}")
        self.refresh_overview()
        self.update_selection()
        self.hero_stack.set_visible_child_name("done")
        self.rescan_btn.set_sensitive(True)
        if reload_apps:   # the list was opened before, so bring it up to date too
            self.load_apps()
        return False

    # ----- selection -----
    def set_selected(self, it, on):
        if (it.id in self.selected) == on:
            return
        if on:
            self.selected[it.id] = it
        else:
            self.selected.pop(it.id, None)
        for page in self.pages.values():  # same file can appear in two categories
            page.sync_checks()
        self.update_selection()

    def bulk_select(self, items, pick):
        for it in items:
            if pick and pick(it):
                self.selected[it.id] = it
            else:
                self.selected.pop(it.id, None)
        for page in self.pages.values():
            page.sync_checks()
        self.update_selection()

    def update_selection(self):
        n = len(self.selected)
        self.sel_label.set_label(_(f"{n} item{'s' if n != 1 else ''} selected · {E.fmt_size(total(self.selected.values()))}"
                                   if n else "Nothing selected"))
        self.clean_btn.set_sensitive(n > 0 and not self.scanning)

    # ----- cleaning -----
    def open_review(self, items=None):
        items = sorted(items or self.selected.values(), key=lambda it: -it.size)
        if items:
            ReviewDialog(self, items).present(self)

    def quick_clean(self):
        self.open_review([it for c in E.CATS for it in self.results.get(c.key, []) if it.safety == E.SAFE])

    def after_clean(self, results, mode):
        done_ids = {it.id for it, ok, _ in results if ok}
        failed = [r for r in results if not r[1]]
        freed = total(it for it, ok, _ in results if ok)
        for key in self.results:
            self.results[key] = [it for it in self.results[key] if it.id not in done_ids]
            self.pages[key].populate(self.results[key], self.docker_status if key == "docker" else
                                     getattr(self, "apps_status", "") if key == "apps" else "")
        if self.results.get("apps") is not None:
            self.side_sizes["apps"].set_label(E.fmt_size(total(self.results["apps"])) if self.results["apps"] else "")
        for iid in done_ids:
            self.selected.pop(iid, None)
        self.usage.cache.clear()
        self.refresh_overview()
        self.update_selection()
        self.navigate(self.stack.get_visible_child_name())

        trashed = mode == "trash" and any(it.path for it, ok, _ in results if ok)
        msg = _((f"Moved {E.fmt_size(freed)} to the Trash" if trashed else f"Freed {E.fmt_size(freed)}") if done_ids
                else "Nothing was removed")
        if failed:
            msg += " · " + _(f"{len(failed)} couldn't be removed")
        t = Adw.Toast(title=msg, timeout=8, use_markup=False)
        if failed:
            t.set_button_label(_("View Log"))
            t.connect("button-clicked", lambda *_: self.side.select_row(self.side_rows["log"]))
        elif trashed and not E.SANDBOX:   # the snap can't reach the Trash folder
            paths = {it.path for it, ok, _ in results if ok and it.path}
            t.set_title(f"{msg}. {_('Empty the Trash to free the space')}")
            t.set_button_label(_("Undo"))
            t.connect("button-clicked", lambda *_: self.undo_trash(paths))
        self.toasts.add_toast(t)

    def load_apps(self):
        self.results["apps"] = []

        def work():
            items, status = E.scan_apps()
            GLib.idle_add(lambda: self.apps_loaded(items, status) and False)
        threading.Thread(target=work, daemon=True).start()

    def apps_loaded(self, items, status):
        self.results["apps"], self.apps_status = items, status
        self.pages["apps"].populate(items, status)
        self.side_sizes["apps"].set_label(E.fmt_size(total(items)) if items else "")
        if self.stack.get_visible_child_name() == "apps":
            self.navigate("apps")

    # ----- exclusions -----
    def set_exclusions(self, paths):
        self.settings["exclude"] = sorted(set(paths))
        E.save_settings(self.settings)
        for key in self.results:
            self.results[key] = [it for it in self.results[key] if not E.excluded(it.path, self.settings["exclude"])]
            self.pages[key].populate(self.results[key], self.docker_status if key == "docker" else "")
        self.selected = {k: it for k, it in self.selected.items() if not E.excluded(it.path, self.settings["exclude"])}
        self.refresh_overview()
        self.update_selection()

    def exclude(self, path):
        before = list(self.settings["exclude"])
        saved = ({k: list(v) for k, v in self.results.items()}, dict(self.selected))
        self.set_exclusions(before + [path])
        t = Adw.Toast(title=_(f"{E.tilde(path)} will always be skipped"), timeout=6, use_markup=False, button_label=_("Undo"))

        def undo(*_):
            self.settings["exclude"] = before
            E.save_settings(self.settings)
            self.results, self.selected = saved
            for key, page in self.pages.items():
                page.populate(self.results.get(key, []), self.docker_status if key == "docker" else "")
            self.refresh_overview()
            self.update_selection()
        t.connect("button-clicked", undo)
        self.toasts.add_toast(t)

    def undo_trash(self, paths):
        newest = {}
        for e in E.trash_items():   # newest first, so the first match per path is the one just moved
            newest.setdefault(e["orig"], e) if e["orig"] in paths else None
        failed = [e for e in newest.values() if E.restore(e)]
        n = len(newest) - len(failed)
        self.toast(_(f"Restored {n} item{'s' if n != 1 else ''}") + (", " + _(f"{len(failed)} couldn't be restored") if failed else "")
                   + ". " + _("Scan again to update the lists"))

    # ----- misc -----
    def focus_search(self):
        page = self.pages.get(self.stack.get_visible_child_name())
        if page and page.get_visible_child_name() == "list":
            page.search.grab_focus()

    def empty_trash(self):
        d = Adw.AlertDialog(heading=_("Empty Trash?"),
                            body=_("Everything in the Trash, including items you moved there earlier, will be deleted "
                                   "permanently and can't be recovered."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("empty", _("Empty Trash"))
        d.set_response_appearance("empty", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_default_response("cancel")
        d.set_close_response("cancel")

        def respond(_d, resp):
            if resp != "empty":
                return
            trash = E.Item("cmd:trash", "junk", "Trash", "", E.SAFE, size=E.du(os.path.join(E.HOME, ".local/share/Trash/files")),
                           cmd=["gio", "trash", "--empty"])

            def work():
                results = E.clean([trash])  # after_clean drops the Trash row from System Junk and shows "Freed …"
                GLib.idle_add(lambda: self.after_clean(results, "delete") and False)
            threading.Thread(target=work, daemon=True).start()
        d.connect("response", respond)
        d.present(self)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=_(text), timeout=5, use_markup=False))

    def open_uri(self, uri):
        Gtk.UriLauncher.new(uri).launch(self, None, None)

    def reveal(self, path):
        Gtk.FileLauncher.new(Gio.File.new_for_path(path)).open_containing_folder(self, None, None)

    def choose_projects_folder(self, then=None):
        dlg = Gtk.FileDialog(title=_("Choose your projects folder"),
                             initial_folder=Gio.File.new_for_path(self.settings["projects_root"]))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            self.settings["projects_root"] = f.get_path()
            E.save_settings(self.settings)
            self.pages["projects"].refresh_folder_label()
            if then:
                then()
            else:
                self.toast("Projects folder changed. Scanning again…")
                self.start_scan()
        dlg.select_folder(self, None, done)

    def show_preferences(self):
        dlg = Adw.PreferencesDialog(title=_("Preferences"))
        page = Adw.PreferencesPage(title=_("General"), icon_name="preferences-system-symbolic")
        lang_group = Adw.PreferencesGroup()
        codes = [c for c, _n in si.LANGUAGES]
        lang = Adw.ComboRow(title=_("Language"), model=Gtk.StringList.new([_(n) for _c, n in si.LANGUAGES]),
                            selected=codes.index(self.settings.get("language", "auto")))

        def lang_changed(*_a):
            self.settings["language"] = codes[lang.get_selected()]
            E.save_settings(self.settings)
            t = Adw.Toast(title=_("Restart Clean Factory to use the new language"), timeout=8, use_markup=False)
            if not E.SANDBOX:   # the snap needs its launcher's environment, so there you reopen it yourself
                t.set_button_label(_("Restart Now"))
                t.connect("button-clicked", lambda *_a: (closed(), self.get_application().restart()))
            dlg.add_toast(t)
        lang.connect("notify::selected", lang_changed)
        lang_group.add(lang)
        page.add(lang_group)
        group = Adw.PreferencesGroup(title=_("Scanning"), description=_("Changes apply to the next scan."))
        folder = arow(title=_("Projects folder"), subtitle=E.tilde(self.settings["projects_root"]), use_markup=False)
        change = Gtk.Button(label=_("Change…"), valign=Gtk.Align.CENTER)
        change.connect("clicked", lambda *_: self.choose_projects_folder(
            lambda: folder.set_subtitle(E.tilde(self.settings["projects_root"]))))
        folder.add_suffix(change)
        group.add(folder)
        spins = {}
        for key, title, sub, lo, hi, step in (
                ("large_mb", "Large file size", "Files bigger than this many MB", 10, 100000, 50),
                ("downloads_days", "Old downloads", "Not opened for this many days", 7, 3650, 1),
                ("project_idle_days", "Idle projects", "Not worked on for this many days counts as old", 1, 365, 1)):
            r = Adw.SpinRow.new_with_range(lo, hi, step)
            r.set_title(_(title)); r.set_subtitle(_(sub)); r.set_value(self.settings[key])
            spins[key] = r
            group.add(r)
        page.add(group)

        skip = Adw.PreferencesGroup(title=_("Always skip"),
                                    description=_("Never shown in scans and never cleaned. You can also use the "
                                                  "skip button next to any item."))
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Add a folder"), valign=Gtk.Align.CENTER,
                         css_classes=["flat"])
        skip.set_header_suffix(add)
        rows = []

        def fill():
            for r in rows:
                skip.remove(r)
            rows.clear()
            for p in self.settings["exclude"] or [None]:
                r = arow(title=E.tilde(p) if p else _("Nothing skipped yet"))
                if p:
                    rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=_("Stop skipping this"),
                                    valign=Gtk.Align.CENTER, css_classes=["flat", "circular"])
                    rm.connect("clicked", lambda *_, q=p: (self.set_exclusions(
                        [e for e in self.settings["exclude"] if e != q]), fill(),
                        self.toast("Removed. Scan again to see what it holds.")))
                    r.add_suffix(rm)
                skip.add(r)
                rows.append(r)

        def pick(*_):
            def done(d, res):
                try:
                    f = d.select_folder_finish(res)
                except GLib.Error:
                    return
                self.set_exclusions(self.settings["exclude"] + [f.get_path()])
                fill()
            Gtk.FileDialog(title=_("Choose a folder to skip"), initial_folder=Gio.File.new_for_path(E.HOME)).select_folder(
                self, None, done)
        add.connect("clicked", pick)
        fill()
        page.add(skip)
        dlg.add(page)

        def closed(*_):
            changed = False
            for key, r in spins.items():
                v = int(r.get_value())
                changed |= v != self.settings[key]
                self.settings[key] = v
            E.save_settings(self.settings)
            if changed:
                self.toast("Preferences saved. Scan again to apply them.")
        dlg.connect("closed", closed)
        dlg.present(self)


class App(Adw.Application):
    def __init__(self):
        # A strict snap may not own its D-Bus name without an extra slot, so skip registering there
        # (the only cost: a second launch opens a second window instead of focusing the first).
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE if E.SANDBOX
                         else Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        if (w := self.get_active_window()):
            return w.present()
        css = Gtk.CssProvider()
        css.load_from_data(CSS, -1)
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.IconTheme.get_for_display(display).add_search_path(os.path.join(HERE, "data", "icons"))  # running from source
        Gtk.Window.set_default_icon_name(APP_ID)
        win = Window(self)
        for name, cb in (("preferences", win.show_preferences),
                         ("open-log", lambda: win.open_uri(Gio.File.new_for_path(E.LOG_FILE).get_uri())),
                         ("about", lambda: self.show_about(win)),
                         ("scan", win.start_scan),
                         ("search", win.focus_search),
                         ("quit", self.quit)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_, f=cb: f())
            self.add_action(a)
        for action, keys in (("preferences", ["<Control>comma"]), ("scan", ["<Control>r", "F5"]),
                             ("search", ["<Control>f"]), ("quit", ["<Control>q"])):
            self.set_accels_for_action(f"app.{action}", keys)
        win.present()

    def restart(self):
        self.restarting = True
        self.quit()

    def show_about(self, win):
        about = Adw.AboutDialog(
            application_name="Clean Factory", version=VERSION, application_icon=APP_ID, license_type=Gtk.License.MIT_X11,
            developer_name="ashenbgy", developers=["ashenbgy"], designers=["ashenbgy"],
            copyright="© 2026 ashenbgy",
            comments=_("Frees space on Ubuntu by cleaning caches, temp files and old project output. "
                       "Always asks before removing anything."))
        about.add_credit_section(_("Built with"), ["Python", "GTK 4", "libadwaita"])
        about.present(win)


if __name__ == "__main__":
    app = App()
    code = app.run(sys.argv)
    if getattr(app, "restarting", False):   # after run() has given up the app's D-Bus name
        os.execv(sys.executable, [sys.executable, *sys.argv])
    sys.exit(code)
