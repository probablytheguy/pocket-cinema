#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Wrapper for pocket_cinema.py. With no arguments it runs the interactive installer.
#   ./install.sh                  interactive install (auto-detects the SD card)
#   ./install.sh install --sd DIR install onto a specific card
#   ./install.sh rollback         undo the last install
#   ./install.sh --help           all commands
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
if [[ $# -eq 0 ]]; then set -- install; fi
case "$1" in
  -*) [[ "$1" == "-h" || "$1" == "--help" || "$1" == "--version" ]] || set -- install "$@" ;;
esac
exec python3 "$here/pocket_cinema.py" "$@"
