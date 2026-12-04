"""Helper functions of the add-on."""

import bpy


def as_text(value):
    """A value as text: Blender data (objects, materials, ...) by its name."""
    if isinstance(value, bpy.types.bpy_struct):
        name = getattr(value, "name", None)
        if isinstance(name, str):
            return name
    return str(value)


def icon_id(icon):
    """Icon id of a built-in icon's name ("MESH_DATA"), 0 for unknown names.
    Icon ids pass through."""
    if not isinstance(icon, str):
        return icon or 0
    items = bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items
    item = items.get(icon)
    return item.value if item else 0
