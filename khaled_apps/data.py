# -*- coding: utf-8 -*-
"""data.py — قراءة البرامج المثبّتة على الجهاز (apt / snap / flatpak)."""
from __future__ import annotations

import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import time

from . import arabic
from .safety import BASE_SEED, protected_reason, valid_name

KIND_LABELS = {
    "apt": "apt",
    "snap": "snap",
    "flatpak": "flatpak",
}

BASE_CACHE_TTL = 7 * 24 * 3600  # أسبوع


def _env():
    e = dict(os.environ)
    e.update({
        "LC_ALL": "C", "LANG": "C", "LANGUAGE": "C",
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    })
    return e


def run(cmd, timeout=60):
    """(رمز الخروج، المخرجات، الأخطاء). لا يستخدم shell أبدًا."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, env=_env())
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", "الأمر غير موجود: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "انتهت المدة"
    except Exception as exc:  # pragma: no cover
        return 1, "", str(exc)


class Pkg(object):
    """برنامج واحد كما يُعرض في القائمة."""

    __slots__ = ("name", "kind", "version", "size_bytes", "desc_en", "desc_ar",
                 "desc_source", "synopsis", "section", "priority", "essential",
                 "arch", "installed", "group", "category",
                 "protected", "protected_reason", "origin")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    @property
    def title(self):
        return self.name

    @property
    def description(self):
        """الوصف للعرض: عربي لو موجود، وإلا الإنجليزي."""
        return self.desc_ar or self.synopsis or self.desc_en or ""

    @property
    def description_lang(self):
        return "ar" if self.desc_ar else "en"

    @property
    def group_label(self):
        return ("البرامج المثبتة من المستخدم" if self.group == "user"
                else "برامج النظام")

    def accessible_name(self):
        """اسم قصير لأوركا: اسم البرنامج ونوعه وبس. التفاصيل على «تفاصيل»."""
        kind = KIND_LABELS.get(self.kind, self.kind)
        return "%s، %s" % (self.name, kind)

    def to_dict(self):
        return {
            "name": self.name, "kind": self.kind, "version": self.version,
            "size_bytes": self.size_bytes, "description": self.description,
            "description_ar": self.desc_ar, "description_en": self.synopsis or self.desc_en,
            "description_source": self.desc_source, "section": self.section,
            "priority": self.priority, "installed": self.installed,
            "group": self.group,
        }


# --------------------------------------------------------------------------
# dpkg
# --------------------------------------------------------------------------
_DPKG_FMT = ("${Package}\t${Version}\t${Installed-Size}\t${Priority}\t"
             "${Essential}\t${Section}\t${Architecture}\t${db:Status-Abbrev}\t"
             "${Description}\n")


def dpkg_meta(names=None):
    """بيانات الحزم من dpkg. names=None يعني كل الحزم المثبّتة."""
    cmd = ["dpkg-query", "-W", "-f=" + _DPKG_FMT]
    if names:
        cmd.extend(names)
    rc, out, err = run(cmd, timeout=90)
    result = {}
    if not out:
        return result
    for rec in re.split(r"\n(?=\S)", out):
        rec = rec.rstrip("\n")
        if not rec.strip():
            continue
        parts = rec.split("\t", 8)
        if len(parts) < 8:
            continue
        name = parts[0].strip()
        if not name:
            continue
        desc = parts[8] if len(parts) > 8 else ""
        status = (parts[7] or "").strip()
        installed = status.startswith("ii")
        synopsis, longdesc = arabic.split_description(desc)
        result[name] = {
            "version": parts[1].strip(),
            "size_kb": int(parts[2]) if parts[2].strip().isdigit() else None,
            "priority": parts[3].strip(),
            "essential": parts[4].strip(),
            "section": parts[5].strip(),
            "arch": parts[6].strip(),
            "status": status,
            "installed": installed,
            "synopsis": synopsis,
            "long": longdesc,
            "desc": desc,
        }
    return result


def package_info(pkg):
    """(الإصدار، الحجم بالبايت، خطوات التشخيص) لحزمة واحدة.

    المصادر بالترتيب: dpkg-query -W، ثم dpkg-query -s، ثم du على ملفات الحزمة.
    خطوات التشخيص: [(الخطوة، الأمر، المخرجات الخام، الخطأ، كود الخروج)]
    """
    steps = []
    version, size = "", None

    fmt = "${Package}\t${Version}\t${Installed-Size}\n"
    cmd = ["dpkg-query", "-W", "-f=" + fmt, pkg]
    rc, out, err = run(cmd)
    steps.append(("dpkg-query -W (الحجم)", " ".join(cmd[:3]) + " " + pkg,
                  (out or "").strip()[:200], (err or "").strip()[:160], rc))
    fields = (out or "").strip().split("\t")
    if len(fields) >= 3:
        version = fields[1].strip()
        if fields[2].strip().isdigit():
            size = int(fields[2].strip()) * 1024

    if not version or not size:
        cmd2 = ["dpkg-query", "-s", pkg]
        rc2, out2, err2 = run(cmd2)
        steps.append(("dpkg-query -s (control)", " ".join(cmd2),
                      (out2 or "").strip()[:400], (err2 or "").strip()[:160],
                      rc2))
        for line in (out2 or "").splitlines():
            if line.startswith("Version:") and not version:
                version = line.split(":", 1)[1].strip()
            elif line.startswith("Installed-Size:") and size is None:
                value = line.split(":", 1)[1].strip()
                if value.isdigit():
                    size = int(value) * 1024

    if size is None:
        size, step = _size_from_list(pkg)
        steps.append(step)

    steps.append(("النتيجة", "", "الإصدار=%s الحجم=%s بايت"
                  % (version or "غير معروف",
                     size if size is not None else "غير معروف"), "", 0))
    return version, size, steps


def _size_from_list(pkg):
    """الحجم من du على الملفات اللي في /var/lib/dpkg/info/<pkg>.list."""
    path = "/var/lib/dpkg/info/%s.list" % pkg
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            paths = [line.strip() for line in f if line.strip()]
    except OSError:
        return None, ("du على ملفات الحزمة", "قائمة الملفات مش موجودة: " + path,
                      "", "", 1)

    total = 0
    raw = ""
    rc_all = 0
    for start in range(0, len(paths), 200):
        chunk = paths[start:start + 200]
        rc, out, err = run(["du", "-skc"] + chunk, timeout=60)
        rc_all = rc_all or rc
        if out:
            last = [l for l in out.strip().splitlines() if l][-1:]
            if last:
                parts = last[0].split()
                if parts and parts[0].isdigit():
                    total += int(parts[0])
                raw = last[0][:120]
        if err:
            raw += " | " + err.strip()[:80]
    size = total * 1024 if total else None
    return size, ("du -skc على %d ملف" % len(paths), "du -skc", raw, "", rc_all)


def size_of(names):
    """مجموع الحجم بالبايت لمجموعة حزم (من dpkg)."""
    if not names:
        return None
    meta = dpkg_meta(list(names))
    total = 0
    found = False
    for n in names:
        kb = (meta.get(n) or {}).get("size_kb")
        if kb:
            total += kb * 1024
            found = True
    return total if found else None


# --------------------------------------------------------------------------
# قائمة أساس التوزيعة
# --------------------------------------------------------------------------
BASE_ROOTS = ("ubuntu-minimal", "ubuntu-standard", "ubuntu-desktop-minimal",
              "ubuntu-desktop", "gnome-core")

_BASE_CACHE = None


def _base_cache_path():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "khaled-apps", "base-list.json")


def base_set(force=False):
    """حزم أساس التوزيعة: قائمة ثابتة + تبعيات ubuntu-minimal/desktop على الجهاز."""
    global _BASE_CACHE
    if _BASE_CACHE is not None and not force:
        return _BASE_CACHE

    path = _base_cache_path()
    if not force:
        try:
            with open(path) as f:
                data = json.load(f)
            if time.time() - data.get("ts", 0) < BASE_CACHE_TTL:
                _BASE_CACHE = set(data.get("packages", [])) | BASE_SEED
                return _BASE_CACHE
        except Exception:
            pass

    result = set(BASE_SEED)
    meta = dpkg_meta()
    for name, m in meta.items():
        if m.get("essential") == "yes":
            result.add(name)

    roots = [r for r in BASE_ROOTS if r in meta]
    if roots and shutil.which("apt-cache"):
        rc, out, err = run(
            ["apt-cache", "depends", "--recurse", "--no-recommends",
             "--no-suggests", "--no-conflicts", "--no-breaks",
             "--no-replaces", "--no-enhances"] + roots,
            timeout=45)
        if rc == 0 and out:
            for line in out.splitlines():
                m = re.match(r"^\s*\|?(?:Pre)?Depends:\s*(\S+)\s*$", line)
                if m:
                    dep = m.group(1).strip()
                    if dep and not dep.startswith("<"):
                        result.add(dep)

    _BASE_CACHE = result
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"ts": time.time(), "packages": sorted(result)}, f)
    except Exception:
        pass
    return result


# --------------------------------------------------------------------------
# قراءة المصادر
# --------------------------------------------------------------------------
_TECH_RE = re.compile(r"^(lib|python3-|fonts-)")


def _is_auto_tech(name, auto_set):
    """lib*/python3-*/fonts* التي سُحبت تلقائيًا كمكتبات تبعية."""
    return bool(_TECH_RE.match(name)) and name in auto_set


# --------------------------------------------------------------------------
# سجل apt: مين اتسطّب إمتى (المصدر الأساسي لتعريف «المستخدم»)
# --------------------------------------------------------------------------
_HISTORY_GLOBS = ("/var/log/apt/history.log", "/var/log/apt/history.log.*")

_INSTALL_RE = re.compile(r"^Install:\s*(.+)$", re.M)
_ITEM_RE = re.compile(r"([^\s,]+?)(?::[A-Za-z0-9]+)?\s*\(([^()]*)\)")
_START_RE = re.compile(r"^Start-Date:\s*(.+)$", re.M)


def apt_history_paths():
    """ملفات سجل apt، الأحدث الأول. تقدر توجّهها بـ KHALED_APT_HISTORY."""
    override = os.environ.get("KHALED_APT_HISTORY")
    if override:
        if os.path.isdir(override):
            return sorted(glob.glob(os.path.join(override, "history.log*")),
                          reverse=True)
        return [override]
    paths = []
    for pattern in _HISTORY_GLOBS:
        paths.extend(glob.glob(pattern))
    return sorted(set(paths), reverse=True)


def _read_history(path):
    try:
        if path.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def parse_history(text):
    """(اسم الحزمة → {"date": ..., "automatic": bool}) من نص سجل apt."""
    out = {}
    for block in re.split(r"\n(?=Start-Date:)", text):
        m_date = _START_RE.search(block)
        date = m_date.group(1).strip() if m_date else ""
        for m in _INSTALL_RE.finditer(block):
            line = m.group(1)
            items = {}
            for item in _ITEM_RE.finditer(line):
                name = item.group(1).split(":")[0].strip()
                if name:
                    items[name] = "automatic" in item.group(2).lower()
            if not items:
                # سطر قديم بدون أقواس: نفصل على الفواصل بس
                for piece in line.split(","):
                    name = piece.strip().split(" ")[0].split(":")[0]
                    if name:
                        items[name] = "automatic" in piece.lower()
            for name, automatic in items.items():
                prev = out.get(name)
                if prev is None or (date and
                                    (not prev["date"] or date < prev["date"])):
                    out[name] = {"date": date, "automatic": automatic}
    return out


def history_installs(paths=None):
    """كل حزمة ظهرت في سطر Install: في أي سجل، مع أول تاريخ وأول علم تلقائي."""
    merged = {}
    for path in (paths if paths is not None else apt_history_paths()):
        for name, info in parse_history(_read_history(path)).items():
            prev = merged.get(name)
            if prev is None or (info["date"] and
                                (not prev["date"] or info["date"] < prev["date"])):
                merged[name] = info
    return merged


def system_install_time():
    """وقت أول تسطيب للنظام: mtime بتاع /var/log/installer، وإلا أقدم Start-Date."""
    for path in ("/var/log/installer", "/var/log/installer/version"):
        try:
            return os.path.getmtime(path)
        except OSError:
            continue
    dates = [i["date"] for i in history_installs().values() if i.get("date")]
    if dates:
        try:
            return time.mktime(time.strptime(min(dates)[:19],
                                             "%Y-%m-%d  %H:%M:%S"))
        except ValueError:
            pass
    return 0.0


def user_candidates():
    """اتحاد المصادر: ({اسم: مجموعة المصادر}، تقرير لكل مصدر)."""
    report = []
    origins = {}

    def add(names, label):
        for n in names:
            origins.setdefault(n, set()).add(label)

    manual = set()
    rc, out, err = run(["apt-mark", "showmanual"], timeout=60)
    if rc == 0:
        manual = set(l.strip() for l in out.splitlines() if l.strip())
    report.append({"source": "apt-mark showmanual", "count": len(manual),
                   "sample": sorted(manual)[:10], "rc": rc,
                   "error": err.strip()[:160]})
    add(manual, "apt-mark")

    hist = history_installs()
    since = system_install_time()
    hist_after = set()
    for name, info in hist.items():
        stamp = info.get("date") or ""
        if not since or not stamp:
            hist_after.add(name)
            continue
        try:
            when = time.mktime(time.strptime(stamp[:19], "%Y-%m-%d  %H:%M:%S"))
        except ValueError:
            hist_after.add(name)
            continue
        if when >= since - 60:          # هامش دقيقة
            hist_after.add(name)
    report.append({"source": "سجل apt (Install: بعد التسطيب)", "count": len(hist_after),
                   "sample": sorted(hist_after)[:10], "rc": 0, "error": "",
                   "files": apt_history_paths()[:6]})
    add(hist_after, "سجل apt")

    ext = set(_manual_from_extended_states())
    report.append({"source": "extended_states (خطة بديلة)", "count": len(ext),
                   "sample": sorted(ext)[:10], "rc": 0, "error": ""})
    if not origins:
        add(ext, "extended_states")
    auto_flags = dict((n, bool(i.get("automatic"))) for n, i in hist.items())
    return origins, report, auto_flags


def _manual_from_extended_states():
    """الحزم اليدوية من ملف apt نفسه — ما بيعتمدش على مخرجات apt-mark."""
    auto = set()
    current = None
    try:
        with open("/var/lib/apt/extended_states", "r",
                  encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith("Package:"):
                    current = line.split(":", 1)[1].strip()
                elif line.startswith("Auto-Installed:") and current:
                    if line.split(":", 1)[1].strip() == "1":
                        auto.add(current)
    except OSError:
        return []
    rc, out, _err = run(["dpkg-query", "-W",
                         "-f=${Package}\t${db:Status-Abbrev}\n"], timeout=90)
    if rc != 0 and not out:
        return []
    manual = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name = parts[0].strip()
        if name and parts[1].strip().startswith("ii") and name not in auto:
            manual.append(name)
    return manual


def apt_manual_packages(include_technical=False):
    """البرامج المثبّتة يدويًا عبر apt، بعد استبعاد حزم النظام."""
    origins, source_report, auto_flags = user_candidates()
    manual = sorted(origins)
    source = "المصادر المدمجة"
    if not manual:
        # كل المصادر فشلت: نرجع لكل حزمة ليها .desktop (تحت)
        _CACHE.setdefault("errors", []).append(
            "مش قادر أحدد مين البرامج اللي إنت مسطّبها: كل المصادر رجّعت صفر "
            "(apt-mark و سجل apt و extended_states).")

    rc2, out2, _ = run(["apt-mark", "showauto"], timeout=60)
    auto_set = set(l.strip() for l in out2.splitlines() if l.strip()) if rc2 == 0 else set()

    base = base_set()
    meta = dpkg_meta(manual)
    translations = arabic.apt_arabic_descriptions()

    # استيراد متأخر لتفادي الاستيراد الدائري (desktop يستورد data)
    from . import desktop as _desktop
    try:
        with_icon = _desktop.index()
    except Exception as exc:      # ما نتجاهلش الخطأ بصمت — يتسجل ويتعرض
        with_icon = {}
        _CACHE.setdefault("errors", []).append(
            "فهرس ملفات .desktop فشل: %s" % exc)

    diag_steps = []
    for item in source_report:
        note = "أول 10: " + ("، ".join(item["sample"]) if item["sample"] else "(صفر)")
        if item.get("error"):
            note += " | خطأ: " + item["error"]
        if item.get("files"):
            note += " | ملفات: " + "، ".join(item["files"])
        diag_steps.append((item["source"], item["count"], note))
    diag_steps.append(("اتحاد المصادر قبل الفلترة", len(manual),
                       "من %s" % source if manual else "صفر"))
    dropped = {"اسم غير صالح": 0, "مش لاقي بياناتها في dpkg": 0,
               "مش مثبّتة فعلاً": 0, "Essential": 0, "Priority required/important": 0,
               "من أساس التوزيعة": 0, "في قايمة المنع": 0,
               "مكتبة مسحوبة تلقائيًا": 0,
               "تبعية مسحوبة تلقائيًا (من سجل apt)": 0}

    protected_count = 0
    pkgs = []
    for name in manual:
        if not valid_name(name):
            dropped["اسم غير صالح"] += 1
            continue
        m = meta.get(name)
        if not m:
            dropped["مش لاقي بياناتها في dpkg"] += 1
            continue
        if not m.get("installed", True):
            dropped["مش مثبّتة فعلاً"] += 1
            continue
        # استبعاد حزم النظام
        if m.get("essential") == "yes":
            dropped["Essential"] += 1
            continue
        if (m.get("priority") or "").lower() in ("required", "important"):
            dropped["Priority required/important"] += 1
            continue
        if name in base:
            dropped["من أساس التوزيعة"] += 1
            continue
        # الحزمة المحمية بتظهر في القايمة بعلامة «محمي»، والحذف مقفول عليها
        why_protected = protected_reason(name, m, base)
        if not include_technical and _is_auto_tech(name, auto_set):
            dropped["مكتبة مسحوبة تلقائيًا"] += 1
            continue
        # تبعية سُحبت تلقائيًا (من سجل apt) وملهاش ملف .desktop = مش برنامج
        if (auto_flags.get(name) and not with_icon.get(name)
                and "apt-mark" not in origins.get(name, ())):
            dropped["تبعية مسحوبة تلقائيًا (من سجل apt)"] += 1
            continue

        synopsis = m.get("synopsis", "")
        ar, src = arabic.arabic_for(name, synopsis, translations)
        size = m.get("size_kb")
        pkgs.append(Pkg(
            name=name, kind="apt", version=m.get("version", ""),
            size_bytes=(size * 1024) if size else None,
            desc_en=m.get("long") or synopsis, desc_ar=ar or None,
            desc_source=src, synopsis=synopsis, section=m.get("section", ""),
            priority=m.get("priority", ""), essential=m.get("essential", ""),
            arch=m.get("arch", ""), installed=True,
            group="user" if with_icon.get(name) else "system",
            category=(_desktop.category_for(name) if with_icon.get(name)
                      else _desktop.NO_DESKTOP),
            protected=bool(why_protected),
            protected_reason=why_protected,
            origin=" + ".join(sorted(origins.get(name, ()))),
        ))
        if why_protected:
            protected_count += 1

    diag_steps.append(("فيه ملف .desktop", len(with_icon), ""))
    diag_steps.append(("حزم محمية (بتظهر بعلامة «محمي»)", protected_count,
                       "الحذف ممنوع عليها"))
    for label, n in dropped.items():
        diag_steps.append(("استبعدت: " + label, n, ""))
    diag_steps.append(("باقي بعد الفلترة", len(pkgs), ""))

    # ---- تصنيف مؤقت: لو ولا حزمة apt اتطابقت مع .desktop ----
    # (حزم snap بتتحسب «مستخدم» دايمًا، فما ينفعش نستنى القسم يبقى فاضي خالص)
    apt_users = [p for p in pkgs if p.group == "user" and p.kind == "apt"]
    if pkgs and 0 < len(apt_users) < 5:
        # أقل من 5 برامج: التصنيف مش موثوق، نعرض كل الحزم كأنها للمستخدم
        for p in pkgs:
            if p.group != "user":
                p.group = "user"
                p.origin = (p.origin or "") + " + تصنيف مؤقت"
        _CACHE.setdefault("errors", []).append(
            "التصنيف طلع %d برنامج بس، فده تصنيف مؤقت: بعرض كل الحزم "
            "المثبتة يدويًا في قسم المستخدم." % len(apt_users))
        diag_steps.append(("تصنيف مؤقت (أقل من 5 برامج)", len(pkgs),
                           "بيانات .desktop مش كفاية على الجهاز ده"))
        _CACHE["diag"] = diag_steps
    if pkgs and not apt_users:
        if not with_icon:
            why = ("مفيش أي ملف .desktop اتقرأ على الجهاز، فمش قادر أفرّق بين "
                   "برامجك وبرامج النظام")
        else:
            why = ("ملفات .desktop موجودة، لكن ولا حزمة من برامجك اتطابقت معاها")
        for p in pkgs:
            p.group = "user"
            p.origin = (p.origin or "") + " + تصنيف مؤقت"
        diag_steps.append(("تصنيف احتياطي (الكل في قسم المستخدم)", len(pkgs), why))
        _CACHE.setdefault("errors", []).append(
            "التصنيف التلقائي ما اشتغلش (%s)؛ عرضت كل البرامج اليدوية في "
            "قسم «البرامج المثبتة من المستخدم»." % why)

    _CACHE["diag"] = diag_steps
    return pkgs


def explain(name):
    """كل خطوة مرت على الحزمة: (الخطوة، عدّت؟، ملاحظة)."""
    rows = []
    origins, _report, auto_flags = user_candidates()
    rows.append(("جاية من مصدر إيه؟", name in origins,
                 "، ".join(sorted(origins.get(name, ()))) or "مش في أي مصدر"))

    meta = dpkg_meta([name]).get(name)
    rows.append(("موجودة في dpkg", bool(meta), (meta or {}).get("status", "")))
    if not meta:
        return rows

    rows.append(("مثبّتة فعلاً", bool(meta.get("installed", True)),
                 meta.get("status", "")))
    rows.append(("مش Essential", meta.get("essential") != "yes",
                 "Essential=%s" % meta.get("essential", "")))
    prio = (meta.get("priority") or "").lower()
    rows.append(("Priority مش required/important",
                 prio not in ("required", "important"), "Priority=%s" % prio))

    base = base_set()
    rows.append(("مش من أساس التوزيعة", name not in base,
                 "من أساس التوزيعة" if name in base else ""))

    why_protected = protected_reason(name, meta, base)
    rows.append(("محمية؟", not why_protected,
                 why_protected or "مش محمية"))

    rows.append(("تبعية تلقائية وملهاش .desktop",
                 not auto_flags.get(name, False),
                 "اتسطّبت تلقائيًا كتبعية" if auto_flags.get(name) else ""))

    from . import desktop as _desktop
    try:
        idx = _desktop.index()
        errors = _desktop.index_errors()
    except Exception as exc:
        idx, errors = {}, [str(exc)]
    rows.append(("ليها ملف .desktop", bool(idx.get(name)),
                 "، ".join(idx.get(name, [])[:2]) or "مفيش"))
    if errors:
        rows.append(("أخطاء فهرس .desktop", False, "؛ ".join(errors[:3])))

    entries = len(idx)
    rows.append(("عدد الحزم اللي ليها .desktop", entries > 0,
                 "%d حزمة" % entries))

    if why_protected:
        verdict = "محمية — بتظهر بعلامة «محمي» والحذف ممنوع"
    elif idx.get(name):
        verdict = "برنامج مستخدم (ليها .desktop)"
    else:
        verdict = "بتتحسب من برامج النظام (مفيش .desktop)"
    rows.append(("التصنيف النهائي", True, verdict))
    return rows


def snap_packages():
    """تطبيقات snap. تُرجع [] لو snap غير مثبّت."""
    exe = shutil.which("snap")
    if not exe:
        return []
    rc, out, err = run([exe, "list"], timeout=60)
    if rc != 0:
        return []
    lines = out.splitlines()
    pkgs = []
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.lower().startswith("name "):
            continue
        if s.lower().startswith("no snaps are installed"):
            continue
        if s.lower().startswith("error"):
            continue
        parts = s.split()
        if len(parts) < 2:
            continue
        name, version = parts[0], parts[1]
        if not valid_name(name):
            continue
        notes = parts[5] if len(parts) > 5 else ""
        if "disabled" in notes:
            continue  # مراجعة قديمة معطّلة لنفس التطبيق
        publisher = parts[4] if len(parts) > 4 else ""
        ar, src = arabic.arabic_for(name, "", None)
        pkgs.append(Pkg(
            name=name, kind="snap", version=version, size_bytes=None,
            desc_en="تطبيق snap" + ((" — ناشر: %s" % publisher) if publisher else ""),
            desc_ar=ar or None, desc_source=src,
            synopsis="تطبيق snap", section="snap", priority="", essential="no",
            arch="", installed=True, group="user",
            category=_snap_category(name),
        ))
    return pkgs


def _snap_category(name):
    from . import desktop as _desktop
    try:
        return _desktop.category_for(name, "snap")
    except Exception:
        return _desktop.NO_CATEGORY


def _flatpak_category(app_id):
    from . import desktop as _desktop
    try:
        return _desktop.category_for(app_id, "flatpak")
    except Exception:
        return _desktop.NO_CATEGORY


def flatpak_packages():
    """تطبيقات flatpak المثبّتة للمستخدم. تُرجع [] لو flatpak غير مثبّت."""
    exe = shutil.which("flatpak")
    if not exe:
        return []
    cols = "application,name,version,size,origin,branch"
    rc, out, err = run([exe, "list", "--app", "--columns=" + cols], timeout=60)
    pkgs = []
    if rc == 0 and out.strip():
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            app_id = parts[0].strip()
            if not app_id or not valid_name(app_id):
                continue
            name = parts[1].strip() or app_id
            version = parts[2].strip() if len(parts) > 2 else ""
            size = _parse_flatpak_size(parts[3].strip() if len(parts) > 3 else "")
            origin = parts[4].strip() if len(parts) > 4 else ""
            ar, src = arabic.arabic_for(app_id, "", None)
            if not ar:
                ar, src = arabic.arabic_for(name.lower(), "", None)
            pkgs.append(Pkg(
                name=app_id, kind="flatpak", version=version, size_bytes=size,
                desc_en="تطبيق flatpak" + ((" — المصدر: %s" % origin) if origin else ""),
                desc_ar=ar or None, desc_source=src,
                synopsis=name, section="flatpak", priority="", essential="no",
                arch="", installed=True, group="user",
                category=_flatpak_category(app_id),
            ))
        return pkgs

    # خطة بديلة: المخرجات الافتراضية
    rc, out, err = run([exe, "list", "--app"], timeout=60)
    if rc != 0:
        return []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        app_id = parts[0].strip()
        if not valid_name(app_id):
            continue
        pkgs.append(Pkg(
            name=app_id, kind="flatpak", version="", size_bytes=None,
            desc_en="تطبيق flatpak", desc_ar=None, desc_source="",
            synopsis=app_id, section="flatpak", priority="", essential="no",
            arch="", installed=True, group="user",
            category=_flatpak_category(app_id),
        ))
    return pkgs


def _parse_flatpak_size(text):
    if not text:
        return None
    m = re.search(r"([\d.]+)\s*([KMGT]?)i?B", text, re.I)
    if not m:
        return None
    try:
        val = float(m.group(1))
    except ValueError:
        return None
    unit = (m.group(2) or "").upper()
    mult = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}[unit]
    return int(val * mult)


# --------------------------------------------------------------------------
# الواجهة العامة
# --------------------------------------------------------------------------
_CACHE = {"packages": None, "ts": 0.0}
_CACHE_TTL = 120  # ثانيتان كافيتان؟ لا: دقيقتان


def list_packages(force=False):
    """كل البرامج المثبّتة يدويًا على الجهاز."""
    now = time.time()
    if not force and _CACHE["packages"] is not None and now - _CACHE["ts"] < _CACHE_TTL:
        return _CACHE["packages"]

    pkgs = []
    # أخطاء التصنيف اللي سجّلتها apt_manual_packages قبل كده لازم تفضل ظاهرة
    errors = list(_CACHE.get("errors") or [])
    try:
        pkgs.extend(apt_manual_packages())
    except Exception as exc:
        errors.append("apt: %s" % exc)
    try:
        pkgs.extend(snap_packages())
    except Exception as exc:
        errors.append("snap: %s" % exc)
    try:
        pkgs.extend(flatpak_packages())
    except Exception as exc:
        errors.append("flatpak: %s" % exc)

    from . import desktop as _desktop
    try:
        errors.extend(_desktop.index_errors())
    except Exception:
        pass
    pkgs.sort(key=lambda p: (0 if p.group == "user" else 1,
                             _desktop.category_rank(getattr(p, "category", "")),
                             p.name.lower(), p.kind))
    _CACHE["packages"] = pkgs
    _CACHE["ts"] = now
    # شيل التكرار مع الحفاظ على الترتيب
    seen = set()
    _CACHE["errors"] = [e for e in errors if not (e in seen or seen.add(e))]
    return pkgs


def last_errors():
    return _CACHE.get("errors") or []


def diag():
    """خطوات الفلترة وعدد الحزم عند كل خطوة — لـ `khaled-apps list --debug`."""
    return list(_CACHE.get("diag") or [])


def get_package(name, kind=None):
    for p in list_packages():
        if p.name == name and (kind is None or p.kind == kind):
            return p
    return None


def refresh():
    _CACHE["packages"] = None
    _CACHE["ts"] = 0.0
    return list_packages(force=True)


def sources_available():
    return {
        "apt": shutil.which("apt-mark") is not None and shutil.which("dpkg-query") is not None,
        "snap": shutil.which("snap") is not None,
        "flatpak": shutil.which("flatpak") is not None,
    }
