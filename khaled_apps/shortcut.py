# -*- coding: utf-8 -*-
"""shortcut.py — اختصار كيبورد عام (GNOME) يفتح مدير البرامج من أي مكان.

يُسجَّل في gsettings تحت custom-keybindings باسم «مدير البرامج»،
ولا يسرق اختصارًا مستخدمًا قبل كده.
"""
from __future__ import annotations

import ast
import subprocess
import sys

MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
KEYBINDING_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
BINDING_PATH = ("/org/gnome/settings-daemon/plugins/media-keys/"
                "custom-keybindings/khaled-apps/")
BINDING = "<Control><Alt>a"
NAME = "مدير البرامج"
ALTERNATIVES = ("<Control><Alt>m", "<Super>a", "<Control><Alt>k")


def _run(args, timeout=10):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except FileNotFoundError:
        return 127, "", "gsettings غير مثبّت"
    except subprocess.TimeoutExpired:
        return 124, "", "انتهت المدة"
    except Exception as exc:  # pragma: no cover
        return 1, "", str(exc)


def available():
    rc, out, _err = _run(["gsettings", "list-keys", MEDIA_KEYS])
    if rc != 0 or "custom-keybindings" not in out.split():
        return False, "مخطط اختصارات GNOME غير موجود على الجهاز"
    # مخطط الاختصار نفسه قابل للنقل (relocatable) فبيتأكد بمسار
    rc2, _out2, _err2 = _run(
        ["gsettings", "list-keys", KEYBINDING_SCHEMA + ":" + BINDING_PATH])
    if rc2 != 0:
        return False, "مخطط اختصارات GNOME غير مكتمل على الجهاز"
    return True, ""


def _parse_list(raw):
    """يحوّل نص gsettings لقائمة مسارات، ويرجع (list, ok)."""
    raw = (raw or "").strip()
    if not raw or raw in ("[]", "@as []"):
        return [], True
    try:
        value = ast.literal_eval(raw)
        if isinstance(value, list):
            return [str(v) for v in value], True
    except (ValueError, SyntaxError):
        pass
    return [], False


def current_paths():
    rc, out, _err = _run(["gsettings", "get", MEDIA_KEYS, "custom-keybindings"])
    if rc != 0:
        return [], False
    return _parse_list(out)


def _set_paths(paths):
    text = "[" + ", ".join("'%s'" % p for p in paths) + "]"
    rc, _out, err = _run(["gsettings", "set", MEDIA_KEYS, "custom-keybindings", text])
    return rc == 0, err


def _key_path(suffix=""):
    return "%s:%s%s" % (KEYBINDING_SCHEMA, BINDING_PATH, suffix)


def _set_prop(prop, value):
    rc, _out, err = _run(["gsettings", "set", _key_path(), prop, value])
    return rc == 0, err


def _get_prop(prop):
    rc, out, _err = _run(["gsettings", "get", _key_path(), prop])
    return out if rc == 0 else ""


def find_binding(binding):
    """اسم الاختصار اللي مستخدم فيه نفس المفاتيح، أو ""."""
    paths, ok = current_paths()
    if not ok:
        return ""
    for path in paths:
        if path.rstrip("/") == BINDING_PATH.rstrip("/"):
            continue
        rc, out, _err = _run(["gsettings", "get",
                              "%s:%s" % (KEYBINDING_SCHEMA, path), "binding"])
        if rc == 0 and out.strip().strip("'") == binding:
            rc2, name, _ = _run(["gsettings", "get",
                                 "%s:%s" % (KEYBINDING_SCHEMA, path), "name"])
            return (name.strip().strip("'") if rc2 == 0 else "") or path
    return ""


def suggest_alternative():
    for alt in ALTERNATIVES:
        if not find_binding(alt):
            return alt
    return ""


