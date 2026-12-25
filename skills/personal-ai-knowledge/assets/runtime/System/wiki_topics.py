"""Local topic labels and preprocessing for personal question summaries."""

import re
import unicodedata


_OTHER = '其他提问'

# Each row contains the main category, stable topic name, and distinguishing terms.
_TOPICS = (
    ('Android', '蓝牙低功耗', 'BLE|GATT|蓝牙|低功耗蓝牙|蓝牙扫描|蓝牙协议|Bluetooth Low Energy|BluetoothGatt'),
    ('Android', '安卓工程开发', '安卓工程|Android 工程|AndroidManifest.xml|Android SDK|Android 工程结构|Android 项目|安卓开发|Android Studio'),
    ('工程经验', '设备连接与协议', '设备连接|连接设备|断开连接|设备断连|设备绑定|绑定设备|搜索设备|扫描设备|设备列表|设备详情|指令队列|发送指令|下发指令|设备数据|设备同步|设备信息|设备端|设备升级|协议字段|数据同步|同步数据|指令回调|回调超时|SDK 接口|SDK接口|数据回调|固件|手环|手表|戒指'),
    ('工程经验', '代码变更与排错', '修复|排查|定位问题|定位原因|日志排查|日志文件|输出日志|打印日志|查看日志|根据日志|看日志|报错|异常日志|闪退|修正逻辑|修正问题|分析日志|崩溃|Bug|纠错'),
    ('工程经验', '项目迁移与维护', '迁移|切换分支|同步修改|同步代码|同步到|同步项目|项目同步|项目结构|现有项目|其他项目|旧项目|新项目|项目中|项目下|这个项目|多个项目|项目目录|模块依赖|依赖升级|版本升级|版本信息|版本号'),
    ('跨领域知识', '界面设计与对稿', 'UI|界面|对稿|对齐设计|页面布局|按钮|文案|布局|样式|配色方案|图标|截图对比|原型图|字号|字体大小|边距|间距|颜色值|控件|弹窗|交互效果|视觉还原'),
    ('工程经验', '代码阅读与实现', '实现逻辑|实现方式|实现方案|业务逻辑|逻辑修改|代码逻辑|这段代码|逻辑分析|分析代码|逻辑是否|代码实现|怎么实现|如何实现|功能实现|功能逻辑|代码优化|改动范围|梳理逻辑|现有逻辑|现有代码'),
    ('Android', 'Gradle构建与依赖', 'Gradle|AGP|Gradle Wrapper|Version Catalog|libs.versions.toml|build.gradle|build.gradle.kts|Gradle daemon|构建缓存|依赖冲突'),
    ('Android', '代码压缩与混淆', 'R8|ProGuard|keep rules|mapping.txt|minifyEnabled|消费规则|混淆|代码压缩|反射保留'),
    ('Android', '安卓界面与交互', 'Jetpack Compose|Compose UI|Compose|ConstraintLayout|RecyclerView|Material3|Material 3|布局对稿|安卓布局|无障碍|弹框|触控|edge to edge|edge-to-edge|沉浸式'),
    ('Android', '多语言与区域适配', '多语言|国际化|本地化|RTL|LTR|阿拉伯语|strings.xml|plurals.xml|语言资源|locale'),
    ('Android', 'Kotlin与协程', 'Kotlin|协程|Coroutines|StateFlow|SharedFlow|Flow Collector|Dispatchers|挂起函数|Kotlin Multiplatform|KMP'),
    ('Android', '安卓系统与兼容性', 'Android 16|Android 15|Android 14|Android 13|targetSdk|compileSdk|minSdk|后台限制|前台服务|通知权限|安卓权限|API Level|设备兼容'),
    ('Android', '安卓架构与导航', 'Navigation 3|Jetpack Navigation|NavController|ViewModel|Fragment|Activity 生命周期|导航栈|Hilt|WorkManager|应用架构'),
    ('Android', '安卓性能与稳定性', 'ANR|JankStats|帧率|掉帧|内存泄漏|LeakCanary|Perfetto|卡顿|冷启动|启动耗时|性能剖析|OOM'),
    ('Android', '安卓测试与调试', 'adb|logcat|Paparazzi|Espresso|Robolectric|UI Automator|Android Studio Emulator|安卓模拟器|安卓自动化测试|设备日志'),
    ('Android', '安卓应用发布', 'APK|AAB|Play Console|Play Billing|Google Play|versionCode|应用签名|应用上架|应用打包|灰度发布'),
    ('Android', '安卓存储与网络', 'Room Database|DataStore|SharedPreferences|Retrofit|OkHttp|Android 缓存|安卓存储|Parcelable|安卓网络'),
    ('AI', 'AI助手与模型', 'Codex|ChatGPT|Claude|DeepSeek|Gemini|GPT|Ollama|LLM|大模型|语言模型|模型选型|推理模型'),
    ('AI', 'AI技能与规则', 'SKILL.md|AGENTS.md|Codex Skill|AI Skill|Skill|助手规则|项目规则|代理规则|自主技能|技能包|技能安装'),
    ('AI', 'AI提示词与上下文', '提示词|系统提示|Prompt|提示工程|上下文工程|上下文窗口|上下文压缩|few shot|few-shot|system prompt|token 预算'),
    ('AI', 'AI工具与集成', 'MCP|Model Context Protocol|Function Calling|工具调用|工具连接器|Computer Use|浏览器代理|模型插件|结构化输出'),
    ('AI', 'AI工作流与多代理', '子代理|多代理|多智能体|subagent|sub-agent|agent orchestration|代理编排|任务委派|Agent Harness|自主代理|AI 工作流'),
    ('AI', 'AI内容生成', 'ImageGen|Audiogen|文生图|文生视频|图生视频|生成图片|生成音频|图像生成|AI 绘图|AI 音频'),
    ('AI', 'AI输出评估与验证', '模型评估|模型验收|模型基准|LLM-as-a-Judge|模型幻觉|推理评测|生成质量|提示词回归|代理评估'),
    ('AI', '检索增强与语义检索', 'RAG|检索增强|语义检索|向量数据库|向量检索|embedding|reranker|语义索引'),
    ('工程经验', '版本控制与协作', 'Git|GitHub|GitLab|git 信息|提交信息|未提交|提交代码|提交记录|远程仓库|分支合并|merge conflict|rebase|cherry-pick|Pull Request|代码审查|代码评审'),
    ('工程经验', '脚本与交付自动化', 'PowerShell|Python|Bash|Shell 脚本|批处理|任务脚本|定时脚本|流水线|CI/CD|GitHub Actions|Jenkins|自动构建'),
    ('工程经验', '软件测试与质量', '单元测试|集成测试|回归测试|端到端测试|测试覆盖率|pytest|unittest|JUnit|TDD|验收测试|测试用例|快照测试'),
    ('工程经验', '架构设计与重构', '重构|设计模式|架构设计|依赖注入|DDD|领域建模|模块化|代码组织|技术债|代码结构|SOLID'),
    ('工程经验', '故障诊断与排查', '排障|根因|日志分析|堆栈|stack trace|崩溃定位|故障诊断|定位报错|错误定位|诊断报告'),
    ('工程经验', 'Web开发', 'HTML|CSS|JavaScript|TypeScript|Node.js|React|Vue|Vite|Web 应用|前端开发|网页应用|DOM|浏览器兼容'),
    ('工程经验', '数据存储与处理', 'SQL|SQLite|PostgreSQL|数据库|数据清洗|数据管道|数据建模|数据迁移|CSV|数据分析|统计图表'),
    ('工程经验', '安全与隐私保护', '隐私|脱敏|敏感数据|账号安全|密钥管理|权限隔离|访问控制|加密存储|凭据|个人数据|数据权限'),
    ('工程经验', '开源集成与许可', '开源集成|开源项目|开源库|开源许可|许可证|License|软件依赖|第三方库|开源组件'),
    ('跨领域知识', '个人知识管理', '个人知识|知识管理|知识整理|知识库|笔记系统|双链|Obsidian|Notion|Wiki|卡片笔记|知识沉淀|第二大脑'),
    ('跨领域知识', '文档与表达', '润色|写作|翻译|汇报|演示文稿|PPT|PowerPoint|报告写作|技术文档|沟通文案|会议纪要|转述'),
    ('跨领域知识', '学习与研究方法', '论文|研究方法|文献|复习|记忆方法|学习计划|阅读方法|课程|引文|调查问卷|学习路线'),
    ('跨领域知识', '设计与视觉表达', 'Figma|设计稿|视觉设计|排版|色彩搭配|配色|字体选择|海报|设计系统|插画|界面设计'),
    ('跨领域知识', '办公与效率工具', '电子表格|Excel|日历|待办|备忘录|时间管理|任务管理|工作计划|日程|飞书|办公自动化'),
    ('跨领域知识', '财经与生活知识', '经济学|通货膨胀|存款|预算管理|利率|理财|消费决策|旅行攻略|营养|睡眠|健身'),
)

