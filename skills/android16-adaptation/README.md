# Android 16 / API 36 适配

`android16-adaptation` 用于审计、实施、验证并记录 Android 16 / API 36 兼容性和发布就绪状态。

> 需要本地 Android 仓库。未执行的设备、人工或最终产物验证不会被标记为通过。

默认按[已审阅的实施基线](./references/implementation-baseline.md)完成手机应用的 API 36 基础适配：工具链、公共及独立窗口、IME 表单、业务返回、按地址持久化的 BLE 恢复和实际适用的 SDK/权限处理。该文档记录源码核对日期、范围及未验证边界；无需提供某个参考项目或分支才能使用。

完成后必须列出剩余问题及当前提交影响。完整大屏自适应、返回动画和无故障的遗留依赖清理可以延期；OEM/外设/最终原生制品等未验证项保留证据缺口。基础适配完成、当前提交条件和 Google Play 审核结果分别报告，不因后续优化扩大默认交付，也不把实际阻断写成“不影响上架”。

## 何时使用

- 升级 `compileSdk` 或 `targetSdk` 到 36。
- 检查 Android 16 适配是否完成，或准备 API 36 发布。
- 修复由 Android 16/API 36 引发的 edge-to-edge、预测性返回、后台、BLE、局域网或 Intent 行为变化。
- 审计 APK/AAB 中的 16 KB 原生库兼容性。
- 在 Android 16 范围内适配平板、折叠屏、分屏和窗口尺寸变化。
- 核实 Android 16 适配中实际涉及的 Google Fit 使用；健康数据迁移按独立范围执行。
- 在代码完成后生成 Android 16 测试清单。

## 快速使用

只审计、不修改：

```text
使用 $android16-adaptation 审计当前应用的 Android 16 / API 36 适配状态，只读分析，不修改代码、不构建；按 MUST_FIX、CONDITIONAL、NOT_APPLICABLE、DONE、BLOCKED、NOT_VERIFIED 输出证据表。
```

实施适配：

```text
使用 $android16-adaptation 将 app 模块适配到 API 36。先审计，再只修改确认适用的问题，并执行与改动范围匹配的最小验证。
```

发布验收：

```text
使用 $android16-adaptation 检查 release 变体的 Android 16 发布就绪状态，包括最终 APK/AAB、16 KB 原生库、设备与人工门禁；未运行项保持 NOT_VERIFIED 或 BLOCKED。
```

## 四种工作模式

| 模式 | 行为 |
| --- | --- |
| 审计 | 读取并报告，不修改；除非明确要求，否则不构建。 |
| 实施 | 先审计，最小修改适用项，再做成比例验证。 |
| 验证 | 检查已有实现，运行能证明结论的最窄检查。 |
| 发布就绪 | 增加最终 APK/AAB、设备、人工、监控和回滚门禁。 |

## 覆盖范围

- 构建基线：SDK、AGP、Gradle、JDK 和必要依赖版本。
- 系统栏与窗口：edge-to-edge、状态栏、导航栏、刘海、IME 和手势区域。
- 返回行为：预测性返回、页面业务语义和生命周期状态。
- 条件能力：后台任务、BLE、局域网、健康权限、Intent、媒体、文本和无障碍。
- 依赖与 SDK：先核对 AAR/JAR 版本、哈希、Java API、ABI 和实际问题，再决定保留、替换、源码重建或 SDK 补丁。
- 原生代码：最终制品的 ZIP、AAB 元数据及 arm64-v8a/x86_64 的 16 KB 检查；ARMv7 保持既有支持，单纯 4 KB 对齐不提醒、不阻塞。
- 大屏：方向/宽高比限制、响应式布局、折叠状态和窗口重建。
- 独立迁移：只有证据证明项目使用 Google Fit 时，才规划 Health Connect 迁移。

## 工作方式

1. 从目标模块、变体和问题表面开始；窄问题直达对应实现，发布或整档适配才盘点原生库、设备及相关平台条件。
2. 运行只读扫描器，输出带证据的首轮状态表。
3. 先完成 API 36 首发基线，再根据范围处理折叠屏/平板等阶段 B 工作。
4. 只修改已证明适用的问题，保护已有业务行为和用户改动。
5. 按静态检查、编译、测试、制品、模拟器、真机和人工流程分层验证。
6. 使用 `PASS`、`PASS_WITH_RISKS` 或 `BLOCKED` 汇总结论，并列出未验证风险。

运行仓库内扫描器的示例：

```powershell
.\skills\android16-adaptation\scripts\audit-android16.ps1 `
  -ProjectRoot "<Android项目路径>" `
  -AppModule "app"
```

## 可复用库与 SDK 配方

[库与 SDK 预检配方](./references/library-and-sdk-recipes.md)和[候选清单](./references/library-catalog.json)记录来源、哈希、minSdk、ABI、已验证范围及限制。附带本次 Duktape AAR、可复现重建脚本和 BLE 状态事件修改配方；没有 JAR 替换，也不包含私有 RTK SDK。候选 AAR 的 ARM64 RELRO/运行限制明确保留，不能按文件名自动视为完整 16 KB 修复。

```powershell
python .\skills\android16-adaptation\scripts\inspect-native.py <AAR或JAR或APK或AAB>
# 仅完整发布检查时追加 --mode release；默认 ARMv7 只记录原始测量。
```

基础适配与完整 Google Play 上架审核分开验收，不因扩大检查而反复改变已确认的交付范围。

## 测试清单

测试清单不会默认生成。只有实施完成且完成相应自动化或构建验证后，才会询问是否生成正常版（30–40 条）或增强版（超过 100 条）。清单中的人工项初始状态是 `NOT_RUN`，不能代替真实测试证据。

完整规则见 [SKILL.md](./SKILL.md)，审计项见 [audit-checklist.md](./references/audit-checklist.md)，验证与发布门禁见 [verification-and-release.md](./references/verification-and-release.md)，官方基线见 [official-baseline.md](./references/official-baseline.md)。
