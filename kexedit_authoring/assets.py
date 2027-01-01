"""Derived publication and independently removable Blender previews."""
from math import atan2, tau
from uuid import uuid4

import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector
import numpy as np

from . import blitz, train as cars

TABLE, TRACK, TRAIN, HEART = 'solved samples', 'track', 'train', 'heartline'
PATH_COLORS = (0xebdbb2, 0xcc241d, 0x6b9d65)
_OWNER = '_kexedit_preview_owner'
_DATA = '_kexedit_preview_data'
_STAMP = '_kexedit_output_stamp'
_TOKEN = '_kexedit_output_token'


def owned(ride, key):
    obj = ride.get(key) if ride else None
    if isinstance(obj, bpy.types.Object) and not obj.library and obj.get(_OWNER) == ride:
        return obj
    return None


def preview_owner(obj):
    ride = obj.get(_OWNER)
    if isinstance(ride, bpy.types.Object) and any(owned(ride, key) == obj for key in (HEART, TABLE, TRACK, TRAIN)):
        return ride
    return None


def generated(ride, key):
    """Find the local output still using its original generated datablock."""
    obj = owned(ride, key)
    if obj is None or (data := obj.data) is None or data.library or obj.get(_DATA) != data:
        return None
    # Ordinary ID copies drop asset metadata. Clipboard copies keep it but
    # copy the token, without bringing unrelated ride objects into the scene.
    token, stamp = ride.get(_TOKEN), obj.get(_STAMP)
    if (token and stamp and data.get(_TOKEN) == token
            and data.asset_data and data.asset_data.get(_STAMP) == stamp):
        return obj
    return None


def busy_output(ride):
    outputs = [generated(ride, role) for role in (HEART, TABLE, TRACK)]
    outputs.append(owned(ride, TRAIN))
    return next((obj for obj in outputs if obj and obj.mode != 'OBJECT'), None)


def output_status(ride):
    """Distinguish deliberate replacement from a matching but unverified claim."""
    legacy, unverified = [], []
    for role in (HEART, TABLE, TRACK):
        obj = owned(ride, role)
        if obj is None or (data := obj.data) is None or obj.get(_DATA) != data:
            continue
        if _STAMP not in obj:
            legacy.append(role)
        elif not generated(ride, role):
            unverified.append(role)
    return legacy, unverified


def _claim(obj):
    data = obj.data
    # Mesh and legacy Curve data are not shown in the standard Asset Browser.
    # Keep their ordinary lifetime: marking an asset would add a fake user.
    fake_user = data.use_fake_user
    data.asset_mark()
    data.use_fake_user = fake_user
    # A new claim retires any old shared datablock without modifying it.
    stamp = uuid4().hex
    data.asset_data[_STAMP] = stamp
    data[_TOKEN] = obj[_OWNER][_TOKEN]
    obj[_STAMP] = stamp
    obj[_DATA] = data


def _detach(obj):
    # The object and its persistent ownership reference each count as a user.
    if obj.data.users > 2:
        obj.data = obj.data.copy()
        _claim(obj)


def link(collection, name, data):
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj


