"""Synchronization engine: plan Blender objects, resolve Unity assets, apply."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

from . import assets, material_data, material_sync, template_material, uv_utils


LOD0_NAME_RE = re.compile(r"_lod0(?:_\d+)*(?:\.\d+)?$", re.IGNORECASE)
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
    lookup_name: str
    unity_path: str = ""


@dataclass
class ObjectPlan:
    obj: object
    slots: list[SlotPlan]
    renamed_uvs: int = 0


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
    material_matches: list[str] = field(default_factory=list)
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
            f"UV 通道：{self.uv_count}，材质匹配：{len(self.material_matches)}",
            "",
        ]
        if self.successes:
            lines.append("成功：")
            lines.extend(f"  - {item}" for item in self.successes)
            lines.append("")
        if self.material_matches:
            lines.append("Blender 材质 -> Unity 材质：")
            lines.extend(f"  - {item}" for item in self.material_matches[:80])
            if len(self.material_matches) > 80:
                lines.append(f"  ……另有 {len(self.material_matches) - 80} 个")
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
            raise SyncError(f"模型“{obj.name}”没有可同步的材质槽")
        return [build_object_plan(obj)]

    plans: list[ObjectPlan] = []
    for child in iter_descendants(obj):
        if is_shadow_proxy(child):
            hide_object(child)
            continue
        if is_syncable_mesh(child):
            plans.append(build_object_plan(child))
    if not plans:
        raise SyncError(
            "选中对象及其子层级没有可同步的 Mesh。请先给 Mesh 分配材质。"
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
        plans.append(build_object_plan(obj))
    if not plans:
        raise SyncError(
            "场景中没有可同步的 LOD0 Mesh。\n"
            "对象名称需以 _lod0 结尾，并且已经赋了材质。"
        )
    return plans


def build_object_plan(obj) -> ObjectPlan:
    slots = []
    for slot in obj.material_slots:
        material = getattr(slot, "material", None)
        if material is None:
            continue
        name = str(material.name)
        slots.append(
            SlotPlan(
                slot=slot,
                ref=assets.MaterialRef(),
                source_material=material,
                source_material_name=name,
                lookup_name=material_data.material_lookup_name(name),
            )
        )
    if not slots:
        raise SyncError(f"模型“{obj.name}”没有材质槽")
    renamed = uv_utils.ensure_unity_uv_names(obj)
    return ObjectPlan(
        obj=obj,
        slots=slots,
        renamed_uvs=len(renamed),
    )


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
        self.progress_total = max(1, sum(len(plan.slots) for plan in plans))
        self.finished = False
        self._synced_materials: set[int] = set()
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
            for slot_plan in plan.slots:
                self.current_status = f"按材质名同步：{slot_plan.source_material_name}"
                try:
                    self._apply_slot(plan, slot_plan)
                except Exception as exc:
                    self.report.failure(
                        f"{plan.obj.name} / {slot_plan.source_material_name}：{exc}",
                        material=True,
                    )
                self.completed_steps += 1
                yield

    def _resolve_slot(
        self, plan: ObjectPlan, slot_plan: SlotPlan
    ) -> tuple[assets.MaterialRef, str]:
        """Find the Unity .mat that has the Blender material's name."""
        lookup_name = slot_plan.lookup_name
        paths = self.project.find_material_paths([lookup_name])
        if not paths:
            raise SyncError(
                f"Unity 工程中找不到名为“{lookup_name}”的 .mat 材质。"
                "请确认 Blender 材质名与 Unity 材质文件名一致。"
            )
        relpath = self._choose_material_path(plan, slot_plan, paths)
        ref = self.project.material_ref_for_path(relpath)
        slot_plan.ref = ref
        slot_plan.unity_path = self.project.abs_path(relpath)
        return ref, relpath

    def _choose_material_path(
        self, plan: ObjectPlan, slot_plan: SlotPlan, paths: list[str]
    ) -> str:
        if len(paths) == 1:
            return paths[0]

        tagged = _tagged_unity_path(slot_plan.source_material)
        if tagged:
            for path in paths:
                if _same_relpath(path, tagged):
                    return path

        chosen = paths[0]
        others = "、".join(paths[1:6])
        if len(paths) > 6:
            others += " 等"
        self.report.warning(
            f"{plan.obj.name} / {slot_plan.source_material_name}："
            f"工程中有 {len(paths)} 个同名材质，已选择 {chosen}。"
            + (f" 其他：{others}" if others else "")
        )
        return chosen

    def _apply_slot(self, plan: ObjectPlan, slot_plan: SlotPlan) -> None:
        material = getattr(slot_plan.slot, "material", None)
        if material is None:
            raise SyncError("材质槽没有材质")
        if id(material) in self._synced_materials:
            self.report.skipped_count += 1
            return

        ref, relpath = self._resolve_slot(plan, slot_plan)
        data = self.project.material_data(ref)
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
        self._tag_material(material, ref, slot_plan.unity_path or data.get("path", ""))
        warnings = list(data.get("warnings") or []) + list(result.warnings)
        for warning in warnings:
            self.report.warning(
                f"{plan.obj.name} / {slot_plan.source_material_name}：{warning}"
            )
        self.report.texture_count += len(result.updated_textures)
        self.report.success(
            f"{plan.obj.name} / {slot_plan.source_material_name} -> {relpath}"
        )
        match_line = f"{slot_plan.source_material_name} -> {relpath}"
        if match_line not in self.report.material_matches:
            self.report.material_matches.append(match_line)
        self._synced_materials.add(id(material))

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


def _tagged_unity_path(material) -> str:
    """Return the Unity path saved by an earlier sync, if any."""
    try:
        value = material.get("ums_unity_path")
    except (AttributeError, TypeError):
        return ""
    return str(value or "").strip().replace("\\", "/")


def _same_relpath(left: str, right: str) -> bool:
    return (
        os.path.normcase(os.path.normpath(str(left).replace("/", os.sep)))
        == os.path.normcase(os.path.normpath(str(right).replace("/", os.sep)))
    )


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
    return any(
        getattr(slot, "material", None) is not None
        for slot in getattr(obj, "material_slots", [])
    )


def iter_descendants(obj):
    for child in getattr(obj, "children", []):
        yield child
        yield from iter_descendants(child)
