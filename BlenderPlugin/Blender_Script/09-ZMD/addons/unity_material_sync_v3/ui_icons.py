"""Custom preview icons for the material existence indicators."""

from __future__ import annotations

import os

import bpy
import bpy.utils.previews as previews

_PREVIEWS = None
_ICON_IDS: dict[str, int] = {}

_ICON_FILES = {
    "exists": "dot_green.png",
    "missing": "dot_red.png",
}


def register():
    global _PREVIEWS
    _ICON_IDS.clear()
    try:
        _PREVIEWS = previews.new()
    except Exception:
        _PREVIEWS = None
        return
    directory = os.path.join(os.path.dirname(__file__), "icons")
    for key, filename in _ICON_FILES.items():
        try:
            preview = _PREVIEWS.load(key, os.path.join(directory, filename), "IMAGE")
            _ICON_IDS[key] = preview.icon_id
        except Exception:
            _ICON_IDS[key] = 0


def unregister():
    global _PREVIEWS
    _ICON_IDS.clear()
    if _PREVIEWS is not None:
        try:
            previews.remove(_PREVIEWS)
        except Exception:
            pass
        _PREVIEWS = None


def icon_id(key: str) -> int:
    return _ICON_IDS.get(key, 0)
