# Android 开源项目集成

`android-open-source-integration` 用于把现有开源 Android 项目的实际功能集成到目标应用，可追溯来源、核对用户入口并按记录移除。

用户给出具体仓库时，可直接核对其版本、许可证及需要移植的功能。需要选型时，按功能、兼容性、许可证和维护成本比较候选。规划覆盖真实页面、必要资源与依赖、Manifest/R8 变化和移除方式。确认按目标项目的范围执行，沿用已确认的来源或方案。

```text
使用 $android-open-source-integration 评估指定仓库的笔记编辑功能，把可移植范围、许可证、入口和所需改动列成方案，先不写代码。
```

启用开关时使用项目约定的门控及标记，并验证两种状态的入口行为。Insert qc 工作流沿用 `isInsertQcEnabled()` 或已确认的项目开关，使用 `Insert qc start/end` 标记并更新 `docs/insert_qc_sources.md`。来源选择、实现和交付检查见 [执行流程](SKILL.md)。
