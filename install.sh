#!/bin/sh
# تثبيت «مدير البرامج» لمستخدم واحد (بدون sudo).
# الاستخدام:  ./install.sh
# لإلغاء التثبيت لاحقًا:  khaled-apps-uninstall
set -eu

APP="khaled-apps"
SRC=$(cd "$(dirname "$0")" && pwd)
PREFIX="${PREFIX:-$HOME/.local}"
DATA_DIR="$PREFIX/share/$APP"
BIN_DIR="$PREFIX/bin"
APPS_DIR="$PREFIX/share/applications"

say()  { printf '%s\n' "$*"; }
fail() { printf '\n✗ %s\n' "$*" >&2; exit 1; }
ok()   { printf '✓ %s\n' "$*"; }

say ""
say "=== مدير البرامج — التثبيت ==="
say ""

# ---------------------------------------------------------------- 1) الفحص
say "1) فحص متطلبات الجهاز"

if ! command -v python3 >/dev/null 2>&1; then
    fail "بايثون 3 غير مثبّت. ثبّته بالأمر:
    sudo apt install python3"
fi

PYVER=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
PYOK=$(python3 -c 'import sys; print(1 if sys.version_info[:2] >= (3, 8) else 0)')
if [ "$PYOK" != "1" ]; then
    fail "إصدار بايثون قديم ($PYVER). تحتاج 3.8 أو أحدث."
fi
ok "بايثون $PYVER"

if ! python3 -c "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk" \
        >/dev/null 2>&1; then
    fail "واجهة GTK3 لبايثون غير مثبّتة. ثبّتها بالأمر:
    sudo apt install python3-gi gir1.2-gtk-3.0"
fi
ok "واجهة GTK3 متاحة"

if ! command -v apt-mark >/dev/null 2>&1 || ! command -v dpkg-query >/dev/null 2>&1; then
    fail "أدوات الحزم (apt/dpkg) غير متاحة. هذا البرنامج يحتاج أوبونتو أو دبيان."
fi
ok "أدوات الحزم apt/dpkg"

if command -v snap >/dev/null 2>&1; then
    ok "snap متاح"
else
    say "  · snap غير مثبّت — لن تُعرض تطبيقات snap (هذا طبيعي)"
fi

if command -v flatpak >/dev/null 2>&1; then
    ok "flatpak متاح"
else
    say "  · flatpak غير مثبّت — لن تُعرض تطبيقات flatpak (هذا طبيعي)"
fi

if command -v pkexec >/dev/null 2>&1; then
    ok "pkexec متاح (لتأكيد الصلاحيات)"
else
    say "  · pkexec غير متاح — ستُستخدم sudo في طرفية عند الإزالة"
fi

# ---------------------------------------------------------------- 2) النسخ
say ""
say "2) نسخ الملفات إلى $DATA_DIR"
mkdir -p "$DATA_DIR" "$BIN_DIR" "$APPS_DIR"
rm -rf "$DATA_DIR/khaled_apps"
cp -r "$SRC/khaled_apps" "$DATA_DIR/khaled_apps"
cp "$SRC/README-AR.md" "$DATA_DIR/README-AR.md" 2>/dev/null || true
find "$DATA_DIR" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
ok "نُسخت البرامج"

# ---------------------------------------------------------------- 3) الأوامر
say ""
say "3) تثبيت الأوامر في $BIN_DIR"

cat > "$BIN_DIR/$APP" <<LAUNCHER
#!/bin/sh
# مدير البرامج — مشغّل
PYTHONPATH="$DATA_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
export PYTHONPATH
exec python3 -m khaled_apps.cli "\$@"
LAUNCHER
chmod 755 "$BIN_DIR/$APP"
ok "$BIN_DIR/$APP"

# ---------------------------------------------------------------- 4) .desktop
say ""
say "4) إضافة البرنامج إلى قائمة التطبيقات"
cat > "$APPS_DIR/$APP.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=مدير البرامج
Name[en]=Apps Manager
Comment=اعرض البرامج المثبّتة على جهازك وأزلها بأمان
Comment[en]=List installed apps and remove them safely
Exec="$BIN_DIR/$APP" gui
Icon=system-software-install
Terminal=false
Categories=System;PackageManager;
Keywords=apps;remove;uninstall;package;برامج;إزالة;حذف;
StartupNotify=true
DESKTOP
chmod 644 "$APPS_DIR/$APP.desktop"
command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
ok "$APPS_DIR/$APP.desktop"

# ---------------------------------------------------------------- 5) الاختصار
say ""
say "5) الاختصار العام (Ctrl+Alt+A)"
if PYTHONPATH="$DATA_DIR" python3 -m khaled_apps.shortcut install \
        "$BIN_DIR/$APP gui" 2>/dev/null; then
    ok "Ctrl+Alt+A يفتح «مدير البرامج»"
else
    say "  ⚠ ما قدرتش أضيف الاختصار العام."
    say "    البرنامج شغّال عادي؛ تقدر تفتحه من قائمة البرامج."
    say "    لو عايز الاختصار: GNOME Settings ← Keyboard ← Custom Shortcuts،"
    say "    الاسم «مدير البرامج» والأمر:  $BIN_DIR/$APP gui"
fi

# ---------------------------------------------------------------- 6) الإزالة
say ""
say "6) إنشاء نسخة الإزالة"
cat > "$BIN_DIR/$APP-uninstall" <<UNINST
#!/bin/sh
# إزالة تثبيت «مدير البرامج»
set -eu
printf '\nسأزيل «مدير البرامج» من حسابك (لن أمسّ أي برنامج آخر).\n'
printf 'المجلدات: $DATA_DIR  و  $BIN_DIR/$APP  و  $APPS_DIR/$APP.desktop\n\n'
PYTHONPATH="$DATA_DIR" python3 -m khaled_apps.shortcut uninstall >/dev/null 2>&1 || \
    printf '  (ملاحظة: ما قدرتش أشيل الاختصار العام؛ شيله من إعدادات GNOME لو لسه موجود.)\n'
rm -rf "$DATA_DIR"
rm -f "$BIN_DIR/$APP" "$APPS_DIR/$APP.desktop"
rm -f "$BIN_DIR/$APP-uninstall"
printf '✓ تمت الإزالة. لم يُحذف أي برنامج من برامجك.\n'
UNINST
chmod 755 "$BIN_DIR/$APP-uninstall"
ok "$BIN_DIR/$APP-uninstall"

# ---------------------------------------------------------------- 6) الخلاصة
say ""
say "=== تم التثبيت ==="
say ""
say "  افتح البرنامج من قائمة التطبيقات: «مدير البرامج»"
say "  أو من الطرفية:  $APP"
say ""
say "  أوامر سطر الأوامر:"
say "    $APP list                 اعرض برامجك"
say "    $APP info <اسم>           تفاصيل برنامج"
say "    $APP remove <اسم>         إزالة برنامج (بفحص وتأكيد)"
say "    $APP doctor               فحص الجهاز والمصادر"
say ""
case ":$PATH:" in
    *":$BIN_DIR:"*) : ;;
    *)
        say "  ⚠ المجلد $BIN_DIR ليس في PATH."
        say "    لتشغيل الأمر من أي مكان، أضف هذا السطر إلى ~/.profile ثم أعد الدخول:"
        say "      export PATH=\"\$HOME/.local/bin:\$PATH\""
        say ""
        ;;
esac
say "  لإلغاء التثبيت:  $APP-uninstall"
say ""
