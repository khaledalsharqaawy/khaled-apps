# -*- coding: utf-8 -*-
"""desktop.py — إضافة أيقونة البرنامج إلى سطح المكتب وإزالتها.

الطريقة هي نفس ما تفعله يدويًا:
    1) نسخ ملف .desktop الخاص بالبرنامج إلى مجلد سطح المكتب
    2) chmod +x عليه
    3) gio set metadata::trusted true  (يعادل «Allow Launching»)

ولا نحذف من سطح المكتب إلا الملفات التي أضفناها نحن، وهي مسجّلة في ملف حالة.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time

from . import data

# أقسام فرعية من Categories في ملف .desktop — بالترتيب المطلوب
CATEGORY_MAP = (
    ("Utility", "الأدوات"),
    ("Network", "الإنترنت"),
    ("AudioVideo", "الصوت والفيديو"),
    ("Office", "المكتب"),
    ("Graphics", "الرسومات"),
    ("Development", "البرمجة"),
    ("Game", "الألعاب"),
    ("System", "النظام"),
    ("Settings", "الإعدادات"),
)
NO_CATEGORY = "بدون تصنيف"
NO_DESKTOP = "حزم النظام"
CATEGORY_ORDER = [ar for _en, ar in CATEGORY_MAP] + [NO_CATEGORY, NO_DESKTOP]


def map_category(categories_value):
    """يحوّل Categories إلى اسم عربي، أو "" لو مفيش تصنيف معروف."""
    tokens = [t.strip() for t in (categories_value or "").split(";") if t.strip()]
    if not tokens:
        return ""
    for en, ar in CATEGORY_MAP:
        if en in tokens:
            return ar
    return ""


# مجلدات ملفات التشغيل على النظام
APP_DIRS = (
    "/usr/share/applications",
    "/usr/local/share/applications",
    "/var/lib/snapd/desktop/applications",
    "/var/lib/flatpak/exports/share/applications",
)
USER_APP_DIRS = (
    "~/.local/share/applications",
    "~/.local/share/flatpak/exports/share/applications",
)


# --------------------------------------------------------------------------
# مسارات
# --------------------------------------------------------------------------
def _expand(path):
    return os.path.expanduser(path)


def state_path():
    """ملف تسجيل الأيقونات التي أضفناها (لا يُنشأ إلا عند أول إضافة)."""
    base = os.environ.get("XDG_DATA_HOME") or _expand("~/.local/share")
    return os.path.join(base, "khaled-apps", "desktop-added.json")


def desktop_dir():
    """مجلد سطح المكتب الحقيقي (يحترم تعريب المجلدات لو النظام معرّبه)."""
    exe = shutil.which("xdg-user-dir")
    if exe:
        try:
            p = subprocess.run([exe, "DESKTOP"], capture_output=True,
                               text=True, timeout=5)
            path = (p.stdout or "").strip()
            if p.returncode == 0 and path and os.path.isabs(path):
                return path
        except Exception:
            pass
    return _expand("~/Desktop")


# --------------------------------------------------------------------------
# قراءة ملفات .desktop
# --------------------------------------------------------------------------
_META_CACHE = {}


def parse_entry(path):
    """يقرأ مجموعة [Desktop Entry] فقط. يُرجع dict أو None."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None

    meta = {}
    in_group = False
    seen_group = False
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            if line == "[Desktop Entry]":
                in_group = True
                seen_group = True
                continue
            if seen_group:
                break           # انتهت مجموعة سطح المكتب
            continue
        if not in_group or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if "[" in key:          # مفاتيح مترجمة مثل Name[ar]
            continue
        meta[key] = value.strip()
    if not seen_group:
        return None
    return meta


def parse_entry_cached(path):
    """نفس parse_entry لكن مع كاش (الملفات تُقرأ مرة واحدة في الجلسة)."""
    if path in _META_CACHE:
        return _META_CACHE[path]
    meta = parse_entry(path)
    _META_CACHE[path] = meta
    return meta


