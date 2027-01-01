"""KexEdit ride authoring for Blender."""
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper

from . import _executables, assets, motion, runtime


class KEXEDIT_OT_add_ride(bpy.types.Operator):
    bl_idname = 'curve.kexedit_ride_add'
    bl_label = 'KexEdit Ride'
    bl_description = 'Add a ride with editable motion channels'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene is not None and context.mode == 'OBJECT'

    def execute(self, context):
        return _open(self, context, 'KexEdit Ride', motion.new_ride)


class KEXEDIT_OT_import_ride(bpy.types.Operator, ImportHelper):
    bl_idname = 'import_scene.kexedit_ride'
    bl_label = 'KexEdit Ride (.kex)'
    bl_description = 'Import a sampled or legacy KexEdit ride with editable motion curves'
    bl_options = {'UNDO'}

    filename_ext = '.kex'
    filter_glob: bpy.props.StringProperty(default='*.kex', options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return KEXEDIT_OT_add_ride.poll(context)

    def execute(self, context):
        return _open(self, context, Path(self.filepath).stem,
                     lambda: motion.load_ride(self.filepath))


def _open(operator, context, name, document):
    try:
        ride = document()
        status = runtime.create(context, name, ride)
        if ride.get('warning'):
            operator.report({'WARNING'}, ride['warning'])
    except (OSError, ValueError, RuntimeError) as error:
        operator.report({'ERROR'}, str(error))
        return {'CANCELLED'}
    if status:
        operator.report({'WARNING'}, status)
    return {'FINISHED'}


def _setting(key, name, description, *, group='constants', default=0.0, **options):
    # The ride document owns the values, including unedited double-precision imports.
    def get(settings):
        return float(settings.id_data[group].get(key, default))

    def set_value(settings, value):
        obj = settings.id_data
        obj[group][key] = value
        obj.update_tag()

    return bpy.props.FloatProperty(name=name, description=description, get=get, set=set_value,
                                   options=set(), precision=4, **options)


class KEXEDIT_PG_ride(bpy.types.PropertyGroup):
    speed: _setting('speed', 'Initial velocity (m/s)', 'Velocity before the first step, not a target', group='initial')
    friction: _setting('friction', 'Friction', 'Rolling friction coefficient', min=0)
    drag: _setting('drag', 'Drag', 'Quadratic drag coefficient', min=0)
    mass: _setting('mass', 'Mass (kg)', 'Train mass', min=0)
    gravity: _setting('g', 'Gravity (m/s²)', 'Gravitational acceleration', min=0)
    center: _setting('heartToCom', 'Mass offset (m)', 'Center of mass relative to the heartline, negative below')
    rail: _setting('heartToRail', 'Rail offset (m)', 'Rail relative to the heartline, negative below', default=-1.1)


class OBJECT_PT_kexedit(bpy.types.Panel):
    bl_label = 'KexEdit Ride'
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'object'

    @classmethod
    def poll(cls, context):
        return motion.is_author(context.object)

    def draw(self, context):
        layout = self.layout
        layout.use_property_decorate = False
        for key in KEXEDIT_PG_ride.__annotations__:
            layout.prop(context.object.kexedit_ride, key)


def _motion_target(context):
    obj = context.active_object
    if obj and context.mode == 'OBJECT':
        ride = obj if motion.is_author(obj) else assets.preview_owner(obj)
        if ride and ride.name in context.view_layer.objects:
            return ride
    return None


class KEXEDIT_OT_show_motion(bpy.types.Operator):
    bl_idname = 'graph.kexedit_show_motion'
    bl_label = 'Show Motion Curves'
    bl_description = 'Unhide and select this ride’s editable motion'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return _motion_target(context) is not None

    def execute(self, context):
        ride = _motion_target(context)
        ride.hide_set(False)
        for obj in context.selected_objects:
            obj.select_set(False)
        ride.select_set(True)
        context.view_layer.objects.active = ride
        return {'FINISHED'}


class KEXEDIT_OT_section(bpy.types.Operator):
    bl_idname = 'graph.kexedit_section'
    bl_label = 'Edit Ride Section'
    bl_options = {'REGISTER', 'UNDO'}

    operation: bpy.props.EnumProperty(name='Operation', items=[
        ('SPLIT', 'Split at Playhead', 'Keep the motion and edit the two sides independently'),
        *((q, motion.QUANTITIES[q][0], description) for q, description in (
            ('normalG', 'Replace pitch rate with 1 g normal'),
            ('pitchRadPerSecond', 'Replace normal with zero pitch rate (rad/s)'),
            ('lateralG', 'Replace yaw rate with 0 g lateral'),
            ('yawRadPerSecond', 'Replace lateral with zero yaw rate (rad/s)'),
            ('free', 'Remove the velocity target'),
            ('speedMps', 'Add a velocity target in meters per second')))])
    speed: bpy.props.FloatProperty(name='Velocity target (m/s)', min=0, default=14)

    @classmethod
    def poll(cls, context):
        return motion.is_author(context.active_object) and context.active_object.is_editable

    def invoke(self, context, event):
        if self.operation == 'speedMps' and not self.properties.is_property_set('speed'):
            self.speed = context.active_object['initial']['speed']
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, 'operation')
        if self.operation == 'speedMps':
            self.layout.prop(self, 'speed')

    def execute(self, context):
        try:
            motion.edit_section(context.active_object, context.scene.frame_current_final,
                                self.operation, self.speed)
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class GRAPH_MT_kexedit(bpy.types.Menu):
    bl_label = 'Ride'

    def draw(self, context):
        layout = self.layout
        try:
            tick, (start, end, quantities), _ = motion.section_at(context.active_object, context.scene.frame_current_final)
        except ValueError as error:
            layout.label(text=str(error))
            return
        layout.label(text=motion.frame_range(context.active_object, start, end))
        row = layout.row()
        row.enabled = tick != start
        row.operator(KEXEDIT_OT_section.bl_idname, text='Split at Playhead').operation = 'SPLIT'
        for lane, choices in motion.CHOICES.items():
            layout.separator()
            layout.label(text='Velocity' if lane == 'speed' else lane.title())
            for q in choices:
                active = quantities[lane] == q
                row = layout.row()
                row.enabled = not active
                row.operator(KEXEDIT_OT_section.bl_idname, text=motion.QUANTITIES[q][0],
                             icon='CHECKMARK' if active else 'NONE').operation = q
        layout.separator()
        layout.prop(context.space_data, 'show_extrapolation')


