"""Blender 5.3 background check: -- PACKAGE_DIRECTORY [TAIGA.kex]."""
import importlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import bpy
from mathutils import Matrix, Quaternion, Vector

package, *rides = sys.argv[sys.argv.index('--') + 1:]
package = Path(package).resolve()
sys.path.insert(0, str(package.parent))
assets = importlib.import_module(f'{package.name}.assets')
motion = importlib.import_module(f'{package.name}.motion')


def xyz(p):
    return Vector((p[0], -p[2], p[1]))


def evaluated(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 24, 1.001
timing = scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end
fps = timing[0] / timing[1]
collection = bpy.data.collections.new('ride assets check')
scene.collection.children.link(collection)
document = motion.load_ride(rides[0]) if rides else motion.new_ride()
ride = motion.seed(collection, document, fps=fps)
heart, table, track, train = assets.seed_assets(collection, ride)
assert set(collection.objects) == {ride, heart, table, track, train}
assert not table.visible_get() and table.hide_render
before = perf_counter()
result = motion.solve(motion.sample(ride))
solved = perf_counter()
assets.publish(scene, ride, result)
published = perf_counter()
assert result['end'] == 'complete', result['reason']
assert (scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end) == timing
print(f'{len(result["ticks"])} ticks: solve {1e3*(solved-before):.1f} ms; publish {1e3*(published-solved):.1f} ms')

rows = result['ticks']
points = heart.data.splines[0].points
assert len(points) == len(table.data.vertices) == len(rows)
stations = [0.0]
for a, b in zip(points[:-1], points[1:]):
    stations.append(stations[-1] + (b.co.xyz - a.co.xyz).length)
for (p, q, _, _), point, (tangent, normal) in zip(rows, points, assets.zero_frames(scene, heart, stations), strict=True):
    assert (point.co.xyz - xyz(p)).length < 0.0002
    up = xyz(Quaternion((q[3], *q[:3])) @ Vector((0, 1, 0)))
    assert normal.cross(tangent).angle(up - tangent*up.dot(tangent)) < 0.003
assert len(track.data.polygons) > 100 and track.data.validate() is False
assert set(p.material_index for p in track.data.polygons) == {0, 1, 2}
assert track.data.attributes['custom_normal'].domain == 'POINT'

preview = motion.solve(motion.sample(ride), preview=True)
assert 'ticks' not in preview and 'cars' not in preview
line = assets.HeartlineDrawing()
line.update(preview)
assert line.shader is None and len(line.lines) == 3
p = preview['path']['poses'][1]
assert (Vector(line.lines[0][1]) - xyz(p[:3])).length < 1e-5
line.update({})
assert not line.lines

# Project actual mesh bounds, independent of the heartline or original car mesh.
def overview(train, scale, center=(0, 0), ui_scale=1):
    obj = train.evaluated_get(bpy.context.evaluated_depsgraph_get())
    region = SimpleNamespace(width=800, height=600)
    projection = Matrix.Diagonal((scale, scale, scale, 1))
    projection.translation = (-scale*center[0], -scale*center[1], 0)
    view = SimpleNamespace(perspective_matrix=projection)
    return assets.cars.overview_marker(obj, region, view, ui_scale)


# Use effective FPS (including fps_base), not the graph's frozen scale.
# Frame 53 at 25 fps reaches tick 212 despite float32 time error.
for rate, base, frame in ((24, 1.001, 0), (24, 1.001, 3), (24, 1.001, 48), (25, 1, 53)):
    scene.render.fps, scene.render.fps_base = rate, base
    scene.frame_set(frame)
    tick = round(frame * base / rate * 100)
    source = train.data.vertices[0].co
    actual = evaluated(train).vertices
    n = len(train.data.vertices)
    assert len(actual) == 4*n
    expected = [xyz(Vector(p) + Quaternion((q[3], *q[:3])) @ Vector((source.x, source.z, -source.y)))
                for p, q in result['cars'][tick]]
    assert all(any((v.co - e).length < .0002 for v in actual[:][::n]) for e in expected), (frame, tick)
    xy = [(train.matrix_world @ v.co)[:2] for v in actual]
    center = [(min(axis) + max(axis)) / 2 for axis in zip(*xy)]
    point, opacity = overview(train, .001)
    assert opacity == 1 and (point - Vector((400 + .4*center[0], 300 + .3*center[1]))).length < .001, frame
radius = Vector((400*max(abs(x-center[0]) for x, _ in xy),
                 300*max(abs(y-center[1]) for _, y in xy))).length
assert abs(overview(train, 42/radius, center)[1] - .5) < .001
assert overview(train, 42/radius, center, ui_scale=2)[1] == 1
assert overview(train, 60/radius, center) is None, 'Marker should yield when zoomed in'
scene.frame_set(-1)
assert not evaluated(train).vertices and overview(train, .001) is None
scene.render.fps, scene.render.fps_base = timing[:2]
scene.frame_set(12)

replacement = bpy.data.meshes.new('artist car')
replacement.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
train.data = replacement
assert len(evaluated(train).vertices) == 12 and overview(train, .001) is not None
for obj in (heart, track, train):
    obj.hide_set(True)
    assert not obj.visible_get() and all(o.visible_get() for o in (heart, track, train) if o != obj)
    obj.hide_set(False)
paint = bpy.data.materials.new('artist paint')
track.data.materials[0] = paint
modifier = track.modifiers.new('artist bevel', 'BEVEL')
modifier.show_viewport = False
old_endpoint = points[-1].co.copy()
old_rail = track.data.vertices[-1].co.copy()
old_heart_world = heart.matrix_world @ old_endpoint.xyz
old_rail_world = track.matrix_world @ old_rail
try:
    assets.publish(scene, ride, dict(result, ticks=[rows[0], rows[0]]))
except ValueError as error:
    assert 'rail reference does not advance' in str(error), error
else:
    raise AssertionError('Blitz accepted a degenerate rail interval')
assert points[-1].co == old_endpoint and track.data.vertices[-1].co == old_rail
assert len(table.data.vertices) == len(rows) and len(evaluated(train).vertices) == 12

fixture = motion.seed(collection, motion.new_ride(), fps=fps)
changed = motion.sample(fixture)
bpy.data.objects.remove(fixture, do_unlink=True)
changed['initial']['speed'] = 5
changed['initial']['rotation'] = [2**-.5, 0, 0, 2**-.5]
short = motion.solve(changed)
assert short['end'] != 'complete' and 1 < len(short['ticks']) < len(rows), short['end']
heart.hide_set(True)
track.hide_set(True)
assets.publish(scene, ride, short, update_track=False)
assert track.data.vertices[-1].co == old_rail
assets.publish(scene, ride, short)
assert heart.hide_get() and track.hide_get() and train.visible_get()
assert track.data.materials[0] == paint and track.modifiers[0] == modifier
bpy.context.view_layer.update()
assert (heart.matrix_world @ heart.data.splines[0].points[-1].co.xyz - old_heart_world).length > 1
assert (track.matrix_world @ track.data.vertices[-1].co - old_rail_world).length > 1
assert heart.data.splines[0].points[-1].co.xyz == xyz(short['ticks'][-1][0])
assert not evaluated(train).vertices and overview(train, .001) is None
for count in (0, 1):
    assets.publish(scene, ride, dict(short, ticks=short['ticks'][:count], cars=[]))
    assert len(table.data.vertices) == count and not track.data.vertices
    assert len(heart.data.splines) == count
    if count:
        assert len(heart.data.splines[0].points) == 1
    assert not evaluated(train).vertices
assets.publish(scene, ride, result)
assert len(evaluated(train).vertices) == 12

# A copied author initially inherits the original's preview object references.
other_author = ride.copy()
collection.objects.link(other_author)
assert other_author[assets.TRACK] == track
assets.publish(scene, other_author, short)
assert len(table.data.vertices) == len(rows) and track.data.vertices[-1].co == old_rail
bpy.data.objects.remove(other_author, do_unlink=True)

# A busy owned mesh must not let a direct publish update only the other outputs.
track.hide_set(False)
bpy.context.view_layer.objects.active = track
bpy.ops.object.mode_set(mode='EDIT')
try:
    assets.publish(scene, ride, short)
except ValueError as error:
    assert 'exit edit mode on track' in str(error).lower(), error
else:
    raise AssertionError('publication accepted a busy track')
finally:
    bpy.ops.object.mode_set(mode='OBJECT')
    track.hide_set(True)
assert len(table.data.vertices) == len(rows)

# Linked duplicates keep the old geometry when the owned preview changes.
managed = (heart, table, track)
linked = []
for obj in managed:
    duplicate = bpy.data.objects.new('linked ' + obj.name, obj.data)
    collection.objects.link(duplicate)
    linked.append(duplicate)
old_data = [o.data for o in managed]
assets.publish(scene, ride, short)
assert all(o.data != d for o, d in zip(managed, old_data)), 'publish must detach shared data'
assert all(o.data == d for o, d in zip(linked, old_data))
assert (linked[0].data.splines[0].points[-1].co - old_endpoint).length < 1e-5
assert len(linked[1].data.vertices) == len(rows)
assert (linked[2].data.vertices[-1].co - old_rail).length < 1e-5
assert track.data.materials[0] == paint and track.modifiers[0] == modifier
for duplicate in linked:
    bpy.data.objects.remove(duplicate, do_unlink=True)
private = [o.data for o in managed]
original_names = [data.name for data in private]
assets.publish(scene, ride, result)
assert [o.data for o in managed] == private
assert all(not data.use_fake_user for data in private)

# Unrelated meshes and a copied generated curve are not write targets,
# even if swapped before reopening the file.
other_data = (heart.data.copy(), bpy.data.meshes.new('artist samples'), bpy.data.meshes.new('artist track'))
for mesh in other_data[1:]:
    mesh.from_pydata([(10, 20, 30)], [], [])
for obj, data in zip(managed, other_data):
    obj.data = data

with TemporaryDirectory() as directory:
    filepath = str(Path(directory) / 'assets.blend')
    name = ride.name
    bpy.ops.wm.save_as_mainfile(filepath=filepath)
    bpy.ops.wm.open_mainfile(filepath=filepath)
    scene = bpy.context.scene
    ride = scene.objects[name]
    heart, table, track, train = (ride[key] for key in (assets.HEART, assets.TABLE, assets.TRACK, assets.TRAIN))
    assert heart.hide_get() and track.hide_get() and not table.visible_get()
    assert track.modifiers[0].name == 'artist bevel'
    data = [o.data for o in (heart, table, track)]
    assets.publish(scene, ride, short)
    assert [o.data for o in (heart, table, track)] == data
    assert (heart.data.splines[0].points[-1].co - old_endpoint).length < 1e-5
    assert all(len(o.data.vertices) == 1 and o.data.vertices[0].co == Vector((10, 20, 30))
               for o in (table, track))
    # Restoring the original datablocks after reopen restores publication too.
    for obj, name, ids in zip((heart, table, track), original_names,
                              (bpy.data.curves, bpy.data.meshes, bpy.data.meshes)):
        obj.data = ids[name]
    assets.publish(scene, ride, short)
    assert len(table.data.vertices) == len(short['ticks'])
    assert (track.data.vertices[-1].co - old_rail).length > 1
    for key in (assets.HEART, assets.TRACK, assets.TRAIN):
        bpy.data.objects.remove(ride[key], do_unlink=True)
        assert ride.get(key) is None
        assets.publish(scene, ride, result)
        assert len(table.data.vertices) == len(rows)
    assert set(ride.users_collection[0].objects) == {ride, table}
print('Geometry, car placement, visibility, reopen and artist data protection checked')
