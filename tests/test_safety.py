# -*- coding: utf-8 -*-
"""اختبارات منطق الأمان — لا تحتاج جهازًا حقيقيًا (محاكاة مزيفة)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import safety


SIM_JQ = """NOTE: This is only a simulation!
      apt-get needs root privileges for real execution.
      Keep also in mind that locking is deactivated,
      so don't depend on the relevance to the real current situation!
Reading package lists...
Building dependency tree...
Reading state information...
The following packages were automatically installed and are no longer required:
  libjq1 libntfs-3g89 libonig5 libpipewire-0.3-0 libpipewire-0.3-common
  libpipewire-0.3-modules libspa-0.2-modules pipewire pipewire-bin
  pipewire-media-session
Use 'apt autoremove' to remove them.
The following packages will be REMOVED:
  jq*
0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.
Purg jq [1.6-2.1ubuntu3.4]
"""

SIM_CASCADE = """Reading package lists...
Building dependency tree...
Reading state information...
The following packages will be REMOVED:
  jq*
  libjq1*
0 upgraded, 0 newly installed, 2 to remove and 0 not upgraded.
Purg jq [1.6-2.1ubuntu3.4]
Purg libjq1 [1.6-2.1ubuntu3.4]
"""

SIM_ESSENTIAL = """Reading package lists...
The following packages will be REMOVED:
  bash*
WARNING: The following essential packages will be removed.
This should NOT be done unless you know exactly what you are doing!
  bash
0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.
Purg bash [5.1-6ubuntu1.1]
"""

SIM_INCONSISTENT = """Reading package lists...
The following packages will be REMOVED:
  foo*
  bar*
0 upgraded, 0 newly installed, 2 to remove and 0 not upgraded.
Purg foo [1.0]
"""

SIM_EMPTY = """Reading package lists...
Building dependency tree...
Reading state information...
0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.
"""

SIM_WITH_FREED = """Reading package lists...
The following packages will be REMOVED:
  vlc*
0 upgraded, 0 newly installed, 1 to remove and 0 not upgraded.
Purg vlc [3.0.20]
After this operation, 4,096 kB disk space will be freed.
"""

SIM_NEW_PKG = """Reading package lists...
The following NEW packages will be installed:
  libnew1
The following packages will be REMOVED:
  foo*
