# -*- coding: utf-8 -*-
"""safety.py — قائمة الحظر وفحص الإزالة.

كل قرار إزالة في البرنامج يمر من هنا. القاعدة الوحيدة:
    أي شك = رفض.

لا يُنفَّذ أي أمر حذف من هذا الملف. هذا الملف يحلّل فقط ويقرّر:
هل يُسمح بالإزالة؟ وما الحزم التي ستُزال فعلًا؟
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess

APT_GET = "/usr/bin/apt-get"

# اسم حزمة/تطبيق مقبول: حروف وأرقام و + . _ @ -
# يمنع المسافات و ; | & $ ` ( ) < > ' " \ / والبداية بشرطة.
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9+._@-]{0,199}$")

# عدد الحزم الذي فوقه نعتبر العملية "كبيرة" ونحذّر المستخدم بصراحة (لا نرفض).
BIG_REMOVAL_WARN = 10
# فوق هذا العدد من الحزم ننبّه على أن الإزالة ستسحب تبعيات
CASCADE_WARN = 3


# --------------------------------------------------------------------------
# قائمة الحظر
# --------------------------------------------------------------------------

# حزم ممنوعة بالاسم الدقيق -> التصنيف بالعربي (يُعرض للمستخدم)
PROTECTED_EXACT = {
    # --- نواة النظام ---
    "systemd": "نواة النظام (systemd)",
    "systemd-sysv": "نواة النظام (systemd)",
    "systemd-timesyncd": "خدمة ضبط الوقت في النظام",
    "systemd-resolved": "خدمة تحويل أسماء الشبكة في النظام",
    "systemd-oomd": "حماية النظام من نفاد الذاكرة",
    "udev": "تعريف الأجهزة في النظام",
    "dbus": "ناقل الرسائل بين برامج النظام",
    "dbus-daemon": "ناقل الرسائل بين برامج النظام",
    "dbus-user-session": "ناقل رسائل جلسة المستخدم",
    "dbus-x11": "ناقل رسائل جلسة المستخدم",
    "polkitd": "خدمة الصلاحيات (polkit)",
    "policykit-1": "خدمة الصلاحيات (polkit)",
    "pkexec": "أداة تنفيذ الأوامر بصلاحيات المدير",
    "sudo": "أداة تنفيذ الأوامر بصلاحيات المدير",
    "login": "تسجيل الدخول إلى النظام",
    "passwd": "إدارة كلمات المرور",
    "adduser": "إدارة المستخدمين",
    "base-files": "ملفات أساس نظام التشغيل",
    "base-passwd": "ملفات أساس نظام التشغيل",
    "bash": "الصدفة الأساسية للنظام",
    "dash": "الصدفة الأساسية للنظام",
    "coreutils": "أوامر النظام الأساسية",
    "util-linux": "أوامر النظام الأساسية",
    "mount": "تركيب أنظمة الملفات",
    "e2fsprogs": "أدوات نظام الملفات",
    "findutils": "أوامر النظام الأساسية",
    "grep": "أوامر النظام الأساسية",
    "sed": "أوامر النظام الأساسية",
    "gzip": "أوامر النظام الأساسية",
    "tar": "أوامر النظام الأساسية",
    "diffutils": "أوامر النظام الأساسية",
    "debianutils": "أوامر النظام الأساسية",
    "hostname": "اسم الجهاز في الشبكة",
    "init-system-helpers": "أدوات بدء النظام",
    "sysvinit-utils": "أدوات بدء النظام",
    "libc6": "المكتبة الأساسية للنظام (glibc)",
    "libc-bin": "المكتبة الأساسية للنظام (glibc)",
    "libcrypt1": "المكتبة الأساسية للنظام",
    "zlib1g": "المكتبة الأساسية للنظام",
    "libgcc-s1": "المكتبة الأساسية للنظام",
    "libstdc++6": "المكتبة الأساسية للنظام",
    "ncurses-base": "المكتبة الأساسية للنظام",
    "ncurses-bin": "المكتبة الأساسية للنظام",
    "perl-base": "المكتبة الأساسية للنظام",
    "bsdutils": "أوامر النظام الأساسية",
    # --- إدارة الحزم (البرنامج نفسه يعتمد عليها) ---
    "apt": "مدير الحزم نفسه (apt)",
    "apt-utils": "مدير الحزم نفسه (apt)",
    "dpkg": "مدير الحزم نفسه (dpkg)",
    "gpgv": "التحقق من تواقيع الحزم",
    "openssl": "شهادة الأمان واتصالات HTTPS",
    "ca-certificates": "شهادات الأمان (بدونها يتوقف التحديث)",
    # --- الإقلاع والنواة ---
    "linux-firmware": "برامج تشغيل العتاد والنواة",
    "linux-generic": "نواة لينكس",
    "initramfs-tools": "أدوات إقلاع النظام",
    "initramfs-tools-core": "أدوات إقلاع النظام",
    "grub-common": "مُقلع النظام (GRUB)",
    "grub2-common": "مُقلع النظام (GRUB)",
    "grub-pc": "مُقلع النظام (GRUB)",
    "grub-pc-bin": "مُقلع النظام (GRUB)",
    "grub-efi-amd64": "مُقلع النظام (GRUB)",
    "grub-efi-amd64-bin": "مُقلع النظام (GRUB)",
    "grub-efi-amd64-signed": "مُقلع النظام (GRUB)",
    "shim-signed": "مُقلع النظام الآمن",
    "efibootmgr": "إعدادات الإقلاع",
    # --- سطح المكتب ---
    "ubuntu-desktop": "سطح مكتب أوبونتو نفسه",
    "ubuntu-desktop-minimal": "سطح مكتب أوبونتو نفسه",
    "ubuntu-session": "جلسة سطح المكتب",
    "ubuntu-settings": "إعدادات سطح المكتب",
    "gnome-shell": "سطح مكتب GNOME (الواجهة التي تستخدمها)",
    "gnome-shell-common": "سطح مكتب GNOME (الواجهة التي تستخدمها)",
    "gnome-session": "جلسة سطح المكتب",
    "gnome-session-bin": "جلسة سطح المكتب",
    "gnome-session-common": "جلسة سطح المكتب",
    "gnome-settings-daemon": "خدمات سطح المكتب",
    "gnome-control-center": "إعدادات النظام",
    "gnome-menus": "قوائم سطح المكتب",
    "gnome-keyring": "خزنة كلمات المرور",
    "gdm3": "شاشة تسجيل الدخول (GDM)",
    "mutter": "مدير نوافذ سطح المكتب",
    "mutter-common": "مدير نوافذ سطح المكتب",
    "gjs": "محرّك جافاسكربت لسطح المكتب",
    "xwayland": "تشغيل برامج X على Wayland",
    "xdg-desktop-portal": "بوابات سطح المكتب (تحدد النوافذ والملفات)",
    "gnome-remote-desktop": "سطح المكتب عن بعد",
    # --- إمكانية الوصول (قارئ الشاشة) ---
    "orca": "قارئ الشاشة (orca) — أساس إمكانية الوصول",
    "speech-dispatcher": "خدمة تحويل النص إلى كلام",
    "espeak-ng": "محرّك كلام يستخدمه قارئ الشاشة",
    "espeak-ng-data": "بيانات محرّك الكلام",
    "libespeak-ng1": "محرّك الكلام لقارئ الشاشة",
    # --- الشبكة ---
    "network-manager": "إدارة الشبكة والواي فاي",
    "netplan.io": "إعدادات الشبكة",
    "modemmanager": "إدارة الاتصال بالشبكة",
    "wpasupplicant": "الاتصال بشبكات الواي فاي",
    # --- الصوت والصورة ---
    "pipewire": "خدمة الصوت في النظام",
    "wireplumber": "خدمة الصوت في النظام",
    "pulseaudio": "خدمة الصوت في النظام",
    "libpipewire-0.3-0": "خدمة الصوت في النظام",
    "libspa-0.2-modules": "خدمة الصوت في النظام",
    # --- بايثون (البرنامج نفسه مكتوب ببايثون) ---
    "python3": "بايثون (هذا البرنامج نفسه يعمل ببايثون)",
    "python3-minimal": "بايثون (هذا البرنامج نفسه يعمل ببايثون)",
    "python3-gi": "ربط بايثون بواجهات GTK",
    "python3-gi-cairo": "ربط بايثون بواجهات GTK",
    "python3-cairo": "ربط بايثون بواجهات GTK",
    # --- متاجر ومحركات التطبيقات ---
    "snapd": "محرّك تطبيقات snap",
    "flatpak": "محرّك تطبيقات flatpak",
    # --- واجهات الرسوميات ---
    "xserver-xorg": "خادم الرسوميات X",
    "xserver-xorg-core": "خادم الرسوميات X",
    "xorg": "خادم الرسوميات X",
    "xinit": "بدء جلسة الرسوميات X",
    "x11-common": "ملفات الرسوميات X الأساسية",
    "x11-apps": "أدوات الرسوميات X (إزالتها تسحب خادم X معها)",
    "x11-utils": "أدوات الرسوميات X (إزالتها تسحب خادم X معها)",
    "x11-xserver-utils": "أدوات الرسوميات X (إزالتها تسحب خادم X معها)",
    "xauth": "صلاحيات جلسة الرسوميات X",
    "libgtk-3-0": "واجهة GTK (هذا البرنامج نفسه يعتمد عليها)",
    "libgtk-3-0t64": "واجهة GTK (هذا البرنامج نفسه يعتمد عليها)",
    "libglib2.0-0": "مكتبة GLib الأساسية",
    "libglib2.0-0t64": "مكتبة GLib الأساسية",
    "apparmor": "حماية النظام (AppArmor)",
    "libapparmor1": "حماية النظام (AppArmor)",
}

# بادئات ممنوعة: أي حزمة تبدأ بها محمية
PROTECTED_PREFIX = {
    "systemd": "نواة النظام (systemd)",
    "xdg-desktop-portal": "بوابات سطح المكتب",
    "gnome-shell-extension": "إضافات سطح المكتب",
    "gnome-session": "جلسة سطح المكتب",
    "gnome-settings-daemon": "خدمات سطح المكتب",
    "gnome-keyring": "خزنة كلمات المرور",
    "speech-dispatcher": "خدمة تحويل النص إلى كلام",
    "espeak": "محرّك الكلام لقارئ الشاشة",
    "libespeak": "محرّك الكلام لقارئ الشاشة",
    "pipewire": "خدمة الصوت في النظام",
    "libpipewire": "خدمة الصوت في النظام",
    "libspa-": "خدمة الصوت في النظام",
    "pulseaudio": "خدمة الصوت في النظام",
    "wireplumber": "خدمة الصوت في النظام",
    "network-manager": "إدارة الشبكة",
    "linux-image": "نواة لينكس",
    "linux-modules": "وحدات نواة لينكس",
    "linux-headers": "نواة لينكس",
    "linux-generic": "نواة لينكس",
    "linux-signed": "نواة لينكس",
    "linux-firmware": "برامج تشغيل العتاد",
    "linux-restricted-modules": "برامج تشغيل العتاد",
    "grub": "مُقلع النظام (GRUB)",
    "initramfs-tools": "أدوات إقلاع النظام",
    "shim-": "مُقلع النظام الآمن",
    "xserver-xorg": "خادم الرسوميات X",
    "libmutter": "مدير نوافذ سطح المكتب",
    "mutter": "مدير نوافذ سطح المكتب",
    "libgtk-3": "واجهة GTK",
    "libglib2.0": "مكتبة GLib الأساسية",
    "libapt-pkg": "مدير الحزم نفسه",
    "libpython3": "بايثون",
    "python3.": "بايثون",
    "apparmor": "حماية النظام (AppArmor)",
    "snapd": "محرّك تطبيقات snap",
}

# أسماء لا يجوز أن تكون هدف إزالة عبر هذا البرنامج (فئة إضافية للسلامة)
BLOCKED_SELF = "khaled-apps"

# حزم أساس التوزيعة (قائمة احتياطية ثابتة، تُدمج مع قائمة محسوبة من النظام)
BASE_SEED = frozenset({
    "base-files", "base-passwd", "bash", "bsdutils", "coreutils", "dash",
    "debianutils", "diffutils", "dpkg", "e2fsprogs", "findutils", "grep",
    "gzip", "hostname", "init-system-helpers", "libc-bin", "libc6", "login",
    "mount", "ncurses-base", "ncurses-bin", "perl-base", "sed",
    "sysvinit-utils", "tar", "util-linux", "zlib1g", "apt", "systemd",
    "udev", "dbus", "adduser", "passwd", "sudo", "python3",
})

PRIORITY_PROTECTED = frozenset({"required", "important"})

# علامة عزل الكتابة من اليسار لليمين: تمنع انقلاب أسماء الحزم داخل جملة عربية
LRM = "\u200e"


def ltr(text):
    """يغلّف نصًا لاتينيًا بعلامات عزل حتى لا يتشوّه داخل جملة عربية."""
    return LRM + str(text) + LRM


def valid_name(name: str) -> bool:
    """هل الاسم صالح لتمريره كوسيط أمر واحد؟"""
    return bool(name) and bool(NAME_RE.match(name))


def protected_reason(name: str, meta=None, base=frozenset()) -> str:
    """لماذا هذه الحزمة محمية؟ نص عربي، أو "" إن كانت غير محمية."""
    if not name:
        return "اسم الحزمة فارغ"
    if not valid_name(name):
        return "اسم الحزمة يحتوي رموزًا غير مسموحة"
    if name == BLOCKED_SELF:
        return "هذا البرنامج نفسه (مدير البرامج)"
    if name in PROTECTED_EXACT:
        return PROTECTED_EXACT[name]
    for pref, label in PROTECTED_PREFIX.items():
        if name.startswith(pref):
            return label
    if name in base or name in BASE_SEED:
        return "من حزم أساس التوزيعة"
    if meta:
        if str(meta.get("essential", "")).lower() == "yes":
            return "حزمة أساسية لا يعمل النظام بدونها (Essential)"
        prio = str(meta.get("priority", "")).lower()
        if prio in PRIORITY_PROTECTED:
            return "من حزم النظام ذات الأولوية العالية (%s)" % prio
    return ""


# --------------------------------------------------------------------------
# تحليل محاكاة apt
# --------------------------------------------------------------------------

class SimResult(object):
    """نتيجة تحليل `apt-get -s remove --purge`."""

    def __init__(self):
        self.ok = True
        self.error_ar = ""          # سبب الفشل بالعربي (فارغ = لا خطأ)
        self.to_remove = []         # الحزم التي ستُزال فعلًا
        self.autoremove_suggested = []  # اقتراح autoremove (ليست جزءًا من الإزالة)
        self.new_packages = []      # حزم ستُثبَّت (غير متوقع في الإزالة)
        self.freed_kb = None        # المساحة المتحررة كما ذكرها apt (إن ذكرها)
        self.essential_warning = False
        self.not_installed = []
        self.broken = False
        self.raw = ""

    def __repr__(self):
        return ("SimResult(ok=%r, to_remove=%r, freed_kb=%r, err=%r)"
                % (self.ok, self.to_remove, self.freed_kb, self.error_ar))


def _strip_star(tok: str) -> str:
    tok = tok.strip()
    while tok.endswith("*"):
        tok = tok[:-1]
    return tok


_REMOVE_HEADER = "The following packages will be REMOVED"
_NEW_HEADER = "The following NEW packages will be installed"
_AUTO_HEADER = "The following packages were automatically installed"
_ESSENTIAL_HEADER = "WARNING: The following essential packages"


def parse_simulation(stdout: str, stderr: str) -> SimResult:
    """يحلّل مخرجات apt-get -s remove --purge.

    صارم بقصد: أي تعارض بين قائمة "سيُزال" وقائمة الأوامر الفعلية = رفض.
    """
    res = SimResult()
    out = stdout or ""
    err = stderr or ""
    res.raw = out + ("\n--- stderr ---\n" + err if err.strip() else "")

    # أخطاء apt الصريحة
    e_lines = [l.strip() for l in err.splitlines() if l.strip().startswith("E:")]
    if e_lines:
        res.ok = False
        res.error_ar = "أمر المحاكاة رفضه apt: " + " / ".join(e_lines)[:400]
        return res

    section = None
    from_section = []
    for raw in out.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if line.startswith(_REMOVE_HEADER):
            section = "remove"
            continue
        if line.startswith(_NEW_HEADER):
            section = "new"
            continue
        if line.startswith(_AUTO_HEADER):
            section = "auto"
            continue
        if line.startswith(_ESSENTIAL_HEADER):
            res.essential_warning = True
            section = "ess"
            continue
        if s.startswith("Use 'apt autoremove'"):
            section = None
            continue
        if re.match(r"^\d+ upgraded,", s):
            section = None
            continue
        if line.startswith(" ") or line.startswith("\t"):
            if section == "remove":
                from_section.extend(_strip_star(t) for t in s.split() if t)
            elif section == "new":
                res.new_packages.extend(_strip_star(t) for t in s.split() if t)
            elif section == "auto":
                res.autoremove_suggested.extend(t for t in s.split() if t)
            continue
        if s:
            section = None
            m = re.match(r"^Package '([^']+)' is not installed", s)
            if m:
                res.not_installed.append(m.group(1))
            if "unmet dependencies" in s or "--fix-broken" in s:
                res.broken = True

    # أسطر الأوامر الفعلية: Purg <name> [<ver>] / Remv <name> [<ver>]
    from_actions = []
    for raw in out.splitlines():
        # الصيغة: Purg <name> [<ver>] [<سبب التبعية>]  — نأخذ الاسم فقط
        m = re.match(r"^(Purg|Remv) (\S+)", raw.rstrip())
        if m:
            from_actions.append(m.group(2))

    sec = sorted(set(from_section))
    act = sorted(set(from_actions))

    if sec and act and sec != act:
        res.ok = False
        res.error_ar = ("قائمة الحزم في المحاكاة غير متسقة "
                        "(سيُزال: %s | أوامر: %s) — تم الرفض"
                        % ("، ".join(sec), "، ".join(act)))
        return res

    chosen = act or sec
    res.to_remove = chosen

    m = re.search(r"After this operation, ([\d.,]+)\s*(k|M|G|T)?B\s*(?:disk space )?"
                  r"will be freed", out)
    if m:
        num = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").upper()
        mult = {"": 1, "K": 1, "M": 1024, "G": 1024 ** 2, "T": 1024 ** 3}[unit]
        res.freed_kb = int(num * mult)

    return res


def simulate_apt_remove(pkg: str, timeout: int = 90) -> SimResult:
    """يشغّل محاكاة الإزالة لحزمة واحدة. لا يحتاج صلاحيات مدير."""
    if not valid_name(pkg):
        r = SimResult()
        r.ok = False
        r.error_ar = "اسم حزمة غير صالح"
        return r
    env = {
        "LC_ALL": "C", "LANG": "C", "LANGUAGE": "C",
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "DEBIAN_FRONTEND": "noninteractive",
    }
    try:
        p = subprocess.run(
            [APT_GET, "-s", "remove", "--purge", pkg],
            capture_output=True, text=True, timeout=timeout, env=env,
        )
    except FileNotFoundError:
        r = SimResult()
        r.ok = False
        r.error_ar = "لم أجد apt-get على هذا الجهاز"
        return r
    except subprocess.TimeoutExpired:
        r = SimResult()
        r.ok = False
        r.error_ar = "المحاكاة أخذت وقتًا طويلًا ولم تكتمل — تم الرفض"
        return r
    res = parse_simulation(p.stdout, p.stderr)
    if p.returncode != 0 and res.ok:
        res.ok = False
        res.error_ar = "المحاكاة فشلت (رمز الخروج %d)" % p.returncode
    return res


# --------------------------------------------------------------------------
# القرار
# --------------------------------------------------------------------------

class Plan(object):
    """خطة إزالة: هل مسموح؟ وماذا سيحدث بالضبط؟"""

    def __init__(self, name, kind):
        self.name = name
        self.kind = kind                # apt / snap / flatpak
        self.allowed = False
        self.reason_ar = ""             # سبب الرفض
        self.packages = []              # الحزم التي ستُزال
        self.freed_bytes = None
        self.autoremove = []            # اقتراح autoremove (لا يُنفَّذ)
        self.warnings = []              # تحذيرات تُعرض مع التأكيد
        self.notes = []                 # ملاحظات معلوماتية
        self.sim = None
        self.signature = None           # بصمة للمقارنة قبل التنفيذ
        self.path = ""                  # ملف الأيقونة (خطط «entry» بس)
        self.needs_root = True          # محتاج صلاحيات مدير للتنفيذ؟

    def signature_of(self):
        return (self.kind, tuple(sorted(self.packages)))

    def refuse(self, reason):
        self.allowed = False
        self.reason_ar = reason
        return self

    def __repr__(self):
        return "Plan(%s/%s allowed=%r pkgs=%d)" % (
            self.kind, self.name, self.allowed, len(self.packages))


def build_apt_plan(pkg, meta_fn, base=frozenset(), size_fn=None):
    """يبني خطة إزالة كاملة لحزمة apt، مع كل الفحوص."""
    plan = Plan(pkg, "apt")

    if not valid_name(pkg):
        return plan.refuse("اسم الحزمة يحتوي رموزًا غير مسموحة")

    meta = meta_fn(pkg) if meta_fn else {}
    why = protected_reason(pkg, meta, base)
    if why:
        return plan.refuse("لا يمكن إزالة «%s»: %s." % (pkg, why))

    if meta is not None and meta.get("installed") is False:
        return plan.refuse("«%s» غير مثبّت على هذا الجهاز." % pkg)

    sim = simulate_apt_remove(pkg)
    plan.sim = sim
    if not sim.ok:
        return plan.refuse(sim.error_ar or "المحاكاة لم تنجح — تم الرفض للاحتياط.")

    if sim.broken:
        return plan.refuse("حالة الحزم على الجهاز غير سليمة (تبعيات ناقصة). "
                           "أصلح النظام أولًا ثم أعد المحاولة.")

    if sim.essential_warning:
        return plan.refuse("apt حذّر أن الإزالة ستنال من حزم أساسية. تم الرفض.")

    if sim.new_packages:
        return plan.refuse("المحاكاة تقول إن الإزالة ستثبّت حزمًا جديدة (%s). "
                           "هذا غير متوقع — تم الرفض." % "، ".join(ltr(n) for n in sim.new_packages[:5]))

    if not sim.to_remove:
        if sim.not_installed:
            return plan.refuse("«%s» غير مثبّت أصلًا، لا شيء لإزالته." % pkg)
        return plan.refuse("لم أستطع تحديد ما ستزيله العملية — تم الرفض للاحتياط.")

    if pkg not in sim.to_remove:
        return plan.refuse("الحزمة المطلوبة «%s» ليست ضمن ما ستزيله العملية — "
                           "تم الرفض للاحتياط." % pkg)

    # فحص كل حزمة في مجموعة الإزالة (وليست الحزمة المطلوبة فقط)
    metas = meta_fn(sim.to_remove) if meta_fn else {}
    for n in sim.to_remove:
        m = metas.get(n, {}) if isinstance(metas, dict) else {}
        why = protected_reason(n, m, base)
        if why:
            return plan.refuse(
                "إزالة «%s» ستشيل معها «%s» وهي محمية: %s.\n"
                "تم الرفض — العملية غير آمنة." % (pkg, n, why))

    plan.packages = list(sim.to_remove)
    plan.autoremove = [a for a in sim.autoremove_suggested if a not in plan.packages]

    if sim.freed_kb is not None:
        plan.freed_bytes = sim.freed_kb * 1024
    elif size_fn:
        plan.freed_bytes = size_fn(plan.packages)

    if len(plan.packages) > CASCADE_WARN:
        plan.warnings.append(
            "إزالة برنامج واحد ستشيل معاه %d حزمة أخرى (تبعيات تعتمد عليه). "
            "راجع القائمة بالأسفل قبل التأكيد." % (len(plan.packages) - 1))

    if len(plan.packages) > BIG_REMOVAL_WARN:
        plan.warnings.append(
            "عدد الحزم التي ستُزال كبير: %d حزمة. راجع القائمة قبل التأكيد."
            % len(plan.packages))

    if plan.autoremove:
        plan.notes.append(
            "ملاحظة: هناك %d حزمة تبعية أصبحت غير مطلوبة (مثل %s). "
            "هذا البرنامج لن يحذفها؛ تبقى على جهازك."
            % (len(plan.autoremove),
               "، ".join(ltr(n) for n in plan.autoremove[:4])))

    plan.allowed = True
    plan.signature = plan.signature_of()
    return plan


# --------------------------------------------------------------------------
# تطبيق يدوي مالوش حزمة: الحذف = شيل ملف الأيقونة من قائمة التطبيقات
# --------------------------------------------------------------------------

# المجلدات المسموح الحذف منها (الملفات اللي جوه المجلد نفسه بس، مش مجلدات فرعية)
ENTRY_DIRS = (
    "/usr/share/applications",
    "/usr/local/share/applications",
    "~/.local/share/applications",
)


def _entry_dirs():
    return [os.path.realpath(os.path.expanduser(d)) for d in ENTRY_DIRS]


def entry_removable(path):
    """هل ده ملف .desktop في مجلد تطبيقات معروف (يعني ينفع يتشال)؟"""
    if not path:
        return False
    real = os.path.realpath(os.path.expanduser(str(path)))
    if not real.endswith(".desktop"):
        return False
    return os.path.dirname(real) in _entry_dirs()


def build_entry_plan(path, name, base=frozenset()):
    """خطة إزالة لتطبيق مش تابع لحزمة: شيل ملف .desktop بتاعه."""
    plan = Plan(name, "entry")
    real = os.path.realpath(os.path.expanduser(str(path or "")))
    if not real or not real.endswith(".desktop"):
        return plan.refuse("«%s» مالوش ملف أيقونة .desktop ينفع يتشال." % name)
    if os.path.dirname(real) not in _entry_dirs():
        return plan.refuse("ملف الأيقونة مش في مجلد تطبيقات معروف — "
                           "تم الرفض للاحتياط.")
    if not os.path.isfile(real):
        return plan.refuse("ملف الأيقونة مش موجود على الجهاز.")
    plan.path = real
    plan.packages = []
    plan.needs_root = not os.access(os.path.dirname(real), os.W_OK)
    try:
        plan.freed_bytes = os.path.getsize(real)
    except OSError:
        plan.freed_bytes = None
    plan.notes.append("البرنامج ده مش تابع لحزمة، فالحذف بيشيل ملف الأيقونة "
                      "من قائمة التطبيقات بس.")
    plan.notes.append("ملفات البرنامج نفسه (السكربت أو مجلد التنصيب) "
                      "مش هتتلمس.")
    plan.signature = plan.signature_of()
    plan.allowed = True
    return plan


def build_snap_plan(name, meta_fn=None, base=frozenset()):
    """خطة إزالة لتطبيق snap. snap لا يوفّر محاكاة رسمية."""
    plan = Plan(name, "snap")
    if not valid_name(name):
        return plan.refuse("اسم التطبيق يحتوي رموزًا غير مسموحة")
    why = protected_reason(name, None, base)
    if why:
        return plan.refuse("لا يمكن إزالة «%s»: %s." % (name, why))
    plan.packages = [name]
    plan.notes.append(
        "snap لا يوفّر محاكاة رسمية. الأمر المستخدم: snap remove %s" % name)
    plan.notes.append(
        "ستُزال الحزمة نفسها ومراجعاتها القديمة. لن تُزال حزم النظام.")
    plan.signature = plan.signature_of()
    plan.allowed = True
    return plan


def build_flatpak_plan(app_id, meta_fn=None, base=frozenset()):
    """خطة إزالة لتطبيق flatpak."""
    plan = Plan(app_id, "flatpak")
    if not valid_name(app_id):
        return plan.refuse("معرّف التطبيق يحتوي رموزًا غير مسموحة")
    why = protected_reason(app_id, None, base)
    if why:
        return plan.refuse("لا يمكن إزالة «%s»: %s." % (app_id, why))
    plan.packages = [app_id]
    plan.notes.append(
        "flatpak لا يوفّر محاكاة رسمية. الأمر المستخدم: flatpak uninstall %s" % app_id)
    plan.notes.append(
        "بيانات التطبيق الشخصية لا تُمسح إلا لو طلبت ذلك صراحة.")
    plan.signature = plan.signature_of()
    plan.allowed = True
    return plan


def recheck_apt_plan(plan, meta_fn, base=frozenset()):
    """قبل التنفيذ: أعِد المحاكاة وقارنها بما وافق عليه المستخدم.

    يُرجع (ok, new_plan_or_None, message_ar).
    """
    if plan.kind != "apt":
        return True, plan, ""
    fresh = build_apt_plan(plan.name, meta_fn, base)
    if not fresh.allowed:
        return False, fresh, fresh.reason_ar
    if fresh.signature != plan.signature:
        added = sorted(set(fresh.packages) - set(plan.packages))
        removed = sorted(set(plan.packages) - set(fresh.packages))
        parts = []
        if added:
            parts.append("حزم إضافية: " + "، ".join(added[:8]))
        if removed:
            parts.append("حزم لم تعد تُزال: " + "، ".join(removed[:8]))
        return (False, fresh,
                "تغيّرت نتيجة الفحص منذ أن وافقت. " + " | ".join(parts)
                + "\nتم الإلغاء للاحتياط. أعد المحاولة لترى القائمة الجديدة.")
    return True, fresh, ""


def section_warning(pkg_group):
    """تحذير إضافي قبل حذف حزمة من قسم «برامج النظام»."""
    if pkg_group == "system":
        return ("ده من «برامج النظام» مش من برامجك: الحزمة دي جه كتبعية لبرنامج "
                "تاني أو جزء من مكونات النظام. لو مش متأكد إنك محتاجها، الأفضل تسيبها.")
    return ""


def terminal_command(plan, use_sudo=True):
    """نفس أمر الإزالة لكن كنص يُلصق في طرفية (sudo مش pkexec)."""
    argv = removal_command(plan)
    parts = [shlex.quote(a) for a in argv]
    text = " ".join(parts)
    if use_sudo:
        text = "sudo " + text
    return text


def removal_command(plan):
    """الأمر الذي سيُنفَّذ فعليًا (كقائمة وسائط، بدون shell)."""
    if plan.kind == "apt":
        return ["/usr/bin/apt-get", "remove", "--purge", "-y"] + list(plan.packages)
    if plan.kind == "snap":
        return ["/usr/bin/snap", "remove"] + list(plan.packages)
    if plan.kind == "flatpak":
        return ["/usr/bin/flatpak", "uninstall", "--assume-yes"] + list(plan.packages)
    if plan.kind == "entry":
        path = getattr(plan, "path", "")
        if not path:
            raise ValueError("مسار ملف الأيقونة فارغ")
        return ["/usr/bin/rm", "-f", path]
    raise ValueError("نوع غير معروف: %r" % (plan.kind,))
