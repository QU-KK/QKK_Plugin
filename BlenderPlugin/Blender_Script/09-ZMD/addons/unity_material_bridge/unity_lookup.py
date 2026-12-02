"""Resolve the Unity .mat files used by an imported FBX object.

Pure Python (no bpy) so it can be tested outside Blender.

Rule: Blender object "S_xxx_lod0[.001]" -> prefab "P_xxx.prefab" -> child
GameObject "S_xxx_lod0" in that prefab -> its renderer's m_Materials -> .mat
files located through their .meta guid.
"""

import os
import re

LOD0_SUFFIX = "_lod0"
PREFAB_EXT = ".prefab"
MAT_META_EXT = ".mat.meta"

CLASS_GAMEOBJECT = 1
RENDERER_CLASSES = {23, 137}  # MeshRenderer, SkinnedMeshRenderer

BUILTIN_GUIDS = {
    "0000000000000000e000000000000000",
    "0000000000000000f000000000000000",
}

STATUS_OK = "OK"
STATUS_NAME_RULE = "NAME_RULE"
STATUS_PREFAB_NOT_FOUND = "PREFAB_NOT_FOUND"
STATUS_AMBIGUOUS = "AMBIGUOUS"
STATUS_CHILD_NOT_FOUND = "CHILD_NOT_FOUND"
STATUS_NO_RENDERER = "NO_RENDERER"
STATUS_ERROR = "ERROR"

SLOT_ASSET = "ASSET"
SLOT_EMPTY = "EMPTY"
SLOT_BUILTIN = "BUILTIN"
SLOT_MISSING = "MISSING"
SLOT_LOCAL = "LOCAL"

_BLENDER_DUP_RE = re.compile(r"\.\d{3,}$")
_DOC_HEADER_RE = re.compile(r"^--- !u!(\d+) &(-?\d+)( stripped)?[^\n]*$", re.M)
_NAME_RE = re.compile(r"^  m_Name: ?(.*)$", re.M)
_COMPONENT_RE = re.compile(r"^  - component: \{fileID: (-?\d+)\}", re.M)
_GAMEOBJECT_REF_RE = re.compile(r"^  m_GameObject: \{fileID: (-?\d+)\}", re.M)
_REF_RE = re.compile(
    r"fileID:\s*(-?\d+)(?:,\s*guid:\s*([0-9a-fA-F]{32}))?(?:,\s*type:\s*(\d+))?"
)
_META_GUID_RE = re.compile(r"^guid:\s*([0-9a-fA-F]{32})", re.M)
_MAT_SHADER_RE = re.compile(r"^[ \t]*m_Shader:\s*\{([^}]*)\}", re.M)
_GUID_IN_BRACES_RE = re.compile(r"guid:\s*([0-9a-fA-F]{32})")
_SHADER_DECL_RE = re.compile(r'^[ \t]*Shader[ \t]+"([^"]+)"', re.M)
_GRAPH_PATH_RE = re.compile(r'"m_Path"\s*:\s*"([^"]*)"')

#TEMPLATE_PREFIX = "BlenderMaterial_"
#TEMPLATE_PREFIX = ""
_SHADER_FILE_SUFFIXES = (".shader", ".shadergraph")
_IMAGE_SUFFIXES = (
    ".png", ".tga", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".psd", ".bmp", ".hdr", ".dds", ".webp",
)
_SKIP_DIR_NAMES = {"Library", "Temp", "Logs", "obj", "node_modules"}


class NameRuleError(ValueError):
    pass


class ProjectRootError(ValueError):
    pass


def strip_blender_suffix(name):
    return _BLENDER_DUP_RE.sub("", name)


