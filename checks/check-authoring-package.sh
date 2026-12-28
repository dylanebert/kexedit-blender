#!/bin/sh
set -eu
archive=$(realpath "${1:-/tmp/kexedit_authoring.zip}")
taiga=$(realpath "${2:-$HOME/kex/strategy/kexedit/rides/taiga/Taiga.kex}")
blender=$(realpath "$(command -v "${BLENDER:-blender}")")
check=$(realpath "$(dirname "$0")/check-authoring-package.py")
profile=$(mktemp -d /tmp/kexedit-authoring-check.XXXXXX)
printf 'Isolated check files: %s\n' "$profile"
export HOME="$profile" BLENDER_USER_RESOURCES="$profile/blender"
export XDG_CONFIG_HOME="$profile/config" XDG_CACHE_HOME="$profile/cache" XDG_DATA_HOME="$profile/data"
unset PYTHONPATH PYTHONHOME BLENDER_USER_CONFIG BLENDER_USER_SCRIPTS BLENDER_USER_EXTENSIONS BLENDER_USER_DATAFILES
cd "$profile"
run() {
    PATH=/nonexistent "$blender" --background --offline-mode "$@"
}
"$blender" --background --offline-mode --factory-startup --command extension validate "$archive"
"$blender" --background --offline-mode --command extension install-file --repo user_default --enable "$archive"
run --python-exit-code 1 --python "$check" -- create "$taiga"
run "$profile/authoring.blend" --python-exit-code 1 --python "$check" -- reopen "$taiga"
