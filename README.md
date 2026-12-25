# AndroidSampleSkill

面向 Android 工程与智能体协作流程的可复用 Codex Skills 集合。本仓库只收录由 [ahiwey](https://github.com/ahiwey) 编写和维护的 Skill，不包含本机 Codex 环境中安装的第三方 Skill。

仓库维护版本 `0.6.0`（[VERSION](./VERSION)）。AndroidEasyRules 使用其独立版本号。

## 个人 AI 知识库与 Windows 阅读助手

[personal-ai-knowledge 1.1.0](skills/personal-ai-knowledge/SKILL.md) 管理这台电脑上的对话采集、Obsidian 知识库、每日内容和加密备份。[个人知识助手 1.0.2](https://github.com/ahiwey/personal-ai-assistant) 是独立维护的 Windows 托盘程序，负责提醒、阅读和已读标记，使用同一份发布记录。提前生成和每天的本机计划共用一套去重规则。

1. 按[使用指南](skills/personal-ai-knowledge/references/使用指南.md)安装 Skill。选择它并输入「应用」，核对已有配置，补齐缺失的程序和当前 Windows 用户的快捷方式。第一次安装助手需要私有项目读取权限或匹配的离线源码。
2. 双击桌面「今日阅读」打开文章。左键点托盘图标查看今天、历史和任务。也可以选择 Skill 输入「打开」「历史」「任务」。
3. 在面板点「提前生成」，或选择 Skill 输入「文章」「图片」「视频」。同日已有内容时复用。切换 Codex 账号不影响本机阅读，新生成需要可用的 Codex 登录。

本分支仅提供 Skill 代码、模板和安装校验信息。助手源代码保存在独立私有仓库。个人对话、阅读状态、登录凭据与备份密钥都不应提交到代码仓库。

## 版本记录

### 0.6.0 — 2026-12-22

- `android-open-source-integration` 将接入专用字符串统一追加到默认 `res/values/strings.xml` 末尾，逐条设置 `translatable="false"`。保留宿主已有文案和翻译，升级时检查是否重新带入限定目录副本。
- 提供来源记录、标记和移除残留的离线检查。使用 `--string-prefix` 可检查接入专用字符串的位置、属性和重复定义。

### 0.5.0 — 2026-12-22

- 新增 `android-background-guide-recorder`，支持三星 One UI 8 中文环境下 QRing Pro 后台运行与锁定应用指南的预演、通知清理、录制、恢复和验收。
- 成片保留手机原有的操作反馈，无手掌叠加。审核后直接导出到应用项目的 `docs/android-background-guide-recorder/`，旧录制可从原片离线重新生成。

### 0.4.0 — 2026-12-17

- `lanhu-android-fast-workflow` 按入口、状态和区域核对差异记录，复验前重查最新决定。覆盖检查器按区域核验保留依据，按问题编号合并待决项。
- 多页对齐后集中询问是否逐项截图并新建独立对话，按选择提供当前实现、问题位置和差异依据，避免重复创建。规则与 Skill 维护仅使用离线样例。

### 0.3.3 — 2026-12-15

- `lanhu-android-fast-workflow` 在当前稿缺图或状态不符时，先查同款画板，再只读查找历史版本。分开记录验收版本和切图来源，仅对匹配的状态使用历史原件。

### 0.2.0 — 2026-12-14

- 蓝湖工作流支持按指定来源读取内置浏览器画板或本地设计图与切图。禅道修复按本次授权分别执行视觉验收和字段写回。
- Android 16 适配区分局部兼容问题和发布验收。R8 审计区分日常模型变更与全面审计，提交迁移按实际影响选择检查项。
- 工作流复盘支持直接分析单次失败。精简开源集成、FAQ 同步、QRing 示例打包和推理菜单的使用说明。
- `ppt-bugfix-workflow` 按指定幻灯片追踪问题、实际修复路径和验收证据，分别记录静态、截图和运行结果。

### 0.1.5 — 2026-12-04

- `lanhu-android-fast-workflow` 改为通过 Codex 内置浏览器读取目标画板及可见标注，移除蓝湖下载和本地设计导出包入口。
- 增加画板版本、填充与图层透明度、长页背景和授权验收规则。已完成 Skill 自测、独立行为演练、浏览器实操及代表场景离屏对照。

### 0.1.4 — 2026-12-02

- `zentao-bug-fix` 从内置浏览器打开禅道并区分标签页打开、页面读取和登录状态。明确指定浏览器时使用该入口。
- 补齐资料缺失与产品预期冲突的处理，并按当前授权区分调整验收、跳过整条、写回被拦和设备断线续做。

### 0.1.3 — 2026-11-26

- `commit-migration` 根据最近 20 次使用记录前移 R8 检查，按目标变体核对序列化契约、依赖规则和规则接入，只补有证据的缺口。
- 迁移前沿目标调用方检查权限、设备回读、SDK 消费方及 UI 宿主约束。Quick 小改继续使用定向检查。
- 新增嵌套缓存、AAR consumer rules 和发布变体权限与弹框三个回归案例，独立推演覆盖这三例及 Quick 小改。

### 0.1.2 — 2026-11-10

- 新增 QRingSDkSampleSkill：执行 clean、压缩固定八项 Sample 工程内容、导出中英文 PDF、收集 SDK AAR 并生成对外交付 ZIP。
- 支持持久保存输出目录、当前 SDK 优先与数字版本回退，以及同版本旧交付包保留。
- 增加 PDF 标题、代码块、表格单元格完整性与 ZIP 校验，修复表格代码中管道符导致内容丢失的问题；14 项测试及真实打包验证通过。

### 0.1.1 — 2026-11-04

- Lanhu 工作流要求新增弹框先复用公共样式，样式偏离沿用明确批准或集中确认。
- R8 审计新增普通开发的局部序列化检查，覆盖嵌套枚举、反射模型、泛型和旧缓存。
- 补齐设置保存/回显/迟到回包与迁移目标样式、模型保留规则检查；增加代表案例及反例。

## Skills 一览

| Skill | 主要功能 | 适用场景 | 详细说明 |
| --- | --- | --- | --- |
| `android-background-guide-recorder` | 预演、录制并检查三星 QRing Pro 中文后台指南，导出无手掌视频。 | 后台运行、锁定应用和原片重新导出。 | [执行流程](./skills/android-background-guide-recorder/SKILL.md) |
| `QRingSDkSampleSkill` (`qring-sdk-sample-skill`) | clean 后压缩固定八项 Sample 文件，导出中英文 PDF、收集 SDK AAR 并生成交付 ZIP；记忆输出目录。 | QRing Sample 对外打包、修改打包目录、版本回退和交付文件校验。 | [执行流程](./skills/qring-sdk-sample-skill/SKILL.md) |
| `lanhu-android-fast-workflow` | 从蓝湖读取画板、标注并按授权下载所需切图，也支持本地素材。 | Android 页面实现、禅道 UI 问题修复、交互与跳转验收。 | [打开文档](./skills/lanhu-android-fast-workflow/README.md) |
| `multilingual-faq-sync` | 将 FAQ 的增删改按英语结构坐标快速同步到默认 11 个语言 JSON，自动处理编号、占位符和一致性验证。 | `q_cn/q_en` 等 FAQ 多语言维护、批量新增、删除、更新与结构修复。 | [打开文档](./skills/multilingual-faq-sync/README.md) |
| `android-string-resource-audit` | 审计、补齐并安全排序 Android 多语言 `strings.xml`，检查占位符、编码、乱码和键顺序。 | 缺失翻译、英文回退、批量同步 `values-*`、资源排序。 | [打开文档](./skills/android-string-resource-audit/README.md) |
| `android-open-source-integration` | 规划并实施可追溯、可访问、可移除且符合许可证要求的 Android 开源代码集成。 | 集成 GitHub Android 项目、页面、资源、依赖或模块。 | [打开文档](./skills/android-open-source-integration/README.md) |
| `android16-adaptation` | 审计、实施和验证 Android 16 / API 36 兼容性及发布就绪状态。 | 升级 SDK 36、平台行为变化及 16 KB 发布核对。 | [打开文档](./skills/android16-adaptation/README.md) |
| `commit-migration` | 将提交、分支或另一仓库中的指定文件等价迁移到当前 Android 分支，并适配包名、资源和 Manifest。 | 跨分支、跨品牌或跨仓库移植改动。 | [打开文档](./skills/commit-migration/README.md) |
| `optimize-agent-workflow` | 从单次失败或跨任务样本定位返工、耗时和 Token 浪费，验证规则与工作流改进。 | 智能体任务复盘、持续优化、规则治理。 | [打开文档](./skills/optimize-agent-workflow/README.md) |
| `reasoning-playbooks` | 展示、选择并执行 12 种常用推理与决策方法。 | 概念解释、事实核查、方案比较、系统调研和最小实验。 | [打开文档](./skills/reasoning-playbooks/README.md) |
| `android-r8-release-audit` | 审计与修复 R8 优化、混淆、代码/资源缩减和保留规则，分阶段验证产物与运行路径。 | Release 优化、ProGuard/consumer rules 排查、反射与序列化异常。 | [执行流程](./skills/android-r8-release-audit/SKILL.md) |
| `ppt-bugfix-workflow` | 按指定幻灯片核对问题、修复路径和验收证据。 | 根据测试人员提供的 PPT 或 PPTX 修复问题、复查结果。 | [执行流程](./skills/ppt-bugfix-workflow/SKILL.md) |
| `zentao-bug-fix` | 按条件读取禅道 Bug、排除已修复问题，明确要求多任务才分开处理，按本次授权验收、写回并核对结果。 | 指定编号或按未确认/已确认筛选；多任务默认最多 3 条，保留设备授权与可配置完成状态。 | [执行流程](./skills/zentao-bug-fix/SKILL.md) |

独立项目 [AndroidEasyRules](https://github.com/ahiwey/AndroidEasyRules) 仍以其原仓库为准，本仓库只提供链接，不重复收录。 Android 分流、布局修复与验证 Skill [android-fast-workflow](https://github.com/ahiwey/AndroidEasyRules/blob/main/plugins/android-easy-rules/skills/android-fast-workflow/SKILL.md) 也在该仓库维护。

## 安装

克隆仓库：

```powershell
git clone https://github.com/ahiwey/AndroidSampleSkill.git
Set-Location AndroidSampleSkill
```

将一个 Skill 安装到 Codex 默认 Skill 目录：

```powershell
$skillRoot = Join-Path $env:USERPROFILE ".codex\skills"
Copy-Item -Recurse -LiteralPath ".\skills\android-string-resource-audit" -Destination $skillRoot
```

需要安装其他 Skill 时，将 `android-string-resource-audit` 替换为 `skills/` 下对应的目录名。覆盖已安装版本前，请先检查或备份目标目录。

## 使用

在 Codex Prompt 中使用 `$skill-name` 显式调用：

```text
Use $android-string-resource-audit to audit app/src/main/res and safely reorder locale strings.xml files.
```

也可以直接描述任务；当请求符合 `SKILL.md` 中的触发条件时，Codex 可自动选择对应 Skill。每个 Skill 的详细文档提供了可复制的 Prompt、执行流程和注意事项。

## 仓库约定

- Keep each skill self-contained under `skills/<skill-name>/`.
- Keep only reusable instructions, scripts, references, assets, and `agents/openai.yaml` inside a skill.
- Validate every `SKILL.md` before publishing.
- Do not add system, plugin-cache, Google-authored, OpenAI-authored, or third-party skills to this repository.
- Never commit credentials, project secrets, generated build output, or private application source.

## 许可证

本项目采用 [MIT License](LICENSE)。