class _Stub(object):
    """بديل خفيف عن Pkg لما نكون بنحسب التصنيف فقط."""
    __slots__ = ("name", "kind")

    def __init__(self, name, kind="apt"):
        self.name = name
        self.kind = kind


def category_for(name, kind="apt"):
    """القسم الفرعي بالاسم والنوع (بدون بناء Pkg كامل)."""
    return category_of(_Stub(name, kind))


def category_of(pkg):
    """القسم الفرعي للبرنامج: تصنيف عربي، أو «بدون تصنيف»، أو «حزم النظام»."""
    path, _why = best_entry(pkg)
    if not path:
        return NO_DESKTOP
    meta = parse_entry_cached(path) or {}
    return map_category(meta.get("Categories", "")) or NO_CATEGORY


def category_rank(category):
    try:
        return CATEGORY_ORDER.index(category)
    except ValueError:
        return len(CATEGORY_ORDER)


def _is_application(meta):
    if not meta:
        return False
    if (meta.get("Type") or "").strip().lower() != "application":
        return False
    exec_line = (meta.get("Exec") or "").strip()
    return bool(exec_line)


def _is_hidden(meta):
    return (meta.get("NoDisplay") or "").strip().lower() == "true" or \
           (meta.get("Hidden") or "").strip().lower() == "true"


def _exec_resolves(meta):
    """هل أول كلمة في Exec برنامج موجود فعلًا؟"""
    exec_line = (meta.get("Exec") or "").strip()
    if not exec_line:
        return False
    # نشيل متغيرات البيئة في البداية مثل env VAR=1 prog
    parts = exec_line.split()
    idx = 0
    while idx < len(parts) and ("=" in parts[idx] or parts[idx] in ("env", "sh", "-c")):
        idx += 1
    if idx >= len(parts):
        return False
    prog = parts[idx].strip("\"'")
    if os.path.isabs(prog):
        return os.path.exists(prog) and os.access(prog, os.X_OK)
    return shutil.which(prog) is not None


def _score(path, meta, pkg_name):
    """كل ما زاد الرقم، زادت أهلية الملف لأن يكون أيقونة البرنامج."""
    score = 0
    if not _is_hidden(meta):
        score += 100
    if (meta.get("Icon") or "").strip():
        score += 20
    if _exec_resolves(meta):
        score += 30
    stem = os.path.basename(path)[:-len(".desktop")] if path.endswith(".desktop") else ""
    base = pkg_name.lower()
    if stem.lower() == base:
        score += 40
    elif stem.lower().startswith(base) or base.startswith(stem.lower()):
        score += 15
    if (meta.get("Terminal") or "").strip().lower() == "true":
        score -= 5
    return score


# --------------------------------------------------------------------------
# البحث عن ملف التشغيل الخاص بحزمة
# --------------------------------------------------------------------------
_CACHE = {}
_INDEX = None
_INDEX_ERRORS = []
_INDEX_STATS = {}


def index(force=False):
    """{اسم الحزمة: [مسارات ملفات .desktop الصالحة]} — يُبنى بنداء dpkg واحد."""
    global _INDEX
    if force:
        del _INDEX_ERRORS[:]
    if _INDEX is not None and not force:
        return _INDEX

    files = []
    for d in APP_DIRS + USER_APP_DIRS:
        d = _expand(d)
        if not os.path.isdir(d):
            continue
        try:
            for name in sorted(os.listdir(d)):
                if not name.endswith(".desktop"):
                    continue
                full = os.path.join(d, name)
                if os.path.isfile(full):
                    files.append(full)
        except OSError:
            continue

    valid = [f for f in files if _is_application(parse_entry_cached(f))]
    _INDEX_STATS.update({"files": len(files), "valid": len(valid)})

    entries = {}
    if valid:
        # dpkg -S يعيد 1 لو بعض المسارات مش مملوكة لحزمة — ده طبيعي
        rc, out, err = data.run(["dpkg", "-S"] + valid, timeout=90)
        for line in out.splitlines():
            if ": " not in line:
                continue
            pkgs, path = line.split(": ", 1)
            for pk in pkgs.split(","):
                pk = pk.strip()
                if pk:
                    entries.setdefault(pk, []).append(path.strip())
        if not entries:
            # dpkg -S ما رجّعش حاجة (أو فشل): نستنتج من أسماء الملفات نفسها
            entries = _guess_from_filenames(valid)
            _INDEX_ERRORS.append(
                "dpkg -S ما رجّعش مالكين لملفات .desktop (rc=%s%s)؛ "
                "استخدمت أسماء الملفات كبديل."
                % (rc, (": " + err.strip()[:120]) if err.strip() else ""))

    _INDEX_STATS["mapped"] = len(entries)
    _INDEX = entries
    return _INDEX


