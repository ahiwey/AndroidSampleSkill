"""Generate a linked Obsidian vault with separate, persistent human notes."""
from collections import Counter,defaultdict
from datetime import datetime,date
import hashlib,os,re,json
from pathlib import Path
from wiki_core import SOURCES,STATES,DIGEST,category,localday,plain
from wiki_profile import render_profile,build_profile
from local_llm import atomic_json

HOME='Home'
PROFILE='02-Areas/关注画像'
REVIEW='02-Areas/我的核验'
LIST='90-Indexes/主题索引'
TIMELINE='90-Indexes/对话时间线'
AUDIT='05-Reviews/知识复查'
INBOX='00-Inbox/待归类'
MANUAL='06-Resources/使用指南'
REVIEW_TEXT="""# 我的核验

在下面每行写一条记录，字段用半角竖线分隔。修改后运行根目录的「更新知识库」。这页只由你编辑。

日期 | 主题名 | 状态 | 消息编号 | 结论 | 验证环境、证据或理由

- 日期请写成年月日，如 2026-12-24。主题名复制主题卡标题，消息编号复制该主题下出处页里的 64 位提问编号。
- 状态选 observed（本人观察）、verified（已核验）、accepted（已采纳）、conflicting（存在冲突）或 deprecated（已弃用）。
- 标为 verified 时，请写明适用版本、项目范围、测试手段与结果。程序不会替你核实判断。
- 同一主题和消息按日期取最新记录，原始修订会保留在这里。撤回记录时可将对应行删去。输入格式出错会在复查页提示行号。
- 请勿写入账号、口令、隐私数据或链接。

## 核验记录
"""
HELP="""# 使用指南

从 [[Home|首页]] 进入主题卡，先看我的核验，再看待验证建议。点击日期或消息编号短码即可跳到出处页。复制完整消息编号，在「打开个人记忆」的全部来源搜索框里粘贴并回车，即可定位原文及上下文。复制会话编号能检索整段会话。

## 如何判断可信度

模型只处理已归类提问的代表性片段和能匹配的可见回答。它可能误读条件或生成不准确的步骤。主题频次只表示提问记录。工作记录、设备实测和版本差异需由你确认。请在 [[02-Areas/我的核验|我的核验]] 记录结论及依据。该文件由你维护，程序没有权限把模型建议提升为人工核验。

## 怎样维护

- 每天本机整理更新。急需刷新时可运行「更新知识库」。离线也能阅读现有卡片。
- 自动生成区下面的「我的补充」可自由编辑。直接修改自动区后，这份笔记会被保留并暂停更新，详见 [[05-Reviews/知识复查|知识复查]]。
- 在 PrivateData/profile/wiki_settings.json 中填写 exclude_sessions 或 exclude_messages 的 64 位编号，可排除指定记录。exclude_topics 按主题名排除整条相关提问，exclude_profile_topics 只排除对应画像主题。数组只接受 JSON 字符串。更新后检查复查页。归档、人工记录和 Obsidian 旧版本不会一并删除。
- 画像按 7、30、90 天滚动，实际覆盖取决于已有资料。不能据此推定能力水平或未掌握的内容。
- 新项目笔记放 03-Projects，参考资料放 06-Resources。请在 00-Inbox 先收集零散想法。每日文章保存在 04-Daily-Blindspot，文末可勾选阅读反馈。
- 本机明文资料请自行保护。本库未启用云同步、社区插件或外部模型。不要将整个目录加入共享仓库。
"""

def link(path,label):
    return '[['+path+'|'+label+']]'
def topic_path(t):
    if category(t)=='其他' or not re.fullmatch(r'[\w一-鿿]+',t):raise ValueError('invalid topic')
    return f'01-Wiki/{category(t)}/{t}'
