# Shared by the .command launchers: cd into the logger/ folder and find the board's port.
# Uses the first USB board port (v1 Uno: /dev/cu.usbmodem24101; v2 XIAO: usually /dev/cu.usbmodem101).
cd "$(dirname "${(%):-%x}")/.." 2>/dev/null || cd "$(dirname "$0")/.." || exit 1
PORT=$(ls /dev/cu.usbmodem* 2>/dev/null | head -1)
if [ -z "$PORT" ]; then
  echo "No board found. Plug in the USB cable (a data cable), then run this again."
fi
