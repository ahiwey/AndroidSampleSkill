"""First use only. Pin an empty, private GitHub repository and initialize a new local Restic path."""
import json
from pathlib import Path
import re
import shutil
import tempfile


def configure(root, url, destination, *, check=False):
    import backup_github as github
    import backup_restic as restic
    from knowledge import put_once, safe_path
    match = re.fullmatch(r"https://github[.]com/([a-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})[.]git", url or "")
    if not match or match[2] in (".", "..") or not destination or not destination.is_absolute():
        raise ValueError("invalid_destinations")
    p = safe_path(destination)
    if (not p.parent.is_dir() or p.exists() or p.is_relative_to(root)
            or p.is_relative_to(restic.KIT) or restic.KIT.is_relative_to(p)):
        raise ValueError("choose_new_restic_path")
    for directory in (restic.KIT, restic.STATE):
        safe_path(directory)
        if directory.exists() and (check or any(directory.iterdir())):
            raise FileExistsError("existing_recovery_state")
    target = root / "System/backup-target.json"
    if target.exists():
        raise FileExistsError("existing_target")
    restic.checked(restic.GL)
    restic.checked(restic.REST)
    if not github.GIT.is_file():
        raise FileNotFoundError("git_not_on_path")
    # Only the validated github.com endpoint is used, and no repository is created.
    github.USER, github.NAME = match.groups()
    github.FULL = github.USER + "/" + github.NAME
    github.URL = url
    github.API = "/repos/" + github.FULL
    uid = github.identify()
    repo = github.private(github.request(github.API), uid)
    for item, expected in (("collaborators", [uid]), ("invitations", []), ("keys", []), ("hooks", [])):
        if [row["id"] for row in github.request(github.API + "/" + item)] != expected:
            raise github.Refused("sharing_changed")
    from backup_git import remote
    with tempfile.TemporaryDirectory() as tmp:
        if remote(Path(tmp)):
            raise github.Refused("repo_not_empty")
    if check:
        return
    if not (restic.STATE.is_dir() and restic.KIT.is_dir()):
        raise ValueError("private_directories_required")
    pin = json.dumps(dict(id=repo["id"], owner_id=uid, url=url, branch="main"))
    put_once(restic.STATE / "restic-location.json", json.dumps(dict(location=str(p))))
    # setup() reads the newly pinned path from disk in a clean process.
    import subprocess
    import sys
    result = subprocess.run([sys.executable, "-B", "-E", "-s", "-X", "utf8",
                             str(root / "System/backup_restic.py"), "init"],
                            cwd=root / "System", stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=300, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or b"recovery_verified=True" not in result.stdout:
        raise RuntimeError("recovery_setup_incomplete")
    for src in (restic.REST, root / "System/restore.ps1", root / "System/restore_personal.py"):
        dest = restic.KIT / src.name
        with src.open("rb") as r, dest.open("xb") as w:
            shutil.copyfileobj(r, w)
        if restic.digest(src) != restic.digest(dest):
            raise RuntimeError("kit_copy_mismatch")
    put_once(restic.STATE / "github-pin.json", pin)
    put_once(target, pin)
