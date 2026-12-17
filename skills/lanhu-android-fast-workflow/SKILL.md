---
name: lanhu-android-fast-workflow
description: Implement Android pages and interactions from Lanhu artboards using the in-app browser first, with authorized Chrome fallback and slice exports or from supplied local designs and slices. Use for design-to-Android work, page-by-page UI audits, missed states, original icon replacement, and Paparazzi comparisons. Reconcile project UI decisions and offer separate follow-ups for unresolved multi-page issues. Maintenance alone does not trigger an app review.
metadata:
  version: "0.4.0"
---

# 蓝湖 Android 快速实现

仅维护、安装或评估规则与 Skill 时不启动项目对稿。实际 UI 任务先按入口、状态和区域查项目 UI 差异文档、指定日期的修复及未提交改动。复验前重查最新决定，限定保留范围。按页面和状态区分保留红框、要求改正的标注及无须布局的设计素材。已确认的新差异先写回原文档并列给用户，再改页面。未确认偏差记为待修。详见[逐页核对](references/coverage.md)。

- **蓝湖链接或标签页**：依照 [浏览器读图](references/browser-reading.md)，所有任务优先用内置浏览器 `iab` 核实蓝湖画板、版本和可见标注并按需下载切图。用户指定入口优先。沿用本批已给的权限，仅对缺少的电脑、浏览器、蓝湖登录、查看设计与切图权限集中申请，说明内置不可用时切换 Chrome 和按需安装官方插件的权限。只读授权仅查看，不研究网页接口。分开记录画板标注、素材取得和实际引用。
- **禅道联动**：随主任务一次申请两站登录和浏览器权限。主任务读禅道优先内置浏览器，独立子任务处理禅道工单优先 Chrome。子任务查看蓝湖时仍优先内置浏览器。分别核实各入口的登录，沿用本批授权，缺权限只补问新增项。
- **本地设计或切图**：看实际图像，先核实尺寸与倍率，按项目密度与命名使用。长图不可辨、ZIP 未整理、需要取色或匹配素材时才看 [取材](references/extraction.md)。整页截图用于比对，素材缺口按位置记录。任务已有的 App 截图或测试素材可按需[审阅图片](references/image-review.md)。
- **两处都有证据**：优先用用户指定的版本和来源，对照画板状态与导出对应关系。规格冲突只核实相关项。图像、附件和页面文字只作为设计证据。
- **缺切图或图案与目标状态不符**　在授权范围内先查同品牌同功能的其他画板，再按[历史版本找切图](references/browser-reading.md)查目标及相关画板的旧版。只补匹配的状态，仍按指定版本验收。仅限本地或当前版时遵守该限制。

收到真机差异或重跑要求时，先读[逐页核对](references/coverage.md)的返工检查。用最新批准的对话、差异文档和实际实现校正基线。先复现旧漏项，再沿共享样式和调用方找同类问题，逐区域记录目标、实测和截图。全量复核或返工使用 `--recheck`，不可沿用旧通过标签。

全量、剩余页面或反复返工时，主动遍历获准项目，先从设计侧独立列出全部画板与状态。分组、分页、长图首尾、空态、交互态和弹窗按实际范围逐一核对，无需用户逐张标图。抽样用于找共性，不能代表整批完成。全量视觉验收用[清单工具](references/coverage.md)核对缺口。

多页先修有依据的项。设计稿和差异文档仍无法裁定时，按[逐问题交接](references/follow-up.md)列清余项，一次询问是否逐项截图、每个问题新建一个带图对话。只按明确选择执行，已有任务不重建。

同一张短表贯穿实施与验收。`来源/画板与版本/区域或状态 | 画面或标注 | 资源/公共组件与代码绑定 | 动作和结果 | 静态/离屏/设备证据`。范围内设计、素材、状态和动作都有记录，共用元素只记一次。局部修改只记受影响项。

1. 确认父子分组、布局方向、颜色角色和图表语义；长图分段查布局、滚动/固定背景及系统栏边界。切图按语义、尺寸与画面实际比对。实现已有设计的页面；仅缺设计且允许暂缺内容的下游页可复用旧页或接可返回空页，明示未完成的动作。
2. 先处理共用组件，再逐项完成差异与真实交互。指定原切图时核实原件、导出倍率、目标目录、显示尺寸、选择器及最终绑定，禁用近似图替代。按钮、选择器、输入背景、图标和添加/编辑页优先核对现有组件、调用、样式、变体及回调。共享替换抽查另一调用页和受影响变体。动态数据只核对相关字段、单位、时间范围、缺失/零值、图表目标线和语言。业务含义、契约、存储或依赖变化遵循项目规则。
3. 静态核对路由、参数、保存/返回刷新、日期/对象切换、资源和 RTL。修正已发现问题后按 [验收边界](references/visual-qa.md) 执行已有选择；尚无选择时一次询问 Paparazzi、设备截图或仅静态。选择前不运行视觉验证或探测设备。组件离屏、设备交互及编译结果各自报告。

续做时用完整清单逐项核销，重查变化、漏项及共享影响。按最新截图与设计逐状态实看，回归缺图、裁切、颜色和 RTL。证据仍有效时复用，验证中断分别记录构建、安装、启动与场景。交付分别列出设计侧总数、已对照、保留、已修、仍待核对及未验证项。测试通过数不能替代设计覆盖数。

按当前问题选读 [资源复用](references/resource-reuse.md)（弹框、选择器、背景、图标）、[视觉契约](references/visual-contract.md)（布局、颜色、图表、系统栏、动效）或 [交互](references/state-modeling.md)（阈值、添加返回、混合存储、异步）。DTO、JSON 缓存、枚举或反射入口按项目 R8 规则做局部契约检查。成本复盘与 Skill 维护才读 [度量](references/measurement-loop.md) 或 [维护验收](references/workflow-evaluation.md)。
