# kexedit-blender

shape a roller coaster in Blender’s Graph Editor and see the track update in the 3D Viewport.

KexEdit Authoring is a bridge between Blender’s F-Curves and the [KexEdit](https://github.com/dylanebert/kexedit) solver, not a port of the KexEdit editor.

## quick start

In Blender 5.3 on Linux x64, install `kexedit_authoring.zip` from Preferences → Install from Disk. The ZIP includes the solver and Blitz track helper. You don’t need KexEdit Path.

In Object Mode, choose **Add → Curve → KexEdit Ride**. To start from the Taiga example instead, put `controls.json` beside `Taiga.kex` and choose **File → Import → KexEdit Ride (.kex)**.

Edit the Normal, Lateral and Roll curves and save the `.blend` to keep the keys.

To extend a new ride, move the last key to a later frame or add a key beyond it. Imported Taiga keeps its original duration. Changing the scene frame rate after creating the curves preserves ride time but can put the playhead out of sync with the train.

## build and check

On Linux x64, build with Python 3, `zip` and `curl`. The build downloads the release named in `runtime.lock` and verifies its SHA-256. No KexEdit checkout or compiler is needed.

```sh
sh build-authoring.sh
sh checks/check-authoring-package.sh /tmp/kexedit_authoring.zip /path/to/Taiga.kex
```

For joint development, set `KEXEDIT_RUNTIME_ARCHIVE=/path/to/kexedit-runtime-linux-x64.tar.gz` when running `sh build-authoring.sh`. This uses a trusted local archive instead of downloading or checking the release digest. The archive must contain `kexedit-solve`, `kexedit-blitz` and `THIRD_PARTY_NOTICES.txt` at its root.

The check installs in a temporary Blender profile, edits and saves a ride, then reopens it in another process.
