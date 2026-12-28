#!/bin/zsh
# A swing session over Bluetooth (ble_logger.py): fetches the swings stored on the board.
source "$(dirname "$0")/_board.sh"
cd logger || exit 1
python3 -c "import bleak" 2>/dev/null || { echo "Needs the bleak library: pip3 install bleak"; pause_close; exit 1; }
read "CLUB?Club [bench]: "; CLUB=${CLUB:-bench}
read "NOTES?Setup notes (Enter to skip): "
echo
echo "Type: a arm  x cancel  s status  :note <text>  q finish"
python3 -u ble_logger.py --club "$CLUB" --notes "$NOTES"
pause_close
