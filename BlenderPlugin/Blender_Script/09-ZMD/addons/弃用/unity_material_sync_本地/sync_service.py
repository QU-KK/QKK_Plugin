"""Synchronization engine: plan Blender objects, resolve Unity assets, apply."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

from . import assets, material_data, material_sync, template_material, uv_utils


LOD0_NAME_RE = re.compile(r"_lod0(?:_\d+)*(?:\.\d+)?$", re.IGNORECASE)
LOD_NAME_RE = re.compile(r"_lod\d+$", re.IGNORECASE)
NON_COLOR_SLOTS = {"nro", "mask", "macro_normal", "detail"}
REPORT_TEXT_NAME = "Unity材质同步报告"


class SyncError(RuntimeError):
    """A user-facing synchronization error."""


@dataclass
class SlotPlan:
    slot: object
    ref: assets.MaterialRef
    source_material: object
    source_material_name: str
    target_name: str


@dataclass
class ObjectPlan:
    obj: object
    prefab_names: list[str]
    slots: list[SlotPlan]
    renamed_uvs: int = 0
    prefab_path: str = ""
    renderer: assets.RendererEntry | None = None


@dataclass
class SyncReport:
    scope: str = "选中对象"
    started_at: datetime = field(default_factory=datetime.now)
    target_count: int = 0
    success_count: int = 0
    skipped_count: int = 0
    object_failure_count: int = 0
    material_failure_count: int = 0
    texture_count: int = 0
    uv_count: int = 0
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    successes: list[str] = field(default_factory=list)
    prefabs: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    finished_at: datetime | None = None

    def warning(self, message: str) -> None:
        if message and message not in self.warnings:
            self.warnings.append(message)

    def failure(self, message: str, material: bool = False) -> None:
        if material:
            self.material_failure_count += 1
        else:
            self.object_failure_count += 1
        if message and message not in self.failures:
            self.failures.append(message)

    def success(self, message: str) -> None:
        self.success_count += 1
        if message and message not in self.successes:
            self.successes.append(message)

    @property
    def failed_count(self) -> int:
        return self.object_failure_count + self.material_failure_count

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    def finish(self) -> None:
        self.finished_at = datetime.now()

    @property
    def elapsed_text(self) -> str:
        end = self.finished_at or datetime.now()
        seconds = max(0.0, (end - self.started_at).total_seconds())
        if seconds < 60:
            return f"{seconds:.1f} 秒"
        return f"{int(seconds // 60)} 分 {int(seconds % 60)} 秒"

    def summary(self) -> str:
        parts = [
            f"{self.scope}：成功 {self.success_count} 个材质",
        ]
        if self.skipped_count:
            parts.append(f"复用 {self.skipped_count} 个")
        if self.failed_count:
            parts.append(f"失败 {self.failed_count} 个")
        if self.warning_count:
            parts.append(f"警告 {self.warning_count} 条")
        if self.uv_count:
            parts.append(f"规范 {self.uv_count} 个 UV 通道")
        parts.append(f"用时 {self.elapsed_text}")
        return "，".join(parts)

    def text(self) -> str:
        lines = [
            "Unity 材质同步报告",
            "=" * 48,
            f"范围：{self.scope}",
            f"工程：{self.projects[0] if self.projects else ''}",
            f"开始：{self.started_at:%Y-%m-%d %H:%M:%S}",
            f"结束：{self.finished_at:%Y-%m-%d %H:%M:%S}" if self.finished_at else "结束：未完成",
            f"对象：{self.target_count}，成功材质：{self.success_count}，复用：{self.skipped_count}",
            f"失败：{self.failed_count}，警告：{self.warning_count}，更新贴图：{self.texture_count}",
            f"UV 通道：{self.uv_count}，Prefab：{len(self.prefabs)}",
            "",
        ]
        if self.successes:
            lines.append("成功：")
            lines.extend(f"  - {item}" for item in self.successes)
            lines.append("")
        if self.prefabs:
            lines.append("对象 / Prefab：")
            lines.extend(f"  - {item}" for item in self.prefabs[:80])
            if len(self.prefabs) > 80:
                lines.append(f"  ……另有 {len(self.prefabs) - 80} 个")
            lines.append("")
        if self.failures:
            lines.append("失败：")
            lines.extend(f"  - {item}" for item in self.failures)
            lines.append("")
        if self.warnings:
            lines.append("警告：")
            lines.extend(f"  - {item}" for item in self.warnings)
            lines.append("")
        return "\n".join(lines)


def build_selected_plans(context) -> list[ObjectPlan]:
    obj = getattr(context, "object", None)
    if obj is None:
        raise SyncError("请先选择一个 Mesh 模型或包含 Mesh 的父级对象")
    if getattr(obj, "type", None) == "MESH":
        if is_shadow_proxy(obj):
            hide_object(obj)
            raise SyncError("选中的是 _shadowProxy 阴影代理模型，已隐藏并跳过")
        if not is_syncable_mesh(obj):
            raise SyncError(
                f"模型“{obj.name}”不能同步：名称需以 _lod数字 结尾（例如 _lod0），"
                "并且至少有一个材质槽"
            )
        return [build_object_plan(obj, ())]

    plans: list[ObjectPlan] = []
    for child, ancestors in iter_descendants_with_ancestors(obj):
        if is_shadow_proxy(child):
            hide_object(child)
            continue
        if is_syncable_mesh(child):
            plans.append(build_object_plan(child, ancestors))
    if not plans:
        raise SyncError(
            "选中对象及其子层级没有可同步的 Mesh。\n"
            "Mesh 名称需以 _lod数字 结尾，并且已经赋了材质。"
        )
    return plans


def build_scene_plans(context) -> list[ObjectPlan]:
    scene = getattr(context, "scene", None)
    if scene is None:
        raise SyncError("当前没有可用场景")
    plans: list[ObjectPlan] = []
    for obj in scene.objects:
        if getattr(obj, "type", None) != "MESH":
            continue
        if is_shadow_proxy(obj):
            continue
        if not LOD0_NAME_RE.search(clean_object_name(obj.name)):
            continue
        if not is_syncable_mesh(obj):
            continue
        plans.append(build_object_plan(obj, ancestor_chain(obj)))
    if not plans:
        raise SyncError(
            "场景中没有可同步的 LOD0 Mesh。\n"
            "对象名称需以 _lod0 结尾，并且已经赋了材质。"
        )
    return plans


def build_object_plan(obj, ancestors) -> ObjectPlan:
    slots = []
    for slot in obj.material_slots:
        material = getattr(slot, "material", None)
        if material is None:
            continue
        slots.append(
            SlotPlan(
                slot=slot,
                ref=assets.MaterialRef(),
                source_material=material,
                source_material_name=str(material.name),
                target_name=material_data.BLENDER_DUPLICATE_SUFFIX_RE.sub(
                    "", str(material.name)
                ),
            )
        )
    if not slots:
        raise SyncError(f"模型“{obj.name}”没有材质槽")
    prefab_names = prefab_names_for_object(obj, ancestors)
    renamed = uv_utils.ensure_unity_uv_names(obj)
    return ObjectPlan(
        obj=obj,
        prefab_names=prefab_names,
        slots=slots,
        renamed_uvs=len(renamed),
    )


def prefab_names_for_object(obj, ancestors=()) -> list[str]:
    names: list[str] = []
    for ancestor in reversed(list(ancestors)):
        name = clean_object_name(getattr(ancestor, "name", ""))
        if name.startswith("P_") and name not in names:
            names.append(name)
            break
    derived = material_data.prefab_name_from_model_name(
        clean_object_name(getattr(obj, "name", ""))
    )
    for name in material_data.prefab_name_query_candidates(derived):
        if name and name not in names:
            names.append(name)
    return names


class SyncSession:
    def __init__(self, context, project, plans: list[ObjectPlan], report: SyncReport):
        self.context = context
        self.project = project
        self.plans = plans
        self.report = report
        self.report.scope = report.scope
        self.report.projects = [project.root]
        self.report.target_count = len(plans)
        self.report.uv_count = sum(plan.renamed_uvs for plan in plans)
        self.current_status = "准备同步"
        self.current_object = ""
        self.completed_steps = 0
        self.progress_total = max(1, sum(len(plan.slots) + 1 for plan in plans))
        self.finished = False
        self._prefab_cache: dict[str, assets.PrefabModel] = {}
        self._material_refs: dict[int, str] = {}
        self._image_cache: dict[tuple[str, str], object] = {}
        self._template_material = None
        self._steps = self._iter_steps()

    # -- iteration -----------------------------------------------------
    def advance(self, budget: float = 0.15) -> None:
        if self.finished:
            return
        deadline = time.perf_counter() + budget
        try:
            while time.perf_counter() < deadline:
                next(self._steps)
        except StopIteration:
            self._finish()

    def run_all(self) -> None:
        if self.finished:
            return
        try:
            while True:
                next(self._steps)
        except StopIteration:
            self._finish()

    def _iter_steps(self):
        for plan in self.plans:
            self.current_object = plan.obj.name
            self.current_status = f"解析 Prefab：{plan.prefab_names[0] if plan.prefab_names else plan.obj.name}"
            try:
                self._prepare_plan(plan)
            except Exception as exc:
                message = f"{plan.obj.name}：{exc}"
                self.report.failure(message)
                self.completed_steps += 1
                yield
                continue
            self.completed_steps += 1
            yield

            for slot_plan in plan.slots:
                self.current_status = f"同步材质：{slot_plan.source_material_name}"
                try:
                    self._apply_slot(plan, slot_plan)
                except Exception as exc:
                    self.report.failure(
                        f"{plan.obj.name} / {slot_plan.source_material_name}：{exc}",
                        material=True,
                    )
                self.completed_steps += 1
                yield

    def _prepare_plan(self, plan: ObjectPlan) -> None:
        if not plan.prefab_names:
            raise SyncError("无法从模型名推导 Prefab 名称")
        paths: list[str] = []
        for candidate in plan.prefab_names:
            paths = self.project.find_prefab_paths([candidate])
            if paths:
                break
        if not paths:
            tried = "、".join(plan.prefab_names)
            raise SyncError(
                f"工程中找不到 Prefab（已尝试：{tried}）。"
                "请确认工程路径正确，或模型/父级名称符合命名规则。"
            )
        path = self._choose_prefab(paths)
        if not os.path.isabs(path):
            path = self.project.abs_path(path)
        plan.prefab_path = path
        model = self._prefab_cache.get(path)
        if model is None:
            model = self.project.prefab_model(path)
            self._prefab_cache[path] = model
        for warning in model.warnings:
            self.report.warning(f"{plan.obj.name}：{warning}")
        entry = assets.select_renderer(model, plan.obj.name, len(plan.slots))
        plan.renderer = entry
        prefab_line = f"{plan.obj.name} -> {self.project.relpath(path)}"
        if prefab_line not in self.report.prefabs:
            self.report.prefabs.append(prefab_line)
        self._map_material_refs(plan, entry)

    def _choose_prefab(self, paths: list[str]) -> str:
        if len(paths) == 1:
            return paths[0]
        lower_names = {os.path.basename(path).lower() for path in paths}
        if len(lower_names) == 1:
            preferred = [path for path in paths if path.lower().startswith("assets/")]
            chosen = (preferred or paths)[0]
            others = "、".join(
                os.path.basename(path) for path in paths if path != chosen
            )
            self.report.warning(
                f"工程中有 {len(paths)} 个同名 Prefab，已选择 {chosen}。"
                + (f" 其他：{others}" if others else "")
            )
            return chosen
        raise SyncError(
            "匹配到多个不同路径的 Prefab，无法确定使用哪一个："
            + "、".join(paths[:6])
        )

    def _map_material_refs(self, plan: ObjectPlan, entry: assets.RendererEntry) -> None:
        refs = list(entry.materials)
        slots = plan.slots
        if len(refs) == len(slots):
            for slot_plan, ref in zip(slots, refs):
                slot_plan.ref = ref or assets.MaterialRef()
                if not slot_plan.ref:
                    raise SyncError(
                        f"Prefab 中槽位 {slot_plan.source_material_name} 的材质引用为空"
                    )
            return

        # Slot counts differ: fall back to matching by material name.
        matched: dict[int, assets.MaterialRef] = {}
        used: set[int] = set()
        materials = []
        for index, ref in enumerate(refs):
            if not ref:
                materials.append((index, None))
                continue
            try:
                asset = self.project.material_asset(ref)
                materials.append((index, asset))
            except Exception:
                materials.append((index, None))
        for slot_index, slot_plan in enumerate(slots):
            expected = material_data.material_match_name(slot_plan.source_material_name)
            candidates = [
                index for index, asset in materials
                if index not in used and asset is not None
                and material_data.material_match_name(asset.name) == expected
            ]
            if len(candidates) == 1:
                used.add(candidates[0])
                matched[slot_index] = refs[candidates[0]]  # type: ignore[assignment]
        if len(matched) != len(slots):
            raise SyncError(
                f"Prefab 材质槽数量（{len(refs)}）与 Blender 材质槽数量（{len(slots)}）"
                "不一致，且无法按材质名一一匹配"
            )
        for index, slot_plan in enumerate(slots):
            slot_plan.ref = matched[index]

    def _apply_slot(self, plan: ObjectPlan, slot_plan: SlotPlan) -> None:
        material, skip = self._material_for_slot(slot_plan)
        if skip:
            self.report.skipped_count += 1
            return
        data = self.project.material_data(slot_plan.ref)
        shader = str(data.get("shader") or "")
        if shader not in material_data.SUPPORTED_SHADERS:
            if shader:
                self.report.warning(
                    f"{plan.obj.name} / {slot_plan.source_material_name}："
                    f"Shader“{shader}”不在模板的完整映射列表（"
                    + "、".join(sorted(material_data.SUPPORTED_SHADERS))
                    + "）中，已按通用属性尽力同步"
                )
            else:
                self.report.warning(
                    f"{plan.obj.name} / {slot_plan.source_material_name}："
                    "无法解析 Shader 名称，已按通用属性尽力同步"
                )
        template_material.ensure_template_material_for_slot(
            slot_plan.slot, material_loader=self._template_loader
        )
        result = material_sync.apply_material_data(
            material, data, self._image_loader
        )
        target_name = str(data.get("name") or "").strip()
        if target_name:
            _rename_material(material, target_name)
        self._tag_material(material, slot_plan.ref, data.get("path", ""))
        for warning in result.warnings:
            self.report.warning(
                f"{plan.obj.name} / {slot_plan.source_material_name}：{warning}"
            )
        self.report.texture_count += len(result.updated_textures)
        self.report.success(
            f"{plan.obj.name} / {slot_plan.source_material_name} -> {material.name}"
        )
        slot_plan.target_name = material.name
        self._material_refs[id(material)] = slot_plan.ref.key

    def _material_for_slot(self, slot_plan: SlotPlan):
        slot = slot_plan.slot
        material = getattr(slot, "material", None)
        if material is None:
            raise SyncError("材质槽没有材质")
        ref_key = slot_plan.ref.key
        previous = self._material_refs.get(id(material))
        if previous == ref_key:
            return material, True
        if previous is not None and previous != ref_key:
            # The same material datablock is reused by two slots that need
            # different Unity materials.  Give the second slot its own copy.
            copied = material.copy()
            copied.name = material.name
            slot.material = copied
            material = copied
        return material, False

    def _tag_material(self, material, ref: assets.MaterialRef, path: str) -> None:
        try:
            material["ums_unity_guid"] = ref.guid
            material["ums_unity_file_id"] = ref.file_id
            material["ums_unity_path"] = self.project.relpath(path) if path else ""
        except (TypeError, AttributeError):
            pass

    def _template_loader(self):
        if self._template_material is None:
            loaded = template_material.load_template_material()
            loaded.use_fake_user = True
            self._template_material = loaded
        return self._template_material

    def _image_loader(self, path: str, slot_name: str):
        import bpy

        color_space = _preferred_color_space(self.project, path, slot_name)
        key = (os.path.normcase(os.path.abspath(path)), color_space)
        cached = self._image_cache.get(key)
        if cached is not None:
            return cached
        normalized = os.path.normcase(os.path.abspath(path))
        for image in bpy.data.images:
            if not image.filepath or image.packed_file:
                continue
            try:
                image_path = os.path.normcase(
                    os.path.abspath(bpy.path.abspath(image.filepath, library=image.library))
                )
            except Exception:
                continue
            if image_path == normalized and image.colorspace_settings.name == color_space:
                self._image_cache[key] = image
                return image
        image = bpy.data.images.load(path, check_existing=False)
        try:
            image.colorspace_settings.name = color_space
        except (TypeError, ValueError):
            pass
        if hasattr(image, "alpha_mode"):
            try:
                image.alpha_mode = "CHANNEL_PACKED"
            except (TypeError, AttributeError):
                pass
        try:
            width, height = image.size
            if not width or not height:
                raise SyncError("图片尺寸为 0")
            # Blender loads pixels lazily; touching a pixel validates the file.
            _ = image.pixels[0]
        except SyncError:
            bpy.data.images.remove(image)
            raise
        except Exception as exc:
            bpy.data.images.remove(image)
            raise SyncError(f"无法解码贴图：{path}（{exc}）") from exc
        self._image_cache[key] = image
        return image

    # -- finish --------------------------------------------------------
    def _finish(self) -> None:
        if self.finished:
            return
        self.finished = True
        self.report.finish()
        self._write_report_text()
        self.cleanup()
        self.current_status = "同步完成"

    def cleanup(self) -> None:
        """Drop the temporary template material appended for this session."""
        material = self._template_material
        self._template_material = None
        if material is None:
            return
        import bpy

        try:
            material.use_fake_user = False
            if material.users == 0:
                bpy.data.materials.remove(material)
        except (ReferenceError, RuntimeError):
            pass

    def _write_report_text(self) -> None:
        import bpy

        text = bpy.data.texts.get(REPORT_TEXT_NAME)
        if text is None:
            text = bpy.data.texts.new(REPORT_TEXT_NAME)
        text.clear()
        text.write(self.report.text())
        text.use_fake_user = True


def _preferred_color_space(project, path: str, slot_name: str) -> str:
    if slot_name in NON_COLOR_SLOTS:
        return "Non-Color"
    settings = project.texture_meta(path)
    if settings.get("texture_type") == "1" or settings.get("linear"):
        return "Non-Color"
    if settings.get("srgb") is False:
        return "Non-Color"
    return "sRGB"


def _rename_material(material, target_name: str) -> None:
    import bpy

    target_name = str(target_name).strip() or "Unity_Material"
    if material.name == target_name:
        return
    existing = bpy.data.materials.get(target_name)
    if existing is not None and existing is not material:
        # Never rename a material that came from an earlier sync: another
        # object may already use it.  Give the newer one a numeric suffix.
        if existing.get("ums_unity_guid"):
            material.name = _unique_material_name(target_name, material)
            return
        existing.name = _unique_material_name(f"{target_name} [旧]")
    material.name = _unique_material_name(target_name, material)


def _unique_material_name(base: str, ignore=None) -> str:
    import bpy

    candidate = base
    index = 1
    while True:
        existing = bpy.data.materials.get(candidate)
        if existing is None or existing is ignore:
            return candidate
        candidate = f"{base}.{index:03d}"
        index += 1


def is_shadow_proxy(obj) -> bool:
    return clean_object_name(getattr(obj, "name", "")).lower().endswith("_shadowproxy")


def clean_object_name(name) -> str:
    value = str(name or "")
    value = material_data.BLENDER_DUPLICATE_SUFFIX_RE.sub("", value)
    value = re.sub(r"__\d+_$", "", value)
    return value


def hide_object(obj) -> None:
    if hasattr(obj, "hide_viewport"):
        obj.hide_viewport = True
    if hasattr(obj, "hide_render"):
        obj.hide_render = True
    hide_set = getattr(obj, "hide_set", None)
    if callable(hide_set):
        try:
            hide_set(True)
        except RuntimeError:
            pass


def is_syncable_mesh(obj) -> bool:
    if getattr(obj, "type", None) != "MESH":
        return False
    if not LOD_NAME_RE.search(clean_object_name(getattr(obj, "name", ""))):
        return False
    return any(
        getattr(slot, "material", None) is not None
        for slot in getattr(obj, "material_slots", [])
    )


def iter_descendants_with_ancestors(obj, ancestors=()):
    for child in getattr(obj, "children", []):
        child_ancestors = ancestors + (obj,)
        yield child, child_ancestors
        yield from iter_descendants_with_ancestors(child, child_ancestors)


def ancestor_chain(obj) -> tuple:
    ancestors = []
    parent = getattr(obj, "parent", None)
    while parent is not None:
        ancestors.append(parent)
        parent = getattr(parent, "parent", None)
    ancestors.reverse()
    return tuple(ancestors)
