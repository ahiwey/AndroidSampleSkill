"""Push only an independently built, allow-listed and scanned tree. No working repo is consulted."""
import datetime as dt
import re,json,subprocess,io,zipfile,hashlib,os,tempfile,unicodedata,time
from pathlib import Path
from backup_github import GIT,URL,USER,BRANCH,API,environment,request,private,identify,Refused
from backup_restic import SYS,GL,STATE,safe,checked,digest,read,atomic_json
from share_view import export
from store import SECRETS

TARGET=SYS/'backup-target.json'
RECEIPT=STATE/'published.json'
HEAD='refs/heads/main'
PIN=read(STATE/'github-pin.json') if (STATE/'github-pin.json').is_file() else {}
PATH=re.compile(r'(README|chats/\d{4}-\d\d-\d\d-\d{3,6}|wiki/t\d{2,3}|articles/\d{4}-\d\d-\d\d)\.md',re.ASCII)
FORBIDDEN=re.compile(r'(?i)(?:[a-z]:[\\/]|[/\\](users|home|password|privateData|.codex)[/\\]|@|(?:\d[ -]?){11}|github_pat_|BEGIN [A-Z ]*PRIVATE KEY|workbuddy\.|file:|obsidian:|<script|!\[|\[\[|[\da-f]{32,}|api[_ -]?key|authorization:|阅读反馈|推荐这一篇|个人备注)')
def inspect(view,stats):
    expected={}
    internal=[]
    for p in view.rglob('*'):
        safe(p,p.is_dir())
        rel=p.relative_to(view).as_posix()
        if p.is_dir():
            if rel not in ('chats','wiki','articles'):raise Refused('unexpected_folder')
            continue
        if (not PATH.fullmatch(rel) or p.stat().st_nlink!=1 or p.stat().st_size>8_000_000):
            raise Refused('unexpected_export')
        raw=p.read_bytes()
        text=raw.decode('utf-8')
        norm=unicodedata.normalize('NFKC',text)
        sanitized=re.sub(r'https://[^\s)]+','',norm) if rel.startswith('articles/') else norm
        sanitized=re.sub(r'(?<=\()(\.\./)?chats/\d{4}-\d\d-\d\d-\d{3,6}\.md(?=\))','',sanitized)
        if SECRETS.search(norm) or FORBIDDEN.search(sanitized) or '\x00' in text:raise Refused('scan_risk')
        for link in re.findall(r'\]\(([^)\n]+)\)',text):
            if link.startswith('https://') and rel.startswith('articles/'):continue
            dest=(p.parent/link).resolve()
            if not dest.is_relative_to(view) or not dest.is_file():raise Refused('broken_link')
            internal.append(dest)
        expected[rel]=hashlib.sha256(raw).hexdigest()
    if not (stats['sessions'] and stats['messages'] and stats['topics'] and len(expected)==stats['files']
            and 'README.md' in expected and internal):raise Refused('empty_or_incomplete')
    result=subprocess.run([checked(GL),'dir','--no-banner','--no-color','--redact=100','--ignore-gitleaks-allow',
                           '--exit-code','23',str(view)],env=environment(),cwd=view,capture_output=True,
                          timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise Refused('gitleaks_'+str(result.returncode))
    stats.update(gitleaks='pass',links=len(internal))
    return expected

def git(cwd,*args,env=None,stage='git'):
    config=['-c','credential.helper=manager','-c','credential.username='+USER,'-c','http.followRedirects=false',
            '-c','core.hooksPath=NUL','-c','core.autocrlf=false','-c','commit.gpgSign=false',
            '-c','user.name=PersonalAI','-c','user.email=personalai@localhost.invalid']
    for attempt in range(3):
        result=subprocess.run([str(GIT),*config,*args],cwd=cwd,capture_output=True,stdin=subprocess.DEVNULL,
            timeout=240,creationflags=subprocess.CREATE_NO_WINDOW,env=env or environment())
        if not result.returncode:return result.stdout
        if args[0] not in ('ls-remote','fetch') or attempt==2:raise Refused(stage+'_failed')
        time.sleep(2**attempt)

def guard(full=True):
    if not PIN or read(TARGET)!=PIN or PIN.get('url')!=URL or PIN.get('branch')!='main':raise Refused('target_config')
    uid=identify()
    if uid!=PIN['owner_id']:raise Refused('account_changed')
    meta=private(request(API),uid,PIN['id'])
    if full:
        people=request(API+'/collaborators')
        if (len(people)!=1 or people[0]['id']!=uid or request(API+'/invitations')
                or request(API+'/keys') or request(API+'/hooks')):raise Refused('sharing_changed')
    return meta

def remote(cwd):
    result=git(cwd,'ls-remote','--refs',URL,stage='remote').decode('ascii').strip()
    if not result:return ''
    if not re.fullmatch('[0-9a-f]{40}\t'+HEAD,result):raise Refused('unexpected_refs')
    return result.split()[0]

def previous(actual,state):
    old=state.get('head','')
    new=state.get('pending')
    if actual==old:return old
    if new and actual==new:return actual
    raise Refused('diverged')

def fetch(cwd,oid):
    git(cwd,'fetch','--no-tags','--no-recurse-submodules',URL,HEAD,stage='fetch')
    if git(cwd,'rev-parse','FETCH_HEAD').decode().strip()!=oid:raise Refused('concurrent_update')

def verify_tree(cwd,commit,expected):
    if not re.fullmatch('[0-9a-f]{40}',commit):raise Refused('unexpected_head')
    blob=git(cwd,'archive','--format=zip',commit,stage='restore_git')
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        files={f.filename:hashlib.sha256(z.read(f)).hexdigest() for f in z.infolist() if not f.is_dir()}
    if files!=expected:raise Refused('git_hash_mismatch')

def check_remote(tmp,commit,expected):
    tmp.mkdir()
    git(tmp,'init','-q','--initial-branch=main')
    fetch(tmp,commit)
    git(tmp,'fsck','--strict','--no-reflogs',stage='git_check')
    verify_tree(tmp,commit,expected)

def publish(root,tmp,local=False):
    view=tmp/'View'
    view.mkdir()
    stats=export(root,view)
    expected=inspect(view,stats)
    stats['tree_hash']=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
    if local:return stats
    guard()
    # Fetch in a fresh local repository. A remote checkout can never inject files into the export.
    work=tmp/'Git'
    work.mkdir()
    git(work,'init','-q','--initial-branch=main')
    last=read(RECEIPT) if RECEIPT.is_file() else {}
    old=previous(remote(work),last)
    if old:
        fetch(work,old)
        prior=git(work,'ls-tree','-r','--name-only',old).decode('ascii').splitlines()
        if any(name not in expected for name in prior):
            raise Refused('removal_requires_review')
    env=environment()
    env['GIT_WORK_TREE']=str(view)
    env['GIT_DIR']=str(work/'.git')
    git(view,'add','--all','--','.',env=env,stage='add_view')
    tree=git(view,'write-tree',env=env).decode().strip()
    changed=not old or git(work,'rev-parse',old+'^{tree}').decode().strip()!=tree
    if changed:
        parents=['-p',old] if old else []
        commit=git(work,'commit-tree',tree,*parents,'-m','更新脱敏知识与阅读记录 '+dt.date.today().isoformat(),
                   stage='commit').decode().strip()
        verify_tree(work,commit,expected)
        guard(full=False)
        if remote(work)!=old:raise Refused('concurrent_update')
        atomic_json(RECEIPT,dict(head=old,pending=commit))
        git(work,'push','--porcelain',URL,commit+':'+HEAD,stage='push')
    else:commit=old
    if remote(work)!=commit:raise Refused('unexpected_remote_head')
    guard(full=False)
    check_remote(tmp/'GitReadback',commit,expected)
    atomic_json(RECEIPT,dict(head=commit,tree=tree,digest=stats['tree_hash']))
    stats.update(status='pushed' if changed else 'unchanged',commit=commit,restore='hashes_match')
    return stats
