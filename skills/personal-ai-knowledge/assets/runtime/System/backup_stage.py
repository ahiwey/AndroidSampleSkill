"""Create a consistent allowlisted Restic input in the user's private scratch directory."""
import json,hashlib,re,sqlite3,shutil
from pathlib import Path
from contextlib import closing
from backup_restic import safe,digest,read,ROOT,SYS,STATE,Refused,atomic_json
from wiki import exclusive
from reading import lock,work
import backup_attachments
from store import LABELS
SCRIPTS={
'app.py','connect_chrome.py','desktop.py','desktop_extra.py','host.json','init_obsidian.py','local_llm.py',
'memory.py','native.cmd','native.py','reading.py','reading_article.py','reading_curated.json','reading_evidence.py',
'reading_feedback.py','reading_first.json','reading_rank.py','reading_sources.py','reading_writer.py','store.py',
'vault-style.css','web_exports.py','wiki.py','wiki_core.py','wiki_profile.py','wiki_topics.py','wiki_vault.py',
'worker_limits.py','share_view.py','backup_github.py','backup_restic.py','backup_git.py','backup_stage.py',
'backup_attachments.py','restore_personal.py','restore.ps1','personal_backup.py','backup-target.json'}
TOP={'使用说明.md','第二阶段使用说明.md','第三阶段使用说明.md','第四阶段使用说明.md',
     '打开个人记忆.cmd','打开知识库.cmd','更新知识库.cmd','连接Chrome.cmd','.gitignore'}
PROFILE={'wiki_settings.json','attention.json','generated_notes.json','topic_summaries.json'}

def copy_verified(src,dst):
    p=safe(src)
    before=p.stat()
    if before.st_nlink!=1 or dst.exists():raise Refused('unsafe_input')
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(p,dst)
    after=safe(p).stat()
    if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size) or digest(p)!=digest(dst):
        raise Refused('changed_while_copying')
    shutil.copystat(p,dst)
def approved(p):
    rel=p.as_posix()
    if p.parts[0]=='KnowledgeVault':
        if '.obsidian' in p.parts:
            return rel in {'KnowledgeVault/.obsidian/'+f for f in ('app.json','core-plugins.json','appearance.json','snippets/personalai.css')}
        if any(part.startswith('.') for part in p.parts):return False
        if p.parts[1:3]==('04-Daily-Blindspot','daily') and len(p.parts)==4:
            if re.fullmatch(r'\d{4}-\d\d-\d\d-视频-.+[.](?:srt|mp4)',p.name):return True
        return p.suffix.lower() in {'.md','.canvas','.base','.png','.jpg','.jpeg','.webp','.gif','.pdf'}
    if rel.startswith('PrivateData/conversations/'):
        return len(p.parts)==4 and p.parts[2] in LABELS and bool(re.fullmatch(r'[0-9a-f]{64}\.jsonl',p.name))
    if rel.startswith('PrivateData/profile/'):return len(p.parts)==3 and p.name in PROFILE
    if rel.startswith('PrivateData/blindspot/memory/'):
        return len(p.parts)==4 and p.name in ('history.jsonl','profile.json','profile.md','assistant.json')
    if rel.startswith('PrivateData/blindspot/work/'):
        return bool(re.fullmatch(r'PrivateData/blindspot/work/\d{4}-\d\d-\d\d/(?:ready\.json|[a-z0-9-]+/sources\.json)',rel))
    if rel.startswith('System/chrome/') or rel.startswith('System/daily-blindspot/'):
        return p.suffix in {'.py','.css','.js','.html','.json','.jsonl','.md','.yaml'} and '__pycache__' not in p.parts
    return False

def freeze(root,dest):
    if dest.exists():raise Refused('nonempty_input')
    dest.mkdir()
    data=root/'PrivateData'
    with lock(work(root)) as reading, exclusive(root) as wiki:
        if not reading or not wiki:raise Refused('knowledge_busy')
        with closing(sqlite3.connect(safe(data/'indexes/memory.sqlite').as_uri()+'?mode=rw',uri=True,timeout=25)) as db:
            # Hold the mirror still until all JSONL and attachment links are captured.
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM pending').fetchone()[0]:raise Refused('mirror_pending')
            n,ns=db.execute('SELECT count(*),count(DISTINCT session_id) FROM messages').fetchone()
            if n<=0:raise Refused('no_messages')
            for directory in ['PrivateData/conversations','PrivateData/profile','PrivateData/blindspot/memory',
                              'PrivateData/blindspot/work','KnowledgeVault','System/chrome','System/daily-blindspot']:
                top=safe(root/directory,True)
                for path in top.rglob('*'):
                    if path.is_symlink() or path.is_junction():raise Refused('unexpected_link')
                    rel=path.relative_to(root)
                    if path.is_file() and approved(rel):copy_verified(path,dest/rel)
            linked=dest/'PrivateData/attachments/linked'
            att=backup_attachments.collect(root,linked)
            # A restored machine may no longer contain the original application caches.
            prior=data/'attachments/linked/manifest.json'
            if prior.is_file():
                old=read(prior)
                current=read(linked/'manifest.json')
                found={(x['message_id'],x['position']) for x in current['links']}
                for row in old['links']:
                    if (row['message_id'],row['position']) in found:continue
                    if not db.execute("SELECT 1 FROM messages WHERE message_id=? AND role='user'",(row['message_id'],)).fetchone():continue
                    sha=row['sha256']
                    if not re.fullmatch('[0-9a-f]{64}',sha):raise Refused('object_id')
                    obj=linked/'objects'/sha
                    if not obj.exists():
                        copy_verified(prior.parent/'objects'/sha,obj)
                        att['files']+=1
                        att['bytes']+=obj.stat().st_size
                    if digest(obj)!=sha:raise Refused('object_hash')
                    current['links'].append(row)
                    att['linked']+=1
                current['counts']=att
                atomic_json(linked/'manifest.json',current)
            # Compare every message with its original SQLite row before encrypting the mirrors.
            count=0
            for f in (dest/'PrivateData/conversations').glob('*/*.jsonl'):
                with f.open(encoding='utf-8') as stream:
                    for line in stream:
                        item=json.loads(line)
                        source=db.execute('SELECT meta,content FROM messages WHERE message_id=?',(item['message_id'],)).fetchone()
                        if not source or item!={**json.loads(source[0]),'content':source[1]}:raise Refused('mirror_diff')
                        count+=1
            if count!=n:raise Refused('mirror_count')
            db.rollback()
    for name in TOP:
        if (root/name).is_file():copy_verified(root/name,dest/name)
    for name in SCRIPTS:
        if (root/'System'/name).is_file():copy_verified(root/'System'/name,dest/'System'/name)
    for name in ('restic.exe','gitleaks.exe'):
        rel=Path('System/backup-tools')/name
        copy_verified(root/rel,dest/rel)
    counts=dict(messages=n,sessions=ns,attachments=att,notes=len(list((dest/'KnowledgeVault').rglob('*.md'))),
                articles=len(list((dest/'KnowledgeVault/04-Daily-Blindspot/daily').glob('*.md'))))
    if not (dest/'KnowledgeVault/Home.md').is_file() or not counts['notes']:raise Refused('vault_input')
    return counts

def seal(dest,counts,runtime_id):
    manifest={p.relative_to(dest).as_posix():digest(safe(p)) for p in dest.rglob('*') if p.is_file()}
    atomic_json(dest/'BackupManifest.json',dict(version=1,sha256=manifest,counts=counts,runtime=runtime_id))
    return len(manifest)
