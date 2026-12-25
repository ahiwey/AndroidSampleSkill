"""Local archive. SQLite commits records and a pending mirror queue together."""
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import time

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT/'PrivateData'
WINDOW = 30 * 86400
LABELS = {'codex':'Codex', 'claude-code':'Claude Code', 'deepseek-harness':'DeepSeek Harness',
          'workbuddy':'WorkBuddy', 'chatgpt':'ChatGPT', 'gemini':'Gemini','deepseek-web':'DeepSeek 网页'}
WEB = ('chatgpt','gemini','deepseek-web')
EVIDENCE = {'codex': {'local:codex-composer','local:codex-edit_user_message'},
            'workbuddy': {'local:workbuddy-request'},
            'claude-code': {'local:claude-interactive-cli','local:claude-confirmed-interactive-cli'},
            'deepseek-harness': {'local:harness-interactive-rpc'},
            **{s:{'manual:selection','manual:export'} for s in WEB}}
SECRETS = re.compile(
    r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----'
    r'|(?i:\b(?:authorization|cookie|set-cookie)\s*:\s*)[^\r\n]+'
    r'|(?i:\bbearer\s+)[\w.+~/-]{10,}=*'
    r'|(?i:\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|passwd|secret|client_secret|token)|密码|口令)["\x27]?\s*[:=：]\s*["\x27]?[^\s,"\x27;]{4,}'
    r'|\b(?:sk-[\w-]{16,}|gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,}|AKIA[A-Z0-9]{16}|AIza[\w-]{30,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,})')
HEX = re.compile('[0-9a-f]{64}')

