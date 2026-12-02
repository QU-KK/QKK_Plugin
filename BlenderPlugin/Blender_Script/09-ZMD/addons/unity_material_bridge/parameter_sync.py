"""Plan Unity material values onto a copied Blender template.

Pure Python. Matching ignores spaces and full-width parentheses. A property
whose label is a panel name selects that panel for the following properties.
Section headers only select the panel. A Feature toggle selects its panel and
is always written; the other parameters in that panel are written only when
the toggle is on. Values the template does not expose are left untouched.
"""

import re

VALUE = "value"
IMAGE = "image"
UV = "uv"

_PROP_RE = re.compile(
    r"""([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*"'([^']*)'(.*?)"\s*,\s*([A-Za-z0-9_]+)"""
)
_ENUM_RE = re.compile(r"\[Enum\(([^]]+)\)\]")
_UV_SET_RE = re.compile(r"HGSetTexUVSet:\s*\{([^}]*)\}")
_VISUALIZE_RE = re.compile(r"Visualize:\s*\{([^}]*)\}")
_COLOR_RE = re.compile(
    r"^[ \t]*- ([^:]+): \{r: ([^,]+), g: ([^,]+), b: ([^,]+), a: ([^}]+)\}",
    re.M,
)
_SCALAR_RE = re.compile(r"^[ \t]*- ([^:]+): (.+)$", re.M)
_TEX_START_RE = re.compile(r"^- ([^:]+):\s*$")
_TEX_GUID_RE = re.compile(r"guid:\s*([0-9a-fA-F]{32})")
_TEX_SCALE_RE = re.compile(r"m_Scale:\s*\{x:\s*([^,]+),\s*y:\s*([^}]+)\}")
_TEX_OFFSET_RE = re.compile(r"m_Offset:\s*\{x:\s*([^,]+),\s*y:\s*([^}]+)\}")

_SRGB_LABEL_TOKENS = ("固有色", "Albedo", "ColorTexture", "BaseMap")


def normalize_label(text):
    text = text.replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", text)


class ShaderProperty:
    def __init__(self, key, label):
        self.key = key
        self.label = label
        self.kind = "float"
        self.is_section = False
        self.is_feature = False
        self.default_value = 0.0
        self.enum_by_value = {}
        self.dropdown_names = []
        self.uv_textures = []
        self.visualize = ""


class TextureValue:
    def __init__(self, guid="", scale=(1.0, 1.0), offset=(0.0, 0.0)):
        self.guid = guid
        self.scale = scale
        self.offset = offset


class MaterialValues:
    def __init__(self):
        self.floats = {}
        self.colors = {}
        self.textures = {}


class SocketInfo:
    def __init__(self, panel, name, identifier, socket_type, is_panel_toggle=False):
        self.panel = panel
        self.name = name
        self.identifier = identifier
        self.socket_type = socket_type
        self.is_panel_toggle = is_panel_toggle


class SyncAction:
    def __init__(self, kind, identifier, panel, name):
        self.kind = kind
        self.identifier = identifier
        self.panel = panel
        self.name = name
        self.value = None
        self.menu_candidates = []
        self.guid = ""
        self.colorspace = "Non-Color"
        self.uv_index = 0
        self.scale = (1.0, 1.0)
        self.offset = (0.0, 0.0)
        self.valid_identifier = ""


class SyncPlan:
    def __init__(self):
        self.actions = []
        self.warnings = []


def _parse_enum(text):
    parts = [part.strip() for part in text.split(",")]
    mapping = {}
    index = 0
    while index + 1 < len(parts):
        try:
            value = int(float(parts[index + 1]))
        except ValueError:
            index += 1
            continue
        mapping[value] = parts[index]
        index += 2
    return mapping


def _dropdown_names(attrs):
    """Top-level keys of Dropdown:{Name:{...}, Other:{...}}. Nested keys are hidden properties."""
    marker = attrs.find("Dropdown:")
    if marker < 0:
        return []
    start = attrs.find("{", marker)
    if start < 0:
        return []
    names = []
    depth = 0
    token = []
    for char in attrs[start:]:
        if char == "{":
            if depth == 1:
                name = "".join(token).strip(" ,:")
                if name:
                    names.append(name)
                token = []
            depth += 1
        elif char == "}":
            depth -= 1
            if depth <= 0:
                break
        elif depth == 1:
            token.append(char)
    return names


