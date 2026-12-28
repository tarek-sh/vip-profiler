#!/bin/sh
# Runs every test. Needs Linux (pseudo serial ports); the program itself is for Windows.
cd "$(dirname "$0")/.." || exit 1
fail=0
for t in test_store test_render test_acq test_robust test_reliability test_speed test_autostart; do
  if timeout 200 ${PY:-python3} tests/$t.py > /tmp/vip_$t.log 2>&1; then echo "ok    $t"; else echo "FAIL  $t"; fail=1; fi
done
for t in gui_run gui_long gui_senior gui_live gui_full gui_v14; do
  if timeout 300 ${PY:-python3} tests/$t.py /tmp/vip_shots > /tmp/vip_$t.log 2>&1 && ! grep -q "Traceback" /tmp/vip_$t.log; then echo "ok    $t"; else echo "FAIL  $t"; fail=1; fi
done
exit $fail
