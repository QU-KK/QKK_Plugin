"""Blender operators for indexing and synchronizing Unity materials."""

from __future__ import annotations

import queue
import threading
import traceback

import bpy
from bpy.props import StringProperty

from . import project as project_module
from . import sync_service
from .material_data import material_lookup_name
from .preferences import current_scan_scope
from .sync_service import REPORT_TEXT_NAME, SyncReport, SyncSession


_INDEX_BUILD_ACTIVE = False


def _settings(context):
    return context.scene.ums_settings


def _project_root(context) -> str:
    return bpy.path.abspath(_settings(context).project_root)


def _ensure_project(context, update_status: bool = True):
    root = project_module.normalize_project_root(_project_root(context))
    scope = current_scan_scope(context)
    unity_project = project_module.UnityProject(root, scan_scope=scope)
    index = unity_project.ensure_index()
    if update_status:
        settings = _settings(context)
        settings.index_status = index.status_text()
        settings.index_scope = index.scope
    return unity_project


def _set_status(context, text: str) -> None:
    workspace = getattr(context, "workspace", None)
    if workspace and hasattr(workspace, "status_text_set"):
        workspace.status_text_set(text)


def _clear_status(context) -> None:
    workspace = getattr(context, "workspace", None)
    if workspace and hasattr(workspace, "status_text_set"):
        workspace.status_text_set(None)


def _popup(context, title: str, lines: list[str], icon: str = "INFO") -> None:
    window_manager = getattr(context, "window_manager", None)
    if not window_manager or not hasattr(window_manager, "popup_menu"):
        return

    def draw(self, _context):
        for line in lines:
            self.layout.label(text=line)

    window_manager.popup_menu(draw, title=title, icon=icon)


def _result_lines(report: SyncReport) -> list[str]:
    lines = [report.summary()]
    if report.failures:
        lines.append("失败：")
        lines.extend(report.failures[:3])
        if len(report.failures) > 3:
            lines.append(f"……另有 {len(report.failures) - 3} 条失败，详见报告")
    if report.warnings:
        lines.append(f"警告 {len(report.warnings)} 条，详见报告")
    lines.append(f"完整报告：文本块“{REPORT_TEXT_NAME}”")
    return lines


def _apply_report_to_settings(context, report: SyncReport) -> None:
    settings = _settings(context)
    settings.last_summary = report.summary()
    settings.last_success = report.success_count
    settings.last_failed = report.failed_count
    settings.last_warnings = report.warning_count
    settings.last_time = (
        report.finished_at or report.started_at
    ).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# GUID index
# ---------------------------------------------------------------------------