_IDE_START = re.compile(
    r'\A[ \t]*#{1,6}[ \t]+(?:Context from my IDE setup|IDE context|Context from my editor|'
    r'来自我的 IDE 设置的上下文)[ \t]*[：:]?[ \t]*(?:\n|\Z)', re.IGNORECASE,
)
_IDE_SECTION = re.compile(
    r'[ \t]*(?:#{1,6}[ \t]+)?(?:active file|current file|open tabs|files mentioned by the user|'
    r'当前文件|活动文件|已打开的标签页|用户提及的文件)[ \t]*[：:]?.*', re.IGNORECASE,
)
_IDE_ENTRY = re.compile(
    r'[ \t]*(?:[-*][ \t]+)?(?:`?[\w .+-]+[：:][ \t]+)?'
    r'(?:`?(?:[A-Za-z]:[\\/]|[~/\\]|[\w.+-]+[\\/]).+|`?[\w.+-]+\.[A-Za-z][\w-]*`?|\[[^\]]+\]\([^)]+\))\s*',
)
_REQUEST = re.compile(
    r'^[ \t]*#{1,6}[ \t]+(?:My request for Codex|User request(?: for Codex)?|'
    r'给\s*Codex\s*的请求|我的请求)[ \t]*(?:[：:][ \t]*(?P<inline>[^\n]*))?[ \t]*(?:\n|\Z)',
    re.IGNORECASE | re.MULTILINE,
)
_ENV_CONTEXT = re.compile(r'^[ \t]*<environment_context>[ \t]*\n.*?^[ \t]*</environment_context>[ \t]*(?:\n|\Z)', re.MULTILINE | re.DOTALL)
_AGENTS_CONTEXT = re.compile(r'\A[ \t]*#{1,6}[ \t]+AGENTS\.md instructions for [^\n]+\n\s*<INSTRUCTIONS>\s*\n.*?\n[ \t]*</INSTRUCTIONS>[ \t]*(?:\n|\Z)', re.IGNORECASE | re.DOTALL)