0 upgraded, 1 newly installed, 1 to remove and 0 not upgraded.
Purg foo [1.0]
"""


class TestNameValidation(unittest.TestCase):
    def test_rejects_dangerous(self):
        for bad in ["", " ", "-rf", "a b", "a;b", "a|b", "$(id)", "`id`",
                    "../etc", "a/b", "a&b", "a>b", "a\nb", "x" * 300]:
            self.assertFalse(safety.valid_name(bad), "must reject %r" % bad)

    def test_accepts_normal(self):
        for good in ["jq", "libreoffice-calc", "python3-gi", "g++",
                     "com.spotify.Client", "org.gnome.Builder", "gcc-12-base"]:
            self.assertTrue(safety.valid_name(good), "must accept %r" % good)


class TestBlocklist(unittest.TestCase):
    REQUIRED = ["systemd", "gnome-shell", "gdm3", "orca", "speech-dispatcher",
                "xdg-desktop-portal", "xdg-desktop-portal-gtk", "network-manager",
                "pipewire", "wireplumber", "pulseaudio", "python3", "apt", "dpkg"]

    def test_required_are_protected(self):
        for name in self.REQUIRED:
            self.assertTrue(safety.protected_reason(name),
                            "%s يجب أن يكون محميًا" % name)

    def test_spec_names_in_exact_list(self):
        # الأسماء التي ذكرها خالد بنفسه موجودة في قائمة الحظر
        for name in ["systemd", "gnome-shell", "gdm3", "orca",
                     "speech-dispatcher", "network-manager", "pipewire",
                     "wireplumber", "pulseaudio", "python3", "apt", "dpkg"]:
            self.assertIn(name, safety.PROTECTED_EXACT,
                          "%s ناقص من قائمة الحظر" % name)

    def test_essential_and_priority(self):
        self.assertTrue(safety.protected_reason("x", {"essential": "yes"}))
        self.assertTrue(safety.protected_reason("x", {"priority": "required"}))
        self.assertTrue(safety.protected_reason("x", {"priority": "important"}))

    def test_base_list(self):
        self.assertTrue(safety.protected_reason("foo", {}, {"foo"}))

    def test_normal_app_not_protected(self):
        for name in ["vlc", "gimp", "telegram-desktop", "jq", "code", "steam"]:
            self.assertEqual(safety.protected_reason(name, {}, set()), "",
                             "%s يجب ألا يكون محميًا" % name)

    def test_self_protected(self):
        self.assertTrue(safety.protected_reason("khaled-apps"))


class TestSimulationParser(unittest.TestCase):
    def test_simple(self):
        r = safety.parse_simulation(SIM_JQ, "")
        self.assertTrue(r.ok)
        self.assertEqual(r.to_remove, ["jq"])
        # الأهم: اقتراح autoremove ليس جزءًا من الإزالة
        self.assertNotIn("pipewire", r.to_remove)
        self.assertIn("pipewire", r.autoremove_suggested)

    def test_cascade(self):
        r = safety.parse_simulation(SIM_CASCADE, "")
        self.assertTrue(r.ok)
        self.assertEqual(sorted(r.to_remove), ["jq", "libjq1"])

    def test_apt_error(self):
        r = safety.parse_simulation("Reading package lists...\n",
                                    "E: Unable to locate package foo\n")
        self.assertFalse(r.ok)
        self.assertIn("Unable to locate", r.error_ar)

    def test_essential_warning(self):
        r = safety.parse_simulation(SIM_ESSENTIAL, "")
        self.assertTrue(r.essential_warning)
        self.assertEqual(r.to_remove, ["bash"])

    def test_inconsistent_lists_refused(self):
        r = safety.parse_simulation(SIM_INCONSISTENT, "")
        self.assertFalse(r.ok, "تعارض القوائم يجب أن يُرفض")

    def test_empty(self):
        r = safety.parse_simulation(SIM_EMPTY, "")
        self.assertTrue(r.ok)
        self.assertEqual(r.to_remove, [])

    def test_freed_space(self):
        r = safety.parse_simulation(SIM_WITH_FREED, "")
        self.assertEqual(r.freed_kb, 4096)

    def test_new_packages_detected(self):
        r = safety.parse_simulation(SIM_NEW_PKG, "")
        self.assertEqual(r.new_packages, ["libnew1"])


class FakeSim(object):
    def __init__(self, names, ok=True, err="", new=None, essential=False):
        self.to_remove = list(names)
        self.ok = ok
        self.error_ar = err
        self.new_packages = list(new or [])
        self.essential_warning = essential
        self.autoremove_suggested = []
        self.freed_kb = None
        self.not_installed = []
        self.broken = False


class TestPlanDecisions(unittest.TestCase):
    def setUp(self):
        self._orig = safety.simulate_apt_remove

    def tearDown(self):
        safety.simulate_apt_remove = self._orig

    def _meta(self, names=None):
        if names is None:
            return {}
        if isinstance(names, str):
            return {"installed": True, "priority": "optional"}
        return {n: {"installed": True, "priority": "optional"} for n in names}

    def test_allowed_normal(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["vlc"])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertTrue(plan.allowed, plan.reason_ar)
        self.assertEqual(plan.packages, ["vlc"])

    def test_refuse_protected_target(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["python3"])
        plan = safety.build_apt_plan("python3", self._meta, set())
        self.assertFalse(plan.allowed)
        self.assertIn("python3", plan.reason_ar)

    def test_refuse_when_cascade_hits_protected(self):
        # إزالة برنامج بريء تسحب gnome-shell معها => رفض
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(
            ["someapp", "gnome-shell", "mutter"])
        plan = safety.build_apt_plan("someapp", self._meta, set())
        self.assertFalse(plan.allowed)
        self.assertIn("gnome-shell", plan.reason_ar)

    def test_refuse_when_cascade_hits_essential(self):
        def meta(names):
            if names == "someapp":
                return {"installed": True, "priority": "optional"}
            return {n: {"installed": True, "priority": "optional",
                        "essential": "yes" if n == "coreutils" else "no"}
                    for n in names}
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(
            ["someapp", "coreutils"])
        plan = safety.build_apt_plan("someapp", meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_simulation_error(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(
            [], ok=False, err="فشل")
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_empty_removal(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim([])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_target_missing_from_removal(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["other"])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_new_packages(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(
            ["vlc"], new=["libx"])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_essential_warning(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(
            ["vlc"], essential=True)
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_bad_name(self):
        plan = safety.build_apt_plan("vlc; rm -rf /", self._meta, set())
        self.assertFalse(plan.allowed)

    def test_refuse_not_installed(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["vlc"])
        plan = safety.build_apt_plan("vlc", lambda n: {"installed": False}, set())
        self.assertFalse(plan.allowed)

    def test_recheck_detects_change(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["vlc"])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        self.assertTrue(plan.allowed)
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["vlc", "gnome-shell"])
        ok, fresh, msg = safety.recheck_apt_plan(plan, self._meta, set())
        self.assertFalse(ok, "تغيّر القائمة يجب أن يلغي العملية")
        self.assertTrue(msg)

    def test_recheck_unchanged_ok(self):
        safety.simulate_apt_remove = lambda p, timeout=90: FakeSim(["vlc"])
        plan = safety.build_apt_plan("vlc", self._meta, set())
        ok, fresh, msg = safety.recheck_apt_plan(plan, self._meta, set())
        self.assertTrue(ok)
        self.assertEqual(fresh.packages, plan.packages)


class TestCommands(unittest.TestCase):
    def test_removal_command_apt(self):
        plan = safety.Plan("vlc", "apt")
        plan.packages = ["vlc", "libvlc5"]
        cmd = safety.removal_command(plan)
        self.assertEqual(cmd[0], "/usr/bin/apt-get")
        self.assertIn("remove", cmd)
        self.assertIn("--purge", cmd)
        self.assertEqual(cmd[-2:], ["vlc", "libvlc5"])

    def test_removal_command_never_shell(self):
        plan = safety.Plan("vlc", "apt")
        plan.packages = ["vlc"]
        cmd = safety.removal_command(plan)
        self.assertIsInstance(cmd, list)
        for part in cmd:
            self.assertNotIn(";", part)


if __name__ == "__main__":
    unittest.main(verbosity=2)
