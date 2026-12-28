# Shared by the numbered commands: go to the repo folder, find the v2 board's port and check
# that no other program has it open. Sets ROOT and PORT (PORT empty = no board / busy).
ROOT="$(cd "$(dirname "${(%):-%x}")/.." && pwd)"
cd "$ROOT" || exit 1
setopt pipefail                               # a failed compile/upload counts even through | tail
FQBN=Seeeduino:nrf52:xiaonRF52840
SKETCH=firmware/swing_lab_v2
export PATH="$HOME/.local/bin:$PATH"          # arduino-cli lives here (no Homebrew on this Mac)

find_port() {
  PORT=$(ls /dev/cu.usbmodem* 2>/dev/null | head -1)
  if [ -z "$PORT" ]; then
    echo "No board found. Plug the XIAO into the Mac with a data USB-C cable, then run this again."
    return 1
  fi
  echo "Board: $PORT"
}

port_free() {
  local users
  users=$(lsof -F c "$PORT" 2>/dev/null | sed -n 's/^c//p' | sort -u | tr '\n' ' ')
  if [ -n "$users" ]; then
    echo "The board's port is in use by: $users"
    echo "Close that first: a logger (type q), a serial monitor (Ctrl-C), Swing Lab, or a run Claude started."
    return 1
  fi
}

pause_close() { echo; read -k1 "?Press any key to close."; }
