# AndroidSampleSkill

面向 Android 工程与智能体协作流程的可复用 Codex Skills 集合。本仓库只收录由 [ahiwey](https://github.com/ahiwey) 编写和维护的 Skill，不包含本机 Codex 环境中安装的第三方 Skill。

仓库维护版本 `0.1.5`（[VERSION](./VERSION)）。AndroidEasyRules 使用其独立版本号。

## 版本记录

### 0.1.5 — 2026-12-04

- `lanhu-android-fast-workflow` 改为通过 Codex 内置浏览器读取目标画板及可见标注，移除蓝湖下载和本地设计导出包入口。
- 增加画板版本、填充与图层透明度、长页背景和授权验收规则。已完成 Skill 自测、独立行为演练、浏览器实操及代表场景离屏对照。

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
| `QRingSDkSampleSkill` (`qring-sdk-sample-skill`) | clean 后压缩固定八项 Sample 文件，导出中英文 PDF、收集 SDK AAR 并生成交付 ZIP；记忆输出目录。 | QRing Sample 对外打包、修改打包目录、版本回退和交付文件校验。 | [执行流程](./skills/qring-sdk-sample-skill/SKILL.md) |
| `lanhu-android-fast-workflow` | 用 Codex 内置浏览器直接读取蓝湖画板与标注，复用 Android 公共组件和项目资源，按授权验收。 | 几页 Android UI、主要交互与状态切换的快速实现和局部精修。 | [打开文档](./skills/lanhu-android-fast-workflow/README.md) |
| `multilingual-faq-sync` | 将 FAQ 的增删改按英语结构坐标快速同步到默认 11 个语言 JSON，自动处理编号、占位符和一致性验证。 | `q_cn/q_en` 等 FAQ 多语言维护、批量新增、删除、更新与结构修复。 | [打开文档](./skills/multilingual-faq-sync/README.md) |
| `android-string-resource-audit` | 审计、补齐并安全排序 Android 多语言 `strings.xml`，检查占位符、编码、乱码和键顺序。 | 缺失翻译、英文回退、批量同步 `values-*`、资源排序。 | [打开文档](./skills/android-string-resource-audit/README.md) |
| `android-open-source-integration` | 规划并实施可追溯、可访问、可移除且符合许可证要求的 Android 开源代码集成。 | 集成 GitHub Android 项目、页面、资源、依赖或模块。 | [打开文档](./skills/android-open-source-integration/README.md) |
| `android16-adaptation` | 审计、实施和验证 Android 16 / API 36 兼容性及发布就绪状态。 | 升级 SDK 36、edge-to-edge、预测性返回、16 KB、平板/折叠屏适配。 | [打开文档](./skills/android16-adaptation/README.md) |
| `commit-migration` | 将提交、分支或另一仓库中的指定文件等价迁移到当前 Android 分支，并适配包名、资源和 Manifest。 | 跨分支、跨品牌或跨仓库移植改动。 | [打开文档](./skills/commit-migration/README.md) |
| `optimize-agent-workflow` | 从近期任务证据中定位返工、耗时和 Token 浪费，并安全改进规则、Prompt 与工作流。 | 智能体任务复盘、持续优化、规则治理。 | [打开文档](./skills/optimize-agent-workflow/README.md) |
| `reasoning-playbooks` | 展示、选择并执行 12 种常用推理与决策方法。 | 概念解释、事实核查、方案比较、系统调研和最小实验。 | [打开文档](./skills/reasoning-playbooks/README.md) |
| `android-r8-release-audit` | 审计与修复 R8 优化、混淆、代码/资源缩减和保留规则，分阶段验证产物与运行路径。 | Release 优化、ProGuard/consumer rules 排查、反射与序列化异常。 | [执行流程](./skills/android-r8-release-audit/SKILL.md) |
| `zentao-bug-fix` | 按条件读取禅道 Bug、排除已修复问题，支持每个 Bug 新建侧栏聊天并行修复，由主聊天验收、写回并汇总结果。 | 指定编号或按未确认/已确认筛选；多任务默认最多 3 条，保留设备授权与可配置完成状态。 | [执行流程](./skills/zentao-bug-fix/SKILL.md) |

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
