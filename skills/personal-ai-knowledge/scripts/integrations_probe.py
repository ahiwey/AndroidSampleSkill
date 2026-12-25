"""Read only application registration and extension state. Never print file or account content."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import winreg


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def same(a, b):
    return isinstance(a, str) and Path(a).is_absolute() and Path(a).resolve() == b.resolve()


def vault_status(root, registry):
    vault = root/'KnowledgeVault'
    config = vault/'.obsidian'
    if any(p.is_symlink() or p.is_junction() for p in (vault, config, config/'snippets', registry, registry.parent)):
        return 'conflict'
    if registry.exists():
        entries = list(read(registry)['vaults'].values())
        if any(same(row['path'], vault) for row in entries):
            return 'linked' if config.is_dir() else 'initialize'
        if any(Path(row['path']).name.lower() == vault.name.lower() for row in entries):
            return 'conflict'
        if config.is_dir():
            return 'manual'
    return 'initialize' if vault.is_dir() else 'missing'


def extension_status(folder, ident, data):
    if not data.is_dir():
        return 'manual'
    statuses = set()
    for directory in data.iterdir():
        if not re.fullmatch(r'Default|Profile [0-9]+', directory.name) or directory.is_symlink() or directory.is_junction():
            continue
        found, developer = [], None
        for name in ('Secure Preferences', 'Preferences'):
            path = directory / name
            if not path.is_file() or path.is_symlink():
                continue
            try:
                ext = read(path).get('extensions', {})
                if developer is None:
                    developer = ext.get('ui', {}).get('developer_mode')
                item = ext.get('settings', {}).get(ident)
                if item:
                    found.append(item)
            except (OSError, ValueError, AttributeError):
                statuses.add('unavailable')
        if not found:
            continue
        row = found[0]
        if not same(row.get('path'), folder) or row.get('location') != 4:
            statuses.add('conflict')
        elif row.get('state') == 0 or row.get('disable_reasons') or developer is False:
            statuses.add('disabled')
        else:
            statuses.add('linked')
    return next((s for s in ('conflict', 'linked', 'disabled', 'unavailable') if s in statuses), 'manual')


def registered_host(manifest):
    reg = r'Software\Google\Chrome\NativeMessagingHosts\com.personalai.save'
    statuses = set()
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for bits in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                key = winreg.OpenKey(hive, reg, 0, winreg.KEY_READ | bits)
            except FileNotFoundError:
                continue
            with key:
                try:
                    value, kind = winreg.QueryValueEx(key, '')
                except FileNotFoundError:
                    return 'conflict'
            if kind != winreg.REG_SZ or not same(value, manifest):
                return 'conflict'
            statuses.add('linked')
    return 'linked' if statuses else 'missing'


def inspect_chrome(system, data):
    folder = system / 'chrome'
    host = system / 'host.json'
    for item in (folder, folder/'manifest.json', system/'native.cmd', system/'native.py', host):
        if item.is_symlink() or item.is_junction():
            return 'conflict', 'conflict'
    manifest = read(folder/'manifest.json')
    digest = hashlib.sha256(base64.b64decode(manifest['key'], validate=True)).hexdigest()[:32]
    ident = digest.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
    origin = 'chrome-extension://' + ident + '/'
    if set(manifest['permissions']) != {'contextMenus', 'nativeMessaging'} or manifest.get('host_permissions'):
        return 'conflict', 'conflict'
    ext = extension_status(folder, ident, data)
    if not host.is_file() or not (system/'native.cmd').is_file() or not (system/'native.py').is_file():
        return ext, 'incomplete'
    launcher = (system/'native.cmd').read_text(encoding='utf-8-sig').strip().splitlines()
    command = re.fullmatch(r'"([^"]+)" -B -E -s -X utf8 "%~dp0native\.py" "%~1"', launcher[1]) if len(launcher) == 2 else None
    if not command or launcher[0].lower() != '@echo off' or not same(command[1], Path(sys.executable)):
        return ext, 'conflict'
    spec = read(host)
    if (spec.get('name') != 'com.personalai.save' or spec.get('type') != 'stdio'
            or spec.get('allowed_origins') != [origin] or not same(spec.get('path'), system/'native.cmd')
            or origin not in (system/'native.py').read_text(encoding='utf-8-sig')):
        return ext, 'conflict'
    return ext, registered_host(host)


def inspect(root):
    result = {}
    try:
        result['vault'] = vault_status(root, Path(os.environ['APPDATA'])/'obsidian/obsidian.json')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        result['vault'] = 'unavailable'
    try:
        ext, host = inspect_chrome(root/'System', Path(os.environ['LOCALAPPDATA'])/'Google/Chrome/User Data')
        result.update(extension=ext, native_host=host)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(extension='unavailable', native_host='unavailable')
    return result


if __name__ == '__main__':
    print(json.dumps(inspect(Path(sys.argv[1]))))
