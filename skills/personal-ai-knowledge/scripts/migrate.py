"""Import only verified user data into a newly staged PersonalAI runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

import knowledge


def import_verified(source, root):
    source, root = knowledge.safe_path(source), knowledge.safe_path(root)
    if source.is_relative_to(root) or root.is_relative_to(source):
        raise ValueError("choose_separate_paths")
    if {f.name for f in root.iterdir()} != {"System"} or knowledge.verify_code(root):
        raise FileExistsError("new_portable_runtime_required")
    manifest = json.loads(knowledge.safe_path(source / "BackupManifest.json").read_bytes())
    if manifest.get("version") != 1:
        raise ValueError("manifest_version")
    items = manifest["sha256"]
    required = ["KnowledgeVault/Home.md", "PrivateData/blindspot/memory/history.jsonl",
                "PrivateData/blindspot/memory/profile.json", "PrivateData/profile/wiki_settings.json"]
    if not all(name in items for name in required) or not manifest["counts"]["messages"]:
        raise ValueError("incomplete_source")
    import sys
    sys.path.insert(0, str(root / "System"))
    from backup_stage import approved
    plan = []
    for name, fingerprint in items.items():
        if not name.startswith(("PrivateData/", "KnowledgeVault/")):
            continue
        p = Path(name)
        if (p.as_posix() != name or p.is_absolute() or ".." in p.parts or ":" in name or
                not (approved(p) or re.fullmatch(
                    r"PrivateData/attachments/linked/(manifest[.]json|objects/[0-9a-f]{64})", name))):
            raise ValueError("unexpected_file")
        src = knowledge.safe_path(source / p)
        if not src.is_file() or src.stat().st_nlink != 1:
            raise ValueError("unexpected_file")
        with src.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != fingerprint:
                raise ValueError("modified_after_recovery")
        plan.append((src, knowledge.safe_path(root / p), fingerprint))
    for src, dest, fingerprint in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as f, dest.open("xb") as out:
            shutil.copyfileobj(f, out)
        with dest.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != fingerprint:
                raise ValueError("copy_mismatch")
    if not any((root / "PrivateData/conversations").glob("*/*.jsonl")):
        raise ValueError("missing_conversations")
    reader, _ = knowledge.load_runtime(root)
    knowledge.initialize(root, reader)
    from store import Store
    with Store() as store:
        result = store.verify()
        if result["messages"] != manifest["counts"]["messages"]:
            raise ValueError("message_count_mismatch")
    import wiki
    if wiki.run("verify")["broken"]:
        raise ValueError("broken_links")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    args = p.parse_args()
    import_verified(args.source, args.root)
