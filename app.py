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
VERSION = "1.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))


def label(text="", css=(), **kw):
    lb = Gtk.Label(label=text, **kw)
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
    b = Gtk.Button(label=text, **kw)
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

        self.add_named(Adw.StatusPage(icon_name=cat.icon, title=cat.title,
                                      description="Run a scan to see what can be cleaned here.",
                                      child=button("Start Scan", win.start_scan, ("pill", "suggested-action"),
                                                   halign=Gtk.Align.CENTER)), "noscan")
        self.empty = Adw.StatusPage(icon_name="emblem-ok-symbolic", title="All clean",
                                    description="Nothing to clean in this category.")
        self.add_named(self.empty, "empty")

        body = vbox(18, margin_top=24, margin_bottom=32, margin_start=24, margin_end=24)
        head = hbox(12)
        titles = vbox(4, hexpand=True)
        titles.append(label(cat.title, ("title-1",), xalign=0))
        titles.append(label(cat.desc, ("dim-label",), xalign=0, wrap=True))
        head.append(titles)
        if cat.key == "projects":
            self.folder_btn = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text="Choose which folder to search for projects")
            self.folder_btn.add_css_class("pill")
            self.folder_btn.connect("clicked", lambda *_: win.choose_projects_folder())
            head.append(self.folder_btn)
        body.append(head)

        bar = hbox(8)
        self.summary = label("", ("heading", "numeric"), xalign=0, hexpand=True)
        bar.append(self.summary)
        self.search = Gtk.SearchEntry(placeholder_text="Search", width_chars=16, valign=Gtk.Align.CENTER)
        self.search.connect("search-changed", lambda *_: self.apply_filter())
        bar.append(self.search)
        sel = hbox(0, css_classes=["linked"])
        for text, pick in (("Select Safe", lambda it: it.safety == E.SAFE),
                           ("Select All", lambda it: True), ("Select None", None)):
            sel.append(button(text, lambda p=pick: win.bulk_select(self.view, p),
                              tooltip_text="Applies to the items matching your search"))
        bar.append(sel)
        body.append(bar)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        body.append(self.listbox)
        self.no_match = Adw.StatusPage(icon_name="system-search-symbolic", title="No matches",
                                       description="Try a different search.", css_classes=["compact"])
        body.append(self.no_match)
        self.more = button("", self.show_more, ("pill",), halign=Gtk.Align.CENTER)
        body.append(self.more)

        clamp = Adw.Clamp(maximum_size=920, tightening_threshold=700, child=body)
        self.add_named(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        self.refresh_folder_label()

    def refresh_folder_label(self):
        if self.cat.key == "projects":
            self.folder_btn.set_label(f"Folder: {E.tilde(self.win.settings['projects_root'])}")

    def populate(self, items, status=""):
        self.items = items
        if status:
            self.empty.set_icon_name(self.cat.icon)
            self.empty.set_title(f"{self.cat.title} unavailable")
            self.empty.set_description(status)
        else:
            self.empty.set_icon_name("emblem-ok-symbolic")
            self.empty.set_title("All clean")
            self.empty.set_description("Nothing to clean in this category.")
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
        self.summary.set_label(f"{n} of {len(self.items)} items · {size}" if q else
                               f"{n} item{'s' if n != 1 else ''} · {size}")
        self.listbox.set_visible(bool(self.view))
        self.no_match.set_visible(not self.view)
        self.show_more()

    def show_more(self):
        for it in self.view[self.shown:self.shown + PAGE_CHUNK]:
            self.listbox.append(self.make_row(it))
        self.shown = min(len(self.view), self.shown + PAGE_CHUNK)
        left = len(self.view) - self.shown
        self.more.set_visible(left > 0)
        self.more.set_label(f"Show {min(left, PAGE_CHUNK)} more of {left} smaller items")

    def make_row(self, it):
        row = arow(title=it.title, subtitle=it.subtitle + (f"\n{it.hint}" if it.hint else ""),
                            use_markup=False, subtitle_lines=3, title_lines=1)
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER, active=it.id in self.win.selected)
        check.connect("toggled", lambda c: self.win.set_selected(it, c.get_active()))
        self.checks[it.id] = check
        row.add_prefix(check)
        row.set_activatable_widget(check)
        row.add_suffix(badge(it.safety))
        row.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label"), width_chars=9, xalign=1))
        if it.path:
            b = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Show in Files",
                           css_classes=["flat", "circular"])
            b.connect("clicked", lambda *_: self.win.reveal(it.path))
            row.add_suffix(b)
            skip = Gtk.Button(icon_name="action-unavailable-symbolic", valign=Gtk.Align.CENTER,
                              tooltip_text="Always skip this (add to excluded folders)", css_classes=["flat", "circular"])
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
        self.up = Gtk.Button(icon_name="go-up-symbolic", tooltip_text="Up one folder", valign=Gtk.Align.CENTER)
        self.up.connect("clicked", lambda *_: self.open(os.path.dirname(self.path)))
        bar.append(self.up)
        self.where = label("", ("heading",), xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.START)
        bar.append(self.where)
        bar.append(button("Show in Files", lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(self.path)).launch(
            self.win, None, None), ("pill",)))
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Measure again", valign=Gtk.Align.CENTER)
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
        self.busy_label.set_label(f"Measuring {E.tilde(path)}…")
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
            row = arow(title=os.path.basename(p), subtitle=f"{pct:.0f}% of this folder" if pct >= 1 else "Less than 1%",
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
                b = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Show in Files",
                               css_classes=["flat", "circular"])
                b.connect("clicked", lambda *_, q=p: self.win.reveal(q))
                row.add_suffix(b)
            self.listbox.append(row)
        self.listbox.set_visible(bool(entries))
        left = len(entries) - self.LIMIT
        self.note.set_label("This folder is empty, or Clean Factory can't read it." if not entries else
                            f"{E.fmt_size(whole)} in all" + (f" · {left} smaller items not shown" if left > 0 else ""))
        self.set_visible_child_name("list")


