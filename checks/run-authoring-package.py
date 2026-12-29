"""Validate, install and test an extension ZIP in an isolated Blender profile."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('archive', type=Path)
fixture = parser.add_mutually_exclusive_group(required=True)
fixture.add_argument('--taiga', type=Path)
fixture.add_argument('--new-ride-only', action='store_true')
args = parser.parse_args()

command = os.environ.get('BLENDER', 'blender')
blender = Path(command) if Path(command).is_absolute() else shutil.which(command)
if not blender or not Path(blender).is_file():
    parser.error(f'Blender not found: {command}')
archive = args.archive.resolve(strict=True)
taiga = args.taiga.resolve(strict=True) if args.taiga else None
if taiga and not taiga.with_name('controls.json').is_file():
    parser.error('Taiga requires the matching controls.json beside it')
check = Path(__file__).resolve().with_name('check-authoring-package.py')
profile = Path(tempfile.mkdtemp(prefix='kexedit-authoring-check.'))
print(f'Isolated check files: {profile}', flush=True)
env = {key: value for key, value in os.environ.items()
       if not key.startswith('BLENDER_USER_') and key not in ('PYTHONPATH', 'PYTHONHOME')}
env.update(HOME=str(profile), BLENDER_USER_RESOURCES=str(profile / 'blender'),
           XDG_CONFIG_HOME=str(profile / 'config'), XDG_CACHE_HOME=str(profile / 'cache'),
           XDG_DATA_HOME=str(profile / 'data'))
if sys.platform == 'win32':
    env.update(USERPROFILE=str(profile), APPDATA=str(profile / 'roaming'),
               LOCALAPPDATA=str(profile / 'local'))


def run(*arguments):
    subprocess.run([Path(blender).resolve(), '--background', '--offline-mode', *arguments],
                   cwd=profile, env=env, check=True)


run('--factory-startup', '--command', 'extension', 'validate', archive)
run('--command', 'extension', 'install-file', '--repo', 'user_default', '--enable', archive)
env['PATH'] = str(profile)
for phase, scene in (('create', []), ('reopen', [profile / 'authoring.blend'])):
    run(*scene, '--python-exit-code', '1', '--python', check, '--', phase,
        *([taiga] if taiga else []))
