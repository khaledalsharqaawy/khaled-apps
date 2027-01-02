# -*- coding: utf-8 -*-
"""exec_util.py — تنفيذ الإزالة بصلاحيات المدير (pkexec أو sudo في طرفية)."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import time

from . import safety

TERMINALS = [
    ("ptyxis", ["--", "bash"]),
    ("kgx", ["--", "bash"]),
    ("gnome-terminal", ["--", "bash"]),
    ("xfce4-terminal", ["-x", "bash"]),
    ("konsole", ["-e", "bash"]),
    ("mate-terminal", ["-x", "bash"]),
    ("tilix", ["-e", "bash"]),
    ("lxterminal", ["-e", "bash"]),
    ("xterm", ["-e", "bash"]),
]


def is_root():
    try:
        return os.geteuid() == 0
    except AttributeError:  # pragma: no cover
        return False


def pkexec_path():
    return shutil.which("pkexec") or ("/usr/bin/pkexec"
                                      if os.path.exists("/usr/bin/pkexec") else None)


def privilege_mode():
    """'root' لو نعمل كمدير، أو 'pkexec'، أو 'none'."""
    if is_root():
        return "root"
    if pkexec_path():
        return "pkexec"
    return "none"


def _resolve(argv):
    """يستبدل اسم البرنامج بمساره الكامل (pkexec يحتاجه)."""
    exe = shutil.which(argv[0]) or argv[0]
    return [exe] + list(argv[1:])


def _summarize_output(text, limit=1200):
    text = (text or "").strip()
    if len(text) > limit:
        text = "…" + text[-limit:]
    return text


def execute_plan(plan):
    """ينفّذ خطة إزالة معتمدة.

    يُرجع dict: {status, message_ar, output, needs_terminal}
      status: 'ok' | 'failed' | 'cancelled' | 'terminal'
    """
    if not plan or not plan.allowed:
        return {"status": "failed", "message_ar": "الخطة غير معتمدة.", "output": ""}

    argv = _resolve(safety.removal_command(plan))
    mode = privilege_mode()

    if not getattr(plan, "needs_root", True):
        # ملف في مجلدك إنت (زي ~/.local/share/applications) — مفيش داعي لصلاحيات
        cmd = argv
    elif mode == "root":
        cmd = argv
    elif mode == "pkexec":
        cmd = [pkexec_path()] + argv
    else:
        return {
            "status": "terminal", "needs_terminal": True, "output": "",
            "message_ar": ("pkexec غير مثبّت على جهازك، سأفتح طرفية لتأكيد كلمة المرور "
                           "وتنفيذ الإزالة."),
            "fallback_argv": argv,
        }

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return {"status": "failed", "output": "",
                "message_ar": "العملية أخذت وقتًا طويلًا جدًا وأُوقفت."}
    except FileNotFoundError:
        return {"status": "terminal", "needs_terminal": True, "output": "",
                "message_ar": "لم أجد أداة الصلاحيات، سأفتح طرفية.",
                "fallback_argv": argv}

    out = _summarize_output((p.stdout or "") + ("\n" + p.stderr if p.stderr else ""))

    if p.returncode == 0:
        return {"status": "ok", "output": out,
                "message_ar": "تمت الإزالة بنجاح."}

    if p.returncode in (126, 127) or "No authentication agent" in (p.stderr or "") \
            or "Not authorized" in (p.stderr or ""):
        return {
            "status": "terminal", "needs_terminal": True, "output": out,
            "message_ar": ("لم يتمكن pkexec من الحصول على الصلاحيات. "
                           "سأفتح طرفية لتأكيد كلمة المرور هناك."),
            "fallback_argv": argv,
        }

    return {"status": "failed", "output": out,
            "message_ar": "فشلت الإزالة (رمز الخروج %d)." % p.returncode}


def make_terminal_script(argv, title_ar):
    """يكتب سكربتًا يعرض الأمر وينفّذه بـsudo ثم ينتظر."""
    safe = " ".join(shlex.quote(a) for a in argv)
    fd, path = tempfile.mkstemp(prefix="khaled-apps-", suffix=".sh")
    with os.fdopen(fd, "w") as f:
        f.write("#!/bin/sh\n")
        f.write("clear 2>/dev/null\n")
        f.write("echo '=== %s ==='\n" % title_ar.replace("'", ""))
        f.write("echo\n")
        f.write("echo 'الأمر:' %s\n" % shlex.quote(safe))
        f.write("echo\n")
        f.write("sudo -k; sudo %s\n" % safe)
        f.write("rc=$?\n")
        f.write("echo\n")
        f.write("if [ $rc -eq 0 ]; then echo 'تمت الإزالة بنجاح.'; "
                "else echo \"فشلت الإزالة (رمز $rc).\"; fi\n")
        f.write("echo\n")
        f.write("printf 'اضغط Enter للإغلاق...'\n")
        f.write("read _\n")
    os.chmod(path, 0o700)
    return path


def launch_in_terminal(argv, title_ar="إزالة برنامج"):
    """يفتح طرفية وينفّذ الإزالة بـsudo. يُرجع (نجح؟، رسالة)."""
    script = make_terminal_script(argv, title_ar)
    for name, args in TERMINALS:
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            subprocess.Popen([exe] + args + [script],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             start_new_session=True)
            time.sleep(0.4)
            return True, ("فتحت طرفية لإتمام الإزالة. أكمل تأكيد كلمة المرور هناك، "
                          "ثم اضغط «تحديث القائمة» هنا.")
        except Exception:
            continue
    try:
        os.unlink(script)
    except Exception:
        pass
    return False, ("لم أجد طرفية على جهازك لإتمام الإزالة بصلاحيات المدير. "
                   "نفّذ الأمر يدويًا:\n" + " ".join(shlex.quote(a) for a in argv))


def cleanup_temp_scripts(max_age=3600):
    """ينظّف سكربتات الطرفية القديمة."""
    d = tempfile.gettempdir()
    now = time.time()
    try:
        for n in os.listdir(d):
            if n.startswith("khaled-apps-") and n.endswith(".sh"):
                p = os.path.join(d, n)
                try:
                    if now - os.path.getmtime(p) > max_age:
                        os.unlink(p)
                except OSError:
                    pass
    except Exception:
        pass
