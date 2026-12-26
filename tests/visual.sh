#!/bin/sh
# ينتج لقطات الشاشة للاختبار البصري.
# يحتاج: xvfb-run, xdotool, scrot, imagemagick  (أدوات اختبار فقط)
OUTDIR="${1:-/downloads}"
cd "$(dirname "$0")/.." || exit 1
mkdir -p "$OUTDIR"
export PYTHONPATH="$(pwd)"

grab() {
  OUT="$1"; NAME="$2"; SLEEP="$3"
  sleep "$SLEEP"
  xdotool mousemove 1272 892 2>/dev/null
  sleep 0.6
  scrot -o /tmp/_raw.png 2>/dev/null
  WID=$(xdotool search --onlyvisible --name "$NAME" 2>/dev/null | head -1)
  if [ -n "$WID" ]; then
    eval "$(xdotool getwindowgeometry --shell "$WID")"
    magick /tmp/_raw.png -crop "${WIDTH}x${HEIGHT}+${X}+${Y}" +repage "$OUT"
    echo "  ✓ $OUT (${WIDTH}x${HEIGHT})"
  else
    echo "  ✗ لم أجد النافذة: $NAME"
  fi
}

echo "1) القايمة المسطّحة (برنامج محدد)"
python3 -m khaled_apps.gui --select gedit >/tmp/gui.log 2>&1 &
APP=$!
grab "$OUTDIR/shot-sections.png" "البرامج" 4
kill $APP 2>/dev/null; wait $APP 2>/dev/null

echo "2) حزمة محمية (علامة «محمي» + أزرار مقفولة)"
python3 -m khaled_apps.gui --select libgtk-3-bin --search libgtk-3-bin >/tmp/gui4.log 2>&1 &
APP=$!
grab "$OUTDIR/shot-protected.png" "البرامج" 4
kill $APP 2>/dev/null; wait $APP 2>/dev/null

echo "3) تأكيد الحذف"
rm -f /tmp/dlg-ready
python3 -m khaled_apps.gui --screenshot-confirm gedit --marker /tmp/dlg-ready >/tmp/gui2.log 2>&1 &
APP=$!
for i in $(seq 1 60); do [ -f /tmp/dlg-ready ] && break; sleep 0.25; done
grab "$OUTDIR/shot-confirm.png" "تأكيد الإزالة" 0.8
kill $APP 2>/dev/null; wait $APP 2>/dev/null

echo "4) البحث"
python3 -m khaled_apps.gui --search git >/tmp/gui5.log 2>&1 &
APP=$!
grab "$OUTDIR/shot-search.png" "البرامج" 4
kill $APP 2>/dev/null; wait $APP 2>/dev/null

echo "انتهى."
