"""Refresh derived ride displays without taking over Blender's editors."""
from dataclasses import dataclass

import bpy
from bpy.app.handlers import persistent

from . import assets, motion, train


@dataclass
class Display:
    scene: object
    author: object
    attempted: object = None
    verdict: str = ''
    stale: str = ''
    not_updated: str = ''
    invalid_input: str = ''
    deferred: str = ''
    deferred_output: object = None
    confirmed_drawing: object = None
    preview_key: object = None
    preview_verdict: str = ''
    preview: dict | None = None
    drawing: object = None

    def clear_preview(self):
        self.preview_key = self.preview = self.drawing = None
        self.preview_verdict = ''


_displays = {}
_pending = set()
_draw_handle = None
_publishing = False
_OWNER = '_kexedit_motion'


def _owns_ride(scene, author):
    return motion.is_author(author) and not author.library and any(
        collection.get(_OWNER) == author and collection in scene.collection.children_recursive
        for collection in author.users_collection)


def _key(scene, author):
    return scene.session_uid, author.session_uid


def _schedule():
    if _pending and not bpy.app.timers.is_registered(_refresh):
        bpy.app.timers.register(_refresh)


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'GRAPH_EDITOR'}:
                area.tag_redraw()


def _verdict(result):
    if result['end'] == 'complete':
        return ''
    return f"{result['end']} at tick {result['tick']}: {result['reason']}"


def _drawing(result):
    if not bpy.app.background:
        drawing = assets.HeartlineDrawing()
        drawing.update(result)
        return drawing
    return None


def _publish(display, result):
    global _publishing
    _publishing = True
    try:
        scene = display.scene
        view_layer = bpy.context.view_layer if bpy.context.scene == scene else scene.view_layers[0]
        with bpy.context.temp_override(scene=scene, view_layer=view_layer):
            assets.publish(scene, display.author, result, update_track=True)
    finally:
        _publishing = False
    _output_status(display)
    display.verdict = _verdict(result)
    display.confirmed_drawing = _drawing(result)


def _output_status(display):
    legacy, unverified = assets.output_status(display.author)
    def label(roles):
        names = ', '.join('track mesh' if role == assets.TRACK else role for role in roles)
        return f'Motion editable · No updates to: {names}' if names else ''

    display.stale = label(legacy)
    display.not_updated = label(unverified)


