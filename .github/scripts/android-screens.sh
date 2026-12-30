#!/usr/bin/env bash
# Pictures of the Android app's pages on the running emulator, in screens/. All texts are invented.
# Every page is found by its visible text, so a page that cannot be reached is reported in screens/missing.txt.
set -uo pipefail
APP=dev.screentrans
OUT=screens
mkdir -p "$OUT"
: > "$OUT/missing.txt"

shot() { adb exec-out screencap -p > "$OUT/$1.png"; }
start() { adb shell am start -W -n "$APP/.MainActivity" > /dev/null; sleep 4; }
back() { adb shell input keyevent 4; sleep 1; }
# the middle of the first visible element whose text or description is (or starts with) $1; $2: and whose id starts with it
spot() {
  adb shell uiautomator dump /sdcard/ui.xml > /dev/null 2>&1
  adb exec-out cat /sdcard/ui.xml | python3 -c '
import re, sys, xml.etree.ElementTree as X
want, id = sys.argv[1:]
nodes = [n for n in X.fromstring(sys.stdin.buffer.read()).iter("node") if n.get("resource-id", "").startswith(id)]
for match in (str.__eq__, str.startswith):
    for n in reversed(nodes):  # the bottom bar comes last
        if any(match(n.get(k, ""), want) for k in ("text", "content-desc")):
            a, b, c, d = map(int, re.findall(r"-?\d+", n.get("bounds")))
            print((a + c) // 2, (b + d) // 2); sys.exit()
' "$1" "${2:-}" 2> /dev/null
}
tap() {  # $2: the name for missing.txt, $3: see spot
  local at; at=$(spot "$1" "${3:-}")
  if [ -z "$at" ]; then echo "$2: $1" >> "$OUT/missing.txt"; return 1; fi
  adb shell input tap $at; sleep 2
}
# a button of a dialog, not one of the page behind it
tap_dialog() { tap "$1" "$2" android:id/button; }
# only note that $1 is not on the screen
see() { [ -n "$(spot "$1")" ] || echo "$2: $1" >> "$OUT/missing.txt"; }
# scroll the page: a swipe inside its scroll area, wherever that is on this screen; fails when there is none.
# $1: how much of the area, in tenths (8); $2: in how many ms (300, which lets the page run on afterwards)
down() {
  adb shell uiautomator dump /sdcard/ui.xml > /dev/null 2>&1
  local at; at=$(adb exec-out cat /sdcard/ui.xml | python3 -c '
import re, sys, xml.etree.ElementTree as X
areas = [tuple(map(int, re.findall(r"-?\d+", n.get("bounds")))) for n in X.fromstring(sys.stdin.buffer.read()).iter("node")
         if n.get("scrollable") == "true"]
a, b, c, d = max(areas, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
part = (d - b) * int(sys.argv[1]) // 20
print((a + c) // 2, (b + d) // 2 + part, (a + c) // 2, (b + d) // 2 - part)
' "${1:-8}" 2> /dev/null)
  [ -n "$at" ] || return 1
  adb shell input swipe $at "${2:-300}"; sleep 1
}
# what the screen shows now, without the top tenth: the clock changes by itself
pixels() {
  adb exec-out screencap | python3 -c '
import hashlib, struct, sys
data = sys.stdin.buffer.read()
w, h = struct.unpack("<2I", data[:8])
print(hashlib.sha256(data[len(data) - w * 4 * (h - h // 10):]).hexdigest())
'
}
# scroll until $1 is on the screen: with large text or in landscape much of a page is further down
# (slowly, half a screen at a time, so that nothing is jumped over)
reach() {
  local i before
  for i in $(seq 20); do
    [ -n "$(spot "$1")" ] && return
    before=$(pixels)
    down 5 1500 || return
    [ "$before" != "$(pixels)" ] || return
  done
}
# the lower part of the page in $1.png, as $1-down.png; $2: the page may be short enough to need none
lower() {
  local before; before=$(pixels)
  if down; then
    shot "$1-down"
    if [ "$before" = "$(pixels)" ]; then echo "$1: did not scroll" >> "$OUT/missing.txt"; fi
  elif [ -z "${2:-}" ]; then
    echo "$1: nothing to scroll" >> "$OUT/missing.txt"
  fi
}

tour() {  # $1: prefix of the names
  start; shot "$1-home"; lower "$1-home"; down; shot "$1-home-end"
  for tab in "Lịch sử" "Thuật ngữ" "Cài đặt"; do
    tap "$tab" "$1" && shot "$1-$tab"
  done
  for group in "Bộ dịch" "Hiển thị" "Nhận diện chữ" "Khóa API" "Model" "Phụ đề" "Dữ liệu" "Cập nhật"; do
    tap "Cài đặt" "$1"; reach "$group"
    if tap "$group" "$1"; then
      see "Quay lại" "$1-Cài đặt-$group"
      shot "$1-Cài đặt-$group"; lower "$1-Cài đặt-$group" short; back
    fi
  done
  adb shell am force-stop "$APP"
}

adb install -r -g android/app/build/outputs/apk/debug/app-debug.apk
adb logcat -c
adb shell wm size 720x1560; adb shell wm density 320   # 360 dp wide
# the three steps before the first translation, one state after the other
adb shell appops set $APP SYSTEM_ALERT_WINDOW deny
start; shot setup-1-overlay
see "Cho phép hiện trên ứng dụng khác" setup-1-overlay
adb shell am force-stop "$APP"
adb shell appops set $APP SYSTEM_ALERT_WINDOW allow
if [ "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" -ge 33 ]; then
  adb shell pm revoke $APP android.permission.POST_NOTIFICATIONS
  adb shell pm clear-permission-flags $APP android.permission.POST_NOTIFICATIONS user-set user-fixed
  start; shot setup-2-notifications
  if tap "Cho phép thông báo" setup-2-notifications && tap "Don" setup-2-notifications; then  # "Don't allow"
    shot setup-3-refused
    see "Chọn nguồn chụp…" setup-3-refused
  fi
  adb shell am force-stop "$APP"
  adb shell pm grant $APP android.permission.POST_NOTIFICATIONS
fi
start; shot setup-4-source
see "Chọn nguồn chụp…" setup-4-source
adb shell am force-stop "$APP"

adb shell "run-as $APP sh -c 'mkdir -p files/history && cat > files/history/com.example.lantern.jsonl'" <<'J'
{"ts": 1, "game": "com.example.lantern", "source": "Then we leave before sunset.", "translation": "Vậy thì ta đi trước lúc mặt trời lặn.", "engine": "opus-mt-en-vi", "mode": "live", "edited": false, "kind": "text"}
{"ts": 2, "game": "com.example.lantern", "source": "Nobody walks that road after dark.", "translation": "Không ai đi đường đó sau khi trời tối đâu.", "engine": "opus-mt-en-vi", "mode": "live", "edited": true, "kind": "text"}
{"ts": 3, "game": "com.example.lantern", "source": "The ferry sleeps until the bell rings.", "translation": "Con đò ngủ cho tới khi chuông reo.", "engine": "", "mode": "live", "edited": false, "kind": "subtitle"}
{"ts": 4, "game": "com.example.lantern", "source": "The bridge is out. We will have to take the long forest road around the lake, past the mill and the old watchtower.", "translation": "Cây cầu sập rồi. Ta sẽ phải đi đường rừng dài vòng quanh hồ, qua cối xay và tháp canh cũ.", "engine": "opus-mt-en-vi", "mode": "one_shot", "edited": false, "kind": "text"}
J
start; see "Lần chơi trước, " recent; adb shell am force-stop "$APP"
tour phone

# a game with a long name, chosen by hand in the list behind the title
adb shell "run-as $APP sh -c 'mkdir -p files/profiles && cat > files/profiles/com.example.harbours.json'" <<'J'
{"id": "com.example.harbours", "name": "The Extremely Long Tale of the Lantern Keeper and the Seven Drowned Harbours"}
J
long_name() {  # $1: prefix of the names, $2: what stands before the name in the list
  start
  if tap "Game: " "$1-games"; then
    shot "$1-games"
    if tap "${2:-}The Extremely Long Tale" "$1-games"; then shot "$1-long-name"; lower "$1-long-name"; fi
  fi
  adb shell am force-stop "$APP"
}
long_name phone

# types into the box with the hint or the text $1 (ASCII only: a limit of "input text")
type_in() { tap "$1" "$3" && adb shell input text "$2" && sleep 2; }
hide_keyboard() {  # Back closes only the keyboard while it is open
  adb shell dumpsys input_method | grep -q "mInputShown=true" && back
}
open_history() {  # of the game with sentences: long_name has made another one the current game
  start; tap "Lịch sử" "$1" && tap "Game. Đang chọn" "$1" && tap "com.example.lantern" "$1"
}
open_sentence() { open_history "$2"; reach "$1"; tap "$1" "$2"; }

# the history: the list, the search with and without a result, one sentence, a subtitle, the question, a rotation
tour_history() {  # $1: prefix of the names
  start; tap "Lịch sử" "$1-history" && shot "$1-history-other-game"
  adb shell am force-stop "$APP"
  open_history "$1-history"; shot "$1-history-list"
  if type_in "Tìm trong câu gốc" ferry "$1-history"; then
    hide_keyboard; shot "$1-history-found"
    [ -z "$(spot "Cây cầu sập rồi.")" ] || echo "$1-history-found: not searched" >> "$OUT/missing.txt"
    if tap ferry "$1-history"; then
      adb shell input text zzz; sleep 2; hide_keyboard; shot "$1-history-nothing"
      reach "Không tìm thấy câu nào"; see "Không tìm thấy câu nào" "$1-history-nothing"
    fi
  fi
  adb shell am force-stop "$APP"
  open_sentence "Cây cầu sập rồi." "$1-edit"; shot "$1-edit"; see "Sửa bản dịch" "$1-edit"; lower "$1-edit"
  adb shell am force-stop "$APP"
  if open_sentence "Con đò ngủ" "$1-subtitle"; then shot "$1-subtitle"; see "Phụ đề dịch sẵn, chỉ đọc." "$1-subtitle"; fi
  adb shell am force-stop "$APP"
}
tour_history phone

# the terms of a game that has none yet: the empty page, a row that is not saved through a rotation, then saved
start; tap "Thuật ngữ" terms; shot terms-empty; see "Game này chưa có thuật ngữ." terms-empty
if tap "Thêm" terms; then
  adb shell input text Lanternkeeper; sleep 2; hide_keyboard; shot terms-typed
  adb shell settings put system accelerometer_rotation 0
  adb shell settings put system user_rotation 1; sleep 3; shot terms-turned
  adb shell settings put system user_rotation 0; sleep 3; shot terms-turned-back
  reach Lanternkeeper; see Lanternkeeper terms-turned-back
  hide_keyboard; reach "Lưu"; tap "Lưu" terms; reach "Đã lưu."; shot terms-saved; see "Đã lưu." terms-saved
fi
adb shell am force-stop "$APP"

open_data() { start; tap "Cài đặt" "$1"; reach "Dữ liệu"; tap "Dữ liệu" "$1"; }
# each question of the data page, answered with no
tour_questions() {  # $1: prefix of the names
  open_data "$1-data"; reach "Xóa lịch sử của game này"
  if tap "Xóa lịch sử của game này" "$1-data"; then
    shot "$1-data-question"; see "Không lấy lại được." "$1-data-question"; tap_dialog "Không xóa" "$1-data-question"
  fi
  reach "Khôi phục từ bản sao lưu"
  if tap "Khôi phục từ bản sao lưu" "$1-data"; then
    shot "$1-restore-question"; see "Bị thay bằng bản trong file" "$1-restore-question"; tap_dialog "Hủy" "$1-restore-question"
  fi
  adb shell am force-stop "$APP"
}
tour_questions phone
# Back with unsaved text asks; staying keeps the text
open_sentence "Cây cầu sập rồi." unsaved
if type_in "Cây cầu sập rồi." "+typed" unsaved; then
  shot unsaved-keyboard; hide_keyboard; back; shot unsaved-question
  see "Có thay đổi chưa lưu" unsaved-question
  tap_dialog "Ở lại" unsaved; shot unsaved-stays; reach "Lưu bản sửa"; see "Lưu bản sửa" unsaved-stays
  # the same text after a rotation, and the question again
  adb shell settings put system accelerometer_rotation 0
  adb shell settings put system user_rotation 1; sleep 3; shot unsaved-turned
  adb shell settings put system user_rotation 0; sleep 3; shot unsaved-turned-back
  reach "Lưu bản sửa"; see "Lưu bản sửa" unsaved-turned-back
  hide_keyboard; back; see "Có thay đổi chưa lưu" unsaved-turned-back
  tap_dialog "Bỏ thay đổi" unsaved; shot unsaved-dropped; see "Tìm câu" unsaved-dropped
fi
adb shell am force-stop "$APP"

adb shell settings put system font_scale 2.0
long_name large-text "✓ "
tour large-text
tour_history large-text
tour_questions large-text
adb shell settings put system font_scale 1.0

adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 1; sleep 2
tour landscape
tour_history landscape
tour_questions landscape
# a tab and its child page survive a rotation
adb shell settings put system user_rotation 0; sleep 1
start; tap "Cài đặt" rotation; tap "Hiển thị" rotation; shot rotation-before
adb shell settings put system user_rotation 1; sleep 3; shot rotation-after; reach "Kiểu bản dịch"; see "Kiểu bản dịch" rotation-after
back; shot rotation-back-1; back; shot rotation-back-2
adb shell settings put system user_rotation 0

# Back: child page -> its tab -> Trang chính -> out of the app
start; tap "Cài đặt" back; tap "Hiển thị" back; back; shot back-1-settings; back; shot back-2-home
adb shell dumpsys activity activities | grep -m1 -E "ResumedActivity" | grep -q "$APP" || { echo "::error::Back left the app too early"; early=1; }
back

# last, because nothing is left afterwards: all of the history is deleted
open_data deleted; reach "Xóa lịch sử của mọi game"
if tap "Xóa lịch sử của mọi game" deleted && tap_dialog "Xóa" deleted; then
  shot deleted; reach "Đã xóa lịch sử của mọi game."; see "Đã xóa lịch sử của mọi game." deleted
fi
adb shell am force-stop "$APP"

adb logcat -d -v brief AndroidRuntime:E '*:S' > "$OUT/crashes.txt"
echo "Not found:"; cat "$OUT/missing.txt"
if grep -q "FATAL EXCEPTION" "$OUT/crashes.txt"; then echo "::error::The app crashed"; cat "$OUT/crashes.txt"; exit 1; fi
[ -z "${early:-}" ]
