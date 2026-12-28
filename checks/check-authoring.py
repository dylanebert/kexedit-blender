"""Background refresh check in a profile with the private extension enabled."""
import importlib
from pathlib import Path
import tempfile

import bpy


addon = next(name for name in bpy.context.preferences.addons.keys()
             if name.endswith('.kexedit_authoring'))
module = importlib.import_module(addon)
runtime, motion = module.runtime, module.motion
assets = runtime.assets
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.001
scene.frame_start, scene.frame_end = 7, 180
scene.frame_set(23)
settings = (scene.render.fps, scene.render.fps_base, scene.frame_start,
            scene.frame_end, scene.frame_current)
assert bpy.ops.curve.kexedit_ride_add() == {'FINISHED'}
first = bpy.context.object
assert bpy.ops.curve.kexedit_ride_add() == {'FINISHED'}
author = bpy.context.object
assert first != author and first.users_collection[0] != author.users_collection[0]
assert (scene.render.fps, scene.render.fps_base, scene.frame_start,
        scene.frame_end, scene.frame_current) == settings
assert bpy.context.selected_objects == [author]


def track(obj):
    mesh = obj[assets.TRACK].data
    return tuple(tuple(vertex.co) for vertex in mesh.vertices)


previous = track(author)
unrelated = track(first)
state = runtime._displays[runtime._key(scene, author)]
action = author.animation_data.action
fc = motion.curves(author).find(motion.path('Normal'))
baseline = fc.keyframe_points[1].co.y
solves = []
solve = motion.solve


def record_solve(document, *, preview=False):
    solves.append(preview)
    return solve(document, preview=preview)


motion.solve = record_solve


def edit(value):
    fc.keyframe_points[1].co.y = value
    fc.update()
    action.update_tag()
    bpy.context.view_layer.update()
    assert runtime._key(scene, author) in runtime._pending, 'missed action notification'
    runtime._refresh()


# Exercise the real action/depsgraph path; stand in for the window's modal
# state in background Blender. Native gesture and GPU checks are separate.
editing = runtime._editing
runtime._editing = lambda _scene: True
edit(baseline + 0.04)
assert state.preview and track(author) == previous, 'modal edit changed published track'
edit(baseline)
runtime._editing = editing
runtime._refresh()
assert state.preview is None and track(author) == previous, 'cancel left stale output'
assert solves == [True], 'cancel triggered a full solve'

runtime._editing = lambda _scene: True
edit(baseline + 0.04)
runtime._editing = editing
runtime._refresh()
assert state.preview is None and track(author) != previous, 'confirm did not publish track'
assert track(first) == unrelated, 'an unrelated ride changed with the edit'
assert solves == [True, True, False], 'confirm should solve one full publication'
assert not runtime._pending, 'refresh did not go idle'
scene.frame_set(24)
runtime._refresh()
assert solves == [True, True, False], 'scrubbing resampled the unchanged graph'

confirmed = track(author)
slot = author.animation_data.action_slot
author.animation_data.action = None
bpy.context.view_layer.update()
runtime._refresh()
assert 'action slot' in state.invalid_input and track(author) == confirmed, 'invalid action lost the last display or explanation'
author.animation_data.action = action
author.animation_data.action_slot = slot
bpy.context.view_layer.update()
runtime._refresh()
assert not state.invalid_input, 'restoring the action left a stale error'

for linked in (False, True):
    assert bpy.ops.object.duplicate(linked=linked) == {'FINISHED'}
    copy = bpy.context.object
    assert copy.get(assets.TRACK) == author.get(assets.TRACK), 'expected copied preview reference'
    if linked:
        assert copy.data == author.data
    copy.animation_data.action = action.copy()
    duplicate_curve = motion.curves(copy).find(motion.path('Normal'))
    duplicate_curve.keyframe_points[1].co.y += 0.16
    duplicate_curve.update()
    copy.animation_data.action.update_tag()
    bpy.context.view_layer.update()
    runtime._refresh()
    assert track(author) == confirmed and runtime._key(scene, copy) not in runtime._displays
    copy.select_set(False)
    author.select_set(True)
    bpy.context.view_layer.objects.active = author

output = author[assets.TRACK]
author.select_set(False)
output.select_set(True)
bpy.context.view_layer.objects.active = output
assert bpy.ops.object.mode_set(mode='EDIT') == {'FINISHED'}
before_busy = len(solves)
edit(baseline)
assert 'Object Mode' in state.deferred and track(author) == confirmed
assert len(solves) == before_busy and runtime._key(scene, author) in runtime._pending
assert bpy.ops.object.mode_set(mode='OBJECT') == {'FINISHED'}
with tempfile.TemporaryDirectory() as directory:
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(directory) / 'busy.blend'))
assert not state.deferred and track(author) == previous, 'save did not flush the deferred edit'
edit(baseline + 0.04)

# Save with the active window on another scene and a pending edit to this ride.
# Instrument the actual publication boundary, not the event's scene argument.
other = bpy.data.scenes.new('Other Scene')
other.collection.objects.link(first)  # An author alone is not a second ride.
bpy.context.window.scene = other
assert bpy.ops.curve.kexedit_ride_add() == {'FINISHED'}
publish = assets.publish
publishes = []


def checked_publish(target, obj, result, *, update_track):
    assert bpy.context.scene == target
    assert bpy.context.view_layer in target.view_layers.values()
    assert bpy.context.evaluated_depsgraph_get().scene == target
    publishes.append((target.name, obj.name))
    return publish(target, obj, result, update_track=update_track)


assets.publish = checked_publish
fc.keyframe_points[1].co.y = baseline
fc.update()
action.update_tag()
scene_name = scene.name
with tempfile.TemporaryDirectory() as directory:
    path = str(Path(directory) / 'runtime.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    assert track(author) != confirmed, 'save did not flush a pending edit in the other scene'
    assert publishes == [(scene_name, author.name)], 'save published more than the changed canonical ride'
    assert bpy.context.scene == other, 'publishing switched the active scene'
    expected = track(author)
    name = author.name
    publishes.clear()
    bpy.ops.wm.open_mainfile(filepath=path)
    assert bpy.context.scene.name == 'Other Scene'
    author = bpy.data.scenes[scene_name].objects[name]
    assert track(author) == expected, 'saved output does not match the confirmed graph'
    runtime._refresh()
    assert track(author) == expected, 'load changed confirmed output'
    assert sorted(scene_name for scene_name, _ in publishes) == ['Other Scene', scene_name, scene_name]
    assert len(runtime._displays) == 3, 'restore registered or republished a duplicate'

    assert bpy.ops.ed.undo_push(message='Before motion edit') == {'FINISHED'}
    fc = motion.curves(author).find(motion.path('Normal'))
    fc.keyframe_points[1].co.y += 0.04
    fc.update()
    assert bpy.ops.ed.undo_push(message='After motion edit') == {'FINISHED'}
    assert bpy.ops.ed.undo() == {'FINISHED'}
    publishes.clear()
    runtime._refresh()
    assert bpy.context.scene.name == 'Other Scene'
    assert track(bpy.data.scenes[scene_name].objects[name]) == expected
    assert sorted(scene_name for scene_name, _ in publishes) == ['Other Scene', scene_name, scene_name]

assert bpy.ops.preferences.addon_disable(module=addon) == {'FINISHED'}
assert not bpy.app.timers.is_registered(runtime._refresh)
assert not bpy.app.timers.is_registered(runtime._restore)
assert not runtime._pending and not runtime._displays
assert all(callback not in handlers for handlers, callback in runtime._handlers)
print('KexEdit background refresh passed')
