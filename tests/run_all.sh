#!/usr/bin/env bash
# Run every MouseForge test script. Needs: the input group, writable /dev/uinput, PyQt6, python-evdev,
# python-gobject and a session D-Bus (for the fake OpenRazer daemon). Nothing touches your real config.
#   tests/run_all.sh          all suites
#   tests/run_all.sh --bench  also report the remap service's CPU use at 8 kHz
cd "$(dirname "$0")" || exit 1
fails=0
for t in test_remap test_features test_service test_tester test_conflict test_debug_hz test_gui test_edges \
         test_groups test_openrazer test_rivalcfg test_desktops test_receivers test_solaar test_coverage test_osd test_appbuttons test_gestures test_taphold test_battery_history test_recorder test_steam test_chords test_sharing test_sens test_hand test_access test_switch_health test_mouse_names test_apps test_autoapply test_buttons_view test_more_settings test_device_page test_macro_editor test_welcome test_detect; do
  printf '%-16s ' "$t"
  out=$(timeout -k 5 120 python3 -u "$t.py" 2>&1 | grep -v propagateSize)
  if echo "$out" | grep -q '^ALL PASS'; then
    echo "ok ($(echo "$out" | grep -c '^PASS') checks)"
  else
    echo "FAILED"
    echo "$out" | grep -vE '^PASS' | sed 's/^/    /'
    fails=$((fails + 1))
  fi
done
[ "$1" = "--bench" ] && { printf '%-16s ' bench_cpu; timeout 60 python3 bench_cpu.py; }
[ $fails -eq 0 ] && echo "all suites passed" || echo "$fails suite(s) failed"
exit $fails
