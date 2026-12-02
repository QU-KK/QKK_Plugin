import hashlib
import importlib
import os
import subprocess
import time

import bpy
from bpy.props import BoolProperty, CollectionProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import AddonPreferences, Operator, Panel, PropertyGroup

from . import blender_sync
from . import parameter_sync
from . import unity_lookup



bl_info = {
    "name" : "Unity 同步材质 TA本地版",
    "blender" : (5, 2, 0),
    "version" : (1, 0, 0),
    "category" : "类别" 
}








_index = None


class _Activity:
    def __init__(self):
        self.busy = False
        self.title = ""
        self.current = 0
        self.total = 0


_activity = _Activity()

STATUS_LABELS = {
    unity_lookup.STATUS_OK: ("已找到", "CHECKMARK"),
    unity_lookup.STATUS_NAME_RULE: ("名称不符合规则", "ERROR"),
    unity_lookup.STATUS_PREFAB_NOT_FOUND: ("找不到 Prefab", "ERROR"),
    unity_lookup.STATUS_AMBIGUOUS: ("需要选择 Prefab", "QUESTION"),
    unity_lookup.STATUS_CHILD_NOT_FOUND: ("找不到子物体", "ERROR"),
    unity_lookup.STATUS_NO_RENDERER: ("没有渲染器", "ERROR"),
    unity_lookup.STATUS_ERROR: ("出错", "ERROR"),
}

SLOT_LABELS = {
    unity_lookup.SLOT_EMPTY: "（空槽）",
    unity_lookup.SLOT_BUILTIN: "（Unity 内置材质）",
    unity_lookup.SLOT_LOCAL: "（Prefab 内嵌材质）",
    unity_lookup.SLOT_MISSING: "（找不到 guid 对应的 .mat）",
}


