# -*- coding: utf-8 -*-
"""اختبارات الواجهة العامة: البناء، البحث، التصفية، الأسماء الموصوفة، اللقطات.

    xvfb-run -a python3 -m unittest tests.test_gui
"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from khaled_apps import data, gui  # noqa: E402


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def acc_name(widget):
    try:
        acc = widget.get_accessible()
        return acc.get_name() if acc is not None else ""
    except Exception:
        return ""


def programs(win):
    """كل صفوف البرامج في الشجرة على أي مستوى (الأقسام متداخلة)."""
    out = []

    def walk(parent):
        it = (win.store.iter_children(parent) if parent is not None
              else win.store.get_iter_first())
        while it is not None:
            if not win.store.get_value(it, gui.COL_IS_SECTION):
                out.append(win.store.get_value(it, gui.COL_PKG))
            walk(it)
            it = win.store.iter_next(it)

    walk(None)
    return out


def section_titles(win):
    """عناوين الأقسام الظاهرة، بالترتيب، مرة لكل قسم."""
    out = []

    def walk(parent):
        it = (win.store.iter_children(parent) if parent is not None
              else win.store.get_iter_first())
        while it is not None:
            if win.store.get_value(it, gui.COL_IS_SECTION):
                out.append(win.store.get_value(it, gui.COL_NAME))
            walk(it)
            it = win.store.iter_next(it)

    walk(None)
    return out


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        cls.win = gui.ManagerWindow()
        cls.win.show_all()
        deadline = time.time() + 40
        while not cls.win.packages and time.time() < deadline:
            pump(0.05)
        pump(0.3)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()
        pump(0.1)

    def test_data_loaded(self):
        self.assertGreater(len(self.win.packages), 0)

    def test_rtl_direction(self):
        self.assertEqual(self.win.get_direction(), Gtk.TextDirection.RTL)

    def test_tree_has_sections_and_programs(self):
        self.assertIsNotNone(self.win.store.get_iter_first())
        self.assertGreater(len(programs(self.win)), 0)

    def test_controls_have_accessible_names(self):
        for w in (self.win.search, self.win.tree, self.win.btn_details,
                  self.win.btn_remove, self.win.btn_refresh, self.win.btn_open,
                  self.win.btn_add_desktop, self.win.btn_remove_desktop,
                  self.win.btn_copy, self.win.type_combo):
            self.assertTrue(acc_name(w), "عنصر بلا اسم موصوف: %r" % w)

    def test_search_filters_programs(self):
        self.win.show_section("user")
        pump(0.1)
        before = len(programs(self.win))
        self.win.search.set_text("git")
        pump(0.15)
        after = programs(self.win)
        self.assertLess(len(after), before)
        for p in after:
            hay = " ".join([p.name or "", p.description or "", p.desc_en or "",
                            p.version or "", p.section or "", p.kind or ""]).lower()
            self.assertIn("git", hay)
        self.win.search.set_text("")
        pump(0.1)

    def test_search_no_results_shows_empty_state(self):
        self.win.search.set_text("zzzz-no-such-package")
        pump(0.15)
        self.assertEqual(len(programs(self.win)), 0)
        self.assertEqual(self.win.stack.get_visible_child_name(), "empty")
        self.win.search.set_text("")
        pump(0.1)

    def test_type_filter(self):
        self.win.type_combo.set_active_id("snap")
        pump(0.1)
        self.assertTrue(all(p.kind == "snap" for p in programs(self.win)))
        self.win.type_combo.set_active_id("all")
        pump(0.1)
        self.assertGreater(len(programs(self.win)), 0)

    def test_confirm_dialog_builds(self):
        from khaled_apps import safety
        pkg = data.get_package("jq")
        if pkg is None:
            self.skipTest("jq غير مثبّت في هذه البيئة")
        plan = safety.build_apt_plan(pkg.name, data.dpkg_meta, data.base_set(),
                                     size_fn=data.size_of)
        self.assertTrue(plan.allowed, plan.reason_ar)
        dlg = gui.build_confirm_dialog(self.win, pkg, plan, modal=False)
        dlg.show_all()
        pump(0.1)
        self.assertIsNotNone(dlg.get_widget_for_response(Gtk.ResponseType.CANCEL))
        self.assertIsNotNone(dlg.get_widget_for_response(Gtk.ResponseType.OK))
        texts = []

        def walk(w):
            if isinstance(w, Gtk.Label):
                texts.append(w.get_text())
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    walk(c)
        walk(dlg)
        joined = "\n".join(texts)
        self.assertIn(pkg.name, joined)
        self.assertIn("المساحة", joined)
        self.assertIn("لا يمكن التراجع", joined)
        dlg.destroy()


class TestScreenshots(unittest.TestCase):
    FILES = ["/downloads/shot-tree.png", "/downloads/shot-system.png",
             "/downloads/shot-confirm.png", "/downloads/shot-added.png"]

    def test_screenshots_exist_and_not_blank(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("PIL غير متاح")
        for path in self.FILES:
            if not os.path.exists(path):
                self.skipTest("لم تُنتج اللقطة %s بعد" % path)
            im = Image.open(path).convert("RGB")
            w, h = im.size
            self.assertGreater(w, 500, path)
            self.assertGreater(h, 150, path)
            colors = im.getcolors(maxcolors=300000)
            self.assertIsNotNone(colors, path)
            self.assertGreater(len(colors), 100, "%s تبدو فارغة" % path)
            self.assertTrue(any(hi > 40 for _lo, hi in im.getextrema()), path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
