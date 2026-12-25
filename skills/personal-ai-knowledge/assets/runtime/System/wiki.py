"""PersonalAI phase two. The only unattended jobs are update and audit."""
from contextlib import contextmanager
from datetime import datetime
import json,os,sys,time
from local_llm import atomic_json
from wiki_core import Corpus,ROOT
from wiki_vault import Vault,validate

@contextmanager
def exclusive(root):
    import msvcrt
    lock=root/'PrivateData/profile/wiki.lock'
    lock.parent.mkdir(parents=True,exist_ok=True)
    with lock.open('a+b') as file:
        file.seek(0)
        try:msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            yield False
            return
        try:yield True
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)

def run(action,root=ROOT):
    if action not in ('update','audit','verify','status'):raise ValueError('action')
    log=root/'System/logs/knowledge.json'
    if action=='status':return json.loads(log.read_bytes()) if log.is_file() else {'status':'no runs'}
    with exclusive(root) as acquired:
        if not acquired:return dict(status='busy')
        c=Corpus(root)
        if action=='verify':
            paths=json.loads((root/'PrivateData/profile/generated_notes.json').read_bytes())
            return {**c.counts(),**validate(root/'KnowledgeVault',paths)}
        start=time.monotonic()
        stats=dict(action=action,started=datetime.now().isoformat(timespec='seconds'))
        try:
            if action=='update':
                try:
                    output=c.process()
                    calls=output.pop('calls')
                    stats.update(output)
                    stats['model_calls']=len(calls)
                    if calls:
                        stats['tokens_s']=round(sum(x['tokens_s'] for x in calls)/len(calls),2)
                except Exception as exc:
                    stats['model_error']=type(exc).__name__
            stats.update(c.counts())
            stats.update(Vault(c).run())
            stats['status']='partial' if (stats.get('model_error') or stats.get('failed')
                   or stats.get('broken') or stats.get('pending_after')) else 'ok'
        except Exception as e:
            stats.update(status='failed',error=type(e).__name__)
        stats['seconds']=round(time.monotonic()-start,2)
        atomic_json(log,stats)
        atomic_json(root/'System/logs'/('knowledge-'+action+'.json'),stats)
        return stats
if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else 'status'
    try:result=run(action)
    except Exception as exc:
        result={'status':'failed','error':type(exc).__name__}
        if action in ('update','audit'):atomic_json(ROOT/'System/logs/knowledge.json',result)
    if sys.stdout:print(json.dumps(result,ensure_ascii=False))
    sys.exit(1 if result.get('status') in ('partial','failed') or result.get('broken') else 0)
