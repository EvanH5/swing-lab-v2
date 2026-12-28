#!/bin/zsh
# Saved bench tests (self-test, still tests) as a 'bench' session in data/raw/ + the Session log.
exec "$(dirname "$0")/../logger/launchers/Bench test.command"
