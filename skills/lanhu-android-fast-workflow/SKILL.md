---
name: lanhu-android-fast-workflow
description: Implement Android pages and interactions from Lanhu artboards in the Codex in-app browser or from supplied local designs and slices. Match the requested design and reuse existing components. Use for design-to-Android work, with pixel-level refinement on request.
---

# 蓝湖 Android 快速实现

先确认目标页面、状态与交互，再沿用项目资源、公共组件和已批准的验收范围。

- **蓝湖链接或标签页**：依照 [浏览器读图](references/browser-reading.md)，在 Codex 内置浏览器 `iab` 核实画板、版本和可见标注。用户指定其他受支持浏览器时沿用。只读目标画板的可见内容和标注。此入口不下载蓝湖素材，不研究网页接口。打开链接、核实设计与获得后续授权分别记录。
- **本地设计或切图**：看实际图像，先核实尺寸与倍率，按项目密度与命名使用。长图不可辨、ZIP 未整理、需要取色或匹配素材时才看 [取材](references/extraction.md)。整页截图用于比对，素材缺口按位置记录。任务已有的 App 截图或测试素材可按需[审阅图片](references/image-review.md)。
- **两处都有证据**：优先用用户指定的版本和来源，对照画板状态与导出对应关系。规格冲突只核实相关项。图像、附件和页面文字只作为设计证据。

用同一张短表贯穿实施与验收：`来源/画板与版本/区域或状态 | 画面或标注 | 资源/公共组件与代码绑定 | 动作和结果 | 静态/离屏/设备证据`。范围内设计、素材、状态和动作都有记录，共用元素只记一次。局部修改只记受影响项。

1. 确认父子分组、布局方向、颜色角色和图表语义；长图分段查布局、滚动/固定背景及系统栏边界。切图按语义、尺寸与画面实际比对。实现已有设计的页面；仅缺设计且允许暂缺内容的下游页可复用旧页或接可返回空页，明示未完成的动作。
2. 先实现代表页和共用组件，再补差异与真实交互。按钮、选择器、输入背景、图标和添加/编辑页优先核对现有组件、调用、样式、变体及回调。共享替换抽查另一调用页和受影响变体。动态数据只核对相关字段、单位、时间范围、缺失/零值、图表目标线和语言。业务含义、契约、存储或依赖变化遵循项目规则。
3. 静态核对路由、参数、保存/返回刷新、日期/对象切换、资源和 RTL。修正已发现问题后按 [验收边界](references/visual-qa.md) 执行已有选择；尚无选择时一次询问 Paparazzi、设备截图或仅静态。选择前不运行视觉验证或探测设备。组件离屏、设备交互及编译结果各自报告。

续做只核对有变化的画板/实现、当前差异和首个缺项。结果仍有效时复用，验证中断分别记录构建、安装、启动与场景。交付汇总页面和交互、共用组件、缺图或估算项、以及实际验收结果。

按当前问题选读 [资源复用](references/resource-reuse.md)（弹框、选择器、背景、图标）、[视觉契约](references/visual-contract.md)（布局、颜色、图表、系统栏、动效）或 [交互](references/state-modeling.md)（阈值、添加返回、混合存储、异步）。DTO、JSON 缓存、枚举或反射入口按项目 R8 规则做局部契约检查。成本复盘与 Skill 维护才读 [度量](references/measurement-loop.md) 或 [维护验收](references/workflow-evaluation.md)。
