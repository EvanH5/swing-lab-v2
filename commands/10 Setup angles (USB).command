#!/bin/zsh
# The setup angle test: the club's loft and lie against a phone's level, 10 positions, no swing.
source "$(dirname "$0")/_board.sh"
find_port && port_free && python3 logger/setup_angles.py "$PORT"
pause_close
