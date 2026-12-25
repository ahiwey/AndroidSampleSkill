"""Public seed selection stays separate from all network I/O."""
import json,datetime as dt,re,sys,hashlib
from pathlib import Path
SYS=Path(__file__).resolve().parent
SKILL=SYS/'daily-blindspot'
sys.path.insert(0,str(SKILL/'scripts'))
from memory_store import base_id,read_state,ensure_memory,today,write_text,recent_ids
from pick_topic import suggest
from log_entry import archive
from wiki_topics import category
from wiki_core import plain

ROUTES=['近期交叉','长期相邻','远域','近期交叉','自由探索','长期相邻','近期交叉','远域','长期相邻','近期交叉']
DIMENSIONS={
'statistics':'测试 数据 质量 连接 设备 排错 蓝牙 评估',
'causality':'测试 排查 排错 验证 评估 故障 逻辑 问题',
'economics':'项目 维护 协作 技能 资源 时间 管理',
'systems':'工程 架构 流程 连接 协议 性能 调试 自动化',
'games':'团队 协作 项目 版本 代理 组织 工作流',
'cognition':'设计 视觉 学习 知识 界面 提示词 评估',
'evolution':'版本 兼容 迁移 维护 发布',
'scale':'设计 界面 数据 设备 项目 架构',
'physics':'视觉 蓝牙 设备 颜色 通信 硬件',
'information':'知识 代码 模型 数据 工具 检索 网络 语言',
'decision':'项目 评估 选择 决策 质量 管理 维护',
'time':'效率 知识 学习 计划 项目 代码 维护'}
MATCH={
'statistics-simpson':'连接 蓝牙 设备 质量 测试 数据 代码 排错 安卓',
'statistics-regression':'性能 测试 评估', 'statistics-inspection':'等待 构建 耗时',
'causality-counterfactual':'故障 排错 Bug 测试', 'economics-sunk':'迁移 重构 版本',
'cognition-confirmation':'排查 排错 代码 评审', 'systems-delay':'同步 自动化 工作流',
'games-commitment':'协作 代理', 'physics-blue-sky':'视觉 界面 设计',
'decision-planning-fallacy':'交付 工作流 自动化', 'information-compression-limit':'压缩 混淆'}
# Avoid automated high-stakes topics requiring individualized or clinical review.
HOLD={'statistics-base-rate','evolution-antibiotic','evolution-antagonistic-pleiotropy','causality-posthoc'}
FAMILIES={'statistics-berkson':'collider','causality-collider':'collider'}
def family(t):return FAMILIES.get(base_id(t),base_id(t))
def jsonread(path,default):
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else default
def work(root):return root/'PrivateData'/'blindspot'
def bank():return jsonread(SKILL/'references/blindspot-bank.json',{})
def context(root,profile):
    att=jsonread(root/'PrivateData/profile/attention.json',{})
    def topics(key):
        return [x['topic'] for x in att.get(key,[]) if category(x.get('topic'))!='其他' and x.get('questions',0)>0][:15]
    short=list(dict.fromkeys(topics('focus7')+topics('focus30')))[:15]
    long=topics('focus90')
    pref=profile.get('reading_feedback',{})
    return dict(short=short,long=long,revisit=topics('revisit'),pref=pref)
def scores(root,profile,history,date):
    _,picks=suggest(bank(),profile,history,date,500,30)
    recent=[h for h in history if 0<=(date-dt.date.fromisoformat(h['date'])).days<30]
    fam={family(h['topic_id']) for h in recent}
    prior={base_id(r['topic_id']) for r in history}
    state=context(root,profile)
    short,long=state['short'],state['long']
    prefs=state['pref']
    more={p['dim'] for p in prefs.get('deeper',[])[-3:]}
    manual=' '.join(str(x) for k in ('interests','recent_focus') for x in profile.get(k,[]) if isinstance(x,str))
    known=set(profile.get('known_domains',[]))
    route=ROUTES[len(history)%len(ROUTES)]
    level=profile.get('level','进阶')
    rank=[]
    for x in picks:
        key=base_id(x['id'])
        dim=x['dim']
        if family(key) in fam or key in HOLD or key in profile.get('avoid',[]):continue
        words=MATCH.get(key,DIMENSIONS.get(dim,'')).split()
        active=[t for t in short if any(w in t for w in words)]
        adjacent=[t for t in long if any(w in t for w in words)]
        manual_match=dim in manual or x['dim_name'] in manual or any(w in manual for w in words)
        align=min(1,.35*len(active)+.22*len(adjacent)+.4*manual_match+.4*(dim in more))
        novel=.12 if key in prior else .35 if dim in known or x['dim_name'] in known else 1
        teach=.95 if level=='进阶' else (.65 if dim in ('information','physics','statistics') and level=='入门' else .9)
        transfer=1 if key in MATCH else .85 if active else .55
        cross=1 if dim in ('evolution','cognition','physics','economics','games','decision','time') else .72
        diversity=0 if dim==profile.get('last_dim') else 1/(1+sum(h['dim']==dim for h in recent))
        tie=int(hashlib.sha256((date.isoformat()+key).encode()).hexdigest()[:8],16)/2**32
        target={'近期交叉':align,'长期相邻':min(1,.4*len(adjacent)+.35*manual_match+.4*(dim in more)),
                '远域':1-align,'自由探索':tie}[route]
        score=25*target+25*novel+20*teach+15*transfer+10*cross+5*diversity
        # Avoid exhausting a single field even when one work domain dominates the last week.
        sort=(key=='statistics-simpson' and bool(active) and not history,dim!=profile.get('last_dim'),
              key not in prior,round(score,3),tie)
        rank.append((sort,{**x,'base':key,'score':round(score,2),'route':route,'focus':(active or adjacent)[:2],
                           'level':level if level in ('入门','进阶','深入') else '进阶'}))
    return [row for _,row in sorted(rank,key=lambda it:it[0],reverse=True)]