def _guess_from_filenames(valid):
    """خطة بديلة: نطابق اسم ملف .desktop مع اسم الحزمة (أو بداية الاسم)."""
    meta = data.dpkg_meta()
    names = set(meta)
    out = {}
    for path in valid:
        base = os.path.basename(path)
        if not base.endswith(".desktop"):
            continue
        stem = base[: -len(".desktop")]
        candidates = [stem, stem.replace("-", "_"), stem.split("-")[0]]
        for cand in candidates:
            if cand in names:
                out.setdefault(cand, []).append(path)
                break
        else:
            # آخر محاولة: أول حزمة اسمها بادئة لاسم الملف
            for cand in sorted(names, key=len, reverse=True):
                if len(cand) > 3 and stem.startswith(cand):
                    out.setdefault(cand, []).append(path)
                    break
    return out


def index_errors():
    return list(_INDEX_ERRORS)


def index_stats():
    return dict(_INDEX_STATS)


def has_entry(pkg):
    """هل للبرنامج ملف تشغيل صالح؟ (سريع، من الفهرس)"""
    return bool(candidate_entries(pkg))


def candidate_entries(pkg):
    """كل ملفات .desktop التي تخص البرنامج (قائمة مسارات موجودة)."""
    key = (pkg.kind, pkg.name)
    if key in _CACHE:
        return list(_CACHE[key])

    paths = []
    if pkg.kind == "apt":
        for line in index().get(pkg.name, []):
            if os.path.isfile(line):
                paths.append(line)
    elif pkg.kind == "snap":
        d = "/var/lib/snapd/desktop/applications"
        if os.path.isdir(d):
            for name in os.listdir(d):
                if name.startswith(pkg.name + "_") and name.endswith(".desktop"):
                    paths.append(os.path.join(d, name))
    elif pkg.kind == "flatpak":
        for base in APP_DIRS + USER_APP_DIRS:
            cand = os.path.join(_expand(base), pkg.name + ".desktop")
            if os.path.isfile(cand):
                paths.append(cand)

    # نُبقي الملفات الصالحة فقط (Type=Application وفيه Exec)
    valid = []
    for p in sorted(set(paths)):
        meta = parse_entry(p)
        if _is_application(meta):
            valid.append(p)

    _CACHE[key] = valid
    return list(valid)


def best_entry(pkg):
    """أفضل ملف .desktop للبرنامج، أو (None, سبب عربي)."""
    known = getattr(pkg, "entry_path", None)
    if known and os.path.isfile(known):
        return known, ""
    entries = candidate_entries(pkg)
    if not entries:
        return None, "لا يوجد ملف تشغيل (.desktop) لهذا البرنامج، فهو ليس برنامجًا بواجهة."
    scored = []
    for p in entries:
        meta = parse_entry_cached(p) or {}
        scored.append((_score(p, meta, pkg.name), p, meta))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return scored[0][1], ""


def entry_info(pkg):
    """بيانات مختصرة للعرض: (المسار، الاسم الظاهر) أو (None، سبب)."""
    path, why = best_entry(pkg)
    if not path:
        return None, why
    meta = parse_entry(path) or {}
    return {"path": path, "name": (meta.get("Name") or pkg.name),
            "icon": meta.get("Icon") or ""}, ""


