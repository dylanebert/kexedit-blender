"""Run in a disposable installed profile with Blender --enable-event-simulate."""
import os
import sys
import traceback

import bpy

motion = sys.modules['bl_ext.user_default.kexedit_authoring.motion']
context = bpy.context
context.preferences.view.show_splash = False
wm = context.window_manager
window = wm.windows[0]
area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
coords = dict(x=area.x + area.width // 2, y=area.y + area.height // 2)


def press(key, **options):
    for value in ('PRESS', 'RELEASE'):
        window.event_simulate(type=key, value=value, **coords, **options)


def state():
    obj = context.active_object
    return motion.sample(obj), [g.name for g in motion.channelbag(obj).groups]


def walk():
    # Invoke through Blender's event loop so Blender, not the check, owns undo.
    bindings = wm.keyconfigs.addon.keymaps
    view = bindings.new(name='3D View', space_type='VIEW_3D')
    view.keymap_items.new('curve.kexedit_ride_add', 'F7', 'PRESS')
    window.event_simulate(type='MOUSEMOVE', value='NOTHING', **coords)
    yield 0.3
    press('F7')
    yield 0.8
    assert motion.is_author(context.active_object)
    area.type = 'GRAPH_EDITOR'
    context.scene.frame_set(48)
    yield 0.5
    # The header menu invokes; wm.call_menu can execute directly, bypassing dialogs.
    header = next(r for r in area.regions if r.type == 'HEADER')
    for key, pitch, yaw, speed in [
            ('ESC', 'normalG', 'lateralG', 'free'), ('S', 'normalG', 'lateralG', 'free'),
            ('P', 'pitchRadPerSecond', 'lateralG', 'free'),
            ('Y', 'pitchRadPerSecond', 'yawRadPerSecond', 'free'),
            ('V', 'pitchRadPerSecond', 'yawRadPerSecond', 'speedMps'),
            ('N', 'normalG', 'yawRadPerSecond', 'speedMps'),
            ('L', 'normalG', 'lateralG', 'speedMps'), ('F', 'normalG', 'lateralG', 'free')]:
        before = state()
        coords.update(x=header.x + 298, y=header.y + header.height // 2)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **coords)
        yield 0.2
        press('LEFTMOUSE')
        yield 0.3
        press(key)
        yield 0.6
        after = state()
        if key == 'ESC':
            assert before == after
            continue
        assert before != after, f'Ride menu shortcut {key} had no immediate effect'
        assert after[1] == ['Frames 0–48', 'Frames 48–96'], after[1]
        lanes = after[0]['lanes']
        assert lanes['pitch'][-1]['quantity'] == pitch, key
        assert lanes['yaw'][-1]['quantity'] == yaw, key
        assert lanes['speed'][-1]['quantity'] == speed, key
        coords.update(x=area.x + area.width // 2, y=area.y + area.height // 2)
        window.event_simulate(type='MOUSEMOVE', value='NOTHING', **coords)
        yield 0.2
        press('Z', ctrl=True)
        yield 0.5
        assert state() == before, f'{key} undo'
        press('Z', ctrl=True, shift=True)
        yield 0.5
        assert state() == after, f'{key} redo'


steps = walk()


def advance():
    try:
        return next(steps)
    except StopIteration:
        print('Ride menu passed')
    except Exception:
        traceback.print_exc()
        os._exit(1)  # Blender catches timer exceptions even with --python-exit-code.
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1)