def _kind_for(type_name, attrs):
    if type_name in {"2D", "3D", "Cube"}:
        return "texture"
    if type_name == "Color":
        return "color"
    if type_name == "Vector":
        return "vector"
    return "float"


def _colorspace(prop):
    if "NRM" in prop.visualize.upper():
        return "Non-Color"
    if re.search(r"\bRGB\b", prop.visualize):
        return "sRGB"
    folded = normalize_label(prop.label + prop.key)
    if any(token in folded for token in _SRGB_LABEL_TOKENS):
        return "sRGB"
    return "Non-Color"


def _is_uv_choice(prop):
    if prop.uv_textures:
        return True
    names = {normalize_label(name).upper() for name in prop.enum_by_value.values()}
    return "UV0" in names or "UV1" in names


def parse_shader_properties(text):
    properties = []
    pending_enum = {}
    for line in text.splitlines():
        enum_match = _ENUM_RE.search(line)
        prop_match = _PROP_RE.search(line)
        if enum_match and prop_match is None:
            pending_enum = _parse_enum(enum_match.group(1))
            continue
        if prop_match is None:
            continue
        prop = ShaderProperty(prop_match.group(1), prop_match.group(2).split("{", 1)[0].strip())
        attrs = prop_match.group(3)
        prop.kind = _kind_for(prop_match.group(4), attrs)
        prop.is_section = "Section:" in attrs
        prop.is_feature = "Feature:" in attrs
        if prop.is_feature:
            default_match = re.search(r"=\s*([-+0-9.eE]+)\s*$", line)
            if default_match:
                prop.default_value = float(default_match.group(1))
        prop.enum_by_value = _parse_enum(enum_match.group(1)) if enum_match else dict(pending_enum)
        prop.dropdown_names = _dropdown_names(attrs)
        uv_match = _UV_SET_RE.search(attrs)
        if uv_match:
            prop.uv_textures = [item.strip() for item in uv_match.group(1).split(",") if item.strip()]
        visualize = _VISUALIZE_RE.search(attrs)
        prop.visualize = visualize.group(1) if visualize else ""
        properties.append(prop)
        pending_enum = {}
    return properties


def _slice_block(text, start_marker, end_markers):
    start = text.find(start_marker)
    if start < 0:
        return ""
    start += len(start_marker)
    end = len(text)
    for marker in end_markers:
        found = text.find("\n    " + marker, start)
        if found >= 0:
            end = min(end, found)
    return text[start:end]


def parse_material_values(text):
    values = MaterialValues()
    for match in _SCALAR_RE.finditer(_slice_block(text, "m_Floats:", ("m_Colors:", "m_Ints:"))):
        try:
            values.floats[match.group(1).strip()] = float(match.group(2).strip())
        except ValueError:
            continue
    for match in _SCALAR_RE.finditer(_slice_block(text, "m_Ints:", ("m_Floats:", "m_Colors:"))):
        try:
            values.floats[match.group(1).strip()] = float(match.group(2).strip())
        except ValueError:
            continue
    for match in _COLOR_RE.finditer(_slice_block(text, "m_Colors:", ("m_BuildTextureStacks:",))):
        values.colors[match.group(1).strip()] = tuple(float(match.group(i)) for i in range(2, 6))

    current = None
    for line in _slice_block(text, "m_TexEnvs:", ("m_Ints:", "m_Floats:")).splitlines():
        start = _TEX_START_RE.match(line.strip())
        if start and not line.strip().startswith("m_"):
            current = TextureValue()
            values.textures[start.group(1).strip()] = current
            continue
        if current is None:
            continue
        guid = _TEX_GUID_RE.search(line)
        scale = _TEX_SCALE_RE.search(line)
        offset = _TEX_OFFSET_RE.search(line)
        if guid:
            current.guid = guid.group(1).lower()
        elif "fileID: 0" in line and "m_Texture" in line:
            current.guid = ""
        if scale:
            current.scale = (float(scale.group(1)), float(scale.group(2)))
        if offset:
            current.offset = (float(offset.group(1)), float(offset.group(2)))
    return values


def _menu_candidates(prop, number):
    index = int(round(number))
    candidates = []
    enum_name = prop.enum_by_value.get(index)
    if enum_name:
        candidates.append(enum_name)
    ordered = [prop.enum_by_value[key] for key in sorted(prop.enum_by_value)]
    if 0 <= index < len(prop.dropdown_names):
        dropdown = prop.dropdown_names[index]
        if dropdown not in candidates:
            candidates.append(dropdown)
    elif 0 <= index < len(ordered) and ordered[index] not in candidates:
        candidates.append(ordered[index])
    return candidates