_LINK = re.compile(r'!?\[([^\]\n]*)\]\((?:<[^>\n]*>|(?:[^()\n]|\([^()\n]*\))+)\)')
_URL = re.compile(
    r'(?i)(?<![a-z0-9_@])(?:(?:https?|ftps?|file|ssh|git|plugin|app)://|www\.)'
    r'(?:[^\s<>"\'`()\[\]，。！？；、]|\([^\s()]*\))+',
)
_SCP_URL = re.compile(r'\bgit@[\w.-]+:[\w./-]+', re.IGNORECASE)
_WINDOWS_ROOT = r'(?:[a-zA-Z]:[\\/]|\\\\(?:\?\\)?[^\s\\/]+[\\/])'
_UNIX_ROOT = r'(?:~[\\/]|/(?:home|Users|mnt|tmp|var|private|Volumes|opt|usr|etc|srv|root|data|dev|sdcard|storage|workspace|workspaces|project|projects|run|app|media|bin)(?:/|(?=$|\s)))'
_PATH_CHARS = r'[^\s<>"\'`()\[\]{}，。！？；、：=]'
_PATH_COMPONENT = r'[^\\/\s<>"\'`()\[\]{}，。！？；、：=]+'
_PATH_TAIL = rf'(?:{_PATH_COMPONENT}(?:[ \t]+{_PATH_COMPONENT})*[\\/])*(?:[\w.+-]+(?: [\w.+-]+)+\.[a-zA-Z][a-zA-Z0-9]{{0,12}}\b|{_PATH_CHARS}*)'
_QUOTED_PATH = re.compile(
    rf'(?P<quote>["\'`])(?:{_WINDOWS_ROOT}|{_UNIX_ROOT})[^\n]*?(?P=quote)',
)
_ABSOLUTE_PATH = re.compile(
    rf'(?<![A-Za-z0-9_])(?:(?:{_WINDOWS_ROOT}|{_UNIX_ROOT}){_PATH_TAIL}|/(?:{_PATH_COMPONENT}/)+{_PATH_COMPONENT})',
)

_PRIVATE_KEY = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----.*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----', re.DOTALL)
_KIND_OF_SECRET = (r'(?:(?:[a-z0-9]+_)*(?:api[_ -]?key|private[_ -]?key|secret[_ -]?access[_ -]?key|'
                   r'(?:access|refresh|auth|session)[_ -]?token|client[_ -]?secret|token|password|passwd|secret)|'
                   r'authorization|x-api-key|cookie)')
_SECRET_HEADER = re.compile(r'^[ \t]*(?:authorization|cookie|set-cookie|x-api-key)[ \t]*:[^\n]+', re.IGNORECASE | re.MULTILINE)
_SECRET_FIELD = re.compile(
    rf'(?i)(?<![A-Za-z0-9_])["\']?(?:{_KIND_OF_SECRET})["\']?[ \t]*[:：=][ \t]*'
    r'(?:bearer[ \t]+)?(?:"[^"\r\n]{4,}"|\'[^\'\r\n]{4,}\'|[A-Za-z0-9._~+/=-]{4,})',
)
_SECRET_VALUE = re.compile(
    r'(?<![A-Za-z0-9_])(?:sk-[A-Za-z0-9_-]{12,}|(?:gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{12,}|'
    r'xox[baprs]-[A-Za-z0-9-]{12,}|(?:AKIA|ASIA)[0-9A-Z]{16}|'
    r'eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|'
    r'(?i:bearer)[ \t]+[A-Za-z0-9._~+/=-]{12,})(?![A-Za-z0-9_])',
)
_EMAIL = re.compile(r'(?<![A-Za-z0-9_.+%-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}(?![A-Za-z0-9_-]|\.[A-Za-z0-9])')
_PHONE = re.compile(r'(?<!\d)(?:\+86[ .-]?)?1[3-9]\d{9}(?!\d)')
_REMOVED = '\u0000'
_WRAPPED_REMOVAL = re.compile(r'\[[ \t]*\x00[ \t]*\]|<[ \t]*\x00[ \t]*>|\([ \t]*\x00[ \t]*\)|([`"\'])[ \t]*\x00[ \t]*\1')


