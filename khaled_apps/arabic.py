# -*- coding: utf-8 -*-
"""arabic.py — الوصف العربي: ترجمة النظام إن وُجدت، ثم قاموس مدمج، ثم الإنجليزي."""
from __future__ import annotations

import glob
import gzip
import os
import re
import subprocess

# --------------------------------------------------------------------------
# قاموس عربي مدمج لأشهر البرامج (يُستخدم لو لم يكن على الجهاز ترجمة عربية)
# --------------------------------------------------------------------------
GLOSSARY = {
    "firefox": "متصفح الإنترنت فايرفوكس",
    "firefox-esr": "متصفح فايرفوكس (إصدار الدعم الممتد)",
    "thunderbird": "برنامج البريد الإلكتروني ثندربيرد",
    "chromium": "متصفح كروميوم مفتوح المصدر",
    "chromium-browser": "متصفح كروميوم مفتوح المصدر",
    "google-chrome-stable": "متصفح جوجل كروم",
    "code": "محرر الأكواد Visual Studio Code",
    "code-insiders": "محرر الأكواد Visual Studio Code (إصدار تجريبي)",
    "vlc": "مشغّل الوسائط VLC",
    "gimp": "محرر الصور جيمب",
    "inkscape": "محرر الرسوم المتجهة إنكسكيب",
    "krita": "برنامج الرسم الرقمي كريتا",
    "blender": "برنامج التصميم والرسوم ثلاثية الأبعاد بلندر",
    "kdenlive": "محرر الفيديو كِدنلايف",
    "openshot": "محرر الفيديو أوبن شوت",
    "audacity": "محرر الصوت أوداسيتي",
    "handbrake": "برنامج تحويل الفيديو هاندبريك",
    "obs-studio": "برنامج تسجيل الشاشة والبث المباشر",
    "libreoffice": "حزمة المكتب LibreOffice",
    "libreoffice-writer": "معالج النصوص LibreOffice Writer",
    "libreoffice-calc": "الجداول الحسابية LibreOffice Calc",
    "libreoffice-impress": "العروض التقديمية LibreOffice Impress",
    "libreoffice-base": "قواعد البيانات LibreOffice Base",
    "libreoffice-draw": "الرسم LibreOffice Draw",
    "libreoffice-math": "معادلات LibreOffice Math",
    "gnome-terminal": "طرفية GNOME (نافذة الأوامر)",
    "gnome-text-editor": "محرر النصوص البسيط في GNOME",
    "gedit": "محرر النصوص جي إديت",
    "mousepad": "محرر نصوص بسيط",
    "file-roller": "أداة ضغط وفك ضغط الملفات",
    "p7zip-full": "أدوات ضغط 7z",
    "unzip": "فك ضغط ملفات zip",
    "zip": "ضغط الملفات بصيغة zip",
    "ark": "أداة إدارة الملفات المضغوطة",
    "evince": "قارئ ملفات PDF",
    "okular": "قارئ PDF والكتب الإلكترونية",
    "calibre": "إدارة مكتبة الكتب الإلكترونية",
    "rhythmbox": "مشغّل الموسيقى",
    "totem": "مشغّل الفيديو الافتراضي في GNOME",
    "shotwell": "إدارة وتحرير الصور",
    "cheese": "التقاط الصور بكاميرا الويب",
    "simple-scan": "برنامج الماسح الضوئي",
    "transmission-gtk": "برنامج تنزيل التورنت",
    "transmission": "برنامج تنزيل التورنت",
    "deluge": "برنامج تنزيل التورنت",
    "qbittorrent": "برنامج تنزيل التورنت",
    "telegram-desktop": "تطبيق تيليجرام",
    "discord": "تطبيق ديسكورد",
    "slack": "تطبيق سلاك",
    "zoom": "تطبيق اجتماعات زوم",
    "teams": "تطبيق مايكروسوفت تيمز",
    "skype": "تطبيق سكايب",
    "spotify-client": "تطبيق سبوتيفاي للموسيقى",
    "steam": "منصة الألعاب ستيم",
    "lutris": "مدير ألعاب ويندوز على لينكس",
    "wine": "طبقة تشغيل برامج ويندوز",
    "playonlinux": "تشغيل برامج ويندوز بواجهة سهلة",
    "virtualbox": "الآلات الوهمية فيرشوال بوكس",
    "virt-manager": "إدارة الآلات الوهمية",
    "docker.io": "محرّك الحاويات دوكر",
    "podman": "محرّك الحاويات بودمان",
    "keepassxc": "خزنة كلمات المرور كيباس",
    "remmina": "الاتصال بسطح مكتب بعيد",
    "evolution": "البريد والتقويم في GNOME",
    "gnome-calendar": "تقويم GNOME",
    "gnome-clocks": "الساعة والمنبه والمؤقّت",
    "gnome-weather": "حالة الطقس",
    "gnome-maps": "الخرائط",
    "gnome-music": "مشغّل الموسيقى في GNOME",
    "gnome-photos": "الصور في GNOME",
    "gnome-calculator": "الآلة الحاسبة",
    "gnome-software": "متجر البرامج",
    "gnome-disk-utility": "إدارة الأقراص والوسائط",
    "gnome-system-monitor": "مراقب النظام والموارد",
    "gnome-screenshot": "التقاط لقطات الشاشة",
    "gnome-tweaks": "ضبط تفاصيل سطح المكتب",
    "gnome-shell-extension-manager": "إدارة إضافات سطح المكتب",
    "timeshift": "النسخ الاحتياطي واستعادة النظام",
    "deja-dup": "النسخ الاحتياطي للملفات",
    "gparted": "تقسيم الأقراص",
    "baobab": "تحليل استهلاك مساحة القرص",
    "synaptic": "واجهة رسومية لإدارة الحزم",
    "software-properties-gtk": "إدارة مصادر البرامج",
    "ubuntu-restricted-extras": "أكواد الوسائط الإضافية والخطوط",
    "ttf-mscorefonts-installer": "خطوط مايكروسوفت الأساسية",
    "curl": "أداة تنزيل ونقل البيانات من الطرفية",
    "wget": "أداة تنزيل الملفات من الطرفية",
    "git": "نظام إدارة الإصدارات git",
    "git-lfs": "دعم الملفات الكبيرة في git",
    "htop": "مراقب العمليات والموارد في الطرفية",
    "btop": "مراقب العمليات والموارد بشكل رسومي",
    "neofetch": "عرض معلومات الجهاز في الطرفية",
    "fastfetch": "عرض معلومات الجهاز في الطرفية",
    "tmux": "مضاعفة نوافذ الطرفية",
    "screen": "مضاعفة نوافذ الطرفية",
    "vim": "محرر النصوص vim",
    "neovim": "محرر النصوص Neovim",
    "nano": "محرر نصوص بسيط في الطرفية",
    "emacs": "محرر النصوص إيماكس",
    "micro": "محرر نصوص بسيط في الطرفية",
    "tree": "عرض مجلدات الملفات كشجرة",
    "ripgrep": "بحث سريع داخل الملفات",
    "fd-find": "بحث سريع عن الملفات",
    "jq": "معالجة ملفات JSON من الطرفية",
    "bat": "عرض الملفات بألوان في الطرفية",
    "fzf": "بحث تفاعلي في الطرفية",
    "zsh": "صدفة zsh",
    "fish": "صدفة fish",
    "nodejs": "بيئة تشغيل جافاسكربت Node.js",
    "npm": "مدير حزم جافاسكربت",
    "python3-pip": "مدير حزم بايثون",
    "python3-venv": "بيئات بايثون الافتراضية",
    "build-essential": "أدوات بناء البرامج (مترجم وmake)",
    "cmake": "أداة بناء المشاريع",
    "gcc": "مترجم لغة C",
    "g++": "مترجم لغة C++",
    "make": "أداة بناء البرامج",
    "default-jdk": "بيئة تطوير جافا",
    "openjdk-21-jdk": "بيئة تطوير جافا",
    "golang-go": "لغة برمجة Go",
    "rustc": "مترجم لغة Rust",
    "cargo": "مدير حزم Rust",
    "php": "لغة PHP",
    "ruby": "لغة روبي",
    "postgresql": "قاعدة بيانات PostgreSQL",
    "mysql-server": "قاعدة بيانات MySQL",
    "sqlite3": "قاعدة بيانات SQLite",
    "redis-server": "قاعدة بيانات Redis",
    "nginx": "خادم الويب nginx",
    "apache2": "خادم الويب Apache",
    "openssh-client": "عميل الاتصال الآمن SSH",
    "openssh-server": "خادم الاتصال الآمن SSH",
    "nmap": "فحص الشبكات والمنافذ",
    "net-tools": "أدوات الشبكة القديمة (ifconfig)",
    "traceroute": "تتبّع مسار الشبكة",
    "dnsutils": "أدوات فحص أسماء النطاقات",
    "wireguard": "شبكة VPN (وايرجارد)",
    "openvpn": "شبكة VPN (أوبن في بي إن)",
    "tor": "شبكة تور",
    "clamav": "مكافح الفيروسات كلام أف",
    "bleachbit": "تنظيف ملفات النظام المؤقتة",
    "stacer": "تنظيف ومراقبة النظام",
    "preload": "تسريع فتح البرامج المتكررة",
    "tlp": "إدارة بطارية الحاسوب المحمول",
    "powertop": "تحليل استهلاك الطاقة",
    "font-manager": "إدارة الخطوط",
    "fcitx5": "إدخال لوحة المفاتيح العربية",
    "ibus": "إدخال لوحة المفاتيح",
    "ibus-m17n": "دعم لغات إضافية في الإدخال",
    "aspell-ar": "المدقق الإملائي العربي",
    "hunspell-ar": "المدقق الإملائي العربي",
    "libreoffice-l10n-ar": "تعريب حزمة LibreOffice",
    "firefox-locale-ar": "تعريب متصفح فايرفوكس",
    "thunderbird-locale-ar": "تعريب ثندربيرد",
    "language-pack-ar": "حزمة اللغة العربية",
    "language-pack-gnome-ar": "تعريب واجهة سطح المكتب",
    "fonts-noto-core": "خطوط نوتو",
    "fonts-noto-color-emoji": "خطوط الرموز التعبيرية",
    "fonts-hosny-amiri": "خط أميري العربي",
    "mpv": "مشغّل وسائط خفيف",
    "smplayer": "مشغّل وسائط SMPlayer",
    "xournalpp": "تدوين الملاحظات بالقلم",
    "zathura": "قارئ PDF خفيف",
    "typora": "محرر ماركداون",
    "sublime-text": "محرر الأكواد Sublime Text",
    "pycharm-community": "بيئة تطوير بايثون PyCharm",
    "postman": "اختبار واجهات برمجة التطبيقات",
    "dbeaver-ce": "إدارة قواعد البيانات",
    "flameshot": "أداة التقاط وتحرير لقطات الشاشة",
    "guvcview": "التقاط الفيديو من الكاميرا",
    "pavucontrol": "إعدادات الصوت",
    "alsa-utils": "أدوات الصوت",
    "gufw": "جدار الحماية بواجهة رسومية",
    "ufw": "جدار الحماية",
    "rclone": "مزامنة الملفات مع الخدمات السحابية",
    "rsync": "مزامنة ونسخ الملفات",
    "parted": "تقسيم الأقراص من الطرفية",
    "exfat-fuse": "دعم أقراص exFAT",
    "ntfs-3g": "دعم أقراص NTFS",
    "cups": "خدمة الطباعة",
    "system-config-printer": "إعداد الطابعات",
    "hplip": "تعريفات طابعات HP",
    "chromium-codecs-ffmpeg-extra": "أكواد وسائط إضافية لكروميوم",
    "ubuntu-drivers-common": "تعريفات العتاد",
    "fwupd": "تحديث برامج تشغيل العتاد",
    "geany": "محرر نصوص للمبرمجين",
    "kate": "محرر نصوص كِيت",
    "okular-dev": "ملفات تطوير أوكولار",
    "smbclient": "عميل مشاركة ملفات ويندوز",
    "cifs-utils": "تركيب مشاركات ويندوز",
    "aria2": "مدير تنزيل سريع",
    "yt-dlp": "تنزيل الفيديو من الإنترنت",
    "youtube-dl": "تنزيل الفيديو من الإنترنت",
    "ffmpeg": "تحويل ومعالجة الصوت والفيديو",
    "imagemagick": "تحرير الصور من الطرفية",
    "imagemagick-6.q16": "تحرير الصور من الطرفية",
    "poppler-utils": "أدوات PDF (pdftotext)",
    "pdftk": "تعديل ملفات PDF",
    "ghostscript": "معالجة ملفات PDF وPostScript",
    "libreoffice-gtk3": "تكامل LibreOffice مع GNOME",
    "fontconfig": "إدارة الخطوط في النظام",
    "libreoffice-java-common": "دعم جافا في LibreOffice",
}


