# -*- coding: utf-8 -*-
"""اختبارات التنفيذ: بناء الأمر الصحيح، pkexec، والرجوع إلى الطرفية.

لا يُنفَّذ أي أمر حقيقي هنا — subprocess مزيّف بالكامل.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khaled_apps import exec_util, safety  # noqa: E402


def make_plan(kind="apt", packages=("vlc",)):
    plan = safety.Plan(packages[0], kind)
    plan.packages = list(packages)
    plan.allowed = True
    return plan


class TestExecutePlan(unittest.TestCase):
    def test_root_runs_apt_directly(self):
        with mock.patch.object(exec_util, "is_root", return_value=True), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="done", stderr="")
            res = exec_util.execute_plan(make_plan())
        self.assertEqual(res["status"], "ok")
        argv = run.call_args[0][0]
        self.assertTrue(argv[0].endswith("apt-get"), argv[0])
        self.assertIn("remove", argv)
        self.assertIn("--purge", argv)
        self.assertIn("vlc", argv)
        self.assertNotIn("pkexec", " ".join(argv))

    def test_pkexec_wraps_command(self):
        with mock.patch.object(exec_util, "is_root", return_value=False), \
                mock.patch.object(exec_util, "pkexec_path",
                                  return_value="/usr/bin/pkexec"), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            res = exec_util.execute_plan(make_plan())
        self.assertEqual(res["status"], "ok")
        argv = run.call_args[0][0]
        self.assertEqual(argv[0], "/usr/bin/pkexec")
        self.assertTrue(argv[1].endswith("apt-get"))

    def test_auth_denied_falls_back_to_terminal(self):
        with mock.patch.object(exec_util, "is_root", return_value=False), \
                mock.patch.object(exec_util, "pkexec_path",
                                  return_value="/usr/bin/pkexec"), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=126, stdout="",
                                         stderr="Error executing command as another user")
            res = exec_util.execute_plan(make_plan())
        self.assertEqual(res["status"], "terminal")
        self.assertTrue(res.get("needs_terminal"))
        self.assertIn("fallback_argv", res)
        self.assertIn("vlc", res["fallback_argv"])

    def test_no_pkexec_goes_to_terminal(self):
        with mock.patch.object(exec_util, "is_root", return_value=False), \
                mock.patch.object(exec_util, "pkexec_path", return_value=None):
            res = exec_util.execute_plan(make_plan())
        self.assertEqual(res["status"], "terminal")
        self.assertIn("vlc", res["fallback_argv"])

    def test_real_failure_reported(self):
        with mock.patch.object(exec_util, "is_root", return_value=True), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=100, stdout="",
                                         stderr="E: Unable to locate package")
            res = exec_util.execute_plan(make_plan())
        self.assertEqual(res["status"], "failed")
        self.assertIn("100", res["message_ar"])

    def test_refused_plan_never_executes(self):
        plan = make_plan()
        plan.allowed = False
        with mock.patch("subprocess.run") as run:
            res = exec_util.execute_plan(plan)
        self.assertEqual(res["status"], "failed")
        run.assert_not_called()

    def test_snap_and_flatpak_commands(self):
        with mock.patch.object(exec_util, "is_root", return_value=True), \
                mock.patch("subprocess.run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            exec_util.execute_plan(make_plan("snap", ("firefox",)))
            snap_argv = run.call_args[0][0]
            exec_util.execute_plan(make_plan("flatpak", ("org.gnome.Builder",)))
            flat_argv = run.call_args[0][0]
        self.assertTrue(snap_argv[0].endswith("snap"))
        self.assertIn("remove", snap_argv)
        self.assertTrue(flat_argv[0].endswith("flatpak"))
        self.assertIn("uninstall", flat_argv)

    def test_no_terminal_available_reports_command(self):
        with mock.patch.object(exec_util, "TERMINALS", []):
            ok, msg = exec_util.launch_in_terminal(
                ["/usr/bin/apt-get", "remove", "--purge", "-y", "vlc"], "إزالة vlc")
        self.assertFalse(ok)
        self.assertIn("apt-get", msg)

    def test_terminal_script_quotes_names(self):
        path = exec_util.make_terminal_script(
            ["/usr/bin/apt-get", "remove", "--purge", "-y", "vlc"], "إزالة vlc")
        try:
            with open(path) as f:
                body = f.read()
            self.assertIn("sudo", body)
            self.assertIn("apt-get", body)
            self.assertIn("vlc", body)
            self.assertTrue(body.startswith("#!/bin/sh"))
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
