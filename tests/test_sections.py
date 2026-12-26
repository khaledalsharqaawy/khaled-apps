# -*- coding: utf-8 -*-
"""اختبارات تقسيم الأقسام والأقسام الفرعية (بيانات + شجرة)."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk  # noqa: E402

from khaled_apps import data, desktop, gui, safety  # noqa: E402


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


class TestGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkgs = data.list_packages(force=True)

    def test_two_groups_exist(self):
        self.assertEqual(set(p.group for p in self.pkgs), {"user", "system"})

    def test_user_group_has_desktop_entries(self):
        for p in self.pkgs:
            if p.group == "user" and p.kind == "apt":
                self.assertTrue(desktop.has_entry(p),
                                "%s في قسم المستخدم بدون ملف تشغيل" % p.name)

    def test_system_group_lacks_desktop_entries(self):
        for p in self.pkgs:
            if p.group == "system":
                self.assertFalse(desktop.has_entry(p), p.name)

    def test_every_package_has_category(self):
        for p in self.pkgs:
            self.assertIn(p.category, desktop.CATEGORY_ORDER,
                          "%s له تصنيف غير معروف: %r" % (p.name, p.category))

    def test_category_matches_desktop_rules(self):
        for p in self.pkgs:
            if p.kind != "apt":
                continue
            if desktop.has_entry(p):
                self.assertNotEqual(p.category, desktop.NO_DESKTOP, p.name)
            else:
                self.assertEqual(p.category, desktop.NO_DESKTOP, p.name)

    def test_arabic_category_names(self):
        expected = {"الأدوات", "الإنترنت", "الصوت والفيديو", "المكتب",
                    "الرسومات", "البرمجة", "الألعاب", "النظام", "الإعدادات",
                    "بدون تصنيف", "حزم النظام"}
        self.assertEqual(set(desktop.CATEGORY_ORDER), expected)

    def test_category_mapping(self):
        self.assertEqual(desktop.map_category("Utility;TextEditor;"), "الأدوات")
        self.assertEqual(desktop.map_category("Development;IDE;"), "البرمجة")
        self.assertEqual(desktop.map_category("Network;"), "الإنترنت")
        self.assertEqual(desktop.map_category("AudioVideo;Player;"), "الصوت والفيديو")
        self.assertEqual(desktop.map_category("Graphics;"), "الرسومات")
        self.assertEqual(desktop.map_category("Office;"), "المكتب")
        self.assertEqual(desktop.map_category("Game;"), "الألعاب")
        self.assertEqual(desktop.map_category("System;"), "النظام")
        self.assertEqual(desktop.map_category("Settings;"), "الإعدادات")
        self.assertEqual(desktop.map_category("Weird;Other;"), "")

    def test_no_package_lost(self):
        user = len([p for p in self.pkgs if p.group == "user"])
        syst = len([p for p in self.pkgs if p.group == "system"])
        self.assertEqual(user + syst, len(self.pkgs))

    def test_section_warning_only_for_system(self):
        self.assertEqual(safety.section_warning("user"), "")
        self.assertIn("برامج النظام", safety.section_warning("system"))


class TestSectionTree(unittest.TestCase):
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

    def _sections(self):
        out = []
        it = self.win.store.get_iter_first()
        while it is not None:
            out.append(self.win.store.get_value(it, gui.COL_NAME))
            it = self.win.store.iter_next(it)
        return out

    def _groups_in_tree(self):
        """كل مجموعات البرامج الظاهرة، على أي مستوى."""
        groups = set()

        def walk(parent):
            it = (self.win.store.iter_children(parent) if parent is not None
                  else self.win.store.get_iter_first())
            while it is not None:
                pkg = self.win.store.get_value(it, gui.COL_PKG)
                if pkg is not None:
                    groups.add(pkg.group)
                walk(it)
                it = self.win.store.iter_next(it)

        walk(None)
        return groups

    def test_search_scoped_to_section(self):
        self.win.show_section("user")
        pump(0.1)
        self.win.search.set_text("code")
        pump(0.15)
        it = self.win.store.get_iter_first()
        while it is not None:
            child = self.win.store.iter_children(it)
            while child is not None:
                pkg = self.win.store.get_value(child, gui.COL_PKG)
                self.assertEqual(pkg.group, "user")
                child = self.win.store.iter_next(child)
            it = self.win.store.iter_next(it)
        self.win.search.set_text("")
        self.win.show_section("user")
        pump(0.15)

    def test_protected_package_shows_and_blocks_removal(self):
        """الحزمة المحمية تظهر في القايمة، وعليها علامة، والحذف/النسخ مقفولين."""
        prot = [p for p in self.win.packages if getattr(p, "protected", False)]
        if not prot:
            self.skipTest("مفيش حزم محمية في البيئة دي")
        pkg = prot[0]
        self.win.show_section("user")
        self.win.search.set_text(pkg.name)
        pump(0.2)
        target = None
        for it in self.win.store:
            pass
        # دور على الصف في أي مستوى
        def find(parent=None):
            it = (self.win.store.iter_children(parent) if parent is not None
                  else self.win.store.get_iter_first())
            while it is not None:
                p = self.win.store.get_value(it, gui.COL_PKG)
                if p is not None and p.name == pkg.name:
                    return it
                found = find(it)
                if found is not None:
                    return found
                it = self.win.store.iter_next(it)
            return None

        target = find()
        self.assertIsNotNone(target, "الحزمة المحمية مش ظاهرة في الشجرة")
        label = self.win.store.get_value(target, gui.COL_NAME)
        self.assertIn("محمي", label)
        self.win._select_iter(target)
        pump(0.15)
        self.assertIs(self.win.selected_package(), pkg)
        self.assertFalse(self.win.btn_remove.get_sensitive(),
                         "زرار احذف لازم يكون مقفول على حزمة محمية")
        self.assertFalse(self.win.btn_copy.get_sensitive(),
                         "زرار انسخ لازم يكون مقفول على حزمة محمية")
        tip = self.win.btn_remove.get_tooltip_text() or ""
        self.assertIn("محمية", tip)
        self.win.search.set_text("")
        pump(0.1)


class TestSingleSectionUi(unittest.TestCase):
    """واجهة بقسم واحد: عنوان فوق القايمة، من غير أزرار أقسام."""

    @classmethod
    def setUpClass(cls):
        import time
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        from khaled_apps import gui
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        cls.win = gui.ManagerWindow()
        cls.win.show_all()
        end = time.time() + 40
        while not cls.win.packages and time.time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.05)
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()

    def test_single_title_label(self):
        self.assertIn("البرامج المثبتة من المستخدم",
                      self.win.section_title.get_text())

    def test_no_section_radio_buttons(self):
        self.assertEqual(self.win.section_buttons, {})

    def test_title_announces_count(self):
        name = self.win.section_title.get_accessible().get_name()
        self.assertRegex(name, r"\d+ برنامج")

    def test_list_has_no_section_rows(self):
        for row in self.win.store:
            self.assertFalse(row[2])
