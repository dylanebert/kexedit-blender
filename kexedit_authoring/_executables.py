"""Restore execute permission on the helpers extracted by Blender."""
from pathlib import Path
from stat import S_IXUSR


def prepare():
    # Install from Disk extracts files without retaining their ZIP mode bits.
    for name in ('kexedit-solve', 'kexedit-blitz'):
        helper = Path(__file__).with_name(name)
        mode = helper.stat().st_mode
        if not mode & S_IXUSR:
            helper.chmod(mode | S_IXUSR)
