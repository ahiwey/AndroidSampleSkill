"""Render a new, de-identified Markdown view, independent of raw notes and IDs."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from store import EVIDENCE
from wiki_core import Corpus, localday
from wiki_topics import category, clean_user, classify

# Only keys in this list may be emitted as topic names. The guidance is editorial
# and has no dependency on any user's text, projects or suggested fixes.
GUIDES = {
    '蓝牙低功耗': '把扫描、连接、服务发现和通信分开记录。每次只改变距离、权限或系统版本之一，定位首次失败的环节。',
    '安卓工程开发': '确定影响的模块、构建变体和运行版本。在最小可复现工程里重现后，再检查上层调用。',
    '设备连接与协议': '把一次操作画成请求与回调的时间线。核对每步的状态变化、超时、重试和重复响应。',
    '代码变更与排错': '先用一个失败样例固定现象，再逐项排除差异。修改后同时重跑原样例和相邻的正常路径。',
    '项目迁移与维护': '列出源、目标的版本差异和外部依赖。先迁一个最小单元，再验证接口兼容性与回退办法。',
    '界面设计与对稿': '按页面和状态对齐设计与实现，分别检查尺寸、文字、触控区域、长文本和空状态。',
    '代码阅读与实现': '从调用入口追踪输入、分支、副作用和输出。用一个正常输入和一个边界输入检查推断。',
    'Gradle构建与依赖': '分清配置、依赖解析和执行阶段。检查实际选中的依赖版本，缩到最小失败任务后再修改。',
    '代码压缩与混淆': '对照压缩前后的行为，检查反射和序列化入口，用最小保留规则验证具体差异。',
    '安卓界面与交互': '逐步记录状态、事件和绘制结果。切换屏幕方向、字体大小和进出页面的顺序，检查状态恢复。',
    '多语言与区域适配': '用长文本、不同字符集和从右向左的布局交叉验证资源覆盖、复数规则及占位符。',
    'Kotlin与协程': '标注启动范围、线程切换、异常传播和取消时机。用可控制的延迟复现乱序返回。',
    '安卓系统与兼容性': '按系统版本、目标版本和授权状态分组，逐条核对前后台切换前后的差异。',
    '安卓架构与导航': '列出页面的进入、返回和重建路径，明确每份状态的所有者及应当失效的时刻。',
    '安卓性能与稳定性': '固定设备和操作路径，重复采样，分别观察耗时分布、峰值和异常出现前后的资源变化。',
    '安卓测试与调试': '控制初始状态、输入和断言，先跑单条用例，再用不同顺序运行以查找共享状态。',
    '安卓应用发布': '按变体核对制品、版本、签名和发布渠道。逐项验证升级安装、全新安装及回退条件。',
    '安卓存储与网络': '标出请求、缓存和持久化的边界，增加断网、超时、重复请求和版本升级的验收场景。',
    'AI助手与模型': '使用相同的代表性问题对比输出。分别检查事实、遗漏、时延和是否遵循限制。',
    'AI技能与规则': '准备应触发、不应触发和信息不足三种输入。核对工具范围、停止条件及产物。',
    'AI提示词与上下文': '把目标、材料、约束和验收标准分开。固定测试输入，每轮只改一个条件并记录差异。',
    'AI工具与集成': '逐项验证输入类型、访问范围、输出和失败处理。用无副作用样例先检查参数是否传递正确。',
    'AI工作流与多代理': '把任务按独立验收条件拆分。明确同一资源的写入者，并在合并结果前复核各自证据。',
    'AI内容生成': '列出题材、格式、不可变元素与可调整元素。逐版对照原始需求核验完整性。',
    'AI输出评估与验证': '保留固定样例和独立样例。将事实正确性、约束遵循和表达质量分别打分。',
    '检索增强与语义检索': '先看候选资料是否包含答案，再核对生成内容是否得到引用支持。加入无答案问题检查误答。',
    '版本控制与协作': '区分工作区、暂存区、本地提交和远程分支，按文件核对差异与合并基点，保留回退依据。',
    '脚本与交付自动化': '验证首次运行、重复运行和中断后恢复。检查权限、退出码及日志中是否包含隐私。',
    '软件测试与质量': '将每条需求映射到可观察结果，补齐边界、失败、恢复和重复操作用例。',
    '架构设计与重构': '锁定外部行为和依赖方向。用小步迁移替换内部结构，每步对照原有契约。',
    '故障诊断与排查': '按时间排列异常和前置事件。为每个猜想指定一个能推翻它的观测结果。',
    'Web开发': '分开检查网络响应、数据转换、页面状态和渲染结果，在目标浏览器复查关键操作。',
    '数据存储与处理': '明确数据粒度、唯一键和缺失值处理方式。操作前后对照行数、重复项和抽样结果。',
    '安全与隐私保护': '列出数据的来源、用途、接收方和保留期。用合成敏感样例检查访问控制及导出边界。',
    '开源集成与许可': '记录组件来源、固定版本、直接和传递依赖。核对许可文本并保留替换方案。',
    '个人知识管理': '让主题卡回链到原始依据，将事实、猜想和待核验项分开。定期抽查能否从备份还原。',
    '文档与表达': '先写读者需要决定的事项，再补必要证据。删去只有作者用得上的过程说明。',
    '学习与研究方法': '从一个可验证问题出发，比较独立资料的条件和结论，再换场景进行一次闭卷解释。',
    '设计与视觉表达': '先核对信息层级和阅读顺序，再检查对比度、对齐和不同尺寸下的保真度。',
    '办公与效率工具': '挑出重复频率高、规则明确的步骤，记录人工基线，用一轮小样比较节省时间与返工量。',
    '财经与生活知识': '写清时间范围、比较对象及必要条件。区分可核实的资料与假设，避免从个案推断普遍规律。',
}
SLUGS = {t: f't{i:02d}' for i, t in enumerate(GUIDES, 1)}
USER = (
    ('定位异常', '报错|修复|异常|报错|闪退|失败|排查|不生效|不对|错误|故障'),
    ('比较方案', '比较|优缺点|对比|区别|选择|差异|哪个'),
    ('询问原理', '为什么|原理|为何|解释|分析|原因|什么意思'),
    ('请求验证', '测试|校验|验证|确认一下|核对|复查|审查|审核'),
    ('规划实施', '方案|思路|计划|规划|步骤|如何|怎么'),
    ('调整实现', '修改|调整|改动|优化|完善|更新|适配|添加|增加|迁移|删除|替换'),
    ('制作内容', '写一|生成|制作|翻译|润色|整理|制作|写个|总结|提炼'),
    ('执行操作', '直接做|继续|执行|开始|运行|安装|配置|部署|实现'),
    ('补充条件', '避免|不需要|不要|不能|要求|限定|必须|只要|禁止'),
    ('确认选择', '可以|好的|同意|确定|确认|没问题'),
)
ANSWER = (
    ('说明限制或未完成项', '无法|未完成|不能|受限|未验证|没有验证|未能|阻塞|不确定|待确认|缺少|失败'),
    ('报告核验结果', '通过|验证|校验|核验|核对|测试|实测|确认过|复查'),
    ('报告操作进展', '已完成|完成了|修改了|已修改|已调整|已更新|已修复|已生成|写入|已实现|已配置|已安装|已处理'),
    ('解释成因', '原因|导致|因为|原理|说明了|根因|问题在|本质|主要是'),
    ('提出可选方案', '建议|推荐|可以|方案|步骤|做法|比较|对比'),
    ('请求补充', '请提供|能否|是否|需要确认|需要你|请确认|请问'),
)
ACTIONS = (
    ('检查日志', '日志|堆栈|logcat'), ('对照版本', '版本|升级|兼容|降级'),
    ('核对条件', '权限|状态|边界|条件|范围|前提'), ('核对依赖', '依赖|插件|配置|环境'),
    ('定位调用', '调用|入口|回调|接口|方法'), ('检查顺序', '顺序|时序|异步|队列|线程|并发'),
    ('检查数据', '数据|记录|存储|缓存|数据库'), ('对照设计', '设计|颜色|控件|布局|间距|对齐'),
    ('修改实现', '修改|代码|实现|替换|调整|重构'), ('验证行为', '回归|验证|测试|复现|检查'),
    ('构建交付', '打包|编译|构建|部署|发布|上线'), ('整理资料', '文件|整理|文档|汇总|总结|知识'),
)
def _match(groups, text, default):
    return next((tag for tag, pattern in groups if re.search(pattern, text)), default)

# Keep an ordered outline of the actual exchanges and generated concept cards.
# Emit only pre-written public terms. Unknown strings, quantities and names are never copied.
_WORDS = """首次连接 重试 超时 连接成功率 断开连接 断连 连接失败 无法连接 权限 蓝牙扫描 蓝牙 低功耗 搜索设备
配对 绑定 解绑 指令队列 发包 丢包 特征值 分包 校验和 请求 回调 同步 乱序 重复 传输 接收 解析 固件 协议 升级 降级
数据丢失 异常 失败 不生效 闪退 偶现 崩溃 卡顿 卡死 无响应 内存泄漏 性能 耗时 排查 复现 定位 触发
根因 影响范围 验收标准 优先级 缓存 命中率 构建失败 编译失败 构建 编译 打包 发布 签名 安装 卸载 依赖冲突
依赖 版本兼容 兼容性 接口 模块 源码 代码审查 代码检查 混淆 反射 序列化 压缩 资源 变体
回滚还原 回滚 回退 回归测试 单元测试 测试用例 测试报告 复测 验证通过 验证失败 未验证 未通过 待确认
检查清单 边界条件 预期结果 实际结果 运行结果 更新 旧版 新版 新增 删除 修改 移除 合并 替换 保留 切换
并发 串行 并行 协程 线程 生命周期 状态恢复 初始化 后台 前台 任务 调度 定时 自动化
登录 认证 授权 访问控制 私有仓库 远程仓库 本地仓库 分支 合并冲突 提交信息 提交记录 变更记录 推送 提交 暂存 冲突
日志 截图 录屏 设计稿 对稿 适配 机型 分辨率 页面 布局 交互 弹窗 弹框 按钮 图标 颜色 字号 尺寸 字体 字重
圆角 间距 边距 背景 对齐 高度 宽度 缩放 裁剪 列表 滚动 隐藏 显示 状态栏 导航栏 失效
多语言 翻译 本地化 阿拉伯语 英文 中文 文案 词条 占位符 格式 校对 文档 表格 示例 模板
个人知识库 知识库 记忆 对话 归档 备份 还原 恢复 加密 脱敏 隐私 本地模型 提示词 上下文
技能 工作流 规则 子代理 插件 配置 脚本 命令行 网页 浏览器 桌面端 文件 索引 检索 数据库 数据结构 导入 导出
图片 视频 生成 生成失败 文章 摘要 反馈 参考资料 调研 评估 推荐 方案 风险 区别 比较 对比 优化 迁移 重构
跳过 禁止 只能 不需要 不要 不支持 支持 直接做 先确认 只读 默认
Android AndroidStudio Kotlin Java Compose Gradle AGP SDK AAR APK R8 ProGuard AndroidX ViewModel RecyclerView
LiveData Room Retrofit SQLite SQL JSON XML HTML CSS Python PowerShell API BLE GATT Bluetooth ADB HTTP HTTPS
Git GitHub GitLab CI CD CLI Windows Chrome Obsidian Ollama Markdown AI MCP Codex ChatGPT DeepSeek Gemini Claude
LLM Skill Skills Agent Prompt RAG Figma UI UX RTL PDF Excel""".split()
_CANON={w.lower():w for w in _WORDS}
_TERMS=re.compile('|'.join((r'(?<![A-Za-z0-9_])'+re.escape(w)+r'(?![A-Za-z0-9_])') if w.isascii() else re.escape(w)
                          for w in sorted(_WORDS,key=len,reverse=True)),re.I|re.ASCII)
def outline(text,limit=8):
    ordered={}
    for match in _TERMS.finditer(text[:2400]):
        ordered[_CANON[match[0].lower()]]=None
        if len(ordered)==limit:break
    return '、'.join(ordered)


def _allowed(root):
    path = root / 'PrivateData/indexes/memory.sqlite'
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        for mid, src, raw in db.execute('SELECT message_id,source,meta FROM messages'):
            m = json.loads(raw)
            if (m.get('evidence') in EVIDENCE.get(src, ()) and m.get('allow_remote_backup') is False
                    and m.get('allow_profile') == (m.get('role') == 'user')):
                yield mid
    finally:
        db.close()


def _chats(root, pages, index):
    if not (root/'PrivateData/profile/wiki_settings.json').is_file():
        raise ValueError('missing filtering policy')
    corpus = Corpus(root)
    eligible = set(_allowed(root))
    excluded = set(corpus.cfg['exclude_topics'] + corpus.cfg['exclude_profile_topics'])
    counts, uses = Counter(), defaultdict(list)
    intents, actions = defaultdict(Counter), defaultdict(Counter)
    index.extend(['## 对话时间线', ''])
    by_day = Counter()
    for ids in corpus.sessions.values():
        rows, preceding, touched = [], {}, []
        for mid in ids:
            rec = corpus.rows[mid]
            question = rec['role'] == 'user'
            turn = rec['turn']
            topics = [t for t in rec['topics'] if t in GUIDES]
            if question:
                preceding[turn] = None
            if mid not in eligible or excluded.intersection(topics):
                continue
            if question:
                preceding[turn] = topics
            elif preceding.get(turn) is None:
                continue
            else:
                topics = preceding[turn]
            if not topics:
                topics = [t for t in classify(rec['text']) if t in GUIDES and t not in excluded]
            for t in topics:
                if t not in touched:
                    touched.append(t)
            intent = _match(USER if question else ANSWER, rec['text'], '提出问题或补充' if question else '回应问题')
            hints = [word for word, pattern in ACTIONS if re.search(pattern, rec['text'])][:2]
            for topic in topics:
                if question:
                    intents[topic][intent] += 1
                else:
                    actions[topic].update(hints)
            links = '、'.join(f'[{t}](../wiki/{SLUGS[t]}.md)' for t in topics) or '未归类'
            role = '提问' if question else 'AI 回复'
            summary = '，'.join([intent, *[word for word in hints if word != intent]])
            day = localday(rec['ts'])
            terms=outline(rec['text']) or '—'
            rows.append(f'| {len(rows)+1} | {day} | {role} | {links} | {summary} | {terms} |')
            counts['questions' if question else 'answers'] += 1
        if not rows:
            continue
        first = rows[0].split('|')[2].strip()
        by_day[first] += 1
        name = f'{first}-{by_day[first]:03d}'
        label = f'{first} · 第 {by_day[first]} 场'
        for topic in touched:
            uses[topic].append((name, label))
        pages['chats/'+name+'.md'] = [
            '# '+label, '', '[返回索引](../README.md)', '',
            '每行对应一条保留的消息。标签只概括讨论方向，不能据此认定操作已经完成。', '',
            '| 序号 | 日期 | 角色 | 主题 | 内容概括 | 关键词（按出现顺序） |', '| --- | --- | --- | --- | --- | --- |', *rows]
        index.append(f'- [{label}](chats/{name}.md)　{"、".join(touched[:3]) or "未归类"}　·　{len(rows)} 条')
    index.extend(['', '## 知识主题', ''])
    for topic in sorted(uses, key=lambda t: (-len(uses[t]), t)):
        def top(values):
            return '、'.join(f'{k}（{v}）' for k, v in values.most_common(4)) or '暂无归类'
        records = uses[topic]
        card=corpus.cache.get(topic,{})
        evidence=[]
        if card:
            for prop,label in [('problem','原问题'),('proposal','待核验建议'),('check','检验方法')]:
                words=outline(card.get(prop,''),12)
                if words:evidence.append('- '+label+'　'+words)
        related = [t for t in sorted(uses) if t != topic and set(records).intersection(uses[t])]
        links = '、'.join(f'[{t}]({SLUGS[t]}.md)' for t in related[:6])
        pages[f'wiki/{SLUGS[topic]}.md'] = [
            '# '+topic, '', '[返回索引](../README.md)　·　'+category(topic), '',
            '## 讨论线索', '', '- 提问意图　'+top(intents[topic]), '- 回复涉及的操作　'+top(actions[topic]),
            *(['','## 来自知识卡的关键词','',*evidence] if evidence else []),
            '', '## 可以复用的检查办法', '', GUIDES[topic],
            '', '这条建议来自通用检查清单，使用前请结合实际条件核验。', '',
            '## 同场讨论的主题', '', links or '暂无关联主题', '', '## 相关对话', '',
            *[f'- [{label}](../chats/{name}.md)' for name, label in reversed(records)]]
        index.append(f'- [{topic}](wiki/{SLUGS[topic]}.md)　·　{len(records)} 场')
    return dict(sessions=sum(by_day.values()), messages=counts.total(), questions=counts['questions'],
                answers=counts['answers'], topics=len(uses))

# Free prose is permitted only inside validated sections of an already published
# article. The editable Markdown file itself is never read.
_REFERENCE = re.compile(
    r'https://(?:pubmed\.ncbi\.nlm\.nih\.gov/[1-9]\d{0,11}/|europepmc\.org/articles/PMC[1-9]\d{0,11}'
    r'|openalex\.org/W[1-9]\d{0,14}|doi\.org/10\.\d{4,9}/(?:[A-Za-z0-9._:;/-]|%2[89]){1,150})', re.ASCII)
_RISK = re.compile(
    r'(?i)(?:[\[\]<>\\@\x60#\x00-\x09\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]'
    r'|(?:https?|obsidian|javascript|file|ftp|data|ssh):|www\.|[a-z]:/|/(?:home|users|root|etc|var|tmp|mnt|projects?)/'
    r'|(?:\d[ .-]?){8,}|(?:\d{1,3}\.){3}\d{1,3}|[a-z0-9_-]{32,}|-----BEGIN'
    r'|[a-z0-9-]+\.(?:com|cn|net|org|io|app|dev|local|internal|xyz)\b'
    r'|(?:密码|密钥|私钥|令牌|授权码|手机号|身份证|联系方式|微信号|个人备注|阅读反馈|为什么推荐这一篇|换一个例子回看)'
    r'|(?:api[_ -]?key|password|passwd|secret|token|cookie|bearer|authorization|github_pat_|gh[pousr]_|sk-)'
    r'|(?:我的同事|我的项目|你最近的提问|你上次|你的账号|公司内部|客户姓名|客户名称|家庭地址|有限公司))')
def _plain(text):
    norm = unicodedata.normalize('NFKC', text)
    if not text.strip() or _RISK.search(norm) or clean_user(norm) != norm.strip():
        raise ValueError('unapproved article field')
    return text.strip()


def _article(root, rec, known):
    day = date.fromisoformat(rec['date']).isoformat()
    if day != rec['date']:
        raise ValueError('noncanonical day')
    ready = root/'PrivateData/blindspot/work'/day/'ready.json'
    if not ready.resolve().is_relative_to(root.resolve()) or ready.is_symlink():
        raise ValueError('unexpected journal')
    bundle = json.loads(ready.read_bytes())
    text = bundle['content']
    if (bundle['record'] != rec or sha256(text.encode('utf-8')).hexdigest() != rec['digest']
            or not re.fullmatch(r'KnowledgeVault/04-Daily-Blindspot/daily/'+day+r'-文章-[^\\/\r\n:]+\.md', rec['file'])):
        raise ValueError('journal mismatch')
    article = root/rec['file']
    if not article.resolve().is_relative_to(root.resolve()) or not article.is_file():
        raise ValueError('publication missing')
    title = _plain(rec['title'])
    if len(title)>80 or '\n' in title or '\n# '+title+'\n' not in text or '\ndate: '+day+'\n' not in text:
        raise ValueError('publication mismatch')
    urls = rec['sources']
    if not isinstance(urls, list) or len(set(urls)) != 2 or len(urls) != 2:
        raise ValueError('source count')
    for url in urls:
        if url not in known and not _REFERENCE.fullmatch(url):
            raise ValueError('unexpected source')
    blocks = re.split(r'^## ', text, flags=re.M)
    if len(blocks) != 11:
        raise ValueError('unknown article layout')
    result = ['# '+title, '', day+'　·　[返回索引](../README.md)', '']
    for i, block in enumerate(blocks[1:7]):
        heading, _, para = block.strip().partition('\n')
        para = para.strip()
        if i in (2, 3):
            url = urls[i-2]
            para, _, link = para.rpartition('\n')
            if not re.fullmatch(r'\[原文依据 · [^\]\n]+\]\('+re.escape(url)+r'\)', link):
                raise ValueError('inline reference')
        result.extend(['## '+_plain(heading), '', _plain(para), ''])
        if i in (2, 3):
            result.extend([f'[原文依据 {i-1}]({urls[i-2]})', ''])
    for j, label in [(7,'试着判断'), (8,'参考答案')]:
        lines = [s for s in blocks[j].splitlines() if s.strip()]
        if lines.pop(0)!=label:
            raise ValueError('quiz heading')
        if j==8 and lines.pop(0) != '> [!example]- 点开核对推理':
            raise ValueError('quiz marker')
        if len(lines) != 3:
            raise ValueError('quiz size')
        result.extend(['## '+label,''])
        for idx, line in enumerate(lines, 1):
            prefix = ('> ' if j==8 else '')+str(idx)+'. '
            if not line.startswith(prefix):
                raise ValueError('quiz row')
            result.append(str(idx)+'. '+_plain(line.removeprefix(prefix)))
        result.append('')
    source, delim, _ = blocks[9].partition('\n---\n')
    refs = [s for s in source.splitlines() if s.strip()]
    if not delim or not blocks[10].startswith('阅读反馈\n') or refs.pop(0)!='参考来源' or len(refs)!=2:
        raise ValueError('source layout')
    result.extend(['## 参考来源',''])
    for line, url in zip(refs, urls):
        m = re.fullmatch(r'- (.+?)\. \[([^\]]+)\]\('+re.escape(url)+r'\)(?: · (.+))?', line)
        if not m:
            raise ValueError('source metadata')
        author, paper, journal = m.groups()
        suffix = ' · '+_plain(journal) if journal else ''
        result.append(f'- {_plain(author)}. [{_plain(paper)}]({url})'+suffix)
    return day, title, result


def _articles(root, pages, index):
    source = root/'PrivateData/blindspot/memory/history.jsonl'
    index.extend(['## 每日阅读',''])
    if not source.is_file() or not source.resolve().is_relative_to(root.resolve()):
        raise ValueError('missing publication history')
    curated = set()
    for filename in ('reading_first.json', 'reading_curated.json'):
        path = Path(__file__).resolve().with_name(filename)
        if path.is_file():
            curated.update(s['url'] for group in json.loads(path.read_bytes()).values() for s in group)
    seen, held = set(), 0
    for raw in reversed(source.read_text(encoding='utf-8-sig').splitlines()):
        if not raw.strip():
            continue
        rec = json.loads(raw)
        if rec.get('type') != '文章':
            continue
        try:
            day, title, page = _article(root, rec, curated)
        except (ValueError, TypeError, IndexError, KeyError, OSError, AttributeError):
            held += 1
            continue
        if day in seen:
            raise ValueError('ambiguous publication')
        seen.add(day)
        pages[f'articles/{day}.md'] = page
        index.append(f'- {day}　[{title}](articles/{day}.md)')
    index.append('')
    return dict(articles=len(seen), held_articles=held)


def export(root: Path, dest: Path) -> dict:
    """Create a new view in an empty directory. Only aggregate counts are returned."""
    root, dest = Path(root).resolve(strict=True), Path(dest).absolute()
    if dest.is_symlink() or dest.is_junction() or not dest.is_dir() or any(dest.iterdir()):
        raise ValueError('expected empty export directory')
    for folder in ('PrivateData','KnowledgeVault','System'):
        if dest.resolve().is_relative_to((root/folder).resolve()):
            raise ValueError('destination inside input')
    index = ['# 阅读与知识索引', '',
             '本副本保留公开来源的文章、逐条分类摘要和主题检查清单。个人补充、阅读偏好与原始对话仅可从单独的加密备份还原。', '',
             '对话按开始日期编号。主题与意图由规则归类，可能存在误判。', '']
    pages = {'README.md': index}
    stats = _articles(root, pages, index)
    stats.update(_chats(root, pages, index))
    for rel, lines in pages.items():
        path = dest / rel
        path.parent.mkdir(exist_ok=True)
        if not path.resolve().is_relative_to(dest.resolve()):
            raise ValueError('unexpected export path')
        with path.open('x', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(lines).rstrip()+'\n')
    return dict(files=len(pages), **stats)
