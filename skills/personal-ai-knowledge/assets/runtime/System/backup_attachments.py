"""Copy only user-referenced Codex cache files to a fresh private backup staging area."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

_HEX = re.compile(r"[0-9a-f]{64}")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_HEADER = {"# Files pasted by the user:", "# Files mentioned by the user:"}
_EVIDENCE = {"local:codex-composer", "local:codex-edit_user_message"}
_MAX_BYTES = 32 * 1024 * 1024
_PRIVATE_NAME = re.compile(
    r"password|passwd|secret|credential|token|cookie|login|authorization|auth[-_.]|"
    r"private[-_ ]?key|id_(rsa|ed25519)|key(store|chain)|api[-_ ]?key|wallet|"
    r"\.(?:env|pem|pfx|p12|key|jks|bat|cmd|ps1|vbs|lnk|exe|sh|py|js)(?:\.|$)|"
    r"口令|证件|身份证|银行卡|密码|密钥|私钥|凭据|授权码|恢复码|助记词", re.I)
_PRIVATE_TEXT = re.compile(
    r"-----BEGIN [^\r\n]{0,72}(?:PRIVATE KEY|CERTIFICATE)-----|"
    r"[\x22\x27]?(?:authorization|cookie|set-cookie|access[-_ ]?token|refresh[-_ ]?token|"
    r"token|password|passwd|credential|secret|private[-_ ]?key|api[-_ ]?key|"
    r"client[-_ ]?secret|密码|口令|密钥|私钥|助记词|恢复码)[\x22\x27]?\s*[:=：]\s*\S|"
    r"(?:bearer|basic)\s+[\w.+~/-]{10,}|\b(?:sk-[\w-]{16,}|gh[pousr]_[\w-]{20,}|"
    r"github_pat_[\w-]{20,}|AKIA[A-Z0-9]{16}|AIza[\w-]{30,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,})|"
    r"\b\w+://[^/\s:]+:[^/\s@]+@|"
    r"^\s*(?:#!|@echo\s+off|(?:powershell|pwsh|cmd|mshta|wscript|cscript|rundll32|bash|curl|wget)"
    r"(?:\.exe)?\s+|(?:iex|invoke-expression|start-process|remove-item)\s+)", re.I | re.M)
_TEXT = {".txt", ".md", ".csv", ".json"}
_PICTURES = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
             ".gif": b"GIF8", ".webp": b"RIFF"}


def _safe_parents(path):
    """Never follow a link, junction or cloud-placeholder directory."""
    if not path.is_absolute() or '..' in path.parts or str(path).startswith('\\\\'):
        raise ValueError('expected a local directory')
    for folder in (*reversed(path.parents), path):
        try:
            info = folder.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(info.st_mode) or _reparse(info):
            raise ValueError('unsafe directory')


def _reparse(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _verified(row):
    mid, sid, ts, content, raw = row
    meta = json.loads(raw)
    return (isinstance(meta, dict) and meta.get('schema_version') == 1 and
            meta.get('ownership') == 'local_verified' and meta.get('evidence') in _EVIDENCE and
            meta.get('role') == 'user' and meta.get('source') == 'codex' and
            meta.get('message_id') == mid and meta.get('session_id') == sid and
            meta.get('allow_remote_backup') is False and _HEX.fullmatch(mid)
            and _HEX.fullmatch(sid) and isinstance(content, str) and isinstance(ts, (float, int)))


def _cards(message, pattern):
    # Only the attachment preamble is machine-generated. Never interpret requests,
    # fenced code, narrative references or assistant examples as attachment cards.
    lines = message.splitlines()
    if not lines or lines[0].strip() not in _HEADER:
        return
    active = True
    for line in lines[1:]:
        if line.startswith('## My request') or line.lstrip().startswith(('~~~', '\x60\x60\x60')):
            break
        if line.strip() in _HEADER:
            active = True
            continue
        if not line.strip() or not active:
            continue
        if not line.startswith('## '):
            active = False
            continue
        match = pattern.fullmatch(line.replace('\\', '/'))
        if match:
            yield match.groups()


def _verified_handle(stream, path):
    if os.name != 'nt':
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes
    final = ctypes.WinDLL('kernel32', use_last_error=True).GetFinalPathNameByHandleW
    final.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    final.restype = wintypes.DWORD
    name = ctypes.create_unicode_buffer(32768)
    n = final(msvcrt.get_osfhandle(stream.fileno()), name, len(name), 0)
    if not (0 < n < len(name)) or Path(name.value.removeprefix('\\\\?\\')) != path:
        raise ValueError('attachment changed location')


def _file(path, when):
    name = path.name
    ext = path.suffix.lower()
    if (not name or name[0] in '. ' or name[-1] in '. ' or len(name) > 200
            or (ext not in _TEXT and ext not in _PICTURES) or _PRIVATE_NAME.search(name)
            or re.search(r'[\x00-\x1f\x7f<>:"/\\|?*;&$%\u200b-\u200f\u202a-\u202e\u2066-\u2069]', name)
            or (hasattr(os.path, 'isreserved') and os.path.isreserved(name))):
        raise ValueError('unsupported attachment')
    _safe_parents(path.parent)
    before = path.lstat()
    if (_reparse(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or before.st_size > _MAX_BYTES or before.st_mtime > when + 300
            or getattr(before, 'st_birthtime', 0) > when + 300):
        raise ValueError('unsafe cache entry')
    with path.open('rb') as stream:
        _verified_handle(stream, path)
        data = stream.read(_MAX_BYTES + 1)
        after = path.lstat()
        if (not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns
                or len(data) != before.st_size or _reparse(after) or after.st_nlink != 1):
            raise ValueError('cache changed during copy')
    if ext in _TEXT:
        text = data.decode('utf-8-sig')
        if '\x00' in text or _PRIVATE_TEXT.search(text):
            raise ValueError('sensitive text')
    elif (not data.startswith(_PICTURES[ext]) or (ext == '.webp' and data[8:12] != b'WEBP')
          or _PRIVATE_TEXT.search(data.decode('latin-1'))):
        raise ValueError('unexpected image')
    return data


def _scan(root, dest, home, *, immutable=False):
    cache = home / '.codex' / 'attachments'
    # A complete, exact, locally owned path is required; never use arbitrary input as a path.
    pattern = re.compile(r'## .+?: ' + re.escape(cache.as_posix()) + r'/(' + _UUID +
                         r')/([^/:\r\n]{1,200})', re.IGNORECASE | re.ASCII)
    database = root / 'PrivateData' / 'indexes' / 'memory.sqlite'
    _safe_parents(database.parent)
    db_info = database.lstat()
    if _reparse(db_info) or not stat.S_ISREG(db_info.st_mode):
        raise ValueError('unsafe archive location')
    if dest is not None:
        _safe_parents(dest)
        dest.mkdir(exist_ok=True, parents=True)
        if any(dest.iterdir()):
            raise FileExistsError('attachment staging is not empty')
        (dest / 'objects').mkdir()
    stats = dict(files=0, references=0, linked=0, rejected=0, missing=0, bytes=0)
    links = []
    seen = set()
    uri = database.as_uri() + '?mode=ro' + ('&immutable=1' if immutable else '')
    sql = """SELECT message_id, session_id, ts, content, meta FROM messages
             WHERE source='codex' AND role='user' AND instr(lower(content),'attachments')>0
             ORDER BY message_id"""
    with closing(sqlite3.connect(uri, uri=True, timeout=25)) as db:
        db.execute('PRAGMA query_only=ON')
        for row in db.execute(sql):
            if not _verified(row):
                continue
            mid, _, when, content, _ = row
            for index, (uuid, filename) in enumerate(_cards(content, pattern)):
                stats['references'] += 1
                path = cache / uuid / filename
                try:
                    payload = _file(path, when)
                except FileNotFoundError:
                    stats['missing'] += 1
                    continue
                except (ValueError, PermissionError):
                    stats['rejected'] += 1
                    continue
                digest = sha256(payload).hexdigest()
                if digest not in seen:
                    seen.add(digest)
                    if dest is not None:
                        with (dest / 'objects' / digest).open('xb') as output:
                            output.write(payload)
                    stats['files'] += 1
                    stats['bytes'] += len(payload)
                links.append(dict(message_id=mid, position=index, sha256=digest, size=len(payload),
                                  extension=path.suffix.lower()))
    stats['linked'] = len(links)
    if dest is not None:
        with (dest / 'manifest.json').open('x', encoding='utf-8', newline='\n') as f:
            json.dump(dict(version=1, links=links, counts=stats), f, indent=2)
            f.write('\n')
    return stats


def collect(root: Path, dest: Path) -> dict:
    """Write linked objects only to the caller's empty, private Restic staging folder."""
    return _scan(Path(root).absolute(), Path(dest).absolute(), Path.home().absolute())
