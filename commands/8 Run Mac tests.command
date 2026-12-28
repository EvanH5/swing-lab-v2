#!/bin/zsh
# The host tests (no board needed): swing logic, sensor driver, flash store, Bluetooth, web pages.
source "$(dirname "$0")/_board.sh"
echo "Firmware host tests (a few minutes)..."
make -C "$SKETCH/test" test 2>&1 | grep -E "^RESULT|^- FAIL|^##" 
echo
echo "Swing Lab v2 page tests..."
python3 web/test/test_v2_pages.py 2>&1 | tail -3
echo "Full report: data/processed/v2_host_tests/summary.txt in the project folder."
pause_close
