bl_info = {
    "name": "Unity 材质同步777",
    "author": "openai",
    "version": (1, 0, 5),
    "blender": (5, 2, 0),
    "location": "3D View > Sidebar > 同步",
    "description": "统计当前场景材质与 Unity 工程匹配情况，并同步已匹配材质",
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
