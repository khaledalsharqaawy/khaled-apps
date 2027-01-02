#!/bin/sh
# يشغّل كل الاختبارات: منطق الأمان + قراءة الجهاز + التنفيذ + الواجهة.
# الواجهة تحتاج شاشة افتراضية (xvfb-run).
cd "$(dirname "$0")/.." || exit 1
FAIL=0

echo "── 1) منطق الأمان (بدون جهاز)"
python3 -m unittest tests.test_safety || FAIL=1

echo
echo "── 2) قراءة الجهاز والمحاكاة الحقيقية"
python3 -m unittest tests.test_data || FAIL=1

echo
echo "── 3) التنفيذ (subprocess مزيّف)"
python3 -m unittest tests.test_exec || FAIL=1

echo
echo "── 4) الواجهة (شاشة افتراضية)"
if command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a -s "-screen 0 1280x900x24" python3 -m unittest tests.test_gui || FAIL=1
else
    echo "  تخطّي: xvfb-run غير مثبّت"
fi

echo
echo "── 5) الحذف الموحّد والتركيز الابتدائي"
if command -v xvfb-run >/dev/null 2>&1; then
    xvfb-run -a -s "-screen 0 1280x900x24" python3 -m unittest tests.test_delete_focus || FAIL=1
else
    echo "  تخطّي: xvfb-run غير مثبّت"
fi

echo
echo "── 6) لقطات الشاشة"
if command -v xvfb-run >/dev/null 2>&1 && command -v xdotool >/dev/null 2>&1 \
        && command -v scrot >/dev/null 2>&1; then
    OUT="${SHOT_DIR:-/downloads}"
    xvfb-run -a -s "-screen 0 1280x900x24" tests/visual.sh "$OUT" git || FAIL=1
    xvfb-run -a -s "-screen 0 1280x900x24" python3 -m unittest tests.test_gui.TestScreenshots || FAIL=1
else
    echo "  تخطّي: أدوات اللقطات غير متوفرة"
fi

echo
if [ "$FAIL" -eq 0 ]; then
    echo "✓ كل الاختبارات نجحت"
else
    echo "✗ فيه اختبارات فشلت"
fi
exit "$FAIL"
