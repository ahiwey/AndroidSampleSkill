# 蓝湖 Android 快速实现

从 Codex 内置浏览器查看指定蓝湖画板及标注，或直接使用用户提供的本地设计与切图，在 Android 项目中复用已有实现，完成主要视觉、交互和跳转。规则入口见 [SKILL.md](SKILL.md)。

```text
使用 $lanhu-android-fast-workflow 实现指定画板的 Android UI 和交互。
蓝湖链接、浏览器标签或本地素材路径：……
画板名称、版本或页面状态：……
页面与交互范围：……
有验证产物时的保存位置：……
```

1. 蓝湖链接在 `iab` 核对画板、版本和可见标注，登录接管见 [浏览器读图](references/browser-reading.md)。已有本地设计或切图时按 [本地整理](references/extraction.md) 核对倍率和素材。只提供本地文件时无需打开浏览器。
2. 用一张表关联图层/状态、项目资源、布局或绑定、动作结果和证据。缺设计、标注或素材时标明具体位置。
3. 完成实现和最小静态检查后，沿用本范围授权的视觉验证；尚未选择时询问 Paparazzi、设备截图或仅静态。细节见 [验收](references/visual-qa.md)。

## 独立维护工具

路径相对 Skill 目录。图片脚本仅审阅任务已有的 App 或测试图片，详见 [图片审阅](references/image-review.md)。

```powershell
python scripts/resource_usage.py --resource drawable/ic_metric --scope "<page.xml>" --res "<res-root>"
pwsh -NoProfile -File scripts/visual_qa_router.ps1 -ProjectRoot "<project>" -Validation static
pwsh -NoProfile -File scripts/self_test.ps1 -ValidateSkill
```

完整维护自测使用 Windows System.Drawing、Python 3 和 JDK。官方格式校验还需要交给同一个 Python 的 PyYAML，依赖列表见 `requirements-validation.txt`。只做格式校验时运行 `python scripts/validate_skill.py`，需要指定位置可传 `--validator "<quick_validate.py-path>"`。自测不安装依赖，也不连接浏览器或设备。行为评估见 [维护验收](references/workflow-evaluation.md)。
