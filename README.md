# kexedit-blender

author KexEdit rides with Blender’s Graph Editor. KexEdit Authoring targets Blender 5.3 on Linux x64 and installs separately from KexEdit Path.

## quick start

Install `kexedit_authoring.zip` from Blender Preferences → Install from Disk. The solver and Blitz track helper are bundled.

In Object Mode, choose **Add → Curve → KexEdit Ride**, or **File → Import → KexEdit Ride (.kex)** for Taiga with its sibling `controls.json`. Edit Normal, Lateral and Roll in the Graph Editor and save the `.blend` to keep the keys.

Extend a new ride by moving or adding a final key later; imported Taiga keeps its original duration. Graph frames use the scene rate at creation. Changing the rate later preserves ride time but can desync the playhead from the train.

## build and check

On Linux x64, build with Python 3, `zip` and `curl`. The build downloads the release named in `runtime.lock` and verifies its SHA-256. No KexEdit checkout or compiler is needed.

```sh
sh build-authoring.sh
sh checks/check-authoring-package.sh /tmp/kexedit_authoring.zip /path/to/Taiga.kex
```

For joint development, set `KEXEDIT_RUNTIME_ARCHIVE=/path/to/kexedit-runtime-linux-x64.tar.gz` when running `sh build-authoring.sh`. This uses a trusted local archive instead of downloading or checking the release digest. The archive must contain `kexedit-solve`, `kexedit-blitz` and `THIRD_PARTY_NOTICES.txt` at its root.

The check installs in a temporary Blender profile, edits and saves a ride, then reopens it in another process.
