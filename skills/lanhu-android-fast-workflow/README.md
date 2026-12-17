# 蓝湖 Android 快速实现

查看蓝湖画板、标注与下载切图优先使用 Codex 内置浏览器，也可使用用户提供的本地设计与切图。与禅道联动时，主任务读禅道优先内置浏览器，独立子任务处理禅道工单优先使用已授权的 Chrome。用户指定入口优先。规则入口见 [SKILL.md](SKILL.md)。

```text
使用 $lanhu-android-fast-workflow 实现指定画板的 Android UI 和交互。
蓝湖链接、浏览器标签或本地素材路径：……
画板名称、版本或页面状态：……
页面与交互范围：……
有验证产物时的保存位置：……
```

1. 先查项目 UI 差异记录与指定修复，补录已确认差异并列出。仅对缺少的浏览器、蓝湖登录与切图权限集中申请。禅道联动时合并申请两站登录，已授权批次沿用。优先在 `iab` 核对画板、版本和可见标注，内置不可用时按授权改用 Chrome 并协助安装所需官方插件，仅在获准后按需下载切图，登录接管和导出见 [浏览器读图](references/browser-reading.md)。已有本地设计或切图时按 [本地整理](references/extraction.md) 核对倍率和素材。只提供本地文件时无需打开浏览器。
2. 全量或续做时先从设计侧列出画板与状态，按[逐页核对](references/coverage.md)用同一张表关联切图原件、显示尺寸、代码绑定和最终截图。缺设计、标注或素材时标明具体位置。
3. 完成实现和最小静态检查后，沿用本范围授权的视觉验证；尚未选择时询问 Paparazzi、设备截图或仅静态。细节见 [验收](references/visual-qa.md)。

4. 复验前重读适用条目。多页中设计和差异记录均未解决的项，按[逐问题交接](references/follow-up.md)集中询问是否截图并分别新建对话。只做维护时使用离线样例。

## 独立维护工具

路径相对 Skill 目录。图片脚本仅审阅任务已有的 App 或测试图片，详见 [图片审阅](references/image-review.md)。

```powershell
python scripts/check_ui_coverage.py audit.json --inventory boards.json --root "<project>"
python scripts/resource_usage.py --resource drawable/ic_metric --scope "<page.xml>" --res "<res-root>"
pwsh -NoProfile -File scripts/visual_qa_router.ps1 -ProjectRoot "<project>" -Validation static
pwsh -NoProfile -File scripts/self_test.ps1 -ValidateSkill
```

完整维护自测使用 Windows System.Drawing、Python 3 和 JDK。官方格式校验还需要交给同一个 Python 的 PyYAML，依赖列表见 `requirements-validation.txt`。只做格式校验时运行 `python scripts/validate_skill.py`，需要指定位置可传 `--validator "<quick_validate.py-path>"`。自测不安装依赖，也不连接浏览器或设备。行为评估见 [维护验收](references/workflow-evaluation.md)。
