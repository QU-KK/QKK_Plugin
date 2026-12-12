# 更新说明

## 1.1.0

- 删除材质模板应用逻辑：不再加载、复制或清理 `ZMD_Lit_Two.blend` 节点。
- 删除 `template_material.py` 和打包的模板 `.blend` 文件。
- 只保留 Unity `.mat` 参数、贴图解析和写入现有材质节点的代码。
- 材质需要提前配置好贴图节点和 Shader 节点。
- `Color` / `NRO` 贴图节点缺失时终止该材质同步；其它接口缺失时保留原值并警告。
- 精简 `material_sync.py`：移除模板节点存在性预检查，统一为“材质节点”命名。

## 1.0.4

- 删除 `同步场景 LOD0` 按钮、Operator 和场景批量同步脚本。
- 面板只保留 `同步选中材质` 一个同步入口。
- 最近一次同步、查看报告、复制报告、帮助和文档入口收进默认折叠的 `更多` 子面板。

## 1.0.3

- 取消 Prefab 材质槽同步：不再解析 Prefab、Renderer 和材质槽顺序。
- 改为按 Blender 材质名匹配同名 Unity `.mat`，自动忽略 `.001` 副本后缀。
- 同一材质被多个对象 / 槽位共用时只同步一次。
- 工程有多个同名 `.mat` 时，优先使用上次同步路径，否则选择 `Assets` 下层级最浅的材质并警告。
- 同步不再修改 Blender 材质名，保证后续仍能按名称匹配。
- 索引不再扫描 `.prefab`，只索引 `.mat`、Shader 和图片；索引缓存版本升级，旧缓存需重建。
- `同步选中材质` 可处理任意 Mesh。
- 同步报告新增 `Blender 材质 -> Unity 材质` 对照段。

## 1.0.2

- 新增 `扫描范围` 设置，默认使用 **Assets + Shader 包（Bridge）**：
  - `Assets` 递归索引 Prefab、`.mat`、Shader、图片。
  - `Packages` / `Library/PackageCache` 只索引 Shader。
- 保留 **Assets + Packages 全部** 模式，可切回 1.0.1 的完整扫描范围。
- 索引缓存按“工程 + 扫描范围”区分；切换范围后需要重建索引。
- 只读取相关类型的 `.meta`（Prefab / 材质 / Shader / 图片），减少索引量。

## 1.0.1

- 修复 Unity 将长内联映射折行写入时（例如 `m_Shader: {fileID: ..., guid: ...,` 下一行 `type: 3}`）解析失败的问题。
- 支持内联映射 / 序列末尾的逗号，例如 `{fileID: 0, guid: ..., type: 3,}`。
- 非 `HGRP/Lit` Shader（含 ShaderGraph、URP/Lit、Standard）改为按通用属性尽力同步并记录警告，不再直接失败。

## 1.0.0

- 改为 Blender 独立插件，移除 FlowServer / NATS / FlowEngineSelector 依赖。
- 增加 Unity 工程路径设置，支持选择工程根目录或 `Assets` 目录。
- 扫描 `Assets`、`Packages` 下的 `.meta`，建立 GUID → 资源路径索引并缓存。
- 通过 Prefab 名称定位 Prefab，解析 Renderer 与材质 GUID。
- 支持嵌套 Prefab 的 `m_Modifications` 材质 / 名称覆盖。
- 支持材质变体 `m_Parent` 属性继承。
- 通过贴图 GUID 解析本地图片，读取 `m_Scale`、`m_Offset`、`m_UVSetIndex`。
- 根据 TextureImporter 和贴图槽位设置 sRGB / Non-Color 颜色空间。
- 保留 `ZMD_Lit_Two.blend` 模板、原地更新材质、UV 命名和 Shader 参数映射。
- 新增场景 LOD0 批量同步、同步结果弹窗、报告文本块和复制报告。
- 新增索引建立的模态进度、取消和线程执行，避免长时间卡住界面。
- 新增同名 Prefab、重复 GUID、缺少贴图、材质槽数量不一致等诊断信息。

## 0.2.19（旧 Flow 版）

- 保留原有 Flow 查询、NATS、模板材质和场景同步逻辑，作为迁移来源。
