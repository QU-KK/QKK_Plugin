"""Blender operators for indexing and synchronizing Unity materials."""

from __future__ import annotations

import queue
import threading
import traceback

import bpy

from . import project as project_module
from . import sync_service
from .preferences import current_scan_scope
from .sync_service import REPORT_TEXT_NAME, SyncReport, SyncSession


_INDEX_BUILD_ACTIVE = False


def _settings(context):
    return context.scene.ums_settings


def _project_root(context) -> str:
    return bpy.path.abspath(_settings(context).project_root)


def _apply_index_stats(settings, index) -> None:
    settings.index_status = index.status_text()
    settings.index_scope = index.scope
    settings.index_build_count = index.asset_count
    settings.index_prefab_count = index.prefab_count
    settings.index_material_count = index.material_count
    settings.index_texture_count = index.texture_count
    settings.index_time = project_module.format_index_time_short(index.built_at)


def _ensure_project(context, update_status: bool = True):
    root = project_module.normalize_project_root(_project_root(context))
    scope = current_scan_scope(context)
    unity_project = project_module.UnityProject(root, scan_scope=scope)
    index = unity_project.ensure_index()
    if update_status:
        _apply_index_stats(_settings(context), index)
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
            _apply_index_stats(_settings(context), index)
            self.report(
                {"INFO"},
                f"索引完成：{index.asset_count:,} 个资源，"
                f"{len(index.prefabs_by_name):,} 个 Prefab",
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
                    _apply_index_stats(_settings(context), index)
                    self.report(
                        {"INFO"},
                        f"索引完成：{index.asset_count:,} 个资源，"
                        f"{len(index.prefabs_by_name):,} 个 Prefab",
                    )
                    lines = [
                        f"已索引 {index.asset_count:,} 个资源",
                        f"Prefab {len(index.prefabs_by_name):,} 个",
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


# ---------------------------------------------------------------------------
# Synchronization
# ---------------------------------------------------------------------------

class _SyncOperatorBase(bpy.types.Operator):
    bl_options = {"REGISTER", "UNDO"}
    scene_scope = False

    _session = None
    _timer = None

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        if not cls.scene_scope and context.object is None:
            cls.poll_message_set("请先选择一个 Mesh 或包含 Mesh 的父级对象")
            return False
        return True

    def build_plans(self, context):
        if self.scene_scope:
            return sync_service.build_scene_plans(context)
        return sync_service.build_selected_plans(context)

    def invoke(self, context, event):
        try:
            unity_project = _ensure_project(context)
            plans = self.build_plans(context)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            _popup(context, "Unity 材质同步失败", [str(exc)], icon="ERROR")
            return {"CANCELLED"}

        report = SyncReport(scope="场景 LOD0" if self.scene_scope else "选中对象")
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
            report = SyncReport(scope="场景 LOD0" if self.scene_scope else "选中对象")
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
    bl_description = "按选中 Mesh 对应的 Unity Prefab，通过 GUID 同步材质与贴图"
    scene_scope = False


class UMS_OT_sync_scene(_SyncOperatorBase):
    bl_idname = "ums.sync_scene"
    bl_label = "同步场景 LOD0"
    bl_description = "同步当前场景中所有名称以 _lod0 结尾的 Mesh"
    scene_scope = True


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
    UMS_OT_sync_selected,
    UMS_OT_sync_scene,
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
