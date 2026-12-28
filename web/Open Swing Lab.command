#!/bin/zsh
# Double-click (or click from Obsidian's Run a session note) to open Swing Lab in the browser.
# Keep this window open while you use the site; close it or press Ctrl+C to stop.
cd "$(dirname "$0")" || exit 1

# An older Swing Lab still running would keep serving the old code, so close every one that was started from this
# folder, whatever its port (one left on another port also keeps the board's USB port and the phones busy).
HERE=$(pwd -P)
for PID in $(pgrep -f "server\.py"); do
  CWD=$(lsof -a -p $PID -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')
  case "$CWD|$(ps -o args= -p $PID)" in        # started in this folder, or from elsewhere by its path
    "$HERE|"*"server.py"*|"${HERE%/web}|"*" web/server.py"*|*"$HERE/server.py"*) ;;
    *) continue ;;
  esac
  echo "Closing the Swing Lab that was still running (started $(ps -o lstart= -p $PID))..."
  kill -INT $PID            # same as Ctrl+C: finishes an open session or raw capture properly
  for i in {1..100}; do kill -0 $PID 2>/dev/null || break; sleep 0.2; done     # saying goodbye to the club takes up to 12 s
  kill -0 $PID 2>/dev/null && { kill $PID; sleep 2; }     # an old copy started in the background ignores Ctrl+C
done
OLD=$(lsof -tiTCP:8765 -sTCP:LISTEN 2>/dev/null)
if [ -n "$OLD" ]; then
  echo "Port 8765 is used by another program ($(ps -o comm= -p $OLD)). Close it, then try again."
  read -k1 "?Press any key to close."; exit 1
fi

echo "Close the Arduino Serial Monitor before recording (it blocks the port)."
echo
python3 server.py
echo; read -k1 "?Swing Lab stopped. Press any key to close."
