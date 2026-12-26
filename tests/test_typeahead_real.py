# -*- coding: utf-8 -*-
"""ضغطات حقيقية على الشجرة (مش استدعاء الدالة مباشرة).

    xvfb-run -a python3 -m unittest tests.test_typeahead_real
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

from khaled_apps import gui  # noqa: E402


def pump(seconds=0.05):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def press(widget, keyval, state=0):
    """ضغطة مفتاح حقيقية بكود مفتاح من الـ keymap."""
    display = Gdk.Display.get_default()
    keymap = Gdk.Keymap.get_for_display(display)
    _ok, entries = keymap.get_entries_for_keyval(keyval)
    hw = entries[0].keycode if entries else 0
    seat = display.get_default_seat()
    for etype in (Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE):
        ev = Gdk.Event.new(etype)
        ev.keyval = keyval
        ev.hardware_keycode = hw
        ev.group = 0
        ev.state = state
        ev.window = widget.get_window()
        if seat is not None:
            ev.set_device(seat.get_keyboard())
        Gtk.main_do_event(ev)
    pump(0.12)


class TestTypeAheadRealEvents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        cls.win = gui.ManagerWindow()
        cls.win.show_all()
        end = time.time() + 40
        while not cls.win.packages and time.time() < end:
            pump(0.05)
        pump(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()
        pump(0.1)

    def setUp(self):
        self.win.search.set_text("")
        self.win._typeahead = ""
        self.win._typeahead_at = 0.0
        pump(0.1)
        self.win.tree.grab_focus()
        pump(0.1)
        first = self.win.store.get_iter_first()
        self.win._select_path(self.win.store.get_path(first))
        pump(0.05)

    def names(self):
        out = []
        it = self.win.store.get_iter_first()
        while it is not None:
            out.append(self.win.store.get_value(it, gui.COL_NAME))
            it = self.win.store.iter_next(it)
        return out

    def current(self):
        path, _c = self.win.tree.get_cursor()
        return self.win.store[path][gui.COL_NAME] if path else None

    def test_tree_has_focus(self):
        self.assertIs(self.win.get_focus(), self.win.tree)

    def test_tree_search_disabled_so_we_own_the_keys(self):
        self.assertFalse(self.win.tree.get_enable_search())

    def test_real_letter_moves_cursor(self):
        names = self.names()
        if len(names) < 2:
            self.skipTest("قايمة صغيرة")
        # اختر حرفًا موجود في اسم مش الأول
        target = None
        for name in names[1:]:
            letter = name[0]
            if letter.isalpha():
                target = (name, letter)
                break
        if target is None:
            self.skipTest("مفيش حروف")
        name, letter = target
        keyval = Gdk.unicode_to_keyval(ord(letter))
        press(self.win.tree, keyval)
        got = self.current()
        self.assertEqual(got, name,
                         "الحرف «%s» ما نقليش لـ«%s» (إحنا على «%s»)"
                         % (letter, name, got))

    def test_letter_with_no_match_keeps_position(self):
        before = self.current()
        press(self.win.tree, Gdk.unicode_to_keyval(ord("z")))
        press(self.win.tree, Gdk.unicode_to_keyval(ord("q")))
        self.assertEqual(self.current(), before)

    def test_home_end_still_work(self):
        if len(self.win.store) < 2:
            self.skipTest("قايمة صغيرة")
        press(self.win.tree, Gdk.KEY_End)
        last = self.win.store[len(self.win.store) - 1][gui.COL_NAME]
        self.assertEqual(self.current(), last)
        press(self.win.tree, Gdk.KEY_Home)
        first = self.win.store[0][gui.COL_NAME]
        self.assertEqual(self.current(), first)

    def test_down_after_typeahead(self):
        if len(self.win.store) < 3:
            self.skipTest("قايمة صغيرة")
        name = self.names()[1]
        press(self.win.tree, Gdk.unicode_to_keyval(ord(name[0])))
        press(self.win.tree, Gdk.KEY_Down)
        self.assertNotEqual(self.current(), name)

    def test_typing_goes_to_search_not_list(self):
        """لو التركيز في البحث، الحرف بيتكتب في البحث مش ينقل القايمة."""
        self.win.search.grab_focus()
        pump(0.1)
        press(self.win.search, Gdk.unicode_to_keyval(ord("a")))
        self.assertEqual(self.win.search.get_text(), "a")
        self.win.search.set_text("")


class TestEnterOpens(TestTypeAheadRealEvents):
    """Enter على برنامج يفتحه بضغطة حقيقية."""

    def test_enter_calls_open(self):
        calls = []
        self.win.open_action = lambda *a, **k: calls.append(1)
        first = self.win.store.get_iter_first()
        self.win._select_path(self.win.store.get_path(first))
        pump(0.05)
        press(self.win.tree, Gdk.KEY_Return)
        self.assertEqual(len(calls), 1, "Enter ما فتحش البرنامج")

    def test_enter_does_not_touch_search(self):
        self.win.open_action = lambda *a, **k: None
        first = self.win.store.get_iter_first()
        self.win._select_path(self.win.store.get_path(first))
        self.win.search.set_text("")
        press(self.win.tree, Gdk.KEY_Return)
        self.assertEqual(self.win.search.get_text(), "")

    def test_typeahead_still_works_after_enter(self):
        self.win.open_action = lambda *a, **k: None
        names = self.names()
        if len(names) < 2:
            self.skipTest("قايمة صغيرة")
        press(self.win.tree, Gdk.KEY_Return)
        self.win._typeahead = ""
        self.win._typeahead_at = 0
        press(self.win.tree, Gdk.unicode_to_keyval(ord(names[1][0])))
        self.assertEqual(self.current(), names[1])


class TestCopyDecoupled(TestTypeAheadRealEvents):
    """«انسخ» شغال حتى لو «احذف» مقفول."""

    def _select_pkg(self, predicate):
        it = self.win.store.get_iter_first()
        while it is not None:
            pkg = self.win.store.get_value(it, gui.COL_PKG)
            if pkg is not None and predicate(pkg):
                self.win._select_path(self.win.store.get_path(it))
                pump(0.1)
                return pkg
            it = self.win.store.iter_next(it)
        return None

    def test_manual_app_copy_enabled_remove_disabled(self):
        pkg = self._select_pkg(lambda p: not getattr(p, "can_remove", True)
                               and not getattr(p, "protected", False))
        if pkg is None:
            self.skipTest("مفيش تطبيق بدون حزمة")
        self.assertFalse(self.win.btn_remove.get_sensitive())
        self.assertTrue(self.win.btn_copy.get_sensitive(),
                        "«انسخ» لازم يفضل شغال حتى لو الحذف مقفول")

    def test_manual_copy_text_has_paths_and_rm(self):
        pkg = self._select_pkg(lambda p: not getattr(p, "can_remove", True)
                               and not getattr(p, "protected", False))
        if pkg is None:
            self.skipTest("مفيش تطبيق بدون حزمة")
        text = self.win._copy_text_for_manual(pkg)
        self.assertIn("مش تابع لحزمة", text)
        self.assertIn(pkg.entry_path, text)
        self.assertIn("rm -f", text)
        self.assertTrue(text.startswith("#"))

    def test_copy_text_is_quoted(self):
        from khaled_apps.gui import _shell_quote
        self.assertEqual(_shell_quote("/a b/c"), "'/a b/c'")
        self.assertEqual(_shell_quote("it's"), "'it'\\''s'")

    def test_package_app_copy_enabled(self):
        pkg = self._select_pkg(lambda p: bool(getattr(p, "can_remove", False)))
        if pkg is None:
            self.skipTest("مفيش تطبيق تابع لحزمة")
        self.assertTrue(self.win.btn_copy.get_sensitive())
        self.assertTrue(self.win.btn_remove.get_sensitive())


if __name__ == "__main__":
    unittest.main(verbosity=2)
