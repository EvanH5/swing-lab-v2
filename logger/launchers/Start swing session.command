#!/bin/zsh
# Click from Obsidian (Run a session note) to record a swing session.
source "$(dirname "$0")/_port.sh"
[ -z "$PORT" ] && { read -k1 "?Press any key to close."; exit 1; }
echo "Board: $PORT"
echo "Close the Arduino Serial Monitor first (it blocks the port)."
echo
read "CLUB?Club [7iron]: "; CLUB=${CLUB:-7iron}
read "NOTES?Setup notes (Enter to skip): "
echo
echo "Press the button → hold still (LED blinks) → LED solid = armed → swing."
echo "Type ':note …' after a swing, 'n' for a static test, 'q' to finish."
echo
python3 session_logger.py "$PORT" --club "$CLUB" --notes "$NOTES"
echo; read -k1 "?Done. Press any key to close."