# --------------------------------------------------------------------------
# الحالة
# --------------------------------------------------------------------------
def load_state():
    path = state_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data_ = json.load(f)
        if isinstance(data_, dict) and isinstance(data_.get("items"), dict):
            return data_
    except (OSError, ValueError):
        pass
    return {"version": 1, "items": {}}


def save_state(state):
    path = state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def record_for(pkg):
    """سجل الأيقونة التي أضفناها لهذا البرنامج، أو None."""
    items = load_state()["items"]
    key = getattr(pkg, "id", None) or pkg.name
    for target, rec in items.items():
        if rec.get("package") == key:
            return target, rec
    for target, rec in items.items():
        if rec.get("package") == pkg.name and rec.get("kind") == pkg.kind:
            return target, rec
    return None, None


def is_on_desktop(pkg):
    """هل أضفناه نحن إلى سطح المكتب وما زال الملف موجودًا؟"""
    target, _rec = record_for(pkg)
    return bool(target and os.path.isfile(target))


# --------------------------------------------------------------------------
# فتح البرنامج
# --------------------------------------------------------------------------
FIELD_CODES = {"%f", "%F", "%u", "%U", "%i", "%c", "%k", "%d", "%D",
               "%n", "%N", "%v", "%m"}


def open_package(pkg):
    """يشغّل البرنامج: gio launch، وإلا Exec من ملف .desktop."""
    result = {"ok": False, "message_ar": "", "method": ""}

    path, why = best_entry(pkg)
    if not path:
        result["message_ar"] = why
        return result

    meta = parse_entry(path) or {}
    shown = meta.get("Name") or pkg.name

    # 1) الطريقة الرسمية: gio launch على ملف .desktop
    gio = shutil.which("gio")
    gio_err = ""
    if gio:
        rc, _out, err = _run([gio, "launch", path], timeout=25)
        if rc == 0:
            result["ok"] = True
            result["method"] = "gio"
            result["message_ar"] = "فتحت «%s»." % shown
            return result
        gio_err = (err or "").strip()

    # 2) خطة بديلة: تنفيذ سطر Exec من الملف مباشرة
    exec_line = (meta.get("Exec") or "").strip()
    if not exec_line:
        result["message_ar"] = ("ملف تشغيل «%s» مش فيه سطر Exec، فمش عارف "
                                "أشغّله من هنا." % shown)
        return result

    try:
        argv = [t.replace("%%", "%") for t in shlex.split(exec_line)]
    except ValueError:
        result["message_ar"] = "سطر Exec في ملف التشغيل غير صالح."
        return result
    argv = [t for t in argv if t not in FIELD_CODES]
    if not argv:
        result["message_ar"] = "سطر Exec في ملف التشغيل فاضي."
        return result

    try:
        subprocess.Popen(argv, start_new_session=True,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         close_fds=True)
    except FileNotFoundError:
        result["message_ar"] = ("تعذّر تشغيل «%s»: الأمر «%s» غير موجود على الجهاز."
                                % (shown, argv[0]))
        return result
    except OSError as exc:
        result["message_ar"] = "تعذّر تشغيل «%s»: %s" % (shown, exc)
        return result

    result["ok"] = True
    result["method"] = "exec"
    result["message_ar"] = "فتحت «%s»." % shown
    if gio_err:
        result["message_ar"] += "  (gio لم ينجح، فشغّلته مباشرة)"
    return result


# --------------------------------------------------------------------------
# الإضافة
# --------------------------------------------------------------------------
def _run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or ""), (p.stderr or "")
    except FileNotFoundError:
        return 127, "", "الأمر غير موجود: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "انتهت المدة"
    except Exception as exc:  # pragma: no cover
        return 1, "", str(exc)


def set_trusted(path):
    """يعادل «Allow Launching». يُرجع (نجح؟، رسالة الخطأ)."""
    exe = shutil.which("gio")
    if not exe:
        return False, "أداة gio غير مثبّتة"
    rc, _out, err = _run([exe, "set", path, "metadata::trusted", "true"])
    if rc == 0:
        return True, ""
    return False, (err or "").strip() or "رمز الخروج %d" % rc


