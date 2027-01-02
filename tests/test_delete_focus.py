# -*- coding: utf-8 -*-
"""اختبارات الحذف الموحّد والتركيز الابتدائي على قائمة البرامج.

    xvfb-run -a python3 -m unittest tests.test_delete_focus
"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk  # noqa: E402

from khaled_apps import apps, gui, safety  # noqa: E402


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def wait_loaded(win, seconds=40):
    deadline = time.time() + seconds
    while not win.packages and time.time() < deadline:
        pump(0.05)
    pump(0.3)


def fake_app(**kw):
    base = dict(name="تطبيق تجريبي", kind="يدوي", package="", entry_path="",
                can_remove=True, remove_reason="", group="user",
                protected=False, protected_reason="", source="يدوي",
                version="1.0", size_bytes=1024, description="",
                desc_en="", desc_ar=None, desc_source="", section="",
                category="", exec="", icon="", id="test", installed=True,
                own=True, hidden=False, hidden_reason="", installed_at=0.0,
                synopsis="", priority="", essential="", arch="",
                origin="يدوي", size_debug=[])
    base.update(kw)
    return apps.App(**base)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        cls.win = gui.ManagerWindow()
        cls.win.show_all()
        wait_loaded(cls.win)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()
        pump(0.1)

    def setUp(self):
        self.win.search.set_text("")
        pump(0.1)
        self.win.tree.grab_focus()
        pump(0.08)

    def select(self, pkg_name):
        it = self.win.store.get_iter_first()
        while it is not None:
            p = self.win.store.get_value(it, gui.COL_PKG)
            if p is not None and p.name == pkg_name:
                self.win._select_path(self.win.store.get_path(it))
                pump(0.1)
                return p
            it = self.win.store.iter_next(it)
        self.skipTest("مفيش برنامج اسمه %s" % pkg_name)


class TestOpensOnList(unittest.TestCase):
    """البرنامج يفتح على قائمة البرامج، والبحث في مكان تاني تحتها."""

    def setUp(self):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        self.win = gui.ManagerWindow()
        self.win.show_all()

    def tearDown(self):
        self.win.destroy()
        pump(0.1)

    def test_focus_is_list_before_data_loads(self):
        # قبل ما البيانات توصل خالص: التركيز على القايمة، مش على البحث
        self.assertIs(self.win.get_focus(), self.win.tree)
        self.assertFalse(self.win.search.has_focus())

    def test_focus_stays_on_list_after_load(self):
        wait_loaded(self.win)
        self.assertIs(self.win.get_focus(), self.win.tree)
        path, _c = self.win.tree.get_cursor()
        self.assertIsNotNone(path)
        self.assertEqual(path.to_string(), "0")

    def test_search_is_below_the_list(self):
        wait_loaded(self.win)
        pump(0.2)
        _x, tree_y = self.win.tree.translate_coordinates(self.win, 0, 0)
        _x2, search_y = self.win.search.translate_coordinates(self.win, 0, 0)
        _x3, buttons_y = self.win.btn_remove.translate_coordinates(
            self.win, 0, 0)
        self.assertGreater(search_y, tree_y, "البحث لازم يبقى تحت القايمة")
        self.assertGreater(search_y, buttons_y,
                           "البحث في شريط سفلي تحت الأزرار")

    def test_ctrl_f_still_focuses_search(self):
        wait_loaded(self.win)
        self.win._focus_search()
        pump(0.1)
        self.assertIs(self.win.get_focus(), self.win.search)


class TestDeleteButton(Base):
    def test_button_is_visible_and_clearly_named(self):
        self.assertTrue(self.win.btn_remove.get_visible())
        self.assertEqual(self.win.btn_remove.get_label(), "احذف البرنامج")
        self.assertEqual(self.win.btn_remove.get_accessible().get_name(),
                         "احذف البرنامج")

    def _descendants(self, widget):
        out = []
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                out.append(child)
                out.extend(self._descendants(child))
        return out

    def test_button_is_in_the_primary_bar(self):
        self.assertIn(self.win.btn_remove,
                      self._descendants(self.win.action_bar))
        self.assertNotIn(self.win.btn_remove,
                         self._descendants(self.win.action_bar2))

    def test_button_is_reachable_with_tab_from_the_list(self):
        first = self.win.store.get_iter_first()
        self.win._select_path(self.win.store.get_path(first))
        pump(0.1)
        seen = []
        self.win.tree.grab_focus()
        pump(0.05)
        for _ in range(12):
            self.win.child_focus(Gtk.DirectionType.TAB_FORWARD)
            pump(0.03)
            cur = self.win.get_focus()
            if cur is None or cur is self.win.tree:
                break
            seen.append(cur)
        self.assertIn(self.win.btn_remove, seen)
        self.assertLess(seen.index(self.win.search),
                        len(seen))
        self.assertGreater(seen.index(self.win.search),
                           seen.index(self.win.btn_remove),
                           "Tab من القايمة يوصل للبحث بعد الأزرار")

    def test_every_removable_program_enables_delete(self):
        checked = 0
        for row in self.win.store:
            pkg = row[gui.COL_PKG]
            if not getattr(pkg, "can_remove", False):
                continue
            self.win._select_path(row.path)
            pump(0.05)
            self.assertTrue(self.win.btn_remove.get_sensitive(),
                            "الحذف مقفول على %s رغم إنه قابل للإزالة"
                            % pkg.name)
            checked += 1
        self.assertGreater(checked, 0)

    def test_protected_program_explains_why_instead_of_hiding(self):
        prot = [p for p in self.win.packages
                if getattr(p, "protected", False)]
        if not prot:
            self.skipTest("مفيش حزم محمية في القايمة")
        pkg = self.select(prot[0].name)
        self.assertTrue(self.win.btn_remove.get_visible())
        self.assertFalse(self.win.btn_remove.get_sensitive())
        desc = self.win.btn_remove.get_accessible().get_description() or ""
        self.assertTrue(desc.strip(), "لازم سبب مقروء لأوركا")
        self.assertIn("محمي", desc)

    def test_delete_key_does_nothing_while_typing_in_search(self):
        first = self.win.store.get_iter_first()
        self.win._select_path(self.win.store.get_path(first))
        pump(0.05)
        self.win.search.grab_focus()
        pump(0.05)
        self.win.start_removal()
        self.assertIsNone(self.win._busy_dialog,
                          "Delete جوه خانة البحث مش المفروض يبدأ حذف")


class TestPlans(unittest.TestCase):
    """خطط الحذف لكل نوع برنامج — من غير أي تنفيذ."""

    def setUp(self):
        gui._load_css()
        self.win = gui.ManagerWindow()
        self.home = tempfile.mkdtemp(prefix="khaled-home-")
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.apps_dir = os.path.join(self.home, ".local", "share",
                                     "applications")
        os.makedirs(self.apps_dir)
        self.entry = os.path.join(self.apps_dir, "jupyter.desktop")
        with open(self.entry, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=Jupyter\n"
                    "Exec=jupyter-notebook\n")

    def tearDown(self):
        if self.old_home is not None:
            os.environ["HOME"] = self.old_home
        self.win.destroy()

    def test_manual_app_gets_entry_plan(self):
        pkg = fake_app(name="Jupyter", entry_path=self.entry)
        plan = self.win._build_plan(pkg)
        self.assertEqual(plan.kind, "entry")
        self.assertTrue(plan.allowed, plan.reason_ar)
        self.assertEqual(plan.path, os.path.realpath(self.entry))
        self.assertFalse(plan.needs_root, "ملف في مجلد المستخدم مش محتاج sudo")

    def test_entry_plan_command_is_plain_rm(self):
        pkg = fake_app(name="Jupyter", entry_path=self.entry)
        plan = self.win._build_plan(pkg)
        self.assertEqual(safety.removal_command(plan),
                         ["/usr/bin/rm", "-f", os.path.realpath(self.entry)])

    def test_entry_outside_app_dirs_is_refused(self):
        outside = os.path.join(self.home, "evil.desktop")
        with open(outside, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\n")
        self.assertFalse(safety.entry_removable(outside))
        plan = safety.build_entry_plan(outside, "خبيث")
        self.assertFalse(plan.allowed)
        self.assertTrue(plan.reason_ar)

    def test_protected_package_is_refused(self):
        pkg = fake_app(name="systemd", kind="apt", package="systemd",
                       protected=True, protected_reason="نواة النظام (systemd)",
                       can_remove=False,
                       remove_reason="حزمة محمية — الحذف ممنوع: نواة النظام")
        plan = self.win._build_plan(pkg)
        self.assertFalse(plan.allowed)
        self.assertIn("محمية", plan.reason_ar)
        # حتى لو مفيش remove_reason، السبب لازم يتقال
        bare = fake_app(name="systemd", kind="apt", package="systemd",
                        protected=True, protected_reason="نواة النظام",
                        can_remove=False)
        plan2 = self.win._build_plan(bare)
        self.assertFalse(plan2.allowed)
        self.assertIn("نواة النظام", plan2.reason_ar)

    def test_package_with_arch_suffix_is_not_treated_as_protected(self):
        self.assertEqual(apps.base_package("openjdk-11-jre:amd64"),
                         "openjdk-11-jre")
        self.assertTrue(safety.valid_name(apps.base_package(
            "openjdk-11-jre:amd64")))
        pkg = fake_app(name="OpenJDK", kind="apt",
                       package="openjdk-11-jre")
        self.assertTrue(safety.valid_name(pkg.package))

    def test_confirm_dialog_shows_the_entry_file(self):
        pkg = fake_app(name="Jupyter", entry_path=self.entry)
        plan = self.win._build_plan(pkg)
        dlg = gui.build_confirm_dialog(self.win, pkg, plan, modal=False)
        dlg.show_all()
        pump(0.1)
        texts = []

        def walk(w):
            if isinstance(w, Gtk.Label):
                texts.append(w.get_text())
            if isinstance(w, Gtk.TextView):
                b = w.get_buffer()
                texts.append(b.get_text(b.get_start_iter(),
                                        b.get_end_iter(), False))
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    walk(c)
        walk(dlg)
        joined = "\n".join(texts)
        self.assertIn(os.path.realpath(self.entry), joined)
        self.assertIn("لا يمكن التراجع", joined)
        self.assertIsNotNone(dlg.get_widget_for_response(Gtk.ResponseType.OK))
        self.assertIsNotNone(
            dlg.get_widget_for_response(Gtk.ResponseType.CANCEL))
        dlg.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