def derive_names(object_name):
    """Return (child_name, prefab_file_name) or raise NameRuleError."""
    base = strip_blender_suffix(object_name.strip())
    if not base.lower().endswith(LOD0_SUFFIX):
        raise NameRuleError("名称不以 _lod0 结尾：%s" % base)
    stem = base[: -len(LOD0_SUFFIX)]
    if len(stem) < 2 or stem[0] not in "Ss":
        raise NameRuleError("名称不以 S 开头：%s" % base)
    return base, "P" + stem[1:] + PREFAB_EXT


def normalize_project_root(path):
    """Accept the project folder or its Assets folder; return the project folder."""
    if not path:
        raise ProjectRootError("未设置 Unity 工程目录")
    path = os.path.normpath(os.path.abspath(path))
    if os.path.basename(path).lower() == "assets":
        path = os.path.dirname(path)
    if not os.path.isdir(os.path.join(path, "Assets")):
        raise ProjectRootError("目录下没有 Assets 文件夹：%s" % path)
    return path


def read_meta_guid(meta_path):
    try:
        with open(meta_path, "r", encoding="utf-8", errors="replace") as f:
            head = f.read(512)
    except OSError:
        return None
    m = _META_GUID_RE.search(head)
    return m.group(1).lower() if m else None


class AssetIndex:
    """File-name index of prefabs and lazy guid lookup of materials under Assets."""

    def __init__(self, project_root, build=True):
        self.project_root = normalize_project_root(project_root)
        self.assets_dir = os.path.join(self.project_root, "Assets")
        self.prefabs = {}
        self.mat_metas = []
        self.shader_files = []
        self.image_files = []
        self.texture_index = None
        self.textures_fresh = False
        self.material_index = None
        self._guid_cache = {}
        self._scanned_dirs = set()
        self._meta_scan_pos = 0
        self._shader_by_guid = {}
        self._shader_name_by_path = {}
        self._shaders_indexed = False
        self._package_cache_indexed = False
        self._image_guid_cache = {}
        self._image_scan_pos = 0
        if build:
            self._build()

    @property
    def prefab_count(self):
        return sum(len(v) for v in self.prefabs.values())

    def _build(self):
        scanner = PathScan(index=self)
        while not scanner.step(100000):
            pass

    def find_prefabs(self, prefab_file_name):
        return sorted(self.prefabs.get(prefab_file_name.lower(), []))

    def _remember(self, meta_path):
        guid = read_meta_guid(meta_path)
        if guid and guid not in self._guid_cache:
            self._guid_cache[guid] = meta_path[: -len(".meta")]
        return guid

    def _scan_dir(self, directory):
        key = os.path.normcase(os.path.normpath(directory))
        if key in self._scanned_dirs:
            return
        self._scanned_dirs.add(key)
        try:
            names = os.listdir(directory)
        except OSError:
            return
        for name in names:
            if name.lower().endswith(MAT_META_EXT):
                self._remember(os.path.join(directory, name))

    def resolve_material_guid(self, guid, hint_dirs=()):
        guid = guid.lower()
        if guid in self._guid_cache:
            return self._guid_cache[guid]
        for directory in hint_dirs:
            self._scan_dir(directory)
            if guid in self._guid_cache:
                return self._guid_cache[guid]
        materials = self.material_index
        if materials is not None:
            path = materials.resolve(guid)
            if path and os.path.isfile(path):
                self._guid_cache[guid] = path
                return path
            return None
        while self._meta_scan_pos < len(self.mat_metas):
            meta_path = self.mat_metas[self._meta_scan_pos]
            self._meta_scan_pos += 1
            if self._remember(meta_path) == guid:
                return self._guid_cache[guid]
        return None

    def _index_shader_file(self, path):
        guid = read_meta_guid(path + ".meta")
        if guid and guid not in self._shader_by_guid:
            self._shader_by_guid[guid] = path

    def _walk_shader_files(self, root):
        if not root or not os.path.isdir(root):
            return
        stack = [root]
        while stack:
            directory = stack.pop()
            try:
                entries = os.scandir(directory)
            except OSError:
                continue
            with entries:
                for entry in entries:
                    name = entry.name
                    try:
                        is_dir = entry.is_dir()
                    except OSError:
                        continue
                    if is_dir:
                        if name.startswith(".") or name.endswith("~") or name in _SKIP_DIR_NAMES:
                            continue
                        stack.append(entry.path)
                        continue
                    if name.lower().endswith(_SHADER_FILE_SUFFIXES):
                        self._index_shader_file(entry.path)

    def _ensure_shader_index(self):
        if self._shaders_indexed:
            return
        for path in self.shader_files:
            self._index_shader_file(path)
        self._walk_shader_files(os.path.join(self.project_root, "Packages"))
        self._shaders_indexed = True

    def _ensure_package_cache(self):
        if self._package_cache_indexed:
            return
        self._walk_shader_files(os.path.join(self.project_root, "Library", "PackageCache"))
        self._package_cache_indexed = True

    def shader_file_of_material(self, mat_path):
        """Return (shader_path, error_message). error_message is empty on success."""
        try:
            with open(mat_path, "r", encoding="utf-8-sig", errors="replace") as f:
                head = f.read(65536)
        except OSError as e:
            return "", "无法读取材质：%s" % e
        ref = _MAT_SHADER_RE.search(head)
        guid_match = _GUID_IN_BRACES_RE.search(ref.group(1)) if ref else None
        if not guid_match:
            return "", "材质中没有着色器引用"
        guid = guid_match.group(1).lower()
        if guid in BUILTIN_GUIDS:
            return "", "使用的是 Unity 内置着色器"
        self._ensure_shader_index()
        shader_path = self._shader_by_guid.get(guid)
        if shader_path is None:
            self._ensure_package_cache()
            shader_path = self._shader_by_guid.get(guid)
        if shader_path is None:
            return "", "工程中找不到着色器 %s" % guid
        return shader_path, ""

    def shader_name_of_material(self, mat_path):
        """Return (shader_name, error_message). error_message is empty on success."""
        shader_path, error = self.shader_file_of_material(mat_path)
        if error:
            return "", error
        if shader_path not in self._shader_name_by_path:
            self._shader_name_by_path[shader_path] = read_shader_display_name(shader_path)
        name = self._shader_name_by_path[shader_path]
        if not name:
            return "", "无法解析着色器名称：%s" % os.path.basename(shader_path)
        return name, ""

    def _remember_image(self, image_path):
        guid = read_meta_guid(image_path + ".meta")
        if guid and guid not in self._image_guid_cache:
            self._image_guid_cache[guid] = image_path
        return guid

    def resolve_texture_guid(self, guid, hint_dirs=()):
        guid = (guid or "").lower()
        if not guid or guid in BUILTIN_GUIDS:
            return None
        if guid in self._image_guid_cache:
            return self._image_guid_cache[guid]
        for directory in hint_dirs:
            if not directory or not os.path.isdir(directory):
                continue
            try:
                names = os.listdir(directory)
            except OSError:
                continue
            for name in names:
                if name.lower().endswith(_IMAGE_SUFFIXES):
                    if self._remember_image(os.path.join(directory, name)) == guid:
                        return self._image_guid_cache[guid]
        textures = self.texture_index
        if textures is not None:
            path = textures.resolve(guid)
            if path and os.path.isfile(path):
                self._image_guid_cache[guid] = path
                return path
        return None


