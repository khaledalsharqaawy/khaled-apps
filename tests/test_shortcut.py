# -*- coding: utf-8 -*-
"""اختبارات الاختصار العام على dconf مؤقت.

    DCONF_PROFILE=... dbus-run-session -- python3 -m unittest tests.test_shortcut
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import shortcut  # noqa: E402


class TestShortcut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ok, why = shortcut.available()
        if not ok:
            raise unittest.SkipTest(why)
        # ابدأ من قايمة نظيفة مع صفر اختصارات
        cls.original = shortcut.current_paths()[0]
        probe = ["/probe/"]
        ok_write, _ = shortcut._set_paths(probe)
        if not ok_write or shortcut.current_paths()[0] != probe:
            raise unittest.SkipTest("dconf مش قابل للكتابة في البيئة دي")
        shortcut._set_paths([])

    @classmethod
    def tearDownClass(cls):
        shortcut._set_paths(cls.original)

    OTHER = ("/org/gnome/settings-daemon/plugins/media-keys/"
             "custom-keybindings/other/")

    def setUp(self):
        shortcut._set_paths([])
        # نظّف مفاتيح الاختصار التاني عشان كل اختبار يبدأ من نضافة
        schema = shortcut.KEYBINDING_SCHEMA + ":" + self.OTHER
        for key in ("name", "command", "binding"):
            shortcut._run(["gsettings", "reset", schema, key])

    def test_install_adds_entry(self):
        status, msg = shortcut.install("/usr/bin/khaled-apps gui")
        self.assertEqual(status, "ok", msg)
        paths, ok = shortcut.current_paths()
        self.assertTrue(ok)
        self.assertIn(shortcut.BINDING_PATH, paths)
        self.assertEqual(shortcut._get_prop("name").strip("'"), "مدير البرامج")
        self.assertEqual(shortcut._get_prop("binding").strip("'"),
                         shortcut.BINDING)
        self.assertIn("khaled-apps", shortcut._get_prop("command"))

    def test_uninstall_restores_previous_list(self):
        other = self.OTHER
        shortcut._set_paths([other])
        before = shortcut.current_paths()[0]
        self.assertEqual(before, [other])
        status, _msg = shortcut.install("/usr/bin/khaled-apps gui")
        self.assertEqual(status, "ok")
        self.assertEqual(len(shortcut.current_paths()[0]), 2)
        status, _msg = shortcut.uninstall()
        self.assertEqual(status, "ok")
        self.assertEqual(shortcut.current_paths()[0], before,
                         "لازم ترجع القايمة زي ما كانت بالظبط")

    def test_busy_binding_is_not_stolen(self):
        other = self.OTHER
        shortcut._set_paths([other])
        schema = shortcut.KEYBINDING_SCHEMA + ":" + other
        shortcut._run(["gsettings", "set", schema, "name", "تطبيق تاني"])
        shortcut._run(["gsettings", "set", schema, "command", "/bin/true"])
        shortcut._run(["gsettings", "set", schema, "binding", shortcut.BINDING])

        status, msg = shortcut.install("/usr/bin/khaled-apps gui")
        self.assertEqual(status, "busy", msg)
        self.assertIn("مستخدم", msg)
        self.assertIn("تطبيق تاني", msg)
        self.assertNotIn(shortcut.BINDING_PATH, shortcut.current_paths()[0],
                         "ماينفعش يضيف نفسه فوق اختصار مستخدم")
        # الاختصار التاني ما اتغيّرش
        self.assertEqual(
            shortcut._run(["gsettings", "get", schema, "binding"])[1].strip("'"),
            shortcut.BINDING)

    def test_uninstall_when_absent(self):
        status, msg = shortcut.uninstall()
        self.assertEqual(status, "absent", msg)

    def test_install_twice_is_idempotent(self):
        shortcut.install("/usr/bin/khaled-apps gui")
        shortcut.install("/usr/bin/khaled-apps gui")
        paths = shortcut.current_paths()[0]
        self.assertEqual(paths.count(shortcut.BINDING_PATH), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
