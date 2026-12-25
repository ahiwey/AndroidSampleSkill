"""Local collector, manual inputs and summary-only diagnostics."""
from collections import Counter
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import time
import desktop
import desktop_extra
from store import Store, WINDOW, WEB, key, normalize

def collect(store, home=None, now=None):
    now = time.time() if now is None else now
    since = now - WINDOW
    home = home or Path.home()
    out = dict(added=0,checked=0,unchanged=0,skipped=0,retry=0,errors=Counter(),by_source=Counter())
    store.restore()
    store.flush()
    for adapter in (desktop,desktop_extra):
        for source,path in adapter.discover(home,since):
            try:
                stat = path.stat()
                ident = key(source,os.path.normcase(str(path)))
                stamp = f'v1-{stat.st_size}-{stat.st_mtime_ns}'
                if source=='workbuddy':
                    db = home/'.workbuddy'/'workbuddy.db'
                    if db.exists():
                        stamp += '-'+str(db.stat().st_mtime_ns)
                if store.db.execute('SELECT 1 FROM cursors WHERE file=? AND stamp=?',(ident,stamp)).fetchone():
                    out['unchanged']+=1
                    continue
                out['checked']+=1
                rows = list(adapter.parse(source,path,since))
                after=path.stat()
                if (stat.st_mtime_ns,stat.st_size)!=(after.st_mtime_ns,after.st_size):
                    out['retry']+=1
                    continue
                valid=added=0
                future=False
                with store.transaction():
                    for r in rows:
                        if r['ts']>now:
                            future=True
                        msg=normalize(source,r,now)
                        if msg:
                            valid += 1
                            added += store.add(msg)
                    if not future:
                        store.db.execute('INSERT OR REPLACE INTO cursors VALUES(?,?)',(ident,stamp))
                    else:
                        out['retry']+=1
                out['added']+=added
                out['by_source'][source]+=added
                if not valid:
                    out['skipped']+=1
            except (EOFError,FileNotFoundError):
                out['retry']+=1
            except Exception as e:
                out['errors'][source+'-'+type(e).__name__]+=1
    store.flush()
    with store.transaction():
        store.db.execute('INSERT INTO job_runs VALUES(?,?)',(time.time(),json.dumps(out)))
        store.db.execute('DELETE FROM job_runs WHERE ts<?',(now-WINDOW,))
    return out

def save_manual(store,req,now=None):
    now = time.time() if now is None else now
    if (not isinstance(req,dict) or type(req.get('version')) is not int or req['version']!=1
         or req.get('confirmed') is not True or req.get('source') not in WEB
         or req.get('role') not in ('user','assistant') or not isinstance(req.get('text'),str)
         or not req['text'].strip() or len(req['text'].encode())>65536 or '\x00' in req['text']):
        raise ValueError('selection')
    dt=datetime.fromisoformat(req['at'])
    if not dt.tzinfo or not now-WINDOW <= dt.timestamp() <= now:
        raise ValueError('time')
    session=req.get('session')
    if session is not None and not re.fullmatch('web-[a-f0-9]{64}',session):
        raise ValueError('session')
    src,role,text = req['source'],req['role'],req['text'].strip()
    day=dt.astimezone().date().isoformat()
    mid=key(role,day,text)
    r=dict(session=session or 'clip-'+mid,mid=mid,role=role,text=text,ts=dt.timestamp(),evidence='manual:selection')
    store.restore()
    with store.transaction():
        added=store.add(normalize(src,r,now))
    store.flush()
    return added

def import_export(store,source,rows,chosen,confirmed=False,now=None):
    if source not in WEB or confirmed is not True or not chosen:
        raise ValueError('ownership')
    now=time.time() if now is None else now
    store.restore()
    added=0
    with store.transaction():
        for r in rows:
            if r['session'] in chosen:
                added+=store.add(normalize(source,dict(r,evidence='manual:export'),now))
    store.flush()
    return added

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['collect','stats','verify','restore','status'])
    action=parser.parse_args().action
    with Store() as store:
        if action=='collect':
            out=collect(store)
        elif action=='stats':
            out=store.stats()
        elif action=='verify':
            out=store.verify()
        elif action=='restore':
            out=dict(restored=store.restore())
            store.flush()
        else:
            row=store.db.execute('SELECT ts,summary FROM job_runs ORDER BY ts DESC LIMIT 1').fetchone()
            out={'last':datetime.fromtimestamp(row[0]).isoformat(),'summary':json.loads(row[1])} if row else {}
        if sys.stdout:
            print(json.dumps(out))
        return 1 if out.get('errors') else 0

if __name__=='__main__':
    sys.exit(main())
