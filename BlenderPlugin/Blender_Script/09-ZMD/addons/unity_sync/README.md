# Unity 材质同步（仅参数与贴图）

独立 Blender 插件。指定本地 Unity 工程路径后，插件直接读取工程中的 `.meta`、`.mat` 文件，按 **Blender 材质名** 找到同名 Unity 材质，把参数和贴图写入 Blender 材质中**已经配置好的节点**。

插件不再复制或应用 `ZMD_Lit_Two.blend` 模板节点，材质节点需要提前在 Blender 中配置好。

不再依赖 FlowServer、NATS 或已打开的 Unity 客户端，也不需要安装任何 Python 第三方库。

## 适用环境

- Blender：`5.2.0` 或更高版本。
- Unity：使用 `HGRP/Lit` Shader 时支持完整参数映射；其他 Shader 会按通用属性尽力同步并给出警告。
- Blender 中的目标对象：Mesh。选中同步可处理任意名称的 Mesh，选中父级时会递归处理子级 Mesh。
- 材质名：Blender 材质名需要与 Unity `.mat` 文件名一致（不区分大小写），例如 `M_Wood`、`M_Wood.001` 都会匹配 `M_Wood.mat`。
- 贴图：独立的图片资源（`.png`、`.tga`、`.tif`、`.exr` 等）。FBX 内嵌贴图暂不支持。
- Unity 工程使用文本序列化（`Project Settings > Editor > Asset Serialization` 为 `Force Text`）。二进制序列化的 `.mat` 无法解析。

## 安装

1. 打开 Blender：`编辑 > 偏好设置 > 插件 > 从磁盘安装`。
2. 选择 `unity_sync.zip`。
3. 勾选 `Unity 材质同步（仅参数与贴图）`。
4. 如果安装过旧版 `unity_material_sync`（含 1.0.4）或 Flow 版插件，请先禁用或移除，避免出现两个同名面板和 Operator。
5. 在 3D 视图按 `N`，打开侧边栏的 `Unity 材质` 标签页。

## 快速使用

1. 在 `Unity 工程` 字段选择工程根目录（包含 `Assets`、`ProjectSettings` 的那一层）。也可以选择 `Assets` 目录，插件会自动回到工程根目录。
2. 点击 `建立/刷新 GUID 索引`。默认按 Bridge 范围扫描：`Assets` 下的材质 / 贴图 / Shader，加 `Packages`、`Library/PackageCache` 中的 Shader。
3. 确认 Blender 材质名与 Unity `.mat` 文件名一致（`M_Wood.001` 会按 `M_Wood` 查找）。
4. 确认材质中已经配置好贴图节点和 Shader 节点；插件只写值，不创建或复制节点。
5. 在场景中选中目标 Mesh，或选中包含多个 Mesh 的父级对象。
6. 点击 `同步选中材质`。
7. 完成后会弹出结果，完整日志写入文本块 `Unity材质同步报告`。报告中的 `Blender 材质 -> Unity 材质` 段可以直接核对匹配结果。
8. 最近一次同步和帮助入口收在 `更多` 子面板中，默认折叠，点击标题展开。

## 工作方式

### 1. GUID 索引

Unity 为每个资源生成同名 `.meta` 文件，其中包含 32 位 GUID。插件按“扫描范围”建立 `GUID -> 资源相对路径` 索引，同时生成 `.mat` 文件名索引。整个过程只读，不修改 Unity 工程。

默认范围为 **Assets + Shader 包（Bridge）**：

- `Assets/`：递归索引 `.mat`、`.shader` / `.shadergraph`、图片资源。
- `Packages/`：只索引 `.shader` / `.shadergraph`。
- `Library/PackageCache/`：只索引 `.shader` / `.shadergraph`，作为 Shader 的最后兜底。
- **材质、贴图不会再从 `Packages` 或 `Library` 中读取。**

如果希望 `Packages` 里的材质 / 贴图也能被找到，可在插件偏好设置中把 `扫描范围` 改为 **Assets + Packages 全部**。