def _parse_translation_stanza(text):
    """يقرأ صيغة ملفات Translation-ar الخاصة بـ apt."""
    out = {}
    cur_pkg = None
    buf = []

    def flush():
        if cur_pkg and buf:
            out[cur_pkg] = " ".join(x.strip() for x in buf if x.strip())

    for line in text.splitlines():
        if not line.strip():
            flush()
            cur_pkg, buf = None, []
            continue
        if line.startswith("Package:"):
            flush()
            cur_pkg = line.split(":", 1)[1].strip()
            buf = []
            continue
        if line.startswith("Description-ar:"):
            buf = [line.split(":", 1)[1]]
            continue
        if line.startswith(" ") and cur_pkg:
            buf.append(line)
    flush()
    return out


def _read_any(path):
    """يقرأ ملفًا قد يكون مضغوطًا (lz4/gz/xz)."""
    try:
        if path.endswith(".lz4"):
            helper = "/usr/lib/apt/apt-helper"
            if os.path.exists(helper):
                p = subprocess.run([helper, "cat-file", path],
                                   capture_output=True, timeout=60)
                if p.returncode == 0:
                    return p.stdout.decode("utf-8", "replace")
            return ""
        if path.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


_TRANSLATION_CACHE = None


def apt_arabic_descriptions():
    """ترجمات apt العربية الموجودة على الجهاز (قد تكون فارغة)."""
    global _TRANSLATION_CACHE
    if _TRANSLATION_CACHE is not None:
        return _TRANSLATION_CACHE
    result = {}
    try:
        paths = []
        for d in ("/var/lib/apt/lists", "/var/lib/apt/lists/partial"):
            paths.extend(glob.glob(os.path.join(d, "*Translation-ar*")))
        paths = [p for p in paths if not p.endswith(".diff_Index")]
        for p in paths[:6]:
            text = _read_any(p)
            if text:
                result.update(_parse_translation_stanza(text))
    except Exception:
        result = {}
    _TRANSLATION_CACHE = result
    return result


