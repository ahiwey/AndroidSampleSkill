"""Validate known public pages. No search string can be derived from personal input."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import datetime as dt,hashlib,json,re,subprocess
from local_llm import atomic_json
from reading_rank import SYS,jsonread,bank

def curated():
    return {**jsonread(SYS/'reading_curated.json',{}),**jsonread(SYS/'reading_first.json',{})}

class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pieces=[]
        self.skip=0
    def handle_starttag(self,tag,a):
        if tag in ('script','style','noscript','svg'):self.skip+=1
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript','svg'):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.pieces.append(data)

def norm(s):
    return ''.join(c for c in s.casefold() if c.isalnum())
def verify_page(item):
    url=item['url']
    if not any(url==s['url'] for pages in curated().values() for s in pages):raise ValueError('not curated')
    p=urlsplit(url)
    if p.scheme!='https' or p.username or p.port or not p.hostname:raise ValueError('address')
    r=subprocess.run([r'C:\Windows\System32\curl.exe','-q','--proto','=https','--proto-redir','=https',
         '-fsSL','--retry','1','--connect-timeout','13','--max-time','32','--max-redirs','4','--max-filesize','9000000',
         '--url',url],capture_output=True,timeout=73,creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode or not r.stdout:raise RuntimeError('public page unavailable '+str(r.returncode))
    page=r.stdout.decode('utf-8','replace')
    parser=Visible()
    parser.feed(page)
    words=norm(' '.join(parser.pieces))
    if len(words)<150 or norm(item['marker']) not in words or len(item['marker'])<4:
        raise ValueError('missing evidence')
    return dict(host=p.hostname,sha256=hashlib.sha256(r.stdout).hexdigest(),size=len(r.stdout))

def pair_ok(pair):
    if not isinstance(pair,list) or len(pair)!=2:return False
    if not all(isinstance(s,dict) and all(str(s.get(k) or '').strip() for k in ('url','title','year','author','excerpt'))
               and re.match(r'^https://[a-zA-Z0-9.-]+/[^\s<>]+$',s['url'])
               and len(s['excerpt'])>=30 for s in pair):return False
    return (any(s.get('authority') is True for s in pair) and
            len({norm(s['title']) for s in pair})==2 and len({norm(s['author']) for s in pair})==2
            and len({s['url'] for s in pair})==2)

def review_sources(key,folder):
    if key not in {t['id'] for d in bank()['dimensions'] for t in d['topics']}:raise ValueError('no public topic')
    folder.mkdir(parents=True,exist_ok=True)
    packets=curated()
    proof=[]
    if key in packets:
        pair=packets[key][:2]
        if not pair_ok(pair):raise ValueError('bad pair')
        try:
            for s in pair:proof.append(verify_page(s))
        except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired):
            proof=[]
    if not proof:
        from reading_sources import get_sources
        pair=get_sources(key,folder/'public-cache')[:2]
        if not pair_ok(pair):raise ValueError('unverified')
        proof=[dict(host=urlsplit(v['url']).hostname,metadata=hashlib.sha256(v['excerpt'].encode()).hexdigest()) for v in pair]
    atomic_json(folder/'sources.json',dict(checked=dt.datetime.now().isoformat(timespec='seconds'),
        key=key,sources=pair,proof=proof))
    return pair
