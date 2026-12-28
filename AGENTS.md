# KexEdit Authoring

Compare an edit with the same operation on a native Blender F-Curve. Blender owns selection, interpolation and undo. Reproduce a wrong solve or track assembly with the runtime before changing the extension.

Pre-land check: `blender --background --factory-startup --offline-mode --command extension validate kexedit_authoring`.

Validation checks metadata only. For packaging, runtime or lifecycle changes, run the [installed check](README.md#build-and-check) in its temporary profile. For interaction changes, also exercise the affected gesture in the installed extension. Never use the artist’s profile for checks.