索引缓存在 Blender 用户配置目录的 `unity_material_sync` 文件夹内，按工程和扫描范围分别缓存，不写入工程。新增、删除或移动资源，或者切换扫描范围后，需要点击一次 `建立/刷新 GUID 索引`。1.0.3 的索引不再包含 Prefab，旧缓存会自动失效并重建。

### 2. 从 Blender 材质名找到 Unity 材质

同步不再读取 Prefab 的 Renderer 和材质槽顺序。每个 Blender 材质独立按名称匹配：

- 取 Blender 材质名，去掉 Blender 自动生成的 `.001` 副本后缀。
- 在索引中查找同名 `.mat` 文件，不区分大小写。
- 同一材质被多个对象或槽位共用时只同步一次，其它槽位直接复用。
- 如果工程中有多个同名 `.mat`，优先使用该材质上次同步记录的 Unity 路径；没有记录时选择 `Assets` 下路径层级最浅的一个，并在报告中给出警告。
- 找不到同名 `.mat` 时，该材质会报错并跳过，不影响其它材质。
- 同步不会修改 Blender 材质名，保证下次仍能按名称匹配。

### 3. 从材质找到贴图

解析 `.mat` 的 `m_SavedProperties`：

- `m_TexEnvs`：贴图 GUID、Tiling、Offset、UV Set。
- `m_Floats` / `m_Ints` / `m_Colors`：Shader 参数。
- 支持材质变体 `m_Parent`，先继承父材质再应用子材质覆盖。
- 贴图 GUID 再通过索引解析为本地文件路径。

### 4. 写入现有材质

插件不会创建材质、复制节点或替换 Node Tree，只向对象当前材质中已有的节点写值：

- 按节点名 / 标签匹配 `Color`、`NRO`、`Mask`、`本体法线`、`细节贴图`、`自发光` 图片节点，写入贴图。
- 按节点名 / 标签匹配名称包含 `Shader` 的节点，写入 Tiling、Offset、UV 通道、固有色、金属度、粗糙度、法线强度、细节、自发光、透贴等参数。
- 材质数据块、材质名和材质槽引用保持不变。
- 节点不存在时保留原状并记录警告；`Color`、`NRO` 图片节点是必需项。

贴图颜色空间：

- 固有色、自发光：`sRGB`。
- 法线、Mask、本体法线、细节：`Non-Color`。
- 如果 TextureImporter 标记为 Linear 或 NormalMap，也会使用 `Non-Color`。

## 命名与匹配规则

- `同步选中材质` 可以处理任意名称的 Mesh；选中父级时会递归处理子级 Mesh。
- 名称以 `_shadowProxy` 结尾的 Mesh 会被隐藏并跳过。
- Blender 自动生成的 `.001` 后缀只在匹配 Unity 材质时忽略，材质本身不会被改名。
- 材质名必须与 Unity `.mat` 文件名一致；匹配不区分大小写，但不做空格 / 下划线互换。

## 支持的材质参数

请提前在材质中配置对应节点和输入接口，插件只写入已存在的接口：

- 固有色：Tiling、Offset、UV、底色、底色覆盖贴图颜色、固有色变亮。
- NRO：Tiling、Offset、UV、法线强度、本体法线开关 / 强度 / AO 强度。
- PBR：Shader 模式、金属度、Specular、最小 / 最大粗糙度、AO 强度。
- 自发光：通道、UV、单 / 四通道、不受固有色影响、HDR 颜色及分通道颜色。
- 细节：混合模式、Tiling、Offset、UV、蒙版通道、法线强度、PBR 覆盖程度。
- 三通道混合：Tiling、Offset、UV、R/G/B 颜色、缩放、偏移、粗糙度、金属度。
- 透贴：通道、Clip Threshold。

材质缺少某个接口时会保留原值并记录警告，其余参数继续同步。

## 已知限制

