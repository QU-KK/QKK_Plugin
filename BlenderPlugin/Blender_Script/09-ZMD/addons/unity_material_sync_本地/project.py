"""Unity project discovery, GUID index and on-disk asset resolution.

The add-on never talks to a running Unity editor.  It reads the project's
``.meta`` files to build a GUID -> asset path map, then resolves prefab,
material and texture references from the serialized YAML files.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Iterable

from . import yaml_parser


INDEX_VERSION = 2
SCAN_SCOPE_BRIDGE = "assets_bridge"
SCAN_SCOPE_ALL = "all"
DEFAULT_SCAN_SCOPE = SCAN_SCOPE_BRIDGE
SCAN_SCOPE_LABELS = {
    SCAN_SCOPE_BRIDGE: "Assets + Shader 包",
    SCAN_SCOPE_ALL: "Assets + Packages 全部",
}
IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".psd",
    ".exr", ".hdr", ".dds", ".ktx", ".ktx2", ".webp", ".gif",
}
MODEL_EXTENSIONS = {
    ".fbx", ".obj", ".blend", ".dae", ".3ds", ".max", ".ma", ".mb",
    ".gltf", ".glb", ".dxf", ".ply", ".stl",
}
SHADER_EXTENSIONS = {".shader", ".shadergraph"}
INDEXED_ASSET_EXTENSIONS = IMAGE_EXTENSIONS | SHADER_EXTENSIONS | {
    ".prefab", ".mat",
}
SKIP_DIR_NAMES = {
    ".git", ".svn", ".hg", ".idea", ".vs", "__pycache__",
    "library", "temp", "logs", "obj", "build", "builds",
    "usersettings", "projectsettings", "node_modules",
}
PREFAB_EXTENSION = ".prefab"
MATERIAL_EXTENSION = ".mat"


class ProjectError(RuntimeError):
    """A user-facing Unity project/index problem."""


class IndexCancelled(ProjectError):
    pass


def normalize_project_root(path: str) -> str:
    """Accept a project root, its ``Assets`` folder, or a child of the project."""
    if not path or not str(path).strip():
        raise ProjectError("尚未指定 Unity 工程路径")
    root = os.path.abspath(os.path.expanduser(str(path).strip().strip('"')))
    root = os.path.normpath(root)
    if not os.path.isdir(root):
        raise ProjectError(f"Unity 工程路径不存在：{root}")

    if os.path.basename(root).lower() == "assets":
        candidate = os.path.dirname(root)
        if os.path.isdir(os.path.join(candidate, "Assets")):
            root = candidate

    if os.path.isdir(os.path.join(root, "Assets")):
        return root

    # A folder inside the project was selected: walk up a few levels.
    current = root
    for _ in range(8):
        parent = os.path.dirname(current)
        if parent == current:
            break
        if os.path.isdir(os.path.join(parent, "Assets")):
            if os.path.isdir(os.path.join(parent, "ProjectSettings")) or current != parent:
                return parent
        current = parent

    raise ProjectError(
        f"路径中找不到 Assets 文件夹：{root}\n"
        "请选择 Unity 工程根目录（包含 Assets、ProjectSettings 的那一层）。"
    )


def cache_directory() -> str:
    """Return a writable per-user cache directory for GUID indexes."""
    override = os.environ.get("UNITY_MATERIAL_SYNC_CACHE", "").strip()
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    try:
        import bpy  # type: ignore

        path = bpy.utils.user_resource(
            "CONFIG", path="unity_material_sync", create=True
        )
        if path:
            return path
    except Exception:
        pass
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), ".cache"
    )
    path = os.path.join(base, "unity_material_sync")
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        path = os.path.join(tempfile.gettempdir(), "unity_material_sync")
        os.makedirs(path, exist_ok=True)
        return path


def index_cache_path(root: str, scope: str = DEFAULT_SCAN_SCOPE) -> str:
    scope = normalize_scan_scope(scope)
    digest = hashlib.sha1(
        f"{scope}|{os.path.normcase(root)}".encode("utf-8")
    ).hexdigest()[:20]
    return os.path.join(cache_directory(), f"guid_index_{digest}.json")


def normalize_scan_scope(scope: str) -> str:
    return scope if scope in SCAN_SCOPE_LABELS else DEFAULT_SCAN_SCOPE


@dataclass
class AssetIndex:
    root: str
    built_at: str
    meta_count: int
    guid_to_relpath: dict[str, str]
    conflict_count: int = 0
    scan_roots: list[str] = field(default_factory=list)
    scope: str = DEFAULT_SCAN_SCOPE
    prefabs_by_name: dict[str, list[str]] = field(default_factory=dict)
    materials_by_name: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.prefabs_by_name or self.materials_by_name:
            return
        for relpath in self.guid_to_relpath.values():
            lower = relpath.lower()
            if lower.endswith(PREFAB_EXTENSION):
                name = os.path.basename(relpath)[: -len(PREFAB_EXTENSION)].lower()
                self.prefabs_by_name.setdefault(name, []).append(relpath)
            elif lower.endswith(MATERIAL_EXTENSION):
                name = os.path.basename(relpath)[: -len(MATERIAL_EXTENSION)].lower()
                self.materials_by_name.setdefault(name, []).append(relpath)

    @property
    def asset_count(self) -> int:
        return len(self.guid_to_relpath)

    @property
    def prefab_count(self) -> int:
        return sum(len(paths) for paths in self.prefabs_by_name.values())

    @property
    def material_count(self) -> int:
        return sum(len(paths) for paths in self.materials_by_name.values())

    @property
    def texture_count(self) -> int:
        return sum(
            1 for relpath in self.guid_to_relpath.values()
            if os.path.splitext(relpath)[1].lower() in IMAGE_EXTENSIONS
        )

    def abs_path(self, relpath: str) -> str:
        return os.path.normpath(os.path.join(self.root, relpath))

    def find_guid(self, guid: str) -> str:
        if not guid:
            return ""
        return self.guid_to_relpath.get(str(guid).strip().lower(), "")

    def find_prefabs(self, names: Iterable[str]) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()
        for name in names:
            key = str(name or "").strip().lower()
            if not key:
                continue
            for relpath in self.prefabs_by_name.get(key, []):
                if relpath not in seen:
                    seen.add(relpath)
                    found.append(relpath)
        return sort_prefab_paths(found)

    def find_materials(self, names: Iterable[str]) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()
        for name in names:
            key = str(name or "").strip().lower()
            if not key:
                continue
            for relpath in self.materials_by_name.get(key, []):
                if relpath not in seen:
                    seen.add(relpath)
                    found.append(relpath)
        return found

    def status_text(self) -> str:
        suffix = f"，重复 GUID {self.conflict_count}" if self.conflict_count else ""
        scope_label = SCAN_SCOPE_LABELS.get(self.scope, self.scope)
        return (
            f"索引 {self.asset_count:,} 个资源 / {len(self.prefabs_by_name):,} 个 Prefab"
            f"{suffix}（{scope_label}，{format_index_time(self.built_at)}）"
        )

    def to_dict(self) -> dict:
        return {
            "version": INDEX_VERSION,
            "root": self.root,
            "built_at": self.built_at,
            "meta_count": self.meta_count,
            "conflict_count": self.conflict_count,
            "scan_roots": self.scan_roots,
            "scope": self.scope,
            "guid_to_relpath": self.guid_to_relpath,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AssetIndex":
        if int(data.get("version", 0)) != INDEX_VERSION:
            raise ProjectError("GUID 索引缓存版本已过期，请重新建立索引")
        root = os.path.normpath(str(data.get("root", "")))
        guid_map = data.get("guid_to_relpath")
        if not root or not isinstance(guid_map, dict):
            raise ProjectError("GUID 索引缓存内容无效，请重新建立索引")
        return cls(
            root=root,
            built_at=str(data.get("built_at", "")),
            meta_count=int(data.get("meta_count", len(guid_map))),
            guid_to_relpath=dict(guid_map),
            conflict_count=int(data.get("conflict_count", 0)),
            scan_roots=list(data.get("scan_roots", [])),
            scope=normalize_scan_scope(str(data.get("scope", DEFAULT_SCAN_SCOPE))),
        )


def format_index_time(iso_text: str) -> str:
    if not iso_text:
        return "未知时间"
    try:
        value = datetime.fromisoformat(iso_text)
        return value.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_text


def format_index_time_short(iso_text: str) -> str:
    if not iso_text:
        return "未构建"
    try:
        value = datetime.fromisoformat(iso_text)
        return f"{value.year}.{value.month}.{value.day} {value.hour:02d}:{value.minute:02d}"
    except ValueError:
        return iso_text


def sort_prefab_paths(paths: list[str]) -> list[str]:
    """Prefer project assets over packages and shallower paths over deep ones."""
    def score(relpath: str) -> tuple:
        lower = relpath.lower()
        in_assets = lower.startswith("assets/")
        return (
            0 if in_assets else 1,
            0 if "_lod" not in os.path.basename(lower) else 1,
            len(relpath.split("/")),
            len(relpath),
            lower,
        )
    return sorted(paths, key=score)


def _collect_meta_files(
    directory: str,
    shader_only: bool = False,
    cancel: Callable[[], bool] | None = None,
) -> list[str]:
    """Collect relevant .meta files under one scan root.

    Bridge scope only reads prefab/material/shader/image metas from Assets,
    and shader metas from Packages / Library/PackageCache.
    """
    if not os.path.isdir(directory):
        return []
    meta_files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(directory):
        if cancel and cancel():
            raise IndexCancelled("已取消建立索引")
        dirnames[:] = sorted(
            name for name in dirnames
            if name.lower() not in SKIP_DIR_NAMES
            and not name.startswith(".")
            and not name.endswith("~")
        )
        for filename in sorted(filenames):
            if not filename.lower().endswith(".meta"):
                continue
            asset_path = os.path.join(dirpath, filename)[:-5]
            extension = os.path.splitext(asset_path)[1].lower()
            if shader_only:
                if extension not in SHADER_EXTENSIONS:
                    continue
            elif extension not in INDEXED_ASSET_EXTENSIONS:
                continue
            meta_files.append(asset_path + ".meta")
    return meta_files


def build_index(
    root: str,
    progress: Callable[[str, int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    scope: str = DEFAULT_SCAN_SCOPE,
) -> AssetIndex:
    """Walk the configured Unity scope and index relevant asset GUIDs.

    ``assets_bridge`` matches unity_material_bridge's scope:
      - Assets: prefab, .mat, shader, images
      - Packages / Library/PackageCache: shader only
    ``all`` indexes the same asset types under Assets and Packages.
    """
    scope = normalize_scan_scope(scope)
    root = normalize_project_root(root)
    assets_dir = os.path.join(root, "Assets")
    if not os.path.isdir(assets_dir):
        raise ProjectError(f"Unity 工程中没有 Assets 文件夹：{root}")

    targets: list[tuple[str, bool]] = [(assets_dir, False)]
    packages_dir = os.path.join(root, "Packages")
    if scope == SCAN_SCOPE_BRIDGE:
        if os.path.isdir(packages_dir):
            targets.append((packages_dir, True))
        package_cache = os.path.join(root, "Library", "PackageCache")
        if os.path.isdir(package_cache):
            targets.append((package_cache, True))
    elif os.path.isdir(packages_dir):
        targets.append((packages_dir, False))

    scan_roots = [directory for directory, _shader_only in targets]
    if progress:
        progress("scan", 0, 0)
    meta_files: list[str] = []
    for directory, shader_only in targets:
        meta_files.extend(
            _collect_meta_files(directory, shader_only=shader_only, cancel=cancel)
        )

    total = len(meta_files)
    guid_to_relpath: dict[str, str] = {}
    conflicts = 0
    for current, meta_path in enumerate(meta_files, 1):
        if cancel and cancel():
            raise IndexCancelled("已取消建立索引")
        guid = yaml_parser.read_meta_guid(meta_path)
        asset_path = meta_path[:-5]
        if guid and os.path.isfile(asset_path):
            relpath = os.path.relpath(asset_path, root).replace("\\", "/")
            if guid in guid_to_relpath:
                conflicts += 1
            else:
                guid_to_relpath[guid] = relpath
        if progress and (current == total or current % 200 == 0):
            progress("parse", current, total)

    built_at = datetime.now().astimezone().isoformat(timespec="seconds")
    return AssetIndex(
        root=root,
        built_at=built_at,
        meta_count=total,
        guid_to_relpath=guid_to_relpath,
        conflict_count=conflicts,
        scan_roots=[os.path.relpath(path, root).replace("\\", "/") for path in scan_roots],
        scope=scope,
    )


def save_index(index: AssetIndex, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", delete=False, dir=os.path.dirname(path),
        prefix="guid_index_", suffix=".tmp",
    )
    try:
        json.dump(index.to_dict(), handle, ensure_ascii=False, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        os.replace(handle.name, path)
    except Exception:
        handle.close()
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def load_index(
    path: str, expected_root: str = "", expected_scope: str = ""
) -> AssetIndex:
    if not os.path.isfile(path):
        raise ProjectError("尚未建立 GUID 索引，请先点击“建立/刷新索引”")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectError(f"无法读取 GUID 索引缓存：{exc}") from exc
    index = AssetIndex.from_dict(data)
    if expected_root and os.path.normcase(index.root) != os.path.normcase(expected_root):
        raise ProjectError("GUID 索引缓存与当前工程不匹配，请重新建立索引")
    if expected_scope and index.scope != normalize_scan_scope(expected_scope):
        raise ProjectError("GUID 索引缓存与当前扫描范围不匹配，请重新建立索引")
    return index


_INDEX_CACHE: dict[str, AssetIndex] = {}


def set_cached_index(index: AssetIndex) -> None:
    _INDEX_CACHE[os.path.normcase(index.root)] = index


def peek_cached_index(root: str, scope: str = "") -> AssetIndex | None:
    index = _INDEX_CACHE.get(os.path.normcase(os.path.normpath(root)))
    if index is None:
        return None
    if scope:
        actual_scope = getattr(index, "scope", "")
        if actual_scope != normalize_scan_scope(scope):
            return None
    return index


def clear_cached_index(root: str = "") -> None:
    if not root:
        _INDEX_CACHE.clear()
        return
    _INDEX_CACHE.pop(os.path.normcase(os.path.normpath(root)), None)


class UnityProject:
    """Read-only view of a Unity project used during one synchronization."""

    def __init__(self, root: str, scan_scope: str = DEFAULT_SCAN_SCOPE):
        self.root = normalize_project_root(root)
        self.scan_scope = normalize_scan_scope(scan_scope)
        self.assets_dir = os.path.join(self.root, "Assets")
        self.packages_dir = os.path.join(self.root, "Packages")
        self.index: AssetIndex | None = None
        self.index_path = index_cache_path(self.root, self.scan_scope)
        self._prefab_models: dict[str, object] = {}
        self._prefab_loading: set[str] = set()
        self._materials: dict[str, object] = {}
        self._material_data: dict[str, dict] = {}
        self._shader_names: dict[str, str] = {}
        self._texture_meta: dict[str, dict] = {}

    # -- index ---------------------------------------------------------
    def ensure_index(self, load_cache: bool = True) -> AssetIndex:
        if self.index is not None:
            return self.index
        cached = peek_cached_index(self.root, self.scan_scope)
        if cached is not None:
            self.index = cached
            return cached
        if load_cache and os.path.isfile(self.index_path):
            cached = load_index(self.index_path, self.root, self.scan_scope)
            set_cached_index(cached)
            self.index = cached
            return cached
        raise ProjectError("尚未建立 GUID 索引，请先点击“建立/刷新索引”")

    def set_index(self, index: AssetIndex) -> None:
        if os.path.normcase(index.root) != os.path.normcase(self.root):
            raise ProjectError("索引与当前工程不匹配")
        if index.scope != self.scan_scope:
            raise ProjectError("索引与当前扫描范围不匹配，请重新建立索引")
        self.index = index
        set_cached_index(index)

    # -- paths ---------------------------------------------------------
    def abs_path(self, relpath: str) -> str:
        return os.path.normpath(os.path.join(self.root, relpath))

    def relpath(self, path: str) -> str:
        return os.path.relpath(path, self.root).replace("\\", "/")

    def resolve_guid(self, guid: str) -> str:
        index = self.ensure_index()
        relpath = index.find_guid(guid)
        return self.abs_path(relpath) if relpath else ""

    def find_prefab_paths(self, candidates: Iterable[str]) -> list[str]:
        index = self.ensure_index()
        return index.find_prefabs(candidates)

    # -- prefabs -------------------------------------------------------
    def prefab_model(self, path: str):
        from . import assets

        if not os.path.isabs(path):
            path = self.abs_path(path)
        key = os.path.normcase(os.path.abspath(path))
        cached = self._prefab_models.get(key)
        if cached is not None:
            return cached
        model = assets.load_prefab_model(self, path)
        self._prefab_models[key] = model
        return model

    # -- materials -----------------------------------------------------
    def material_asset(self, ref):
        from . import assets

        key = f"{ref.guid}:{ref.file_id}"
        cached = self._materials.get(key)
        if cached is not None:
            return cached
        material = assets.load_material_asset(self, ref)
        self._materials[key] = material
        return material

    def material_data(self, ref) -> dict:
        from . import assets

        key = f"{ref.guid}:{ref.file_id}"
        cached = self._material_data.get(key)
        if cached is not None:
            return cached
        material = self.material_asset(ref)
        data = assets.build_material_data(material, self)
        self._material_data[key] = data
        return data

    # -- shaders -------------------------------------------------------
    def shader_name(self, ref) -> str:
        if ref is None:
            return ""
        key = f"{ref.guid}:{ref.file_id}"
        if key in self._shader_names:
            return self._shader_names[key]
        path = self.resolve_guid(ref.guid) if ref.guid else ""
        name = ""
        if path and os.path.isfile(path):
            if path.lower().endswith(".shader"):
                name = read_shader_name(path)
            else:
                name = os.path.splitext(os.path.basename(path))[0]
        self._shader_names[key] = name
        return name

    # -- texture importer settings ------------------------------------
    def texture_meta(self, texture_path: str) -> dict:
        key = os.path.normcase(os.path.abspath(texture_path))
        cached = self._texture_meta.get(key)
        if cached is not None:
            return cached
        meta_path = key + ".meta"
        data: dict = {}
        if os.path.isfile(meta_path):
            try:
                meta = yaml_parser.parse_meta(meta_path)
                importer = meta.get("TextureImporter")
                if isinstance(importer, dict):
                    mipmaps = importer.get("mipmaps") if isinstance(
                        importer.get("mipmaps"), dict
                    ) else {}
                    bumpmap = importer.get("bumpmap") if isinstance(
                        importer.get("bumpmap"), dict
                    ) else {}
                    data = {
                        "texture_type": string_or_empty(importer.get("textureType")),
                        "srgb": bool(int_or_default(mipmaps.get("sRGBTexture"), 1)),
                        "linear": bool(int_or_default(mipmaps.get("linearTexture"), 0)),
                        "flip_green": bool(int_or_default(bumpmap.get("flipGreenChannel"), 0)),
                        "alpha_transparency": bool(
                            int_or_default(importer.get("alphaIsTransparency"), 0)
                        ),
                    }
            except Exception:
                data = {}
        self._texture_meta[key] = data
        return data


def read_shader_name(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
            text = handle.read(8192)
    except OSError:
        return ""
    match = re.search(r'\bShader\s+"([^"]+)"', text)
    return match.group(1).strip() if match else ""


def int_or_default(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def string_or_empty(value) -> str:
    return "" if value is None else str(value)


def is_image_path(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTENSIONS


def is_model_path(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in MODEL_EXTENSIONS