def split_description(desc):
    """يفصل السطر الأول (وصف مختصر) عن الشرح الطويل."""
    if not desc:
        return "", ""
    lines = desc.splitlines()
    synopsis = lines[0].strip() if lines else ""
    long_lines = []
    for ln in lines[1:]:
        s = ln.strip()
        if s == ".":
            long_lines.append("")
        elif s:
            long_lines.append(s)
    return synopsis, "\n".join(long_lines).strip()


def arabic_for(pkg, desc_en, translations=None):
    """(النص العربي أو "", المصدر)."""
    tr = translations if translations is not None else apt_arabic_descriptions()
    if pkg in tr and tr[pkg].strip():
        return tr[pkg].strip(), "ترجمة النظام"
    if pkg in GLOSSARY:
        return GLOSSARY[pkg], "قاموس مدمج"
    return "", ""


# --------------------------------------------------------------------------
# تنسيق
# --------------------------------------------------------------------------
def format_size(nbytes):
    """حجم مقروء بالكلام: «850 كيلو»، «123.4 ميجا»، «2 جيجا».

    القاعدة: أقل من كيلو → بايت، وأقل من ميجا → كيلو، وأقل من 1024 ميجا →
    ميجا، وأكبر من كده → جيجا. التقريب رقم واحد بعد العلامة، و«.0» بتتشال.
    """
    if nbytes is None:
        return "غير معروف"
    try:
        n = float(nbytes)
    except (TypeError, ValueError):
        return "غير معروف"
    if n <= 0:
        return "0"
    if n < 1024:
        return "%d بايت" % round(n)
    for label, mult in (("جيجا", 1024 ** 3), ("ميجا", 1024 ** 2), ("كيلو", 1024)):
        if n >= mult:
            return ("%.1f" % (n / mult)).rstrip("0").rstrip(".") + " " + label
    return "%d بايت" % round(n)


def format_count(n):
    return "%d" % n
