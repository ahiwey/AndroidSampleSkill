# 审阅已有 QA 图片

此处用于本任务已有的 App 截图、组件快照和测试素材。按 [浏览器读图](browser-reading.md) 查看蓝湖画板。工具只生成审阅副本，输出限已确认的验证目录，且应在源目录外。

```powershell
pwsh -NoProfile -File "<skill-root>/scripts/image_review.ps1" -Capabilities
pwsh -NoProfile -File "<skill-root>/scripts/image_review.ps1" -Mode tiles -SourcePath "<qa-capture.png>" -OutputDirectory "<review-dir>"
pwsh -NoProfile -File "<skill-root>/scripts/image_review.ps1" -Mode sheet -SourcePath "<qa-image-dir>" -OutputDirectory "<review-dir>" -Page 1
pwsh -NoProfile -File "<skill-root>/scripts/image_review.ps1" -Mode crop -SourcePath "<qa-capture.png>" -OutputDirectory "<review-dir>" -X 0 -Y 1600 -Width 900 -Height 650 -Scale 2
pwsh -NoProfile -File "<skill-root>/scripts/image_review.ps1" -Mode inspect -SourcePath "<qa-capture.png>" -Points "10,20;30,40"
```

- 先探测 Windows PowerShell/System.Drawing，缺少时用已有图片查看器。脚本支持 PNG/JPEG/BMP/GIF 首帧，单图上限 40MP，分段宽超过 2048 时用显式局部，非正常 EXIF 旋转报错。WebP/SVG 交给已有兼容查看器，标明未解码范围。
- 长图看总览后打开相关原分辨率分段或局部。分段默认高 1600、重叠 120，manifest 保留源图坐标。sheet 默认每页 12 张，支持 1–24，按 `coverage.next_page` 分页，深浅双底用于判断透明素材可见性。
- `inspect` 返回 ARGB、尺寸、内容哈希及非透明边界；已合成的像素和抗锯齿边缘只能作估算。缩略图、光栅文件 DPI 和透明边界分别保留其用途。
- 缓存按内容、参数及脚本哈希，每次检查衍生图哈希；编号仅当次有效。实际查看相关图片后记录来源、区域、宿主和场景。若输出仅有 `generated_not_visually_reviewed`，仍需看图。合成图和离屏组件图各自按其真实来源验收。