def _preferred_texture(prop, values):
    chosen = ""
    for key in prop.uv_textures:
        if any(token in key for token in ("Normal", "Bump", "NRO")):
            chosen = key
            break
    if not chosen and prop.uv_textures:
        chosen = prop.uv_textures[0]
    return values.textures.get(chosen)


def _append_texture_valid(by_key, socket, action):
    """A bool named '<texture> Valid' says whether that closure's image loaded."""
    key = (normalize_label(socket.panel), normalize_label(socket.name + " Valid"))
    for valid_socket in by_key.get(key, []):
        if valid_socket.identifier == socket.identifier or valid_socket.socket_type != "BOOLEAN":
            continue
        action.valid_identifier = valid_socket.identifier
        return


def _append_color_alpha(plan, by_key, socket, color):
    """Blender color sockets cannot expose alpha on their own. A float named '<color> Alpha' receives it."""
    key = (normalize_label(socket.panel), normalize_label(socket.name + " Alpha"))
    for alpha_socket in by_key.get(key, []):
        if alpha_socket.identifier == socket.identifier or alpha_socket.socket_type not in {"VALUE", "FLOAT"}:
            continue
        action = SyncAction(VALUE, alpha_socket.identifier, alpha_socket.panel, alpha_socket.name)
        action.value = float(color[3])
        plan.actions.append(action)
        return


def _append_value(plan, socket, prop, values, by_key):
    number = values.floats.get(prop.key)
    color = values.colors.get(prop.key)
    socket_type = socket.socket_type
    if socket_type == "MENU":
        if number is None:
            return
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.menu_candidates = _menu_candidates(prop, number)
        action.value = action.menu_candidates[0] if action.menu_candidates else ""
        if action.menu_candidates:
            plan.actions.append(action)
        return
    if socket_type == "BOOLEAN":
        if number is None:
            return
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.value = number >= 0.5
        plan.actions.append(action)
        return
    if socket_type in {"VALUE", "FLOAT"}:
        if number is None:
            return
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.value = number
        plan.actions.append(action)
        return
    if socket_type == "INT":
        if number is None:
            return
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.value = int(round(number))
        plan.actions.append(action)
        return
    if socket_type == "RGBA" and color is not None and prop.kind == "color":
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.value = color
        plan.actions.append(action)
        _append_color_alpha(plan, by_key, socket, color)
        return
    if socket_type == "VECTOR" and _is_uv_choice(prop):
        if number is None:
            return
        texture = _preferred_texture(prop, values)
        action = SyncAction(UV, socket.identifier, socket.panel, socket.name)
        action.uv_index = int(round(number))
        if texture is not None:
            action.scale = texture.scale
            action.offset = texture.offset
        plan.actions.append(action)
        return
    if socket_type == "VECTOR" and prop.kind == "vector" and color is not None:
        action = SyncAction(VALUE, socket.identifier, socket.panel, socket.name)
        action.value = color[:3]
        plan.actions.append(action)
        return
    if socket_type == "CLOSURE" and prop.kind == "texture":
        texture = values.textures.get(prop.key)
        if texture is None:
            return
        action = SyncAction(IMAGE, socket.identifier, socket.panel, socket.name)
        action.guid = texture.guid
        action.colorspace = _colorspace(prop)
        _append_texture_valid(by_key, socket, action)
        plan.actions.append(action)


def plan_parameter_sync(properties, values, sockets):
    plan = SyncPlan()
    panels = {}
    by_key = {}
    for socket in sockets:
        panels.setdefault(normalize_label(socket.panel), socket.panel)
        by_key.setdefault((normalize_label(socket.panel), normalize_label(socket.name)), []).append(socket)

    current_panel = ""
    panel_open = {}
    for prop in properties:
        label = normalize_label(prop.label)
        if label in panels:
            current_panel = panels[label]
            if prop.is_feature:
                number = values.floats.get(prop.key, prop.default_value)
                panel_open[normalize_label(current_panel)] = number >= 0.5
        if prop.is_section:
            continue
        panel_key = normalize_label(current_panel)
        if not prop.is_feature and not panel_open.get(panel_key, True):
            continue
        matches = by_key.get((panel_key, label), [])
        if not matches:
            continue
        _append_value(plan, matches[0], prop, values, by_key)
    return plan
