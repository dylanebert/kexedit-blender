"""Locate and launch the native helpers shipped with the extension."""
from pathlib import Path
from stat import S_IXUSR
import subprocess
import sys


def helper_path(name):
    suffix = '.exe' if sys.platform == 'win32' else ''
    return Path(__file__).resolve().with_name(name + suffix)


def run_helper(name, payload, *args, fallback='Helper exited with status {status}'):
    # Both Windows helpers are console executables; leave Blender's UI undisturbed.
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
    result = subprocess.run([helper_path(name), *args], input=payload, capture_output=True,
                            creationflags=flags)
    diagnostic = result.stderr.decode(errors='replace').strip()
    if result.returncode:
        raise ValueError(diagnostic or fallback.format(status=result.returncode))
    return result.stdout, diagnostic


def prepare():
    if sys.platform == 'win32':
        return
    # Install from Disk extracts files without retaining their ZIP mode bits.
    for name in ('kexedit-solve', 'kexedit-blitz'):
        helper = helper_path(name)
        mode = helper.stat().st_mode
        if not mode & S_IXUSR:
            helper.chmod(mode | S_IXUSR)
