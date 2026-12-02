# Unity 材质同步（本地 GUID 版）

独立 Blender 插件。指定本地 Unity 工程路径后，插件直接读取工程中的 `.meta`、`.prefab`、`.mat` 文件，通过 GUID 找到 Prefab → 材质 → 贴图，再写入 `ZMD_Lit_Two.blend` 模板材质。

不再依赖 FlowServer、NATS 或已打开的 Unity 客户端，也不需要安装任何 Python 第三方库。

## 适用环境

- Blender：`5.2.0` 或更高版本（模板用到了 Blender 5.2 的 Closure / Bundle / Menu 节点）。
- Unity：使用 `HGRP/Lit` Shader 时支持完整参数映射；其他 Shader 会按通用属性尽力同步并给出警告。
- Blender 中的目标对象：Mesh，名称以 `_lod数字` 结尾，例如 `S_build_map02_floor+1_006_02b_lod0`。
- 贴图：独立的图片资源（`.png`、`.tga`、`.tif`、`.exr` 等）。FBX 内嵌贴图暂不支持。
- Unity 工程使用文本序列化（`Project Settings > Editor > Asset Serialization` 为 `Force Text`）。二进制序列化的 Prefab / `.mat` 无法解析。

## 安装

1. 打开 Blender：`编辑 > 偏好设置 > 插件 > 从磁盘安装`。
2. 选择 `unity_material_sync-1.0.3.zip`。
3. 勾选 `Unity 材质同步（本地 GUID）`。
4. 如果安装过旧版 Flow 版插件，请先禁用或移除旧版，避免快捷键、面板和 Operator 冲突。
5. 在 3D 视图按 `N`，打开侧边栏的 `Unity 材质` 标签页。

## 快速使用

1. 在 `Unity 工程` 字段选择工程根目录（包含 `Assets`、`ProjectSettings` 的那一层）。也可以选择 `Assets` 目录，插件会自动回到工程根目录。
2. 点击 `建立/刷新 GUID 索引`。默认按 Bridge 范围扫描：`Assets` 下的 Prefab / 材质 / 贴图 / Shader，加 `Packages`、`Library/PackageCache` 中的 Shader。
3. 在场景中选中目标 Mesh，或选中包含多个 Mesh 的父级对象。
4. 点击 `同步选中材质`。需要批量处理场景时，展开 `更多` 子面板，点击 `同步场景 LOD0`。
5. 完成后会弹出结果，完整日志写入文本块 `Unity材质同步报告`。`更多` 子面板中的 `查看同步报告` / `复制报告` 可以打开或复制它。

主面板会显示：

- `构建数量`：当前索引的资源总数。
- 构建时间。
- `Prefab` / `材质` / `贴图` 数量。
- 右侧刷新按钮：重新建立当前扫描范围的索引。

## 工作方式

### 1. GUID 索引

Unity 为每个资源生成同名 `.meta` 文件，其中包含 32 位 GUID。插件按“扫描范围”建立 `GUID -> 资源相对路径` 索引，同时生成 Prefab / `.mat` 的文件名索引。整个过程只读，不修改 Unity 工程。

默认范围为 **Assets + Shader 包（Bridge）**，与 `unity_material_bridge` 的扫描方式一致：

- `Assets/`：递归索引 `.prefab`、`.mat`、`.shader` / `.shadergraph`、图片资源。
- `Packages/`：只索引 `.shader` / `.shadergraph`。
- `Library/PackageCache/`：只索引 `.shader` / `.shadergraph`，作为 Shader 的最后兜底。
- **Prefab、材质、贴图不会再从 `Packages` 或 `Library` 中读取。**

如果希望 `Packages` 里的 Prefab / 材质 / 贴图也能被找到，可在插件偏好设置中把 `扫描范围` 改为 **Assets + Packages 全部**。

索引缓存在 Blender 用户配置目录的 `unity_material_sync` 文件夹内，按工程和扫描范围分别缓存，不写入工程。新增、删除或移动资源，或者切换扫描范围后，需要点击一次 `建立/刷新 GUID 索引`。

### 2. 从对象名找到 Prefab

- `S_xxx_lod0` → `P_xxx`
- `SK_xxx_lod0` → `P_xxx`
- 其他前缀：去掉 `_lod数字` 后保持不变。
- 如果对象在 `P_` 开头的父级层级下，优先使用最近的 `P_` 父级名。
- 会尝试 `+1` / `_1` 差异、`__数字_` 实例后缀等候选名。
- 名称匹配不区分大小写。

### 3. 从 Prefab 找到材质

解析 Prefab 中的 GameObject、Transform 和 Renderer：

