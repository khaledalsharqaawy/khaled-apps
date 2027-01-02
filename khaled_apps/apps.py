# -*- coding: utf-8 -*-
"""قايمة البرامج من ملفات .desktop نفسها.

الأساس: كل تطبيق له ملف .desktop بيظهر في قائمة التطبيقات — يبقى هو اللي
يتعرض هنا. مفيش اعتماد على apt-mark ولا على سجل apt ولا على «مين نزّل إيه».
"""
import json
import os
import re
import shutil
import time

from . import arabic
from . import data
from . import desktop
from . import safety

APP_DIRS = (
    ("/usr/share/applications", "apt"),
    ("/usr/local/share/applications", "يدوي"),
    ("/var/lib/snapd/desktop/applications", "snap"),
    ("/var/lib/flatpak/exports/share/applications", "flatpak"),
)
USER_DIRS = (
    ("~/.local/share/applications", "يدوي"),
    ("~/.local/share/flatpak/exports/share/applications", "flatpak"),
)

SOURCE_LABELS = {"apt": "apt", "snap": "snap", "flatpak": "flatpak",
                 "يدوي": "يدوي"}

DPKG_INFO_DIR = "/var/lib/dpkg/info"
SNAP_SNAPS_DIR = "/var/lib/snapd/snaps"
SNAP_LIST_TIMEOUT = 2.5        # أقصى انتظار لقايمة snap
SNAP_INFO_TIMEOUT = 2          # ثواني للنداء الواحد
SNAP_INFO_BUDGET = 1.5         # إجمالي الوقت المسموح لـsnap info في الفتحة
SNAP_INFO_MAX_CALLS = 1
FLATPAK_LIST_TIMEOUT = 1.0
FLATPAK_APP_DIRS = ("/var/lib/flatpak/app", "~/.local/share/flatpak/app")
STARTUP_TIMING_NAME = "startup-timing.txt"
SIZE_CACHE_NAME = "sizes.json"

_LAST_STATS = []
# أزمنة آخر مسح (ثواني) — بتظهر في تقرير التشخيص عشان نعرف الوقت بيروح فين.
_OLDEST_LIST = [None]
_LAST_TIMING = {}
# أزمنة من الواجهة (GTK) — منفصلة عن _LAST_TIMING لأن المسح بيفضّيها.
_STARTUP_EXTRA = {}
_PROGRESS = [None]


def _note(phase, info=None):
    """بيبعت حدث تقدّم للمستمع (تقرير التشخيص). عمره ما يوقف المسح."""
    listener = _PROGRESS[0]
    if listener is None:
        return
    try:
        listener(phase, dict(info or {}))
    except Exception:
        pass


def _timing_snapshot():
    return dict(_LAST_TIMING)


_SIZE_CACHE = {"loaded": False, "data": {}}


