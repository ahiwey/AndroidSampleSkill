# 离线检查

[check_integration.py](../scripts/check_integration.py) 只读本地文件，使用 Python 3 标准库。以下命令从 Skill 目录运行，把 `PROJECT` 换成目标 Android 工程路径。在别处执行时使用脚本的绝对路径。无需联网、构建或操作设备。

## 按已有材料选择

```sh
# 旧项目只有注释或普通 Markdown，检查指定范围内的标记
python -B scripts/check_integration.py --root "PROJECT" --markers-only --scope app

# 核对已接入来源，默认读 docs/insert_qc_sources.md
python -B scripts/check_integration.py --root "PROJECT"

# 用移除前的记录查 notes 残留，并保护其他来源，可重复传 --scope
python -B scripts/check_integration.py --root "PROJECT" --removed notes --scope app --scope gradle
```

- `--scope` 指定工程内存在的相对文件或目录，按真实项目替换示例路径。优先覆盖宿主、受影响模块、变体和相关构建配置。使用 `--markers-only` 或 `--removed` 时必须显式指定范围。普通模式可追加范围，检查额外文件的标记配对。
- `--record docs/sources.md` 可改读其他项目内记录。仅在文档已有下述记录块或本次获准维护时使用。只有旧文档时可直接检查标记并按原文逐项追引用。不要为只读核查写临时记录，也不要拿标记配对通过代替来源或移除核验。
- 退出码 `0` 表示本次所查项目未发现问题，`1` 表示有发现或输入不完整，`2` 表示命令参数错误。记录退出码和范围，并对照实际代码复核命中。如果工具不可用，按相同范围手工核对并注明缺口。

## 核对接入专用字符串

```sh
python -B scripts/check_integration.py --root "PROJECT" --scope app --string-prefix insert_qc_
```

- 将示例前缀换成实际独占前缀。多个专用前缀共用文件末尾时，重复传入 `--string-prefix` 覆盖整个专属块。范围应覆盖目标模块全部 source set。没有来源记录但使用成对标记时可加 `--markers-only`。移除检查用 `--removed` 单独运行。
- 检查匹配的 `<string>` 与 `<item type="string">`，要求统一为带 `translatable="false"` 的 `<string>`，集中在 `res/values/strings.xml` 根节点末尾。报告限定目录、错误文件、缺失属性、同一模块内重复定义、末尾混入其他资源及前缀零命中。忽略 XML 注释。未指定前缀时保留原检查范围。
- 只检查扫描范围内标准 `res/values*` 目录。对 `模块/src/源集/res` 结构，要求定义在 `src/main/res/values/strings.xml`，并检查同模块其他源集的覆盖。自定义资源目录、缺失的单个键、归属、原值、占位符和宿主复用关系按实际来源清单另行核对。

## 可选的来源记录块

每个在用来源使用一个独立的 `android-integration` 围栏。正文仍需保留[许可、改动和移除说明](output_templates.md)。以下是虚构示例，按实际证据填入，不使用示例提交代替缺失的版本。

```android-integration
{
  "id": "notes",
  "source": "https://github.com/example/notes",
  "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "owned": ["app/src/main/java/demo/notes", "app/src/main/res/layout/qc_notes_editor.xml"],
  "marked": ["app/src/main/java/demo/Home.kt", "app/src/main/AndroidManifest.xml"],
  "shared": ["app/src/main/java/demo/Markup.kt"],
  "tokens": ["openNotes(", "NotesEditor", "demo.notes.", "qc_notes_"]
}
```

| 字段 | 如何核对 |
| --- | --- |
| `id`、`source`、`revision` | 唯一来源标识、非空来源地址、完整 40 或 64 位十六进制提交 ID。离线仅验格式。只有制品版本或无法锁定提交时沿用文字记录。 |
| `owned` | 仅属于本来源的文件或目录。目录代表整棵子树，不能包含其他登记路径。移除后应不存在。 |
| `marked` | 含成对 `Insert qc` 标记且移除后仍应保留的宿主文件。每个文件至少有一个标记块包含该来源的某个 `tokens` 字符串。可由多个来源共用。 |
| `shared` | 必须保留的共享文件。核对存在性，仍需追踪实际调用方。 |
| `tokens` | 标记核对和移除检查所需的来源专属字符串，区分大小写。选有辨识度的类、方法、路由、资源前缀等，避免共用开关、通用词及机密值。 |

三个路径列表至少有一项非空，使用相对工程根目录的路径。未使用标记时可以省略 `marked`。移除时保留原记录运行 `--removed ID`，其余记录仍按在用来源核对。通过后再更新活动记录。

## 检查边界

- 识别单独成行的标记，检查嵌套、空块和起止缺失。仅检查标记时，范围内没有任何配对也会报告。标记采用[各文件对应的注释形式](integration_rules.md)。
- 检查指定范围及记录中的标记文件。递归时跳过 `build`、`out`、`testdocs`、`.git`、`.gradle`、`.idea` 和 `.kotlin`。不接受越界路径及链接。文本检查覆盖 UTF-8 的 `.kt`、`.java`、`.kts`、`.gradle`、`.aidl`、`.xml`、`.pro`、`.rules`、`.properties`、`.toml`、`.txt`。
- 移除检查匹配文件名和支持的文本内容，二进制资源只查文件名。命中的注释可能无害，动态拼接、改名和范围外引用可能漏掉。脚本不解析完整语法，不判断代码可达性、许可有效性、依赖解析结果、合并清单或运行行为。
