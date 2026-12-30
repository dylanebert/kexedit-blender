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
    runtime.register()


def unregister():
    runtime.unregister()
    bpy.types.TOPBAR_MT_file_import.remove(_import_menu)
    bpy.types.VIEW3D_MT_curve_add.remove(_add_menu)
    bpy.utils.unregister_class(KEXEDIT_OT_import_ride)
    bpy.utils.unregister_class(KEXEDIT_OT_add_ride)
