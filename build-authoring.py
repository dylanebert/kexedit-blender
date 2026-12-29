"""Assemble a Blender extension ZIP from a platform's runtime archive."""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tarfile
import tempfile
from urllib.request import urlretrieve
import zipfile

ROOT = Path(__file__).resolve().parent
LINUX = 'linux-x64'
PLATFORMS = (LINUX, 'windows-x64', 'macos-arm64')


def pinned_runtime(directory):
    fields = (ROOT / 'runtime.lock').read_text().splitlines()
    for key, pattern in (('version', r'v?[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?'),
                         ('sha256', r'[0-9a-f]{64}')):
        values = [line.split()[1:] for line in fields if line.split()[:1] == [key]]
        if len(values) != 1 or len(values[0]) != 1 or not re.fullmatch(pattern, values[0][0]):
            raise ValueError('Invalid KexEdit release pin in runtime.lock.')
        if key == 'version':
            version = values[0][0]
        else:
            digest = values[0][0]
    archive = directory / 'kexedit-runtime-linux-x64.tar.gz'
    urlretrieve(f'https://github.com/dylanebert/kexedit/releases/download/{version}/{archive.name}', archive)
    with archive.open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != digest:
            raise ValueError('KexEdit runtime SHA-256 mismatch.')
    return archive


def matches_platform(helper, platform):
    with helper.open('rb') as source:
        header = source.read(64)
        if platform == LINUX:
            # ELF64, little-endian, EM_X86_64
            return header[:6] == b'\x7fELF\x02\x01' and header[18:20] == b'\x3e\x00'
        if platform == 'macos-arm64':
            # Little-endian Mach-O 64-bit, CPU_TYPE_ARM64
            return header[:8] == b'\xcf\xfa\xed\xfe\x0c\x00\x00\x01'
        if len(header) != 64 or header[:2] != b'MZ':
            return False
        source.seek(int.from_bytes(header[60:64], 'little'))
        return source.read(6) == b'PE\x00\x00\x64\x86'


def unpack_runtime(archive, package, platform):
    suffix = '.exe' if platform == 'windows-x64' else ''
    helpers = (f'kexedit-solve{suffix}', f'kexedit-blitz{suffix}')
    with runtime_members(archive, platform) as (entries, open_member):
        for name in (*helpers, 'THIRD_PARTY_NOTICES.txt'):
            matches = [(member, valid) for filename, member, valid in entries if filename == name]
            if len(matches) != 1 or not matches[0][1]:
                raise ValueError(f'{archive}: expected one nonempty regular file named {name} at the archive root')
            dest = package / name
            with open_member(matches[0][0]) as source, dest.open('wb') as target:
                shutil.copyfileobj(source, target)
            if name in helpers and not matches_platform(dest, platform):
                raise ValueError(f'{archive}: {name} is not a {platform} executable')
            dest.chmod(0o755 if name in helpers else 0o644)


@contextmanager
def runtime_members(archive, platform):
    if platform == 'windows-x64':
        with zipfile.ZipFile(archive) as runtime:
            yield [(m.filename, m, m.file_size and not m.is_dir()
                    and stat.S_IFMT(m.external_attr >> 16) in (0, stat.S_IFREG))
                   for m in runtime.infolist()], runtime.open
    else:
        with tarfile.open(archive, 'r:gz') as runtime:
            yield [(m.name, m, m.size and m.isfile()) for m in runtime.getmembers()], runtime.extractfile


def build(platform, output, local_archive):
    if not local_archive and platform != LINUX:
        raise ValueError(f'{platform} requires KEXEDIT_RUNTIME_ARCHIVE (trusted local archive).')
    output = output.resolve()
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch)
        package = stage / 'package'
        package.mkdir()
        archive = Path(local_archive) if local_archive else pinned_runtime(stage)
        unpack_runtime(archive, package, platform)
        extension = ROOT / 'kexedit_authoring'
        for source in (ROOT / 'LICENSE', ROOT / 'RUNTIME-LICENSE.txt', *extension.glob('*.py')):
            shutil.copyfile(source, package / source.name)
        manifest = (extension / 'blender_manifest.toml').read_text(encoding='utf-8')
        manifest, count = re.subn(r'^platforms = .*$', f'platforms = ["{platform}"]', manifest, flags=re.M)
        if count != 1:
            raise ValueError('Expected one platforms entry in blender_manifest.toml.')
        (package / 'blender_manifest.toml').write_text(manifest, encoding='utf-8')
        bundle = stage / 'package.zip'
        with zipfile.ZipFile(bundle, 'w', zipfile.ZIP_DEFLATED) as zipped:
            for member in sorted(package.iterdir()):
                zipped.write(member, member.name)
        bundle.replace(output)
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=PLATFORMS, default=LINUX)
    parser.add_argument('output', nargs='?', type=Path)
    args = parser.parse_args()
    try:
        build(args.platform, args.output or Path(f'kexedit-blender-{args.platform}.zip'),
              os.environ.get('KEXEDIT_RUNTIME_ARCHIVE'))
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        parser.exit(1, f'{exc}\n')