- 按 GameObject 名匹配 Blender 对象名；自动忽略 Blender 的 `.001` 副本后缀。
- 读取 Renderer 的 `m_Materials` 材质 GUID 列表，按槽位顺序对应。
- 支持嵌套 Prefab：递归读取 `m_SourcePrefab`，并应用 `m_Modifications` 中的材质 / 名称 / 启用状态覆盖。
- 材质槽数量与 Blender 不一致时，会按材质名尝试一一匹配；仍无法匹配则报错并跳过该对象。

### 4. 从材质找到贴图

解析 `.mat` 的 `m_SavedProperties`：

- `m_TexEnvs`：贴图 GUID、Tiling、Offset、UV Set。
- `m_Floats` / `m_Ints` / `m_Colors`：Shader 参数。
- 支持材质变体 `m_Parent`，先继承父材质再应用子材质覆盖。
- 贴图 GUID 再通过索引解析为本地文件路径。

### 5. 写入模板

把 `ZMD_Lit_Two.blend` 的节点复制到对象原有材质中，保持材质数据块和材质槽引用不变，然后写入：

- `Color`、`NRO`、`Mask`、`本体法线`、`细节贴图`、`自发光` 图片节点。
- Tiling、Offset、UV 通道、固有色、金属度、粗糙度、法线强度、细节、自发光、透贴等 Shader 参数。
- 材质名同步为 Unity 材质名；重名时旧材质会让出名称。已经同步过、带 `ums_unity_guid` 标记的材质不会被再次改名，新材质会自动加数字后缀，避免影响其他对象。

贴图颜色空间：

- 固有色、自发光：`sRGB`。
- 法线、Mask、本体法线、细节：`Non-Color`。
- 如果 TextureImporter 标记为 Linear 或 NormalMap，也会使用 `Non-Color`。

## 命名与匹配规则

- 目标 Mesh 必须以 `_lod数字` 结尾；`_lod0`、`_lod1` 等都可以。
- 场景批量同步只处理 `_lod0`，避免同一个 Prefab 的多个 LOD 重复同步。
- 名称以 `_shadowProxy` 结尾的 Mesh 会被隐藏并跳过。
- Blender 自动生成的 `.001` 后缀会在匹配 Prefab、Renderer 和材质名时忽略。
- 材质按 Prefab 的槽位顺序优先；顺序无法对应时才按材质名匹配。

## 支持的模板参数

模板材质已内置以下模块，插件只写入模板中存在的接口：

- 固有色：Tiling、Offset、UV、底色、底色覆盖贴图颜色、固有色变亮。
- NRO：Tiling、Offset、UV、法线强度、本体法线开关 / 强度 / AO 强度。
- PBR：Shader 模式、金属度、Specular、最小 / 最大粗糙度、AO 强度。
- 自发光：通道、UV、单 / 四通道、不受固有色影响、HDR 颜色及分通道颜色。
- 细节：混合模式、Tiling、Offset、UV、蒙版通道、法线强度、PBR 覆盖程度。
- 三通道混合：Tiling、Offset、UV、R/G/B 颜色、缩放、偏移、粗糙度、金属度。
- 透贴：通道、Clip Threshold。

模板缺少某个接口时会保留模板默认值并记录警告，其余参数继续同步。

## 已知限制

- `HGRP/Lit` 为完整映射；其他 Shader（含 ShaderGraph）只按通用属性尽力同步，可能缺少专用参数。
- 默认扫描范围下，`Packages` / `Library/PackageCache` 中的 Prefab、材质、贴图不会被索引；只有 Shader 支持这些目录。需要时请切换扫描范围到“Assets + Packages 全部”。
- Blender 版本必须为 5.2.0 及以上。
- Unity 资源必须是文本序列化（Force Text）。
- 贴图必须是独立图片资源；FBX 内嵌贴图、RenderTexture 等暂不支持。
- 模型 Prefab（FBX 变体）只支持单个 Renderer 的材质覆盖推断；多个 Renderer 时无法确定对应关系。
- 模板的 UV 下拉只有 `UV0` / `UV1`，使用 UV2 及以上的材质会收到警告并保留默认值。
- 三通道 Mask 的 `Legacy` / `G With Normal` 分支未接入模板，只同步 `Off` 和 R/G/B 参数。
- 只扫描 `Assets` 和 `Packages`；`Library/PackageCache` 中的 Shader 不会进入索引。
- 嵌套 Prefab 的 `m_AddedGameObjects` / `m_RemovedComponents` 不会改变 Renderer 列表；复杂的 Prefab 增删对象场景建议在 Unity 中展开后再同步。