def _strip_codex_context(text: str) -> str:
    text = _ENV_CONTEXT.sub('', text).lstrip()
    text = _AGENTS_CONTEXT.sub('', text, count=1).lstrip()
    ide_start = _IDE_START.match(text)
    lines_start_with_ide_section = bool(_IDE_SECTION.fullmatch(text.partition('\n')[0]))

    if ide_start or lines_start_with_ide_section:
        # Stop at the first line that could be the user's own request.
        lines = text[ide_start.end() if ide_start else 0:].splitlines(keepends=True)
        for index, line in enumerate(lines):
            field = line.rstrip('\n')
            if field.strip() and not _IDE_SECTION.fullmatch(field) and not _IDE_ENTRY.fullmatch(field):
                text = ''.join(lines[index:]).lstrip()
                break
        else:
            return ''

    marker = _REQUEST.match(text)
    if marker:
        inline = (marker['inline'] or '').strip()
        return (inline + '\n' if inline else '') + text[marker.end():]
    return text


def clean_user(text: str) -> str:
    """Remove generated context and recognizable locators or credentials."""
    text = _strip_codex_context(text.replace('\r\n', '\n').replace('\r', '\n').replace(_REMOVED, ''))
    text = _LINK.sub(r'\1', text)
    for pattern in (_PRIVATE_KEY, _SECRET_HEADER, _SECRET_FIELD, _SECRET_VALUE, _URL, _SCP_URL, _EMAIL, _PHONE,
                    _QUOTED_PATH, _ABSOLUTE_PATH):
        text = pattern.sub(_REMOVED, text)
    text = _WRAPPED_REMOVAL.sub(_REMOVED, text)
    text = re.sub(r'(?:[ \t]*\x00)+[ \t]*(?=[，。！？；、：,.;!?])', '', text)
    text = re.sub(r'(?:[ \t]*\x00)+[ \t]*', ' ', text)
    text = re.sub(r'[ \t]+$', '', text, flags=re.MULTILINE)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _cue_pattern(cues: str) -> re.Pattern[str]:
    alternatives = []
    for keyword in sorted(cues.casefold().split('|'), key=len, reverse=True):
        pattern = r'[ \t]+'.join(re.escape(part) for part in keyword.split(' '))
        if keyword[0].isascii() and keyword[0].isalnum():
            pattern = r'(?<![a-z0-9_])' + pattern
        if keyword[-1].isascii() and keyword[-1].isalnum():
            pattern += r'(?![a-z0-9_])'
        alternatives.append(pattern)
    return re.compile('|'.join(alternatives))


_PATTERNS = tuple((name, _cue_pattern(words)) for _, name, words in _TOPICS)
_CATEGORIES = {name: group for group, name, _ in _TOPICS}
_GENERIC_ANDROID = _cue_pattern('Android|安卓')
_GENERIC_AI = _cue_pattern('AI|人工智能')
_BROAD_CUES = {'codex', 'chatgpt', 'claude', 'deepseek', 'gemini', 'python', 'kotlin', 'git', 'skill', 'ppt'}


def classify(text: str) -> list[str]:
    """Rank up to three topics by distinct cues, then by first mention."""
    normalized = unicodedata.normalize('NFKC', clean_user(text)).casefold()
    scores = []
    for order, (name, pattern) in enumerate(_PATTERNS):
        matches = list(pattern.finditer(normalized))
        if matches:
            distinct = {re.sub(r'[ \t]+', ' ', match.group()) for match in matches}
            score = sum(1 if term in _BROAD_CUES else 3 for term in distinct)
            scores.append((-min(score, 12), matches[0].start(), order, name))
    if scores:
        return [name for _, _, _, name in sorted(scores)[:3]]
    if _GENERIC_ANDROID.search(normalized):
        return ['安卓工程开发']
    if _GENERIC_AI.search(normalized):
        return ['AI助手与模型']
    return [_OTHER]


def category(topic: str) -> str:
    """Return the archive category for a stable topic label."""
    return _CATEGORIES.get(topic, '其他')
