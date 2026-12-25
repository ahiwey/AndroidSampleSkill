"""Initialize this one vault. Never replace an existing Obsidian global registry."""
from pathlib import Path
import json,os,time,secrets
from local_llm import atomic_json

def initialize(root):
    vault=(root/'KnowledgeVault').resolve()
    settings=vault/'.obsidian'
    if settings.is_symlink() or not settings.resolve().is_relative_to(vault):raise ValueError('unexpected settings path')
    settings.mkdir(parents=True,exist_ok=True)
    prefs={
        'app':dict(defaultViewMode='preview',showInlineTitle=False,readableLineLength=True,
                   newFileLocation='folder',newFileFolderPath='00-Inbox',attachmentFolderPath='06-Resources',
                   userIgnoreFilters=[],alwaysUpdateLinks=False,useMarkdownLinks=False),
        'appearance':dict(accentColor='#187c74',enabledCssSnippets=['personalai']),
        'core-plugins':{'file-explorer':True,'global-search':True,'switcher':True,'graph':True,
             'backlink':True,'canvas':True,'outgoing-link':True,'tag-pane':True,'outline':True,
             'properties':True,'page-preview':True,'command-palette':True,'bookmarks':True,
             'word-count':True,'file-recovery':True,'sync':False,'publish':False,'templates':False,
             'daily-notes':False,'workspaces':False,'slides':False,'audio-recorder':False,
             'webviewer':False,'bases':True},
        'community-plugins':[]}
    for name,value in prefs.items():
        dest=settings/(name+'.json')
        if not dest.exists():atomic_json(dest,value)
    snippet=settings/'snippets/personalai.css'
    snippet.parent.mkdir(exist_ok=True)
    if not snippet.exists():
        snippet.write_bytes((root/'System/vault-style.css').read_bytes())
    registry=Path(os.environ['APPDATA'])/'obsidian'/'obsidian.json'
    if not registry.exists():
        registry.parent.mkdir(parents=True,exist_ok=True)
        obj={'vaults':{secrets.token_hex(8):dict(path=str(vault),ts=int(time.time()*1000),open=True)}}
        with registry.open('x',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False)
    current=json.loads(registry.read_text(encoding='utf-8-sig'))
    registered=any(Path(v['path']).resolve()==vault for v in current.get('vaults',{}).values())
    print(json.dumps(dict(registered=registered,vault_settings=len(prefs),css=snippet.exists())))
    return registered
if __name__=='__main__':
    raise SystemExit(0 if initialize(Path(__file__).resolve().parents[1]) else 2)
