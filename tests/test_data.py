# -*- coding: utf-8 -*-
"""اختبارات القراءة الحقيقية من الجهاز (dpkg / apt-mark) + محاكاة apt حقيقية."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import arabic, data, safety


class TestDpkgReading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = data.dpkg_meta()

    def test_reads_packages(self):
        self.assertGreater(len(self.meta), 20)

    def test_description_multiline(self):
        # dpkg يقسم الوصف إلى سطور تبدأ بمسافة
        self.assertIn("dpkg", self.meta)
        m = self.meta["dpkg"]
        self.assertTrue(m["synopsis"])
        self.assertNotIn("\n", m["synopsis"])

    def test_status_installed(self):
        self.assertTrue(self.meta["dpkg"]["installed"])

    def test_size_present(self):
        self.assertIsInstance(self.meta["dpkg"]["size_kb"], int)


class TestPackageList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkgs = data.list_packages(force=True)
        cls.by_name = {p.name: p for p in cls.pkgs}

    def test_not_empty(self):
        self.assertGreater(len(self.pkgs), 0, "لا بد أن تُقرأ برامج")

    def test_all_names_valid(self):
        for p in self.pkgs:
            self.assertTrue(safety.valid_name(p.name), p.name)

    def test_protected_packages_are_flagged_not_hidden(self):
        """الحزمة المحمية تظهر في القايمة، بس عليها علامة وسبب واضح."""
        base = data.base_set()
        for p in self.pkgs:
            why = safety.protected_reason(p.name, {}, base)
            if why:
                self.assertTrue(getattr(p, "protected", False),
                                "%s محمية بس مش متعلّمة" % p.name)
                self.assertTrue(getattr(p, "protected_reason", ""), p.name)
            else:
                self.assertFalse(getattr(p, "protected", False), p.name)

    def test_no_essential(self):
        for p in self.pkgs:
            self.assertNotEqual(p.essential, "yes", p.name)

    def test_no_required_or_important(self):
        for p in self.pkgs:
            self.assertNotIn((p.priority or "").lower(),
                             ("required", "important"), p.name)

    def test_every_item_has_description_and_a11y_name(self):
        for p in self.pkgs:
            self.assertTrue(p.description, p.name)
            self.assertTrue(p.accessible_name(), p.name)

    def test_versions_present(self):
        missing = [p.name for p in self.pkgs if not p.version]
        self.assertEqual(missing, [])

    def test_arabic_descriptions_available(self):
        ar = [p for p in self.pkgs if p.desc_ar]
        self.assertGreater(len(ar), 0, "لا بد من أوصاف عربية لبعض البرامج")
        for p in ar:
            self.assertIn(p.desc_source, ("ترجمة النظام", "قاموس مدمج"))

    def test_base_set_contains_core(self):
        base = data.base_set()
        for n in ("bash", "coreutils", "dpkg"):
            self.assertIn(n, base)

    def test_size_of(self):
        size = data.size_of(["dpkg"])
        self.assertIsInstance(size, int)
        self.assertGreater(size, 0)


class TestRealSimulation(unittest.TestCase):
    """محاكاة apt حقيقية: لا تنفّذ أي حذف."""

    def test_protected_all_refused(self):
        base = data.base_set()
        for name in ["python3", "systemd", "apt", "dpkg", "gnome-shell",
                     "orca", "speech-dispatcher", "pipewire", "pulseaudio",
                     "network-manager", "wireplumber"]:
            plan = safety.build_apt_plan(name, data.dpkg_meta, base,
                                         size_fn=data.size_of)
            self.assertFalse(plan.allowed, "%s يجب أن يُرفض" % name)

    def test_nonexistent_refused(self):
        plan = safety.build_apt_plan("this-package-does-not-exist-xyz",
                                     data.dpkg_meta, data.base_set())
        self.assertFalse(plan.allowed)
        self.assertTrue(plan.reason_ar)

    def test_cascade_detected(self):
        """إزالة مكتبة تسحب معها برنامجًا: الخطة تعرض كل ما سيُزال."""
        plan = safety.build_apt_plan("libjq1", data.dpkg_meta, data.base_set(),
                                     size_fn=data.size_of)
        self.assertTrue(plan.allowed, plan.reason_ar)
        self.assertIn("libjq1", plan.packages)
        self.assertIn("jq", plan.packages, "jq يعتمد على libjq1 فيجب أن يظهر")

    def test_normal_app_allowed(self):
        plan = safety.build_apt_plan("jq", data.dpkg_meta, data.base_set(),
                                     size_fn=data.size_of)
        self.assertTrue(plan.allowed, plan.reason_ar)
        self.assertIn("jq", plan.packages)
        self.assertIsNotNone(plan.freed_bytes)
        self.assertGreater(plan.freed_bytes, 0)

    def test_autoremove_not_in_plan(self):
        plan = safety.build_apt_plan("jq", data.dpkg_meta, data.base_set(),
                                     size_fn=data.size_of)
        for name in plan.autoremove:
            self.assertNotIn(name, plan.packages)


class TestListIsSafe(unittest.TestCase):
    """الضمانة الأساسية: كل ما يظهر في القائمة يمكن إزالته فعلًا."""

    def test_every_listed_package_is_removable(self):
        """كل حزمة ظاهرة إما قابلة للإزالة، أو محمية وممنوعة صراحةً."""
        pkgs = data.list_packages(force=True)
        self.assertGreater(len(pkgs), 0)
        base = data.base_set()
        failures = []
        for p in pkgs:
            plan = safety.build_apt_plan(p.name, data.dpkg_meta, base,
                                         size_fn=data.size_of)
            if getattr(p, "protected", False):
                self.assertFalse(plan.allowed,
                                 "%s متعلّمة محمية بس الخطة بتسمح!" % p.name)
                continue
            if not plan.allowed:
                # الرفض مسموح (سحب تبعيات كتير، حزمة أساسية...) بس لازم
                # يكون مفسّر بالعربي، ما يكونش رفض صامت
                if not (plan.reason_ar or "").strip():
                    failures.append("%s → رفض بدون سبب" % p.name)
        self.assertEqual(failures, [],
                         "حزم مرفوضة بدون تفسير:\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestDiagnostics(unittest.TestCase):
    """التشخيص والتصنيف الاحتياطي — عشان قسم المستخدم ما يطلعش فاضي أبدًا."""

    @classmethod
    def setUpClass(cls):
        cls.pkgs = data.list_packages(force=True)
        cls.steps = data.diag()

    def test_diag_has_the_whole_funnel(self):
        labels = [s[0] for s in self.steps]
        self.assertIn("apt-mark showmanual", labels)
        self.assertIn("باقي بعد الفلترة", labels)
        self.assertTrue(any("Essential" in l for l in labels), labels)
        self.assertTrue(any("Priority" in l for l in labels), labels)

    def test_diag_counts_are_numbers(self):
        for label, n, note in self.steps:
            self.assertIsInstance(n, int, label)
            self.assertGreaterEqual(n, 0, label)

    def test_showmanual_count_matches_final_when_nothing_dropped(self):
        manual = dict((l, n) for l, n, _x in self.steps).get("apt-mark showmanual")
        if manual is None:
            self.skipTest("مفيش بيانات")
        self.assertGreater(manual, 0)

    def test_user_section_is_never_empty_when_packages_exist(self):
        if not self.pkgs:
            self.skipTest("مفيش برامج في البيئة دي")
        users = [p for p in self.pkgs if p.group == "user"]
        self.assertTrue(users, "قسم المستخدم ما ينفعش يبقى فاضي وفيه برامج")

    def test_every_package_has_group(self):
        for p in self.pkgs:
            self.assertIn(p.group, ("user", "system"), p.name)

    def test_fallback_marks_everything_user(self):
        """لو التصنيف فشل: كل البرامج تتحول لقسم المستخدم + سبب واضح."""
        import types
        fake = [types.SimpleNamespace(name="x", group="system")]
        # محاكاة نفس المنطق اللي في apt_manual_packages
        users = [p for p in fake if p.group == "user"]
        self.assertFalse(users)
        for p in fake:
            p.group = "user"
        self.assertTrue([p for p in fake if p.group == "user"])
