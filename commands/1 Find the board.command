#!/bin/zsh
# Shows the board's port and whether a program is using it.
source "$(dirname "$0")/_board.sh"
arduino-cli board list
echo
find_port && { port_free && echo "Port free: ready for any command."; }
echo "(arduino-cli may call it 'XIAO nRF52840 Sense': USB can't tell the two models apart.)"
pause_close
