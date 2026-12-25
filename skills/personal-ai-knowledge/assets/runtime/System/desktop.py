"""Only visible, locally initiated turns. Never consume a model's input envelope."""
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import uuid
from desktop_extra import _directory, _recent_file

def discover(home, since):
    for source,base in [('codex',home/'.codex'/'sessions'),('codex',home/'.codex'/'archived_sessions'),
                        ('workbuddy',home/'.workbuddy'/'projects')]:
        if not _directory(base.parent) or not _directory(base):
            continue
        for directory,dirs,files in base.walk(follow_symlinks=False):
            dirs[:]=[d for d in dirs if _directory(directory/d)]
            for name in files:
                if not name.endswith('.jsonl') or (source=='codex' and not name.startswith('rollout-')):
                    continue
                if _recent_file(directory/name,since):
                    yield source,directory/name

def local_path(value):
    return isinstance(value, str) and bool(re.match(r'^[A-Za-z]:[\\/]', value))

def time_of(s):
    d = datetime.fromisoformat(s)
    if not d.tzinfo:
        raise ValueError('timestamp')
    return d.timestamp()

def local_file(path, when):
    created = getattr(path.stat(), 'st_birthtime', None)
    return created is not None and abs(created-when) <= 120

def lines(stream, event_only=False):
    for line in stream:
        if not line.endswith(b'\n'):
            raise EOFError('incomplete record')
        if event_only and b'"event_msg"' not in line[:160]:
            continue
        if line.strip():
            yield json.loads(line)

def content(parts, kind):
    return '\n'.join(o['text'] for o in parts if isinstance(o,dict)
                     and o.get('type') == kind and isinstance(o.get('text'),str)).strip()

def codex(path, since):
    with path.open('rb') as f:
        head = json.loads(next(f, b'{}'))
        if head.get('type') != 'session_meta':
            return
        meta = head['payload']
        sid = meta.get('id')
        if (meta.get('source') != 'vscode' or meta.get('originator') != 'Codex Desktop'
                or meta.get('thread_source') != 'user' or not sid or sid not in path.name
                or sid != meta.get('session_id') or meta.get('parent_thread_id')
                or meta.get('forked_from_id') or meta.get('agent_path')
                or any(meta.get(k) for k in ('isSynced','isImported','isAutomated','synced_from','imported_from',
                     'is_synced','is_imported','is_automation','automation_id','agent_id','remote_session_id'))
                or not local_path(meta.get('cwd')) or not local_file(path,time_of(meta['timestamp']))):
            return
        turn = None
        owner = False
        trigger = None
        for obj in lines(f, True):
            if obj.get('type') != 'event_msg':
                continue
            p = obj['payload']
            k = p.get('type')
            if k == 'task_started':
                turn = None
                owner = False
                a = p.get('turn_attribution') or {}
                trigger = a.get('turn_trigger')
                if (trigger in ('composer','edit_user_message') and not a.get('parent_turn_id')
                        and not a.get('initiating_agent_path') and
                        p.get('turn_id') == a.get('turn_id') == a.get('root_turn_id')):
                    turn = p.get('turn_id')
            elif k in ('task_complete','turn_aborted','task_aborted'):
                turn = None
                owner = False
            elif (k == 'item_completed' and turn and p.get('turn_id') == turn
                  and p.get('thread_id') == sid):
                item = p.get('item',{})
                kind = item.get('type')
                if kind == 'UserMessage':
                    owner = False
                    try:
                        client = str(uuid.UUID(str(item.get('client_id'))))
                    except ValueError:
                        continue
                    role = 'user'
                    text = content(item.get('content',[]),'text')
                    if not text or text.startswith(('<send_user_message_question_reply>','<environment_context>',
                            '<permissions instructions>', '<turn_aborted>', '<subagent_notification>', '# AGENTS.md instructions for ')):
                        continue
                    mid = client
                    owner = True
                elif kind == 'AgentMessage' and item.get('phase') == 'final_answer' and owner:
                    role = 'assistant'
                    text = content(item.get('content',[]),'Text')
                    mid = item.get('id')
                else:
                    continue
                ts = time_of(obj['timestamp'])
                if ts >= since and mid and text:
                    yield dict(session=sid,turn=turn,mid=mid,ts=ts,role=role,text=text,
                               evidence='local:codex-'+trigger)

def workbuddy(path, since):
    root = next(p for p in path.parents if p.name == '.workbuddy')
    database = root/'workbuddy.db'
    if not _recent_file(database,0):
        return
    # Immutable opens cannot change the original database or create WAL side files.
    db = sqlite3.connect(database.as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        valid = {r[0] for r in db.execute("""
        SELECT id FROM sessions WHERE transport='local' AND source_mode IN ('craft','coding','working')
        AND COALESCE(is_background_automation,0)=0 AND released_from_automation_id IS NULL
        AND deleted_at IS NULL AND conversation_origin IS NULL""")}
    finally:
        db.close()
    active = None
    checked = False
    with path.open('rb') as f:
        for obj in lines(f):
            if obj.get('type') != 'message':
                continue
            sid = obj.get('sessionId')
            if not sid or sid not in valid or sid not in path.name or not local_path(obj.get('cwd')):
                return
            ts = obj['timestamp']/1000
            if not checked:
                if not local_file(path,ts):
                    return
                checked = True
            role = obj.get('role')
            info = obj.get('providerData') or {}
            req = info.get('conversationRequestId')
            if role == 'user':
                active = None
                if not obj.get('__codebuddyLocal') or info.get('startsNewUserRequest') is not True or not req:
                    continue
                text = content(obj.get('content',[]),'input_text')
                if not text:
                    continue
                active = (sid,req)
            elif (role == 'assistant' and active == (sid,req) and info.get('rawUsage')
                  and obj.get('status') == 'completed'):
                text = content(obj.get('content',[]),'output_text')
            else:
                continue
            if ts >= since and text and obj.get('id'):
                yield dict(session=sid,turn=req,mid=obj['id'],ts=ts,role=role,text=text,
                           evidence='local:workbuddy-request')

def parse(source,path,since):
    if source == 'codex':
        return codex(path,since)
    if source == 'workbuddy':
        return workbuddy(path,since)
    raise ValueError('source')
