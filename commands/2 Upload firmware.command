#!/bin/zsh
# Compiles firmware/swing_lab_v2 and uploads it to the XIAO. Only committed code goes on the board.
source "$(dirname "$0")/_board.sh"
if [ -n "$(git status --porcelain -- "$SKETCH")" ]; then
  echo "The v2 firmware has changes that aren't committed:"
  git status --short -- "$SKETCH"
  echo "Commit them first (or ask Claude), so the board always runs code that's in Git."
  pause_close; exit 1
fi
find_port || { pause_close; exit 1; }
port_free || { pause_close; exit 1; }
echo "Firmware from commit $(git log -1 --format='%h %s' -- "$SKETCH")"
echo
arduino-cli compile --fqbn "$FQBN" "$SKETCH" | tail -2 || { pause_close; exit 1; }
arduino-cli upload --fqbn "$FQBN" -p "$PORT" "$SKETCH" | tail -2
echo
echo "Done. Check it with 3 Serial monitor: type i (sensor), f (flash), x (sensor self-test)."
pause_close
