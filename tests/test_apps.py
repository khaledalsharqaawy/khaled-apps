# -*- coding: utf-8 -*-
"""اختبارات مسح ملفات .desktop: الفلترة، الدمج، الحزمة المالكة، والإحصاءات.

    python3 -m unittest tests.test_apps
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import apps, arabic  # noqa: E402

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


class TestOwnersFromLists(unittest.TestCase):
    """الحزمة المالكة من ملفات .list — من غير dpkg، وبنفس نتيجة dpkg -S."""

    def setUp(self):
        self.info = tempfile.mkdtemp(prefix="khaled-info-")
        self.old_info = apps.DPKG_INFO_DIR
        self.old_run = apps.data.run
        apps.DPKG_INFO_DIR = self.info
        self.calls = []

    def tearDown(self):
        apps.DPKG_INFO_DIR = self.old_info
        apps.data.run = self.old_run
        shutil.rmtree(self.info, ignore_errors=True)

    def write_list(self, package, paths):
        with open(os.path.join(self.info, package + ".list"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(paths) + "\n")

    def fake_run(self, cmd, timeout=60):
        self.calls.append(cmd)
        if cmd[0] == "dpkg" and cmd[1] == "-S":
            return 0, "pkg-fallback: %s\n" % cmd[2], ""
        return 1, "", ""

    def test_reads_lists_without_calling_dpkg(self):
        apps.data.run = self.fake_run
        self.write_list("pkg-a", ["/usr/share/applications/a.desktop",
                                  "/usr/share/applications/b.desktop"])
        self.write_list("pkg-b:amd64", ["/usr/share/applications/c.desktop"])
        owners = apps._owners(["/usr/share/applications/a.desktop",
                               "/usr/share/applications/b.desktop",
                               "/usr/share/applications/c.desktop"])
        self.assertEqual(owners, {"/usr/share/applications/a.desktop": "pkg-a",
                                  "/usr/share/applications/b.desktop": "pkg-a",
                                  "/usr/share/applications/c.desktop":
                                      "pkg-b:amd64"})
        self.assertEqual(self.calls, [])

    def test_missing_path_falls_back_to_dpkg(self):
        apps.data.run = self.fake_run
        self.write_list("pkg-a", ["/usr/share/applications/a.desktop"])
        owners = apps._owners(["/usr/share/applications/a.desktop",
                               "/usr/share/applications/local.desktop"])
        self.assertEqual(owners["/usr/share/applications/a.desktop"], "pkg-a")
        self.assertEqual(owners["/usr/share/applications/local.desktop"],
                         "pkg-fallback")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2:], ["/usr/share/applications/local.desktop"])

    def test_unreadable_folder_falls_back_to_dpkg(self):
        apps.data.run = self.fake_run
        apps.DPKG_INFO_DIR = os.path.join(self.info, "مش-موجود")
        owners = apps._owners(["/usr/share/applications/a.desktop"])
        self.assertEqual(owners, {"/usr/share/applications/a.desktop":
                                  "pkg-fallback"})
        self.assertEqual(len(self.calls), 1)
        self.assertIn("dpkg -S", apps.debug_timing().get("owners_how", ""))

    def test_new_package_shows_up_immediately(self):
        """مفيش كاش: ملف .list جديد بيبان من أول نداء بعد كده."""
        apps.data.run = self.fake_run
        path = "/usr/share/applications/new.desktop"
        self.assertEqual(apps._owners([path]), {path: "pkg-fallback"})
        self.write_list("pkg-new", [path])
        self.assertEqual(apps._owners([path]), {path: "pkg-new"})

    def test_one_dpkg_query_call_for_the_whole_list(self):
        """بيانات كل الحزم بنداء dpkg-query واحد، مش نداء لكل برنامج."""
        root = tempfile.mkdtemp(prefix="khaled-batch-")
        old_app = apps.APP_DIRS
        old_user = apps.USER_DIRS
        old_base = apps.data.base_set
        apps.data.base_set = lambda force=False: set()
        try:
            folder = os.path.join(root, "apps")
            os.makedirs(folder)
            paths = []
            for i in range(5):
                path = write_entry(folder, "app%d.desktop" % i,
                                   name="برنامج %d" % i)
                paths.append(path)
            self.write_list("pkg-a", paths)
            apps.APP_DIRS = ((folder, "apt"),)
            apps.USER_DIRS = ()

            def run(cmd, timeout=60):
                self.calls.append(cmd)
                if cmd[0] == "dpkg-query" and len(cmd) > 3:
                    rows = []
                    for name in cmd[3:]:
                        rows.append("%s\t1.0\t100\toptional\tno\tutils"
                                    "\tamd64\tii \tوصف\n" % name)
                    return 0, "".join(rows), ""
                return 1, "", ""

            apps.data.run = run
            found = apps.scan()
            queries = [c for c in self.calls
                       if c[0] == "dpkg-query" and len(c) > 3]
            self.assertEqual(len(found), 5)
            self.assertEqual(len(queries), 1)
            self.assertEqual(found[0].version, "1.0")
            self.assertEqual(found[0].size_bytes, 100 * 1024)
            self.assertEqual(found[0].package, "pkg-a")
        finally:
            apps.APP_DIRS = old_app
            apps.USER_DIRS = old_user
            apps.data.base_set = old_base
            shutil.rmtree(root, ignore_errors=True)


class TestSnapAndFlatpakFastPaths(unittest.TestCase):
    """snap/flatpak: قياس منفصل، وأحجام snap من ملفاتها بدل snap info."""

    SNAP_LIST = (
        "Name     Version   Rev    Tracking       Publisher   Notes\n"
        "firefox  120.0     1234   latest/stable  mozilla✓    -\n"
        "vlc      3.0.20    5678   latest/stable  videolan✓   -\n"
    )
    SNAP_INFO = ("name: firefox\ntracking: latest/stable\n"
                 "installed: 250 MB (250000000 bytes)\n")

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="khaled-snap-")
        self.snaps_dir = os.path.join(self.root, "snaps")
        os.makedirs(self.snaps_dir)
        self.old_snaps = apps.SNAP_SNAPS_DIR
        self.old_run = apps.data.run
        self.old_which = apps.shutil.which
        self.old_app = apps.APP_DIRS
        self.old_user = apps.USER_DIRS
        self.old_flatpak_dirs = apps.FLATPAK_APP_DIRS
        apps.FLATPAK_APP_DIRS = (os.path.join(self.root, "flatpak", "app"),)
        apps.SNAP_SNAPS_DIR = self.snaps_dir
        self.calls = []
        self.info_delay = 0.0
        self.info_size = self.SNAP_INFO

        def fake_run(cmd, timeout=60):
            self.calls.append(cmd)
            if cmd[0] == "snap" and cmd[1] == "list":
                return 0, self.SNAP_LIST, ""
            if cmd[0] == "snap" and cmd[1] == "info":
                if self.info_delay:
                    import time as _t
                    _t.sleep(self.info_delay)
                return (0, self.info_size, "") if self.info_size else (1, "", "no")
            if cmd[0] == "flatpak":
                return 0, "org.gnome.Gedit\t44.1\t12.3 MB\n", ""
            return 1, "", ""

        def fake_which(name):
            if name in ("snap", "flatpak"):
                return "/usr/bin/" + name
            return self.old_which(name)

        apps.data.run = fake_run
        apps.shutil.which = fake_which

    def tearDown(self):
        apps.SNAP_SNAPS_DIR = self.old_snaps
        apps.FLATPAK_APP_DIRS = self.old_flatpak_dirs
        apps.data.run = self.old_run
        apps.shutil.which = self.old_which
        apps.APP_DIRS = self.old_app
        apps.USER_DIRS = self.old_user
        shutil.rmtree(self.root, ignore_errors=True)

    def snap_app(self, name="firefox"):
        folder = os.path.join(self.root, "apps-" + name)
        write_entry(folder, name + ".desktop",
                    name="تطبيق " + name, exec="snap run %s %%U" % name)
        apps.APP_DIRS = ((folder, "snap"),)
        apps.USER_DIRS = ()

    def info_calls(self):
        return [c for c in self.calls if c[0] == "snap" and c[1] == "info"]

    def test_size_from_installed_snap_file_without_snap_info(self):
        """الحجم من ملف .snap المسطّب: مفيش ولا نداء snap info."""
        self.snap_app("firefox")
        with open(os.path.join(self.snaps_dir, "firefox_1234.snap"), "wb") as f:
            f.write(b"x" * 4096)
        found = apps.scan()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].package, "firefox")
        self.assertEqual(found[0].version, "120.0")
        self.assertEqual(found[0].size_bytes, 4096)
        self.assertEqual(self.info_calls(), [])
        self.assertEqual(apps.debug_timing().get("snap_from_file"), 1)

    def test_missing_snap_file_defers_size_to_details(self):
        """ملف الـsnap مش موجود: الفتحة ماتستناش، والحجم بيتقاس عند الطلب بس."""
        self.snap_app("firefox")
        found = apps.scan()
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].size_bytes)
        self.assertTrue(found[0].size_pending)
        self.assertEqual(self.info_calls(), [])
        size = apps.compute_size(found[0])
        self.assertEqual(size, 250 * 1024 ** 2)
        self.assertEqual(len(self.info_calls()), 1)
        self.assertFalse(found[0].size_pending)

    def test_snap_info_budget_stops_after_first_slow_call(self):
        """لو snap info بطيء: نداء واحد بس، والباقي بيتخطى بدل ما يعلّق."""
        self.info_delay = 0.05
        folder = os.path.join(self.root, "apps-many")
        for name in ("firefox", "vlc", "code", "slack"):
            write_entry(folder, name + ".desktop", name="تطبيق " + name,
                        exec="snap run %s" % name)
        apps.APP_DIRS = ((folder, "snap"),)
        apps.USER_DIRS = ()
        started = time.time()
        found = apps.scan()
        spent = time.time() - started
        self.assertEqual(len(found), 4)
        self.assertLessEqual(len(self.info_calls()), apps.SNAP_INFO_MAX_CALLS)
        self.assertLess(spent, 1.0)

    def flatpak_app(self, app_id="org.gnome.Gedit", version="44.1"):
        base = apps.FLATPAK_APP_DIRS[0]
        deploy = os.path.join(base, app_id, "current", "active")
        os.makedirs(deploy, exist_ok=True)
        with open(os.path.join(deploy, "metadata"), "w", encoding="utf-8") as f:
            f.write("[Application]\nname=%s\nversion=%s\n" % (app_id, version))
        folder = os.path.join(self.root, "apps-fp")
        write_entry(folder, app_id + ".desktop", name="تطبيق flatpak",
                    exec="flatpak run %s" % app_id)
        apps.APP_DIRS = ((folder, "flatpak"),)
        apps.USER_DIRS = ()

    def test_flatpak_version_from_files_and_size_from_list(self):
        """النسخة من ملف metadata (فوري)، والحجم من flatpak list لو رجع."""
        self.flatpak_app()
        found = apps.scan()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].package, "org.gnome.Gedit")
        self.assertEqual(found[0].version, "44.1")
        self.assertEqual(found[0].size_bytes, 12897484)
        timing = apps.debug_timing()
        self.assertIn("flatpak_files", timing)
        self.assertIn("flatpak_list", timing)

    def test_no_flatpak_call_when_nothing_installed(self):
        """مفيش تطبيقات flatpak: مفيش ولا نداء flatpak خالص."""
        folder = os.path.join(self.root, "apps-fp2")
        write_entry(folder, "org.gnome.Gedit.desktop", name="Gedit",
                    exec="flatpak run org.gnome.Gedit")
        apps.APP_DIRS = ((folder, "flatpak"),)
        apps.USER_DIRS = ()
        apps.scan()
        self.assertEqual([c for c in self.calls if c[0] == "flatpak"], [])

    def test_new_snap_shows_up_on_next_scan(self):
        """snap يتسطّب بعدين: الكاش بيتفضّى مع كل مسح."""
        self.snap_app("firefox")
        with open(os.path.join(self.snaps_dir, "firefox_1234.snap"), "wb") as f:
            f.write(b"x" * 100)
        self.assertEqual(len(apps.scan()), 1)
        with open(os.path.join(self.snaps_dir, "firefox_1234.snap"), "wb") as f:
            f.write(b"x" * 999)
        again = apps.scan()
        self.assertEqual(again[0].size_bytes, 999)


class TestDeferredSize(unittest.TestCase):
    """الحجم مؤجل: القايمة تظهر فورًا، والحجم يتقاس عند الطلب ويتحفظ في كاش."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="khaled-size-")
        self.old_app = apps.APP_DIRS
        self.old_user = apps.USER_DIRS
        self.old_run = apps.data.run
        self.old_info = apps.DPKG_INFO_DIR
        self.old_cache = apps._SIZE_CACHE
        self.old_home = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = os.path.join(self.root, "data")
        apps._SIZE_CACHE = {"loaded": False, "data": {}}
        self.calls = []

        def fake_run(cmd, timeout=60):
            self.calls.append(cmd)
            return 1, "", ""

        apps.data.run = fake_run

    def tearDown(self):
        apps.APP_DIRS = self.old_app
        apps.USER_DIRS = self.old_user
        apps.data.run = self.old_run
        apps.DPKG_INFO_DIR = self.old_info
        apps._SIZE_CACHE = self.old_cache
        if self.old_home is None:
            os.environ.pop("XDG_DATA_HOME", None)
        else:
            os.environ["XDG_DATA_HOME"] = self.old_home
        shutil.rmtree(self.root, ignore_errors=True)

    def user_app(self, name="برنامج جديد", exec_="/bin/true"):
        """ملف .desktop في مجلد تطبيقات المستخدم — زي أي برنامج بيتسطّب."""
        folder = os.path.join(self.root, "user-applications")
        path = write_entry(folder, "newapp.desktop", name=name, exec=exec_)
        apps.APP_DIRS = ()
        apps.USER_DIRS = ((folder, "يدوي"),)
        return path

    def test_new_app_appears_on_first_open_with_unknown_size(self):
        """شرط خالد: أي برنامج يتسطّب يظهر في أول فتحة، ولو حجمه لسه ماتقاسش."""
        self.user_app()
        found = apps.scan()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].name, "برنامج جديد")
        self.assertIsNone(found[0].size_bytes)
        self.assertTrue(found[0].size_pending)
        self.assertEqual(arabic.format_size(found[0].size_bytes), "غير معروف")
        # مفيش أي حاجة بطيئة: لا du، لا snap info، ولا stat لحجم الـExec.
        # وdpkg -S بيتنده مرة واحدة بالكتير (نداء واحد لكل المسارات، مش لكل برنامج).
        self.assertEqual([c for c in self.calls
                          if c[0] in ("du", "snap", "flatpak")], [])
        self.assertLessEqual(
            len([c for c in self.calls if c[:2] == ["dpkg", "-S"]]), 1)

    def test_size_computed_on_demand_then_cached(self):
        self.user_app(exec_="/bin/true")
        app = apps.scan()[0]
        self.assertIsNone(app.size_bytes)
        size = apps.compute_size(app)
        self.assertGreater(size or 0, 0)
        self.assertEqual(app.size_bytes, size)
        self.assertFalse(app.size_pending)
        # فتحة تانية من غير ذاكرة: الحجم جاي من الكاش
        apps._SIZE_CACHE = {"loaded": False, "data": {}}
        again = apps.scan()[0]
        self.assertEqual(again.size_bytes, size)
        self.assertFalse(again.size_pending)

    def test_scan_never_runs_du(self):
        """حزمة من غير Installed-Size: الفتحة ما تشغّلش du (اللي كان بياخد ثواني)."""
        folder = os.path.join(self.root, "apps-pkg")
        path = write_entry(folder, "pkgapp.desktop", name="برنامج حزمة",
                           exec="/bin/true")
        info_dir = os.path.join(self.root, "info")
        os.makedirs(info_dir)
        with open(os.path.join(info_dir, "pkg-x.list"), "w") as handle:
            handle.write(path + "\n")
        apps.APP_DIRS = ((folder, "apt"),)
        apps.USER_DIRS = ()
        apps.DPKG_INFO_DIR = info_dir
        old_base = apps.data.base_set
        apps.data.base_set = lambda force=False: set()

        def fake_run(cmd, timeout=60):
            self.calls.append(cmd)
            if cmd[0] == "dpkg-query" and len(cmd) > 3:
                return 0, ("pkg-x\t1.0\t\toptional\tno\tutils\tamd64"
                           "\tii \tوصف\n"), ""
            return 1, "", ""

        apps.data.run = fake_run
        try:
            found = apps.scan()
        finally:
            apps.data.base_set = old_base
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0].size_bytes)
        self.assertTrue(found[0].size_pending)
        self.assertEqual([c for c in self.calls if c[0] == "du"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