def topic_link(t):return link(topic_path(t),t)
def day_path(day):return '90-Indexes/出处/'+day
def review_items(content,c):
    entries={}
    bad=[]
    for n,line in enumerate(content.splitlines(),1):
        if not line.strip() or line.startswith(('日期 |','- ','#')) or '|' not in line:continue
        try:
            day,t,state,mid,claim,basis=[p.strip() for p in line.split('|')]
            date.fromisoformat(day)
            if (day>localday(c.now) or state not in STATES or state=='proposed' or mid not in c.rows
                or t not in c.rows[mid]['topics'] or not plain(claim) or not plain(basis)):
                raise ValueError()
            if (t,mid) not in entries or day>=entries[t,mid][0]:
                entries[t,mid]=(day,state,mid,plain(claim,220),plain(basis,220))
        except ValueError:bad.append(n)
    result=defaultdict(list)
    for (t,_),record in entries.items():result[t].append(record)
    return result,bad

def safe_file(vault,rel):
    p=vault/(rel+'.md')
    if not p.resolve().is_relative_to(vault.resolve()) or p.is_symlink():raise ValueError('outside vault')
    return p
def write_text(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp-'+str(os.getpid()))
    tmp.write_bytes(text.encode('utf-8'))
    os.replace(tmp,path)
def protect(vault,rel,body):
    path=safe_file(vault,rel)
    tail='\n\n## 我的补充\n\n'
    if path.exists():
        old=path.read_text(encoding='utf-8')
        match=re.search(r'\n<!-- PersonalAI:end:([a-f0-9]{64}) -->(.*)\Z',old,re.S)
        if not match or hashlib.sha256(old[:match.start()].encode()).hexdigest()!=match[1]:
            return 'protected'
        tail=match[2]
    block=body.strip()
    text=block+'\n<!-- PersonalAI:end:'+hashlib.sha256(block.encode()).hexdigest()+' -->'+tail
    if path.exists() and text==old:return 'unchanged'
    write_text(path,text)
    return 'written'

class Vault:
    def __init__(self,c):
        self.c=c
        self.vault=c.root/'KnowledgeVault'
        self.profile_dir=c.root/'PrivateData/profile'
        self.profile=build_profile(c.signals,c.now)
        self.pages={}
        self.protected=[]
        self.writes=Counter()
        self.byday=defaultdict(list)
        for mid,r in c.rows.items():
            self.byday[localday(r['ts'])].append(mid)
    def evidence(self,mid):
        r=self.c.rows[mid]
        day=localday(r['ts'])
        name='提问' if r['role']=='user' else '回答'
        return link(day_path(day)+'#^m-'+mid[:20],f'{day[5:]} {name} {mid[:6]}')
    def init(self):
        v=self.vault
        for sub in ('00-Inbox','01-Wiki','02-Areas','03-Projects','04-Daily-Blindspot','05-Reviews','06-Resources','90-Indexes/出处'):
            (v/sub).mkdir(parents=True,exist_ok=True)
        for rel,content in [(REVIEW,REVIEW_TEXT),(MANUAL,HELP)]:
            p=safe_file(v,rel)
            if not p.exists():write_text(p,content)
        self.review,self.bad=review_items(safe_file(v,REVIEW).read_text(encoding='utf-8-sig'),self.c)
    def page(self,path,title,lines):
        self.pages[path]='---\ncssclasses:\n  - personalai\n---\n\n# '+title+'\n\n'+'\n'.join(lines)
    def sources(self):
        c=self.c
        timeline=['[[Home|首页]]  /  [[90-Indexes/主题索引|主题索引]]','',
                  '点击日期查看消息编号。每个日期按本地时间划分。','']
        for day in sorted(self.byday,reverse=True):
            mids=self.byday[day]
            sessions=defaultdict(list)
            for mid in mids:sessions[c.rows[mid]['session']].append(mid)
            refs=', '.join(sorted({SOURCES[c.rows[m]['source']] for m in mids}))
            timeline.append(f"- {link(day_path(day),day)}   ·   {len(sessions)} 个会话   ·   {len(mids)} 条消息   ·   {refs}")
            parts=['[[90-Indexes/对话时间线|返回时间线]]  /  [[Home|首页]]','',
                   '> 复制完整编号，在「打开个人记忆」中选择全部来源，粘贴编号并回车。下方只列元数据。','']
            for sid,rows in sessions.items():
                r=c.rows[rows[0]]
                parts.extend(['## '+SOURCES[r['source']]+'  ·  '+sid[:10],'','会话编号  '+chr(96)+sid+chr(96),''])
                for mid in rows:
                    row=c.rows[mid]
                    who='我' if row['role']=='user' else 'AI'
                    hm=datetime.fromtimestamp(row['ts']).strftime('%H:%M')
                    labels='、'.join(topic_link(t) for t in row['topics'])
                    parts.extend([f'{hm}  ·  {who}  {labels}  '+chr(96)+mid+chr(96)+' ^m-'+mid[:20],''])
            self.page(day_path(day),day+' · 对话出处',parts)
        self.page(TIMELINE,'对话时间线',timeline)
    def topic(self,t):
        c=self.c
        ids=c.groups[t]
        state=sorted(self.review[t],reverse=True)
        cached=c.cache.get(t)
        links=c.related(t)
        p=['[[Home|首页]]  /  [[90-Indexes/主题索引|主题索引]]  /  '+category(t),'',
            f"**{len(ids)}** 条提问　 **{len(c.by_topic[t])}** 个会话　 最近提问 {localday(c.rows[ids[-1]]['ts'])}",'']
        if state:
            p.extend(['## 我的核验',''])
            for day,status,mid,claim,basis in state:
                p.extend([f'**{STATES[status]}** · {day} · {self.evidence(mid)}','',claim,'','依据与范围　'+basis,''])
        if cached:
            source=self.evidence(cached['mid'])
            if cached.get('answer'):source+='  /  '+self.evidence(cached['answer'])
            if any(r[2]==cached['mid'] and r[1] in ('deprecated','conflicting') for r in state):
                p.extend(['> [!warning] 已标记冲突或弃用','> 已隐藏相关模型建议，请以核验记录为准。',''])
            else:
                p.extend(['## '+plain(cached['problem'],66),'',
                   '> [!note] 待验证建议','> '+plain(cached['proposal']),'',
                   '**如何核验**　'+plain(cached['check'],96),'',
                   '来源　'+source,'',f"本地 {cached['model']} · {cached['date']} · 从 {len(c.samples[t])} 组代表性材料中选取一例。",''])
        else:p.extend(['> 主题已归档，等待本机模型提炼。',''])
        p.extend(['[[02-Areas/我的核验|记录校订和核验依据]]',''])
        if links:
            p.extend(['## 相关主题',''])
            p.extend([f'- {topic_link(other)}　{n} 个共同会话' for n,other in links])
        p.extend(['','## 提问出处','','按时间倒序列出。链接可定位到对应消息编号。',''])
        for mid in reversed(ids):
            r=c.rows[mid]
            suffix='　'+self.evidence(c.answers[mid]) if mid in c.answers else ''
            p.append('- '+self.evidence(mid)+'　'+SOURCES[r['source']]+suffix)
        self.page(topic_path(t),t,p)

    def index(self):
        c=self.c
        p=['[[Home|首页]]  /  [[02-Areas/关注画像|关注画像]]  /  [[90-Indexes/对话时间线|对话时间线]]','']
        for group in ('Android','AI','工程经验','跨领域知识'):
            topics=[t for t in c.topics if category(t)==group]
            if topics:
                p.extend(['## '+group,''])
                for t in topics:
                    item=c.cache.get(t)
                    title=plain(item['problem'],48) if item else '等待提炼'
                    p.append('- '+topic_link(t)+'　'+title)
                p.append('')
        self.page(LIST,'主题索引',p)
        self.page(PROFILE,'关注画像',['[[Home|首页]]  /  [[90-Indexes/主题索引|主题索引]]','',
                  '> [!info] 只统计本人明确提到的主题','> 关注频次不代表掌握程度，也不包含 AI 回复。','',
                  render_profile(self.profile,topic_link,self.evidence)])
        inbox=['[[Home|首页]]  /  [[90-Indexes/对话时间线|对话时间线]]','',
               f'{len(c.unfiled)} 条提问暂时没有明确主题，未计入画像。此处按日期保留所有出处。','']
        d=defaultdict(list)
        for mid in reversed(c.unfiled):d[localday(c.rows[mid]['ts'])].append(mid)
        for day,items in d.items():inbox.extend(['## '+day,'','　'.join(self.evidence(mid) for mid in items),''])
        self.page(INBOX,'待归类',inbox)
    def audit(self):
        c=self.c
        review=[r for rows in self.review.values() for r in rows]
        conflict=[t for t in self.review if any(r[1]=='conflicting' for r in self.review[t])]
        retired=[t for t in self.review if any(r[1]=='deprecated' for r in self.review[t])]
        stale=[t for t in c.topics if c.now-c.rows[c.groups[t][-1]]['ts']>90*86400]
        todo=[t for t in c.topics if t not in c.cache]
        bodies=defaultdict(list)
        for t,e in c.cache.items():
            bodies[re.sub(r'[^\w]+','',e['proposal']).casefold()].append(t)
        duplicates=[topics for topics in bodies.values() if len(topics)>1]
        p=['[[Home|首页]]  /  [[02-Areas/我的核验|我的核验]]','',
           f"截至 {localday(c.now)}，共 {len(review)} 条有效人工记录，其中 {sum(r[1]=='verified' for r in review)} 条标为已核验。",
           '','冲突与弃用由本人标记。重复检测按去除标点后的相同建议进行。每次更新都会检查，周日另做一次复查。','']
        for title,topics in [('待提炼',todo),('有冲突的主题',conflict),('有弃用记录的主题',retired),('超过 90 天没有新提问',stale)]:
            p.extend(['## '+title,'','、'.join(topic_link(t) for t in topics) or '暂无。',''])
        p.extend(['## 可能重复的建议',''])
        p.extend(['- '+'、'.join(topic_link(t) for t in group) for group in duplicates] or ['暂无。'])
        p.extend(['','## 待核对的手动编辑',''])
        p.extend(['- 保留手动修改，暂停自动写入　'+link(path,path.split('/')[-1]) for path in self.protected])
        if self.bad:p.append('核验记录中以下行需要检查　'+', '.join(map(str,self.bad)))
        if not self.bad and not self.protected:p.append('暂无。')
        self.page(AUDIT,'知识复查',p)
        return dict(duplicate_groups=len(duplicates),conflicts=len(conflict),stale=len(stale),
                    reviewed=len(review),verified=sum(r[1]=='verified' for r in review),bad_review_lines=len(self.bad))
    def home(self):
        c=self.c
        counts=c.counts()
        p=['**本机私人库**　 /　 '+localday(c.now)+'　 /　 '+c.cfg['model'],'',
           '[[90-Indexes/主题索引|浏览主题]]　 · 　[[02-Areas/关注画像|关注画像]]　 · 　[[90-Indexes/对话时间线|查找出处]]　 · 　[[05-Reviews/知识复查|知识复查]]','',
           '> [!abstract] 已接入第一阶段归档',
           f"> **{counts['sessions']}** 个会话　 · 　**{counts['messages']}** 条消息　 · 　**{counts['topics']}** 个主题",
           f"> {counts['grouped']} 条提问已归类，{counts['unfiled']} 条在 [[00-Inbox/待归类|待归类]]。已生成 {counts['summaries']} 张本地提炼卡。",'',
           '## 最近在关注什么','']
        focus=self.profile['focus7'][:5]
        p.extend([f"- {topic_link(r['topic'])}　{r['questions']} 条提问，来自 {r['sessions']} 个会话" for r in focus] or ['最近七天暂无可归类的提问。'])
        p.extend(['','## 从一个问题开始',''])
        picks=sorted([t for t in c.topics if t in c.cache],key=lambda t:c.rows[c.groups[t][-1]]['ts'],reverse=True)
        for t in picks[:5]:
            item=c.cache[t]
            p.append('- '+link(topic_path(t),plain(item['problem'],52))+'　·　'+t)
        if not picks:p.append('待本机提炼完成后显示。')
        p.extend(['','## 我的工作区','',
                '[[02-Areas/我的核验|记录已验证的结论]]　 · 　[[00-Inbox/待归类|整理零散提问]]　 · 　[[06-Resources/使用指南|如何查原文和纠正画像]]','',
                '只根据本人提问统计兴趣。模型建议需核验，原始消息保留在库外的 PersonalAI 归档中。'])
        index='04-Daily-Blindspot/阅读索引'
        if safe_file(self.vault,index).is_file():
            card=['> [!tip] 每日认知盲区','> '+link(index,'阅读索引与反馈'),'']
            log=c.root/'PrivateData/blindspot/memory/history.jsonl'
            if log.is_file():
                for line in reversed(log.read_text(encoding='utf-8-sig').splitlines()):
                    try:
                        row=json.loads(line)
                        if row.get('type')!='文章':continue
                        slug=row['file'].removeprefix('KnowledgeVault/').removesuffix('.md')
                        if not re.fullmatch(r'04-Daily-Blindspot/daily/[\d-]{10}-文章-[^/\\\[\]|#\r\n]+',slug):continue
                        if not safe_file(self.vault,slug).is_file():continue
                        card=['> [!tip] 每日认知盲区 · '+plain(row['date'],10),
                              '> '+link(slug,plain(row['title'],65))+'　 · 　'+link(index,'往期与反馈'),'']
                        break
                    except (KeyError,ValueError,AttributeError,TypeError,OSError):
                        continue
            p[2:2]=card
        self.page(HOME,'个人知识库',p)
    def put(self,path,body):
        status=protect(self.vault,path,body)
        if status=='protected':self.protected.append(path)
        self.writes[status]+=1
    def run(self):
        self.init()
        self.sources()
        for t in self.c.topics:self.topic(t)
        self.index()
        self.home()
        manifest=self.profile_dir/'generated_notes.json'
        old=json.loads(manifest.read_bytes()) if manifest.exists() else []
        for path in old:
            if path not in self.pages and path!=AUDIT and safe_file(self.vault,path).exists():
                self.put(path,'# 已移出自动整理范围\n\n[[Home|返回首页]]')
        for path,body in self.pages.items():self.put(path,body)
        stats=self.audit()
        self.put(AUDIT,self.pages[AUDIT])
        atomic_json(self.profile_dir/'attention.json',self.profile)
        atomic_json(manifest,sorted(set(self.pages)|set(self.protected)))
        return {**stats,**dict(self.writes),**validate(self.vault,list(self.pages))}

def validate(vault,pages):
    bodies={p:safe_file(vault,p).read_text(encoding='utf-8') for p in pages}
    refs=missing=0
    for p,body in bodies.items():
        body=body.split('<!-- PersonalAI:end:',1)[0]
        for ref in re.findall(r'\[\[([^\]|]+)(?:\|[^\]]*)?\]\]',body):
            path,_,block=ref.partition('#^')
            refs+=1
            if path not in bodies:
                extra=path in (REVIEW,MANUAL,'04-Daily-Blindspot/阅读索引') or path.startswith('04-Daily-Blindspot/daily/')
                if not extra or not safe_file(vault,path).is_file():missing+=1
            elif block and ('^'+block) not in bodies[path]:missing+=1
    return dict(auto_pages=len(pages),references=refs,broken=missing)
