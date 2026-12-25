"""A local, once-per-day blindspot issue with an independent publication journal."""
import datetime as dt
import hashlib,json,os,sys,time
from pathlib import Path
from contextlib import contextmanager
from reading_rank import today,archive,base_id,work,read_state,ensure_memory,write_text,scores,jsonread
from reading_article import render,safe_filename,draft
from reading_evidence import review_sources,curated,pair_ok
from reading_feedback import sync
from reading_writer import ROOT,CodexUnavailable,fingerprint
from local_llm import atomic_json
from wiki_vault import protect
from wiki_core import plain

SUB='04-Daily-Blindspot'
INDEX=SUB+'/阅读索引'
def sha(text):return hashlib.sha256(text.encode()).hexdigest()
@contextmanager
def lock(folder):
    import msvcrt
    folder.mkdir(exist_ok=True,parents=True)
    with (folder/'reading.lock').open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            yield False
            return
        try:yield True
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def location(root,rec):
    folder=(root/'KnowledgeVault'/SUB/'daily').resolve()
    p=(root/rec['file']).resolve()
    if (p.parent!=folder or not folder.is_relative_to(root.resolve()) or p.suffix!='.md'
        or not p.name.startswith(rec['date']+'-文章-')):raise ValueError('unexpected path')
    return p

def library(root,rows):
    vault=root/'KnowledgeVault'
    result=[]
    for rec in sorted(rows,key=lambda r:r['date'],reverse=True):
        if rec.get('type')!='文章':continue
        p=location(root,rec)
        label=plain(rec['title'],70)
        rel=p.relative_to(vault).with_suffix('').as_posix()
        result.append((rec,rel,label,p.is_file()))
    lines=['# 每日认知盲区','', '[[Home|知识库首页]]　 · 　[[02-Areas/关注画像|近期关注]]','']
    if result:
        rec,rel,label,ok=result[0]
        if ok:lines+=['> [!abstract] 最新一期 · '+rec['date'],'> [['+rel+'|'+label+']]','>','> [['+rel+'#阅读反馈|记录阅读反馈]]','']
    lines+=['在文末勾选反馈或记下卡点，每半小时同步到本机学习记录。勾选后再次点击可以撤销。','','## 阅读记录','']
    for rec,rel,label,ok in result:
        lines.append('- '+rec['date']+'　'+('[['+rel+'|'+label+']]' if ok else '文件缺失')+'　·　'+str(rec.get('minutes','约 10'))+' 分钟')
    result=protect(vault,INDEX,'\n'.join(lines))
    if root==ROOT and (vault/'Home.md').is_file():
        from wiki import exclusive
        from wiki_core import Corpus
        from wiki_vault import Vault,HOME
        with exclusive(root) as acquired:
            if not acquired:raise RuntimeError('wiki busy')
            v=Vault(Corpus(root))
            v.home()
            protect(vault,HOME,v.pages[HOME])
    return result

def verify_article(root,rec):
    p=location(root,rec)
    if not p.is_file():return False
    text=p.read_text(encoding='utf-8-sig')
    return (rec['date'] in text and '# '+rec['title'] in text and '## 阅读反馈' in text
            and '## 参考来源' in text and '## 参考答案' in text and '## 试着判断' in text)

def publish(root,day,pick,packet,folder):
    if not pair_ok(packet['job']['sources']):raise ValueError('evidence')
    proof=jsonread(folder/'sources.json',{})
    if proof.get('key')!=pick['base'] or proof.get('sources')!=packet['job']['sources'] or len(proof.get('proof',[]))!=2:
        raise ValueError('unverified draft')
    if root==ROOT:
        receipt=jsonread(folder/'checked.json',{})
        if (packet.get('engine')!='codex' or receipt.get('engine')!='codex' or receipt.get('model')!=packet.get('model')
            or receipt.get('verified')!=fingerprint(packet) or receipt.get('checks')!=5):
            raise ValueError('codex_review_missing')
    article,size,minutes=render(pick,packet,day)
    title=packet['job']['title']
    fp='KnowledgeVault/'+SUB+'/daily/'+safe_filename(day,title)
    rec=dict(date=day.isoformat(),type='文章',dim=pick['dim'],topic_id=pick['id'],title=title,
             summary=plain(packet['job'].get('summary') or packet['job']['scenario'],58),file=fp,minutes=minutes,words=size,model=packet['model'],
             sources=[x['url'] for x in packet['job']['sources']],digest=sha(article),route=pick['route'])
    if packet.get('engine')=='codex':
        rec['engine']='codex'
        rec['review_hint']=packet.get('review_hint','')
    if packet.get('reminder') and packet.get('reviewed_topic'):
        rec['reviewed_topic']=packet['reviewed_topic']
    ready=folder.parent/'ready.json'
    atomic_json(ready,dict(record=rec,content=article))
    return commit(root,day,ready)