class PathScan:
    """Walk Assets a few entries at a time so the Blender UI can keep refreshing."""

    def __init__(self, project_root=None, index=None):
        if index is None:
            index = AssetIndex(project_root, build=False)
        self.index = index
        self._stack = [index.assets_dir]
        self._entries = None
        self.files_seen = 0

    def close(self):
        if self._entries is not None:
            self._entries.close()
            self._entries = None

    def step(self, budget=400):
        processed = 0
        while processed < budget:
            if self._entries is None:
                if not self._stack:
                    return True
                directory = self._stack.pop()
                try:
                    self._entries = os.scandir(directory)
                except OSError:
                    continue
            try:
                entry = next(self._entries)
            except StopIteration:
                self.close()
                continue
            except OSError:
                self.close()
                continue
            processed += 1
            self.files_seen += 1
            name = entry.name
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_dir:
                # Unity ignores hidden folders and folders ending with "~".
                if not (name.startswith(".") or name.endswith("~")):
                    self._stack.append(entry.path)
                continue
            lower = name.lower()
            if lower.endswith(PREFAB_EXT):
                self.index.prefabs.setdefault(lower, []).append(entry.path)
            elif lower.endswith(MAT_META_EXT):
                self.index.mat_metas.append(entry.path)
            elif lower.endswith(_SHADER_FILE_SUFFIXES):
                self.index.shader_files.append(entry.path)
            elif lower.endswith(_IMAGE_SUFFIXES):
                self.index.image_files.append(entry.path)
        return not self._stack and self._entries is None


