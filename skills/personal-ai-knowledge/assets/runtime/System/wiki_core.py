"""Read-only access to attributable evidence. No network or external prompts."""
from collections import defaultdict
import hashlib,json,re,sqlite3,time
from pathlib import Path
from datetime import datetime
from wiki_topics import clean_user,classify,category
from local_llm import LocalModel,atomic_json,MODELS

ROOT=Path(__file__).resolve().parents[1]
MODEL='qwen3:8b'
OTHER='其他提问'
STATES={'observed':'本人观察','verified':'已核验','accepted':'已采纳','conflicting':'存在冲突','deprecated':'已弃用','proposed':'待验证建议'}
SOURCES={'codex':'Codex','deepseek-harness':'DeepSeek Harness','claude-code':'Claude Code','workbuddy':'WorkBuddy',
         'chatgpt':'ChatGPT','gemini':'Gemini','deepseek-web':'DeepSeek 网页'}
WEB={'chatgpt','gemini','deepseek-web'}
DIGEST=re.compile('[a-f0-9]{64}')
CONFIG={'model':MODEL,'exclude_sessions':[],'exclude_messages':[],'exclude_topics':[],'exclude_profile_topics':[]}
def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def localday(ts):
    return datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
def plain(text,length=145):
    text=clean_user(str(text)[:6000])
    text=re.sub(r'(?i)(?:https?|file|data|javascript|obsidian|ftp)\s*:|www\.|[\w.+-]+@[\w.-]+|[a-zA-Z0-9_=-]{35,}', ' ',text)
    text=re.sub(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]',' ',text)
    text=' '.join(text.translate(str.maketrans('[]<>\x60!*|{}#~^$\\','【】《》｀！＊｜｛｝＃～＾＄＼')).split())
    return text[:length]+('…' if len(text)>length else '')
def compact(raw):
    s=raw[:15000]
    req=list(re.finditer(r'(?im)^#{1,4}\s*My request(?: for Codex)?\s*[:：]?\s*',s))
    if req and s.lstrip().startswith(('# Files ', '# Context ')):s=s[req[-1].end():]
    s=re.sub(r'(?s)~~~.*?~~~|\x60{3}.*?\x60{3}',' ',s)
    return clean_user(s)[:2500]
def rules(root):
    cfg=root/'PrivateData/profile/wiki_settings.json'
    if not cfg.exists():atomic_json(cfg,CONFIG)
    got=json.loads(cfg.read_text(encoding='utf-8-sig'))
    if not isinstance(got,dict) or set(got)-set(CONFIG):raise ValueError('invalid settings')
    settings={**CONFIG,**got}
    for key,value in settings.items():
        if key=='model':
            if value not in MODELS:raise ValueError('local model required')
        elif not isinstance(value,list) or not all(isinstance(v,str) and v for v in value):
            raise ValueError('invalid exclusions')
    return settings

def archived(root,cfg,now):
    path=root/'PrivateData/indexes/memory.sqlite'
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=25)
    db.row_factory=sqlite3.Row
    records={}
    try:
        db.execute('PRAGMA query_only=ON')
        for r in db.execute('SELECT * FROM messages WHERE ts<=? ORDER BY ts,id',(now,)):
            meta=json.loads(r['meta'])
            src,mid,sid,role=r['source'],r['message_id'],r['session_id'],r['role']
            if not (src in SOURCES and role in ('user','assistant') and DIGEST.fullmatch(mid) and DIGEST.fullmatch(sid)
                    and meta.get('message_id')==mid and meta.get('session_id')==sid and meta.get('source')==src
                    and meta.get('role')==role and meta.get('schema_version')==1
                    and meta.get('allow_remote_backup') is False
                    and meta.get('ownership')==('user_confirmed' if src in WEB else 'local_verified')
                    and str(meta.get('evidence','')).startswith('manual:' if src in WEB else 'local:')
                    and (role!='user' or meta.get('allow_profile') is True)):
                continue
            if sid in cfg['exclude_sessions']:continue
            if mid in cfg['exclude_messages']:
                # An excluded prompt also ends the previous prompt's answer chain.
                if role=='user':
                    records[mid]=dict(session=sid,turn=meta.get('turn_id'),role=role,skip=True)
                continue
            records[mid]=dict(mid=mid,session=sid,source=src,ts=r['ts'],role=role,turn=meta.get('turn_id'),
                              text=compact(r['content']),topics=[])
    finally:db.close()
    return records

