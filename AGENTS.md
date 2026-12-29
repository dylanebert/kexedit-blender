# KexEdit for Blender

Compare an edit with the same operation on a native Blender F-Curve. Blender owns selection, interpolation and undo. Reproduce a wrong solve or track assembly with the runtime before changing the extension.

Pre-land check: `blender --background --factory-startup --offline-mode --command extension validate kexedit_authoring`.

Validation checks metadata only. For packaging, runtime or lifecycle changes, run the [installed check](#build-and-check) in its temporary profile. For interaction changes, also exercise the affected gesture in the installed extension. Never use the artist’s profile for checks.

## Build and check

On Linux x64 with Python 3, `zip` and `curl`, run:

```sh
sh build-authoring.sh
sh checks/check-authoring-package.sh /tmp/kexedit-blender.zip /path/to/Taiga.kex
```

Keep the matching `controls.json` beside `Taiga.kex`. The check installs the ZIP, edits and saves a ride, then reopens it in another Blender process.

The build verifies the published runtime against `runtime.lock`. For joint development only, set `KEXEDIT_RUNTIME_ARCHIVE` to a trusted local `.tar.gz` containing `kexedit-solve`, `kexedit-blitz` and `THIRD_PARTY_NOTICES.txt` at its root. This bypasses the download and digest check.