class GuidCache:
    """Persistent guid → asset path map. Refresh only rereads metas that changed."""

    def __init__(self):
        self.by_path = {}
        self.by_guid = {}
        self._paths = []
        self._pos = 0
        self._seen = set()
        self.total = 0
        self._rebuilt = False

    @property
    def pos(self):
        return self._pos

    def resolve(self, guid):
        return self.by_guid.get((guid or "").lower())

    @classmethod
    def load(cls, path):
        index = cls()
        try:
            handle = open(path, "r", encoding="utf-8")
        except OSError:
            return index
        with handle:
            if handle.readline().strip() != "1":
                return cls()
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) != 3:
                    continue
                image_path, mtime_text, guid = parts
                try:
                    mtime = int(mtime_text)
                except ValueError:
                    continue
                index.by_path[os.path.normcase(image_path)] = (mtime, guid.lower(), image_path)
        index._rebuild_guids()
        return index

    def save(self, path):
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("1\n")
            for _mtime, guid, image_path in self.by_path.values():
                handle.write("%s\t%d\t%s\n" % (image_path, _mtime, guid))
        os.replace(temporary, path)

    def start(self, image_paths):
        self._paths = list(image_paths)
        self._pos = 0
        self._seen = set()
        self.total = len(self._paths)
        self._rebuilt = False

    def step(self, budget=250):
        if self._rebuilt:
            return True
        end = min(self._pos + budget, self.total)
        for image_path in self._paths[self._pos:end]:
            key = os.path.normcase(image_path)
            self._seen.add(key)
            meta_path = image_path + ".meta"
            try:
                mtime = os.stat(meta_path).st_mtime_ns
            except OSError:
                self.by_path.pop(key, None)
                continue
            cached = self.by_path.get(key)
            if cached and cached[0] == mtime and cached[1]:
                continue
            guid = read_meta_guid(meta_path)
            if guid:
                self.by_path[key] = (mtime, guid, image_path)
            else:
                self.by_path.pop(key, None)
        self._pos = end
        if self._pos < self.total:
            return False
        stale = [key for key in self.by_path if key not in self._seen]
        for key in stale:
            del self.by_path[key]
        self._rebuild_guids()
        self._rebuilt = True
        return True

    def _rebuild_guids(self):
        guids = {}
        for _mtime, guid, image_path in self.by_path.values():
            if guid:
                guids[guid] = image_path
        self.by_guid = guids


TextureGuidIndex = GuidCache


def template_material_name(shader_name):
    #return TEMPLATE_PREFIX + shader_name  #修改
    return 'ZMD_Lit_Two'


def assigned_material_name(mat_path, shader_name):
    stem = os.path.splitext(os.path.basename(mat_path))[0]
    #return stem + "_" + shader_name  #修改
    return stem


