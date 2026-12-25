"""Fixed-endpoint GitHub checks for this user's dedicated PersonalAI repository."""
import json,os,subprocess,time
from pathlib import Path

import re,shutil
GIT=Path(shutil.which('git.exe') or 'git-not-found.exe')
HOST='github.com'
def settings():
    p=Path(__file__).resolve().with_name('backup-target.json')
    if not p.is_file():return 'not-configured','not-configured'
    config=json.loads(p.read_bytes())
    m=re.fullmatch(r'https://github[.]com/([a-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})[.]git',config.get('url',''))
    if not m or m[2] in ('.','..'):raise ValueError('backup target invalid')
    return m.groups()
USER,NAME=settings()
FULL=USER+'/'+NAME
URL='https://github.com/'+FULL+'.git'
API='/repos/'+FULL
BRANCH='main'
class Refused(RuntimeError):pass

def environment():
    keep={'SYSTEMROOT','WINDIR','TEMP','TMP','APPDATA','LOCALAPPDATA','PROGRAMDATA','COMSPEC',
          'USERPROFILE','HOMEDRIVE','HOMEPATH','USERNAME','USERDOMAIN','PROGRAMFILES','PROGRAMFILES(X86)','PATHEXT'}
    env={k:v for k,v in os.environ.items() if k.upper() in keep}
    env.update(PATH=str(GIT.parent)+r';C:\Windows\System32;C:\Windows',GCM_INTERACTIVE='Never',GIT_TERMINAL_PROMPT='0',
               GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='NUL',GIT_ALLOW_PROTOCOL='https',GIT_ATTR_NOSYSTEM='1',
               GIT_NO_REPLACE_OBJECTS='1',GIT_OPTIONAL_LOCKS='0',GIT_LFS_SKIP_SMUDGE='1')
    return env

def github_login():
    # Invoke the installed GitHub credential helper only for the configured personal account.
    request=('protocol=https\nhost=github.com\nusername='+USER+'\n\n').encode()
    p=subprocess.run([str(GIT),'credential-manager','get'],input=request,capture_output=True,
        cwd=GIT.parent,env=environment(),timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    record=dict(line.split('=',1) for line in p.stdout.decode('utf-8').splitlines() if '=' in line)
    if p.returncode or record.get('username','').lower()!=USER or not record.get('password'):
        raise Refused('github_login')
    return record['password']

def request(path,missing=False):
    if path not in ('/user',API,API+'/collaborators',API+'/invitations',API+'/keys',API+'/hooks'):
        raise Refused('endpoint')
    # Only the platform HTTPS client receives the authorization header, via a private pipe.
    # No redirect, proxy, curl config, secrets on the command line, or non-GET methods.
    auth=github_login()
    if '\r' in auth or '\n' in auth:raise Refused('github_login')
    cmd=[r'C:\Windows\System32\curl.exe','-q','--silent','--show-error','--proto','=https',
         '--http1.1','--noproxy','*','--max-time','30','--connect-timeout','10','--max-filesize','1048576',
         '--user-agent','PersonalAI-Local-Backup','--header','Accept: application/vnd.github+json',
         '--header','@-','--write-out','\n%{http_code}','--url','https://api.github.com'+path]
    for attempt in range(4):
        result=subprocess.run(cmd,input=('Authorization: Bearer '+auth+'\n').encode('ascii'),
            cwd=GIT.parent,env=environment(),timeout=40,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        if not result.returncode:
            data,_,code=result.stdout.rpartition(b'\n')
            if code==b'200':return json.loads(data)
            if missing and code==b'404':return None
            if code not in (b'500',b'502',b'503',b'504'):raise Refused('github_http_'+code.decode('ascii'))
        elif result.returncode in (51,60,77):raise Refused('github_tls_certificate')
        if attempt==3:raise Refused('github_transport_'+str(result.returncode))
        time.sleep(2**attempt)

def identify():
    me=request('/user')
    if me.get('login','').lower()!=USER or me.get('type')!='User':raise Refused('identity')
    return me['id']

def private(meta,uid,repo_id=None):
    if not (meta and meta.get('full_name')==FULL and meta.get('owner',{}).get('id')==uid
            and meta['owner'].get('type')=='User' and meta.get('visibility')=='private'
            and meta.get('private') is True and meta.get('fork') is False
            and meta.get('archived') is False and meta.get('disabled') is False
            and meta.get('permissions',{}).get('admin') is True and meta.get('clone_url')==URL
            and meta.get('default_branch')==BRANCH and (repo_id is None or meta.get('id')==repo_id)):
        raise Refused('target_not_private_or_changed')
    return meta

def status():
    uid=identify()
    repo=request(API,missing=True)
    if repo is None:return {'account_verified':True,'exists':False}
    return {'account_verified':True,'exists':True,'private':repo['private'],'full_name':repo['full_name'],
            'owner_match':repo['owner']['id']==uid,'admin':repo.get('permissions',{}).get('admin',False),
            'size':repo.get('size'),'branch':repo.get('default_branch')}

if __name__=='__main__':
    try:print(json.dumps(status()))
    except Refused as e:print(str(e));raise SystemExit(1)