class UMS_OT_rebuild_index(bpy.types.Operator):
    bl_idname = "ums.rebuild_index"
    bl_label = "建立/刷新 GUID 索引"
    bl_description = "按当前扫描范围（Assets / Shader 包）建立 GUID 索引"

    _timer = None
    _thread = None
    _events = None
    _cancel = None
    _root = ""
    _cache_path = ""
    _scope = project_module.DEFAULT_SCAN_SCOPE
    _cancelled = False
    _done = False

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        return True

    def invoke(self, context, event):
        global _INDEX_BUILD_ACTIVE
        if _INDEX_BUILD_ACTIVE:
            self.report({"ERROR"}, "已有索引任务正在运行")
            return {"CANCELLED"}
        try:
            root = project_module.normalize_project_root(_project_root(context))
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        scope = current_scan_scope(context)
        try:
            cache_path = project_module.index_cache_path(root, scope)
        except Exception:
            cache_path = ""
        self._root = root
        self._cache_path = cache_path
        self._scope = scope
        self._cancelled = False
        self._done = False
        self._events = queue.Queue()
        self._cancel = threading.Event()
        self._thread = threading.Thread(
            target=self._worker,
            args=(root, cache_path, scope, self._events, self._cancel),
            name="unity-guid-index",
            daemon=True,
        )
        _INDEX_BUILD_ACTIVE = True
        try:
            self._thread.start()
        except Exception as exc:
            _INDEX_BUILD_ACTIVE = False
            self.report({"ERROR"}, f"无法启动索引线程：{exc}")
            return {"CANCELLED"}
        _set_status(context, "Unity GUID 索引：正在扫描资源…")
        window_manager = context.window_manager
        window_manager.progress_begin(0, 100)
        window_manager.progress_update(0)
        self._timer = window_manager.event_timer_add(0.1, window=context.window)
        window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if _INDEX_BUILD_ACTIVE:
            self.report({"ERROR"}, "已有索引任务正在运行")
            return {"CANCELLED"}
        try:
            root = project_module.normalize_project_root(_project_root(context))
            scope = current_scan_scope(context)
            index = project_module.build_index(root, scope=scope)
            cache_path = ""
            try:
                cache_path = project_module.index_cache_path(root, scope)
                project_module.save_index(index, cache_path)
            except Exception as exc:
                self.report({"WARNING"}, f"索引已建立，但缓存写入失败：{exc}")
            unity_project = project_module.UnityProject(root, scan_scope=scope)
            unity_project.set_index(index)
            settings = _settings(context)
            settings.index_status = index.status_text()
            settings.index_scope = index.scope
            settings.stats_built_at = index.built_at
            settings.stats_asset_count = index.asset_count
            settings.stats_material_count = index.material_count
            settings.stats_texture_count = index.texture_count
            self.report(
                {"INFO"},
                f"索引完成：{index.asset_count:,} 个资源，"
                f"{index.material_count:,} 个材质，{index.texture_count:,} 张贴图",
            )
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

    def _worker(self, root, cache_path, scope, events, cancel):
        try:
            index = project_module.build_index(
                root,
                progress=lambda phase, current, total: events.put(
                    ("progress", phase, current, total)
                ),
                cancel=cancel.is_set,
                scope=scope,
            )
            if cancel.is_set():
                events.put(("cancelled",))
                return
            if cache_path:
                try:
                    project_module.save_index(index, cache_path)
                except Exception as exc:
                    events.put(("warning", f"索引缓存写入失败：{exc}"))
            events.put(("done", index, None))
        except project_module.IndexCancelled:
            events.put(("cancelled",))
        except Exception as exc:
            events.put(("error", str(exc), traceback.format_exc()))

    def modal(self, context, event):
        if event.type == "ESC":
            if self._cancel is not None:
                self._cancel.set()
            self._cancelled = True
            _set_status(context, "Unity GUID 索引：正在取消…")
            return {"RUNNING_MODAL"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        if self._events is None:
            return {"CANCELLED"}

        try:
            while True:
                item = self._events.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, phase, current, total = item
                    if phase == "scan":
                        _set_status(context, "Unity GUID 索引：正在扫描 .meta 文件…")
                        continue
                    percent = int(current * 100 / total) if total else 0
                    context.window_manager.progress_update(min(99, percent))
                    _set_status(
                        context,
                        f"Unity GUID 索引：{current:,}/{total:,} 个 .meta",
                    )
                elif kind == "warning":
                    self.report({"WARNING"}, item[1])
                elif kind == "cancelled":
                    self._finish_modal(context)
                    self.report({"INFO"}, "已取消建立 GUID 索引")
                    return {"CANCELLED"}
                elif kind == "error":
                    self._finish_modal(context)
                    self.report({"ERROR"}, item[1])
                    _popup(context, "GUID 索引失败", [item[1]], icon="ERROR")
                    return {"CANCELLED"}
                elif kind == "done":
                    _, index, error = item
                    self._finish_modal(context)
                    if error:
                        self.report({"ERROR"}, str(error))
                        _popup(context, "GUID 索引失败", [str(error)], icon="ERROR")
                        return {"CANCELLED"}
                    unity_project = project_module.UnityProject(
                        self._root, scan_scope=self._scope
                    )
                    unity_project.set_index(index)
                    settings = _settings(context)
                    settings.index_status = index.status_text()
                    settings.index_scope = index.scope
                    settings.stats_built_at = index.built_at
                    settings.stats_asset_count = index.asset_count
                    settings.stats_material_count = index.material_count
                    settings.stats_texture_count = index.texture_count
                    self.report(
                        {"INFO"},
                        f"索引完成：{index.asset_count:,} 个资源，"
                        f"{index.material_count:,} 个材质，{index.texture_count:,} 张贴图",
                    )
                    lines = [
                        f"已索引 {index.asset_count:,} 个资源",
                        f"材质 {index.material_count:,} 个，贴图 {index.texture_count:,} 张",
                        "范围："
                        + project_module.SCAN_SCOPE_LABELS.get(
                            index.scope, index.scope
                        ),
                    ]
                    if index.conflict_count:
                        lines.append(f"发现重复 GUID {index.conflict_count} 个")
                    _popup(context, "GUID 索引完成", lines, icon="INFO")
                    return {"FINISHED"}
        except queue.Empty:
            pass
        if self._done:
            self._finish_modal(context)
            return {"FINISHED" if not self._cancelled else "CANCELLED"}
        return {"RUNNING_MODAL"}

    def _finish_modal(self, context):
        global _INDEX_BUILD_ACTIVE
        _INDEX_BUILD_ACTIVE = False
        self._done = True
        window_manager = context.window_manager
        if self._timer is not None:
            try:
                window_manager.event_timer_remove(self._timer)
            except Exception:
                pass
            self._timer = None
        try:
            window_manager.progress_end()
        except Exception:
            pass
        _clear_status(context)


class UMS_OT_statistics(bpy.types.Operator):
    bl_idname = "ums.statistics"
    bl_label = "开始统计"
    bl_description = "统计当前场景材质，并与 Unity 工程中的材质文件名匹配"

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        return True

    def execute(self, context):
        settings = _settings(context)
        settings.show_statistics = True
        try:
            unity_project = _ensure_project(context)
        except Exception:
            # The initial scan uses the existing cancellable background index
            # builder. Once it finishes, the panel reads the new index and
            # immediately shows the material comparison.
            result = bpy.ops.ums.rebuild_index("INVOKE_DEFAULT")
            if "CANCELLED" in result:
                return {"CANCELLED"}
            self.report({"INFO"}, "正在建立 Unity 索引，完成后会显示材质统计")
            return {"FINISHED"}

        index = unity_project.ensure_index()
        settings.stats_built_at = index.built_at
        settings.stats_asset_count = index.asset_count
        settings.stats_material_count = index.material_count
        settings.stats_texture_count = index.texture_count
        settings.index_status = index.status_text()
        settings.index_scope = index.scope
        if getattr(context, "area", None):
            context.area.tag_redraw()
        self.report({"INFO"}, f"统计完成：工程材质 {index.material_count:,} 个")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Synchronization
# ---------------------------------------------------------------------------

class _SyncOperatorBase(bpy.types.Operator):
    bl_options = {"REGISTER", "UNDO"}
    report_scope = "选中对象"

    _session = None
    _timer = None

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        if context.object is None:
            cls.poll_message_set("请先选择一个 Mesh 或包含 Mesh 的父级对象")
            return False
        return True

    def build_plans(self, context):
        return sync_service.build_selected_plans(context)

    def invoke(self, context, event):
        try:
            unity_project = _ensure_project(context)
            plans = self.build_plans(context)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            _popup(context, "Unity 材质同步失败", [str(exc)], icon="ERROR")
            return {"CANCELLED"}

        report = SyncReport(scope=self.report_scope)
        session = SyncSession(context, unity_project, plans, report)
        self._session = session
        window_manager = context.window_manager
        window_manager.progress_begin(0, session.progress_total)
        window_manager.progress_update(0)
        _set_status(
            context,
            f"Unity 材质同步 0/{session.progress_total}：{session.current_status}",
        )
        self._timer = window_manager.event_timer_add(0.05, window=context.window)
        window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        session = None
        try:
            unity_project = _ensure_project(context)
            plans = self.build_plans(context)
            report = SyncReport(scope=self.report_scope)
            session = SyncSession(context, unity_project, plans, report)
            session.run_all()
        except Exception as exc:
            if session is not None:
                session.cleanup()
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _apply_report_to_settings(context, report)
        if report.success_count:
            self.report({"INFO"}, report.summary())
            return {"FINISHED"}
        self.report({"ERROR"}, report.summary())
        return {"CANCELLED"}

    def modal(self, context, event):
        if event.type == "ESC":
            self._cleanup_modal(context)
            self.report({"INFO"}, "已取消 Unity 材质同步")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        session = self._session
        if session is None:
            self._cleanup_modal(context)
            return {"CANCELLED"}
        if not session.finished:
            try:
                session.advance(0.12)
            except Exception as exc:
                self._cleanup_modal(context)
                self.report({"ERROR"}, f"同步中断：{exc}")
                _popup(context, "Unity 材质同步失败", [str(exc)], icon="ERROR")
                return {"CANCELLED"}
            context.window_manager.progress_update(
                min(session.progress_total, session.completed_steps)
            )
            _set_status(
                context,
                f"Unity 材质同步 {session.completed_steps}/{session.progress_total}："
                f"{session.current_status}",
            )
        if session.finished:
            self._cleanup_modal(context)
            report = session.report
            _apply_report_to_settings(context, report)
            icon = "INFO" if report.success_count else "ERROR"
            _popup(context, "Unity 材质同步完成", _result_lines(report), icon=icon)
            if report.success_count:
                self.report({"INFO"}, report.summary())
                return {"FINISHED"}
            self.report({"ERROR"}, report.summary())
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _cleanup_modal(self, context):
        window_manager = context.window_manager
        if self._session is not None and not self._session.finished:
            self._session.cleanup()
        if self._timer is not None:
            try:
                window_manager.event_timer_remove(self._timer)
            except Exception:
                pass
            self._timer = None
        try:
            window_manager.progress_end()
        except Exception:
            pass
        _clear_status(context)
        self._session = None


class UMS_OT_sync_selected(_SyncOperatorBase):
    bl_idname = "ums.sync_selected"
    bl_label = "同步选中材质"
    bl_description = "按 Blender 材质名匹配 Unity .mat，同步材质参数与贴图"


class UMS_OT_sync_existing(_SyncOperatorBase):
    bl_idname = "ums.sync_existing"
    bl_label = "同步存在材质"
    bl_description = "遍历当前场景，只同步在 Unity 工程中找到同名 .mat 的材质"
    report_scope = "当前场景已有材质"

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        return True

    def build_plans(self, context):
        root = project_module.normalize_project_root(_project_root(context))
        index = project_module.UnityProject(
            root, scan_scope=current_scan_scope(context)
        ).ensure_index()
        plans = []
        for obj in context.scene.objects:
            if getattr(obj, "type", None) != "MESH":
                continue
            if sync_service.is_shadow_proxy(obj):
                continue
            slot_names = {
                material_lookup_name(slot.material.name)
                for slot in getattr(obj, "material_slots", [])
                if getattr(slot, "material", None) is not None
            }
            existing_names = {
                name for name in slot_names if index.find_materials([name])
            }
            if not existing_names:
                continue
            plan = sync_service.build_object_plan(obj)
            plan.slots = [
                slot_plan
                for slot_plan in plan.slots
                if slot_plan.lookup_name in existing_names
            ]
            if plan.slots:
                plans.append(plan)
        if not plans:
            raise sync_service.SyncError(
                "当前场景没有能在 Unity 工程中匹配到的材质"
            )
        return plans


class UMS_OT_sync_material(_SyncOperatorBase):
    bl_idname = "ums.sync_material"
    bl_label = "同步此材质"
    bl_description = "同步当前场景中这个材质名对应的材质槽"
    material_name: StringProperty(name="材质名称", default="")
    report_scope = "当前场景单项材质"

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        return True

    def build_plans(self, context):
        target_name = self.material_name
        lookup_name = material_lookup_name(target_name)
        root = project_module.normalize_project_root(_project_root(context))
        index = project_module.UnityProject(
            root, scan_scope=current_scan_scope(context)
        ).ensure_index()
        if not index.find_materials([lookup_name]):
            raise sync_service.SyncError(
                f"Unity 工程中找不到名为“{lookup_name}”的 .mat 材质"
            )

        plans = []
        for obj in context.scene.objects:
            if getattr(obj, "type", None) != "MESH":
                continue
            if sync_service.is_shadow_proxy(obj):
                continue
            if not any(
                getattr(slot, "material", None) is not None
                and slot.material.name == target_name
                for slot in getattr(obj, "material_slots", [])
            ):
                continue
            plan = sync_service.build_object_plan(obj)
            plan.slots = [
                slot_plan
                for slot_plan in plan.slots
                if slot_plan.source_material_name == target_name
            ]
            if plan.slots:
                plans.append(plan)
        if not plans:
            raise sync_service.SyncError(
                f"当前场景中没有使用材质“{target_name}”的 Mesh"
            )
        return plans


class UMS_OT_show_report(bpy.types.Operator):
    bl_idname = "ums.show_report"
    bl_label = "查看同步报告"
    bl_description = "在文本编辑器中打开最近一次同步报告；没有文本编辑器时复制到剪贴板"

    def execute(self, context):
        text = bpy.data.texts.get(REPORT_TEXT_NAME)
        if text is None:
            self.report({"ERROR"}, "还没有同步报告")
            return {"CANCELLED"}
        for area in getattr(context.screen, "areas", []):
            if area.type == "TEXT_EDITOR":
                area.spaces.active.text = text
                return {"FINISHED"}
        context.window_manager.clipboard = text.as_string()
        self.report({"INFO"}, "当前界面没有文本编辑器，报告已复制到剪贴板")
        return {"FINISHED"}


class UMS_OT_copy_report(bpy.types.Operator):
    bl_idname = "ums.copy_report"
    bl_label = "复制报告"
    bl_description = "把最近一次同步报告复制到剪贴板"

    def execute(self, context):
        text = bpy.data.texts.get(REPORT_TEXT_NAME)
        if text is None:
            self.report({"ERROR"}, "还没有同步报告")
            return {"CANCELLED"}
        context.window_manager.clipboard = text.as_string()
        self.report({"INFO"}, "同步报告已复制到剪贴板")
        return {"FINISHED"}


classes = (
    UMS_OT_rebuild_index,
    UMS_OT_statistics,
    UMS_OT_sync_selected,
    UMS_OT_sync_existing,
    UMS_OT_sync_material,
    UMS_OT_show_report,
    UMS_OT_copy_report,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    global _INDEX_BUILD_ACTIVE
    _INDEX_BUILD_ACTIVE = False
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