def read_shader_display_name(path):
    """Unity shader menu name, e.g. HGRP/Lit from `Shader "HGRP/Lit"`."""
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            text = f.read(512 * 1024) if path.lower().endswith(".shadergraph") else f.read(8192)
    except OSError:
        return ""
    match = _SHADER_DECL_RE.search(text)
    if match:
        return match.group(1).strip()
    if not path.lower().endswith(".shadergraph"):
        return ""
    graph_path = ""
    found = _GRAPH_PATH_RE.search(text)
    if found:
        graph_path = found.group(1).strip()
    asset = os.path.splitext(os.path.basename(path))[0]
    if not graph_path:
        return asset
    if graph_path == asset or graph_path.endswith("/" + asset):
        return graph_path
    return graph_path + "/" + asset


class TemplateSlotPlan:
    def __init__(self, index, shader_name, template_name, material_name):
        self.index = index
        self.shader_name = shader_name
        self.template_name = template_name
        self.material_name = material_name


class TemplatePlan:
    def __init__(self):
        self.ok = False
        self.message = ""
        self.slots = []


def plan_template_assignment(slots, index, template_names):
    """Decide which Blender material each slot should receive.

    template_names is the set of material names already in the Blender file.
    On failure the plan contains no slots, so the caller leaves the mesh unchanged.
    Empty Unity slots are left untouched. Any other slot without a matching
    template blocks the whole mesh.
    """
    plan = TemplatePlan()
    asset_slots = [slot for slot in slots if slot.kind == SLOT_ASSET and slot.path]
    if not asset_slots:
        plan.message = "没有可赋予的材质槽"
        return plan

    planned = []
    missing = []
    for slot in slots:
        if slot.kind == SLOT_EMPTY:
            continue
        if slot.kind != SLOT_ASSET or not slot.path:
            plan.message = "材质槽 %d 没有对应的 .mat 文件，未修改网格" % slot.index
            return plan
        shader_name, error = index.shader_name_of_material(slot.path)
        if not shader_name:
            label = os.path.basename(slot.path)
            plan.message = "%s：%s，未修改网格" % (label, error or "无法确定着色器")
            return plan
        template_name = template_material_name(shader_name)
        material_name = assigned_material_name(slot.path, shader_name)
        if template_name not in template_names:
            missing.append(template_name)
        else:
            planned.append(TemplateSlotPlan(slot.index, shader_name, template_name, material_name))
    if missing:
        unique = []
        for name in missing:
            if name not in unique:
                unique.append(name)
        plan.message = "没有对应的模板材质：%s。未修改网格" % "、".join(unique)
        return plan
    plan.ok = True
    plan.slots = planned
    plan.message = "将赋予 %d 个材质槽" % len(planned)
    return plan


class MaterialSlot:
    def __init__(self, index, kind, guid="", path=""):
        self.index = index
        self.kind = kind
        self.guid = guid
        self.path = path


class LookupResult:
    def __init__(self, object_name):
        self.object_name = object_name
        self.status = STATUS_ERROR
        self.message = ""
        self.child_name = ""
        self.prefab_name = ""
        self.prefab_path = ""
        self.candidates = []
        self.slots = []
        self.warnings = []


def _split_documents(text):
    """Yield (class_id, file_id, stripped, body) for each Unity YAML document."""
    headers = list(_DOC_HEADER_RE.finditer(text))
    for i, m in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        yield int(m.group(1)), m.group(2), bool(m.group(3)), text[m.end():end]


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].encode("utf-8").decode("unicode_escape")
    return value


def _parse_material_refs(body):
    """Return the m_Materials entries as (file_id, guid) tuples, or None if absent."""
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("  m_Materials:"):
            continue
        if line[len("  m_Materials:"):].strip() == "[]":
            return []
        entries = []
        current = None
        for item in lines[i + 1:]:
            if item.startswith("  - "):
                if current is not None:
                    entries.append(current)
                current = item[4:].strip()
            elif item.startswith("    ") and current is not None:
                current += " " + item.strip()
            else:
                break
        if current is not None:
            entries.append(current)
        refs = []
        for entry in entries:
            m = _REF_RE.search(entry)
            refs.append((m.group(1), (m.group(2) or "").lower()) if m else ("0", ""))
        return refs
    return None