def is_trusted(path):
    exe = shutil.which("gio")
    if not exe:
        return None
    rc, out, _err = _run([exe, "info", "-a", "metadata::trusted", path])
    if rc != 0:
        return None
    return "metadata::trusted: true" in out


def add_to_desktop(pkg):
    """ينسخ أيقونة البرنامج إلى سطح المكتب. لا يسأل ولا يحذف شيئًا آخر."""
    result = {"ok": False, "message_ar": "", "warnings": [], "target": None,
              "trusted": None, "name": pkg.name}

    path, why = best_entry(pkg)
    if not path:
        result["message_ar"] = why
        return result

    ddir = desktop_dir()
    try:
        os.makedirs(ddir, exist_ok=True)
    except OSError as exc:
        result["message_ar"] = "تعذّر إنشاء مجلد سطح المكتب (%s): %s" % (ddir, exc)
        return result

    target = os.path.join(ddir, os.path.basename(path))
    state = load_state()
    backup = None

    if os.path.exists(target) and target not in state["items"]:
        # ملف موجود مش بتاعنا: نحتفظ بنسخة قبل الاستبدال
        backup = target + ".khaled-bak"
        try:
            shutil.copy2(target, backup)
        except OSError:
            backup = None

    try:
        shutil.copy2(path, target)
        os.chmod(target, 0o755)
    except OSError as exc:
        result["message_ar"] = "تعذّر نسخ الملف إلى سطح المكتب: %s" % exc
        return result

    trusted, terr = set_trusted(target)

    state["items"][target] = {
        "package": getattr(pkg, "id", None) or pkg.name,
        "kind": pkg.kind,
        "source": path,
        "added_at": int(time.time()),
        "backup": backup,
    }
    save_state(state)

    result["ok"] = True
    result["target"] = target
    result["trusted"] = trusted
    meta = parse_entry(path) or {}
    shown = meta.get("Name") or pkg.name
    msg = "الأيقونة بقت على سطح المكتب: «%s»." % shown
    if backup:
        msg += "\nكان فيه ملف بنفس الاسم، استبدلته بعد ما احتفظت بنسخة منه."
    if not trusted:
        result["warnings"].append(
            "تعذّر تسجيل «السماح بالتشغيل» تلقائيًا (%s). لو الأيقونة لم تفتح، "
            "اعمل كليك يمين عليها واختر «Allow Launching»." % (terr or "سبب غير معروف"))
    result["message_ar"] = msg
    return result


# --------------------------------------------------------------------------
# الإزالة
# --------------------------------------------------------------------------
def remove_from_desktop(pkg):
    """يحذف الملف الذي أضفناه نحن فقط."""
    result = {"ok": False, "message_ar": "", "warnings": []}
    target, rec = record_for(pkg)
    if not target:
        result["message_ar"] = ("لم أضف «%s» إلى سطح المكتب من قبل، فلا يوجد "
                                "شيء أشيله." % pkg.name)
        return result

    existed = os.path.isfile(target)
    if existed:
        try:
            os.unlink(target)
        except OSError as exc:
            result["message_ar"] = "تعذّر حذف الأيقونة: %s" % exc
            return result

    backup = (rec or {}).get("backup")
    restored = False
    if backup and os.path.isfile(backup):
        try:
            shutil.move(backup, target)
            restored = True
        except OSError:
            result["warnings"].append("تعذّر إرجاع الملف القديم من النسخة الاحتياطية.")

    state = load_state()
    state["items"].pop(target, None)
    save_state(state)

    if existed:
        msg = "شلت أيقونة «%s» من سطح المكتب." % pkg.name
    else:
        msg = "الأيقونة كانت محذوفة أصلًا؛ نظّفت سجلّها فقط."
    if restored:
        msg += "\nرجّعت الملف القديم اللي كان بنفس الاسم."
    result["ok"] = True
    result["message_ar"] = msg
    return result


def clear_cache():
    global _INDEX
    _CACHE.clear()
    _INDEX = None
    _META_CACHE.clear()
