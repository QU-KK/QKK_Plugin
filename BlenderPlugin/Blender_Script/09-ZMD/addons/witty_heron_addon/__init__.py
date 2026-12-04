# SPDX-License-Identifier: GPL-3.0-or-later

import bpy

from . import material_sync, properties, ui

classes = (
    properties.WITTY_HERON_ADDON_PG_scene_properties,
    material_sync.WITTY_HERON_ADDON_OT_material_statistics,
    material_sync.WITTY_HERON_ADDON_OT_material_sync,
    material_sync.WITTY_HERON_ADDON_OT_material_sync_all,
    material_sync.WITTY_HERON_ADDON_OT_material,
    ui.WITTY_HERON_ADDON_PT_panel,
    ui.WITTY_HERON_ADDON_OT_update_json_cache,
    ui.WITTY_HERON_ADDON_AP_preferences,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    properties.register()


def unregister():
    properties.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
