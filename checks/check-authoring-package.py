"""Exercise the installed archive in two Blender background processes."""
import hashlib
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector


phase, *taiga_paths = sys.argv[sys.argv.index('--') + 1:]
module = 'bl_ext.user_default.kexedit_authoring'
assert module in bpy.context.preferences.addons, 'Installed extension is not enabled'
assert module in sys.modules, 'Enabled extension did not load'
package = sys.modules[module]
assets, motion, runtime = package.runtime.assets, package.motion, package.runtime
installed = (Path(os.environ['BLENDER_USER_RESOURCES']) / 'extensions/user_default/kexedit_authoring').resolve()
for name, loaded in tuple(sys.modules.items()):
    if name == module or name.startswith(module + '.'):
        actual = Path(loaded.__file__).resolve()
        assert actual.is_relative_to(installed), f'{name}: loaded {actual}, expected a file under {installed}'
for helper in ('kexedit-solve', 'kexedit-blitz'):
    path = package._executables.helper_path(helper)
    expected_name = helper + ('.exe' if sys.platform == 'win32' else '')
    assert path.samefile(installed / expected_name) and path.is_file(), path
    if sys.platform != 'win32':
        assert os.access(path, os.X_OK), path


def settings():
    scene = bpy.context.scene
    return [scene.frame_start, scene.frame_end, scene.frame_current, scene.frame_subframe,
            scene.use_preview_range, scene.frame_preview_start, scene.frame_preview_end,
            scene.render.fps, scene.render.fps_base]


def layout():
    return {screen.name: sorted((a.type, a.ui_type, a.x, a.y, a.width, a.height) for a in screen.areas)
            for screen in bpy.data.screens}


def solved(author):
    track = author[assets.TRACK].data
    assert len(track.polygons) > 0, f'{author.name}: missing Blitz track'
    assert len(author[assets.HEART].data.splines) > 0, f'{author.name}: missing heartline'
    display = runtime._displays[runtime._key(bpy.context.scene, author)]
    assert display.attempted == motion.signature(author), f'{author.name}: stale solve'
    assert not display.verdict, (author.name, display.verdict)
    document = motion.sample(author)
    x, y, z = document['initial']['position']
    origin = Vector((x, -z, y))
    bpy.context.view_layer.update()
    for role in (assets.HEART, assets.TABLE, assets.TRACK, assets.TRAIN):
        assert author[role].matrix_world.translation == origin, (author.name, role, origin)
    assert author[assets.TABLE].data.vertices[0].co.length == 0, 'Placement baked into local geometry'
    digest = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    return [digest, len(track.polygons), list(track.vertices[-1].co)]


def refresh_background():
    # Background Python runs without Blender's UI timer loop. Consume its scheduled work.
    if bpy.app.timers.is_registered(runtime._refresh):
        runtime._refresh()


def edit(author):
    normal = motion.curves(author).find(motion.path('Normal'))
    key = normal.keyframe_points[1]
    for point in (key.co, key.handle_left, key.handle_right):
        point.y += 0.1
    normal.update()
    author.animation_data.action.update_tag()
    bpy.context.view_layer.update()
    refresh_background()


def scene_authors():
    return {obj.name: obj for obj in bpy.context.scene.objects if motion.is_author(obj)}


