"""Fetch pinned source blobs only, on the first explicitly requested Apply."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def fetch(root):
    lock = json.loads(Path(__file__).with_name("assistant-release.json").read_bytes())
    oid = lock["commit"]
    if not re.fullmatch("[0-9a-f]{40}", oid):
        raise ValueError()
    git = shutil.which("git.exe")
    if not git or not root.is_absolute() or ".." in root.parts:
        raise ValueError()
    base = root / "AssistantSource"
    for path in reversed([base, *base.parents]):
        if path.is_junction() or path.is_symlink() or (path.exists() and path.lstat().st_file_attributes & 1024):
            raise ValueError()
    base.mkdir(exist_ok=True)
    dest = base / oid
    if dest.is_junction() or dest.is_symlink():
        raise ValueError()
    if dest.is_dir():
        return dest  # The PowerShell caller independently checks the entire set and hashes.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "GCM_"))}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL="NUL", GIT_ALLOW_PROTOCOL="https", GIT_NO_REPLACE_OBJECTS="1")
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        def run(*args):
            return subprocess.run(
                [git, "-c", "credential.helper=manager", "-c", "core.hooksPath=NUL",
                 "-c", "http.followRedirects=false", *args], cwd=tmp, env=env,
                capture_output=True, stdin=subprocess.DEVNULL, timeout=120, check=True,
                creationflags=subprocess.CREATE_NO_WINDOW).stdout
        run("init", "-q", "--bare")
        run("fetch", "--quiet", "--depth=1", "--no-recurse-submodules", "--no-tags",
            "https://github.com/ahiwey/personal-ai-assistant.git", oid)
        if run("rev-parse", "FETCH_HEAD").decode().strip() != oid:
            raise ValueError()
        staging = Path(tmp) / "bundle"
        staging.mkdir()
        for name, fingerprint in lock["files"].items():
            if not re.fullmatch(r"(?:[A-Za-z0-9_-]+[.]cs|app[.](?:ico|manifest))", name):
                raise ValueError()
            data = run("cat-file", "blob", oid + ":src/" + name)
            if hashlib.sha256(data).hexdigest() != fingerprint:
                raise ValueError()
            with (staging / name).open("xb") as out:
                out.write(data)
        staging.rename(dest)
    return dest


if __name__ == "__main__":
    try:
        print(json.dumps(dict(directory=str(fetch(Path(sys.argv[1]))))))
    except Exception:
        sys.exit(1)