def size_cache_path():
    """ملف كاش الأحجام: ~/.local/share/khaled-apps/sizes.json."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "khaled-apps", SIZE_CACHE_NAME)


def _load_size_cache():
    if _SIZE_CACHE["loaded"]:
        return _SIZE_CACHE["data"]
    _SIZE_CACHE["loaded"] = True
    try:
        with open(size_cache_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if isinstance(raw, dict):
            _SIZE_CACHE["data"] = raw
    except Exception:
        _SIZE_CACHE["data"] = {}
    return _SIZE_CACHE["data"]


def _save_size_cache():
    path = size_cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(_SIZE_CACHE["data"], handle, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _cache_key(path, version):
    return "%s|%s" % (path, version or "")


def _cached_size(path, version, mtime=None):
    """الحجم المحفوظ من مرة سابقة — بشرط إن الملف والحزمة ما اتغيروش."""
    entry = _load_size_cache().get(_cache_key(path, version))
    if not isinstance(entry, dict):
        return None
    if mtime is not None and entry.get("mtime") != mtime:
        return None
    size = entry.get("size")
    return size if isinstance(size, int) else None


def _remember_size(app):
    """بيحفظ الحجم المقاس في الكاش عشان الفتحة الجاية تظهره فورًا."""
    try:
        mtime = os.path.getmtime(app.entry_path)
    except OSError:
        mtime = None
    _load_size_cache()[_cache_key(app.entry_path, app.version)] = {
        "mtime": mtime, "size": app.size_bytes}
    _save_size_cache()


def _file_mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _file_size(path):
    try:
        return os.path.getsize(path) or None
    except OSError:
        return None


class App(object):
    """تطبيق واحد كما يظهر في قائمة التطبيقات."""

    __slots__ = ("id", "name", "name_en", "comment", "exec", "icon",
                 "entry_path", "source", "package", "version", "size_bytes",
                 "category", "protected", "protected_reason", "group",
                 "origin", "can_remove", "remove_reason", "kind",
                 "desc_en", "desc_ar", "desc_source", "section",
                 "priority", "essential", "arch", "installed", "synopsis",
                 "hidden", "hidden_reason", "installed_at", "own",
                 "size_debug", "size_pending")

    def __init__(self, **kw):
        for slot in self.__slots__:
            setattr(self, slot, kw.get(slot))

    # ---- واجهة متوافقة مع بقية الكود ----
    @property
    def title(self):
        return self.name

    @property
    def description(self):
        return self.comment or ""

    @property
    def remove_target(self):
        """اسم الحزمة اللي الحذف بيتنفّذ عليها."""
        return self.package or ""

    def accessible_name(self):
        parts = [self.name]
        if self.source:
            parts.append(SOURCE_LABELS.get(self.source, self.source))
        if getattr(self, "protected", False):
            parts.append("محمي")
        if getattr(self, "hidden", False):
            parts.append("مخفي")
        return "، ".join(parts)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "comment": self.comment,
                "exec": self.exec, "icon": self.icon,
                "entry": self.entry_path, "source": self.source,
                "package": self.package, "version": self.version,
                "size_bytes": self.size_bytes, "category": self.category,
                "protected": bool(self.protected),
                "protected_reason": self.protected_reason,
                "can_remove": bool(self.can_remove),
                "remove_reason": self.remove_reason}


def _expand(path):
    return os.path.expanduser(path)


def base_package(name):
    """اسم الحزمة بدون لاحقة المعمارية: «pkg:amd64» ← «pkg».

    dpkg -S بيرجّع الاسم بالمعمارية لبعض الحزم، وده كان بيخلي safety يرفضها
    كأن اسمها فيه رموز غير مسموحة، فزرار «احذف» يتقفل من غير سبب حقيقي.
    """
    text = (name or "").strip()
    if ":" in text:
        head, tail = text.split(":", 1)
        if head and tail:
            return head
    return text


def _desktop_id(path):
    """معرّف التطبيق: اسم الملف بدون .desktop (زي GNOME)."""
    base = os.path.basename(path)
    return base[:-8] if base.endswith(".desktop") else base


def _gnome_ok(meta):
    """يحترم OnlyShowIn / NotShowIn لو بتخص جنوم."""
    only = (meta.get("OnlyShowIn") or "").strip()
    notin = (meta.get("NotShowIn") or "").strip()
    if only:
        names = [x.strip() for x in only.split(";") if x.strip()]
        if names and "GNOME" not in names:
            return False
    if notin:
        names = [x.strip() for x in notin.split(";") if x.strip()]
        if "GNOME" in names:
            return False
    return True


def _reject_reason(meta):
    """ليه الملف ده مرفوض؟ نص عربي أو "" لو مقبول."""
    if not meta:
        return "ملف مش مقروء أو ناقص"
    if (meta.get("Type") or "").strip() != "Application":
        return "النوع مش Application"
    if not (meta.get("Exec") or "").strip():
        return "مفيش Exec"
    if (meta.get("NoDisplay") or "").strip().lower() == "true":
        return "NoDisplay=true"
    if (meta.get("Hidden") or "").strip().lower() == "true":
        return "Hidden=true"
    if not _gnome_ok(meta):
        return "مش بيظهر في جنوم (OnlyShowIn/NotShowIn)"
    return ""


HIDDEN_REASONS = ("NoDisplay=true", "Hidden=true")


def is_hidden_reason(why):
    return why in HIDDEN_REASONS


def scan(show_hidden=True, include_commands=False, force=False,
         progress=None):
    """كل التطبيقات اللي ليها ملف .desktop.

    show_hidden: بضمّ اللي اتشال بسبب NoDisplay/Hidden، وعليه علامة مخفي.
    include_commands: بضمّ أوامر الطرفية من /usr/local/bin و~/.local/bin
    اللي مالهاش ملف .desktop.
    """
    stats = []
    apps = []
    seen_ids = {}
    accepted = []
    started = time.time()
    _LAST_TIMING.clear()
    _reset_aux_caches()
    _PROGRESS[0] = progress
    _note("start")

    dirs_started = time.time()
    dirs = list(APP_DIRS) + [(p, s) for p, s in USER_DIRS]
    for raw_dir, source in dirs:
        folder = _expand(raw_dir)
        stat = {"dir": raw_dir, "exists": os.path.isdir(folder),
                "files": 0, "accepted": 0, "rejected": {}, "source": source}
        if not os.path.isdir(folder):
            stats.append(stat)
            continue
        try:
            names = sorted(os.listdir(folder))
        except OSError as exc:
            stat["error"] = str(exc)
            stats.append(stat)
            continue
        for name in names:
            if not name.endswith(".desktop"):
                continue
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            stat["files"] += 1
            meta = desktop.parse_entry_cached(path)
            why = _reject_reason(meta)
            if why:
                stat["rejected"][why] = stat["rejected"].get(why, 0) + 1
                if is_hidden_reason(why):
                    stat.setdefault("hidden_names", []).append(
                        "%s (%s)" % (name, why))
                if not (show_hidden and is_hidden_reason(why)):
                    continue
                stat["accepted"] += 1
                accepted.append((path, meta, source, why))
                continue
            stat["accepted"] += 1
            accepted.append((path, meta, source, ""))
        stats.append(stat)

    _LAST_TIMING["desktop"] = time.time() - dirs_started
    _LAST_TIMING["desktop_files"] = sum(s.get("files", 0) for s in stats)
    _LAST_TIMING["desktop_accepted"] = len(accepted)
    _note("desktop", _timing_snapshot())

    owners = _owners([item[0] for item in accepted])
    _note("owners", _timing_snapshot())
    batch = _dpkg_batch(owners.values())
    _note("dpkg", _timing_snapshot())
    if batch:
        # حزم أساس التوزيعة: أول نداء بيعمل dpkg_meta + apt-cache، وبيتخزن
        # على القرص. بنقيسه هنا عشان لو هو اللي بياخد الوقت يبان في التشخيص.
        base_started = time.time()
        try:
            data.base_set()
        except Exception:
            pass
        _LAST_TIMING["base_set"] = time.time() - base_started
        _note("base_set", _timing_snapshot())
    slowest = []
    build_started = time.time()
    for path, meta, source, hidden_reason in accepted:
        app_id = _desktop_id(path)
        built = time.time()
        app = _build(path, app_id, meta, source, owners.get(path),
                     hidden_reason, batch)
        slowest.append((time.time() - built, app_id, source))
        if app is None:
            continue
        key = (app.name or "").strip().lower() or app_id
        prev = seen_ids.get(key)
        if prev is not None:
            if _rank(app) >= _rank(prev):
                continue
            apps[apps.index(prev)] = app
            seen_ids[key] = app
            continue
        seen_ids[key] = app
        apps.append(app)

    _LAST_TIMING["apps"] = time.time() - build_started
    _LAST_STATS[:] = stats
    apps.sort(key=lambda a: (a.category or "zzz", (a.name or "").lower()))
    slowest.sort(reverse=True)
    _LAST_TIMING["slowest"] = slowest[:5]
    _LAST_TIMING["size_pending"] = sum(1 for a in apps
                                       if getattr(a, "size_pending", False))
    _LAST_TIMING["scan"] = time.time() - started
    _PROGRESS[0] = None
    return apps


def _rank(app):
    return {"apt": 0, "snap": 1, "flatpak": 2, "يدوي": 3}.get(app.source, 9)


SYSTEM_MARKERS = ("/var/log/installer", "/var/log/installer/version")
GRACE_SECONDS = 10 * 60          # هامش 10 دقايق بعد تنزيل النظام
_SYSTEM_TIME = [None]


def system_install_time():
    """وقت تنزيل النظام: /var/log/installer، وإلا dpkg.log، وإلا أقدم ملف في dpkg."""
    if _SYSTEM_TIME[0] is not None:
        return _SYSTEM_TIME[0]
    stamp = None
    for path in SYSTEM_MARKERS:
        try:
            stamp = os.path.getmtime(path)
            break
        except OSError:
            continue
    if stamp is None:
        try:
            with open("/var/log/dpkg.log", "r", errors="replace") as f:
                first = f.readline().strip()
            if first:
                stamp = time.mktime(time.strptime(first[:19],
                                                  "%Y-%m-%d %H:%M:%S"))
        except (OSError, ValueError):
            stamp = None
    if stamp is None:
        stamp = _OLDEST_LIST[0]          # اتسجل وقت قراءة ملفات .list
    if stamp is None:
        try:
            oldest = None
            for name in os.listdir(DPKG_INFO_DIR)[:2000]:
                if not name.endswith(".list"):
                    continue
                mtime = os.path.getmtime(os.path.join(DPKG_INFO_DIR, name))
                if oldest is None or mtime < oldest:
                    oldest = mtime
            stamp = oldest
        except OSError:
            stamp = None
    _SYSTEM_TIME[0] = stamp or 0.0
    return _SYSTEM_TIME[0]


def _installed_at(path, package):
    """وقت تنزيل البرنامج: ملف الحزمة .list أدق، وإلا ملف .desktop نفسه."""
    if package:
        candidate = "/var/lib/dpkg/info/%s.list" % package
        try:
            return os.path.getmtime(candidate)
        except OSError:
            pass
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _owners_from_lists(paths):
    """{مسار: اسم الحزمة} من ملفات /var/lib/dpkg/info/*.list.

    كل ملف <حزمة>.list فيه سطر لكل ملف تابع للحزمة، فقراءة الملفات مرة واحدة
    بتدينا نفس خريطة dpkg -S من غير ما نشغّل dpkg ولا مرة.

    بترجّع (الخريطة، المسارات اللي مالقيناهاش)، أو None لو المجلد نفسه مش
    موجود/مش مقروء — ساعتها اللي بينادي يرجع لـdpkg -S.
    """
    wanted = set(paths)
    if not wanted:
        return {}, []
    try:
        names = os.listdir(DPKG_INFO_DIR)
    except OSError:
        return None
    out = {}
    for name in names:
        if not name.endswith(".list"):
            continue
        package = name[:-5]
        try:
            with open(os.path.join(DPKG_INFO_DIR, name), "r",
                      encoding="utf-8", errors="replace") as handle:
                try:
                    mtime = os.fstat(handle.fileno()).st_mtime
                    if _OLDEST_LIST[0] is None or mtime < _OLDEST_LIST[0]:
                        _OLDEST_LIST[0] = mtime
                except OSError:
                    pass
                for line in handle:
                    line = line.rstrip("\n")
                    if line in wanted and line not in out:
                        out[line] = package
        except OSError:
            continue
    return out, [p for p in paths if p not in out]


def _owners_from_dpkg(paths):
    """{مسار: اسم الحزمة} بنداء dpkg -S واحد (الطريقة القديمة)."""
    if not paths:
        return {}
    out = {}
    rc, text, _err = data.run(["dpkg", "-S"] + list(paths), timeout=90)
    for line in (text or "").splitlines():
        if ": " not in line:
            continue
        pkgs, path = line.split(": ", 1)
        path = path.strip()
        first = pkgs.split(",")[0].strip()
        if first:
            out[path] = first
    return out


def _owners(paths):
    """{مسار: اسم الحزمة}: ملفات .list الأول، وdpkg -S للباقي بس."""
    if not paths:
        return {}
    started = time.time()
    found = _owners_from_lists(paths)
    if found is None:
        owners = _owners_from_dpkg(paths)
        how = "dpkg -S (ملفات .list مش مقروءة)"
    else:
        owners, missing = found
        how = "ملفات .list"
        if missing:
            owners.update(_owners_from_dpkg(missing))
            how = "ملفات .list + dpkg -S لـ%d مسار" % len(missing)
    _LAST_TIMING["owners"] = time.time() - started
    _LAST_TIMING["owners_how"] = how
    _LAST_TIMING["owners_count"] = len(paths)
    return owners


def _dpkg_batch(owners):
    """بيانات كل الحزم المالكة بنداء dpkg-query واحد.

    قبل كده كان كل برنامج بيعمل نداءين لوحده (dpkg_meta وpackage_info)،
    والقياس على جهاز فيه 50 برنامج طلّع 100 نداء = 85% من زمن الفتح.
    """
    names = sorted({base_package(o) for o in owners if o})
    if not names:
        return {}
    started = time.time()
    table = data.dpkg_meta(names)
    _LAST_TIMING["dpkg_meta"] = time.time() - started
    _LAST_TIMING["dpkg_meta_count"] = len(names)
    return table


def _build(path, app_id, meta, source, owner=None, hidden_reason="",
           batch=None):
    """يبني App من ملف .desktop: الاسم والوصف والحجم والحزمة المالكة.

    batch: نتيجة _dpkg_batch (بيانات كل الحزم بنداء واحد) — لو الحزمة موجودة
    فيها بناخد منها على طول، وإلا بنرجع للنداء المنفرد زي الأول.
    """
    name = (meta.get("Name") or "").strip()
    name_ar = (meta.get("Name[ar]") or "").strip()
    comment = (meta.get("Comment[ar]") or meta.get("Comment") or "").strip()

    pkg = base_package(owner) if owner else owner
    protected, why_protected = False, ""
    version, size = "", None
    size_pending = False
    size_debug = []
    if pkg:
        info = (batch or {}).get(pkg) or {}
        if not info:
            info = data.dpkg_meta([pkg]).get(pkg) or {}
        version = (info.get("version") or "").strip()
        size_kb = info.get("size_kb")
        size = size_kb * 1024 if size_kb is not None else None
        if size is not None:
            size_debug = [("dpkg-query -W (نداء واحد لكل الحزم)",
                           "dpkg-query -W",
                           "الإصدار=%s الحجم=%d ك.ب" % (version, size_kb),
                           "", 0)]
        why = safety.protected_reason(pkg, info, data.base_set())
        if why:
            protected, why_protected = True, why

    # ---- الحجم: مصادر فورية بس. أي حاجة بطيئة (du، snap info، stat للـExec)
    # بتتأجل لحد ما المستخدم يفتح «تفاصيل»، وبتتحفظ في كاش بعد كده.
    entry_mtime = _file_mtime(path)
    if not version or size is None:
        snap_name = snap_name_from_exec((meta.get("Exec") or ""))
        if snap_name:
            table, _sizes = _snap_table()
            version = version or table.get(snap_name, "")
            if size is None:
                size = _snap_file_size(snap_name)   # قراءة ملف واحدة، فورية
                if size is not None:
                    _LAST_TIMING["snap_from_file"] = (
                        _LAST_TIMING.get("snap_from_file", 0) + 1)
        flat_id = flatpak_id_from_exec((meta.get("Exec") or ""))
        if flat_id:
            entry = _flatpak_table().get(flat_id)
            if entry:
                version = version or entry[0]
                if size is None:
                    size = entry[1]
    if not version:
        version = "غير معروف"
    if size is None:
        size = _cached_size(path, version, entry_mtime)   # اتقاس قبل كده
        if size is not None:
            size_debug = [("كاش الحجم (اتقاس قبل كده)", size_cache_path(),
                           "%s" % size, "", 0)]
    if size is None:
        size_pending = True

    # snap/flatpak مالهمش مالك في dpkg: هدف الحذف هو اسم الـ snap أو معرّف
    # الـ flatpak، عشان زرار «احذف» يشتغل معاهم زي أي برنامج تاني.
    kind = source
    if not pkg and source in ("snap", "flatpak"):
        target_id = (snap_name_from_exec(meta.get("Exec") or "")
                     if source == "snap"
                     else flatpak_id_from_exec(meta.get("Exec") or ""))
        if target_id and safety.valid_name(target_id):
            pkg, kind = target_id, source

    # تطبيق يدوي مالوش حزمة: الحذف = شيل ملف الأيقونة من قائمة التطبيقات
    entry_removable = safety.entry_removable(path)
    can_remove = not protected and (bool(pkg) or entry_removable)
    if protected:
        remove_reason = "حزمة محمية — الحذف ممنوع: %s" % why_protected
    elif pkg:
        remove_reason = ""
    elif entry_removable:
        remove_reason = ""
    else:
        remove_reason = ("الملف مش تابع لأي حزمة (سكربت أو .deb محلي)، "
                         "فالحذف مقفول. تقدر تشيله من سطح المكتب أو تنسخ الأمر.")

    return App(
        id=app_id, name=name_ar or name or app_id, name_en=name,
        comment=comment, exec=(meta.get("Exec") or "").strip(),
        icon=(meta.get("Icon") or "").strip(), entry_path=path,
        source=source, package=pkg, version=version, size_bytes=size,
        category=desktop.map_category(meta.get("Categories") or "")
        or desktop.NO_DESKTOP,
        protected=protected, protected_reason=why_protected,
        group="user", origin=source, can_remove=can_remove,
        remove_reason=remove_reason, kind=kind,
        desc_en=comment, desc_ar=comment if comment else None,
        desc_source="", section="", priority="", essential="",
        arch="", installed=True, synopsis=comment,
        hidden=bool(hidden_reason), hidden_reason=hidden_reason,
        installed_at=_installed_at(path, pkg),
        own=_installed_at(path, pkg) > system_install_time() + GRACE_SECONDS,
        size_debug=size_debug, size_pending=size_pending)


COMMAND_DIRS = ("/usr/local/bin", "~/.local/bin")


def scan_commands():
    """أوامر قابلة للتنفيذ في /usr/local/bin و~/.local/bin مالهاش .desktop."""
    found = []
    paths = []
    for raw in COMMAND_DIRS:
        folder = _expand(raw)
        if not os.path.isdir(folder):
            continue
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                paths.append((raw, name, path))
    owners = _owners([p for _r, _n, p in paths])
    for raw, name, path in paths:
            pkg = base_package(owners.get(path)) if owners.get(path) else None
            found.append(App(
                id="cmd:" + name, name=name, name_en=name,
                comment="أمر في %s" % raw, exec=path, icon="",
                entry_path=path, source="أمر", package=pkg, version="",
                size_bytes=os.path.getsize(path) if os.path.exists(path) else None,
                category="أوامر الطرفية", protected=False, protected_reason="",
                group="user", origin="أمر", can_remove=bool(pkg),
                remove_reason="" if pkg else
                "أمر مش تابع لأي حزمة — الحذف مقفول، تقدر تنسخ الأمر.",
                kind="أمر", desc_en="", desc_ar=None, desc_source="",
                section="", priority="", essential="", arch="",
                installed=True, synopsis="", hidden=False, hidden_reason="",
                installed_at=os.path.getmtime(path),
                own=os.path.getmtime(path) > system_install_time() + GRACE_SECONDS))
    return found


_SIZE_RE = re.compile(r"([\d.]+)\s*([KMGT]?)(i?B)?", re.I)


def parse_size(text):
    """«1.2 GB» / «512 MB» / «940 kB» → بايت."""
    if not text:
        return None
    m = _SIZE_RE.search(text.replace("\u00a0", " "))
    if not m:
        return None
    try:
        value = float(m.group(1))
    except ValueError:
        return None
    unit = (m.group(2) or "").upper()
    factor = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3,
              "T": 1024 ** 4}.get(unit, 1)
    return int(value * factor)


def snap_name_from_exec(exec_line):
    """اسم حزمة snap من سطر Exec (snap run أولًا، وبعدين /snap/<name>/)."""
    text = exec_line or ""
    m = re.search(r"snap\s+run\s+([^\s]+)", text)
    if m:
        return m.group(1)
    m = re.search(r"/snap/([^/\s]+)/", text)
    if m and m.group(1) != "bin":
        return m.group(1)
    return ""


def flatpak_id_from_exec(exec_line):
    """معرّف تطبيق flatpak من سطر Exec (مع تجاهل الخيارات)."""
    m = re.search(r"flatpak\s+run\s+(.+)", exec_line or "")
    if not m:
        return ""
    for token in m.group(1).split():
        if token.startswith("-"):
            continue
        if "=" in token and "." not in token.split("=")[0]:
            continue
        return token
    return ""


def parse_snap_list(text):
    """{الاسم: النسخة} من مخرجات snap list."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("Name") or line.startswith("No snaps"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            out[parts[0]] = parts[1]
    return out


_SIZE_WITH_UNIT = re.compile(r"([\d.]+)\s*([KMGT])(?:i?B)?\b", re.I)


def parse_snap_info(text):
    """حجم الحزمة المثبتة من مخرجات snap info (الرقم اللي جنبه وحدة)."""
    for line in (text or "").splitlines():
        low = line.strip().lower()
        if not low.startswith("installed:"):
            continue
        m = _SIZE_WITH_UNIT.search(line)
        if m:
            return parse_size(m.group(0))
    return None


def parse_flatpak_list(text):
    """{المعرّف: (النسخة، الحجم بالبايت)} من flatpak list."""
    out = {}
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 3:
            continue
        app_id, version, size = parts[0], parts[1], parts[2]
        if not app_id or app_id.lower() == "application":
            continue
        out[app_id] = (version, parse_size(size))
    return out


def parse_snap_list_revs(text):
    """{الاسم: رقم المراجعة Rev} من مخرجات snap list."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("Name") or line.startswith("No snaps"):
            continue
        parts = line.split()
        if len(parts) >= 3:
            out[parts[0]] = parts[2]
    return out


def _snap_table():
    """(قايمة snap، أحجام) مرة واحدة، ولو snap مش موجود ترجع فاضية."""
    cache = getattr(_snap_table, "_cache", None)
    if cache is not None:
        return cache
    table, sizes = {}, {}
    _snap_table.revs = {}
    if shutil.which("snap"):
        _note("snap_list_begin")
        started = time.time()
        rc, out, _err = data.run(["snap", "list"], timeout=SNAP_LIST_TIMEOUT)
        _LAST_TIMING["snap_list"] = time.time() - started
        if rc == 0:
            table = parse_snap_list(out)
            _snap_table.revs = parse_snap_list_revs(out)
        _note("snap_list", _timing_snapshot())
    _snap_table._cache = (table, sizes)
    return table, sizes


def _snap_size(name):
    """حجم الـsnap: ملف .snap المسطّب أولًا (قراءة واحدة)، وبعدين snap info."""
    cache = getattr(_snap_size, "_cache", {})
    if name in cache:
        return cache[name]
    size = _snap_file_size(name)
    if size is not None:
        _LAST_TIMING["snap_from_file"] = _LAST_TIMING.get("snap_from_file", 0) + 1
    else:
        size = _snap_info_size(name)
    cache[name] = size
    _snap_size._cache = cache
    return size


def _snap_file_size(name):
    """حجم الـsnap من ملفه المسطّب: /var/lib/snapd/snaps/<name>_<rev>.snap."""
    rev = (getattr(_snap_table, "revs", {}) or {}).get(name)
    if rev:
        size = _file_size(os.path.join(SNAP_SNAPS_DIR,
                                       "%s_%s.snap" % (name, rev)))
        if size:
            return size
    try:
        entries = os.listdir(SNAP_SNAPS_DIR)
    except OSError:
        return None
    prefix = name + "_"
    best = None
    for entry in entries:
        if not (entry.startswith(prefix) and entry.endswith(".snap")):
            continue
        size = _file_size(os.path.join(SNAP_SNAPS_DIR, entry))
        if size and (best is None or size > best):
            best = size
    return best


_SNAP_INFO_STATE = {"spent": 0.0, "calls": 0}


def _dpkg_size(pkg):
    """حجم الحزمة: dpkg-query فورًا، وإلا du على ملفات الحزمة (بطيء — عند الطلب بس)."""
    rc, out, _err = data.run(["dpkg-query", "-W", "-f=${Installed-Size}\n", pkg],
                             timeout=20)
    text = (out or "").strip()
    if rc == 0 and text.isdigit() and int(text):
        return int(text) * 1024
    size, _step = data._size_from_list(pkg)
    return size


def _flatpak_size(app_id):
    """حجم تطبيق flatpak من flatpak list، وإلا من flatpak info (عند الطلب)."""
    if not shutil.which("flatpak"):
        return None
    rc, out, _err = data.run(["flatpak", "list", "--columns=application,size"],
                             timeout=10)
    if rc == 0:
        for line in (out or "").splitlines():
            parts = [p.strip() for p in line.split("\t")]
            if len(parts) >= 2 and parts[0] == app_id:
                return parse_size(parts[1])
    rc, out, _err = data.run(["flatpak", "info", "--show-size", app_id],
                             timeout=10)
    if rc == 0:
        return parse_size(out)
    return None


def compute_size(app, save=True):
    """الحجم الحقيقي لبرنامج — بيتحسب عند الطلب (تفاصيل) وبعدها بيتحفظ في كاش."""
    if app is None:
        return None
    if app.size_bytes is not None:
        return app.size_bytes
    size = None
    pkg = app.package or ""
    if pkg and app.kind == "snap":
        size = _snap_file_size(pkg) or _snap_info_size(pkg, budget=False)
    elif pkg and app.kind == "flatpak":
        size = _flatpak_size(pkg)
    elif pkg:
        size = _dpkg_size(pkg)
    if size is None:
        size = exec_file_size(app.exec or "")
    if size is not None:
        app.size_bytes = size
        app.size_pending = False
        if save:
            _remember_size(app)
    return size


def _snap_info_size(name, budget=True):
    """الحجم من snap info — بميزانية وقت، عشان ما يعلّقش فتح البرنامج."""
    state = _SNAP_INFO_STATE
    if budget and (state["calls"] >= SNAP_INFO_MAX_CALLS
                   or state["spent"] >= SNAP_INFO_BUDGET):
        return None
    if not shutil.which("snap"):
        return None
    _note("snap_info_begin", {"name": name})
    started = time.time()
    rc, out, _err = data.run(["snap", "info", name], timeout=SNAP_INFO_TIMEOUT)
    spent = time.time() - started
    state["calls"] += 1
    state["spent"] += spent
    _LAST_TIMING["snap_info"] = _LAST_TIMING.get("snap_info", 0.0) + spent
    _LAST_TIMING["snap_info_calls"] = state["calls"]
    _note("snap_info", {"name": name, "seconds": spent, "rc": rc})
    if rc == 0:
        return parse_snap_info(out)
    return None


def _read_flatpak_metadata(path):
    """قيم قسم [Application] من ملف metadata، أو None لو الملف مش مقروء."""
    values = {}
    section = ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1]
                    continue
                if section != "Application" or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    except OSError:
        return None
    return values or None


def flatpak_apps_from_files():
    """{المعرّف: (النسخة، الحجم)} من ملفات flatpak المسطّبة — من غير أي نداء."""
    found = {}
    for raw in FLATPAK_APP_DIRS:
        base = _expand(raw)
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for app_id in names:
            meta = _read_flatpak_metadata(
                os.path.join(base, app_id, "current", "active", "metadata"))
            if not meta:
                continue
            found.setdefault(app_id, ((meta.get("version") or "").strip(),
                                      None))
    return found


def _flatpak_table():
    """قوايم flatpak: الملفات الأول (فوري)، والنداء للأحجام بس لو فيه تطبيقات."""
    cache = getattr(_flatpak_table, "_cache", None)
    if cache is not None:
        return cache
    started = time.time()
    table = flatpak_apps_from_files()
    _LAST_TIMING["flatpak_files"] = time.time() - started
    _LAST_TIMING["flatpak_apps"] = len(table)
    _note("flatpak_files", _timing_snapshot())
    if table and shutil.which("flatpak"):
        _note("flatpak_list_begin")
        started = time.time()
        rc, out, _err = data.run(
            ["flatpak", "list", "--columns=application,version,size"],
            timeout=FLATPAK_LIST_TIMEOUT)
        _LAST_TIMING["flatpak_list"] = time.time() - started
        if rc == 0:
            for app_id, (version, size) in parse_flatpak_list(out).items():
                known = table.get(app_id) or ("", None)
                table[app_id] = (version or known[0], size)
        _note("flatpak_list", _timing_snapshot())
    _flatpak_table._cache = table
    return table


def exec_file_size(exec_line):
    """حجم الملف اللي في Exec (لو أمر مباشر)."""
    if not exec_line:
        return None
    first = exec_line.strip().split()[0]
    first = first.strip('"').strip("'")
    if not first or "%" in first:
        return None
    if not first.startswith("/"):
        found = shutil.which(first)
        if not found:
            return None
        first = found
    try:
        if os.path.isfile(first):
            return os.path.getsize(first)
    except OSError:
        return None
    return None


def _owner_package(path):
    """الحزمة المالكة لملف .desktop: (اسم الحزمة أو None، سبب)."""
    rc, out, _err = data.run(["dpkg", "-S", path], timeout=20)
    if rc != 0 or ":" not in out:
        return None, "الملف مش تابع لأي حزمة"
    pkgs = out.split(":", 1)[0].strip()
    first = pkgs.split(",")[0].strip()
    return (first or None), ""


def debug_stats():
    """إحصاءات آخر مسح: عدد الملفات في كل مجلد والمقبول والمرفوض وليه."""
    return [dict(s) for s in _LAST_STATS]


def _reset_aux_caches():
    """كاشات snap/flatpak بتتفضّى مع كل مسح عشان أي برنامج جديد يظهر فورًا."""
    _snap_table._cache = None
    _snap_table.revs = {}
    _snap_size._cache = {}
    _flatpak_table._cache = None
    _SNAP_INFO_STATE["spent"] = 0.0
    _SNAP_INFO_STATE["calls"] = 0


def startup_timing_path():
    """مسار ملف زمن الفتح: ~/.local/share/khaled-apps/startup-timing.txt."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "khaled-apps", STARTUP_TIMING_NAME)


def write_startup_timing(extra=None):
    """بيكتب زمن فتح القايمة في ملف نص بسيط، ويتكتب فوق نفسه كل مرة.

    extra: أزمنة إضافية من الواجهة (GTK، عرض القايمة) بالثواني.
    """
    from . import STARTED_AT, __version__
    timing = dict(_LAST_TIMING)
    combined = dict(_STARTUP_EXTRA)
    combined.update(extra or {})
    extra = combined
    if not timing:
        return None
    now = time.time()
    lines = ["مدير البرامج — زمن فتح القايمة",
             "الإصدار: %s" % __version__,
             "الوقت: %s" % time.strftime("%Y-%m-%d %H:%M:%S",
                                         time.localtime(now)),
             ""]

    def add(label, seconds, note=""):
        lines.append("%s: %.2f ث%s" % (label, seconds or 0.0,
                                       ("  (%s)" % note) if note else ""))

    add("ملفات .desktop", timing.get("desktop"),
        "%s ملف، %s مقبول" % (timing.get("desktop_files", 0),
                             timing.get("desktop_accepted", 0)))
    if "owners" in timing:
        add("الحزمة المالكة", timing.get("owners"),
            timing.get("owners_how", ""))
    if "dpkg_meta" in timing:
        add("بيانات الحزم", timing.get("dpkg_meta"),
            "%s حزمة بنداء واحد" % timing.get("dpkg_meta_count", 0))
    if "base_set" in timing:
        add("حزم أساس التوزيعة", timing.get("base_set"))
    add("snap", (timing.get("snap_list", 0.0)
                 + timing.get("snap_info", 0.0)),
        "قايمة %.2f ث، أحجام من الملفات: %s، snap info: %s نداء %.2f ث"
        % (timing.get("snap_list", 0.0), timing.get("snap_from_file", 0),
           timing.get("snap_info_calls", 0), timing.get("snap_info", 0.0)))
    add("flatpak", (timing.get("flatpak_files", 0.0)
                    + timing.get("flatpak_list", 0.0)),
        "ملفات %.2f ث (%s تطبيق)، قايمة %.2f ث"
        % (timing.get("flatpak_files", 0.0), timing.get("flatpak_apps", 0),
           timing.get("flatpak_list", 0.0)))
    add("بناء قائمة البرامج", timing.get("apps"),
        "أحجام مؤجلة للتفاصيل: %s" % timing.get("size_pending", 0))
    gtk = extra.get("gtk", timing.get("gtk"))
    if gtk is not None:
        add("الواجهة (GTK)", gtk)
    if "populate" in extra:
        add("عرض القايمة", extra.get("populate"))
    add("قراءة القايمة (المسح)", timing.get("scan"))
    add("الإجمالي من التشغيل", now - STARTED_AT)

    slow = timing.get("slowest") or []
    if slow:
        lines.append("")
        lines.append("أبطأ التطبيقات:")
        for seconds, name, _source in slow[:3]:
            lines.append("  %s: %.3f ث" % (name, seconds))

    path = startup_timing_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", errors="replace") as handle:
            handle.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
        return path
    except Exception:
        return None


def debug_timing():
    """أزمنة آخر مسح: إجمالي، والحزمة المالكة، وبيانات الحزم."""
    return dict(_LAST_TIMING)


def debug_text():
    lines = []
    for stat in _LAST_STATS:
        state = "موجود" if stat["exists"] else "مش موجود"
        lines.append("%s (%s) — ملفات: %d، مقبولة: %d"
                     % (stat["dir"], state, stat["files"], stat["accepted"]))
        for why, n in sorted(stat.get("rejected", {}).items()):
            lines.append("    مرفوض: %s = %d" % (why, n))
    return lines
