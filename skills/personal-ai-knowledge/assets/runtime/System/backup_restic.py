"""PersonalAI local Restic backend. Never log arguments, data, or keys."""
from pathlib import Path
import ctypes as ct
from ctypes import wintypes as wt
import os,subprocess,hashlib,json,stat,secrets,sys,re
from local_llm import atomic_json
from backup_github import environment,Refused

SYS=Path(__file__).resolve().parent
ROOT=SYS.parent
REST=SYS/'backup-tools/restic.exe'
GL=SYS/'backup-tools/gitleaks.exe'
STATE=ROOT/'BackupState'
LOCATION=STATE/'restic-location.json'
REPO=Path(json.loads(LOCATION.read_bytes())['location']) if LOCATION.is_file() else None
DP=STATE/'scheduler.dpapi'
KIT=Path.home()/'PersonalAI-Recovery'
OFFLINE=KIT/'Restic-Recovery.txt'
PINS=STATE/'repository.json'
TAG='personalai-data'
RUNTIME='personalai-runtime'
TOOL={REST:'2683eb2b061f11568b9132ac0242f183ba4b3a0ed7630f1186a57e889c82a0e2', GL:'17157e2ee8b76fc8b1d8bee607a250e34b8a8023c8bc81822d4b5ee4d78fcb7c'}

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def safe(p,folder=False):
    p=p.absolute()
    for e in [p,*p.parents]:
        detail=e.lstat()
        if detail.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise Refused('linked_path')
        if not (stat.S_ISDIR if folder or e!=p else stat.S_ISREG)(detail.st_mode):
            raise Refused('unexpected_file_type')
    return p
def checked(p):
    if digest(safe(p))!=TOOL[p]:raise Refused('unexpected_binary')
    return str(p)
def read(p):return json.loads(safe(p).read_bytes())

class Blob(ct.Structure):
    _fields_=[('cbData',wt.DWORD),('pbData',ct.POINTER(ct.c_ubyte))]
def dpapi(raw,seal):
    data=(ct.c_ubyte*len(raw)).from_buffer_copy(raw)
    source=Blob(len(raw),data)
    out=Blob()
    crypt=ct.WinDLL('Crypt32',use_last_error=True)
    fn=crypt.CryptProtectData if seal else crypt.CryptUnprotectData
    if not fn(ct.byref(source),None,None,None,None,1,ct.byref(out)):
        raise Refused('wrong_windows_identity')
    try:return ct.string_at(out.pbData,out.cbData)
    finally:
        ct.memset(out.pbData,0,out.cbData)
        ct.windll.kernel32.LocalFree(ct.cast(out.pbData,ct.c_void_p))
def rest(*args,cwd=SYS,recovery=None,repo=REPO,timeout=5400):
    if repo is None or not repo.is_absolute():raise Refused('restic_target_missing')
    env=environment()
    env.update(GOMAXPROCS='4',RESTIC_COMPRESSION='auto')
    cmd=[checked(REST),'--no-cache','--repo',str(repo)]
    if recovery is not None:
        cmd+=['--password-file',str(safe(recovery))]
    else:
        env['RESTIC_PASSWORD']=dpapi(safe(DP).read_bytes(),False).decode('ascii')
    p=subprocess.run([*cmd,*args],cwd=cwd,env=env,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,
        stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
    if p.returncode:raise Refused('restic_'+args[0]+'_'+str(p.returncode))
    return p.stdout

def config(**kw):return json.loads(rest('cat','config',**kw))['id']
def validate():
    pins=read(PINS)
    safe(REPO,True)
    if pins.get('repository')!=config() or pins['location']!=str(REPO):raise Refused('repository_mismatch')

def setup():
    safe(STATE,True)
    safe(KIT,True)
    if REPO is None or not REPO.is_absolute():raise Refused('restic_target_missing')
    safe(REPO.parent,True)
    if PINS.exists():raise Refused('already_configured')
    if not DP.exists():
        if REPO.exists() or OFFLINE.exists():raise Refused('existing_data')
        with DP.open('xb') as f:f.write(dpapi(secrets.token_urlsafe(42).encode('ascii'),True))
    if not REPO.exists():rest('init','--repository-version','2')
    safe(REPO,True)
    repo_id=config()
    if not OFFLINE.exists():
        with OFFLINE.open('x',encoding='ascii',newline='\n') as f:f.write(secrets.token_urlsafe(42)+'\n')
    try:second=config(recovery=OFFLINE)
    except Refused as exc:
        if str(exc)!='restic_cat_12':raise
        rest('key','add','--user','recovery','--host','offline','--new-password-file',str(safe(OFFLINE)))
        second=config(recovery=OFFLINE)
    if second!=repo_id:raise Refused('recovery_key')
    atomic_json(PINS,dict(location=str(REPO),repository=repo_id))
    print('restic_initialized recovery_verified=True')

def find(tag,**kw):
    rows=json.loads(rest('snapshots','--json','--tag',tag,'--host','PersonalAI',**kw))
    return sorted(rows,key=lambda e:e['time'])
def save(tag,cwd,paths):
    raw=rest('backup','--json','--host','PersonalAI','--tag',tag,'--group-by','host,tags',
             '--skip-if-unchanged',*paths,cwd=cwd)
    info=json.loads(raw.splitlines()[-1])
    if info.get('message_type')!='summary' or not info.get('total_files_processed'):
        raise Refused('snapshot_summary')
    sid=info.get('snapshot_id') or find(tag)[-1]['id']
    if not re.fullmatch('[0-9a-f]{64}',sid):raise Refused('snapshot_missing')
    return dict(snapshot=sid,files=info['total_files_processed'],bytes=info['total_bytes_processed'],
                changed=bool(info.get('snapshot_id')))
def save_runtime():
    for folder in ('models','ollama'):
        for p in safe(SYS/folder,True).rglob('*'):safe(p,p.is_dir())
    return save(RUNTIME,SYS,['models','ollama'])

if __name__=='__main__':
    if sys.argv[1:] == ['init']:setup()
    elif sys.argv[1:]==['runtime']:
        validate()
        item=save_runtime()
        print(json.dumps(item))
        print('relative_paths',json.loads(rest('cat','snapshot',item['snapshot']))['paths'])
    else:raise SystemExit(2)