def get_prefs(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def get_index(context, rebuild=False):
    """Return the cached AssetIndex, rebuilding when the project root changes."""
    global _index
    prefs = get_prefs(context)
    root = unity_lookup.normalize_project_root(
        bpy.path.abspath(prefs.project_root) if prefs else ""
    )
    if rebuild or _index is None or _index.project_root != root:
        _index = None
        _index = unity_lookup.AssetIndex(root)
    return _index


def project_relative(path):
    if _index and path:
        try:
            return os.path.relpath(path, _index.project_root)
        except ValueError:
            pass
    return path


def lookup_is_ready(obj):
    data = obj.unity_material_bridge
    return data.status == unity_lookup.STATUS_OK and any(
        slot.kind == unity_lookup.SLOT_ASSET for slot in data.slots
    )


def _project_root(context):
    prefs = get_prefs(context)
    return unity_lookup.normalize_project_root(
        bpy.path.abspath(prefs.project_root) if prefs else ""
    )


def _cache_path(project_root, kind):
    config = bpy.utils.user_resource("CONFIG")
    directory = os.path.join(config, "unity_material_bridge")
    os.makedirs(directory, exist_ok=True)
    digest = hashlib.sha1(os.path.normcase(project_root).encode("utf-8")).hexdigest()[:16]
    return os.path.join(directory, "%s-%s.cache" % (kind, digest))


def _redraw(context):
    screen = getattr(context, "screen", None)
    if screen is None:
        return
    for area in screen.areas:
        area.tag_redraw()


def _publish(job):
    _activity.busy = True
    _activity.title = job.title
    _activity.current = job.current
    _activity.total = job.total


def _end_modal(operator, context):
    window_manager = getattr(context, "window_manager", None)
    timer = getattr(operator, "_timer", None)
    if window_manager is not None and timer is not None:
        window_manager.event_timer_remove(timer)
        operator._timer = None
    _activity.busy = False
    _activity.title = ""
    _activity.current = 0
    _activity.total = 0
    _redraw(context)


def _run_job_blocking(operator, context):
    job = operator._make_job(context)
    if job is None:
        return {"CANCELLED"}
    try:
        while not job.step(None):
            pass
    except Exception as exc:
        job.cancel()
        operator.report({"ERROR"}, str(exc))
        return {"CANCELLED"}
    message, level, cancelled = job.finish()
    operator.report({level}, message)
    return {"CANCELLED"} if cancelled else {"FINISHED"}


def _run_job_modal(operator, context):
    if _activity.busy:
        operator.report({"WARNING"}, "正在处理上一项操作")
        return {"CANCELLED"}
    if context.window is None:
        return _run_job_blocking(operator, context)
    job = operator._make_job(context)
    if job is None:
        return {"CANCELLED"}
    operator._job = job
    operator._timer = None
    _publish(job)
    operator._timer = context.window_manager.event_timer_add(0.02, window=context.window)
    context.window_manager.modal_handler_add(operator)
    _redraw(context)
    return {"RUNNING_MODAL"}


def _modal_step(operator, context, event):
    if event.type == "ESC" and event.value == "PRESS":
        operator._job.cancel()
        _end_modal(operator, context)
        operator.report({"WARNING"}, "已取消")
        return {"CANCELLED"}
    if event.type != "TIMER":
        return {"PASS_THROUGH"}
    try:
        done = operator._job.step(time.perf_counter() + _STEP_SECONDS)
    except Exception as exc:
        operator._job.cancel()
        _end_modal(operator, context)
        operator.report({"ERROR"}, str(exc))
        return {"CANCELLED"}
    _publish(operator._job)
    _redraw(context)
    if not done:
        return {"PASS_THROUGH"}
    message, level, cancelled = operator._job.finish()
    _end_modal(operator, context)
    operator.report({level}, message)
    return {"CANCELLED"} if cancelled else {"FINISHED"}


def _draw_progress(layout):
    row = layout.box().row()
    if not _activity.busy:
        row.label(text="点击上方按钮开始查找材质", icon="INFO")
        return
    if _activity.total > 0:
        row.label(text="%s %d/%d" % (_activity.title, _activity.current, _activity.total), icon="TIME")
    else:
        row.label(text="%s %d" % (_activity.title, _activity.current), icon="TIME")


def _mesh_objects(context):
    objects = [obj for obj in context.selected_objects if obj.type == "MESH"]
    if not objects and context.active_object and context.active_object.type == "MESH":
        objects = [context.active_object]
    return objects


_STEP_SECONDS = 0.05


class _Job:
    """Runs phases until a deadline. Each phase returns True when it has finished."""

    def __init__(self):
        self.title = ""
        self.current = 0
        self.total = 0
        self._phases = []
        self._scan = None

    def step(self, deadline):
        while self._phases:
            if self._phases[0]():
                self._phases.pop(0)
                continue
            if deadline is not None and time.perf_counter() >= deadline:
                return False
        return True

    def cancel(self):
        if self._scan is not None:
            self._scan.close()

    def _add_scan(self, root):
        global _index
        normalized = unity_lookup.normalize_project_root(root)
        if _index is not None and _index.project_root == normalized:
            return
        self._scan = unity_lookup.PathScan(normalized)

        def scan():
            global _index
            self.title = "正在扫描工程"
            self.total = 0
            done = self._scan.step(2000)
            self.current = self._scan.files_seen
            if done:
                _index = self._scan.index
            return done

        self._phases.append(scan)

    def _add_guid_cache(self, kind, title, paths_of, attach, is_fresh):
        state = {"cache": None, "path": ""}

        def refresh():
            if state["cache"] is None:
                if is_fresh(_index):
                    return True
                state["path"] = _cache_path(_index.project_root, kind)
                state["cache"] = unity_lookup.GuidCache.load(state["path"])
                state["cache"].start(paths_of(_index))
            cache = state["cache"]
            self.title = title
            done = cache.step(2000)
            self.current = cache.pos
            self.total = cache.total
            if not done:
                return False
            try:
                cache.save(state["path"])
            except OSError:
                pass
            attach(_index, cache)
            return True

        self._phases.append(refresh)


def _material_paths(index):
    return [meta[: -len(".meta")] for meta in index.mat_metas]


def _attach_materials(index, cache):
    index.material_index = cache


def _attach_textures(index, cache):
    index.texture_index = cache
    index.textures_fresh = True


class FindJob(_Job):
    def __init__(self, root, objects):
        _Job.__init__(self)
        self.objects = list(objects)
        self.counts = {}
        self._pos = 0
        self._add_scan(root)
        self._add_guid_cache(
            "materials", "正在索引材质", _material_paths, _attach_materials,
            lambda index: index.material_index is not None,
        )
        self._phases.append(self._lookup_one)

    def _lookup_one(self):
        self.title = "正在查找材质"
        self.total = len(self.objects)
        self.current = self._pos
        if self._pos >= len(self.objects):
            return True
        obj = self.objects[self._pos]
        result = unity_lookup.lookup(obj.name, _index)
        store_result(obj, result)
        self.counts[result.status] = self.counts.get(result.status, 0) + 1
        self._pos += 1
        self.current = self._pos
        return self._pos >= len(self.objects)

    def finish(self):
        ok = self.counts.get(unity_lookup.STATUS_OK, 0)
        ambiguous = self.counts.get(unity_lookup.STATUS_AMBIGUOUS, 0)
        failed = len(self.objects) - ok - ambiguous
        level = "INFO" if failed == 0 and ambiguous == 0 else "WARNING"
        return "成功 %d，需要选择 %d，失败 %d" % (ok, ambiguous, failed), level, False


class RebuildJob(_Job):
    def __init__(self, root):
        global _index
        _Job.__init__(self)
        _index = None
        self._add_scan(root)
        self._add_guid_cache(
            "materials", "正在索引材质", _material_paths, _attach_materials,
            lambda index: index.material_index is not None,
        )

    def finish(self):
        index = _index
        return (
            "索引完成：%d 个 Prefab，%d 个材质" % (index.prefab_count, len(index.mat_metas)),
            "INFO",
            False,
        )


class SyncJob(_Job):
    def __init__(self, root, objects):
        _Job.__init__(self)
        self.objects = list(objects)
        self.warnings = []
        self.synced = 0
        self.slots = []
        self._pos = 0
        self._add_scan(root)
        self._add_guid_cache(
            "textures", "正在索引贴图", lambda index: index.image_files, _attach_textures,
            lambda index: index.textures_fresh and index.texture_index is not None,
        )
        self._phases.append(self._prepare)
        self._phases.append(self._sync_one)

    def _prepare(self):
        self.slots = []
        for obj in self.objects:
            for slot in obj.unity_material_bridge.slots:
                if slot.kind == unity_lookup.SLOT_ASSET and slot.path:
                    self.slots.append((obj, slot))
        self._pos = 0
        return True

    def _sync_one(self):
        self.title = "正在同步材质"
        self.total = len(self.slots)
        self.current = self._pos
        if self._pos >= len(self.slots):
            return True
        obj, slot = self.slots[self._pos]
        notes, error = _sync_slot(obj, slot, _index)
        if error:
            self.warnings.append("%s：%s" % (obj.name, error))
        else:
            self.synced += 1
            self.warnings.extend("%s：%s" % (obj.name, note) for note in notes)
        self._pos += 1
        self.current = self._pos
        return self._pos >= len(self.slots)

    def finish(self):
        if self.synced == 0:
            message = self.warnings[0] if self.warnings else "没有可同步的材质"
            return message, "WARNING", True
        text = "已同步 %d 个材质" % self.synced
        if self.warnings:
            return text + "；" + self.warnings[0], "WARNING", False
        return text, "INFO", False


def apply_template_plan(obj, plan):
    """Copy templates and assign them. The template datablocks are not edited."""
    copies = {}
    for slot in plan.slots:
        mat = copies.get(slot.material_name)
        if mat is None:
            mat = bpy.data.materials.get(slot.material_name)
        if mat is None:
            template = bpy.data.materials.get(slot.template_name)
            mat = template.copy()
            mat.name = slot.material_name
        copies[slot.material_name] = mat
        while len(obj.material_slots) <= slot.index:
            obj.data.materials.append(None)
        obj.material_slots[slot.index].material = mat
    return copies


def store_result(obj, result):
    data = obj.unity_material_bridge
    data.status = result.status
    data.message = result.message
    if result.warnings:
        data.message += "；" + "；".join(result.warnings)
    data.child_name = result.child_name
    data.prefab_name = result.prefab_name
    data.prefab_path = result.prefab_path
    data.candidates.clear()
    for path in result.candidates:
        data.candidates.add().path = path
    data.slots.clear()
    data.templates_assigned = False
    for slot in result.slots:
        item = data.slots.add()
        item.index = slot.index
        item.kind = slot.kind
        item.guid = slot.guid
        item.path = slot.path


class UMB_MaterialSlot(PropertyGroup):
    index: IntProperty()
    kind: StringProperty()
    guid: StringProperty()
    path: StringProperty(subtype="FILE_PATH")


class UMB_PrefabCandidate(PropertyGroup):
    path: StringProperty(subtype="FILE_PATH")


class UMB_ObjectData(PropertyGroup):
    status: StringProperty()
    message: StringProperty()
    child_name: StringProperty()
    prefab_name: StringProperty()
    prefab_path: StringProperty(subtype="FILE_PATH")
    candidates: CollectionProperty(type=UMB_PrefabCandidate)
    slots: CollectionProperty(type=UMB_MaterialSlot)
    templates_assigned: BoolProperty(default=False)


class UMB_Preferences(AddonPreferences):
    bl_idname = __package__

    project_root: StringProperty(
        name="Unity 工程目录",
        description="Unity 工程根目录（包含 Assets 的文件夹）",
        subtype="DIR_PATH",
    )

    def draw(self, context):
        self.layout.prop(self, "project_root")


class UMB_OT_find_materials(Operator):
    bl_idname = "unity_material_bridge.find_materials"
    bl_label = "查找 Unity 材质"
    bl_description = "按 S_xxx_lod0 → P_xxx.prefab 的规则，查找选中物体在 Unity 中引用的 .mat 文件"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        if _activity.busy:
            return False
        return bool(context.selected_objects) or context.active_object is not None

    def _make_job(self, context):
        objects = _mesh_objects(context)
        if not objects:
            self.report({"WARNING"}, "没有选中网格物体")
            return None
        try:
            root = _project_root(context)
        except unity_lookup.ProjectRootError as exc:
            self.report({"ERROR"}, str(exc))
            return None
        return FindJob(root, objects)

    def execute(self, context):
        return _run_job_blocking(self, context)

    def invoke(self, context, event):
        return _run_job_modal(self, context)

    def modal(self, context, event):
        return _modal_step(self, context, event)

    def cancel(self, context):
        job = getattr(self, "_job", None)
        if job is not None:
            job.cancel()
        _end_modal(self, context)


class UMB_OT_choose_prefab(Operator):
    bl_idname = "unity_material_bridge.choose_prefab"
    bl_label = "使用此 Prefab"
    bl_description = "用这个 Prefab 解析物体的材质"
    bl_options = {"INTERNAL"}

    object_name: StringProperty()
    prefab_path: StringProperty()

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if obj is None:
            self.report({"ERROR"}, "找不到物体 %s" % self.object_name)
            return {"CANCELLED"}
        try:
            index = get_index(context)
        except unity_lookup.ProjectRootError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        result = unity_lookup.lookup(obj.name, index, self.prefab_path)
        store_result(obj, result)
        self.report({"INFO"}, result.message)
        return {"FINISHED"}


class UMB_OT_rebuild_index(Operator):
    bl_idname = "unity_material_bridge.rebuild_index"
    bl_label = "重建索引"
    bl_description = "重新扫描 Unity 工程的 Assets。贴图索引会在下次同步时按改动增量更新"

    @classmethod
    def poll(cls, context):
        return not _activity.busy

    def _make_job(self, context):
        try:
            root = _project_root(context)
        except unity_lookup.ProjectRootError as exc:
            self.report({"ERROR"}, str(exc))
            return None
        return RebuildJob(root)

    def execute(self, context):
        return _run_job_blocking(self, context)

    def invoke(self, context, event):
        return _run_job_modal(self, context)

    def modal(self, context, event):
        return _modal_step(self, context, event)

    def cancel(self, context):
        job = getattr(self, "_job", None)
        if job is not None:
            job.cancel()
        _end_modal(self, context)


class UMB_OT_assign_templates(Operator):
    bl_idname = "unity_material_bridge.assign_templates"
    bl_label = "赋予对应的模板材质"
    bl_description = "把已找到的 Unity 材质槽替换为对应模板材质的复制，不修改模板本身。缺少模板时不修改网格"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if _activity.busy:
            return False
        return any(obj.type == "MESH" and lookup_is_ready(obj) for obj in context.selected_objects)

    def execute(self, context):
        objects = [obj for obj in context.selected_objects if obj.type == "MESH" and lookup_is_ready(obj)]
        if not objects:
            self.report({"WARNING"}, "请先查找 Unity 材质")
            return {"CANCELLED"}
        try:
            index = get_index(context)
        except unity_lookup.ProjectRootError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}

        template_names = set(bpy.data.materials.keys())
        plans = []
        for obj in objects:
            plan = unity_lookup.plan_template_assignment(obj.unity_material_bridge.slots, index, template_names)
            if not plan.ok:
                self.report({"WARNING"}, "%s：%s" % (obj.name, plan.message))
                return {"CANCELLED"}
            plans.append((obj, plan))

        total = 0
        for obj, plan in plans:
            apply_template_plan(obj, plan)
            obj.unity_material_bridge.templates_assigned = True
            total += len(plan.slots)
        self.report({"INFO"}, "已赋予 %d 个物体、%d 个材质槽" % (len(plans), total))
        return {"FINISHED"}


