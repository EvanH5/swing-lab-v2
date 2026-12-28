#!/bin/zsh
# A swing session over the USB cable (session_logger.py). On v2 this needs the swing loop on
# the board, which comes after the bench tests.
exec "$(dirname "$0")/../logger/launchers/Start swing session.command"
