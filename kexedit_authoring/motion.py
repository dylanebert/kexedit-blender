"""Author motion in Blender F-Curves and solve sampled v6 documents."""
from copy import deepcopy
from functools import lru_cache
import json
import math
import sys
from pathlib import Path

import bpy

from ._executables import run_helper

CHANNELS = {'pitch': ('Normal', 'normalG', (0.38, 0.79, 0.52)),
            'yaw': ('Lateral', 'lateralG', (1, 0.47, 0.39)),
            'roll': ('Roll', 'rollRadPerSecond', (0.39, 0.74, 1))}
QUANTITIES = {quantity: (label, color) for label, quantity, color in CHANNELS.values()}
QUANTITIES.update(pitchRadPerSecond=('Pitch rate', CHANNELS['pitch'][2]),
                  yawRadPerSecond=('Yaw rate', CHANNELS['yaw'][2]),
                  speedMps=('Velocity target', (0.95, 0.72, 0.25)), free=('Free', None))
CHOICES = {'pitch': ('normalG', 'pitchRadPerSecond'),
           'yaw': ('lateralG', 'yawRadPerSecond'), 'speed': ('free', 'speedMps')}
_AUTHOR = '_kexedit_motion'
_IMPORT = '_kexedit_import'


def encode(document):
    return json.dumps(document, separators=(',', ':'), allow_nan=False)


def path(label):
    return f'["{label}"]'