def key(*parts):
    return sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def normalize(source, r, now):
    if (source not in LABELS or r.get('evidence') not in EVIDENCE[source] or
            r.get('role') not in ('user','assistant') or not r.get('session') or not r.get('mid')):
        return
    ts = float(r['ts'])
    if not now-WINDOW <= ts <= now:
        return
    text = r.get('text')
    if not isinstance(text,str) or not text.strip():
        return
    text, masked = SECRETS.subn('[已隐藏凭据]',text.strip().replace('\0',''))
    sid = key(source,r['session'])
    role = r['role']
    return dict(schema_version=1,source=source,device_id='personal-pc',account_alias=None,
                session_id=sid, turn_id=key(sid,r['turn']) if r.get('turn') else None,
                message_id=key(sid,role,r['mid']),role=role,
                timestamp=datetime.fromtimestamp(ts).astimezone().isoformat(timespec='microseconds'),
                ownership='user_confirmed' if source in WEB else 'local_verified',
                evidence=r['evidence'],content=text,masked=masked,attachments=[],
                allow_profile=role=='user', allow_remote_backup=False)

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(
 id INTEGER PRIMARY KEY, message_id TEXT UNIQUE NOT NULL,source TEXT NOT NULL, session_id TEXT NOT NULL,
 ts REAL NOT NULL,role TEXT NOT NULL,content TEXT NOT NULL,meta TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS session_time ON messages(session_id,ts);
CREATE INDEX IF NOT EXISTS recent ON messages(ts);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(content,content='messages',content_rowid='id',tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS add_fts AFTER INSERT ON messages BEGIN
 INSERT INTO search(rowid,content) VALUES (new.id,new.content);
END;
CREATE TABLE IF NOT EXISTS pending(session_id TEXT PRIMARY KEY,source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cursors(file TEXT PRIMARY KEY,stamp TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_runs(ts REAL, summary TEXT);
"""
class Store:
    def __init__(self, data=DATA):
        self.data = Path(data)
        self.files = self.data/'conversations'
        for src in LABELS:
            (self.files/src).mkdir(parents=True,exist_ok=True)
        index = self.data/'indexes'
        index.mkdir(parents=True,exist_ok=True)
        self.db = sqlite3.connect(index/'memory.sqlite', timeout=25)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA temp_store=MEMORY')
        self.db.executescript(SCHEMA)

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.db.close()

    @contextmanager
    def transaction(self):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            yield

    def add(self,m,mirror=True):
        if m is None:
            return 0
        meta = m.copy()
        content = meta.pop('content')
        sid,source = m['session_id'],m['source']
        if (not HEX.fullmatch(sid) or not HEX.fullmatch(m['message_id']) or source not in LABELS
                or m['evidence'] not in EVIDENCE[source] or m['allow_remote_backup'] is not False
                or m['role'] not in ('user','assistant') or m['schema_version']!=1):
            raise ValueError('schema')
        ts = datetime.fromisoformat(m['timestamp']).timestamp()
        inserted = self.db.execute("""INSERT INTO messages(message_id,source,session_id,ts,role,content,meta)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(message_id) DO NOTHING""",
            (m['message_id'],source,sid,ts,m['role'],content,json.dumps(meta,ensure_ascii=False))).rowcount
        if inserted and mirror:
            self.db.execute('INSERT OR IGNORE INTO pending VALUES(?,?)',(sid,source))
        return inserted

    def session(self,sid):
        for row in self.db.execute('SELECT meta,content FROM messages WHERE session_id=? ORDER BY ts,id',(sid,)):
            yield {**json.loads(row['meta']),'content':row['content']}

    def flush(self):
        with self.transaction():
            for sid,src in self.db.execute('SELECT session_id,source FROM pending').fetchall():
                if src not in LABELS or not HEX.fullmatch(sid):
                    raise ValueError('mirror')
                file = self.files/src/(sid+'.jsonl')
                tmp = file.with_suffix('.tmp')
                with tmp.open('w',encoding='utf-8',newline='\n') as w:
                    for m in self.session(sid):
                        w.write(json.dumps(m,ensure_ascii=False,separators=(',',':'))+'\n')
                    w.flush()
                    os.fsync(w.fileno())
                os.replace(tmp,file)
                self.db.execute('DELETE FROM pending WHERE session_id=?',(sid,))

    def restore(self):
        # A missing index after migration must not cause old mirrors to be overwritten.
        if self.db.execute('SELECT 1 FROM messages LIMIT 1').fetchone():
            return 0
        n = 0
        with self.transaction():
            for file in self.files.glob('*/*.jsonl'):
                with file.open(encoding='utf-8') as f:
                    for line in f:
                        m = json.loads(line)
                        if file.parent.name!=m['source'] or file.stem!=m['session_id']:
                            raise ValueError('archive mismatch')
                        n += self.add(m,mirror=False)
        return n

    def stats(self):
        counts = {s:dict(sessions=0,messages=0,users=0,masked=0) for s in LABELS}
        for s,n,c,u,m in self.db.execute("""SELECT source,count(DISTINCT session_id),count(*),
             sum(role='user'),sum(json_extract(meta,'$.masked')) FROM messages GROUP BY source"""):
            counts[s]=dict(sessions=n,messages=c,users=u,masked=m)
        return counts

    def find(self,query='',source=None,limit=300):
        q = query.strip()
        args = []
        where = ['1']
        if source:
            where.append('source=?')
            args.append(source)
        if len(q)>=3:
            where.append('id IN (SELECT rowid FROM search WHERE search MATCH ?)')
            args.append('"'+q.replace('"','""')+'"')
        elif q:
            where.append('instr(lower(content),lower(?))>0')
            args.append(q)
        sql = """SELECT message_id,session_id,source,ts,role,substr(content,1,108) AS snippet FROM messages WHERE """
        return self.db.execute(sql+' AND '.join(where)+' ORDER BY ts DESC,id DESC LIMIT ?',(*args,limit)).fetchall()

    def verify(self):
        from itertools import zip_longest
        with self.transaction():
            if self.db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise ValueError('database')
            self.db.execute("INSERT INTO search(search,rank) VALUES('integrity-check',1)")
            if self.db.execute('SELECT count(*) FROM pending').fetchone()[0]:
                raise ValueError('unwritten')
            n=0
            for file in self.files.glob('*/*.jsonl'):
                with file.open(encoding='utf-8') as f:
                    for m,line in zip_longest(self.session(file.stem),f):
                        if not m or not line or m!=json.loads(line) or file.parent.name!=m['source']:
                            raise ValueError('mirror')
                        if (m['evidence'] not in EVIDENCE[m['source']] or m['allow_remote_backup']
                           or m['allow_profile'] != (m['role']=='user')):
                            raise ValueError('ownership')
                        n+=1
            if n!=self.db.execute('SELECT count(*) FROM messages').fetchone()[0]:
                raise ValueError('count')
        return dict(messages=n,sqlite=True,fts=True,jsonl=True)
