"""Register only this program's native host for the current Windows user."""
from pathlib import Path
import json
import sys
import winreg
from native import ORIGIN
from hashlib import sha256
from base64 import b64decode

HERE=Path(__file__).resolve().parent
REG=r'Software\Google\Chrome\NativeMessagingHosts\com.personalai.save'

def inspect_host():
    path=HERE/'host.json'
    spec=json.loads(path.read_text(encoding='utf-8'))
    plugin=json.loads((HERE/'chrome'/'manifest.json').read_text(encoding='utf-8'))
    digest=sha256(b64decode(plugin['key'])).hexdigest()[:32]
    ident=digest.translate(str.maketrans('0123456789abcdef','abcdefghijklmnop'))
    if (ORIGIN!='chrome-extension://'+ident+'/' or spec['allowed_origins']!=[ORIGIN]
        or Path(spec['path']).resolve()!=HERE/'native.cmd' or not (HERE/'native.cmd').is_file()
        or spec['name']!='com.personalai.save' or spec['type']!='stdio'):
        raise ValueError('Verify host path and extension ID first')
    return str(path)

def register(write=False):
    target=inspect_host()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,REG,0,winreg.KEY_READ) as key:
            value,kind=winreg.QueryValueEx(key,'')
        if value!=target or kind!=winreg.REG_SZ:
            raise FileExistsError('Another host already registered')
        return True
    except FileNotFoundError:
        if not write:
            return False
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG,0,winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key,'',0,winreg.REG_SZ,target)
    return register(False)

if __name__=='__main__':
    ok=register(sys.argv[1:]==['--register'])
    print('PersonalAI Native Messaging host:', 'ready' if ok else 'not registered')
    sys.exit(0 if ok else 1)
