"""Blender operators for indexing and synchronizing Unity materials."""

from __future__ import annotations

import os
import queue
import threading
import traceback

import bpy
from bpy.props import IntProperty

from . import material_stats
from . import project as project_module
from . import sync_service
from .preferences import current_scan_scope
from .sync_service import REPORT_TEXT_NAME, SyncReport, SyncSession


_INDEX_BUILD_ACTIVE = False


def _apply_index_stats(context, index) -> None:
    project_module.apply_index_stats(_settings(context), index)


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
        _apply_index_stats(context, index)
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


def _refresh_panels(context) -> None:
    for area in getattr(getattr(context, "screen", None), "areas", []):
        try:
            area.tag_redraw()
        except Exception:
            pass


def _run_pending_stats_timer():
    """Finish a statistics request that was waiting for the index build."""
    context = bpy.context
    settings = getattr(getattr(context, "scene", None), "ums_settings", None)
    if settings is None:
        return None
    try:
        summary = material_stats.run(context)
    except Exception as exc:
        print(f"[Unity 材质同步] 自动统计失败：{exc}")
        _set_status(context, f"材质统计失败：{exc}")
    else:
        _set_status(context, summary)
        _refresh_panels(context)
    return None


def _schedule_pending_stats(context) -> None:
    if not _settings(context).pending_stats:
        return
    _settings(context).pending_stats = False
    bpy.app.timers.register(_run_pending_stats_timer, first_interval=0.2)


