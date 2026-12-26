# -*- coding: utf-8 -*-
"""قايمة البرامج من ملفات .desktop نفسها.

الأساس: كل تطبيق له ملف .desktop بيظهر في قائمة التطبيقات — يبقى هو اللي
يتعرض هنا. مفيش اعتماد على apt-mark ولا على سجل apt ولا على «مين نزّل إيه».
"""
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

_LAST_STATS = []


class App(object):
    """تطبيق واحد كما يظهر في قائمة التطبيقات."""

    __slots__ = ("id", "name", "name_en", "comment", "exec", "icon",
                 "entry_path", "source", "package", "version", "size_bytes",
                 "category", "protected", "protected_reason", "group",
                 "origin", "can_remove", "remove_reason", "kind",
                 "desc_en", "desc_ar", "desc_source", "section",
                 "priority", "essential", "arch", "installed", "synopsis",
                 "hidden", "hidden_reason", "installed_at", "own",
                 "size_debug")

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


def scan(show_hidden=True, include_commands=False, force=False):
    """كل التطبيقات اللي ليها ملف .desktop.

    show_hidden: بضمّ اللي اتشال بسبب NoDisplay/Hidden، وعليه علامة مخفي.
    include_commands: بضمّ أوامر الطرفية من /usr/local/bin و~/.local/bin
    اللي مالهاش ملف .desktop.
    """
    stats = []
    apps = []
    seen_ids = {}
    accepted = []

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

    owners = _owners([item[0] for item in accepted])
    for path, meta, source, hidden_reason in accepted:
        app_id = _desktop_id(path)
        app = _build(path, app_id, meta, source, owners.get(path),
                     hidden_reason)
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

    _LAST_STATS[:] = stats
    apps.sort(key=lambda a: (a.category or "zzz", (a.name or "").lower()))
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
        try:
            oldest = None
            for name in os.listdir("/var/lib/dpkg/info")[:2000]:
                if not name.endswith(".list"):
                    continue
                mtime = os.path.getmtime(os.path.join("/var/lib/dpkg/info",
                                                      name))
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


def _owners(paths):
    """{مسار: اسم الحزمة} بنداء dpkg -S واحد."""
    if not paths:
        return {}
    out = {}
    rc, text, _err = data.run(["dpkg", "-S"] + paths, timeout=90)
    for line in (text or "").splitlines():
        if ": " not in line:
            continue
        pkgs, path = line.split(": ", 1)
        path = path.strip()
        first = pkgs.split(",")[0].strip()
        if first:
            out[path] = first
    return out


def _build(path, app_id, meta, source, owner=None, hidden_reason=""):
    """يبني App من ملف .desktop: الاسم والوصف والحجم والحزمة المالكة."""
    name = (meta.get("Name") or "").strip()
    name_ar = (meta.get("Name[ar]") or "").strip()
    comment = (meta.get("Comment[ar]") or meta.get("Comment") or "").strip()

    pkg = owner
    if pkg is None:
        pkg, _owner_why = _owner_package(path)
    protected, why_protected = False, ""
    version, size = "", None
    size_debug = []
    if pkg:
        info = data.dpkg_meta([pkg]).get(pkg) or {}
        version, size, size_debug = data.package_info(pkg)
        why = safety.protected_reason(pkg, info, data.base_set())
        if why:
            protected, why_protected = True, why

    # ---- مصادر بديلة للحجم والإصدار ----
    if not version or size is None:
        snap_name = snap_name_from_exec((meta.get("Exec") or ""))
        if snap_name:
            table, _sizes = _snap_table()
            version = version or table.get(snap_name, "")
            if size is None:
                size = _snap_size(snap_name)
        flat_id = flatpak_id_from_exec((meta.get("Exec") or ""))
        if flat_id:
            entry = _flatpak_table().get(flat_id)
            if entry:
                version = version or entry[0]
                if size is None:
                    size = entry[1]
    if size is None:
        size = exec_file_size(meta.get("Exec") or "")
    if not version:
        version = "غير معروف"

    can_remove = bool(pkg) and not protected
    if not pkg:
        remove_reason = ("الملف مش تابع لأي حزمة (سكربت أو .deb محلي)، "
                         "فالحذف مقفول. تقدر تشيله من سطح المكتب أو تنسخ الأمر.")
    elif protected:
        remove_reason = "حزمة محمية — الحذف ممنوع: %s" % why_protected
    else:
        remove_reason = ""

    return App(
        id=app_id, name=name_ar or name or app_id, name_en=name,
        comment=comment, exec=(meta.get("Exec") or "").strip(),
        icon=(meta.get("Icon") or "").strip(), entry_path=path,
        source=source, package=pkg, version=version, size_bytes=size,
        category=desktop.map_category(meta.get("Categories") or "")
        or desktop.NO_DESKTOP,
        protected=protected, protected_reason=why_protected,
        group="user", origin=source, can_remove=can_remove,
        remove_reason=remove_reason, kind=source,
        desc_en=comment, desc_ar=comment if comment else None,
        desc_source="", section="", priority="", essential="",
        arch="", installed=True, synopsis=comment,
        hidden=bool(hidden_reason), hidden_reason=hidden_reason,
        installed_at=_installed_at(path, pkg),
        own=_installed_at(path, pkg) > system_install_time() + GRACE_SECONDS,
        size_debug=size_debug)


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
            pkg = owners.get(path)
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


def _snap_table():
    """(قايمة snap، أحجام) مرة واحدة، ولو snap مش موجود ترجع فاضية."""
    cache = getattr(_snap_table, "_cache", None)
    if cache is not None:
        return cache
    table, sizes = {}, {}
    if shutil.which("snap"):
        rc, out, _err = data.run(["snap", "list"], timeout=30)
        if rc == 0:
            table = parse_snap_list(out)
    _snap_table._cache = (table, sizes)
    return table, sizes


def _snap_size(name):
    cache = getattr(_snap_size, "_cache", {})
    if name in cache:
        return cache[name]
    size = None
    if shutil.which("snap"):
        rc, out, _err = data.run(["snap", "info", name], timeout=30)
        if rc == 0:
            size = parse_snap_info(out)
    if size is None:
        link = "/snap/%s/current" % name
        try:
            real = os.path.realpath(link)
            total = 0
            for root, _dirs, files in os.walk(real):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        continue
            size = total or None
        except OSError:
            size = None
    cache[name] = size
    _snap_size._cache = cache
    return size


def _flatpak_table():
    cache = getattr(_flatpak_table, "_cache", None)
    if cache is not None:
        return cache
    table = {}
    if shutil.which("flatpak"):
        rc, out, _err = data.run(
            ["flatpak", "list", "--columns=application,version,size"],
            timeout=30)
        if rc == 0:
            table = parse_flatpak_list(out)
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


def debug_text():
    lines = []
    for stat in _LAST_STATS:
        state = "موجود" if stat["exists"] else "مش موجود"
        lines.append("%s (%s) — ملفات: %d، مقبولة: %d"
                     % (stat["dir"], state, stat["files"], stat["accepted"]))
        for why, n in sorted(stat.get("rejected", {}).items()):
            lines.append("    مرفوض: %s = %d" % (why, n))
    return lines