def zero_frames(scene, curve, stations):
    """Ask Blender for the actual evaluated POLY frame at each knot."""
    table = bpy.data.meshes.new('Tilt calibration stations')
    table.from_pydata([(0, 0, 0)] * len(stations), [], [])
    table.attributes.new('station', 'FLOAT', 'POINT').data.foreach_set('value', stations)
    query = link(scene.collection, table.name, table)
    group = bpy.data.node_groups.new('Tilt calibration', 'GeometryNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        group.interface.new_socket(name='Geometry', in_out=direction, socket_type='NodeSocketGeometry')
    node, wire = group.nodes.new, group.links.new
    source, sink = node('NodeGroupInput'), node('NodeGroupOutput')
    info = node('GeometryNodeObjectInfo')
    info.inputs['Object'].default_value = curve
    attr = node('GeometryNodeInputNamedAttribute')
    attr.data_type = 'FLOAT'
    attr.inputs['Name'].default_value = 'station'
    sample = node('GeometryNodeSampleCurve')
    sample.mode = 'LENGTH'
    wire(info.outputs['Geometry'], sample.inputs['Curves'])
    wire(attr.outputs['Attribute'], sample.inputs['Length'])
    geometry = source.outputs['Geometry']
    for name in ('Tangent', 'Normal'):
        store = node('GeometryNodeStoreNamedAttribute')
        store.data_type, store.domain = 'FLOAT_VECTOR', 'POINT'
        store.inputs['Name'].default_value = name
        wire(geometry, store.inputs['Geometry'])
        wire(sample.outputs[name], store.inputs['Value'])
        geometry = store.outputs['Geometry']
    wire(geometry, sink.inputs['Geometry'])
    query.modifiers.new(group.name, 'NODES').node_group = group
    try:
        attrs = query.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.attributes
        return [(t.vector.copy(), n.vector.copy()) for t, n in zip(
            attrs['Tangent'].data, attrs['Normal'].data, strict=True)]
    finally:
        bpy.data.objects.remove(query, do_unlink=True)
        bpy.data.meshes.remove(table)
        bpy.data.node_groups.remove(group)


def native_curve(scene, obj, positions, up):
    curve = obj.data
    count = len(positions)
    if not count:
        curve.splines.clear()
        return
    if len(curve.splines) != 1 or len(curve.splines[0].points) != count:
        curve.splines.clear()
        curve.splines.new('POLY').points.add(count-1)
    points = curve.splines[0].points
    points.foreach_set('co', np.column_stack((positions, np.ones(count))).astype(np.float32).ravel())
    points.foreach_set('tilt', np.zeros(count, np.float32))
    curve.update_tag()
    if count == 1:
        return
    stations = np.r_[0., np.linalg.norm(np.diff(positions, axis=0), axis=1).cumsum()]
    # Calibration must not run artist modifiers or depend on the preview's eye.
    raw = link(scene.collection, 'Tilt calibration curve', curve)
    try:
        baseline = zero_frames(scene, raw, stations.astype(np.float32))
    finally:
        bpy.data.objects.remove(raw, do_unlink=True)
    angles = []
    previous = 0.0
    for direction, (tangent, normal) in zip(up, baseline, strict=True):
        direction = Vector(direction)
        zero = normal.cross(tangent)
        angle = atan2(tangent.dot(zero.cross(direction)), zero.dot(direction))
        previous = angle + tau * round((previous-angle)/tau)
        angles.append(previous)
    points.foreach_set('tilt', angles)
    curve.update_tag()


def blender_axes(v):
    return np.stack((v[..., 0], -v[..., 2], v[..., 1]), axis=-1)


def rotate(q, v):
    v = np.asarray(v, dtype=q.dtype)
    t = 2*np.cross(q[..., :3], v)
    return blender_axes(v + q[..., 3:4]*t + np.cross(q[..., :3], t))


def heartline_segments(path):
    if not path:
        return ()
    poses = np.asarray(path['poses'], np.float32).reshape(-1, 8)
    p, q = blender_axes(poses[:, :3]), poses[:, 4:]
    return (np.stack((p[:-1], p[1:]), axis=1).reshape(-1, 3),
            *(np.stack((p, p + path['spacing']*rotate(q, axis)), axis=1).reshape(-1, 3)
              for axis in ((1, 0, 0), (0, 1, 0))))


class HeartlineDrawing:
    def __init__(self):
        self.lines = ()
        self.batches = None
        self.shader = None

    def update(self, result):
        self.lines = heartline_segments(result.get('path'))
        self.batches = None

    def draw(self, ride):
        obj = generated(ride, HEART)
        if not self.lines or obj is None or not obj.visible_get(viewport=bpy.context.space_data):
            return
        if self.shader is None:
            self.shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        if self.batches is None:
            self.batches = [(batch_for_shader(self.shader, 'LINES', {'pos': lines}), color)
                            for lines, color in zip(self.lines, PATH_COLORS) if len(lines)]
        depth = gpu.state.depth_test_get()
        gpu.state.depth_test_set('LESS_EQUAL')
        try:
            self.shader.bind()
            self.shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
            self.shader.uniform_float('lineWidth', 1.5)
            with gpu.matrix.push_pop():
                gpu.matrix.multiply_matrix(obj.matrix_world)
                for batch, color in self.batches:
                    self.shader.uniform_float('color', (*((color >> shift & 255)/255 for shift in (16, 8, 0)), 1))
                    batch.draw(self.shader)
        finally:
            gpu.state.depth_test_set(depth)


def publish(scene, ride, result, *, update_track=True):
    heart, table = (generated(ride, role) for role in (HEART, TABLE))
    track = generated(ride, TRACK) if update_track else None
    for obj in (heart, table, track):
        if obj and obj.mode != 'OBJECT':
            raise ValueError(f'Exit {obj.mode.lower()} mode on {obj.name} to update the ride')
    geometry = blitz.prepare(result) if track else None
    # Keep mesh and curve coordinates local, including the train's sampled poses.
    ride.location = blender_axes(np.asarray(result['origin']))
    ticks = result['ticks']
    p = blender_axes(np.asarray([t[0] for t in ticks], np.float32).reshape(-1, 3))
    q = np.asarray([t[1] for t in ticks], np.float32).reshape(-1, 4)
    up, forward = rotate(q, (0, 1, 0)), rotate(q, (0, 0, -1))
    if heart:
        _detach(heart)
        native_curve(scene, heart, p, up)
    if table:
        _detach(table)
        mesh = table.data
        mesh.clear_geometry()
        mesh.from_pydata(p.tolist(), [(i-1, i) for i in range(1, len(p))], [])

        def attribute(name, kind, key, values):
            attr = mesh.attributes.get(name) or mesh.attributes.new(name, kind, 'POINT')
            attr.data.foreach_set(key, np.ascontiguousarray(values).ravel())

        for name, values in (('ride_time_s', np.arange(len(ticks))/100),
                             ('distance_m', [t[2] for t in ticks]), ('speed_mps', [t[3] for t in ticks])):
            attribute(name, 'FLOAT', 'value', np.asarray(values, np.float32))
        for name, values in (('up', up), ('forward', forward)):
            attribute(name, 'FLOAT_VECTOR', 'vector', values.astype(np.float32))
        placements = result.get('cars') if owned(ride, TRAIN) else None
        attribute('cars_solved', 'BOOLEAN', 'value', np.full(len(p), bool(placements), np.bool_))
        if placements:
            cp = blender_axes(np.asarray([[car[0] for car in row] for row in placements], np.float32))
            cq = np.asarray([[car[1] for car in row] for row in placements], np.float32)
            for name, values in (('position', cp), ('forward', rotate(cq, (0, 0, -1))), ('up', rotate(cq, (0, 1, 0)))):
                for i in range(cars.CAR_COUNT):
                    attribute(f'car_{i}_{name}', 'FLOAT_VECTOR', 'vector', values[:, i].astype(np.float32))
        mesh.update()
    if track:
        _detach(track)
        blitz.publish(track, geometry)


def seed_assets(collection, ride):
    """Create one removable set of previews and persist the object references."""
    def mesh_object(name):
        return link(collection, name, bpy.data.meshes.new(name))

    curve = bpy.data.curves.new(HEART, 'CURVE')
    curve.dimensions, curve.twist_mode, curve.use_path = '3D', 'MINIMUM', True
    heart = link(collection, HEART, curve)
    table, track, train = map(mesh_object, (TABLE, TRACK, TRAIN))
    # A hidden, unused Action is an ID dependency Blender does not reuse on
    # append. It can travel with copied data without instantiating objects.
    ride[_TOKEN] = bpy.data.actions.new('.KexEdit output ownership')
    for name, obj in zip((HEART, TABLE, TRACK, TRAIN), (heart, table, track, train)):
        obj.parent = ride
        ride[name] = obj
        obj[_OWNER] = ride
        if name != TRAIN:
            _claim(obj)
    for layer in bpy.context.scene.view_layers:
        layer.update()
        if table.name in layer.objects:
            table.hide_set(True, view_layer=layer)
    table.hide_render = True
    blitz.seed(track)
    cars.proxy_car(train.data)
    cars.mount(train, table)
    return heart, table, track, train