class Corpus:
    def __init__(self,root=ROOT,now=None):
        self.root=root
        self.now=time.time() if now is None else now
        self.cfg=rules(root)
        self.rows=archived(root,self.cfg,self.now)
        self.answers={}
        self.groups=defaultdict(list)
        self.signals=[]
        self.unfiled=[]
        self.sessions=defaultdict(list)
        self.by_topic=defaultdict(set)
        last={}
        skip=set(self.cfg['exclude_topics'])
        exclude=set()
        for mid,r in self.rows.items():
            sid=r['session']
            k=(sid,r['turn'])
            if r['role']=='user':
                last[k]=mid
                if r.get('skip'):
                    exclude.add(mid)
                    continue
                topics=classify(r['text'])
                if skip.intersection(topics):
                    exclude.add(mid)
                    continue
                if topics==[OTHER]:
                    self.unfiled.append(mid)
                else:
                    r['topics']=topics
                    for topic in topics:
                        self.groups[topic].append(mid)
                        self.by_topic[topic].add(sid)
                        if topic not in self.cfg['exclude_profile_topics']:
                            self.signals.append(dict(topic=topic,mid=mid,session=sid,ts=r['ts'],text=r['text']))
            elif k in last:
                if last[k] in exclude:
                    exclude.add(mid)
                    continue
                if r['text']:self.answers[last[k]]=mid
            self.sessions[sid].append(mid)
        for mid in exclude:self.rows.pop(mid)
        self.topics=sorted(self.groups,key=lambda t:(-len(self.by_topic[t]),-len(self.groups[t]),t))
        self.samples={t:self._sample(t) for t in self.topics}
        self.keys={t:digest(['q3-v1',self.cfg['model'],t,items]) for t,items in self.samples.items()}
        self.cache_path=root/'PrivateData/profile/topic_summaries.json'
        prior=json.loads(self.cache_path.read_bytes()) if self.cache_path.is_file() else {}
        self.cache={k:v for k,v in prior.items() if k in self.keys and v['key']==self.keys[k]
                    and v['mid'] in self.groups[k] and (not v.get('answer') or v['answer'] in self.rows)}

    def _sample(self,topic):
        def rank(mid):
            row=self.rows[mid]
            quality=(3 if mid in self.answers else 0)+(2 if row['topics'][0]==topic else 0)
            quality+=min(len(row['text']),130)/55
            return (quality,row['ts'])
        samples=[]
        seen=set()
        for mid in sorted(self.groups[topic],key=rank,reverse=True):
            r=self.rows[mid]
            if r['session'] in seen:continue
            seen.add(r['session'])
            aid=self.answers.get(mid)
            question=plain(r['text'],210)
            answer=plain(self.rows[aid]['text'],260) if aid else ''
            if question:samples.append([mid,aid,question,answer])
            if len(samples)==3:break
        return samples
    def related(self,topic):
        scores=[]
        for other in self.groups:
            if other==topic:continue
            inter=len(self.by_topic[topic]&self.by_topic[other])
            if inter:scores.append((inter,other))
        return sorted(scores,reverse=True)[:5]
    def process(self,limit=0,engine=LocalModel):
        pending=[t for t in self.topics if t not in self.cache and self.samples[t]]
        atomic_json(self.cache_path,self.cache)
        result={'pending_before':len(pending),'generated':0,'failed':0,'calls':[]}
        if pending:
            with engine(self.cfg['model']) as model:
                for topic in pending[:limit or None]:
                    try:
                        sample=self.samples[topic]
                        out=model.extract(topic,[(q,a) for _,_,q,a in sample])
                        mid,aid,*_=sample[out['ref']-1]
                        body={k:plain(out[k],n) for k,n in [('problem',65),('proposal',145),('check',96)]}
                        if not all(body.values()):raise ValueError('empty response')
                        self.cache[topic]=dict(key=self.keys[topic],model=self.cfg['model'],mid=mid,answer=aid,
                                              status='proposed',date=localday(time.time()),**body)
                        atomic_json(self.cache_path,self.cache)
                        result['generated']+=1
                    except (ValueError,KeyError,IndexError,TimeoutError):
                        result['failed']+=1
                result['calls']=model.calls
        result['pending_after']=len(self.groups)-len(self.cache)
        return result
    def counts(self):
        return dict(messages=len(self.rows),sessions=len(self.sessions),questions=sum(r['role']=='user' for r in self.rows.values()),
                    grouped=len(set(x for v in self.groups.values() for x in v)),unfiled=len(self.unfiled),
                    topics=len(self.groups),summaries=len(self.cache),links=sum(len(self.related(t)) for t in self.groups))
if __name__=='__main__':
    import sys
    c=Corpus()
    print(c.counts(),flush=True)
    if sys.argv[1:]==['build']:
        result=c.process()
        atomic_json(ROOT/'System/logs/initial-extraction.json',result)
        print({k:v for k,v in result.items() if k!='calls'},flush=True)
