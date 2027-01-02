# -*- coding: utf-8 -*-
"""اختبارات الواجهة المسطّحة: قايمة واحدة، كيبورد بس، وأزرار قصيرة.

    xvfb-run -a python3 -m unittest tests.test_navigation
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


def key(widget, keyval, state=0):
    """ضغطة مفتاح حقيقية: لازم hardware_keycode من الـ keymap."""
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
    pump(0.1)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        gui._load_css()
        cls.win = gui.ManagerWindow()
        cls.win.show_all()
        deadline = time.time() + 40
        while not cls.win.packages and time.time() < deadline:
            pump(0.05)
        pump(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.win.destroy()
        pump(0.1)

    def setUp(self):
        self.win.search.set_text("")
        pump(0.1)
        self.win.tree.grab_focus()
        pump(0.08)

    def cursor(self):
        path, _c = self.win.tree.get_cursor()
        if not path:
            return None
        try:
            return self.win.store.get_iter(path)
        except Exception:
            return None

    def name_of(self, it):
        return self.win.store.get_value(it, gui.COL_NAME)

    def select_first(self):
        first = self.win.store.get_iter_first()
        self.assertIsNotNone(first, "القايمة فاضية")
        self.win._select_path(self.win.store.get_path(first))
        pump(0.08)
        return first


class TestFlatList(Base):
    """قايمة واحدة مسطّحة، من غير أي عناوين أقسام."""

    def test_rows_are_all_programs(self):
        self.assertGreater(len(self.win.store), 0)
        for row in self.win.store:
            self.assertFalse(row[gui.COL_IS_SECTION])
            self.assertIsNotNone(row[gui.COL_PKG])

    def test_no_section_titles_at_all(self):
        names = [self.name_of(it) for it in self._all_iters()]
        for name in names:
            self.assertNotIn("برامج النظام", name)
            self.assertNotIn("حزم النظام", name)
        # مفيش صف قسم واحد
        self.assertEqual(sum(1 for row in self.win.store
                             if row[gui.COL_IS_SECTION]), 0)

    def _all_iters(self):
        out = []
        it = self.win.store.get_iter_first()
        while it is not None:
            out.append(it)
            it = self.win.store.iter_next(it)
        return out

    def test_only_user_packages(self):
        for row in self.win.store:
            self.assertEqual(row[gui.COL_PKG].group, "user")

    def test_count_label_matches_rows(self):
        self.assertIn("%d" % len(self.win.store),
                      self.win.count_label.get_text())

    def test_single_section_title_above_list(self):
        self.assertIn("البرامج المثبتة من المستخدم",
                      self.win.section_title.get_text())
        self.assertEqual(self.win.section_buttons, {})


class TestKeyboard(Base):
    def test_focus_starts_on_first_program(self):
        self.win._focus_start()
        pump(0.1)
        self.assertIs(self.win.get_focus(), self.win.tree)
        it = self.cursor()
        self.assertIsNotNone(it)
        self.assertEqual(self.win.store.get_path(it).to_string(), "0")

    def test_down_moves_to_next_program(self):
        if len(self.win.store) < 2:
            self.skipTest("برنامج واحد بس")
        self.select_first()
        key(self.win.tree, Gdk.KEY_Down)
        it = self.cursor()
        self.assertEqual(self.win.store.get_path(it).to_string(), "1")

    def test_up_returns(self):
        if len(self.win.store) < 2:
            self.skipTest("برنامج واحد بس")
        self.select_first()
        key(self.win.tree, Gdk.KEY_Down)
        key(self.win.tree, Gdk.KEY_Up)
        it = self.cursor()
        self.assertEqual(self.win.store.get_path(it).to_string(), "0")

    def test_end_and_home(self):
        if len(self.win.store) < 2:
            self.skipTest("برنامج واحد بس")
        self.select_first()
        key(self.win.tree, Gdk.KEY_End)
        last = self.cursor()
        self.assertEqual(self.win.store.get_path(last).to_string(),
                         str(len(self.win.store) - 1))
        key(self.win.tree, Gdk.KEY_Home)
        first = self.cursor()
        self.assertEqual(self.win.store.get_path(first).to_string(), "0")

    def test_selection_updates_buttons(self):
        it = self.select_first()
        pkg = self.win.store.get_value(it, gui.COL_PKG)
        self.assertIs(self.win.selected_package(), pkg)
        self.assertTrue(self.win.btn_details.get_sensitive())

    def test_tab_reaches_first_button(self):
        self.select_first()
        self.win.tree.grab_focus()
        pump(0.05)
        key(self.win.tree, Gdk.KEY_Tab)
        self.assertIs(self.win.get_focus(), self.win.btn_open)

    def test_escape_goes_to_search(self):
        self.select_first()
        key(self.win.tree, Gdk.KEY_Escape)
        self.assertIs(self.win.get_focus(), self.win.search)

    def test_no_tree_expanders(self):
        self.assertFalse(self.win.tree.get_show_expanders())

class TestFocusChain(Base):
    def _chain(self, forward=True):
        direction = (Gtk.DirectionType.TAB_FORWARD if forward
                     else Gtk.DirectionType.TAB_BACKWARD)
        start = self.win.get_focus() or self.win.tree
        start.grab_focus()
        pump(0.05)
        seen = []
        current = start
        for _ in range(16):
            current = self.win.child_focus(direction)
            pump(0.02)
            current = self.win.get_focus()
            if current is None:
                break
            seen.append(current)
            if current is start:
                break
        return seen

    def test_order_list_then_buttons(self):
        self.select_first()
        chain = self._chain(True)
        for b in (self.win.btn_open, self.win.btn_add_desktop,
                  self.win.btn_remove, self.win.btn_copy):
            self.assertIn(b, chain)
        self.assertLess(chain.index(self.win.btn_open),
                        chain.index(self.win.btn_add_desktop))
        self.assertLess(chain.index(self.win.btn_add_desktop),
                        chain.index(self.win.btn_remove))
        self.assertLess(chain.index(self.win.btn_remove),
                        chain.index(self.win.btn_copy))

    def test_shift_tab_reverses(self):
        self.select_first()
        self.win.btn_remove.grab_focus()
        pump(0.1)
        chain = self._chain(False)
        self.assertIn(self.win.btn_add_desktop, chain)
        self.assertIn(self.win.btn_open, chain)
        self.assertLess(chain.index(self.win.btn_add_desktop),
                        chain.index(self.win.btn_open))


class TestShortLabels(Base):
    def test_button_labels(self):
        self.assertEqual(self.win.btn_open.get_label(), "افتح")
        self.assertEqual(self.win.btn_add_desktop.get_label(),
                         "أضف إلى سطح المكتب")
        self.assertEqual(self.win.btn_remove.get_label(), "احذف البرنامج")
        self.assertEqual(self.win.btn_copy.get_label(), "انسخ")

    def test_accessible_names_short(self):
        for b in (self.win.btn_open, self.win.btn_add_desktop,
                  self.win.btn_remove, self.win.btn_copy,
                  self.win.btn_details, self.win.btn_remove_desktop):
            name = b.get_accessible().get_name()
            self.assertLessEqual(len(name), 22, "اسم طويل: %r" % name)

    def test_program_row_label_is_short(self):
        it = self.select_first()
        pkg = self.win.store.get_value(it, gui.COL_PKG)
        label = self.name_of(it)
        self.assertLessEqual(len(label), 60, label)
        self.assertIn(pkg.name, label)
        self.assertNotIn("من قسم", label)


class TestProtected(Base):
    def test_protected_shows_and_blocks(self):
        prot = [p for p in self.win.packages
                if getattr(p, "protected", False)]
        if not prot:
            self.skipTest("مفيش حزم محمية في القايمة")
        pkg = prot[0]
        it = self.win.store.get_iter_first()
        while it is not None:
            p = self.win.store.get_value(it, gui.COL_PKG)
            if p is not None and p.name == pkg.name:
                break
            it = self.win.store.iter_next(it)
        self.assertIsNotNone(it)
        self.assertIn("محمي", self.name_of(it))
        self.win._select_path(self.win.store.get_path(it))
        pump(0.1)
        self.assertFalse(self.win.btn_remove.get_sensitive())
        self.assertFalse(self.win.btn_copy.get_sensitive())
        self.assertIn("محمية", self.win.btn_remove.get_tooltip_text() or "")


class TestActionBarFits(Base):
    """«انسخ» ورفاقه لازم يفضلوا ظاهرين جوه النافذة."""

    def _check(self, width):
        self.win.resize(width, 560)
        pump(0.3)
        win_w = self.win.get_window().get_width()
        for b in (self.win.btn_open, self.win.btn_add_desktop,
                  self.win.btn_remove, self.win.btn_copy):
            al = b.get_allocation()
            self.assertTrue(b.get_visible(), b.get_label())
            self.assertGreaterEqual(al.x, 0, b.get_label())
            self.assertLessEqual(al.x + al.width, win_w,
                                 "%s برة النافذة (%d > %d)"
                                 % (b.get_label(), al.x + al.width, win_w))

    def test_buttons_fit_narrow(self):
        self._check(640)

    def test_buttons_fit_very_narrow(self):
        self._check(520)

    def _descendants(self, widget):
        out = []
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                out.append(child)
                out.extend(self._descendants(child))
        return out

    def test_copy_button_is_in_primary_bar(self):
        primary = self._descendants(self.win.action_bar)
        secondary = self._descendants(self.win.action_bar2)
        self.assertIn(self.win.btn_copy, primary)
        self.assertIn(self.win.btn_remove, primary)
        self.assertNotIn(self.win.btn_copy, secondary)
        self.assertIn(self.win.btn_details, secondary)

    def test_tab_order_still_starts_with_open(self):
        self.assertEqual(self.win._bar_order[:4],
                         [self.win.btn_open, self.win.btn_add_desktop,
                          self.win.btn_remove, self.win.btn_copy])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestTypeAhead(Base):
    """التنقّل بالحروف: يروح لأول برنامج بيبدأ بالحرف، والتكرار يدور."""

    def _rows(self):
        out = []
        it = self.win.store.get_iter_first()
        while it is not None:
            out.append((self.win.store.get_value(it, gui.COL_NAME), it))
            it = self.win.store.iter_next(it)
        return out

    def _current_name(self):
        it = self.cursor()
        return self.win.store.get_value(it, gui.COL_NAME) if it else None

    def test_letter_jumps_to_first_match(self):
        rows = self._rows()
        if not rows:
            self.skipTest("القايمة فاضية")
        letter = rows[0][0][0]
        self.select_first()
        self.win._typeahead = ""
        self.win._typeahead_at = 0
        self.assertTrue(self.win._typeahead_search(letter))
        got = self._current_name()
        self.assertTrue(gui.ManagerWindow._fold(got).startswith(
            gui.ManagerWindow._fold(letter)), got)

    def test_two_letters_match_prefix(self):
        rows = [r[0] for r in self._rows() if len(r[0]) > 1]
        if not rows:
            self.skipTest("مفيش أسماء")
        prefix = gui.ManagerWindow._fold(rows[0][:2])
        self.win._typeahead = ""
        self.win._typeahead_at = 0
        self.win._typeahead_search(rows[0][0])
        self.win._typeahead_search(rows[0][1])
        got = self._current_name()
        self.assertTrue(gui.ManagerWindow._fold(got).startswith(prefix), got)

    def test_repeated_letter_cycles(self):
        rows = [r[0] for r in self._rows()]
        if len(rows) < 2:
            self.skipTest("محتاج برنامجين")
        from collections import Counter
        letters = Counter(gui.ManagerWindow._fold(n)[0] for n in rows if n)
        letter, count = letters.most_common(1)[0]
        if count < 2:
            self.skipTest("مفيش حرف متكرر")
        self.win._typeahead = ""
        self.win._typeahead_at = 0
        self.win._typeahead_search(letter)
        first = self._current_name()
        # الضغطة التانية بسرعة (من غير تصفير المؤقت) = «تت» → يدور
        self.win._typeahead_search(letter)
        second = self._current_name()
        self.assertNotEqual(first, second, "نفس الحرف لازم يدور للي بعده")

    def test_arabic_alef_normalisation(self):
        fold = gui.ManagerWindow._fold
        self.assertEqual(fold("أحمد"), fold("احمد"))
        self.assertEqual(fold("إسلام"), fold("اسلام"))

    def test_ctrl_f_still_opens_search(self):
        self.win._focus_search()
        pump(0.1)
        self.assertIs(self.win.get_focus(), self.win.search)


class TestHiddenToggle(Base):
    def test_hidden_off_by_default(self):
        self.assertFalse(self.win.show_hidden)
        self.assertFalse(self.win.btn_hidden.get_active())

    def test_toggle_shows_more_rows(self):
        before = len(self.win.store)
        self.win.btn_hidden.set_active(True)
        pump(0.2)
        after = len(self.win.store)
        self.assertGreaterEqual(after, before)
        self.win.btn_hidden.set_active(False)
        pump(0.2)
        self.assertEqual(len(self.win.store), before)

    def test_all_apps_toggle_exists(self):
        self.assertFalse(self.win.show_all_apps)
        self.assertFalse(self.win.btn_all_apps.get_active())
