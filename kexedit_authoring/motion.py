"""Author motion in Blender F-Curves and solve sampled v6 documents."""
from copy import deepcopy
from functools import lru_cache
import json
import math
from pathlib import Path

import bpy

from ._executables import run_helper

CHANNELS = {'pitch': ('Normal', 'normalG', (0.38, 0.79, 0.52)),
            'yaw': ('Lateral', 'lateralG', (1, 0.47, 0.39)),
            'roll': ('Roll', 'rollRadPerSecond', (0.39, 0.74, 1))}
_AUTHOR = '_kexedit_motion'
_IMPORT = '_kexedit_import'


def encode(document):
    return json.dumps(document, separators=(',', ':'), allow_nan=False)


def path(label):
    return f'["{label}"]'


def new_ride():
    """A level coast with one shaping key in each lane."""
    length = 400
    return dict(name='New Ride', length=length,
                initial=dict(position=[0, 0, 0], rotation=[0, 0, 0, 1], speed=14),
                constants=dict(g=9.81, heartToCom=0, mass=500, friction=0, drag=0),
                specs={lane: bezier_specs([(tick, 1 if lane == 'pitch' else 0)
                                           for tick in (0, length // 2, length)])
                       for lane in CHANNELS})


# The accepted Taiga controls cover these step indices (samples at tick + 0.5).
TAIGA_START, TAIGA_END = 182, 5938


def load_ride(filepath):
    """Build curves from modern samples. Keep the original values until edited."""
    file = Path(filepath)
    try:
        payload = file.read_bytes()
        warning = ''
        if not payload.lstrip().startswith(b'{'):
            result = run_helper('kexedit-solve', payload, '--import')
            warning = result.stderr.decode(errors='replace').strip()
            if result.returncode:
                raise ValueError(warning or 'Ride import failed')
            payload = result.stdout
        document = json.loads(payload)
        if document['version'] != 6 or document.get('kex', 1) != 1:
            raise ValueError('expected a sampled v6 ride')
        controls_file = file.with_name('controls.json')
        if document['length'] == 9646 and controls_file.is_file():
            controls = json.loads(controls_file.read_bytes())
            if controls.keys() != CHANNELS.keys():
                raise ValueError('expected sparse Taiga Normal, Lateral and Roll controls')
            specs = {lane: taiga_specs(document['lanes'][lane], controls[lane], quantity)
                     for lane, (_, quantity, _) in CHANNELS.items()}
            interval = (TAIGA_START, TAIGA_END)
        else:
            specs = {lane: sampled_specs(document['lanes'][lane], quantity)
                     for lane, (_, quantity, _) in CHANNELS.items()}
            interval = (0, document['length'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError(f'Cannot load {file}: {error}') from error
    return dict(name=file.stem, source=document, specs=specs, warning=warning, interval=interval,
                **{key: document[key] for key in ('initial', 'constants', 'length')})


def sampled_specs(regions, quantity):
    # Adjacent spans share one editable endpoint. Preserve the exact samples
    # between controls with the same reference-delta edit used for Taiga.
    points = {}
    for region in regions:
        if region['quantity'] == quantity:
            points.setdefault(region['start'], region['values'][0])
            points[region['end']] = region['values'][-1]
    if not points:
        raise ValueError(f'No {quantity} samples to edit')
    return bezier_specs(list(points.items()))


def taiga_specs(regions, keys, quantity):
    if (len(keys) < 3 or keys[0][0] != 0 or keys[-1][0] != TAIGA_END
            or not all(math.isfinite(x) and math.isfinite(y) and math.isfinite(s) and s > 0
                       for x, y, s in keys)
            or not all(a[0] < b[0] for a, b in zip(keys, keys[1:]))
            or not TAIGA_START < keys[1][0] or keys[0][1] != keys[1][1]):
        raise ValueError(f'invalid Taiga {quantity} control keys')
    active = TAIGA_START
    i = 0
    for region in regions:
        start, end = region['start'], region['end']
        if end <= TAIGA_START or start >= TAIGA_END:
            continue
        if (max(start, TAIGA_START) != active or end > TAIGA_END
                or region['quantity'] != quantity or len(region['values']) != end - start):
            raise ValueError(f'invalid Taiga {quantity} edit interval')
        for tick in range(active, end):
            clock = tick + 0.5
            while clock >= keys[i+1][0]:
                i += 1
            x, y, skew = keys[i]
            xx, yy, _ = keys[i+1]
            q = (clock - x) / (xx - x)
            p = 2 * max(skew, 1 / skew)
            t = q if skew >= 1 else 1 - q
            w = t**p * (1 + p * (1 - t))
            expected = y + (yy - y) * (w if skew >= 1 else 1 - w)
            if not math.isclose(expected, region['values'][tick-start], rel_tol=0, abs_tol=1e-12):
                raise ValueError(f'Taiga {quantity} controls do not match tick {tick}')
        active = end
    if active != TAIGA_END:
        raise ValueError(f'incomplete Taiga {quantity} edit interval')
    # The first key is a hold from tick 0. Show only its editable part.
    points = [(TAIGA_START, keys[0][1]), *((x, y) for x, y, _ in keys[1:])]
    return bezier_specs(points)


def bezier_specs(points):
    specs = {x: [y, 'LINEAR', None, None] for x, y in points}
    for (x, y), (xx, yy) in zip(points, points[1:]):
        width = (xx - x) / 3
        specs[x][1:3] = ['BEZIER', (x + width, y)]
        specs[xx][3] = (xx - width, yy)
    return specs


def seed(collection, ride, *, fps=100):
    scale = fps / 100
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('Ride graph requires a positive finite frame rate')
    source = ride.get('source')
    obj = bpy.data.objects.new(ride['name'],
                               bpy.data.curves.new('Solved heartline', 'CURVE'))
    collection.objects.link(obj)
    obj.data.dimensions, obj.data.twist_mode, obj.data.use_path = '3D', 'MINIMUM', True
    obj.lock_location = obj.lock_rotation = obj.lock_scale = (True,) * 3
    for name in ('initial', 'constants', 'length'):
        obj[name] = ride[name]
    obj[_AUTHOR] = True
    obj['_kexedit_frame_scale'] = scale
    anim = obj.animation_data_create()
    anim.action = bpy.data.actions.new('Ride motion')
    references = {}
    for lane, (label, _, color) in CHANNELS.items():
        specs = ride['specs'][lane]
        obj[label] = float(next(iter(specs.values()))[0])
        group = 'Rate (rad/s)' if lane == 'roll' else 'Force (g)'
        fc = anim.action.fcurve_ensure_for_datablock(obj, path(label), group_name=group)
        fc.color_mode, fc.color = 'CUSTOM', color
        fc.keyframe_points.add(len(specs))
        items = list(specs.items())
        for i, (key, (x, (y, mode, right, left))) in enumerate(zip(fc.keyframe_points, items)):
            key.co = x * scale, y
            key.interpolation, key.easing = mode, 'EASE_IN_OUT'
            key.handle_left_type = key.handle_right_type = 'FREE'
            # Put unused linear handles clear of the key hit target.
            lx, ly = left or (x - ((x-items[i-1][0])/3 if i else 15), y)
            rx, ry = right or (x + ((items[i+1][0]-x)/3 if i+1 < len(items) else 15), y)
            key.handle_left, key.handle_right = (lx * scale, ly), (rx * scale, ry)
            key.select_control_point = key.select_left_handle = key.select_right_handle = False
        fc.update()
        fc.select = True
        if source is not None:
            references[lane] = evaluate(fc, *ride['interval'], scale)
    if source is not None:
        # Persist the reference with the object, without float conversion through ID properties.
        obj[_IMPORT] = encode(dict(source=source, references=references, interval=ride['interval']))
    return obj


def curves(obj):
    anim = obj.animation_data
    if anim and anim.action and anim.action_slot and anim.action.layers:
        strips = anim.action.layers[0].strips
        if strips:
            bag = strips[0].channelbag(anim.action_slot)
            if bag:
                return bag.fcurves
    raise ValueError('The ride needs its original action slot')


def is_author(obj):
    return obj is not None and obj.type == 'CURVE' and bool(obj.get(_AUTHOR))


def author_curves(obj):
    fcs = curves(obj)
    lanes = {}
    for lane, (label, _, _) in CHANNELS.items():
        fc = fcs.find(path(label))
        if fc is None or fc.is_empty or not fc.is_valid:
            raise ValueError(f'{label} needs an evaluable F-Curve')
        lanes[lane] = fc
    return lanes


def modifier_signature(modifier):
    values = []
    for prop in modifier.bl_rna.properties:
        if prop.type == 'COLLECTION':
            values.append(tuple(modifier_signature(item) for item in getattr(modifier, prop.identifier)))
        elif prop.type != 'POINTER' and prop.identifier not in {'active', 'show_expanded', 'is_valid'}:
            value = getattr(modifier, prop.identifier)
            values.append(tuple(value) if getattr(prop, 'is_array', False) else value)
    return tuple(values)


def signature(obj):
    """Fingerprint authoring settings without evaluating the graph or reading import samples."""
    fcs = author_curves(obj)
    return (obj['length'], obj['_kexedit_frame_scale'],
            encode(obj['initial'].to_dict()), encode(obj['constants'].to_dict()),
            tuple((fc.extrapolation,
                   tuple((tuple(k.co), tuple(k.handle_left), tuple(k.handle_right),
                          k.interpolation, k.easing, k.amplitude, k.back, k.period)
                         for k in fc.keyframe_points),
                   tuple(tuple(k.co) for k in fc.sampled_points),
                   tuple(modifier_signature(m) for m in fc.modifiers))
                  for fc in fcs.values()))


def evaluate(fc, start, end, scale):
    return [fc.evaluate((tick + 0.5) * scale) for tick in range(start, end)]


@lru_cache(maxsize=2)
def decode_import(text):
    # Persisted JSON is the cache key, so undo and reopen can't use a stale reference.
    return json.loads(text)


def copy_document(source):
    document = deepcopy({key: value for key, value in source.items() if key != 'lanes'})
    document['lanes'] = {
        lane: [{key: value.copy() if key in {'values', 'accelerationLimit'} and isinstance(value, list)
                else deepcopy(value) for key, value in region.items()}
               for region in regions]
        for lane, regions in source['lanes'].items()
    }
    return document


def sample(obj):
    """Raw F-Curve evaluation, not the scene animation value at the playhead."""
    length = obj['length']
    scale = obj['_kexedit_frame_scale']
    fcs = author_curves(obj)
    imported = obj.get(_IMPORT)
    if imported is not None:
        data = decode_import(imported)
        document = copy_document(data['source'])
        lanes = document['lanes']
    else:
        # A key may extend the ride; a flat or extrapolated tail is still authored.
        for fc in fcs.values():
            points = fc.keyframe_points or fc.sampled_points
            if points:
                ticks = points[-1].co.x / scale
                # Blender stores coordinates as float32, including the seeded end key.
                rounded = round(ticks)
                if math.isclose(ticks, rounded, rel_tol=1e-7, abs_tol=1e-7):
                    ticks = rounded
                length = max(length, math.ceil(ticks))
        lanes = {'speed': [dict(start=0, end=length, quantity='free')]}
    for lane, fc in fcs.items():
        _, quantity, _ = CHANNELS[lane]
        if imported is not None:
            first, last = data.get('interval', (TAIGA_START, TAIGA_END))
            current = evaluate(fc, first, last, scale)
            reference = data['references'][lane]
            if current != reference:
                delta = [a - b for a, b in zip(current, reference)]
                for region in lanes[lane]:
                    if region['quantity'] != quantity:
                        continue
                    start, end = region['start'], region['end']
                    for tick in range(max(start, first), min(end, last)):
                        change = delta[tick - first]
                        if change:
                            region['values'][tick - start] += change
        else:
            lanes[lane] = [dict(start=0, end=length, quantity=quantity,
                                values=evaluate(fc, 0, length, scale))]
    initial, constants = obj['initial'].to_dict(), obj['constants'].to_dict()
    if imported is not None:
        document.update(initial=initial, constants=constants)
        return document
    return dict(kex=1, version=6, length=length, initial=initial,
                constants=constants, lanes=lanes)


def solve(document, *, preview=False):
    """Solve in the packaged native transport; preview skips tick and car rows."""
    args = ('--preview',) if preview else ()
    try:
        result = run_helper('kexedit-solve', encode(document).encode(), *args)
    except OSError as error:
        raise ValueError(f'Cannot start the bundled ride solver: {error}') from error
    if result.returncode:
        reason = result.stderr.decode(errors='replace').strip()
        raise ValueError(reason or f'Ride solver exited with status {result.returncode}')
    solved = json.loads(result.stdout)
    solved['constants'] = document['constants']
    return solved