blend = Path('authoring.blend').resolve()
expected = Path('expected.json')
if phase == 'create':
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 7, 123
    scene.frame_preview_start, scene.frame_preview_end = 11, 117
    scene.use_preview_range = True
    scene.render.fps, scene.render.fps_base = 30, 1.25
    scene.frame_set(17, subframe=0.25)
    original_settings, original_layout = settings(), layout()

    assert bpy.ops.curve.kexedit_ride_add() == {'FINISHED'}
    author = bpy.context.active_object
    name = author.name
    assert name == 'editable motion' and author.animation_data.action.name == 'KexEdit Ride'
    track = author[assets.TRACK]
    author.hide_set(True)
    bpy.context.view_layer.objects.active = track
    track.select_set(True)
    assert bpy.ops.graph.kexedit_show_motion() == {'FINISHED'}
    assert bpy.context.active_object == author and author.visible_get() and author.select_get()
    assert not track.select_get() and author[assets.TABLE].hide_get()
    normal = motion.curves(author).find(motion.path('Normal'))
    assert abs(normal.keyframe_points[1].co.x - 48) < 1e-5
    original = solved(author)
    assert bpy.ops.ed.undo_push(message='Before F-Curve edit') == {'FINISHED'}
    edit(author)
    edited = solved(author)
    assert edited[0] != original[0], 'Edited key did not change authored samples'
    assert edited[2] != original[2], 'Edited key did not change the solved Blitz mesh'
    assert bpy.ops.ed.undo_push(message='After F-Curve edit') == {'FINISHED'}
    assert bpy.ops.ed.undo() == {'FINISHED'}
    bpy.context.view_layer.update()
    refresh_background()
    author = scene_authors()[name]
    assert solved(author) == original, 'Blender undo did not restore samples and mesh'
    edit(author)
    assert solved(author) == edited

    settings_panel = author.kexedit_ride
    settings_panel.speed = 16.5
    settings_panel.friction = 0.01
    settings_panel.rail = -1.25
    bpy.context.view_layer.update()
    refresh_background()
    before = motion.sample(author)
    assert before['initial']['speed'] == 16.5 and before['constants']['heartToRail'] == -1.25
    assert abs(before['constants']['friction'] - 0.01) < 1e-7
    assert solved(author)[2] != edited[2], 'Ride settings did not rebuild the track'
    assert bpy.ops.graph.kexedit_section(operation='SPLIT') == {'FINISHED'}
    assert motion.sample(author) == before, 'Split changed sampled motion'
    right = motion.author_curves(author)[motion.channel(72, 'normalG')]
    right.keyframe_points[0].co.y += 0.2
    right.update()
    after = motion.sample(author)['lanes']['pitch'][0]['values']
    original_pitch = before['lanes']['pitch'][0]['values']
    assert after[:72] == original_pitch[:72] and after[72:] != original_pitch[72:]
    assert bpy.ops.graph.kexedit_section(operation='pitchRadPerSecond') == {'FINISHED'}
    assert motion.sample(author)['lanes']['yaw'] == before['lanes']['yaw']
    assert bpy.ops.graph.kexedit_section(operation='yawRadPerSecond') == {'FINISHED'}
    assert bpy.ops.graph.kexedit_section(operation='speedMps', speed=16) == {'FINISHED'}
    lanes = motion.sample(author)['lanes']
    assert lanes['pitch'][1]['quantity'] == 'pitchRadPerSecond'
    assert lanes['yaw'][1]['quantity'] == 'yawRadPerSecond'
    assert lanes['roll'] == before['lanes']['roll']
    assert lanes['speed'][1]['values'] == [16] * (400-72)
    assert bpy.ops.graph.kexedit_section(operation='free') == {'FINISHED'}
    assert all(r['quantity'] == 'free' for r in motion.sample(author)['lanes']['speed'])
    bpy.context.view_layer.update()
    refresh_background()
    rides = {name: solved(author)}
    if taiga_paths:
        taiga_path, = taiga_paths
        assert bpy.ops.import_scene.kexedit_ride(filepath=taiga_path) == {'FINISHED'}
        taiga = bpy.context.active_object
        assert taiga.animation_data.action.name == Path(taiga_path).stem
        source = json.loads(Path(taiga_path).read_bytes())
        assert motion.sample(taiga)['lanes'] == source['lanes'], 'Taiga import changed baseline samples'
        rides[taiga.name] = solved(taiga)
        for lane, quantity in [('pitch', 'pitchRadPerSecond'), ('yaw', 'yawRadPerSecond'),
                               ('speed', 'speedMps')]:
            fc = motion.author_curves(taiga)[motion.channel(0, quantity)]
            value = fc.keyframe_points[-1].co.y
            fc.keyframe_points[-1].co.y += 0.01
            fc.update()
            changed = motion.sample(taiga)['lanes']
            assert [key for key in changed if changed[key] != source['lanes'][key]] == [lane]
            assert changed[lane][1:] == source['lanes'][lane][1:]
            if lane == 'speed':
                assert changed[lane][0]['values'][182:] == source['lanes'][lane][0]['values'][182:]
            fc.keyframe_points[-1].co.y = value
            fc.update()
        assert motion.sample(taiga) == source

        # Without the sidecar, boundaries still identify independent edits.
        sampled = Path('sampled.kex')
        sampled.write_bytes(Path(taiga_path).read_bytes())
        ride = motion.load_ride(sampled)
        spans = source['lanes']['pitch']
        obj = motion.seed(bpy.context.scene.collection, ride)
        assert motion.sample(obj) == source
        curve = motion.author_curves(obj)[motion.channel(234, 'normalG')]
        normal = [r for r in spans if r['start'] < 2071 and r['end'] > 234]
        assert [round(k.co.x) for k in curve.keyframe_points] == [234, *(r['end'] for r in normal[:-1]), 2071]
        curve.keyframe_points[2].co.y += 0.25
        curve.update()
        after = motion.sample(obj)['lanes']['pitch']
        assert [a for a, b in zip(spans, after) if a != b] == normal[1:3], 'Edit escaped its two adjacent spans'
        bpy.data.objects.remove(obj, do_unlink=True)
    assert settings() == original_settings, 'Add, edit, undo or import changed scene frame settings'
    assert layout() == original_layout, 'Add, edit, undo or import changed the editor layout'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(blend)) == {'FINISHED'}
    expected.write_text(json.dumps(dict(rides=rides, new_author=name,
                                        settings=original_settings, layout=original_layout)))
else:
    assert phase == 'reopen', phase
    actual = Path(bpy.data.filepath).resolve()
    assert actual == blend, f'Reopened {actual}, expected {blend}'
    observed = json.loads(expected.read_text())
    assert settings() == observed['settings'], 'Reopen changed scene frame settings'
    assert json.loads(json.dumps(layout())) == observed['layout'], 'Reopen changed the editor layout'
    refresh_background()
    authors = scene_authors()
    assert {name: solved(author) for name, author in authors.items()} == observed['rides'], 'Reopened keys did not reproduce the saved rides'
    author = authors[observed['new_author']]
    edit(author)
    replay = solved(author)
    assert replay[0] != observed['rides'][author.name][0], 'Reopened keys were not editable'
    assert replay[2] != observed['rides'][author.name][2], 'Reopened key edit did not update Blitz'
    assert settings() == observed['settings'], 'Reopened key edit changed scene frame settings'
print(f'Installed authoring check: {phase} passed')
