"""PersonalAI dispatcher. Never pass a transcript, profile or notebook to the writer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parent / "assets/runtime/System"
KINDS = {"Article": "文章", "Image": "图", "Video": "视频"}
DAILY = Path("KnowledgeVault/04-Daily-Blindspot/daily")
# Normalized script fingerprints of the pre-Skill installation. Do not replace its target settings.
LEGACY = {
    "backup_git.py": "6db85488b7ba3a4548b01d3a756242ffd12f110fb221c5687c51e3e610c33c64",
    "backup_github.py": "f5783358639cb1766da453823185e5e077287d22fdda8dc59d59baa3dbb0a7e8",
    "backup_restic.py": "e6cdb4301de86e6e9382ca8ab93a7f2bb0a81192f49ed513ffb775e9fb4494e7",
    "backup_stage.py": "3ad80a4b577b484b391ae1665c4b440be8e13f66cb76963555df56c26efd1ceb",
    "personal_backup.py": "1616fea2027f14d9731f13cec65e84c26608a3b0285e112a59312a224c3c6ee4",
    "restore_personal.py": "ee91dbfc11404e7c35abeb4336bfd96d35ac2016d1181633dee117499dd8c85a",
}


def safe_path(path):
    if not path.is_absolute() or path.drive.startswith("\\") or ".." in path.parts:
        raise ValueError("local_absolute_path_required")
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction() or (item.exists() and item.lstat().st_file_attributes & 1024):
            raise ValueError("reparse_point")
    return path


def digest(p):
    raw = p.read_bytes().removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def verify_code(root):
    system = safe_path(root / "System")
    old = []
    for src in TEMPLATE.rglob("*.py"):
        rel = src.relative_to(TEMPLATE)
        f = safe_path(system / rel)
        if rel.name == "render_image.py" and not f.exists():
            continue  # Media always imports the bundled renderer.
        if not f.is_file():
            raise FileNotFoundError("runtime_incomplete")
        actual = digest(f)
        if actual != digest(src):
            media_stage = (rel.as_posix() == "backup_stage.py" and
                           actual == "34657b29b63368d378eff091f7567aa9e393d28563af3c5eb1caf7b40e66ade6")
            if not media_stage and actual != LEGACY.get(rel.as_posix()):
                raise ValueError("runtime_changed")
            old.append("stage_without_assistant" if media_stage else rel.name)
    for folder in (system, system / "daily-blindspot/scripts"):
        for f in folder.iterdir():
            if f.suffix.lower() in (".py", ".pyc", ".pyd") and not (TEMPLATE / f.relative_to(system)).is_file():
                raise ValueError("unknown_runtime_module")
            if f.is_dir() and (f / "__init__.py").exists():
                raise ValueError("unknown_runtime_package")
    for sub in ("PrivateData", "PrivateData/indexes", "PrivateData/profile", "PrivateData/blindspot/memory",
                "PrivateData/blindspot/work", DAILY, "System/logs", "BackupState"):
        safe_path(root / sub)
    return old


def load_runtime(root, vendor=None):
    old = verify_code(root)
    if vendor:
        sys.path.append(str(safe_path(vendor)))
    sys.path.insert(0, str(root / "System"))
    import reading
    if reading.ROOT != root:
        raise RuntimeError("wrong_runtime")
    return reading, old


def put_once(path, value):
    raw = value.encode("utf-8") if isinstance(value, str) else value
    safe_path(path)
    if not path.exists():
        with path.open("xb") as f:
            f.write(raw)


def initialize(root, reading):
    """Initialize only absent files. Never run collection or extraction on Apply."""
    system = root / "System"
    python = Path(sys.executable)
    if any(c in str(python) for c in '%"\r\n!'):
        raise ValueError("python_path_unsafe")
    cmd = f'"{python}" -B -E -s -X utf8 '
    window = f'"{python.with_name("pythonw.exe")}" -B -E -s -X utf8 '
    def shortcut(file, body):
        if not file.exists():
            put_once(file, ("@echo off\r\n" + body + "\r\n").encode("mbcs"))
    shortcut(system / "native.cmd", cmd + '"%~dp0native.py" "%~1"')
    host = dict(name="com.personalai.save", description="PersonalAI local archive",
                path=str(system / "native.cmd"), type="stdio",
                allowed_origins=["chrome-extension://manfaefglndcaioklpbciajmmjdokhli/"])
    put_once(system / "host.json", json.dumps(host, ensure_ascii=False, indent=2))
    shortcut(root / "打开个人记忆.cmd", 'start "" ' + window + '"%~dp0System\\app.py"')
    shortcut(root / "更新知识库.cmd", cmd + '"%~dp0System\\wiki.py" update\r\npause')
    shortcut(root / "打开知识库.cmd", 'start "" "obsidian://open?vault=KnowledgeVault&file=Home"')
    put_once(root / ".gitignore", "*\n")
    for folder in ("System/logs", "PrivateData/imports", "PrivateData/attachments", "PrivateData/checkpoints",
                   "PrivateData/profile", "PrivateData/blindspot/work", DAILY):
        safe_path(root / folder).mkdir(exist_ok=True, parents=True)
    if not (root / "PrivateData/indexes/memory.sqlite").exists():
        from store import Store
        with Store() as store:
            store.restore()
            store.flush()
    mem = reading.work(root) / "memory"
    if not (mem / "profile.json").is_file() or not (mem / "history.jsonl").is_file():
        if mem.is_dir() and any(mem.iterdir()):
            raise ValueError("partial_history")
        reading.ensure_memory(reading.work(root))
    if not (root / "KnowledgeVault/Home.md").exists():
        if any((root / "KnowledgeVault").rglob("*.md")):
            raise ValueError("unrecognized_vault")
        import wiki
        if wiki.run("audit")["status"] not in ("ok", "partial"):
            raise RuntimeError("vault_initialization_failed")


def status(root, reading, old):
    cfg = root / "BackupState"
    needs = ["PrivateData/indexes/memory.sqlite", "PrivateData/profile/wiki_settings.json",
             "PrivateData/blindspot/memory/history.jsonl", "PrivateData/blindspot/memory/profile.json",
             "KnowledgeVault/Home.md", "System/native.cmd", "System/host.json", "System/chrome/manifest.json"]
    missing = [s for s in needs if not safe_path(root / s).is_file()]
    from reading_writer import preferences, CodexUnavailable
    try:
        model, effort = preferences()
    except (OSError, CodexUnavailable, ValueError):
        model, effort = "", ""
    history = root / needs[2]
    day = reading.today().isoformat()
    done = {}
    if history.is_file():
        rows = [json.loads(line) for line in history.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        for kind in KINDS.values():
            done[kind] = len([r for r in rows if r.get("type") == kind and r.get("date") == day])
    required = [cfg / "scheduler.dpapi", cfg / "repository.json", root / "System/backup-target.json"]
    if not old:
        required.extend([cfg / "github-pin.json", cfg / "restic-location.json"])
    return dict(runtime="legacy" if old else "portable", missing=missing, today=day, recorded=done,
                writer=model, effort=effort, video_in_backup="backup_stage.py" not in old,
                reader_state_in_backup=not ("stage_without_assistant" in old or "backup_stage.py" in old),
                backup_configured=all(safe_path(p).is_file() for p in required))


def article_intact(root, reading, rec):
    if not reading.verify_article(root, rec):
        return False
    current = reading.location(root, rec).read_text(encoding="utf-8-sig")
    if reading.sha(current) == rec.get("digest"):
        return True
    # Feedback is editable. Compare the body against the original publication journal.
    path = safe_path(reading.work(root) / "work" / rec["date"] / "ready.json")
    journal = reading.jsonread(path, {})
    original = journal.get("content", "")
    split = "\n## 阅读反馈\n"
    return (journal.get("record") == rec and reading.sha(original) == rec.get("digest")
            and current.count(split) == original.count(split) == 1
            and current.partition(split)[0] == original.partition(split)[0])


def generate(root, reading, kind):
    with reading.lock(reading.work(root)) as locked:
        if not locked:
            raise RuntimeError("busy")
        date = reading.today().isoformat()
        mem = reading.work(root) / "memory"

        def records():
            _, rows = reading.read_state(mem)
            return [row for row in rows if row["date"] == date and row["type"] == kind]

        found = records()
        daily = safe_path(root / DAILY)
        state = "existing"
        if kind != "文章":
            import media
        if not found:
            if kind == "文章":
                journal = reading.work(root) / "work" / date / "ready.json"
                if any(daily.glob(date + "-文章-*")) and not journal.is_file():
                    raise FileExistsError("untracked_article")
                result = reading.execute(root, reading.today(), "trial")
            else:
                result = media.generate(root, kind)
            state = result["status"]
            found = records()
        if len(found) != 1:
            raise ValueError("daily_history_conflict")
        rec = found[0]
        file = safe_path(root / rec["file"])
        valid = article_intact(root, reading, rec) if kind == "文章" else media.verify(root, rec)
        if not valid or file.parent != daily or file.stat().st_nlink != 1:
            raise ValueError("daily_file_inconsistent")
        expected = {file}
        if kind == "视频":
            expected.add(root / rec["subtitle"])
        if set(daily.glob(f"{date}-{kind}-*")) != expected:
            raise ValueError("daily_file_conflict")
        return dict(status=state, message="今日已生成，已复用" if state == "existing" else "今日已生成",
                    date=date, type=kind, generated_today=True, file=str(file), model=rec.get("model"),
                    subtitle=str(root / rec["subtitle"]) if kind == "视频" else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["Initialize", "Status", "CheckBackup", "ConfigureBackup", *KINDS])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--vendor", type=Path)
    parser.add_argument("--repository")
    parser.add_argument("--restic", type=Path)
    args = parser.parse_args()
    root = safe_path(args.root)
    reading, old = load_runtime(root, args.vendor)
    if args.action == "Initialize":
        initialize(root, reading)
    if args.action in ("CheckBackup", "ConfigureBackup"):
        if old:
            raise RuntimeError("legacy_binding_unchanged")
        from provision_backup import configure
        configure(root, args.repository, args.restic, check=args.action == "CheckBackup")
    if args.action in KINDS:
        return generate(root, reading, KINDS[args.action])
    return status(root, reading, old)


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except Exception as exc:
        label = str(exc)
        print(json.dumps(dict(status="held", error=type(exc).__name__,
                              reason=label if re.fullmatch("[a-zA-Z0-9_]{1,72}", label) else "check_local_state")))
        sys.exit(1)