def _graph_menu(menu, context):
    if context.space_data.mode != 'FCURVES':
        return
    ride = _motion_target(context)
    if ride and (ride != context.active_object or ride.hide_get() or not ride.select_get()):
        menu.layout.operator(KEXEDIT_OT_show_motion.bl_idname, icon='GRAPH')
    elif KEXEDIT_OT_section.poll(context):
        menu.layout.menu('GRAPH_MT_kexedit')


def _add_menu(menu, _context):
    menu.layout.operator(KEXEDIT_OT_add_ride.bl_idname)


def _import_menu(menu, _context):
    menu.layout.operator(KEXEDIT_OT_import_ride.bl_idname)


def register():
    _executables.prepare()
    bpy.utils.register_class(KEXEDIT_OT_add_ride)
    bpy.utils.register_class(KEXEDIT_OT_import_ride)
    bpy.types.VIEW3D_MT_curve_add.append(_add_menu)
    bpy.types.TOPBAR_MT_file_import.append(_import_menu)
    bpy.utils.register_class(KEXEDIT_PG_ride)
    bpy.types.Object.kexedit_ride = bpy.props.PointerProperty(type=KEXEDIT_PG_ride)
    bpy.utils.register_class(OBJECT_PT_kexedit)
    bpy.utils.register_class(KEXEDIT_OT_show_motion)
    bpy.utils.register_class(KEXEDIT_OT_section)
    bpy.utils.register_class(GRAPH_MT_kexedit)
    bpy.types.GRAPH_MT_editor_menus.append(_graph_menu)
    runtime.register()


def unregister():
    runtime.unregister()
    bpy.types.GRAPH_MT_editor_menus.remove(_graph_menu)
    bpy.utils.unregister_class(GRAPH_MT_kexedit)
    bpy.utils.unregister_class(KEXEDIT_OT_section)
    bpy.utils.unregister_class(KEXEDIT_OT_show_motion)
    bpy.utils.unregister_class(OBJECT_PT_kexedit)
    del bpy.types.Object.kexedit_ride
    bpy.utils.unregister_class(KEXEDIT_PG_ride)
    bpy.types.TOPBAR_MT_file_import.remove(_import_menu)
    bpy.types.VIEW3D_MT_curve_add.remove(_add_menu)
    bpy.utils.unregister_class(KEXEDIT_OT_import_ride)
    bpy.utils.unregister_class(KEXEDIT_OT_add_ride)