def commit(root,day,ready):
    bundle=jsonread(ready,{})
    rec,text=bundle['record'],bundle['content']
    if rec['date']!=day.isoformat() or rec['digest']!=sha(text):raise ValueError('bad journal')
    if root==ROOT and rec.get('engine')!='codex':raise ValueError('unexpected_engine')
    mem=ensure_memory(work(root))
    _,hist=read_state(mem)
    if any(r['date']==day.isoformat() and r['type']=='文章' for r in hist):raise ValueError('already recorded')
    target=location(root,rec)
    target.parent.mkdir(exist_ok=True,parents=True)
    other=[p for p in target.parent.glob(day.isoformat()+'-文章-*.md') if p!=target]
    if other:raise FileExistsError('another article')
    if not target.exists():
        # The journal and vault are on the same volume. A Win32 rename never replaces another user's file.
        tmp=ready.with_name('article.new')
        tmp.write_bytes(text.encode())
        tmp.rename(target)
    if sha(target.read_text(encoding='utf-8'))!=rec['digest'] or not verify_article(root,rec):
        raise FileExistsError('review manual file')
    ack=archive(mem,rec,day,False)
    if not ack.get('ok') or ack['record']['file']!=rec['file']:raise ValueError('archive rejected')
    profile,history=read_state(mem)
    if history[-1]!=rec or profile.get('last_dim')!=rec['dim'] or rec['topic_id'] not in profile['topics_done']:
        raise ValueError('history')
    return dict(status='published',size=rec['words'],minutes=rec['minutes'],total=len(history),index=library(root,history),model=rec['model'],engine=rec.get('engine','test'))

def after_crash(mem,rows,profile):
    if not rows:return
    last=rows[-1]
    if last['topic_id'] not in profile.get('topics_done',[]):
        profile.setdefault('topics_done',[]).append(last['topic_id'])
        profile['last_dim']=last['dim']
        atomic_json(mem/'profile.json',profile)

def choose(root,day,profile,hist,ranked,folder,source_fn=review_sources):
    checkpoint=folder/'selection.json'
    chosen=jsonread(checkpoint,{})
    old=next((p for p in ranked if p['id']==chosen.get('id')),None)
    if old:ranked=[old]+[x for x in ranked if x!=old]
    known=set(curated())
    order=ranked[:4]+[x for x in ranked[4:] if x['base'] in known]+[x for x in ranked[4:] if x['base'] not in known]
    for pick in order[:10]:
        sub=folder/pick['id']
        if (sub/'rejected.json').exists():continue
        proof=jsonread(sub/'sources.json',{})
        if proof.get('key')==pick['base'] and pair_ok(proof.get('sources')) and len(proof.get('proof',[]))==2:
            pair=proof['sources']
        else:
            try:pair=source_fn(pick['base'],sub)
            except Exception:continue
        if not pair_ok(pair):continue
        atomic_json(checkpoint,{'id':pick['id']})
        return pick,pair,sub
    raise LookupError('no verified source pair')

def execute(root,day,action,writer=draft,source_fn=review_sources):
    folder=work(root)/'work'/day.isoformat()
    mem=ensure_memory(work(root))
    profile,hist=read_state(mem)
    after_crash(mem,hist,profile)
    feedback=sync(root,mem,hist)
    if action=='feedback':
        return dict(status='feedback',**feedback)
    slots=[r for r in hist if r['date']==day.isoformat() and r['type']=='文章']
    if slots:
        if len(slots)!=1 or not verify_article(root,slots[0]):raise ValueError('missing article or duplicate')
        return dict(status='existing',total=len(hist),index=library(root,hist))
    if action=='verify':raise FileNotFoundError('no article')
    ready=folder/'ready.json'
    if ready.is_file():return commit(root,day,ready)
    profile,hist=read_state(mem)
    ranked=scores(root,profile,hist,day)
    if not ranked:raise LookupError('topic pool')
    pick,sources,sub=choose(root,day,profile,hist,ranked,folder,source_fn)
    tries=folder/'attempts.json'
    state=jsonread(tries,{'count':0})
    if state['count']>=4:raise RuntimeError('attempt limit')
    atomic_json(tries,{'count':state['count']+1})
    try:
        packet=writer(root,pick,sources,profile,hist,sub)
        if packet['job']['sources']!=sources:raise ValueError('changed sources')
        if root==ROOT and day!=today():raise RuntimeError('day changed')
        return publish(root,day,pick,packet,sub)
    except ValueError:
        if not (sub/'rejected.json').exists():atomic_json(sub/'rejected.json',dict(status='needs review'))
        raise

def main(action,root=ROOT):
    if action not in ('daily','feedback','verify','trial'):raise ValueError('action')
    day=today()
    log=root/'System/logs'/('reading-feedback.json' if action=='feedback' else 'reading.json')
    start=time.monotonic()
    with lock(work(root)) as acquired:
        if not acquired:
            stats={'status':'busy'}
        elif action=='daily' and dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).hour<10:
            stats={'status':'before_start'}
        else:
            try:stats=execute(root,day,action)
            except CodexUnavailable as exc:
                stats={'status':'held','error':'CodexUnavailable','reason':str(exc),'engine':'codex'}
            except Exception as exc:
                stats={'status':'held','error':type(exc).__name__}
        stats.update(day=day.isoformat(),action=action,seconds=round(time.monotonic()-start,2))
        if stats['status']!='busy':atomic_json(log,stats)
    if sys.stdout:print(json.dumps(stats))
    return 1 if stats['status']=='held' or (action=='daily' and stats['status']=='busy') else 0
if __name__=='__main__':sys.exit(main(sys.argv[1] if len(sys.argv)>1 else 'verify'))
