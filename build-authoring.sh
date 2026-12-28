#!/bin/sh
set -eu
output=$(realpath -m "${1:-/tmp/kexedit_authoring.zip}")
[ "$(uname -s):$(uname -m)" = Linux:x86_64 ] || { echo 'Linux x64 required' >&2; exit 1; }
archive=${KEXEDIT_RUNTIME_ARCHIVE:-}
if [ -n "$archive" ]; then
    archive=$(realpath -e -- "$archive")
fi
cd "$(dirname "$0")"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
if [ -z "$archive" ]; then
    version=$(awk '$1 == "version" {if (++n > 1 || NF != 2) exit 1; print $2}' runtime.lock)
    sha256=$(awk '$1 == "sha256" {if (++n > 1 || NF != 2) exit 1; print $2}' runtime.lock)
    if [ -z "$version" ] && [ -z "$sha256" ]; then
        echo 'No KexEdit runtime release pinned; set KEXEDIT_RUNTIME_ARCHIVE to a local archive.' >&2
        exit 1
    fi
    if ! printf '%s\n' "$version" | grep -Eq '^v?[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$' ||
       ! printf '%s\n' "$sha256" | grep -Eq '^[0-9a-f]{64}$'; then
        echo 'Invalid KexEdit release pin in runtime.lock.' >&2
        exit 1
    fi
    archive="$stage/kexedit-runtime-linux-x64.tar.gz"
    curl -fsSL -o "$archive" "https://github.com/dylanebert/kexedit/releases/download/$version/kexedit-runtime-linux-x64.tar.gz"
    printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check --status || {
        echo 'KexEdit runtime SHA-256 mismatch.' >&2
        exit 1
    }
fi
mkdir "$stage/package"
python3 - "$archive" "$stage/package" <<'PY'
import shutil
import sys
import tarfile
from pathlib import Path

archive, package = map(Path, sys.argv[1:])
with tarfile.open(archive, 'r:gz') as runtime:
    for name, mode in (('kexedit-solve', 0o755), ('kexedit-blitz', 0o755),
                       ('THIRD_PARTY_NOTICES.txt', 0o644)):
        members = [entry for entry in runtime.getmembers() if entry.name == name]
        if len(members) != 1 or not members[0].isfile() or members[0].size == 0:
            sys.exit(f'{archive}: expected one nonempty regular file named {name} at the archive root')
        dest = package / name
        with runtime.extractfile(members[0]) as source, dest.open('wb') as target:
            shutil.copyfileobj(source, target)
        dest.chmod(mode)
PY
cp kexedit_authoring/*.py kexedit_authoring/blender_manifest.toml "$stage/package/"
(cd "$stage/package" && zip -q "$stage/kexedit_authoring.zip" ./*)
mv -T "$stage/kexedit_authoring.zip" "$output"
printf '%s\n' "$output"
