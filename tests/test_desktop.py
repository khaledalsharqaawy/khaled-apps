# -*- coding: utf-8 -*-
"""اختبارات سطح المكتب: نسخ الأيقونة، صلاحية التنفيذ، metadata، والإزالة.

تعمل على HOME وهمي وملفات .desktop حقيقية من النظام.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import data, desktop  # noqa: E402


def pkg(name, kind="apt"):
    p = data.get_package(name, kind)
    if p is not None:
        return p
    return data.Pkg(name=name, kind=kind, version="", size_bytes=None,
                    desc_en="", desc_ar=None, desc_source="", synopsis="",
                    section="", priority="", essential="", arch="",
                    installed=True, group="user")


class FakeHome(object):
    def __enter__(self):
        self.old = os.environ.get("HOME")
        self.old_data = os.environ.get("XDG_DATA_HOME")
        self.dir = tempfile.mkdtemp(prefix="khaled-home-")
        os.environ["HOME"] = self.dir
        os.environ.pop("XDG_DATA_HOME", None)
        os.makedirs(os.path.join(self.dir, "Desktop"), exist_ok=True)
        return self.dir

    def __exit__(self, *a):
        if self.old is not None:
            os.environ["HOME"] = self.old
        if self.old_data is not None:
            os.environ["XDG_DATA_HOME"] = self.old_data
        shutil.rmtree(self.dir, ignore_errors=True)


class TestDesktopIndex(unittest.TestCase):
    def test_index_finds_real_entries(self):
        idx = desktop.index()
        self.assertIn("code", idx)
        self.assertGreaterEqual(len(idx["code"]), 1)

    def test_library_package_has_no_entry(self):
        self.assertEqual(desktop.candidate_entries(pkg("jq")), [])
        self.assertEqual(desktop.candidate_entries(pkg("git")), [])

    def test_picks_visible_application_over_nodisplay(self):
        """code عنده ملفين: واحد NoDisplay=true (URL handler) وواحد عادي."""
        entries = desktop.candidate_entries(pkg("code"))
        self.assertEqual(len(entries), 2)
        best, why = desktop.best_entry(pkg("code"))
        self.assertEqual(why, "")
        self.assertTrue(best.endswith("code.desktop"))
        self.assertFalse(best.endswith("code-url-handler.desktop"))

    def test_parse_entry_fields(self):
        meta = desktop.parse_entry("/usr/share/applications/code.desktop")
        self.assertEqual(meta["Type"], "Application")
        self.assertTrue(meta["Exec"])
        self.assertNotIn("NoDisplay", meta)

    def test_parse_entry_rejects_non_application(self):
        with tempfile.NamedTemporaryFile("w", suffix=".desktop",
                                         delete=False) as f:
            f.write("[Desktop Entry]\nType=Link\nURL=https://example.com\n")
            path = f.name
        try:
            self.assertFalse(desktop._is_application(desktop.parse_entry(path)))
        finally:
            os.unlink(path)


class TestAddToDesktop(unittest.TestCase):
    def test_add_copies_and_makes_executable(self):
        with FakeHome() as home:
            p = pkg("code")
            res = desktop.add_to_desktop(p)
            self.assertTrue(res["ok"], res["message_ar"])
            target = res["target"]
            self.assertEqual(os.path.dirname(target), os.path.join(home, "Desktop"))
            self.assertTrue(os.path.isfile(target))
            self.assertTrue(os.access(target, os.X_OK))
            self.assertTrue(os.stat(target).st_mode & 0o111)
            self.assertIn("سطح المكتب", res["message_ar"])

    def test_metadata_trusted_when_session_bus_available(self):
        with FakeHome():
            res = desktop.add_to_desktop(pkg("code"))
            self.assertTrue(res["ok"])
            trusted = desktop.is_trusted(res["target"])
            if trusted is None:
                self.skipTest("gvfs metadata غير متاح في هذه البيئة")
            if not trusted:
                # بدون جلسة D-Bus: لازم يكون فيه تحذير مفهوم للمستخدم
                self.assertTrue(res["warnings"])
                self.assertIn("Allow Launching", " ".join(res["warnings"]))
            else:
                self.assertTrue(trusted)

    def test_add_overwrites_existing_and_keeps_backup(self):
        with FakeHome() as home:
            target = os.path.join(home, "Desktop", "code.desktop")
            with open(target, "w") as f:
                f.write("[Desktop Entry]\nType=Application\nName=MyOwn\n"
                        "Exec=/bin/true\n")
            res = desktop.add_to_desktop(pkg("code"))
            self.assertTrue(res["ok"])
            self.assertTrue(os.path.isfile(target + ".khaled-bak"))
            with open(target) as f:
                self.assertNotIn("Name=MyOwn", f.read())
            # الإزالة ترجّع الملف القديم
            r2 = desktop.remove_from_desktop(pkg("code"))
            self.assertTrue(r2["ok"])
            with open(target) as f:
                self.assertIn("Name=MyOwn", f.read())

    def test_add_twice_is_idempotent(self):
        with FakeHome():
            r1 = desktop.add_to_desktop(pkg("code"))
            r2 = desktop.add_to_desktop(pkg("code"))
            self.assertTrue(r1["ok"] and r2["ok"])
            self.assertEqual(r1["target"], r2["target"])
            self.assertFalse(os.path.exists(r1["target"] + ".khaled-bak"))

    def test_package_without_entry_returns_reason(self):
        with FakeHome():
            res = desktop.add_to_desktop(pkg("jq"))
            self.assertFalse(res["ok"])
            self.assertIn(".desktop", res["message_ar"])


class TestRemoveFromDesktop(unittest.TestCase):
    def test_remove_only_what_we_added(self):
        with FakeHome() as home:
            own = os.path.join(home, "Desktop", "mine.desktop")
            with open(own, "w") as f:
                f.write("[Desktop Entry]\nType=Application\nName=Mine\n"
                        "Exec=/bin/true\n")
            desktop.add_to_desktop(pkg("code"))
            desktop.remove_from_desktop(pkg("code"))
            self.assertTrue(os.path.isfile(own), "ملف المستخدم يجب ألا يُمسّ")

    def test_remove_without_record_is_safe(self):
        with FakeHome():
            res = desktop.remove_from_desktop(pkg("firefox-esr"))
            self.assertFalse(res["ok"])
            self.assertIn("لم أضف", res["message_ar"])

    def test_is_on_desktop_reflects_state(self):
        with FakeHome():
            p = pkg("firefox-esr")
            self.assertFalse(desktop.is_on_desktop(p))
            desktop.add_to_desktop(p)
            self.assertTrue(desktop.is_on_desktop(p))
            desktop.remove_from_desktop(p)
            self.assertFalse(desktop.is_on_desktop(p))

    def test_manual_delete_is_detected(self):
        with FakeHome():
            p = pkg("code")
            res = desktop.add_to_desktop(p)
            os.unlink(res["target"])
            self.assertFalse(desktop.is_on_desktop(p))


class TestOpen(unittest.TestCase):
    def test_open_without_entry_is_disabled_with_reason(self):
        res = desktop.open_package(pkg("jq"))
        self.assertFalse(res["ok"])
        self.assertIn(".desktop", res["message_ar"])

    def test_open_falls_back_to_exec(self):
        """ملف .desktop اصطناعي بـExec=/bin/true: لازم ينجح بالطريقة البديلة."""
        with FakeHome():
            d = os.path.join(os.environ["HOME"], ".local", "share",
                             "applications")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "org.khaled.Fake.desktop")
            with open(path, "w") as f:
                f.write("[Desktop Entry]\nType=Application\n"
                        "Name=Fake App\nExec=/bin/true %U\n")
            desktop.clear_cache()
            p = data.Pkg(name="org.khaled.Fake", kind="flatpak", version="1",
                         size_bytes=None, desc_en="", desc_ar=None,
                         desc_source="", synopsis="", section="flatpak",
                         priority="", essential="no", arch="", installed=True,
                         group="user")
            res = desktop.open_package(p)
            self.assertTrue(res["ok"], res["message_ar"])
            desktop.clear_cache()


if __name__ == "__main__":
    unittest.main(verbosity=2)