def install(command=None, binding=BINDING):
    """يسجّل الاختصار. يُرجع (الحالة، رسالة عربية)."""
    ok, why = available()
    if not ok:
        return "unavailable", ("مش قادر أسجّل اختصار الكيبورد: %s. "
                               "البرنامج شغّال عادي من قائمة التطبيقات." % why)

    taken_by = find_binding(binding)
    if taken_by:
        alt = suggest_alternative()
        msg = ("الاختصار %s مستخدم قبل كده عند «%s»، فمش هسرقه. "
               % (_pretty(binding), taken_by))
        if alt:
            msg += "ممكن نستخدم %s بدلًا منه." % _pretty(alt)
        msg += " التسطيب كمّل عادي، وتقدر تحدّد اختصار من إعدادات GNOME."
        return "busy", msg

    paths, ok = current_paths()
    if not ok:
        return "failed", "مش قادر أقرأ قايمة اختصارات GNOME."

    if BINDING_PATH not in paths:
        paths = list(paths) + [BINDING_PATH]
        ok, err = _set_paths(paths)
        if not ok:
            return "failed", "مش قادر أضيف الاختصار: %s" % err

    for prop, value in (("name", NAME), ("command", command), ("binding", binding)):
        ok, err = _set_prop(prop, value)
        if not ok:
            return "failed", "مش قادر أضبط %s للاختصار: %s" % (prop, err)

    return "ok", ("تم تسجيل اختصار الكيبورد %s — بيفتح «مدير البرامج» من أي مكان."
                  % _pretty(binding))


def uninstall():
    """يشيل اختصاره فقط، ويرجّع باقي الاختصارات زي ما كانت."""
    ok, _why = available()
    if not ok:
        return "unavailable", "مفيش اختصارات GNOME على الجهاز، فمفيش حاجة أشيلها."

    paths, ok = current_paths()
    if not ok:
        return "failed", "مش قادر أقرأ قايمة اختصارات GNOME."

    if BINDING_PATH not in paths:
        return "absent", "اختصار «مدير البرامج» مش مسجّل أصلًا."

    remaining = [p for p in paths if p != BINDING_PATH]
    ok, err = _set_paths(remaining)
    if not ok:
        return "failed", "مش قادر أشيل الاختصار: %s" % err

    for prop in ("binding", "command", "name"):
        _set_prop(prop, "''")
    return "ok", "شلت اختصار الكيبورد، ورجّعت باقي الاختصارات زي ما كانت."


def status():
    """هل الاختصار مضبوط دلوقتي؟ يرجع (status, msg) بالعربي."""
    ok, why = available()
    if not ok:
        return "unavailable", why
    paths, read_ok = current_paths()
    if not read_ok:
        return "failed", "مش قادر أقرا إعدادات الاختصارات"
    if BINDING_PATH not in paths:
        return "absent", "الاختصار Ctrl+Alt+A مش مضبوط."
    cmd = _get_prop("command").strip("'")
    if "khaled-apps" not in cmd:
        return "failed", "الاختصار موجود لكن أمره مش «مدير البرامج»: %s" % cmd
    return "ok", "الاختصار Ctrl+Alt+A شغّال و بيفتح «مدير البرامج»."


def _pretty(binding):
    """<Control><Alt>a  ->  Ctrl+Alt+A"""
    text = (binding.replace("<Control>", "Ctrl+").replace("<Primary>", "Ctrl+")
            .replace("<Alt>", "Alt+").replace("<Super>", "Super+")
            .replace("<Shift>", "Shift+"))
    return text.rstrip("+")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("الاستخدام: python3 -m khaled_apps.shortcut [install <command> | uninstall]")
        return 2
    action = argv[0]
    if action == "install":
        command = argv[1] if len(argv) > 1 else "khaled-apps gui"
        status, msg = install(command)
    elif action == "uninstall":
        status, msg = uninstall()
    elif action == "status":
        ok, why = available()
        status, msg = ("ok" if ok else "unavailable"), (why or "متاح")
    else:
        print("أمر غير معروف: %s" % action)
        return 2
    print(msg)
    return 0 if status in ("ok", "busy", "absent", "unavailable") else 1


if __name__ == "__main__":
    sys.exit(main())
