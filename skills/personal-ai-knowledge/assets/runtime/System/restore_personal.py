"""Standalone clean-directory restore for PersonalAI. Use only your own trusted Restic archive."""
import argparse,hashlib,json,os,stat,sys,subprocess,re,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
REST_HASH='2683eb2b061f11568b9132ac0242f183ba4b3a0ed7630f1186a57e889c82a0e2'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def valid_path(p):
    for a in [p,*p.parents]:
        if a.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('linked_restore_path')
def verify_folder(target,do_model=False):
    manifest=json.loads((target/'BackupManifest.json').read_bytes())
    if manifest['version']!=1:raise ValueError('backup_format')
    actual={}
    for f in target.rglob('*'):
        valid_path(f)
        if f.is_file() and f.name!='BackupManifest.json':
            actual[f.relative_to(target).as_posix()]=sha(f)
    if manifest['sha256']!=actual:raise ValueError('restore_digest_mismatch')
    return manifest
PROBE=r"""
from pathlib import Path
import re,sys,json,hashlib
from store import Store
from wiki_vault import validate
from local_llm import LocalModel
root=Path.cwd().parent
m=json.loads((root/'BackupManifest.json').read_bytes())
counts=m['counts']
data=root/'PrivateData'
def need(ok):
    if not ok:raise ValueError('restore consistency')
with Store(data) as s:
    restored=s.restore()
    result=s.verify()
    need(result['messages']==restored==counts['messages'])
    need(s.db.execute('SELECT count(DISTINCT session_id) FROM messages').fetchone()[0]==counts['sessions'])
    links=data/'attachments/linked'
    mapped=json.loads((links/'manifest.json').read_bytes())
    need(len(list((links/'objects').glob('*')))==counts['attachments']['files'])
    for item in mapped['links']:
        code=item['sha256']
        need(re.fullmatch('[a-f0-9]{64}',code) is not None)
        need(hashlib.sha256((links/'objects'/code).read_bytes()).hexdigest()==code)
        need(s.db.execute('SELECT 1 FROM messages WHERE message_id=? AND role=?',(item['message_id'],'user')).fetchone())
    result.update(sessions=counts['sessions'],attachments=counts['attachments']['files'])
vault=root/'KnowledgeVault'
notes=json.loads((data/'profile/generated_notes.json').read_bytes())
state=validate(vault,notes)
result.update(notes=len(list(vault.rglob('*.md'))),articles=len(list((vault/'04-Daily-Blindspot/daily').glob('*.md'))),broken=state['broken'])
need(result['notes']==counts['notes'] and result['articles']==counts['articles'])
for line in (data/'blindspot/memory/history.jsonl').read_text(encoding='utf-8-sig').splitlines():
    if not line.strip():continue
    row=json.loads(line)
    if row['type'] in ('图','视频'):
        for label,expected in [('file','digest')]+([('subtitle','subtitle_digest')] if row['type']=='视频' else []):
            f=(root/row[label]).resolve()
            need(f.parent==vault/'04-Daily-Blindspot/daily' and f.is_file())
            with f.open('rb') as source:need(hashlib.file_digest(source,'sha256').hexdigest()==row[expected])
    if row['type']=='文章':
        path=(root/row['file']).resolve()
        need(path.is_relative_to(vault) and path.is_file())
        ready=json.loads((data/'blindspot/work'/row['date']/'ready.json').read_bytes())
        need(ready['record']==row and hashlib.sha256(ready['content'].encode()).hexdigest()==row['digest'])
if sys.argv[1]=='full':
    name=json.loads((data/'profile/wiki_settings.json').read_bytes())['model']
    with LocalModel(name) as llm:
        answer=llm._request('/api/generate',dict(model=name,prompt='Return the word OK.',think=False,stream=False,options=dict(num_predict=16,temperature=0,num_thread=6,num_gpu=0)),timeout=300)
        need(answer['done'] and answer.get('response','').strip())
        result.update(model=name,model_call=True)
print(json.dumps(result))
"""
def restore(target,snapshot,runner,full):
    target=target.absolute()
    if target.exists() or target.is_symlink() or '..' in target.parts:raise ValueError('choose_new_destination')
    valid_path(target.parent)
    if not re.fullmatch('[0-9a-f]{64}',snapshot):raise ValueError('snapshot_id')
    target.mkdir()
    runner('restore',snapshot+':/PersonalAI','--verify','--overwrite','never','--target',str(target))
    manifest=verify_folder(target)
    if full:
        sid=manifest['runtime']
        if not re.fullmatch('[0-9a-f]{64}',sid):raise ValueError('runtime_id')
        runner('restore',sid,'--verify','--overwrite','never','--target',str(target/'System'))
    result=subprocess.run([str(Path(sys.executable).with_name('python.exe')),'-B','-E','-s','-X','utf8','-c',PROBE,
                           'full' if full else 'data'],cwd=target/'System',timeout=650,capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        trace=re.findall(rb'File "<string>", line (\d+)',result.stderr)
        raise ValueError('probe_'+(trace[-1].decode() if trace else 'init'))
    report=json.loads(result.stdout)
    report.update(verified_files=len(manifest['sha256']),manifest_sha256=sha(target/'BackupManifest.json'))
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--key',type=Path,default=HERE/'Restic-Recovery.txt')
    p.add_argument('--restic',type=Path,default=HERE/'restic.exe')
    p.add_argument('--snapshot')
    p.add_argument('--data-only',action='store_true')
    args=p.parse_args()
    exe=args.restic.resolve(strict=True)
    if sha(exe)!=REST_HASH:raise ValueError('restic_hash')
    repo=args.repo.resolve(strict=True)
    key=args.key.resolve(strict=True)
    if repo.is_relative_to(args.target.resolve()) or args.target.resolve().is_relative_to(repo):raise ValueError('restore_destination')
    def runner(*opts):
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('RESTIC_','RCLONE_'))}
        res=subprocess.run([str(exe),'--no-cache','--repo',str(repo),'--password-file',str(key),*opts],env=env,
           capture_output=True,timeout=7200,stdin=subprocess.DEVNULL)
        if res.returncode:raise RuntimeError('restic_'+opts[0]+'_'+str(res.returncode))
        return res.stdout
    rows=json.loads(runner('snapshots','--json','--host','PersonalAI','--tag','personalai-data'))
    if not rows:raise ValueError('no_data_snapshots')
    sid=args.snapshot or max(rows,key=lambda e:e['time'])['id']
    if sid not in {row['id'] for row in rows}:raise ValueError('not_a_data_snapshot')
    result=restore(args.target,sid,runner,not args.data_only)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