# ---------------- review & clean dialog ----------------
class ReviewDialog(Adw.Dialog):
    def __init__(self, win, items):
        super().__init__(title="Review & Clean", content_width=660, content_height=680)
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

        self.risk_group = Adw.PreferencesGroup(title="Risk check")
        self.risk_wait = arow(title="Checking for open apps and recent changes…", use_markup=False)
        self.risk_wait.add_prefix(Gtk.Spinner(spinning=True))
        self.risk_group.add(self.risk_wait)
        page.append(self.risk_group)

        group = Adw.PreferencesGroup(title="What will be cleaned")
        for it in items[:60]:
            r = arow(title=it.title, subtitle=it.hint or it.subtitle, use_markup=False, subtitle_lines=2)
            r.add_suffix(badge(it.safety))
            r.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label"), width_chars=9, xalign=1))
            group.add(r)
        if len(items) > 60:
            group.add(arow(title=f"…and {len(items) - 60} more, {E.fmt_size(total(items[60:]))}"))
        page.append(group)

        note = ("Move to Trash lets you restore items later, but the space is only freed after you empty the Trash. "
                if has_files else "")
        if any(it.cmd for it in items):
            note += "APT cache, system logs, Docker and emptying the Trash always run directly."
        page.append(label(note, ("dim-label", "caption"), xalign=0, wrap=True))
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
        self.dry_group = Adw.PreferencesGroup(title="Dry run", description="Nothing was changed. This is what would happen.")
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
        self.actions.append(button("Move to Trash" if has_files else "Clean", lambda: self.confirm("trash"),
                                   ("pill", "suggested-action")))
        tv.add_bottom_bar(self.actions)
        self.set_child(tv)

        threading.Thread(target=lambda: GLib.idle_add(self.show_risks, E.risks(items)), daemon=True).start()

    def show_risks(self, flagged):
        self.flagged = flagged
        self.risk_group.remove(self.risk_wait)
        if not flagged:
            self.risk_group.set_description(None)
            r = arow(title="No risks found", subtitle="Nothing is in use by an open app or changed in the last few minutes.")
            r.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic", css_classes=["success"]))
            self.risk_group.add(r)
            return
        self.risk_group.set_description(f"{len(flagged)} item{'s' if len(flagged) != 1 else ''} worth a second look.")
        self.skip = Adw.SwitchRow(title="Skip these items", subtitle="Recommended", active=True)
        self.risk_group.add(self.skip)
        by_id = {it.id: it for it in self.items}
        for iid, why in list(flagged.items())[:40]:
            r = arow(title=by_id[iid].title, subtitle=why, use_markup=False, subtitle_lines=2)
            r.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
            self.risk_group.add(r)
        if len(flagged) > 40:
            self.risk_group.add(arow(title=f"…and {len(flagged) - 40} more"))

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
        self.prog_title.set_label("Running dry run…")

        def done(results):
            # rebuild the group each time
            parent = self.dry_group.get_parent()
            parent.remove(self.dry_group)
            self.dry_group = Adw.PreferencesGroup(title="Dry run", description="Nothing was changed. This is what would happen.")
            skipped = [it for it in self.items if it not in items]
            for it, ok, msg in results:
                r = arow(title=it.title, subtitle=msg, use_markup=False)
                r.add_prefix(Gtk.Image(icon_name="emblem-ok-symbolic" if ok else "dialog-warning-symbolic",
                                       css_classes=["success" if ok else "warning"]))
                r.add_suffix(label(E.fmt_size(it.size), ("numeric", "dim-label")))
                self.dry_group.add(r)
            for it in skipped:
                r = arow(title=it.title, subtitle="Would skip: flagged by the risk check", use_markup=False)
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
            asks.append(("Delete permanently?",
                         f"{n} item{'s' if n != 1 else ''} ({E.fmt_size(total(i for i in items if i.path))}) will be deleted "
                         "and can't be recovered.", "Delete Permanently"))
        for it in items:
            if it.extra_confirm:
                asks.append((f"Remove {it.title.lower()}?", it.extra_confirm, "Remove"))

        def ask(i):
            if i == len(asks):
                return self.start(items, mode)
            heading, body, ok = asks[i]
            d = Adw.AlertDialog(heading=heading, body=body)
            d.add_response("cancel", "Cancel")
            d.add_response("ok", ok)
            d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
            d.set_default_response("cancel")
            d.set_close_response("cancel")
            d.connect("response", lambda _d, resp: ask(i + 1) if resp == "ok" else None)
            d.present(self)
        ask(0)

    def start(self, items, mode):
        self.show_page("progress")
        self.prog_title.set_label("Moving to Trash…" if mode == "trash" and any(i.path for i in items) else "Cleaning…")

        def prog(i, n, it):
            GLib.idle_add(lambda: (self.prog_bar.set_fraction(i / max(n, 1)),
                                   self.prog_item.set_label(f"{i + 1} of {n} · {it.title}" if it else "Finishing…")) and False)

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
        self.stack.add_named(self.build_log(), "log")

        # content side
        self.title = Adw.WindowTitle(title="Overview")
        header = Adw.HeaderBar(title_widget=self.title)
        menu = Gio.Menu()
        menu.append("Scan Again", "app.scan")
        menu.append("Preferences", "app.preferences")
        menu.append("Open Activity Log File", "app.open-log")
        menu.append("About Clean Factory", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Main menu"))
        self.rescan_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Scan again")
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
        entries = [("overview", "Overview", "go-home-symbolic"), "Clean",
                   *((c.key, c.title, c.icon) for c in E.CATS), "Explore",
                   ("usage", "Disk Usage", "folder-symbolic"), "History",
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
                                             content=Adw.NavigationPage(title="Overview", child=content))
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

        legend_group = Adw.PreferencesGroup(title="Safety labels", margin_top=8)
        for s in (E.SAFE, E.CAUTION, E.REVIEW):
            r = arow(title=SAFETY_TEXT[s][1])
            r.add_prefix(badge(s))
            legend_group.add(r)
        body.append(legend_group)

        self.hero_stack.set_visible_child_name("scanning")
        return Gtk.ScrolledWindow(child=Adw.Clamp(maximum_size=1000, child=body), hscrollbar_policy=Gtk.PolicyType.NEVER)

    def update_disk(self):
        du = shutil.disk_usage(E.HOME)
        found = total(it for v in self.results.values() for it in v)
        self.ring.set(du.used / du.total, found / du.total)
        self.ring_pct.set_label(f"{round(100 * du.used / du.total)}%")
        self.disk_label.set_label(f"{E.fmt_size(du.used)} used of {E.fmt_size(du.total)} · {E.fmt_size(du.free)} free")

    def refresh_overview(self):
        everything = [it for v in self.results.values() for it in v]
        safe = [it for it in everything if it.safety == E.SAFE]
        self.hero_size.set_label(E.fmt_size(total(everything)))
        self.hero_safe.set_label(f"{E.fmt_size(total(safe))} of that is marked Safe and can be cleaned right away. "
                                 "Check the rest by category.")
        self.quick_btn.set_sensitive(bool(safe))
        for cat in E.CATS:
            items = self.results.get(cat.key, [])
            size, sub, badges = self.cards[cat.key]
            size.set_label(E.fmt_size(total(items)) if items else "Nothing found")
            if cat.key == "docker" and self.docker_status:
                sub.set_label(self.docker_status.splitlines()[0])
            else:
                sub.set_label(f"{len(items)} item{'s' if len(items) != 1 else ''} · {cat.desc}" if items else cat.desc)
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
        self.log_view.get_buffer().set_text("\n".join(lines) if lines else "No activity yet.")

    # ----- navigation -----
    def navigate(self, key):
        self.stack.set_visible_child_name(key)
        cat = E.CAT.get(key)
        self.title.set_title(cat.title if cat else {"log": "Activity Log", "usage": "Disk Usage"}.get(key, "Overview"))
        items = self.results.get(key, [])
        self.title.set_subtitle(f"{len(items)} items · {E.fmt_size(total(items))}" if cat and items else "")
        self.action_bar.set_revealed(key not in ("log", "usage"))
        if key == "log":
            self.refresh_log()
        if key == "usage" and not self.usage.loading:
            self.usage.open(E.HOME)
        self.split.set_show_content(True)

    # ----- scanning -----
    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.rescan_btn.set_sensitive(False)
        self.hero_stack.set_visible_child_name("scanning")
        self.side.select_row(self.side_rows["overview"])
        self.scan_step.set_label("Starting…")
        self.scan_found.set_label("")
        settings = dict(self.settings)

        def progress(text, found):
            GLib.idle_add(lambda: (self.scan_step.set_label(f"{text}…" if text != "Done" else "Finishing…"),
                                   self.scan_found.set_label(f"Found {E.fmt_size(found)} so far")) and False)

        def work():
            res, status = E.scan_all(settings, progress)
            GLib.idle_add(self.scan_done, res, status)
        threading.Thread(target=work, daemon=True).start()

    def scan_done(self, res, status):
        self.scanning = False
        self.results, self.docker_status = res, status
        # Safe items start ticked, except project folders: reinstalling those costs time, so you opt in.
        self.selected = {it.id: it for k, v in res.items() if k != "projects" for it in v if it.safety == E.SAFE}
        for key, page in self.pages.items():
            page.populate(res.get(key, []), status if key == "docker" else "")
        n = sum(len(v) for v in res.values())
        E.log_note(f"SCAN      found {n} items, {E.fmt_size(total(it for v in res.values() for it in v))}")
        self.refresh_overview()
        self.update_selection()
        self.hero_stack.set_visible_child_name("done")
        self.rescan_btn.set_sensitive(True)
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
        self.sel_label.set_label(f"{n} item{'s' if n != 1 else ''} selected · {E.fmt_size(total(self.selected.values()))}"
                                 if n else "Nothing selected")
        self.clean_btn.set_sensitive(n > 0 and not self.scanning)

    # ----- cleaning -----
    def open_review(self, items=None):
        items = sorted(items or self.selected.values(), key=lambda it: -it.size)
        if items:
            ReviewDialog(self, items).present(self)

    def quick_clean(self):
        self.open_review([it for v in self.results.values() for it in v if it.safety == E.SAFE])

    def after_clean(self, results, mode):
        done_ids = {it.id for it, ok, _ in results if ok}
        failed = [r for r in results if not r[1]]
        freed = total(it for it, ok, _ in results if ok)
        for key in self.results:
            self.results[key] = [it for it in self.results[key] if it.id not in done_ids]
            self.pages[key].populate(self.results[key], self.docker_status if key == "docker" else "")
        for iid in done_ids:
            self.selected.pop(iid, None)
        self.usage.cache.clear()
        self.refresh_overview()
        self.update_selection()
        self.navigate(self.stack.get_visible_child_name())

        trashed = mode == "trash" and any(it.path for it, ok, _ in results if ok)
        msg = (f"Moved {E.fmt_size(freed)} to the Trash" if trashed else f"Freed {E.fmt_size(freed)}") if done_ids else "Nothing was removed"
        if failed:
            msg += f" · {len(failed)} couldn't be removed"
        t = Adw.Toast(title=msg, timeout=8, use_markup=False)
        if failed:
            t.set_button_label("View Log")
            t.connect("button-clicked", lambda *_: self.side.select_row(self.side_rows["log"]))
        elif trashed and not E.SANDBOX:   # the snap can't reach the Trash folder to empty it
            t.set_title(f"{msg}. Empty the Trash to free the space")
            t.set_button_label("Empty Trash")
            t.connect("button-clicked", lambda *_: self.empty_trash())
        self.toasts.add_toast(t)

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
        t = Adw.Toast(title=f"{E.tilde(path)} will always be skipped", timeout=6, use_markup=False, button_label="Undo")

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

    # ----- misc -----
    def focus_search(self):
        page = self.pages.get(self.stack.get_visible_child_name())
        if page and page.get_visible_child_name() == "list":
            page.search.grab_focus()

    def empty_trash(self):
        d = Adw.AlertDialog(heading="Empty Trash?",
                            body="Everything in the Trash, including items you moved there earlier, will be deleted "
                                 "permanently and can't be recovered.")
        d.add_response("cancel", "Cancel")
        d.add_response("empty", "Empty Trash")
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
        self.toasts.add_toast(Adw.Toast(title=text, timeout=5, use_markup=False))

    def open_uri(self, uri):
        Gtk.UriLauncher.new(uri).launch(self, None, None)

    def reveal(self, path):
        Gtk.FileLauncher.new(Gio.File.new_for_path(path)).open_containing_folder(self, None, None)

    def choose_projects_folder(self, then=None):
        dlg = Gtk.FileDialog(title="Choose your projects folder",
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
        dlg = Adw.PreferencesDialog(title="Preferences")
        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        group = Adw.PreferencesGroup(title="Scanning", description="Changes apply to the next scan.")
        folder = arow(title="Projects folder", subtitle=E.tilde(self.settings["projects_root"]), use_markup=False)
        change = Gtk.Button(label="Change…", valign=Gtk.Align.CENTER)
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
            r.set_title(title); r.set_subtitle(sub); r.set_value(self.settings[key])
            spins[key] = r
            group.add(r)
        page.add(group)

        skip = Adw.PreferencesGroup(title="Always skip",
                                    description="Never shown in scans and never cleaned. You can also use the "
                                                "skip button next to any item.")
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add a folder", valign=Gtk.Align.CENTER,
                         css_classes=["flat"])
        skip.set_header_suffix(add)
        rows = []

        def fill():
            for r in rows:
                skip.remove(r)
            rows.clear()
            for p in self.settings["exclude"] or [None]:
                r = arow(title=E.tilde(p) if p else "Nothing skipped yet")
                if p:
                    rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Stop skipping this",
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
            Gtk.FileDialog(title="Choose a folder to skip", initial_folder=Gio.File.new_for_path(E.HOME)).select_folder(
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

    def show_about(self, win):
        about = Adw.AboutDialog(
            application_name="Clean Factory", version=VERSION, application_icon=APP_ID, license_type=Gtk.License.MIT_X11,
            developer_name="ashenbgy", developers=["ashenbgy"], designers=["ashenbgy"],
            copyright="© 2026 ashenbgy",
            comments="Frees space on Ubuntu by cleaning caches, temp files and old project output. "
                     "Always asks before removing anything.")
        about.add_credit_section("Built with", ["Python", "GTK 4", "libadwaita"])
        about.present(win)


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
