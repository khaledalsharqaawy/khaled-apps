# -*- coding: utf-8 -*-
"""اختبارات مسح ملفات .desktop: الفلترة، الدمج، الحزمة المالكة، والإحصاءات.

    python3 -m unittest tests.test_apps
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import apps  # noqa: E402

GOOD = """[Desktop Entry]
Type=Application
Name=%(name)s
Comment=%(comment)s
Exec=%(exec)s
Icon=%(name)s
Categories=%(cats)s
%(extra)s
"""


def write_entry(folder, filename, **kw):
    os.makedirs(folder, exist_ok=True)
    data = {"name": kw.pop("name", filename.replace(".desktop", "")),
            "comment": kw.pop("comment", "برنامج اختبار"),
            "exec": kw.pop("exec", "/bin/true %U"),
            "cats": kw.pop("cats", "Utility;"),
            "extra": kw.pop("extra", "")}
    path = os.path.join(folder, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(GOOD % data)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="khaled-apps-")
        self.old_app = apps.APP_DIRS
        self.old_user = apps.USER_DIRS

    def tearDown(self):
        apps.APP_DIRS = self.old_app
        apps.USER_DIRS = self.old_user
        shutil.rmtree(self.root, ignore_errors=True)

    def use_dirs(self, mapping):
        """mapping: {نوع: [ملفات]}"""
        dirs = []
        for idx, (source, entries) in enumerate(mapping.items()):
            folder = os.path.join(self.root, "d%d" % idx)
            os.makedirs(folder, exist_ok=True)
            for name, kw in entries:
                write_entry(folder, name, **kw)
            dirs.append((folder, source))
        apps.APP_DIRS = tuple(dirs)
        apps.USER_DIRS = ()


class TestFilters(Base):
    def test_accepts_a_normal_app(self):
        self.use_dirs({"apt": [("good.desktop", {"name": "برنامج جيد"})]})
        found = apps.scan()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].name, "برنامج جيد")
        self.assertEqual(found[0].source, "apt")

    def test_nodisplay_is_hidden_by_default(self):
        self.use_dirs({"apt": [("hidden.desktop", {"extra": "NoDisplay=true"})]})
        self.assertEqual(apps.scan(show_hidden=False), [])
        stats = apps.debug_stats()[0]
        self.assertEqual(stats["accepted"], 0)
        self.assertTrue(any("NoDisplay" in k for k in stats["rejected"]))
        self.assertTrue(stats.get("hidden_names"))

    def test_nodisplay_shows_with_flag(self):
        self.use_dirs({"apt": [("hidden.desktop",
                                {"name": "مخفي", "extra": "NoDisplay=true"})]})
        found = apps.scan(show_hidden=True)
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].hidden)
        self.assertIn("مخفي", found[0].accessible_name())

    def test_hidden_true_is_hidden_by_default(self):
        self.use_dirs({"apt": [("h.desktop", {"extra": "Hidden=true"})]})
        self.assertEqual(apps.scan(show_hidden=False), [])
        self.assertEqual(len(apps.scan(show_hidden=True)), 1)

    def test_rejects_without_exec(self):
        self.use_dirs({"apt": [("noexec.desktop", {"exec": ""})]})
        self.assertEqual(apps.scan(), [])
        stats = apps.debug_stats()[0]
        self.assertTrue(any("Exec" in k for k in stats["rejected"]))

    def test_rejects_non_application_type(self):
        self.use_dirs({"apt": [("link.desktop",
                                {"extra": "Type=Link\nURL=http://x"})]})
        self.assertEqual(apps.scan(), [])

    def test_onlyshowin_kde_is_rejected(self):
        self.use_dirs({"apt": [("kde.desktop", {"extra": "OnlyShowIn=KDE;"})]})
        self.assertEqual(apps.scan(), [])

    def test_onlyshowin_gnome_is_accepted(self):
        self.use_dirs({"apt": [("g.desktop", {"extra": "OnlyShowIn=GNOME;"})]})
        self.assertEqual(len(apps.scan()), 1)

    def test_notshowin_gnome_is_rejected(self):
        self.use_dirs({"apt": [("n.desktop", {"extra": "NotShowIn=GNOME;"})]})
        self.assertEqual(apps.scan(), [])

    def test_missing_directory_is_reported(self):
        apps.APP_DIRS = ((os.path.join(self.root, "nope"), "apt"),)
        apps.USER_DIRS = ()
        self.assertEqual(apps.scan(), [])
        self.assertFalse(apps.debug_stats()[0]["exists"])


class TestDedupe(Base):
    def test_same_app_from_two_sources_appears_once(self):
        shared = os.path.join(self.root, "snap")
        os.makedirs(shared, exist_ok=True)
        write_entry(shared, "code.desktop", name="Code")
        apt_dir = os.path.join(self.root, "apt")
        os.makedirs(apt_dir, exist_ok=True)
        write_entry(apt_dir, "code.desktop", name="Code")
        apps.APP_DIRS = ((shared, "snap"), (apt_dir, "apt"))
        apps.USER_DIRS = ()
        found = apps.scan()
        self.assertEqual(len(found), 1, [a.name for a in found])
        self.assertEqual(found[0].source, "apt", "نفضّل apt لو الاتنين موجودين")

    def test_different_apps_are_kept(self):
        self.use_dirs({"apt": [("a.desktop", {"name": "ألف"}),
                               ("b.desktop", {"name": "باء"})]})
        self.assertEqual(len(apps.scan()), 2)


class TestOwnerAndRemoval(Base):
    def test_known_package_is_found(self):
        # ملف حقيقي من النظام لو موجود
        real = "/usr/share/applications"
        if not os.path.isdir(real):
            self.skipTest("مفيش /usr/share/applications")
        apps.APP_DIRS = ((real, "apt"),)
        apps.USER_DIRS = ()
        found = [a for a in apps.scan() if a.package]
        if not found:
            self.skipTest("مفيش تطبيقات بحزم معروفة هنا")
        app = found[0]
        self.assertTrue(app.can_remove or app.protected)
        self.assertTrue(app.package)

    def test_manual_entry_has_no_package_and_cannot_be_removed(self):
        self.use_dirs({"يدوي": [("mine.desktop", {"name": "برنامجي"})]})
        found = apps.scan()
        self.assertEqual(len(found), 1)
        app = found[0]
        self.assertIsNone(app.package)
        self.assertFalse(app.can_remove)
        self.assertIn("مقفول", app.remove_reason)
        self.assertFalse(app.protected)

    def test_manual_entry_reason_is_readable(self):
        self.use_dirs({"يدوي": [("mine.desktop", {})]})
        app = apps.scan()[0]
        self.assertIn("حزمة", app.remove_reason)


class TestStatsAndRealScan(unittest.TestCase):
    def test_real_scan_finds_apps(self):
        found = apps.scan(force=True)
        if not found:
            self.skipTest("مفيش ملفات .desktop في البيئة دي")
        for app in found:
            self.assertTrue(app.name)
            self.assertTrue(app.entry_path)
            self.assertTrue(os.path.isfile(app.entry_path))
            self.assertIn(app.source, ("apt", "snap", "flatpak", "يدوي"))

    def test_debug_text_covers_every_directory(self):
        apps.scan(force=True)
        lines = apps.debug_text()
        self.assertTrue(lines)
        joined = "\n".join(lines)
        self.assertIn("/usr/share/applications", joined)
        self.assertIn("مقبولة", joined)

    def test_no_duplicate_names(self):
        found = apps.scan(force=True)
        names = [(a.name or "").strip().lower() for a in found]
        self.assertEqual(len(names), len(set(names)),
                         "فيه تطبيقات مكررة بنفس الاسم")


class TestSizeAndVersionSources(unittest.TestCase):
    """مصادر بديلة للحجم والإصدار لما الحزمة مش معروفة."""

    def test_parse_size_units(self):
        self.assertEqual(apps.parse_size("1 KB"), 1024)
        self.assertEqual(apps.parse_size("1.5 MB"), int(1.5 * 1024 ** 2))
        self.assertEqual(apps.parse_size("2 GB"), 2 * 1024 ** 3)
        self.assertIsNone(apps.parse_size(""))

    def test_snap_name_from_exec(self):
        self.assertEqual(
            apps.snap_name_from_exec("/snap/firefox/1234/usr/bin/firefox %u"),
            "firefox")
        self.assertEqual(
            apps.snap_name_from_exec("env X=1 /snap/bin/snap run code"), "code")
        self.assertEqual(apps.snap_name_from_exec("/usr/bin/gedit %U"), "")

    def test_flatpak_id_from_exec(self):
        self.assertEqual(
            apps.flatpak_id_from_exec("flatpak run --branch=stable org.gnome.Gedit"),
            "org.gnome.Gedit")
        self.assertEqual(
            apps.flatpak_id_from_exec("flatpak run org.telegram.desktop"), 
            "org.telegram.desktop")
        self.assertEqual(apps.flatpak_id_from_exec("/usr/bin/x"), "")

    def test_parse_snap_list(self):
        text = ("Name     Version   Rev    Tracking\n"
                "firefox  120.0     1234   latest/stable\n")
        self.assertEqual(apps.parse_snap_list(text), {"firefox": "120.0"})

    def test_parse_snap_info_size(self):
        text = ("name: firefox\ninstalled: 120.0 (1234) 250MB\n")
        self.assertEqual(apps.parse_snap_info(text), 250 * 1024 ** 2)

    def test_parse_flatpak_list(self):
        text = "org.gnome.Gedit\t44.1\t12.3 MB\n"
        self.assertEqual(apps.parse_flatpak_list(text),
                         {"org.gnome.Gedit": ("44.1", 12897484)})

    def test_exec_file_size(self):
        self.assertGreater(apps.exec_file_size("/bin/sh") or 0, 0)
        self.assertIsNone(apps.exec_file_size(""))
        self.assertIsNone(apps.exec_file_size("no-such-command-xyz %U"))

    def test_unknown_version_is_explicit(self):
        """لو مفيش أي مصدر: «غير معروف» مش سايبها فاضية."""
        import os
        import shutil
        import tempfile
        root = tempfile.mkdtemp(prefix="khaled-unk-")
        try:
            folder = os.path.join(root, "apps")
            os.makedirs(folder)
            with open(os.path.join(folder, "weird.desktop"), "w",
                      encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\n"
                        "Name=برنامج غريب\nExec=/no/such/binary --flag\n")
            old = apps.APP_DIRS
            apps.APP_DIRS = ((folder, "يدوي"),)
            apps.USER_DIRS = ()
            try:
                found = apps.scan(show_hidden=False)
            finally:
                apps.APP_DIRS = old
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].version, "غير معروف")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
