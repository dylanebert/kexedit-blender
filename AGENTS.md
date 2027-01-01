# KexEdit for Blender

Compare an edit with the same operation on a native Blender F-Curve. Blender owns selection, interpolation and undo. Reproduce a wrong solve or track assembly with the runtime before changing the extension.

Pre-land check: `blender --background --factory-startup --offline-mode --command extension validate kexedit_authoring`.

Validation checks metadata only. For packaging, runtime or lifecycle changes, run the [installed check](#build-and-check) in its temporary profile. For interaction changes, use the installed UI and undo the edit without manually pushing undo steps. Direct operator calls can bypass dialogs, and scripted startup edits can leave no undo point. Never use the artist’s profile for checks.

## Build and check

Build with Python 3.11 or newer. The default target is `linux-x64`; it verifies the published runtime against `runtime.lock`. Use `--platform windows-x64` or `--platform macos-arm64` for those targets. Both require `KEXEDIT_RUNTIME_ARCHIVE` pointing to a trusted local archive. An override on any target bypasses the pinned download and digest check.

The runtime archive contains `kexedit-solve`, `kexedit-blitz` and `THIRD_PARTY_NOTICES.txt` at its root. Use `.tar.gz` on Linux and macOS; use `.zip` with `.exe` helpers on Windows.

```sh
python3 build-authoring.py
sh checks/check-authoring-package.sh kexedit-blender-linux-x64.zip /path/to/Taiga.kex
```

On Linux and macOS, keep the matching `controls.json` beside `Taiga.kex`. On Windows, use `python checks/run-authoring-package.py kexedit-blender-windows-x64.zip --new-ride-only` without Taiga. Both checks validate and install the ZIP, edit and save a ride, then reopen it in a second Blender process. Set `BLENDER` to the native Blender executable if it is not on `PATH`.

For Ride menu changes, set `profile` to the temporary directory printed by the installed check. On an isolated display with Blender 5.3’s default English layout and 100% UI scale, run:

```sh
BLENDER_USER_RESOURCES="${profile:?}/blender" blender --offline-mode --enable-event-simulate --python-exit-code 1 -P checks/check-ride-menu.py
```

Require `Ride menu passed` and no Python errors. The check covers split, motion and speed changes through the Graph Editor header, including undo and redo.