class UMB_OT_sync_parameters(Operator):
    bl_idname = "unity_material_bridge.sync_parameters"
    bl_label = "同步Unity材质参数"
    bl_description = "把 Unity 材质参数写入已经赋予的模板复制。不修改模板本身，模板里没有的参数保持默认"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if _activity.busy:
            return False
        return any(
            obj.type == "MESH" and obj.unity_material_bridge.templates_assigned
            for obj in context.selected_objects
        )

    def _make_job(self, context):
        objects = [
            obj for obj in context.selected_objects
            if obj.type == "MESH" and obj.unity_material_bridge.templates_assigned
        ]
        if not objects:
            self.report({"WARNING"}, "请先赋予对应的模板材质")
            return None
        try:
            root = _project_root(context)
        except unity_lookup.ProjectRootError as exc:
            self.report({"ERROR"}, str(exc))
            return None
        return SyncJob(root, objects)

    def execute(self, context):
        return _run_job_blocking(self, context)

    def invoke(self, context, event):
        return _run_job_modal(self, context)

    def modal(self, context, event):
        return _modal_step(self, context, event)

    def cancel(self, context):
        job = getattr(self, "_job", None)
        if job is not None:
            job.cancel()
        _end_modal(self, context)


def _sync_slot(obj, slot, index):
    """Return (notes, error). notes are non-fatal. error skips this slot."""
    shader_path, error = index.shader_file_of_material(slot.path)
    if error:
        return [], error
    shader_name = unity_lookup.read_shader_display_name(shader_path)
    if not shader_name:
        return [], "无法解析着色器名称"
    expected = unity_lookup.assigned_material_name(slot.path, shader_name)
    if slot.index >= len(obj.material_slots):
        return [], "材质槽 %d 还没有赋予模板" % slot.index
    material = obj.material_slots[slot.index].material
    if material is None or material.name != expected:
        return [], "材质槽 %d 不是已赋予的 %s" % (slot.index, expected)
    try:
        with open(shader_path, "r", encoding="utf-8-sig", errors="replace") as handle:
            shader_text = handle.read()
        with open(slot.path, "r", encoding="utf-8-sig", errors="replace") as handle:
            mat_text = handle.read()
    except OSError as exc:
        return [], "无法读取材质或着色器：%s" % exc

    group = None
    for node in material.node_tree.nodes:
        node_tree = getattr(node, "node_tree", None)
        if node.bl_idname == "ShaderNodeGroup" and node_tree and node_tree.name == 'ZMD_Lit_Two': #修改
            group = node
            break
    if group is None:
        return [], "复制材质里没有节点组 %s" % 'ZMD_Lit_Two'  #修改
    properties = parameter_sync.parse_shader_properties(shader_text)
    values = parameter_sync.parse_material_values(mat_text)
    plan = parameter_sync.plan_parameter_sync(
        properties,
        values,
        blender_sync.sockets_of_group_node(group),
    )
    mat_dir = os.path.dirname(slot.path)
    hints = [
        mat_dir,
        os.path.join(os.path.dirname(mat_dir), "Textures"),
        os.path.join(os.path.dirname(mat_dir), "Texture"),
    ]

    def resolve_texture(guid):
        return index.resolve_texture_guid(guid, hints)

    notes = blender_sync.apply_actions(material, obj, plan.actions, resolve_texture, shader_name)
    return notes, ""