def _find_child_renderer(text, child_name, result):
    gameobjects = []
    renderers = {}
    for class_id, file_id, stripped, body in _split_documents(text):
        if stripped:
            continue
        if class_id == CLASS_GAMEOBJECT:
            m = _NAME_RE.search(body)
            if m:
                gameobjects.append((_unquote(m.group(1)), file_id, body))
        elif class_id in RENDERER_CLASSES:
            renderers[file_id] = body

    matches = [g for g in gameobjects if g[0] == child_name]
    if not matches:
        matches = [g for g in gameobjects if g[0].lower() == child_name.lower()]
    if not matches:
        return None, False
    if len(matches) > 1:
        result.warnings.append("Prefab 中有 %d 个同名子物体，使用第一个" % len(matches))

    _, go_file_id, go_body = matches[0]
    for component_id in _COMPONENT_RE.findall(go_body):
        body = renderers.get(component_id)
        if body is None:
            continue
        owner = _GAMEOBJECT_REF_RE.search(body)
        if owner and owner.group(1) != go_file_id:
            continue
        return body, True
    return None, True


def lookup(object_name, index, prefab_path=None):
    """Resolve the materials of one Blender object. Never raises for expected failures."""
    result = LookupResult(object_name)
    try:
        result.child_name, result.prefab_name = derive_names(object_name)
    except NameRuleError as e:
        result.status = STATUS_NAME_RULE
        result.message = str(e)
        return result

    if prefab_path is None:
        candidates = index.find_prefabs(result.prefab_name)
        if not candidates:
            result.status = STATUS_PREFAB_NOT_FOUND
            result.message = "工程中找不到 %s" % result.prefab_name
            return result
        if len(candidates) > 1:
            result.status = STATUS_AMBIGUOUS
            result.candidates = candidates
            result.message = "找到 %d 个同名 Prefab，请选择" % len(candidates)
            return result
        prefab_path = candidates[0]
    result.prefab_path = prefab_path

    try:
        with open(prefab_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        result.status = STATUS_ERROR
        result.message = "无法读取 Prefab：%s" % e
        return result

    renderer_body, child_found = _find_child_renderer(text, result.child_name, result)
    if not child_found:
        result.status = STATUS_CHILD_NOT_FOUND
        if result.child_name in text:
            result.message = "子物体 %s 位于嵌套 Prefab 实例中，暂不支持" % result.child_name
        else:
            result.message = "Prefab 中没有子物体 %s" % result.child_name
        return result
    if renderer_body is None:
        result.status = STATUS_NO_RENDERER
        result.message = "子物体 %s 上没有 MeshRenderer" % result.child_name
        return result

    refs = _parse_material_refs(renderer_body) or []
    hint_dirs = [os.path.join(os.path.dirname(os.path.dirname(prefab_path)), "Materials")]
    for i, (file_id, guid) in enumerate(refs):
        if file_id == "0":
            result.slots.append(MaterialSlot(i, SLOT_EMPTY))
        elif not guid:
            result.slots.append(MaterialSlot(i, SLOT_LOCAL))
        elif guid in BUILTIN_GUIDS:
            result.slots.append(MaterialSlot(i, SLOT_BUILTIN, guid))
        else:
            path = index.resolve_material_guid(guid, hint_dirs)
            kind = SLOT_ASSET if path else SLOT_MISSING
            result.slots.append(MaterialSlot(i, kind, guid, path or ""))

    result.status = STATUS_OK
    found = sum(1 for s in result.slots if s.kind == SLOT_ASSET)
    result.message = "%d 个材质槽，找到 %d 个材质文件" % (len(result.slots), found)
    return result