def _finish_index_ui(context, index) -> None:
    """Update panel counters and optionally run the queued material stats."""
    _apply_index_stats(context, index)
    try:
        material_stats.refresh_after_index(context)
    except Exception:
        pass
    _refresh_panels(context)
    _schedule_pending_stats(context)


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
            _finish_index_ui(context, index)
            self.report(
                {"INFO"},
                f"索引完成：{index.asset_count:,} 个资源，"
                f"{index.material_count:,} 个材质，{index.texture_count:,} 张贴图",
            )
            return {"FINISHED"}
        except Exception as exc:
            _settings(context).pending_stats = False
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
                    _settings(context).pending_stats = False
                    self._finish_modal(context)
                    self.report({"INFO"}, "已取消建立 GUID 索引")
                    return {"CANCELLED"}
                elif kind == "error":
                    _settings(context).pending_stats = False
                    self._finish_modal(context)
                    self.report({"ERROR"}, item[1])
                    _popup(context, "GUID 索引失败", [item[1]], icon="ERROR")
                    return {"CANCELLED"}
                elif kind == "done":
                    _, index, error = item
                    if error:
                        _settings(context).pending_stats = False
                        self._finish_modal(context)
                        self.report({"ERROR"}, str(error))
                        _popup(context, "GUID 索引失败", [str(error)], icon="ERROR")
                        return {"CANCELLED"}
                    unity_project = project_module.UnityProject(
                        self._root, scan_scope=self._scope
                    )
                    unity_project.set_index(index)
                    _finish_index_ui(context, index)
                    self._finish_modal(context)
                    self.report(
                        {"INFO"},
                        f"索引完成：{index.asset_count:,} 个资源，"
                        f"{index.material_count:,} 个材质，{index.texture_count:,} 张贴图",
                    )
                    lines = [
                        f"已索引 {index.asset_count:,} 个资源",
                        f"材质 {index.material_count:,} 个，"
                        f"贴图 {index.texture_count:,} 张",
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

    _session = None
    _timer = None
    _missing_materials: list[str] = []

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        if context.object is None:
            cls.poll_message_set("请先选择一个 Mesh 或包含 Mesh 的父级对象")
            return False
        return True

    def build_plans(self, context, unity_project):
        return sync_service.build_selected_plans(context)

    def _create_report(self) -> SyncReport:
        report = SyncReport(scope="选中对象")
        missing = list(getattr(self, "_missing_materials", []))
        if missing:
            report.not_found_count = len(missing)
            sample = "、".join(missing[:6])
            if len(missing) > 6:
                sample += " 等"
            report.warning(f"跳过 {len(missing)} 个工程中不存在的材质：{sample}")
        return report

    def invoke(self, context, event):
        self._missing_materials = []
        try:
            unity_project = _ensure_project(context)
            plans = self.build_plans(context, unity_project)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            _popup(context, "Unity 材质同步失败", [str(exc)], icon="ERROR")
            return {"CANCELLED"}

        report = self._create_report()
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
        self._missing_materials = []
        session = None
        try:
            unity_project = _ensure_project(context)
            plans = self.build_plans(context, unity_project)
            report = self._create_report()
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
    bl_description = "只同步 Unity 工程中存在同名 .mat 的材质，跳过不存在的材质"

    def build_plans(self, context, unity_project):
        plans = super().build_plans(context, unity_project)
        index = unity_project.ensure_index()
        filtered = []
        missing: list[str] = []
        for plan in plans:
            kept = []
            for slot_plan in plan.slots:
                paths = [
                    relpath
                    for relpath in index.find_materials([slot_plan.lookup_name])
                    if os.path.isfile(unity_project.abs_path(relpath))
                ]
                if paths:
                    kept.append(slot_plan)
                else:
                    missing.append(slot_plan.source_material_name)
            if kept:
                plan.slots = kept
                filtered.append(plan)
        self._missing_materials = missing
        if not filtered:
            raise sync_service.SyncError(
                "选中对象的材质在 Unity 工程中都不存在，无法同步。"
                "请先点击“开始统计”检查材质名是否与 .mat 文件名一致。"
            )
        return filtered


class UMS_OT_start_material_stats(bpy.types.Operator):
    bl_idname = "ums.material_stats"
    bl_label = "开始统计"
    bl_description = (
        "统计选中对象（未选中时统计场景）使用的材质，"
        "检查 Unity 工程中是否存在同名 .mat"
    )

    @classmethod
    def poll(cls, context):
        if not _settings(context).project_root:
            cls.poll_message_set("请先指定 Unity 工程路径")
            return False
        return True

    def execute(self, context):
        try:
            summary = material_stats.run(context)
        except project_module.ProjectError as exc:
            message = str(exc)
            if "尚未建立 GUID 索引" in message or "索引缓存" in message:
                return self._build_index_then_stats(context, message)
            self.report({"ERROR"}, message)
            _popup(context, "材质统计失败", [message], icon="ERROR")
            return {"CANCELLED"}
        except material_stats.MaterialStatsError as exc:
            message = str(exc)
            self.report({"ERROR"}, message)
            _popup(context, "材质统计失败", [message], icon="INFO")
            return {"CANCELLED"}
        except Exception as exc:
            self.report({"ERROR"}, f"材质统计失败：{exc}")
            _popup(context, "材质统计失败", [str(exc)], icon="ERROR")
            return {"CANCELLED"}

        _set_status(context, summary)
        self.report({"INFO"}, summary)
        return {"FINISHED"}

    def _build_index_then_stats(self, context, reason: str):
        settings = _settings(context)
        settings.pending_stats = True
        try:
            result = bpy.ops.ums.rebuild_index("INVOKE_DEFAULT")
        except Exception as exc:
            settings.pending_stats = False
            self.report({"ERROR"}, f"无法建立 GUID 索引：{exc}")
            _popup(context, "材质统计失败", [str(exc)], icon="ERROR")
            return {"CANCELLED"}
        if "CANCELLED" in result:
            settings.pending_stats = False
            self.report({"ERROR"}, reason)
            _popup(
                context,
                "材质统计失败",
                [reason, "请先点击右上角刷新按钮建立索引"],
                icon="ERROR",
            )
            return {"CANCELLED"}
        self.report({"INFO"}, "正在建立 GUID 索引，完成后自动统计材质…")
        return {"FINISHED"}


class UMS_OT_refresh_material_stat(bpy.types.Operator):
    bl_idname = "ums.refresh_material_stat"
    bl_label = "重新检查材质"
    bl_description = "重新检查这一行的材质是否存在于 Unity 工程"
    bl_options = {"INTERNAL"}

    index: IntProperty(name="序号", default=-1)

    @classmethod
    def poll(cls, context):
        return bool(_settings(context).project_root)

    def execute(self, context):
        try:
            item = material_stats.refresh_one(context, self.index)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        status = (
            f"材质“{item.material_name}”："
            + ("引擎内存在" if item.exists else "引擎内不存在")
        )
        _set_status(context, status)
        self.report({"INFO"}, status)
        return {"FINISHED"}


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
    UMS_OT_sync_existing,
    UMS_OT_start_material_stats,
    UMS_OT_refresh_material_stat,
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
