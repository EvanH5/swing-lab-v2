#!/bin/zsh
# Records the raw 1 kHz stream to a CSV.
source "$(dirname "$0")/_port.sh"
[ -z "$PORT" ] && { read -k1 "?Press any key to close."; exit 1; }
echo "Board: $PORT"
echo "Close the Arduino Serial Monitor first (it blocks the port)."
echo
read "NAME?File name, e.g. $(date +%Y-%m-%d)_7iron_raw01: "
NAME=${NAME:-$(date +%Y-%m-%d_%H%M%S)_raw}
DATA=$(python3 project_paths.py project)   # the folder that holds data/
echo "Recording to $DATA/data/raw/$NAME.csv. Press Ctrl+C to stop."
python3 stream_logger.py "$PORT" "$DATA/data/raw/$NAME.csv"
[ -f "$DATA/tools/vault_tables.py" ] && python3 "$DATA/tools/vault_tables.py"   # notes table (not part of the repo)
echo; read -k1 "?Done. Press any key to close."