- `HGRP/Lit` 为完整映射；其他 Shader（含 ShaderGraph）只按通用属性尽力同步，可能缺少专用参数。
- 默认扫描范围下，`Packages` / `Library/PackageCache` 中的材质、贴图不会被索引；只有 Shader 支持这些目录。需要时请切换扫描范围到“Assets + Packages 全部”。
- Blender 版本必须为 5.2.0 及以上。
- Unity 资源必须是文本序列化（Force Text）。
- 贴图必须是独立图片资源；FBX 内嵌贴图、RenderTexture 等暂不支持。
- 材质名必须与 `.mat` 文件名一致；如果 Unity 资源名和材质内部 `m_Name` 不同，以文件名为准。
- 工程中同名 `.mat` 很多时只能自动选择其中一个；建议让材质文件名保持唯一。
- 材质节点的 UV 下拉只有 `UV0` / `UV1`，使用 UV2 及以上时会收到警告并保留原值。
- 三通道 Mask 的 `Legacy` / `G With Normal` 分支未接入节点，只同步 `Off` 和 R/G/B 参数。
- 材质节点由用户自行维护；插件不会补齐缺失节点或重建 Node Tree。

## 常见问题

### 提示“尚未建立 GUID 索引”

先点击 `建立/刷新 GUID 索引`。如果工程资源有增删，也需要刷新。

### 提示“工程中找不到名为…的 .mat 材质”

检查：

- 工程路径是否选到了包含 `Assets` 的根目录。
- Blender 材质名是否与 Unity `.mat` 文件名相同（不区分大小写）。
- 材质是否在 `Assets` 或 `Packages` 下；默认 Bridge 范围不会索引 `Packages` 里的材质。
- 新增或移动材质后，是否重新点击了 `建立/刷新 GUID 索引`。

### 提示“工程中有多个同名材质”

Unity 允许不同目录下存在同名 `.mat`。插件会优先使用该材质上次同步记录的路径，否则选择 `Assets` 下层级最浅的一个并发出警告。建议在 Unity 中保证材质文件名唯一；也可以先手动同步一次，让材质记住正确路径。

### 提示“资源采用 Unity 二进制序列化”

在 Unity 中打开 `Project Settings > Editor > Asset Serialization`，把 `Mode` 改为 `Force Text`，等待 Unity 重新序列化后再刷新索引。二进制资源无法用文本解析器读取。

### 提示“材质缺少贴图节点”

插件找不到名为 `Color` / `NRO`（或对应别名）的图片节点。请提前在材质中配置好这些节点；`Color` 和 `NRO` 是必需项，缺失时该材质不会同步。

### 提示“Shader 不在完整映射列表”

`HGRP/Lit` 会使用完整参数映射。其他 Shader（例如 `Shader Graphs/...`、URP/Lit、Standard）会按 `_BaseMap`、`_BumpMap`、`_BaseColor`、`_Metallic` 等通用属性尽力同步，并记录一条警告。结果可能缺少专用参数或枚举；如果要求完全一致，请在 Unity 中改用 `HGRP/Lit` 材质。

### 提示“贴图是模型内嵌资源”

Unity 的 `.mat` 可能引用 FBX 内部的贴图（GUID 指向 `.fbx`）。插件不会解析 FBX 内部资源。请在 Unity 中把贴图导出为独立图片，或让材质引用独立贴图。

### 三通道 Mask 的 Legacy / G With Normal

材质节点中的 `混合_三通道Mask贴图 - 仅PC` 只支持 `不启用` 和 `Off` 两个分支。Unity 材质使用 `Legacy` 或 `G With Normal` 时，插件会保留原值并记录警告。`Off` 模式和 R/G/B 参数可以正常同步。

### 索引很慢

第一次扫描需要遍历 Assets（Bridge 范围还会遍历 Packages / Library/PackageCache 中的 Shader），并读取相关类型的 `.meta`，大型工程可能需要几秒到几十秒。之后会读取缓存。缓存位于 Blender 用户配置目录，不会写入工程。

### 同步后材质仍显示原贴图

