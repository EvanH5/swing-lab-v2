#!/bin/zsh
# Bench tests on the v2 board (also runs from a VS Code terminal: logger/launchers/Bench\ test.command).
# Saves to data/raw/YYYY-MM-DD_bench_NN/ and the vault's Session log, like a swing session.
source "$(dirname "$0")/_port.sh"
[ -z "$PORT" ] && { read -k1 "?Press any key to close."; exit 1; }
echo "Board: $PORT"
echo "Close the serial monitor first (it blocks the port)."
echo
read "NOTES?Setup notes, e.g. 'cold start, desk, nobody typing' (Enter to skip): "
echo
echo "Type a command, then Enter:"
echo "  x   sensor self-test (board still, ~1 s)"
echo "  n   still test, 20 s          N   still test, 5 min (a line every 2 s)"
echo "  h   board help                q   finish and save"
echo "During a still test don't touch or type near the board; Enter alone is safe."
echo
python3 -u session_logger.py "$PORT" --club bench --notes "$NOTES"
echo; read -k1 "?Done. Press any key to close."
