"""Four placements for one replaceable, Y-forward / Z-up car mesh."""
from math import cos, sin, tau

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

CAR_COUNT = 4
CAR_COLOR = (1, .66, .24)


def overview_marker(train, region, view, ui_scale):
    # Use the evaluated output rather than sampling the pose table a second time.
    # The placement modifier outputs an empty mesh for an unsolved tick.
    if train.type != 'MESH' or not len(train.data.vertices):
        return None
    corners = [Vector(co) for co in train.bound_box]
    center = (corners[0] + corners[6]) * .5

    def project(co):
        return location_3d_to_region_2d(region, view, train.matrix_world @ co)

    point = project(center)
    if point is None or not (0 <= point.x < region.width and 0 <= point.y < region.height):
        return None
    footprint = [project(co) for co in corners]
    if any(p is None for p in footprint):
        return None
    radius = max((p - point).length for p in footprint) / ui_scale
    # Leave a band for zoom and changes in train orientation, rather than
    # switching the marker off as soon as a projected corner crosses a cutoff.
    opacity = min(1, (52 - radius) / 20)
    if opacity > 0:
        return point, opacity


class OverviewDrawing:
    def __init__(self):
        self.shader = self.disk = None

    def draw(self, train, context):
        if (not context.space_data.show_object_viewport_mesh
                or not train.visible_get(view_layer=context.view_layer, viewport=context.space_data)):
            return
        region = context.region
        ui_scale = context.preferences.system.ui_scale
        marker = overview_marker(train.evaluated_get(context.evaluated_depsgraph_get()),
                                 region, context.region_data, ui_scale)
        if marker is None:
            return
        point, opacity = marker
        if self.disk is None:
            self.shader = gpu.shader.from_builtin('UNIFORM_COLOR')
            rim = [(cos(i*tau/16), sin(i*tau/16)) for i in range(17)]
            self.disk = batch_for_shader(self.shader, 'TRI_FAN', {'pos': [(0, 0), *rim]})
        depth = gpu.state.depth_test_get()
        blend = gpu.state.blend_get()
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('ALPHA')
        try:
            with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
                gpu.matrix.load_projection_matrix(Matrix.Identity(4))
                gpu.matrix.load_identity()
                gpu.matrix.translate((2*point.x/region.width-1, 2*point.y/region.height-1, 0))
                gpu.matrix.scale((2/region.width, 2/region.height, 1))
                self.shader.bind()
                gpu.matrix.scale_uniform(8.5*ui_scale)
                self.shader.uniform_float('color', (.04, .03, .02, opacity))
                self.disk.draw(self.shader)
                gpu.matrix.scale_uniform(5.5/8.5)
                self.shader.uniform_float('color', (*CAR_COLOR, opacity))
                self.disk.draw(self.shader)
        finally:
            gpu.state.blend_set(blend)
            gpu.state.depth_test_set(depth)


def wire_box(mesh):
    vertices, faces = [], []
    corners = [Vector(((1 if i & 1 else -1)*.75,
                       (1 if i & 2 else -1)*1.1,
                       (1 if i & 4 else -1)*.675)) for i in range(8)]
    for i, a in enumerate(corners):
        for bit in (1, 2, 4):
            if i & bit:
                continue
            b = corners[i | bit]
            u = (b-a).normalized().orthogonal().normalized()
            v = (b-a).normalized().cross(u)
            start = len(vertices)
            for p in (a, b):
                for j in range(6):
                    angle = j*tau/6
                    vertices.append(p + .036*(u*cos(angle) + v*sin(angle)))
            for j in range(6):
                k = (j+1)%6
                faces.append((start+j, start+k, start+6+k, start+6+j))
    mesh.from_pydata(vertices, [], faces)
    material = bpy.data.materials.get('car box')
    if material is None:
        material = bpy.data.materials.new('car box')
        material.diffuse_color = (*CAR_COLOR, 1)
    mesh.update()
    mesh.materials.append(material)


def mount(train, table):
    group = bpy.data.node_groups.new('car placements', 'GeometryNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        group.interface.new_socket(name='Geometry', in_out=direction, socket_type='NodeSocketGeometry')
    wire = group.links.new

    def node(kind, x, y):
        result = group.nodes.new(kind)
        result.location = x*190, -y*170
        return result

    source = node('NodeGroupInput', 0, 0)
    sink = node('NodeGroupOutput', 8, 0)
    time = node('GeometryNodeInputSceneTime', 0, 1)
    info = node('GeometryNodeObjectInfo', 0, 2)
    info.inputs['Object'].default_value = table
    ticks = node('ShaderNodeMath', 1, 1)
    ticks.operation = 'MULTIPLY'
    ticks.inputs[1].default_value = 100
    wire(time.outputs['Seconds'], ticks.inputs[0])
    index = node('ShaderNodeMath', 1, 2)
    # Sample the nearest pose in time; truncation can select the previous
    # tick even at an exact tick boundary after float32 seconds conversion.
    index.operation = 'ROUND'
    wire(ticks.outputs[0], index.inputs[0])
    join = node('GeometryNodeJoinGeometry', 6, 0)
    for car in range(CAR_COUNT):
        fields = []
        for row, field in enumerate(('position', 'forward', 'up')):
            attr = node('GeometryNodeInputNamedAttribute', 2, 4*car+row)
            attr.data_type = 'FLOAT_VECTOR'
            attr.inputs['Name'].default_value = f'car_{car}_{field}'
            sample = node('GeometryNodeSampleIndex', 3, 4*car+row)
            sample.data_type, sample.clamp = 'FLOAT_VECTOR', False
            wire(info.outputs['Geometry'], sample.inputs['Geometry'])
            wire(attr.outputs['Attribute'], sample.inputs['Value'])
            wire(index.outputs[0], sample.inputs['Index'])
            fields.append(sample.outputs[0])
        axes = node('FunctionNodeAxesToRotation', 4, 4*car+1)
        axes.primary_axis, axes.secondary_axis = 'Y', 'Z'
        wire(fields[1], axes.inputs['Primary Axis'])
        wire(fields[2], axes.inputs['Secondary Axis'])
        move = node('GeometryNodeTransform', 5, 4*car)
        wire(source.outputs[0], move.inputs['Geometry'])
        wire(fields[0], move.inputs['Translation'])
        wire(axes.outputs['Rotation'], move.inputs['Rotation'])
        wire(move.outputs[0], join.inputs[0])

    valid = node('GeometryNodeInputNamedAttribute', 2, 16)
    valid.data_type = 'BOOLEAN'
    valid.inputs['Name'].default_value = 'cars_solved'
    sample = node('GeometryNodeSampleIndex', 3, 16)
    sample.data_type, sample.clamp = 'BOOLEAN', False
    wire(info.outputs['Geometry'], sample.inputs['Geometry'])
    wire(valid.outputs['Attribute'], sample.inputs['Value'])
    wire(index.outputs[0], sample.inputs['Index'])
    show = node('GeometryNodeSwitch', 7, 0)
    show.input_type = 'GEOMETRY'
    wire(sample.outputs[0], show.inputs['Switch'])
    wire(join.outputs[0], show.inputs['True'])
    wire(show.outputs[0], sink.inputs[0])
    train.modifiers.new('car placements', 'NODES').node_group = group