def create(context, name, document):
    scene = context.scene
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    try:
        fps = scene.render.fps / scene.render.fps_base
        author = motion.seed(collection, document, fps=fps)
        author.name = 'motion controls'
        collection[_OWNER] = author
        display = Display(scene, author)
        result = motion.solve(motion.sample(author), preview=False)
        assets.seed_assets(collection, author)
        _publish(display, result)
        display.attempted = motion.signature(author)
    except Exception:
        for obj in list(collection.all_objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and not data.users:
                bpy.data.batch_remove(ids=[data])
        bpy.data.collections.remove(collection)
        raise

    _displays[_key(scene, author)] = display
    context.view_layer.update()
    for obj in context.selected_objects:
        obj.select_set(False)
    author.select_set(True)
    context.view_layer.objects.active = author
    return display.verdict


def _editing(scene):
    # Modal native editors own confirmation and cancellation; a pause during a
    # drag is not confirmation. Include Graph operators with their own sliders.
    return any(op.bl_idname.startswith(('TRANSFORM_OT_', 'GRAPH_OT_'))
               for window in bpy.context.window_manager.windows if window.scene == scene
               for op in window.modal_operators)


def _busy_output(author):
    outputs = [assets.generated(author, role) for role in (assets.HEART, assets.TABLE, assets.TRACK)]
    outputs.append(assets.owned(author, assets.TRAIN))
    return next((obj for obj in outputs if obj and obj.mode != 'OBJECT'), None)


def _update(display, editing):
    try:
        signature = motion.signature(display.author)
    except (ValueError, KeyError) as error:
        if not editing:
            display.clear_preview()
        display.invalid_input = f'could not read motion: {error}'
        return
    display.invalid_input = ''
    display.deferred = ''
    display.deferred_output = None
    try:
        if not editing:
            display.clear_preview()
            if signature == display.attempted:
                _output_status(display)
            else:
                if output := _busy_output(display.author):
                    display.deferred_output = output
                    display.deferred = f'return {output.name} to Object Mode to update the ride'
                    return
                display.attempted = signature
                _publish(display, motion.solve(motion.sample(display.author), preview=False))
        elif signature != display.preview_key:
            display.preview_key = signature
            if signature == display.attempted:
                display.clear_preview()
                display.preview_key = signature
            else:
                result = motion.solve(motion.sample(display.author), preview=True)
                display.preview = result
                display.preview_verdict = _verdict(result)
                display.drawing = _drawing(result)
    except (OSError, ValueError, RuntimeError) as error:
        status = f'could not update ride: {error}'
        if editing:
            display.preview_verdict = status
        else:
            display.verdict = status


def _refresh():
    pending = _pending.copy()
    _pending.difference_update(pending)
    editing = {}
    redraw = False
    for key in pending:
        display = _displays.get(key)
        if not display:
            continue
        try:
            if (display.scene.objects.get(display.author.name) != display.author
                    or not _owns_ride(display.scene, display.author)):
                del _displays[key]
                continue
        except ReferenceError:
            del _displays[key]
            continue
        if key[0] not in editing:
            editing[key[0]] = _editing(display.scene)
        before = (_status(display), display.drawing, display.confirmed_drawing)
        _update(display, editing[key[0]])
        redraw |= before != (_status(display), display.drawing, display.confirmed_drawing)
        if editing[key[0]] or display.deferred:
            # Check again on modal exit or when the generated object is editable.
            _pending.add(key)
    if redraw:
        _redraw()
    return 0.03 if _pending else None


@persistent
def _changed(scene, depsgraph):
    if _publishing:
        return
    changed = {update.id.original for update in depsgraph.updates
               if isinstance(update.id, (bpy.types.Action, bpy.types.Object))}
    if not changed:
        return
    for obj in changed:
        if isinstance(obj, bpy.types.Object) and _owns_ride(scene, obj):
            key = _key(scene, obj)
            if key not in _displays:
                _displays[key] = Display(scene, obj)
    for key, display in list(_displays.items()):
        if key[0] != scene.session_uid:
            continue
        obj = display.author
        try:
            if obj in changed or (obj.animation_data and obj.animation_data.action in changed):
                _pending.add(key)
        except ReferenceError:
            del _displays[key]
    _schedule()


def _clear(*_args):
    _pending.clear()
    _displays.clear()
    if bpy.app.timers.is_registered(_refresh):
        bpy.app.timers.unregister(_refresh)


@persistent
def _restore(*_args):
    _clear()
    for scene in bpy.data.scenes:
        for obj in scene.objects:
            if _owns_ride(scene, obj):
                key = _key(scene, obj)
                _displays[key] = Display(scene, obj)
                _pending.add(key)
    _schedule()


@persistent
def _before_save(*_args):
    # Flush changes waiting for the timer before Blender serializes the scene.
    # An unconfirmed modal edit is never published, including during autosave.
    _pending.update(_displays)
    _refresh()
    _schedule()


_train_overview = train.OverviewDrawing()


def _draw_overlays():
    context = bpy.context
    if not context.space_data.overlay.show_overlays:
        return
    for key, display in _displays.items():
        if key[0] != context.scene.session_uid:
            continue
        author = display.author
        try:
            if not _owns_ride(context.scene, author):
                continue
            drawing = display.drawing or display.confirmed_drawing
            if drawing is not None and author.visible_get(view_layer=context.view_layer, viewport=context.space_data):
                drawing.draw(author)
            if context.space_data.overlay.show_extras:
                obj = assets.owned(author, assets.TRAIN)
                if obj is not None:
                    _train_overview.draw(obj, context)
        except ReferenceError:
            continue


def _status(display):
    verdict = display.preview_verdict if display.preview_key is not None else display.verdict
    return display.invalid_input or display.deferred or '; '.join(
        filter(None, (verdict, display.stale, display.not_updated)))


def _draw_status(header, context):
    scene, active = context.scene, context.active_object
    if scene is None or active is None:
        return
    icon = 'ERROR'
    if motion.is_author(active) and not _owns_ride(scene, active):
        status = 'motion is not attached to a ride here; add or import a ride'
    else:
        display = _displays.get(_key(scene, active))
        if display is None:
            display = next((d for d in _displays.values() if d.scene == scene and d.deferred
                            and d.deferred_output == active), None)
        status = _status(display) if display else ''
        if display and status == display.not_updated:
            icon = 'INFO'
    if status:
        header.layout.label(text=status, icon=icon)


_handlers = (
    (bpy.app.handlers.depsgraph_update_post, _changed),
    (bpy.app.handlers.load_post, _restore),
    (bpy.app.handlers.undo_post, _restore),
    (bpy.app.handlers.redo_post, _restore),
    (bpy.app.handlers.save_pre, _before_save),
)


def register():
    global _draw_handle
    for handlers, callback in _handlers:
        handlers.append(callback)
    if not bpy.app.background:
        _draw_handle = bpy.types.SpaceView3D.draw_handler_add(_draw_overlays, (), 'WINDOW', 'POST_VIEW')
        bpy.types.GRAPH_HT_header.append(_draw_status)
        bpy.types.VIEW3D_HT_header.append(_draw_status)
    # Blender restricts bpy.data while enabling an extension.
    bpy.app.timers.register(_restore)


def unregister():
    global _draw_handle
    for handlers, callback in _handlers:
        handlers.remove(callback)
    if _draw_handle is not None:
        bpy.types.VIEW3D_HT_header.remove(_draw_status)
        bpy.types.GRAPH_HT_header.remove(_draw_status)
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, 'WINDOW')
        _draw_handle = None
    if bpy.app.timers.is_registered(_restore):
        bpy.app.timers.unregister(_restore)
    _clear()
    _redraw()