## 常见问题

### 提示“尚未建立 GUID 索引”

先点击 `建立/刷新 GUID 索引`。如果工程资源有增删，也需要刷新。

### 提示“工程中找不到 Prefab”

检查：

- 工程路径是否选到了包含 `Assets` 的根目录。
- Mesh 名是否以 `_lod数字` 结尾。
- Prefab 是否在 `Assets` 或 `Packages` 下。
- 父级 `P_` 名称是否正确。
- 如果 Prefab 在 `Library/PackageCache` 中（未复制到 `Packages`），当前索引不会包含它；请把 Shader / 材质放到工程 `Assets` 或 `Packages` 下。

### 提示“资源采用 Unity 二进制序列化”

在 Unity 中打开 `Project Settings > Editor > Asset Serialization`，把 `Mode` 改为 `Force Text`，等待 Unity 重新序列化后再刷新索引。二进制资源无法用文本解析器读取。

### 提示“Shader 不在模板的完整映射列表”

`HGRP/Lit` 会使用完整参数映射。其他 Shader（例如 `Shader Graphs/...`、URP/Lit、Standard）会按 `_BaseMap`、`_BumpMap`、`_BaseColor`、`_Metallic` 等通用属性尽力同步，并记录一条警告。结果可能缺少专用参数或枚举；如果要求完全一致，请在 Unity 中改用 `HGRP/Lit` 材质。

### 提示“贴图是模型内嵌资源”

Unity 的 `.mat` 可能引用 FBX 内部的贴图（GUID 指向 `.fbx`）。插件不会解析 FBX 内部资源。请在 Unity 中把贴图导出为独立图片，或让材质引用独立贴图。

### 提示“材质槽数量不一致”

Prefab 的 Renderer 槽位数量和 Blender 对象材质槽数量不同，且无法按材质名匹配。检查：

- Blender 导入 FBX 时是否合并 / 拆分了材质槽。
- Prefab 是否在 Unity 中改动过材质列表。
- 对象是否选错了 Prefab 或 LOD。

### 模型 Prefab 只有材质覆盖

有些 `P_xxx.prefab` 是 FBX 的 Prefab 变体，Prefab 里只有 `PrefabInstance` 和材质覆盖，没有 Renderer 节点。插件会按覆盖目标分组推断：

- 只有一个 Renderer 分组时，可以正常同步。
- 多个 Renderer 分组时无法确定 Blender 对象对应哪一个，会报错并提示。此时请在 Unity 中把 Prefab 展开为普通 Prefab，或改用显式 Renderer 的 Prefab。

### 三通道 Mask 的 Legacy / G With Normal

当前模板的 `混合_三通道Mask贴图 - 仅PC` 只有 `不启用` 和 `Off` 两个分支。Unity 材质使用 `Legacy` 或 `G With Normal` 时，插件会保留模板默认值并记录警告。`Off` 模式和 R/G/B 参数可以正常同步。

### 索引很慢

第一次扫描需要遍历 Assets（Bridge 范围还会遍历 Packages / Library/PackageCache 中的 Shader），并读取相关类型的 `.meta`，大型工程可能需要几秒到几十秒。之后会读取缓存。缓存位于 Blender 用户配置目录，不会写入工程。

### 同步后材质仍显示模板默认图

- 检查贴图文件是否能在本机访问。
- 检查 `Color` / `NRO` / `Mask` 等节点是否被模板改动过。
- 查看文本块 `Unity材质同步报告` 中的警告。
- 重新执行一次同步；相同路径、相同颜色空间的贴图会复用，不会重复生成 `.001` 图片。

## 目录结构

```text
unity_material_sync/
  __init__.py
  operators.py
  panel.py
  preferences.py
  properties.py
  project.py
  assets.py
  material_data.py
  material_sync.py
  template_material.py
  sync_service.py
  uv_utils.py
  yaml_parser.py
  documentation.py
  ZMD_Lit_Two.blend
  README.md
  docs/index.html
```

## 说明

- 插件只读取 Unity 工程，不写入、不修改 Unity 资源。
- 不访问网络，不启动外部进程。
- 索引缓存可以在插件偏好设置中查看路径。
- 适配 Blender 5.2.0 及以上版本；旧版 Blender 不支持模板中的 Closure / Bundle 节点。

## 版本

### 1.0.3

- 面板改为紧凑的“同步”布局：工程路径、构建数量、构建时间、Prefab / 材质 / 贴图统计、同步按钮。
- 索引统计写入场景设置，重新载入或重建索引后自动刷新。
- 场景同步、同步结果和文档入口收进默认折叠的“更多”子面板。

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