def new_ride():
    """A level coast with one shaping key in each lane."""
    length = 400
    return dict(name='KexEdit Ride', length=length,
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
        else:
            specs = {}
        sections = partition(document)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError(f'Cannot load {file}: {error}') from error
    return dict(name=file.stem, source=document, specs=specs, warning=warning,
                sections=sections,
                **{key: document[key] for key in ('initial', 'constants', 'length')})


def partition(document, cuts=()):
    lanes = document['lanes']
    # Only quantity changes and explicit cuts divide the view, not every control key.
    changes = {tick: {} for tick in (0, document['length'], *cuts)}
    for lane, regions in lanes.items():
        previous = None
        for region in regions:
            q = region['quantity']
            if q != previous:
                changes.setdefault(region['start'], {})[lane] = q
                previous = q
    bounds = sorted(changes)
    sections, active = [], {}
    for a, b in zip(bounds, bounds[1:]):
        active.update(changes[a])
        if active.keys() != lanes.keys():
            raise ValueError('Every lane must start at tick zero')
        sections.append((a, b, active.copy()))
    return sections


def clipped(regions, start, end):
    for region in regions:
        a, b = max(start, region['start']), min(end, region['end'])
        if a < b:
            part = dict(region, start=a, end=b)
            for field in ('values', 'accelerationLimit'):
                if isinstance(region.get(field), list):
                    part[field] = region[field][a-region['start']:b-region['start']]
            yield part


def sampled_specs(regions):
    # Adjacent spans share one editable endpoint. Preserve the exact samples
    # between controls with the same reference-delta edit used for Taiga.
    points = {}
    for region in regions:
        points.setdefault(region['start'], region['values'][0])
        points[region['end']] = region['values'][-1]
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
    obj = bpy.data.objects.new('editable motion', bpy.data.curves.new('editable motion', 'CURVE'))
    collection.objects.link(obj)
    obj.data.dimensions, obj.data.twist_mode, obj.data.use_path = '3D', 'MINIMUM', True
    obj.lock_location = obj.lock_rotation = obj.lock_scale = (True,) * 3
    for name in ('initial', 'constants', 'length'):
        obj[name] = ride[name]
    obj[_AUTHOR] = True
    obj['_kexedit_frame_scale'] = scale
    anim = obj.animation_data_create()
    anim.action = bpy.data.actions.new(ride['name'])
    sections = ride.get('sections') or [(0, ride['length'], default_quantities())]
    for a, b, quantities in sections:
        for lane, quantity in quantities.items():
            if quantity == 'free':
                continue
            if not source:
                specs = ride['specs'][lane]
            else:
                specs = sampled_specs(clipped(source['lanes'][lane], a, b))
                if lane in ride['specs'] and TAIGA_START <= a and b <= TAIGA_END:
                    specs = {x: key for x, key in specs.items() if x in (a, b)}
                    specs.update({x: key for x, key in ride['specs'][lane].items() if a <= x <= b})
                    specs = dict(sorted(specs.items()))
            add_curve(obj, a, quantity, specs, frame_range(obj, a, b) if source else 'Motion')
    if source:
        remember(obj, source, sections)
    return obj


def default_quantities():
    return {lane: q for lane, (_, q, _) in CHANNELS.items()}


def channel(start, quantity, obj=None):
    suffix = f' · {start / 100:g} s' if start else ''
    label = QUANTITIES[quantity][0] + suffix
    # Existing .blend files bind their F-Curves to the original property names.
    if obj is not None and label not in obj:
        old = {'pitchRadPerSecond': 'Pitch Rate', 'yawRadPerSecond': 'Yaw Rate',
               'speedMps': 'Speed (m/s)'}.get(quantity)
        if old and old + suffix in obj:
            return old + suffix
    return label


def frame_range(obj, start, end):
    scale = obj['_kexedit_frame_scale']
    return f'Frames {round(start * scale, 2):g}–{round(end * scale, 2):g}'


def add_curve(obj, start, quantity, specs, group_name):
    scale = obj['_kexedit_frame_scale']
    label = channel(start, quantity)
    obj[label] = float(next(iter(specs.values()))[0])
    fc = obj.animation_data.action.fcurve_ensure_for_datablock(obj, path(label), group_name=group_name)
    fc.group.show_expanded_graph = True
    fc.color_mode, fc.color = 'CUSTOM', QUANTITIES[quantity][1]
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


def remember(obj, source, sections):
    fcs = curves(obj)
    references = {}
    for a, b, quantities in sections:
        for q in quantities.values():
            if q != 'free':
                label = channel(a, q, obj)
                references[label] = evaluate(fcs.find(path(label)), a, b, obj['_kexedit_frame_scale'])
    obj[_IMPORT] = encode(dict(source=source, references=references, sections=sections))
    obj.update_tag()


def channelbag(obj):
    anim = obj.animation_data
    if anim and anim.action and anim.action_slot and anim.action.layers:
        strips = anim.action.layers[0].strips
        if strips:
            bag = strips[0].channelbag(anim.action_slot)
            if bag:
                return bag
    raise ValueError('The ride needs its original action slot')


def curves(obj):
    return channelbag(obj).fcurves


def is_author(obj):
    return obj is not None and obj.type == 'CURVE' and bool(obj.get(_AUTHOR))


def author_curves(obj):
    fcs = curves(obj)
    lanes = {}
    data = decode_import(obj[_IMPORT]) if _IMPORT in obj else {}
    labels = ({name: name for name in data['references']} if 'sections' in data else
              {lane: label for lane, (label, _, _) in CHANNELS.items()})
    for lane, label in labels.items():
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
            tuple((fc.data_path, fc.extrapolation,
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
        sections = data.get('sections')
        if not sections:  # Imports saved before section groups used lane names as reference keys.
            sections = [(*data.get('interval', (TAIGA_START, TAIGA_END)), default_quantities())]
        for first, last, quantities in sections:
            for lane, quantity in quantities.items():
                if quantity == 'free':
                    continue
                label = channel(first, quantity, obj) if 'sections' in data else lane
                current = evaluate(fcs[label], first, last, scale)
                reference = data['references'][label]
                if current == reference:
                    continue
                for region in lanes[lane]:
                    if region['quantity'] != quantity:
                        continue
                    start = region['start']
                    for t in range(max(first, start), min(last, region['end'])):
                        change = current[t-first] - reference[t-first]
                        if change:
                            region['values'][t-start] += change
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
            lanes[lane] = [dict(start=0, end=length, quantity=CHANNELS[lane][1],
                                values=evaluate(fc, 0, length, scale))]
        document = dict(kex=1, version=6, length=length, lanes=lanes)
    document.update(initial=obj['initial'].to_dict(), constants=obj['constants'].to_dict())
    return document


def section_at(obj, frame):
    tick = round(frame / obj['_kexedit_frame_scale'])
    data = decode_import(obj[_IMPORT]) if _IMPORT in obj else {}
    if data and 'sections' not in data:
        raise ValueError('Reimport the original ride to edit sections in this older file')
    sections = data.get('sections') or partition(sample(obj))
    current = next((s for s in sections if s[0] <= tick < s[1]), None)
    if not current:
        raise ValueError('Place the playhead inside the ride')
    return tick, current, {start for start, _, _ in sections}


def edit_section(obj, frame, operation, speed=14.0):
    tick, (a, b, quantities), cuts = section_at(obj, frame)
    document = sample(obj)
    bag = channelbag(obj)
    if obj.animation_data.action.users > 1 + int(obj.animation_data.action.use_fake_user):
        raise ValueError('Make the ride Action single-user before changing sections')
    group = bag.fcurves.find(path(channel(a, quantities['roll']))).group
    automatic = group and group.name in {'Motion', f'Section {a / 100:g} s', frame_range(obj, a, b)}
    if operation == 'SPLIT':
        if tick == a:
            raise ValueError('The playhead is already at a section boundary')
        active = [q for q in quantities.values() if q != 'free']
        for q in active:
            fc = bag.fcurves.find(path(channel(a, q, obj)))
            if fc.sampled_points or fc.modifiers:
                raise ValueError('Bake modifiers to keyframes before splitting this section')
            if channel(tick, q) in obj:
                raise ValueError(f'{channel(tick, q)} already exists')
        if automatic:
            group.name = frame_range(obj, a, tick)
        group = bag.groups.new(frame_range(obj, tick, b))
        group.show_expanded_graph = True
        x = tick * obj['_kexedit_frame_scale']
        for q in active:
            left = bag.fcurves.find(path(channel(a, q, obj)))
            value = left.evaluate(x)
            label = channel(tick, q)
            obj[label] = value
            # Trim against Blender's stored frame (float32), not the requested double.
            key = next((k for k in left.keyframe_points
                        if math.isclose(k.co.x, x, rel_tol=1e-7, abs_tol=1e-7)), None)
            if key is None:
                key = left.keyframe_points.insert(x, value)
            boundary = key.co.x
            right = bag.fcurves.new_from_fcurve(left, data_path=path(label))
            right.group = group
            for fc, sign in ((left, 1), (right, -1)):
                keys = fc.keyframe_points
                for i in reversed(range(len(keys))):
                    if sign * (keys[i].co.x - boundary) > 0:
                        keys.remove(keys[i], fast=True)
                fc.update()
        cuts.add(tick)
    else:
        q = operation
        lane = next(lane for lane, choices in CHOICES.items() if q in choices)
        if quantities[lane] == q:
            return
        if q != 'free' and channel(a, q) in obj:
            raise ValueError(f'{channel(a, q)} already exists')
        if automatic:
            group.name = frame_range(obj, a, b)
        regions = document['lanes'][lane]
        region = dict(start=a, end=b, quantity=q)
        if quantities[lane] != 'free':
            old = channel(a, quantities[lane], obj)
            bag.fcurves.remove(bag.fcurves.find(path(old)))
            del obj[old]
        if q != 'free':
            value = {'normalG': 1.0, 'speedMps': speed}.get(q, 0.0)
            region['values'] = [value] * (b-a)
            if q == 'speedMps':
                region['accelerationLimit'] = sys.float_info.max
            add_curve(obj, a, q, bezier_specs([(a, value), (b, value)]),
                      group.name if group else frame_range(obj, a, b))
        document['lanes'][lane] = [*clipped(regions, 0, a), region,
                                   *clipped(regions, b, document['length'])]
    obj['length'] = document['length']
    remember(obj, document, partition(document, cuts))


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