- 检查贴图文件是否能在本机访问。
- 检查 `Color` / `NRO` / `Mask` 等节点是否已经配置在材质中，节点名或标签是否匹配。
- 查看文本块 `Unity材质同步报告` 中的警告，尤其是“材质缺少贴图节点”和“材质缺少参数”。
- 重新执行一次同步；相同路径、相同颜色空间的贴图会复用，不会重复生成 `.001` 图片。

## 目录结构

```text
unity_material_sync_only/
  __init__.py
  operators.py
  panel.py
  preferences.py
  properties.py
  project.py
  assets.py
  material_data.py
  material_sync.py
  sync_service.py
  uv_utils.py
  yaml_parser.py
  documentation.py
  README.md
  docs/index.html
```

## 说明

- 插件只读取 Unity 工程，不写入、不修改 Unity 资源。
- 不访问网络，不启动外部进程。
- 索引缓存可以在插件偏好设置中查看路径。
- 只修改当前材质已有节点的参数和贴图，不创建或复制节点。
- 适配 Blender 5.2.0 及以上版本。

## 版本

### 1.1.0

- 删除材质模板应用逻辑：不再读取、复制或清理 `ZMD_Lit_Two.blend` 节点。
- 删除 `template_material.py` 和打包的 `.blend` 模板文件。
- 只保留 Unity `.mat` 参数、贴图解析和向现有材质节点写值的逻辑。
- 材质缺少 `Color` / `NRO` 贴图节点时直接报错，其余缺失接口保留原值并警告。
- 面板提示改为“写入已配置的节点，不复制模板节点”。

### 1.0.4

- 删除 `同步场景 LOD0` 按钮、Operator 和场景批量同步脚本。
- 面板只保留 `同步选中材质` 一个同步入口。
- 最近一次同步、查看报告、复制报告、帮助和文档入口收进默认折叠的 `更多` 子面板。

### 1.0.3

- **取消 Prefab 材质槽同步**，不再读取 Prefab / Renderer / 材质槽顺序。
- 改为按 Blender 材质名匹配同名 Unity `.mat`；自动忽略 Blender 的 `.001` 副本后缀。
- 同一材质被多个槽位复用时只同步一次。
- 同名材质优先使用上次同步路径；无记录时选择 `Assets` 下层级最浅的材质并警告。
- 同步不再修改 Blender 材质名，材质槽引用保持不变。
- 索引不再扫描 `.prefab`，只索引 `.mat`、Shader 和图片；旧索引缓存自动失效。
- `同步选中材质` 不再要求 Mesh 名称以 `_lod数字` 结尾。
- 同步报告新增 `Blender 材质 -> Unity 材质` 对照段。

### 1.0.2

- 新增“扫描范围”设置，默认改为 Bridge 方式：Prefab / 材质 / 贴图只扫 `Assets`，Shader 额外扫 `Packages` 和 `Library/PackageCache`。
- 保留“Assets + Packages 全部”模式，可切回原来的扫描范围。
- 索引缓存按工程 + 扫描范围区分；切换范围后需重建索引。
- 只索引相关资源类型（Prefab、材质、Shader、图片），减少 `.meta` 读取量。

### 1.0.1

- 修复 Unity 折行写入的内联映射（`{fileID: ..., guid: ...,` 换行 `type: 3}`）解析失败。
- 兼容内联映射 / 序列末尾逗号。
- 非 `HGRP/Lit` Shader 改为按通用属性尽力同步并警告。

### 1.0.0

- 从 Flow 查询版改为本地 GUID 解析版。
- 新增 Unity 工程路径设置、GUID 索引与索引缓存。
- 新增 Prefab / 嵌套 Prefab / 材质变体解析。
- 新增按 GUID 解析贴图、Tiling / Offset / UV Set、TextureImporter 颜色空间。
- 新增场景 LOD0 批量同步、同步报告与复制报告。
- 保留原有模板材质、材质槽原地更新、UV 通道规范化逻辑。
