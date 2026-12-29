#!/bin/sh
set -eu
exec python3 "$(dirname "$0")/run-authoring-package.py" \
    "${1:-kexedit-blender-linux-x64.zip}" \
    --taiga "${2:-$HOME/kex/strategy/kexedit/rides/taiga/Taiga.kex}"
