"""Single-request Chrome Native Messaging host. No network or file input from callers."""
import json
import struct
import sys
from store import Store, WEB
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from memory import save_manual

ORIGIN = 'chrome-extension://manfaefglndcaioklpbciajmmjdokhli/'

def check_connection(source):
    if source not in WEB:
        raise ValueError('source')
    fixture=dict(version=1,source=source,role='user',text='PersonalAI 临时写入样例',
                 at=datetime.now(timezone.utc).isoformat(),confirmed=True)
    with TemporaryDirectory(prefix='personalai-check-') as folder:
        with Store(folder) as temp:
            if save_manual(temp,fixture)!=1 or save_manual(temp,fixture)!=0:
                raise ValueError('write')
        with Store(folder) as temp:
            if len(temp.find('临时写入',source))!=1 or temp.verify()['messages']!=1:
                raise ValueError('verify')
    return {'ok':True,'verified':source}

def serve(src,dst,origin,open_store=Store):
    if origin != ORIGIN:
        return 1
    try:
        size,=struct.unpack('<I',src.read(4))
        if not 1<=size<=512*1024:
            raise ValueError()
        data=src.read(size)
        if len(data)!=size:
            raise ValueError()
        req=json.loads(data.decode('utf-8'))
        if isinstance(req,dict) and 'test' in req:
            if set(req)!={'version','source','test'} or req['version']!=1 or req['test'] is not True:
                raise ValueError('test')
            result=check_connection(req['source'])
        else:
            with open_store() as archive:
                added=save_manual(archive,req)
            result={'ok':True,'added':added}
    except (ValueError,KeyError,TypeError,struct.error,OverflowError):
        result={'ok':False,'error':'请核对本人归属、来源、正文和原始时间。仅接收最近 30 天的消息。'}
    except Exception:
        result={'ok':False,'error':'本机归档暂不可用，请稍后重试。'}
    raw=json.dumps(result,ensure_ascii=False).encode()
    dst.write(struct.pack('<I',len(raw))+raw)
    dst.flush()
    return 0

if __name__=='__main__':
    if sys.platform=='win32':
        import msvcrt,os
        for f in (sys.stdin,sys.stdout):
            msvcrt.setmode(f.fileno(),os.O_BINARY)
    sys.exit(serve(sys.stdin.buffer,sys.stdout.buffer,sys.argv[1] if len(sys.argv)>1 else ''))
