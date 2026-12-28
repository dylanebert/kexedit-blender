"""Four placements for one replaceable, Y-forward / Z-up car mesh."""
from math import cos, sin, tau

import bpy
from mathutils import Vector

CAR_COUNT = 4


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
        material.diffuse_color = (1, .66, .24, 1)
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
