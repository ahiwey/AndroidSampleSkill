"""Run a public test article in a NEW private directory next to a verified restored tree."""
import argparse
import json
from pathlib import Path
import shutil

import knowledge as app


def run(source, target):
    source = app.safe_path(source)
    target = app.safe_path(target)
    if target.parent != source.parent or target.exists() or target == source:
        raise ValueError("choose_an_unused_sibling_directory")
    manifest = json.loads((source / "BackupManifest.json").read_bytes())["sha256"]
    app.verify_code(source)
    writers = []
    import hashlib
    for p in app.TEMPLATE.glob("reading*.py"):
        rel = Path("System") / p.name
        f = source / rel
        if (hashlib.sha256(f.read_bytes()).hexdigest() != manifest[rel.as_posix()]
                or app.digest(p) != app.digest(f)):
            raise ValueError("restored_program_differs")
        writers.append(f)
    target.mkdir()
    dst = target / "System"
    names = {f.name for f in writers}
    shutil.copytree(app.TEMPLATE, dst, ignore=lambda path, children: names.intersection(children))
    for f in writers:
        shutil.copyfile(f, dst / f.name)
    reading, _ = app.load_runtime(target)
    app.initialize(target, reading)
    first = app.generate(target, reading, "文章")
    second = app.generate(target, reading, "文章")
    import wiki
    links = wiki.run("verify")
    if (first["status"] != "published" or second["status"] != "existing" or first["file"] != second["file"]
            or links["broken"]):
        raise ValueError("publication_probe_failed")
    print(json.dumps(dict(model=first["model"], article=first["file"], rerun=second["status"],
                          broken=links["broken"], status="verified"), ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    args = parser.parse_args()
    run(args.root, args.target)
