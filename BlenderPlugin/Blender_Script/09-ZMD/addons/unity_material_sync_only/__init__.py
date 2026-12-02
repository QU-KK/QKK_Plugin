bl_info = {
    "name": "Unity 材质同步（本地 GUID）只同步材质",
    "author": "qkk666",
    "version": (1, 0, 3),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > Unity 材质",
    "description": "读取本地 Unity 工程索引，按 Blender 材质名匹配 .mat 并同步到 Blender",
    "category": "Material",
}


def register():
    from . import documentation, operators, panel, preferences, properties

    documentation.register()
    preferences.register()
    properties.register()
    operators.register()
    panel.register()


def unregister():
    from . import documentation, operators, panel, preferences, properties

    panel.unregister()
    operators.unregister()
    properties.unregister()
    preferences.unregister()
    documentation.unregister()


if __name__ == "__main__":
    register()
