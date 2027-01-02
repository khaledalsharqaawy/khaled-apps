# -*- coding: utf-8 -*-
"""gui.py — واجهة GTK3 لمدير البرامج (شجرة أقسام وبرامج، عربية، RTL)."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Atk", "1.0")
from gi.repository import Atk, Gdk, GLib, Gtk, Pango  # noqa: E402

from . import APP_NAME, __version__, apps, arabic, data, desktop, exec_util, safety  # noqa: E402

CSS = """
window, dialog { font-family: "Noto Sans Arabic", "Cantarell", "DejaVu Sans", sans-serif; }
.pkg-name { font-weight: bold; font-size: 12pt; }
.dim { color: #5e5c64; }
.hint { font-size: 9.5pt; color: #5e5c64; }
.section-title { font-weight: bold; font-size: 10.5pt; color: #241f31; }
.count { font-size: 10pt; color: #5e5c64; }
.big-title { font-size: 13pt; font-weight: bold; }
treeview { font-size: 10.5pt; }
"""

# أعمدة موديل الشجرة
COL_MARKUP = 0
COL_NAME = 1
COL_IS_SECTION = 2
COL_KEY = 3
COL_PKG = 4


def _load_css():
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(CSS.encode("utf-8"))
    except Exception:
        return
    screen = Gdk.Screen.get_default()
    if screen is not None:
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def _a11y(widget, name, description=None):
    try:
        acc = widget.get_accessible()
        if acc is not None:
            acc.set_name(name)
            if description:
                acc.set_description(description)
    except Exception:
        pass
    if description:          # التلميح للشرح بس؛ الاسم لوحده مش تلميح مفيد
        widget.set_tooltip_text(description)
    return widget


def _a11y_hide(widget):
    try:
        acc = widget.get_accessible()
        role = getattr(Atk.Role, "REDUNDANT_OBJECT", None)
        if acc is not None and role is not None:
            acc.set_role(role)
    except Exception:
        pass


def _a11y_state(widget, name, description=""):
    """يضبط الاسم والوصف دايمًا — حتى لو الوصف فاضي (يتشال القديم).

    أوركا بتنطق الوصف مع اسم الزرار، فهو مكان «سبب التعطيل».
    """
    try:
        acc = widget.get_accessible()
        if acc is not None:
            acc.set_name(name)
            acc.set_description(description or "")
    except Exception:
        pass
    widget.set_tooltip_text(description or None)
    return widget


def _rtl_message(dlg):
    try:
        for child in dlg.get_message_area().get_children():
            if isinstance(child, Gtk.Label):
                child.set_xalign(0.0)
                child.set_direction(Gtk.TextDirection.RTL)
                child.set_line_wrap(True)
    except Exception:
        pass


def _shell_quote(text):
    """اقتباس آمن لمسار في الطرفية."""
    return "'" + str(text).replace("'", "'\\''") + "'"


def _esc(text):
    return GLib.markup_escape_text(text or "")


class ManagerWindow(Gtk.Window):
    def __init__(self, initial_search="", screenshot=None, screenshot_delay=1400,
                 select_name=""):
        Gtk.Window.__init__(self, title=APP_NAME)
        self.set_default_size(1020, 720)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("system-software-install")
        _a11y(self, APP_NAME,
              "قائمة البرامج المثبتة وإزالتها بأمان — الإصدار %s" % __version__)

        self.packages = []
        self.package_by_name = {}
        self.section_filter = "user"
        self.show_hidden = False        # المخفي (NoDisplay/Hidden) مقفول افتراضيًا
        self.show_commands = False      # أوامر الطرفية مقفولة افتراضيًا
        self.show_all_apps = False      # الافتراضي: اللي نزّله بعد النظام
        self._typeahead = ""
        self._typeahead_at = 0.0
        self._commands_loaded = False
        self.debug_keys = os.environ.get("KHALED_DEBUG_KEYS") == "1"
        self.type_filter = "all"
        self._expanded = set()
        self._section_iters = {}
        self._busy_dialog = None
        self._screenshot = screenshot
        self._screenshot_delay = screenshot_delay
        self._select_name = select_name
        self._last_load = 0.0
        self._loading = False

        self._build_ui()
        self.connect("key-press-event", self._on_key_press)
        self.connect("destroy", self._on_destroy)
        self.connect("focus-in-event", self._on_focus_in)
        # أول ما النافذة تتحقق: التركيز على قائمة البرامج، مش على خانة البحث.
        # (قبل التحقق GTK بيختار أول ودجة في الشجرة، وكانت خانة البحث زمان.)
        self.connect("realize", self._on_realize)

        if initial_search:
            self.search.set_text(initial_search)

        GLib.idle_add(self._load_data_async)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title(APP_NAME)
        header.set_subtitle("البرامج المثبتة يدويًا · الإصدار %s" % __version__)
        self.set_titlebar(header)

        refresh_btn = Gtk.Button()
        refresh_btn.add(Gtk.Image.new_from_icon_name("view-refresh-symbolic",
                                                     Gtk.IconSize.BUTTON))
        _a11y(refresh_btn, "تحديث")
        refresh_btn.connect("clicked", lambda *a: self.refresh())
        header.pack_start(refresh_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)

        # خانة البحث بقت في شريط سفلي تحت القايمة والأزرار (آخر _build_ui)،
        # عشان البرنامج يفتح على قائمة البرامج والتركيز يبقى عليها.

        # قسم واحد بس: البرامج المثبتة من المستخدم
        section_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        section_bar.set_margin_start(12)
        section_bar.set_margin_end(12)
        section_bar.set_margin_bottom(6)
        self.section_bar = section_bar
        root.pack_start(section_bar, False, False, 0)

        self.section_buttons = {}
        self.section_title = Gtk.Label(label="البرامج المثبتة من المستخدم")
        self.section_title.set_xalign(1.0)
        self.section_title.get_style_context().add_class("section-title")
        _a11y(self.section_title, "البرامج المثبتة من المستخدم")
        section_bar.pack_start(self.section_title, False, False, 0)

        self.btn_all_apps = Gtk.ToggleButton(label="كل التطبيقات")
        _a11y(self.btn_all_apps, "كل التطبيقات")
        self.btn_all_apps.set_tooltip_text(
            "اعرض كل التطبيقات، مش اللي نزّلتها بعد النظام بس (F4)")
        self.btn_all_apps.connect("toggled", self._on_all_apps_toggled)
        section_bar.pack_start(self.btn_all_apps, False, False, 0)

        self.btn_hidden = Gtk.ToggleButton(label="إظهار المخفي")
        _a11y(self.btn_hidden, "إظهار المخفي")
        self.btn_hidden.set_tooltip_text("اعرض التطبيقات المخفية (F2)")
        self.btn_hidden.connect("toggled", self._on_hidden_toggled)
        section_bar.pack_start(self.btn_hidden, False, False, 0)

        self.btn_commands = Gtk.ToggleButton(label="إظهار أوامر الطرفية")
        _a11y(self.btn_commands, "إظهار أوامر الطرفية")
        self.btn_commands.set_tooltip_text(
            "اعرض أوامر /usr/local/bin و~/.local/bin اللي مالهاش أيقونة (F3)")
        self.btn_commands.connect("toggled", self._on_commands_toggled)
        section_bar.pack_start(self.btn_commands, False, False, 0)

        self.count_label = Gtk.Label(label="جارٍ قراءة البرامج…")
        self.count_label.set_xalign(1.0)
        self.count_label.set_hexpand(True)
        self.count_label.set_margin_start(14)
        self.count_label.get_style_context().add_class("count")
        section_bar.pack_end(self.count_label, False, False, 0)

        # الشجرة: مستوى الأقسام ومستوى البرامج
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_margin_start(12)
        self.stack.set_margin_end(12)
        root.pack_start(self.stack, True, True, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.IN)

        self.store = Gtk.ListStore(str, str, bool, str, object)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(False)
        self.tree.set_show_expanders(False)
        self.tree.set_enable_search(False)
        _a11y(self.tree, "قائمة البرامج")

        column = Gtk.TreeViewColumn("البرامج")
        column.set_expand(True)
        column.set_resizable(True)
        cell = Gtk.CellRendererText()
        cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        cell.set_property("ellipsize-set", True)
        column.pack_start(cell, True)
        column.set_cell_data_func(cell, self._render_cell)
        self.tree.append_column(column)

        self.tree.connect("cursor-changed", self._on_cursor_changed)
        self.tree.connect("key-press-event", self._on_tree_key)
        self.tree.connect("row-expanded", self._on_row_expanded)
        self.tree.connect("row-collapsed", self._on_row_collapsed)
        self.tree.connect("button-press-event", self._on_button_press)
        self.tree.connect("row-activated", self._on_row_activated)
        scroller.add(self.tree)
        self.stack.add_named(scroller, "tree")

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_halign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("system-search-symbolic",
                                            Gtk.IconSize.DIALOG)
        empty.pack_start(icon, False, False, 0)
        self.empty_label = Gtk.Label(label="لا توجد نتائج مطابقة")
        self.empty_label.get_style_context().add_class("big-title")
        empty.pack_start(self.empty_label, False, False, 0)
        self.empty_hint = Gtk.Label(label="جرّب كلمة بحث أخرى أو أزل التصفية.")
        self.empty_hint.get_style_context().add_class("hint")
        empty.pack_start(self.empty_hint, False, False, 0)
        self.stack.add_named(empty, "empty")

        # شريطا الأزرار — بعد الشجرة، فترتيب Tab: الشجرة ثم الأزرار.
        # الأربعة الأساسية في سطر لوحدهم عشان «انسخ» ما يتزحش برة الشاشة.
        bar = Gtk.ActionBar()
        self.action_bar = bar
        bar.set_margin_top(6)
        bar.set_margin_bottom(0)
        root.pack_start(bar, False, False, 0)

        self.btn_open = Gtk.Button(label="افتح")
        self.btn_open.set_sensitive(False)
        _a11y(self.btn_open, "افتح")
        self.btn_open.connect("clicked", lambda *a: self.open_action())
        bar.pack_start(self.btn_open)

        self.btn_add_desktop = Gtk.Button(label="أضف إلى سطح المكتب")
        self.btn_add_desktop.set_sensitive(False)
        _a11y(self.btn_add_desktop, "أضف إلى سطح المكتب")
        self.btn_add_desktop.connect("clicked",
                                     lambda *a: self.add_to_desktop_action())
        bar.pack_start(self.btn_add_desktop)

        self.btn_remove = Gtk.Button(label="احذف البرنامج")
        self.btn_remove.set_sensitive(False)
        self.btn_remove.get_style_context().add_class("destructive-action")
        _a11y(self.btn_remove, "احذف البرنامج")
        self.btn_remove.connect("clicked", lambda *a: self.start_removal())
        bar.pack_start(self.btn_remove)

        self.btn_copy = Gtk.Button(label="انسخ")
        self.btn_copy.set_sensitive(False)
        _a11y(self.btn_copy, "انسخ")
        self.btn_copy.connect("clicked", lambda *a: self.copy_remove_command())
        bar.pack_start(self.btn_copy)

        # السطر التاني: الأقل استخدامًا
        bar2 = Gtk.ActionBar()
        self.action_bar2 = bar2
        bar2.set_margin_top(0)
        bar2.set_margin_bottom(6)
        root.pack_start(bar2, False, False, 0)

        self.btn_remove_desktop = Gtk.Button(label="شيل من سطح المكتب")
        self.btn_remove_desktop.set_sensitive(False)
        _a11y(self.btn_remove_desktop, "شيل من سطح المكتب")
        self.btn_remove_desktop.connect(
            "clicked", lambda *a: self.remove_from_desktop_action())
        bar2.pack_start(self.btn_remove_desktop)

        self.btn_details = Gtk.Button(label="تفاصيل")
        self.btn_details.set_sensitive(False)
        _a11y(self.btn_details, "تفاصيل")
        self.btn_details.connect("clicked", lambda *a: self.show_details())
        bar2.pack_start(self.btn_details)

        self.btn_refresh = Gtk.Button(label="تحديث القائمة")
        _a11y(self.btn_refresh, "تحديث")
        self.btn_refresh.connect("clicked", lambda *a: self.refresh())
        bar2.pack_end(self.btn_refresh)

        # شريط البحث السفلي: بعد القايمة والأزرار، فالتركيز بيبدأ على القايمة
        # وTab من القايمة يوصل للبحث بعد الأزرار. Ctrl+F لسه بيوصل له على طول.
        searchbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        searchbox.set_margin_start(12)
        searchbox.set_margin_end(12)
        searchbox.set_margin_top(6)
        searchbox.set_margin_bottom(6)
        self.searchbox = searchbox
        root.pack_start(searchbox, False, False, 0)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("ابحث باسم البرنامج أو بوصفه…")
        self.search.set_hexpand(True)
        _a11y(self.search, "بحث",
              "خانة البحث في شريط سفلي تحت قائمة البرامج — Ctrl+F")
        self.search.connect("changed", lambda *a: self._apply_filter())
        self.search.connect("key-press-event", self._on_search_key)
        searchbox.pack_start(self.search, True, True, 0)

        self.type_combo = Gtk.ComboBoxText()
        for cid, label in (("all", "كل الأنواع"), ("apt", "apt"),
                           ("snap", "snap"), ("flatpak", "flatpak")):
            self.type_combo.append(cid, label)
        self.type_combo.set_active(0)
        _a11y(self.type_combo, "النوع")
        self.type_combo.connect("changed", self._on_type_changed)
        searchbox.pack_start(self.type_combo, False, False, 0)

        self._bar_order = [self.btn_open, self.btn_add_desktop,
                           self.btn_remove, self.btn_copy,
                           self.btn_remove_desktop, self.btn_details,
                           self.btn_refresh]

        # شريط الحالة
        self.status = Gtk.Label(label="")
        self.status.set_xalign(1.0)
        self.status.set_margin_start(14)
        self.status.set_margin_end(14)
        self.status.set_margin_bottom(6)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("hint")
        root.pack_start(self.status, False, False, 0)

        self._setup_accels()
        self._build_context_menu()

    def _setup_accels(self):
        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)

        def add(key, mods, cb):
            accel.connect(key, mods, Gtk.AccelFlags.VISIBLE, cb)

        add(Gdk.KEY_F4, 0, lambda *a: self.btn_all_apps.set_active(
            not self.btn_all_apps.get_active()))
        add(Gdk.KEY_F2, 0, lambda *a: self.btn_hidden.set_active(
            not self.btn_hidden.get_active()))
        add(Gdk.KEY_F3, 0, lambda *a: self.btn_commands.set_active(
            not self.btn_commands.get_active()))
        add(Gdk.KEY_f, Gdk.ModifierType.CONTROL_MASK,
            lambda *a: self._focus_search())
        add(Gdk.KEY_F5, 0, lambda *a: self.refresh())
        add(Gdk.KEY_r, Gdk.ModifierType.CONTROL_MASK, lambda *a: self.refresh())
        add(Gdk.KEY_Delete, 0, lambda *a: self.start_removal())
        add(Gdk.KEY_i, Gdk.ModifierType.CONTROL_MASK, lambda *a: self.show_details())
        add(Gdk.KEY_o, Gdk.ModifierType.CONTROL_MASK, lambda *a: self.open_action())
        add(Gdk.KEY_d, Gdk.ModifierType.CONTROL_MASK,
            lambda *a: self.add_to_desktop_action())
        add(Gdk.KEY_d, Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK,
            lambda *a: self.remove_from_desktop_action())
        add(Gdk.KEY_c, Gdk.ModifierType.CONTROL_MASK,
            lambda *a: self._copy_shortcut())
        add(Gdk.KEY_q, Gdk.ModifierType.CONTROL_MASK, lambda *a: self._quit())

    def _copy_shortcut(self):
        """Ctrl+C على برنامج ينسخ أمره، إلا لو التركيز في خانة كتابة."""
        focused = self.get_focus()
        if isinstance(focused, (Gtk.Entry, Gtk.SearchEntry, Gtk.TextView)):
            return False
        if self.selected_package() is None:
            return False
        self.copy_remove_command()
        return True

    def _quit(self):
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _on_destroy(self, *args):
        if Gtk.main_level() > 0:
            Gtk.main_quit()

    def _on_realize(self, *args):
        self.set_focus(self.tree)
        return False

    def _focus_start(self):
        """أول ما البرنامج يفتح: التركيز على أول قسم والبرامج ظاهرة، مش البحث."""
        self.tree.grab_focus()
        first = self.store.get_iter_first()
        if first is not None:
            self._select_iter(first)
        return False

    def _focus_search(self):
        self.search.grab_focus()
        return True

    # ------------------------------------------------------------- الشجرة
    def _render_cell(self, column, cell, model, it, _data):
        markup = model.get_value(it, COL_MARKUP)
        path = model.get_path(it)
        if self.tree.get_selection().path_is_selected(path):
            markup = markup.replace("foreground='#5e5c64'",
                                    "foreground='#ffffff'")
        cell.set_property("markup", markup)

    def _program_state(self, pkg):
        try:
            if desktop.is_on_desktop(pkg):
                return "على سطح المكتب"
        except Exception:
            pass
        return "مش على سطح المكتب"

    # --------------------------------------------------- القايمة المسطّحة
    def _program_row(self, pkg):
        label = pkg.accessible_name()
        if getattr(pkg, "protected", False):
            label += "، محمي"
        return self.store.append([self._program_markup(pkg), label,
                                  False, "user", pkg])

    def _apply_filter(self):
        """قايمة واحدة مسطّحة: كل البرامج المثبتة من المستخدم."""
        self.store.clear()
        visible = [p for p in self.packages if self._matches(p)]
        for pkg in visible:
            self._program_row(pkg)

        if not self.packages:
            self.count_label.set_text("لا توجد برامج مثبّتة يدويًا")
        elif len(visible) == len(self.packages):
            self.count_label.set_text("%d برنامجًا" % len(self.packages))
        else:
            self.count_label.set_text("%d من %d برنامجًا"
                                      % (len(visible), len(self.packages)))

        self.stack.set_visible_child_name("tree" if visible else "empty")
        if not visible:
            if self.search.get_text().strip():
                self.empty_label.set_text("لا توجد نتائج مطابقة")
                self.empty_hint.set_text("جرّب كلمة بحث أخرى أو أزل التصفية.")
            else:
                self.empty_label.set_text("مفيش برامج مثبتة من المستخدم")
                self.empty_hint.set_text("جرّب: khaled-apps list --debug")
        self._update_section_labels()
        self._update_buttons()

    def _program_markup(self, pkg):
        """سطرين قصيرين: الاسم، وتحته النوع والإصدار والحجم.

        الوصف مش هنا — مكانه «تفاصيل»؛ كده أوركا ما تنطقش فقرة مع كل سطر.
        """
        meta = "\u200e%s %s · %s\u200e" % (
            pkg.kind, pkg.version or "؟",
            arabic.format_size(pkg.size_bytes))
        if self._program_state(pkg) == "على سطح المكتب":
            meta += " · على سطح المكتب"
        name = _esc(pkg.name)
        if getattr(pkg, "hidden", False):
            name += "  <span foreground='#8f5902' size='small'>«مخفي»</span>"
        if getattr(pkg, "protected", False):
            name += "  <span foreground='#c01c28' size='small'>«محمي»</span>"
        return ("\u200f<b>%s</b>\n<span size='small' foreground='#5e5c64'>%s</span>"
                % (name, _esc(meta)))

    def _on_row_expanded(self, tree, it, path):
        self._expanded.add(self.store.get_value(it, COL_KEY))

    def _on_row_collapsed(self, tree, it, path):
        self._expanded.discard(self.store.get_value(it, COL_KEY))

    def _in_section(self, pkg):
        """البرنامج ده من البرامج المثبتة بإيد المستخدم؟"""
        return getattr(pkg, "group", "system") == "user"

    def _matches(self, pkg):
        if not self._in_section(pkg):
            return False
        if not getattr(pkg, "own", True) and not self.show_all_apps:
            return False
        if getattr(pkg, "hidden", False) and not self.show_hidden:
            return False
        if getattr(pkg, "source", "") == "أمر" and not self.show_commands:
            return False
        t = self.type_filter
        if t != "all" and pkg.kind != t:
            return False
        q = self.search.get_text().strip().lower()
        if not q:
            return True
        hay = " ".join([pkg.name or "", pkg.description or "", pkg.desc_en or "",
                        pkg.version or "", pkg.section or "", pkg.kind or "",
                        getattr(pkg, "category", "") or ""]).lower()
        return q in hay

    # ------------------------------------------------------- التحديد والحالة
    def _current_iter(self):
        path, _col = self.tree.get_cursor()
        if not path:
            return None
        try:
            return self.store.get_iter(path)
        except Exception:
            return None

    def selected_package(self):
        it = self._current_iter()
        if it is None:
            return None
        if self.store.get_value(it, COL_IS_SECTION):
            return None
        return self.store.get_value(it, COL_PKG)

    def _current_section_text(self):
        it = self._current_iter()
        if it is None or not self.store.get_value(it, COL_IS_SECTION):
            return ""
        return self.store.get_value(it, COL_NAME)

    def _on_cursor_changed(self, tree):
        self._update_buttons()
        pkg = self.selected_package()
        if pkg is not None:
            return
        # مفيش كلام طويل مع كل حركة؛ العدد جزء من اسم القسم نفسه

    def _update_buttons(self):
        pkg = self.selected_package()
        if pkg is None:
            for b in (self.btn_open, self.btn_add_desktop,
                      self.btn_remove_desktop, self.btn_remove,
                      self.btn_copy, self.btn_details):
                b.set_sensitive(False)
            for b, label in ((self.btn_open, "افتح"),
                             (self.btn_add_desktop, "أضف على سطح المكتب"),
                             (self.btn_remove_desktop, "شيل من سطح المكتب"),
                             (self.btn_remove, "احذف البرنامج"),
                             (self.btn_copy, "انسخ أمر الحذف"),
                             (self.btn_details, "تفاصيل")):
                _a11y_state(b, label, "اختر برنامجًا من القسم أولًا")
            return

        info, why = desktop.entry_info(pkg)
        on_desktop = desktop.is_on_desktop(pkg)

        self.btn_open.set_sensitive(bool(info))
        self.btn_add_desktop.set_sensitive(bool(info))
        self.btn_remove_desktop.set_sensitive(on_desktop)
        protected = bool(getattr(pkg, "protected", False))
        why_protected = getattr(pkg, "protected_reason", "") or \
            "حزمة محمية — الحذف ممنوع"
        can_remove = bool(getattr(pkg, "can_remove", True)) and not protected
        # «احذف» بس هو اللي بيتقفل؛ «انسخ» بيفضل شغال طول ما فيه أمر يتنسخ
        self.btn_remove.set_sensitive(can_remove)
        self.btn_copy.set_sensitive(not protected)
        self.btn_details.set_sensitive(True)

        # أسماء قصيرة: أوركا تنطق الاسم بس، مش شرح طويل مع كل حركة.
        _a11y(self.btn_open, "افتح")
        _a11y(self.btn_add_desktop, "أضف إلى سطح المكتب")
        _a11y(self.btn_remove_desktop, "شيل من سطح المكتب")
        _a11y(self.btn_copy, "انسخ")
        _a11y(self.btn_details, "تفاصيل")
        # سبب القفل في التلميح (لو في سبب)، مش في كلام بيتنطق مع كل حركة
        self.btn_open.set_tooltip_text("" if info else why)
        self.btn_add_desktop.set_tooltip_text("" if info else why)
        # «احذف البرنامج» ظاهر دايمًا. بيتقفل بس لما الحذف مستحيل، والسبب
        # بيتكتب في وصف الزرار نفسه عشان أوركا تقوله، مش يختفي من غير سبب.
        if can_remove:
            _a11y_state(self.btn_remove, "احذف البرنامج")
        else:
            _a11y_state(self.btn_remove, "احذف البرنامج",
                        getattr(pkg, "remove_reason", "") or
                        ("حزمة محمية — الحذف ممنوع: %s" % why_protected))
        if protected:
            self.btn_copy.set_tooltip_text("حزمة محمية — الحذف ممنوع")
        elif not can_remove:
            self.btn_copy.set_tooltip_text(
                "هينسخ مسار الأيقونة والأمر وطريقة إزالة الملف بنفسك")
        else:
            self.btn_copy.set_tooltip_text("")

    # -------------------------------------------------------- التنقل بالكيبورد
    def _select_iter(self, it):
        if it is None:
            return False
        parent = self.store.iter_parent(it)
        if parent is not None:
            try:
                self.tree.expand_row(self.store.get_path(parent), False)
            except Exception:
                pass
        path = self.store.get_path(it)
        self.tree.set_cursor(path, None, False)
        self.tree.scroll_to_cell(path, None, False, 0.0, 0.0)
        return True

    @staticmethod
    def _fold(text):
        """تطبيع للمقارنة: الحروف العربية المتشابهة والحالة اللاتينية."""
        text = (text or "").lower()
        for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"),
                         ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
            text = text.replace(src, dst)
        return text.strip()

    def _typeahead_search(self, ch):
        """حرف جديد: كمّل كلمة لو اتكتب بسرعة، وإلا ابدأ من الأول."""
        now = time.time()
        if now - self._typeahead_at > 1.0:
            self._typeahead = ""
        self._typeahead += ch
        self._typeahead_at = now
        needle = self._fold(self._typeahead)
        if not needle:
            return False
        # نفس الحرف متكرر («تت») = اقفز للي بعده، مش تفضل مكانك
        cycle = len(needle) > 1 and len(set(needle)) == 1
        if cycle:
            needle = needle[0]

        names = []
        it = self.store.get_iter_first()
        while it is not None:
            pkg = self.store.get_value(it, COL_PKG)
            names.append((self._fold(self.store.get_value(it, COL_NAME)),
                          it))
            it = self.store.iter_next(it)
        if not names:
            return False

        start = 0
        current = self._current_iter()
        if current is not None:
            for idx, (_n, row) in enumerate(names):
                if self.store.get_path(row) == self.store.get_path(current):
                    start = idx
                    break
        order = list(range(len(names)))
        if cycle:
            order = order[start + 1:] + order[:start + 1]
        elif current is not None:
            order = order[start:] + order[:start]

        for idx in order:
            name = names[idx][0]
            if name.startswith(needle):
                self._select_path(self.store.get_path(names[idx][1]))
                return True
        return False

    def _select_path(self, path):
        self.tree.set_cursor(path, None, False)
        self.tree.scroll_to_cell(path, None, False, 0.0, 0.0)
        return True

    def _on_tree_key(self, tree, event):
        """قايمة مسطّحة: فوق/تحت سايبينها لـ GTK، وإحنا بنمسك Enter/Tab/Esc."""
        result = self._handle_tree_key(tree, event)
        if getattr(self, "debug_keys", False):
            focus = self.get_focus()
            code = Gdk.keyval_to_unicode(event.keyval)
            sys.stderr.write(
                "[keys] keyval=%s (%s) unicode=%s focus=%s state=%s -> %s\n"
                % (event.keyval,
                   Gdk.keyval_name(event.keyval) or "?",
                   chr(code) if code else "-",
                   type(focus).__name__ if focus is not None else "None",
                   int(event.state), result))
            sys.stderr.flush()
        return result

    def _handle_tree_key(self, tree, event):
        key = event.keyval
        it = self._current_iter()

        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if it is None:
                return False
            # Enter على برنامج = افتحه (التفاصيل على Ctrl+I أو زرار «تفاصيل»)
            self.open_action()
            return True
        if key == Gdk.KEY_Escape:
            if it is None:
                return False
            self.search.grab_focus()
            return True
        if key == Gdk.KEY_Tab:
            return self._focus_first_button()
        if key == Gdk.KEY_ISO_Left_Tab:
            return False
        # ---- تنقّل بالحروف: أي حرف عادي ينقل لأول برنامج بيبدأ بيه ----
        blocked = (Gdk.ModifierType.CONTROL_MASK
                   | Gdk.ModifierType.MOD1_MASK          # Alt
                   | getattr(Gdk.ModifierType, "SUPER_MASK", 0))
        if not (event.state & blocked):
            code = Gdk.keyval_to_unicode(key)
            if code:
                ch = chr(code)          # GTK3 بيرجّع int، مش نص
                if ch.isprintable() and not ch.isspace():
                    if self._typeahead_search(ch):
                        return True

        if key in (Gdk.KEY_Home, Gdk.KEY_KP_Home):
            first = self.store.get_iter_first()
            return self._select_path(self.store.get_path(first)) \
                if first is not None else False
        if key in (Gdk.KEY_End, Gdk.KEY_KP_End):
            last = None
            it2 = self.store.get_iter_first()
            while it2 is not None:
                last = it2
                it2 = self.store.iter_next(it2)
            return self._select_path(self.store.get_path(last)) \
                if last is not None else False
        return False

    def _focus_first_button(self):
        for b in self._bar_order:
            if b.get_sensitive() and b.get_visible():
                b.grab_focus()
                return True
        self.btn_refresh.grab_focus()
        return True

    def _on_search_key(self, widget, event):
        if event.keyval == Gdk.KEY_Escape:
            self.search.set_text("")
            self.tree.grab_focus()
            return True
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self.tree.grab_focus()
            if self._current_iter() is None:
                first = self.store.get_iter_first()
                if first is not None:
                    self._select_iter(first)
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.packages:
            self.tree.grab_focus()
            return True
        return False

    def _on_key_press(self, widget, event):
        if event.keyval == Gdk.KEY_F5:
            self.refresh()
            return True
        if event.keyval == Gdk.KEY_Menu or (
                event.keyval == Gdk.KEY_F10
                and event.state & Gdk.ModifierType.SHIFT_MASK):
            self._popup_menu_keyboard()
            return True
        return False

    def _on_row_activated(self, tree, path, column):
        self.show_details()

    def _on_focus_in(self, *args):
        if self._busy_dialog is not None or not self.packages or self._loading:
            return False
        if time.time() - self._last_load > 45:
            self.refresh()
        return False

    # --------------------------------------------------- قائمة الزر الأيمن
    def _build_context_menu(self):
        menu = Gtk.Menu()
        self.mi_open = Gtk.MenuItem(label="افتح")
        _a11y(self.mi_open, "افتح")
        self.mi_open.connect("activate", lambda *a: self.open_action())
        menu.append(self.mi_open)

        self.mi_add = Gtk.MenuItem(label="أضف على سطح المكتب")
        _a11y(self.mi_add, "أضف على سطح المكتب")
        self.mi_add.connect("activate", lambda *a: self.add_to_desktop_action())
        menu.append(self.mi_add)

        self.mi_remove_desktop = Gtk.MenuItem(label="شيل من سطح المكتب")
        _a11y(self.mi_remove_desktop, "شيل من سطح المكتب")
        self.mi_remove_desktop.connect(
            "activate", lambda *a: self.remove_from_desktop_action())
        menu.append(self.mi_remove_desktop)

        mi_copy = Gtk.MenuItem(label="انسخ أمر الحذف")
        _a11y(mi_copy, "انسخ أمر الحذف")
        mi_copy.connect("activate", lambda *a: self.copy_remove_command())
        menu.append(mi_copy)

        menu.append(Gtk.SeparatorMenuItem())

        mi_details = Gtk.MenuItem(label="تفاصيل")
        _a11y(mi_details, "تفاصيل")
        mi_details.connect("activate", lambda *a: self.show_details())
        menu.append(mi_details)

        mi_remove = Gtk.MenuItem(label="احذف البرنامج")
        _a11y(mi_remove, "احذف البرنامج")
        mi_remove.connect("activate", lambda *a: self.start_removal())
        menu.append(mi_remove)

        menu.show_all()
        self.context_menu = menu

    def _sync_menu(self):
        self.mi_open.set_sensitive(self.btn_open.get_sensitive())
        self.mi_add.set_sensitive(self.btn_add_desktop.get_sensitive())
        self.mi_remove_desktop.set_sensitive(
            self.btn_remove_desktop.get_sensitive())

    def _on_button_press(self, widget, event):
        if event.button != 3:
            return False
        path, _col, _cx, _cy = self.tree.get_path_at_pos(int(event.x), int(event.y))
        if path is None:
            return False
        self.tree.set_cursor(path, None, False)
        if self.store.get_value(self.store.get_iter(path), COL_IS_SECTION):
            return False
        self._sync_menu()
        self.context_menu.popup_at_pointer(event)
        return True

    def _popup_menu_keyboard(self):
        if self._current_iter() is None or self.selected_package() is None:
            return
        self._sync_menu()
        self.context_menu.popup_at_widget(
            self.tree, Gdk.Gravity.SOUTH, Gdk.Gravity.NORTH, None)

    # ----------------------------------------------------------- التفاصيل
    def show_details(self):
        pkg = self.selected_package()
        if pkg is None:
            return
        if pkg.size_bytes is None:
            # الحجم مؤجل: بيتقاس هنا مرة واحدة، وبعدها بيتحفظ في الكاش.
            self._busy("بحسب حجم البرنامج… (مرة واحدة بس، وبعدها بيتحفظ)")
            threading.Thread(target=self._size_then_details, args=(pkg,),
                             daemon=True).start()
            return
        self._open_details(pkg)

    def _size_then_details(self, pkg):
        try:
            apps.compute_size(pkg)
        except Exception:
            pass
        GLib.idle_add(self._details_after_size, pkg)

    def _details_after_size(self, pkg):
        self._close_busy()
        self._refresh_row(pkg)
        self._open_details(pkg)
        return False

    def _refresh_row(self, pkg):
        """بيحدّث سطر البرنامج في القايمة بعد ما حجزه يتقاس."""
        def walk(parent):
            it = (self.store.iter_children(parent) if parent is not None
                  else self.store.get_iter_first())
            while it is not None:
                if self.store.get_value(it, COL_PKG) is pkg:
                    self.store.set_value(it, COL_MARKUP,
                                         self._program_markup(pkg))
                    return True
                if walk(it):
                    return True
                it = self.store.iter_next(it)
            return False
        try:
            walk(None)
        except Exception:
            pass

    def _open_details(self, pkg):
        dlg = Gtk.Dialog(title="تفاصيل البرنامج", transient_for=self, modal=True)
        dlg.set_default_size(560, 430)
        _a11y(dlg, "تفاصيل %s" % pkg.name)
        dlg.add_button("إغلاق", Gtk.ResponseType.CLOSE)
        dlg.set_default_response(Gtk.ResponseType.CLOSE)

        area = dlg.get_content_area()
        area.set_margin_start(18)
        area.set_margin_end(18)
        area.set_margin_top(12)
        area.set_margin_bottom(12)
        area.set_spacing(8)

        title = Gtk.Label(label=pkg.name)
        title.set_direction(Gtk.TextDirection.LTR)
        title.set_xalign(0.0)
        title.set_halign(Gtk.Align.START)
        title.get_style_context().add_class("big-title")
        area.pack_start(title, False, False, 0)

        grid = Gtk.Grid(column_spacing=14, row_spacing=6)
        rows = [
            ("النوع", pkg.kind),
            ("القسم", getattr(pkg, "group_label", "")),
            ("التصنيف", getattr(pkg, "category", "") or "—"),
            ("الإصدار", pkg.version or "غير معروف"),
            ("الحجم", arabic.format_size(pkg.size_bytes)),
            ("على سطح المكتب", "نعم" if desktop.is_on_desktop(pkg) else "لا"),
        ]
        for i, (k, v) in enumerate(rows):
            kl = Gtk.Label(label=k)
            kl.set_xalign(1.0)
            kl.set_halign(Gtk.Align.START)
            kl.get_style_context().add_class("dim")
            vl = Gtk.Label(label=str(v))
            vl.set_direction(Gtk.TextDirection.LTR)
            vl.set_xalign(0.0)
            vl.set_halign(Gtk.Align.START)
            vl.set_selectable(True)
            grid.attach(kl, 0, i, 1, 1)
            grid.attach(vl, 1, i, 1, 1)
        area.pack_start(grid, False, False, 0)

        lang = "عربي" if pkg.desc_ar else "إنجليزي"
        if pkg.desc_ar and pkg.desc_source:
            lang += " (%s)" % pkg.desc_source
        dl = Gtk.Label(label="الوصف — %s" % lang)
        dl.set_xalign(1.0)
        dl.set_halign(Gtk.Align.START)
        dl.get_style_context().add_class("section-title")
        area.pack_start(dl, False, False, 4)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_shadow_type(Gtk.ShadowType.IN)
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.set_left_margin(10)
        tv.set_right_margin(10)
        tv.set_top_margin(8)
        tv.set_bottom_margin(8)
        tv.get_buffer().set_text(pkg.description or "لا يوجد وصف")
        _a11y(tv, "وصف %s" % pkg.name)
        scroller.add(tv)
        area.pack_start(scroller, True, True, 0)

        dlg.show_all()
        dlg.run()
        dlg.destroy()

    # ------------------------------------------------------------ الحذف
    def _busy(self, text):
        dlg = Gtk.Dialog(title="لحظة…", transient_for=self, modal=True)
        dlg.set_default_size(430, 120)
        _a11y(dlg, "جارٍ العمل")
        box = dlg.get_content_area()
        box.set_spacing(12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        spinner = Gtk.Spinner()
        spinner.start()
        box.pack_start(spinner, False, False, 0)
        lbl = Gtk.Label(label=text)
        lbl.set_line_wrap(True)
        box.pack_start(lbl, False, False, 0)
        dlg.show_all()
        self._busy_dialog = dlg

    def _close_busy(self):
        if self._busy_dialog is not None:
            self._busy_dialog.destroy()
            self._busy_dialog = None

    def start_removal(self):
        pkg = self.selected_package()
        if pkg is None:
            return
        # Delete جوه خانة كتابة بيمسح حرف، مش بيحذف برنامج
        focused = self.get_focus()
        if isinstance(focused, (Gtk.Entry, Gtk.SearchEntry, Gtk.TextView)):
            return
        self._busy("جارٍ فحص ما ستزيله العملية… (محاكاة كاملة قبل أي تنفيذ)")

        def work():
            try:
                plan = self._build_plan(pkg)
                GLib.idle_add(self._after_plan, pkg, plan, None)
            except Exception as exc:
                GLib.idle_add(self._after_plan, pkg, None, str(exc))
        threading.Thread(target=work, daemon=True).start()

    def _build_plan(self, pkg):
        meta_fn = data.dpkg_meta
        base = data.base_set()
        target = getattr(pkg, "remove_target", "") or pkg.name
        if not getattr(pkg, "can_remove", True):
            plan = safety.Plan(pkg.name, pkg.kind or "apt")
            plan.allowed = False
            why_protected = getattr(pkg, "protected_reason", "") or ""
            plan.reason_ar = (
                getattr(pkg, "remove_reason", "")
                or ("حزمة محمية — الحذف ممنوع: %s" % why_protected
                    if getattr(pkg, "protected", False) and why_protected
                    else "")
                or "الحذف مش متاح للبرنامج ده.")
            return plan
        kind = pkg.kind or "apt"
        if kind == "snap":
            plan = safety.build_snap_plan(target, meta_fn, base)
        elif kind == "flatpak":
            plan = safety.build_flatpak_plan(target, meta_fn, base)
        elif getattr(pkg, "package", ""):
            # برنامج تابع لحزمة deb (حتى لو ملف الأيقونة مش في مسار apt)
            plan = safety.build_apt_plan(target, meta_fn, base,
                                         size_fn=data.size_of)
        else:
            # تطبيق يدوي مالوش حزمة: الحذف = شيل ملف الأيقونة من قائمة التطبيقات
            plan = safety.build_entry_plan(getattr(pkg, "entry_path", ""),
                                           pkg.name)
        warn = safety.section_warning(getattr(pkg, "group", "system"))
        if warn and plan.allowed:
            plan.warnings.insert(0, warn)
        return plan

    def _after_plan(self, pkg, plan, error):
        self._close_busy()
        if error:
            self._message("تعذّر الفحص", "حدث خطأ أثناء فحص الإزالة:\n%s" % error,
                          Gtk.MessageType.ERROR)
            return False
        if not plan.allowed:
            self._refused_dialog(pkg, plan.reason_ar)
            return False
        if self._confirm_dialog(pkg, plan):
            self._execute(plan)
        else:
            self.status.set_text("أُلغيت الإزالة — لم يُحذف أي شيء.")
        return False

    def _refused_dialog(self, pkg, reason):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=Gtk.MessageType.WARNING,
                                buttons=Gtk.ButtonsType.NONE)
        dlg.add_button("حسنًا", Gtk.ResponseType.CLOSE)
        dlg.set_title("مرفوض")
        dlg.set_markup("<b>مرفوض: لا يمكن إزالة «%s»</b>" %
                       GLib.markup_escape_text(pkg.name))
        dlg.format_secondary_text(reason + "\n\nلم يُحذف أي شيء.")
        _rtl_message(dlg)
        _a11y(dlg, "مرفوض")
        dlg.run()
        dlg.destroy()

    def _confirm_dialog(self, pkg, plan):
        dlg = build_confirm_dialog(self, pkg, plan, modal=True)
        dlg.show_all()
        resp = dlg.run()
        dlg.destroy()
        return resp == Gtk.ResponseType.OK

    def _execute(self, plan):
        self._busy("جارٍ تنفيذ الإزالة…")
        pkg_name = plan.name

        def work():
            ok, fresh, msg = True, plan, ""
            if plan.kind == "apt":
                ok, fresh, msg = safety.recheck_apt_plan(plan, data.dpkg_meta,
                                                         data.base_set())
            if not ok:
                GLib.idle_add(self._after_exec,
                              {"status": "failed", "message_ar": msg, "output": ""})
                return
            res = exec_util.execute_plan(fresh)
            if res.get("status") == "terminal":
                launched, lmsg = exec_util.launch_in_terminal(
                    res.get("fallback_argv") or safety.removal_command(fresh),
                    "إزالة %s" % pkg_name)
                res = {"status": "terminal", "message_ar": lmsg, "output": "",
                       "launched": launched}
            GLib.idle_add(self._after_exec, res)
        threading.Thread(target=work, daemon=True).start()

    def _after_exec(self, res):
        self._close_busy()
        status = res.get("status")
        if status == "ok":
            self.status.set_text("تمت إزالة البرنامج. أحدّث القائمة…")
            self._message("اتحذف", res.get("message_ar", ""),
                          Gtk.MessageType.INFO, extra=res.get("output", ""))
            self.refresh()
        elif status == "terminal":
            self._message("أكمل في الطرفية", res.get("message_ar", ""),
                          Gtk.MessageType.INFO,
                          extra="بعد الانتهاء اضغط «تحديث القائمة» (F5).")
        else:
            self._message("ما اتحذفش", res.get("message_ar", "فشلت العملية."),
                          Gtk.MessageType.ERROR, extra=res.get("output", ""))
        return False

    # ------------------------------------------------------ نسخ أمر الحذف
    def copy_remove_command(self, silent_dialog=False):
        """ينسخ نفس الأمر الذي سيُنفَّذ، لكن بصيغة sudo للطرفية."""
        pkg = self.selected_package()
        if pkg is None:
            return ""
        if getattr(pkg, "protected", False):
            if not silent_dialog:
                self._message("حزمة محمية",
                              "حزمة محمية — الحذف ممنوع\n%s"
                              % (pkg.protected_reason or ""),
                              Gtk.MessageType.INFO)
            return ""
        if not bool(getattr(pkg, "can_remove", True)):
            text = self._copy_text_for_manual(pkg)
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(text, -1)
            clipboard.store()
            self.status.set_text("اتنسخ الأمر: " + text.splitlines()[-1])
            if not silent_dialog:
                self._message("اتنسخ الأمر",
                              "التطبيق ده مش تابع لحزمة، فالحذف مقفول. "
                              "نسختلك مسار الأيقونة والأمر وطريقة إزالة الملف "
                              "بنفسك:", Gtk.MessageType.INFO, extra=text)
            return text

        plan = self._build_plan(pkg)
        if not plan.allowed:
            self._message("مفيش أمر للنسخ", plan.reason_ar or "البرنامج مرفوض.",
                          Gtk.MessageType.INFO)
            return ""
        text = safety.terminal_command(plan)
        if getattr(pkg, "group", "system") == "system":
            why = safety.protected_reason(
                pkg.name, data.dpkg_meta([pkg.name]).get(pkg.name, {}),
                data.base_set())
            if why:
                text = ("# تحذير: «%s» حزمة محمية (%s). راجع الأمر قبل تنفيذه.\n"
                        % (pkg.name, why)) + text
            else:
                text = ("# تحذير: «%s» من برامج النظام (تبعية أو مكون نظام) — "
                        "راجع الأمر قبل تنفيذه.\n" % pkg.name) + text

        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.status.set_text("اتنسخ الأمر: " + text.splitlines()[-1])
        if not silent_dialog:
            self._message("اتنسخ الأمر", "الأمر اتنسخ للحافظة. الصقه في طرفية "
                          "لو حبيت تنفّذه بنفسك:", Gtk.MessageType.INFO,
                          extra=text)
        return text

    def _copy_text_for_manual(self, pkg):
        """أمر مفيد لتطبيق مش تابع لحزمة: المسارات + إزالة الملف بنفسك."""
        entry = getattr(pkg, "entry_path", "") or ""
        exec_line = getattr(pkg, "exec", "") or ""
        name = getattr(pkg, "name", "") or ""
        lines = ["# «%s» مش تابع لحزمة (سكربت أو ملف محلي) — ده مش أمر حذف حزمة."
                 % name]
        if entry:
            lines.append("# ملف الأيقونة: %s" % entry)
        if exec_line:
            lines.append("# الأمر اللي بيشغّله: %s" % exec_line)
        if entry:
            needs_sudo = not os.access(os.path.dirname(entry), os.W_OK)
            lines.append("# لو عايز تشيله من قائمة التطبيقات بنفسك:")
            lines.append("%srm -f %s" % ("sudo " if needs_sudo else "",
                                         _shell_quote(entry)))
        else:
            lines.append("# مفيش ملف أيقونة معروف لهذا التطبيق.")
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------ سطح المكتب والفتح
    def open_action(self):
        pkg = self.selected_package()
        if pkg is None:
            return
        info, why = desktop.entry_info(pkg)
        if not info:
            self._message("مفيش ملف تشغيل للبرنامج ده", why, Gtk.MessageType.INFO)
            return

        def work():
            try:
                res = desktop.open_package(pkg)
            except Exception as exc:
                res = {"ok": False, "message_ar": str(exc)}
            GLib.idle_add(self._after_open, pkg, res)
        threading.Thread(target=work, daemon=True).start()

    def _after_open(self, pkg, res):
        if res.get("ok"):
            self.status.set_text(res.get("message_ar", ""))
        else:
            self._message("مش قادر أفتح البرنامج",
                          res.get("message_ar", "تعذّر التشغيل."),
                          Gtk.MessageType.ERROR)
        return False

    def add_to_desktop_action(self):
        pkg = self.selected_package()
        if pkg is None:
            return
        info, why = desktop.entry_info(pkg)
        if not info:
            self._message("مفيش أيقونة للبرنامج ده", why, Gtk.MessageType.INFO)
            return
        self._busy("جارٍ إضافة الأيقونة إلى سطح المكتب…")

        def work():
            try:
                res = desktop.add_to_desktop(pkg)
            except Exception as exc:
                res = {"ok": False, "message_ar": str(exc), "warnings": []}
            GLib.idle_add(self._after_desktop_add, pkg, res)
        threading.Thread(target=work, daemon=True).start()

    def _after_desktop_add(self, pkg, res):
        self._close_busy()
        if res.get("ok"):
            extra = "\n".join(res.get("warnings") or [])
            self._message("الأيقونة على سطح المكتب",
                          res.get("message_ar", ""), Gtk.MessageType.INFO,
                          extra=extra)
            self.status.set_text((res.get("message_ar") or "").split("\n")[0])
        else:
            self._message("لم أضف الأيقونة",
                          res.get("message_ar", "تعذّرت الإضافة."),
                          Gtk.MessageType.ERROR)
        self._refresh_current_row()
        self._update_buttons()
        return False

    def remove_from_desktop_action(self):
        pkg = self.selected_package()
        if pkg is None:
            return
        if not desktop.is_on_desktop(pkg):
            self.status.set_text("«%s» مش موجود على سطح المكتب." % pkg.name)
            return
        self._busy("جارٍ حذف الأيقونة من سطح المكتب…")

        def work():
            try:
                res = desktop.remove_from_desktop(pkg)
            except Exception as exc:
                res = {"ok": False, "message_ar": str(exc), "warnings": []}
            GLib.idle_add(self._after_desktop_remove, pkg, res)
        threading.Thread(target=work, daemon=True).start()

    def _after_desktop_remove(self, pkg, res):
        self._close_busy()
        if res.get("ok"):
            extra = "\n".join(res.get("warnings") or [])
            self._message("تم الحذف من سطح المكتب",
                          res.get("message_ar", ""), Gtk.MessageType.INFO,
                          extra=extra)
            self.status.set_text((res.get("message_ar") or "").split("\n")[0])
        else:
            self._message("لم أحذف شيئًا",
                          res.get("message_ar", "تعذّر الحذف."),
                          Gtk.MessageType.INFO)
        self._refresh_current_row()
        self._update_buttons()
        return False

    def _refresh_current_row(self):
        """يحدّث صف البرنامج الحالي بعد تغيّر حالته على سطح المكتب."""
        it = self._current_iter()
        if it is None:
            return
        pkg = self.store.get_value(it, COL_PKG)
        if pkg is None:
            return
        self.store.set_value(it, COL_MARKUP, self._program_markup(pkg))

    def _message(self, title, text, mtype, extra=""):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True,
                                message_type=mtype, buttons=Gtk.ButtonsType.NONE)
        dlg.add_button("حسنًا", Gtk.ResponseType.CLOSE)
        dlg.set_title(title)
        dlg.set_markup("<b>%s</b>" % GLib.markup_escape_text(title))
        body = text
        if extra:
            body += "\n\n" + extra
        dlg.format_secondary_text(body[:4000])
        _rtl_message(dlg)
        _a11y(dlg, title)
        dlg.run()
        dlg.destroy()

    # ------------------------------------------------------------- البيانات
    def _load_data_async(self):
        self._loading = True
        self._load_started = time.time()
        self.status.set_text("جارٍ قراءة البرامج من الجهاز…")

        def work():
            try:
                pkgs = apps.scan(force=True)
                errs = []
                GLib.idle_add(self._populate, pkgs, errs, None)
            except Exception as exc:
                GLib.idle_add(self._populate, [], [], str(exc))
        threading.Thread(target=work, daemon=True).start()
        return False

    def _populate(self, pkgs, errs, error):
        self._loading = False
        # كل تطبيق له ملف .desktop
        self.packages = list(pkgs)
        self.package_by_name = dict(((p.name, p.kind), p) for p in pkgs)

        if error:
            self.count_label.set_text("تعذّرت قراءة البرامج")
            self.empty_label.set_text("تعذّرت قراءة قائمة البرامج")
            self.empty_hint.set_text(error)
            self.stack.set_visible_child_name("empty")
            self.status.set_text(error)
            return False

        self._update_section_labels()
        self._apply_filter()

        if self._select_name:
            self._select_program(self._select_name)

        self._last_load = time.time()
        self._record_timing()
        msg = "تمت قراءة %d تطبيقًا من قائمة التطبيقات." % len(self.packages)
        if errs:
            msg += "  ملاحظة: " + "؛ ".join(errs)
        self.status.set_text(msg)

        GLib.idle_add(self._focus_start)

        if self._screenshot:
            GLib.timeout_add(self._screenshot_delay, self._take_screenshot)
        return False

    def _record_timing(self):
        """بيكتب ملف زمن الفتح (~/.local/share/khaled-apps/startup-timing.txt)."""
        if getattr(self, "_timing_written", False):
            return
        self._timing_written = True
        extra = {}
        if getattr(self, "_load_started", None):
            extra["populate"] = time.time() - self._load_started
        if apps._STARTUP_EXTRA.get("gtk") is not None:
            extra["gtk"] = apps._STARTUP_EXTRA["gtk"]
        try:
            apps.write_startup_timing(extra)
        except Exception:
            pass

    def _select_program(self, name):
        def walk(parent):
            it = (self.store.iter_children(parent) if parent is not None
                  else self.store.get_iter_first())
            while it is not None:
                pkg = self.store.get_value(it, COL_PKG)
                if pkg is not None and pkg.name == name:
                    return it
                found = walk(it)
                if found is not None:
                    return found
                it = self.store.iter_next(it)
            return None

        target = walk(None)
        if target is None:
            return False
        self._select_iter(target)
        return True

    def refresh(self):
        self.status.set_text("جارٍ تحديث القائمة…")
        desktop.clear_cache()
        self._load_data_async()

    def _on_all_apps_toggled(self, button):
        self.show_all_apps = button.get_active()
        self._apply_filter()

    def _on_hidden_toggled(self, button):
        self.show_hidden = button.get_active()
        self._apply_filter()

    def _on_commands_toggled(self, button):
        want = button.get_active()
        if want and not self._commands_loaded:
            self._load_commands_async()
            return
        self.show_commands = want
        self._apply_filter()

    def _load_commands_async(self):
        self.status.set_text("جارٍ قراءة أوامر الطرفية…")

        def work():
            try:
                extra = apps.scan_commands()
            except Exception:
                extra = []
            GLib.idle_add(self._after_commands, extra)
        threading.Thread(target=work, daemon=True).start()

    def _after_commands(self, extra):
        known = set(getattr(p, "id", "") for p in self.packages)
        for app in extra:
            if app.id not in known:
                self.packages.append(app)
        self._commands_loaded = True
        self.show_commands = True
        self._apply_filter()
        self.status.set_text("تمت إضافة %d أمر من أوامر الطرفية." % len(extra))
        return False

    def _on_type_changed(self, combo):
        self.type_filter = combo.get_active_id() or "all"
        self._apply_filter()

    def _on_section_toggled(self, button, key):
        if not button.get_active():
            return
        self.show_section(key)
        first = self.store.get_iter_first()
        if first is not None:
            self._select_iter(first)

    def _update_section_labels(self):
        n = len([p for p in self.packages if self._in_section(p)])
        self.section_title.set_text("البرامج المثبتة من المستخدم — %d برنامج" % n)
        _a11y(self.section_title, "البرامج المثبتة من المستخدم، %d برنامج" % n)

    def show_section(self, _key="user"):
        """القسم الوحيد دلوقتي؛ موجودة عشان الاختبارات والاختصارات القديمة."""
        self.section_filter = "user"
        self._apply_filter()
        return True

    # -------------------------------------------------------- لقطة الشاشة
    def _take_screenshot(self):
        if not self._screenshot:
            return False
        win = self.get_window()
        if win is None:
            return False
        pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
        if pb is not None:
            pb.savev(self._screenshot, "png", [], [])
            sys.stderr.write("screenshot saved: %s (%dx%d)\n"
                             % (self._screenshot, win.get_width(), win.get_height()))
        Gtk.main_quit()
        return False


def build_confirm_dialog(parent, pkg, plan, modal=True):
    """نافذة التأكيد الوحيدة: البرنامج، الحزم التي ستُزال، المساحة، ثم تأكيد."""
    dlg = Gtk.Dialog(title="تأكيد الإزالة", transient_for=parent, modal=modal)
    dlg.set_default_size(640, 520)
    _a11y(dlg, "تأكيد إزالة %s" % pkg.name,
          "راجع ما ستزيله العملية ثم أكّد أو ألغِ")
    ok = dlg.add_button("نعم، احذف", Gtk.ResponseType.OK)
    ok.get_style_context().add_class("destructive-action")
    no = dlg.add_button("لا، إلغاء", Gtk.ResponseType.CANCEL)
    dlg.set_default_response(Gtk.ResponseType.CANCEL)
    no.grab_default()

    area = dlg.get_content_area()
    area.set_margin_start(20)
    area.set_margin_end(20)
    area.set_margin_top(14)
    area.set_margin_bottom(14)
    area.set_spacing(8)

    head = Gtk.Label()
    head.set_markup("<b>تحذف برنامج «%s»؟</b>" % GLib.markup_escape_text(pkg.name))
    head.set_xalign(1.0)
    head.set_halign(Gtk.Align.START)
    head.set_direction(Gtk.TextDirection.RTL)
    head.get_style_context().add_class("big-title")
    area.pack_start(head, False, False, 0)

    info = Gtk.Label()
    info.set_markup("النوع: %s   ·   الإصدار: %s   ·   الحجم: %s" % (
        GLib.markup_escape_text(pkg.kind),
        GLib.markup_escape_text(pkg.version or "غير معروف"),
        arabic.format_size(pkg.size_bytes)))
    info.set_xalign(1.0)
    info.set_halign(Gtk.Align.START)
    info.get_style_context().add_class("dim")
    area.pack_start(info, False, False, 0)

    others = [p for p in plan.packages if p != pkg.name]
    title = Gtk.Label()
    if plan.kind == "entry":
        title.set_markup(
            "<b>هيتشال ملف الأيقونة اللي بيشغّله (ملف واحد):</b>")
    elif others:
        title.set_markup(
            "<b>هيتشال معاه %d حزمة كمان (إجمالي %d حزمة):</b>"
            % (len(others), len(plan.packages)))
    else:
        title.set_markup("<b>مش هيتشال معاه أي حزمة تانية (حزمة واحدة).</b>")
    title.set_xalign(1.0)
    title.set_halign(Gtk.Align.START)
    title.get_style_context().add_class("section-title")
    area.pack_start(title, False, False, 6)

    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroller.set_shadow_type(Gtk.ShadowType.IN)
    scroller.set_min_content_height(
        min(260, max(64, 26 * max(1, len(plan.packages or [1])) + 12)))
    scroller.set_vexpand(len(plan.packages) > 8)
    tv = Gtk.TextView()
    tv.set_editable(False)
    tv.set_cursor_visible(False)
    tv.set_direction(Gtk.TextDirection.LTR)
    tv.set_left_margin(10)
    tv.set_right_margin(10)
    tv.set_top_margin(8)
    tv.set_bottom_margin(8)
    lines = []
    if plan.kind == "entry":
        lines.append(getattr(plan, "path", "") or "")
    for n in plan.packages:
        lines.append("%s%s" % (n, "   ← المطلوب" if n == pkg.name else ""))
    tv.get_buffer().set_text("\n".join(lines))
    if plan.kind == "entry":
        _a11y(tv, "الملف الذي سيُزال",
              "ملف الأيقونة: %s" % (getattr(plan, "path", "") or ""))
    else:
        _a11y(tv, "الحزم التي ستُزال",
              "قائمة الحزم: %s" % "، ".join(plan.packages[:40]))
    scroller.add(tv)
    area.pack_start(scroller, True, True, 0)

    freed = Gtk.Label()
    freed.set_markup("المساحة التي ستُتحرر: <b>%s</b>"
                     % arabic.format_size(plan.freed_bytes))
    freed.set_xalign(1.0)
    freed.set_halign(Gtk.Align.START)
    area.pack_start(freed, False, False, 6)

    for w in plan.warnings:
        l = Gtk.Label()
        l.set_markup("<span foreground='#c01c28'><b>⚠ %s</b></span>"
                     % GLib.markup_escape_text(w))
        l.set_xalign(1.0)
        l.set_halign(Gtk.Align.START)
        l.set_line_wrap(True)
        l.set_max_width_chars(70)
        area.pack_start(l, False, False, 0)

    for n in plan.notes:
        l = Gtk.Label(label="ℹ " + n)
        l.set_xalign(1.0)
        l.set_halign(Gtk.Align.START)
        l.set_line_wrap(True)
        l.set_max_width_chars(72)
        l.get_style_context().add_class("hint")
        area.pack_start(l, False, False, 0)

    warn = Gtk.Label()
    warn.set_markup("<span foreground='#c01c28'>لا يمكن التراجع عن هذه العملية.</span>")
    warn.set_xalign(1.0)
    warn.set_halign(Gtk.Align.START)
    area.pack_start(warn, False, False, 6)
    return dlg


def _open_confirm_for_test(pkg_name, marker=""):
    pkg = data.get_package(pkg_name)
    if pkg is None:
        sys.stderr.write("لا يوجد برنامج بهذا الاسم: %s\n" % pkg_name)
        return 2
    win = ManagerWindow()
    if getattr(args, "debug_keys", False):
        win.debug_keys = True
    win.show_all()

    def build():
        plan = win._build_plan(pkg)
        if not plan.allowed:
            sys.stderr.write("خطة مرفوضة: %s\n" % plan.reason_ar)
            Gtk.main_quit()
            return False
        dlg = build_confirm_dialog(win, pkg, plan, modal=False)
        dlg.show_all()
        if marker:
            try:
                with open(marker, "w") as f:
                    f.write("ready %s\n" % pkg.name)
            except OSError:
                pass
        return False

    GLib.timeout_add(700, build)
    Gtk.main()
    return 0


def _open_add_for_test(pkg_name):
    pkg = data.get_package(pkg_name)
    if pkg is None:
        sys.stderr.write("لا يوجد برنامج بهذا الاسم: %s\n" % pkg_name)
        return 2
    win = ManagerWindow(select_name=pkg_name)
    win.show_all()

    def go():
        win.add_to_desktop_action()
        return False

    GLib.timeout_add(1800, go)
    Gtk.main()
    return 0


def _open_refusal_for_test(name, marker=""):
    win = ManagerWindow()
    win.show_all()
    why = safety.protected_reason(name, {}, data.base_set()) or "حزمة محمية"
    fake = data.Pkg(name=name, kind="apt", version="", size_bytes=None,
                    desc_en="", desc_ar=None, desc_source="", synopsis="",
                    section="", priority="", essential="", arch="",
                    installed=True, group="system", category="حزم النظام")

    def show():
        if marker:
            try:
                with open(marker, "w") as f:
                    f.write("ready\n")
            except OSError:
                pass
        win._refused_dialog(fake, why)
        Gtk.main_quit()
        return False

    GLib.timeout_add(700, show)
    Gtk.main()
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="khaled-apps gui", add_help=True)
    parser.add_argument("--screenshot", default="")
    parser.add_argument("--screenshot-delay", type=int, default=1400)
    parser.add_argument("--screenshot-confirm", default="", help=argparse.SUPPRESS)
    parser.add_argument("--search", default="")
    parser.add_argument("--select", default="", help=argparse.SUPPRESS)
    parser.add_argument("--marker", default="", help=argparse.SUPPRESS)
    parser.add_argument("--demo-refuse", default="", help=argparse.SUPPRESS)
    parser.add_argument("--demo-add", default="", help=argparse.SUPPRESS)
    parser.add_argument("--debug-keys", action="store_true",
                        help="اطبع كل ضغطة مفتاح واصلة للقايمة والقيمة الراجعة")
    args, _unknown = parser.parse_known_args(argv)

    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
            or os.environ.get("BROADWAY_DISPLAY")):
        sys.stderr.write("لا توجد جلسة رسومية (DISPLAY غير مضبوط). "
                         "استخدم: khaled-apps list\n")
        return 1

    gtk_started = time.time()
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
    _load_css()
    exec_util.cleanup_temp_scripts()

    if args.demo_add:
        return _open_add_for_test(args.demo_add)
    if args.demo_refuse:
        return _open_refusal_for_test(args.demo_refuse, args.marker)
    if args.screenshot_confirm:
        return _open_confirm_for_test(args.screenshot_confirm, args.marker)

    win = ManagerWindow(initial_search=args.search,
                        screenshot=args.screenshot,
                        screenshot_delay=args.screenshot_delay,
                        select_name=args.select)
    apps._STARTUP_EXTRA["gtk"] = time.time() - gtk_started
    win.show_all()
    apps._STARTUP_EXTRA["gtk"] = time.time() - gtk_started
    if getattr(win, "_timing_written", False):
        apps.write_startup_timing({"gtk": apps._STARTUP_EXTRA["gtk"]})
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