class UMB_OT_show_in_explorer(Operator):
    bl_idname = "unity_material_bridge.show_in_explorer"
    bl_label = "在资源管理器中显示"
    bl_description = "在资源管理器中定位此文件"
    bl_options = {"INTERNAL"}

    filepath: StringProperty()

    def execute(self, context):
        if not os.path.exists(self.filepath):
            self.report({"ERROR"}, "文件不存在：%s" % self.filepath)
            return {"CANCELLED"}
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(self.filepath)])
        else:
            bpy.ops.wm.path_open(filepath=os.path.dirname(self.filepath))
        return {"FINISHED"}


class UMB_PT_main(Panel):
    bl_label = "Unity 材质"
    bl_idname = "UMB_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Unity"

    def draw(self, context):
        layout = self.layout
        prefs = get_prefs(context)

        box = layout.box()
        if prefs:
            box.prop(prefs, "project_root", text="工程")
        else:
            box.label(text="插件偏好设置不可用", icon="ERROR")
        row = box.row()
        if _index:
            row.label(text="索引：%d 个 Prefab" % _index.prefab_count, icon="FILE_REFRESH")
        else:
            row.label(text="索引：首次查找时建立", icon="FILE_REFRESH")
        row.operator(UMB_OT_rebuild_index.bl_idname, text="", icon="FILE_REFRESH")

        layout.operator(UMB_OT_find_materials.bl_idname, icon="VIEWZOOM")
        _draw_progress(layout)

        obj = context.active_object
        if obj is None:
            return
        data = obj.unity_material_bridge
        box = layout.box()
        box.label(text=obj.name, icon="OBJECT_DATA")
        if not data.status:
            box.label(text="尚未查找")
            return

        label, icon = STATUS_LABELS.get(data.status, (data.status, "INFO"))
        box.label(text=label, icon=icon)
        if data.message:
            box.label(text=data.message)

        if data.status == unity_lookup.STATUS_AMBIGUOUS:
            for candidate in data.candidates:
                op = box.operator(
                    UMB_OT_choose_prefab.bl_idname,
                    text=project_relative(candidate.path),
                    icon="FILE",
                )
                op.object_name = obj.name
                op.prefab_path = candidate.path
            return

        if data.prefab_path:
            row = box.row()
            row.label(text=data.prefab_name, icon="FILE")
            row.operator(UMB_OT_show_in_explorer.bl_idname, text="", icon="FILE_FOLDER").filepath = data.prefab_path
        if data.child_name and data.status != unity_lookup.STATUS_NAME_RULE:
            box.label(text="子物体：%s" % data.child_name, icon="OUTLINER_OB_MESH")

        if lookup_is_ready(obj):
            box.operator(UMB_OT_assign_templates.bl_idname, icon="MATERIAL")
        if data.templates_assigned:
            box.operator(UMB_OT_sync_parameters.bl_idname, icon="SHADERFX")

        if data.slots:
            col = box.column(align=True)
            for slot in data.slots:
                row = col.row()
                if slot.kind == unity_lookup.SLOT_ASSET:
                    row.label(text="[%d] %s" % (slot.index, os.path.basename(slot.path)), icon="MATERIAL")
                    row.operator(UMB_OT_show_in_explorer.bl_idname, text="", icon="FILE_FOLDER").filepath = slot.path
                else:
                    row.label(text="[%d] %s" % (slot.index, SLOT_LABELS.get(slot.kind, slot.kind)), icon="ERROR")


classes = (
    UMB_MaterialSlot,
    UMB_PrefabCandidate,
    UMB_ObjectData,
    UMB_Preferences,
    UMB_OT_find_materials,
    UMB_OT_choose_prefab,
    UMB_OT_rebuild_index,
    UMB_OT_assign_templates,
    UMB_OT_sync_parameters,
    UMB_OT_show_in_explorer,
    UMB_PT_main,
)


def register():
    importlib.reload(parameter_sync)
    importlib.reload(unity_lookup)
    importlib.reload(blender_sync)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.unity_material_bridge = PointerProperty(type=UMB_ObjectData)


def unregister():
    global _index
    _activity.busy = False
    del bpy.types.Object.unity_material_bridge
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    _index = None
