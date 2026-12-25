"""One local task, separate Restic and sanitised Git paths, no account-based scheduler."""
import datetime as dt
import os,json,re,tempfile,sys,time
from pathlib import Path
from backup_restic import (ROOT,STATE,SYS,TAG,RUNTIME,KIT,REPO,OFFLINE,REST,validate,find,save,save_runtime,
                           read,rest,atomic_json,digest,safe,Refused)
from backup_stage import freeze,seal
from restore_personal import restore
from backup_git import publish
from reading import lock

LOG=SYS/'logs/backup.json'
HISTORY=STATE/'runs.jsonl'
POLICY=STATE/'checks.json'
def checkpoint(report):
    atomic_json(LOG,report)
def scratch():
    safe(STATE,True)
    return tempfile.TemporaryDirectory(prefix='stage-',dir=STATE)
def receipt(state):
    return {k:v for k,v in state.items() if k not in ('manifest_sha256','tree_hash')}

def standalone(tmp,snapshot):
    import subprocess
    tool=safe(KIT/'restore_personal.py')
    if digest(tool)!=digest(SYS/'restore_personal.py'):raise Refused('kit_version')
    exe=Path(sys.executable).with_name('python.exe')
    result=subprocess.run([str(exe),'-B','-E','-s','-X','utf8',str(tool),'--repo',str(REPO),
        '--target',str(tmp),'--snapshot',snapshot],cwd=KIT,timeout=7200,stdin=subprocess.DEVNULL,
        capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        reason=re.search(rb'(?:ValueError|RuntimeError): ([a-z0-9_]+)\s*$',result.stderr)
        raise Refused('restore_'+(reason[1].decode() if reason else 'kit'))
    return json.loads(result.stdout)

def encrypt(tmp,report,trial):
    validate()
    now=dt.date.today()
    week=now.strftime('%G-W%V')
    month=now.strftime('%Y-%m')
    quarter=str(now.year)+'-'+str((now.month-1)//3+1)
    state=read(POLICY) if POLICY.exists() else {}
    full=trial or state.get('quarter')!=quarter
    report['step']='runtime'
    runtime=save_runtime()
    report['runtime']=runtime
    report['step']='capture'
    source=tmp/'PersonalAI'
    counts=freeze(ROOT,source)
    report['counts']=counts
    report['step']='encrypt'
    report['manifest_files']=seal(source,counts,runtime['snapshot'])
    report['vault']=save(TAG,tmp,['PersonalAI'])
    sid=report['vault']['snapshot']
    report['step']='check'
    checkpoint(report)
    if trial or state.get('month')!=month:
        rest('check','--read-data')
        state.update(month=month,week=week)
        report['integrity']='read-data'
    elif state.get('week')!=week:
        rest('check')
        state.update(week=week)
        report['integrity']='check'
    else:report['integrity']='snapshot'
    report['step']='restore'
    checkpoint(report)
    target=tmp/'Recovered'
    if trial:result=standalone(target,sid)
    else:result=restore(target,sid,rest,full)
    if result['manifest_sha256']!=digest(source/'BackupManifest.json'):raise Refused('manifest_changed')
    if full:state.update(quarter=quarter)
    atomic_json(POLICY,state)
    report['recovery']=receipt(result)
    report['step']='verified'
    checkpoint(report)
    return target

def run(mode):
    start=time.monotonic()
    if mode not in ('trial','scheduled','verify-git','status'):return 2
    if mode=='status':
        if sys.stdout:print(json.dumps(read(LOG),ensure_ascii=False))
        return 0
    when=dt.datetime.now().astimezone().isoformat(timespec='seconds')
    report=dict(start=when,mode=mode,status='running',step='lock')
    with lock(STATE) as acquired:
        if not acquired:return 1
        try:
            with scratch() as path:
                tmp=Path(path)
                if tmp.resolve().parent!=STATE.resolve() or not tmp.name.startswith('stage-'):raise Refused('scratch')
                if mode=='verify-git':
                    validate()
                    target=tmp/'Recovered'
                    sid=find(TAG)[-1]['id']
                    report['recovery']=receipt(restore(target,sid,rest,False))
                else:
                    target=encrypt(tmp,report,mode=='trial')
                report['step']='publish'
                checkpoint(report)
                report['git']=publish(target,tmp)
                if mode=='trial':
                    testdir=tmp/'Repeat'
                    testdir.mkdir()
                    another=publish(target,testdir)
                    if another['status']!='unchanged' or another['commit']!=report['git']['commit']:
                        raise Refused('not_idempotent')
                    report['repeat']='unchanged'
                report['step']='retention'
                if mode=='scheduled' and (STATE/'enable-managed-retention').exists() and len(find(TAG))>6:
                    rest('forget','--host','PersonalAI','--tag',TAG,'--group-by','host,tags',
                         '--keep-last','6','--keep-weekly','8','--keep-monthly','12','--prune')
                report['status']='ok'
                if (report['recovery']['broken'] or report['git'].get('held_articles') or
                   any(report.get('counts',{}).get('attachments',{}).get(x) for x in ('missing','rejected'))):
                    report['status']='review'
                report['step']='complete'
        except Exception as e:
            label=str(e)
            report.update(status='held',error=type(e).__name__,reason=label if isinstance(e,Refused) and re.fullmatch('[a-z0-9_]+',label) else 'see_step')
            import traceback
            report['where']=[Path(f.filename).name+'@'+str(f.lineno) for f in traceback.extract_tb(e.__traceback__)[-4:]]
        report['seconds']=round(time.monotonic()-start,2)
        checkpoint(report)
        with HISTORY.open('a',encoding='utf-8',newline='\n') as f:f.write(json.dumps(report,ensure_ascii=False)+'\n')
        if sys.stdout:print(json.dumps(report,ensure_ascii=False))
        return int(report['status']=='held')
if __name__=='__main__':sys.exit(run(sys.argv[1] if len(sys.argv)>1 else 'status'))
