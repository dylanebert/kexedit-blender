"""Blender background motion check: -- MOTION_DIR TAIGA_COPY.kex SCRATCH_DIR."""
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

import bpy

motion_dir, taiga, scratch = map(Path, sys.argv[sys.argv.index('--') + 1:])
sys.path.insert(0, str(motion_dir))
from kexedit_authoring import motion


def curve(obj, label):
    return motion.curves(obj).find(motion.path(label))


def check_new(collection):
    scene = bpy.context.scene
    settings = (scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end)
    obj = motion.seed(collection, motion.new_ride(), fps=24)
    assert motion.is_author(obj) and list(obj.users_collection) == [collection]
    yaw = curve(obj, 'Lateral')
    a, mid, end = yaw.keyframe_points
    assert tuple(k.co.x for k in (a, mid, end)) == (0, 48, 96)
    assert a.interpolation == mid.interpolation == 'BEZIER'
    baseline = motion.sample(obj)
    assert baseline['length'] == 400
    assert baseline['lanes']['yaw'][0]['values'] == [0] * 400
    scene.render.fps = 60
    assert motion.sample(obj) == baseline, 'later scene FPS changes must not retime authored motion'
    scene.render.fps = settings[0]
    sig = motion.signature(obj)
    mid.select_control_point = True
    assert motion.signature(obj) == sig, 'selection must not invalidate the solve'
    mid.handle_left.y, mid.handle_right.y = 0.25, -0.25
    yaw.update()
    values = motion.sample(obj)['lanes']['yaw'][0]['values']
    assert values[100] > 0 and values[300] < 0, 'both handles must shape their adjacent segments'
    assert motion.signature(obj) != sig
    assert motion.solve(motion.sample(obj), preview=True)['path'] != motion.solve(baseline, preview=True)['path']
    mid, end = yaw.keyframe_points[1:]
    mid.handle_left.y = mid.handle_right.y = 0
    end.co.x = 144
    yaw.update()
    assert motion.sample(obj)['length'] == 600, 'moving the last key must extend the solve'
    yaw.keyframe_points.insert(192, 0)
    yaw.update()
    extended = motion.sample(obj)
    assert extended['length'] == 800, 'inserting a later key must extend the solve'
    result = motion.solve(extended)
    assert (result['end'], result['tick']) == ('complete', 800)
    assert len(result['ticks']) == len(result['cars']) == 801
    position, _, distance, speed = result['ticks'][-1]
    # Eight seconds of a level, lossless coast at 14 m/s.
    assert abs(distance - 112) < 1e-5 and speed == 14
    assert max(abs(a - b) for a, b in zip(position, (0, 0, -112))) < 1e-5
    pitch = curve(obj, 'Normal')
    pitch.keyframe_points[-1].co.y = 1.25
    pitch.keyframe_points[-1].handle_left.y = 1.20
    pitch.update()
    assert motion.sample(obj)['lanes']['pitch'][0]['values'][-1] == 1.25
    pitch.extrapolation = 'LINEAR'
    assert motion.sample(obj)['lanes']['pitch'][0]['values'][-1] > 1.25
    while len(yaw.keyframe_points) > 1:
        yaw.keyframe_points.remove(yaw.keyframe_points[-1])
    assert motion.sample(obj)['length'] == 400, 'keep the intentional end after deleting keys'
    assert settings == (scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end)


def check_taiga(collection):
    source = taiga.read_bytes()
    controls = taiga.with_name('controls.json').read_bytes()
    obj = motion.seed(collection, motion.load_ride(taiga), fps=24)
    name = obj.name
    document = json.loads(source)
    assert motion.sample(obj) == document, 'untouched import must preserve each original sample'
    expected = motion.solve(document)
    assert (expected['end'], expected['tick']) == ('complete', document['length'])
    assert motion.solve(motion.sample(obj)) == expected
    filepath = str(scratch / 'motion.blend')
    bpy.ops.wm.save_as_mainfile(filepath=filepath)
    bpy.ops.wm.open_mainfile(filepath=filepath)
    obj = bpy.data.objects[name]
    assert motion.sample(obj) == document, 'reopen must preserve the reference and time scale'
    bpy.context.preferences.edit.use_global_undo = True
    bpy.ops.ed.undo_push(message='Imported Taiga')
    normal = curve(obj, motion.channel(234, 'normalG'))
    normal.keyframe_points[len(normal.keyframe_points) // 2].handle_right.y += 0.05
    normal.update()
    edited = motion.sample(obj)
    assert edited['lanes']['pitch'] != document['lanes']['pitch']
    for lane in ('yaw', 'roll', 'speed'):
        assert edited['lanes'][lane] == document['lanes'][lane]
    edited_expected = motion.solve(edited)
    assert edited_expected['path'] != expected['path']
    for preview in (True, False):
        sample_ms, solve_ms, total_ms = [], [], []
        for _ in range(7):
            start = perf_counter()
            sampled = motion.sample(obj)
            sampled_at = perf_counter()
            result = motion.solve(sampled, preview=preview)
            end = perf_counter()
            sample_ms.append(1000 * (sampled_at - start))
            solve_ms.append(1000 * (end - sampled_at))
            total_ms.append(1000 * (end - start))
            if preview:
                assert set(result) == {'end', 'tick', 'reason', 'constants', 'path'}
                assert all(result[key] == edited_expected[key] for key in result)
            else:
                assert result == edited_expected
        print(f'Edited Taiga {"preview" if preview else "full"}: median sample {median(sample_ms):.1f} ms, '
              f'solve {median(solve_ms):.1f} ms, total {median(total_ms):.1f} ms')
    bpy.ops.ed.undo_push(message='Handle edit')
    bpy.ops.ed.undo()
    obj = bpy.data.objects[name]
    assert motion.sample(obj) == document, 'undo must restore exact source motion'
    assert motion.solve(motion.sample(obj)) == expected
    assert taiga.read_bytes() == source and taiga.with_name('controls.json').read_bytes() == controls


collection = bpy.data.collections.new('Authored rides')
bpy.context.scene.collection.children.link(collection)
check_new(collection)
check_taiga(collection)
print('Blender authoring motion checks passed')
