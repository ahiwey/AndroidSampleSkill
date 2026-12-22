# Android 开源功能集成

用 `$android-open-source-integration` 把 GitHub 等来源的开源功能接入已有 Android 应用。可从候选比较开始，也可以给定仓库、版本和功能直接评估。已经接入的功能支持升级、只读复核或按来源移除。

## 常用请求

```text
使用 $android-open-source-integration 给当前 App 找两个开源项目，覆盖阅读、书签列表和编辑。不能升 minSdk，保留 XML。先列推荐、源码证据和缺口。
```

```text
使用 $android-open-source-integration 把指定仓库的编辑器接到笔记详情页。只要编辑和保存，走现有 Insert qc 开关，关闭时保持原行为。
```

```text
使用 $android-open-source-integration 将已接入的编辑器从 v1 升到 v2。保留本地自动保存修复，先评估兼容性、升级差异和回退条件。
```

```text
使用 $android-open-source-integration 只读检查 notes 移除后的残留。列出文件、行号和依据，确认 catalog 仍在用的共享项。
```

## 如何复查

- [执行流程](SKILL.md)会按请求选取步骤。用户指定的数量按实际可用来源、可达功能或资源引用核算。
- 沿用项目的开关和记录方式。`Insert qc` 使用约定的 `isInsertQcEnabled()` 或等价开关、成对注释和 `docs/insert_qc_sources.md`。普通接入无需强加开关。
- 引入的专用字符串只放在默认 `res/values/strings.xml` 末尾，每条设置 `translatable="false"`。沿用宿主既有翻译的键保持不变。检查时可指定专用前缀，例如 `--scope app --string-prefix insert_qc_`。
- [离线检查](references/checks.md)使用 Python 标准库核对标记、来源路径和移除线索。支持没有结构化记录的旧项目。静态检查无法证明设备上的入口、发布包行为或授权状态。
- [来源与验收模板](references/output_templates.md)说明如何保留上游版本、素材依据、本地适配与移除范围。
