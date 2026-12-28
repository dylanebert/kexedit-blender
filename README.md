# kexedit-blender

author KexEdit rides with Blender’s Graph Editor. KexEdit Authoring targets Blender 5.3 on Linux x64 and installs separately from KexEdit Path.

## quick start

Install `kexedit_authoring.zip` from Blender Preferences → Install from Disk. The solver and Blitz track helper are bundled.

In Object Mode, choose **Add → Curve → KexEdit Ride**, or **File → Import → KexEdit Ride (.kex)** for Taiga with its sibling `controls.json`. Edit Normal, Lateral and Roll in the Graph Editor and save the `.blend` to keep the keys.

Extend a new ride by moving or adding a final key later; imported Taiga keeps its original duration. Graph frames use the scene rate at creation. Changing the rate later preserves ride time but can desync the playhead from the train.

## build and check

The build takes Python 3 and `zip`, with `curl` for release downloads. It needs no KexEdit checkout or compiler. By default it verifies the exact release tag and SHA-256 recorded in `runtime.lock`. No release is pinned yet; for joint development, explicitly supply a trusted local `kexedit-runtime-linux-x64.tar.gz` with `kexedit-solve`, `kexedit-blitz` and `THIRD_PARTY_NOTICES.txt` at its root:

```sh
KEXEDIT_RUNTIME_ARCHIVE=/path/to/kexedit-runtime-linux-x64.tar.gz sh build-authoring.sh
sh checks/check-authoring-package.sh /tmp/kexedit_authoring.zip /path/to/Taiga.kex
```

The check installs in a temporary Blender profile, edits and saves a ride, then reopens it in another process.
