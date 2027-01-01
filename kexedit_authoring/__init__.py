"""KexEdit ride authoring for Blender."""
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper

from . import _executables, motion, runtime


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
    bl_description = 'Import a sampled or legacy KexEdit ride with editable force and roll curves'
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
    speed: _setting('speed', 'Initial Speed (m/s)', 'Speed before the first step, not a speed target', group='initial')
    friction: _setting('friction', 'Friction', 'Rolling friction coefficient', min=0)
    drag: _setting('drag', 'Drag', 'Quadratic drag coefficient', min=0)
    mass: _setting('mass', 'Mass (kg)', 'Train mass', min=0)
    gravity: _setting('g', 'Gravity (m/s²)', 'Gravitational acceleration', min=0)
    center: _setting('heartToCom', 'Mass Offset (m)', 'Center of mass relative to the heartline, negative below')
    rail: _setting('heartToRail', 'Rail Offset (m)', 'Rail relative to the heartline, negative below', default=-1.1)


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


class KEXEDIT_OT_section(bpy.types.Operator):
    bl_idname = 'graph.kexedit_section'
    bl_label = 'Edit Ride Section'
    bl_options = {'REGISTER', 'UNDO'}

    operation: bpy.props.EnumProperty(name='Operation', items=[
        ('SPLIT', 'Split at Playhead', 'Keep the motion and edit the two sides independently'),
        ('GEOMETRY', 'Use Geometric Rates', 'Replace force channels here with zero angular rates (rad/s)'),
        ('FORCE', 'Use Forces', 'Replace rate channels here with 1 g normal and 0 g lateral'),
        ('SPEED', 'Override Speed', 'Add a speed target in meters per second to this section'),
        ('FREE', 'Free Speed', 'Remove the speed target from this section')])
    speed: bpy.props.FloatProperty(name='Speed (m/s)', min=0, default=14)

    @classmethod
    def poll(cls, context):
        return motion.is_author(context.active_object) and context.active_object.is_editable

    def invoke(self, context, event):
        if self.operation == 'SPEED' and not self.properties.is_property_set('speed'):
            self.speed = context.active_object['initial']['speed']
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, 'operation')
        if self.operation == 'SPEED':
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
        layout.separator()
        force = quantities['pitch'] == 'normalG', quantities['yaw'] == 'lateralG'
        for op, label, active in [('FORCE', 'Forces', all(force)),
                                  ('GEOMETRY', 'Geometric Rates', not any(force)),
                                  ('FREE', 'Free Speed', quantities['speed'] == 'free'),
                                  ('SPEED', 'Override Speed', quantities['speed'] != 'free')]:
            if op == 'FREE':
                layout.separator()
            row = layout.row()
            row.enabled = not active
            row.operator(KEXEDIT_OT_section.bl_idname, text=label,
                         icon='CHECKMARK' if active else 'NONE').operation = op
        layout.separator()
        layout.prop(context.space_data, 'show_extrapolation')


def _graph_menu(menu, context):
    if context.space_data.mode == 'FCURVES' and KEXEDIT_OT_section.poll(context):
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
    bpy.utils.register_class(KEXEDIT_OT_section)
    bpy.utils.register_class(GRAPH_MT_kexedit)
    bpy.types.GRAPH_MT_editor_menus.append(_graph_menu)
    runtime.register()


def unregister():
    runtime.unregister()
    bpy.types.GRAPH_MT_editor_menus.remove(_graph_menu)
    bpy.utils.unregister_class(GRAPH_MT_kexedit)
    bpy.utils.unregister_class(KEXEDIT_OT_section)
    bpy.utils.unregister_class(OBJECT_PT_kexedit)
    del bpy.types.Object.kexedit_ride
    bpy.utils.unregister_class(KEXEDIT_PG_ride)
    bpy.types.TOPBAR_MT_file_import.remove(_import_menu)
    bpy.types.VIEW3D_MT_curve_add.remove(_add_menu)
    bpy.utils.unregister_class(KEXEDIT_OT_import_ride)
    bpy.utils.unregister_class(KEXEDIT_OT_add_ride)
