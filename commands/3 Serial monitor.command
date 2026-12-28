#!/bin/zsh
# Talk to the board by hand: type a command letter + Enter (h lists them). Ctrl-C quits.
source "$(dirname "$0")/_board.sh"
find_port || { pause_close; exit 1; }
port_free || { pause_close; exit 1; }
echo "Commands: h help  i sensor  x sensor self-test  n/N still test 20 s/5 min (shown, not saved)"
echo "          f flash  l stored swings  s test swing  b battery  c LED colours  t swing-logic self-test"
echo "To SAVE a test, use 4 Bench test instead. Ctrl-C quits (do it before uploading)."
echo
arduino-cli monitor -p "$PORT" -c baudrate=115200 --quiet
