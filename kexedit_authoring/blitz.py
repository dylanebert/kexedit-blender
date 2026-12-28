"""Bake the viewer's live Blitz assembly into one existing Blender mesh."""
import json
from pathlib import Path
import subprocess

import bpy
import numpy as np

HELPER = Path(__file__).resolve().with_name('kexedit-blitz')
OWNERS = ('rail', 'spine', 'tie')


def seed(track):
    """Give a new empty Track its paint slots. Updates never touch the slots."""
    for owner, color in zip(OWNERS, ((.85, .21, .05), (.035, .35, .48), (.52, .64, .64))):
        name = owner
        material = bpy.data.materials.get(name)
        if material is None:
            material = bpy.data.materials.new(name)
            material.diffuse_color = (*color, 1)
        track.data.materials.append(material)


def transforms(frames):
    # Quaternion rotation followed by the proper Blender basis (x, -z, y).
    x, y, z, w = np.array([f['rotation'] for f in frames]).T
    matrix = np.stack((1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w),
                       2*(y*w-x*z), -2*(y*z+x*w), 2*(x*x+y*y)-1,
                       2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)), axis=-1)
    origin = np.array([f['position'] for f in frames])[:, (0, 2, 1)]
    origin[:, 1] *= -1
    return matrix.reshape(-1, 3, 3).transpose(0, 2, 1), origin[:, None, :]


def bake(assembly):
    vertices, normals, triangles, slots = [], [], [], []
    base = 0

    def append(owner, v, n, t):
        nonlocal base
        vertices.append(v.reshape(-1, 3))
        normals.append(n.reshape(-1, 3))
        triangles.append(t.reshape(-1, 3) + base)
        slots.append(np.full(t.size // 3, OWNERS.index(owner), dtype=np.int32))
        base += v.size // 3

    matrix, origin = transforms(assembly['frames'])
    for wall in assembly['walls']:
        profile = wall['profile']
        edges = [e for contour in profile['contours'] for e in contour]
        section = np.array([(*profile['points'][e[k]], 0) for e in edges for k in ('from', 'to')])
        normal = np.array([(*n, 0) for e in edges for n in e['normals']])
        stride = len(section)
        a = np.arange(0, (len(matrix)-1)*stride, 2, dtype=np.int32)
        b = a + stride
        faces = np.stack((b, b+1, a+1, b, a+1, a), axis=-1)
        append(wall['owner'], section @ matrix + origin, normal @ matrix, faces)

    for index, part in enumerate(assembly['meshes']):
        placements = [p for p in assembly['parts'] if p['mesh'] == index]
        matrix, origin = transforms([p['frame'] for p in placements])
        xyz = np.array(part['positions']).reshape(-1, 3)
        normal = np.array(part['normals']).reshape(-1, 3)
        faces = np.array(part['indices'], dtype=np.int32)
        append(placements[0]['owner'], xyz @ matrix + origin, normal @ matrix,
               faces + len(xyz)*np.arange(len(placements), dtype=np.int32)[:, None])

    return tuple(np.concatenate(chunks, dtype=dtype) for chunks, dtype in
                 zip((vertices, normals, triangles, slots), (np.float32, np.float32, np.int32, np.int32)))


def prepare(result):
    """Resolve and bake before touching artist geometry."""
    if len(result['ticks']) < 2:
        return None
    payload = {k: result[k] for k in ('ticks', 'end', 'constants') if k in result}
    try:
        run = subprocess.run([HELPER], input=json.dumps(payload).encode(), capture_output=True)
        if run.returncode:
            raise ValueError(run.stderr.decode().strip())
        return bake(json.loads(run.stdout))
    except (OSError, ValueError) as error:
        raise ValueError(f'Cannot build track: {error}') from error


def publish(track, geometry):
    mesh = track.data
    mesh.clear_geometry()
    if geometry is None:
        mesh.update()
        return
    vertices, normals, faces, slots = geometry
    mesh.vertices.add(len(vertices))
    mesh.attributes['position'].data.foreach_set('vector', vertices.ravel())
    mesh.loops.add(faces.size)
    mesh.attributes['.corner_vert'].data.foreach_set('value', faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set('loop_start', np.arange(0, faces.size, 3, dtype=np.int32))
    mesh.attributes.new('material_index', 'INT', 'FACE').data.foreach_set('value', slots)
    # Blender 5.3 accepts float point normals directly, without a per-loop split-normal bake.
    mesh.attributes.new('custom_normal', 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', normals.ravel())
    mesh.update(calc_edges=True)
