#!/bin/bash
# 만든 페이지를 진짜 크롬에 띄워 눈으로 확인할 캡처와 측정값을 남긴다.
# 정적 점검으로는 안 잡히는 것: 한 글자씩 끊기는 줄바꿈, 다크에서 사라지는 글자,
# 좁은 화면에서 옆으로 새는 본문.
#
#   ./verify_render.sh <standalone.html>
#
# playwright-cli 는 file: 주소를 막으므로 임시 서버를 띄웠다 바로 끈다.

set -u
export PATH="$PATH:/opt/homebrew/bin:$HOME/bin"

TARGET="${1:-}"
if [ -z "$TARGET" ] || [ ! -f "$TARGET" ]; then
  echo "쓰는 법: $0 <standalone.html>" >&2
  exit 2
fi

DIR="$(cd "$(dirname "$TARGET")" && pwd)"
FILE="$(basename "$TARGET")"
# 측정값을 품질 기록에 한 줄씩 남긴다. 실패해도 이 스크립트의 결과는 그대로다 (quality_log.py)
QLOG="$(cd "$(dirname "$0")" && pwd)/quality_log.py"
qlog_render() {
  [ "${DOCENT_QUALITY_LOG:-1}" = "0" ] && return 0
  printf '%s\n' "$2" | python3 "$QLOG" append --kind render --doc-file "$DIR/$FILE" \
    --data "{\"theme\": \"$1\"}" --stdin-json || true
  return 0
}
PORT=$((8700 + RANDOM % 200))

cd "$DIR" || exit 2
python3 -m http.server "$PORT" >/dev/null 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
python3 -c "import time; time.sleep(1.5)"

URL="http://127.0.0.1:$PORT/$FILE"

# 브라우저를 먼저 연다. 이 줄이 없으면 이후 명령이 전부
# "The browser 'default' is not open" 로 죽고, 측정값 없이 제목만 출력된다.
playwright-cli open >/dev/null 2>&1

echo "== 라이트 · 1280px =="
playwright-cli resize 1280 900 >/dev/null 2>&1
playwright-cli goto "$URL" >/dev/null 2>&1
# 이동 직후에는 이전 페이지를 측정할 수 있으므로 제목이 확인될 때까지 기다립니다.
landed=""
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  cur=$(playwright-cli eval "() => document.title" 2>/dev/null | sed -n '/^"/p' | head -1 | tr -d '"')
  [ -n "$cur" ] && [ "$cur" != "Not Found" ] && { landed=1; break; }
  python3 -c "import time; time.sleep(0.5)"
done
[ -n "$landed" ] || { echo "페이지에 도착하지 못했습니다 - 측정값을 믿지 마세요." >&2; exit 3; }

LIGHT_OUT=$(playwright-cli eval "() => {
  return {
    bodyOverflow: document.documentElement.scrollWidth - window.innerWidth,
    font: getComputedStyle(document.body).fontFamily.split(',')[0],
    emptyBlocks: [...document.querySelectorAll('section, header')].filter(el => getComputedStyle(el).opacity === '0').length
  };
}" 2>&1 | sed -n '/{/,/}/p')
[ -n "$LIGHT_OUT" ] && printf '%s\n' "$LIGHT_OUT"
qlog_render light "$LIGHT_OUT"
SHOT_LIGHT="$DIR/verify-light-${FILE%.html}.png"
playwright-cli screenshot --filename "$SHOT_LIGHT" --full-page >/dev/null 2>&1
echo "캡처: $SHOT_LIGHT"

echo "== 다크 · 400px =="
DARK="$DIR/.verify-dark-$FILE"
sed 's|<html lang="ko">|<html lang="ko" data-theme="dark">|' "$FILE" > "$DARK"
playwright-cli resize 400 900 >/dev/null 2>&1
playwright-cli goto "http://127.0.0.1:$PORT/$(basename "$DARK")" >/dev/null 2>&1
DARK_OUT=$(playwright-cli eval "() => {
  return {
    bodyOverflow: document.documentElement.scrollWidth - window.innerWidth,
    figureScroll: [...document.querySelectorAll('figure')].map(f => f.scrollWidth - f.clientWidth),
    bg: getComputedStyle(document.body).backgroundColor
  };
}" 2>&1 | sed -n '/{/,/}/p')
[ -n "$DARK_OUT" ] && printf '%s\n' "$DARK_OUT"
qlog_render dark "$DARK_OUT"
SHOT_DARK="$DIR/verify-dark-${FILE%.html}.png"
playwright-cli screenshot --filename "$SHOT_DARK" --full-page >/dev/null 2>&1
echo "캡처: $SHOT_DARK"
rm -f "$DARK"

echo
echo "위 두 캡처를 다 열어서 눈으로 확인하세요."
echo "합격선: bodyOverflow 0, emptyBlocks 0, 다크 bg 가 어두운 값, 그림 글자가 읽힘"
