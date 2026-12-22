#!/usr/bin/env python3
"""Check a local Android integration inventory without changing the project."""
import argparse
import json
import re
import stat
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


SKIP = {".git", ".gradle", ".idea", ".kotlin", "build", "out", "testdocs"}
LINE_COMMENT = {".kt", ".kts", ".java", ".gradle", ".aidl"}
HASH_COMMENT = {".pro", ".rules", ".toml", ".properties", ".txt"}
EXTENSIONS = LINE_COMMENT | HASH_COMMENT | {".xml"}
MARKER = r"\s*Insert\s+qc\s+(start|end)\s*"


def project_path(root, value):
    """All input paths are relative, including those read from other people's records."""
    if not isinstance(value, str) or not value.strip() or ":" in value or "\0" in value:
        raise ValueError(f"Invalid project path: {value!r}")
    rel = Path(value.replace("\\", "/"))
    if rel.anchor or ".." in rel.parts:
        raise ValueError(f"Expected a project-relative path: {value}")
    path = root / rel
    if path.resolve() != path or path.is_symlink():
        raise ValueError(f"Linked path is outside the check: {value}")
    return path


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def record_blocks(path):
    start = None
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for n, line in enumerate(lines, 1):
        if line.strip() == "```android-integration":
            if start is not None:
                raise ValueError(f"{path}:{n}: nested record")
            start = n
        elif start is not None and line.strip() == "```":
            try:
                yield json.loads("\n".join(lines[start:n - 1]), object_pairs_hook=unique_fields)
            except ValueError as exc:
                raise ValueError(f"{path}:{start}: {exc}") from exc
            start = None
    if start is not None:
        raise ValueError(f"{path}:{start}: unclosed record")


def read_records(root, path):
    records = {}
    owners = {}
    for item in record_blocks(path):
        if not isinstance(item, dict):
            raise ValueError("Each record must be one JSON object")
        key = item.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]*", key) or key in records:
            raise ValueError(f"Missing, invalid or duplicate id: {key!r}")
        if not isinstance(item.get("source"), str) or not item["source"].strip():
            raise ValueError(f"{key}: missing source")
        revision = item.get("revision")
        if not isinstance(revision, str) or not re.fullmatch(r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", revision):
            raise ValueError(f"{key}: expected a full revision (40 or 64 hex characters)")
        for field in ("owned", "marked", "shared", "tokens"):
            values = item.setdefault(field, [])
            if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"{key}: {field} must be a list of nonempty strings")
            if field != "tokens":
                item[field] = [project_path(root, v) for v in values]
                if root in item[field]:
                    raise ValueError(f"{key}: cannot claim the project root")
        if not (item["owned"] or item["marked"] or item["shared"]):
            raise ValueError(f"{key}: no paths recorded")
        if item["marked"] and not item["tokens"]:
            raise ValueError(f"{key}: marked files need source-specific tokens")
        for owned in item["owned"]:
            if owned in owners:
                raise ValueError(f"{owned} claimed by {owners[owned]} and {key}")
            owners[owned] = key
        records[key] = item
    if not records:
        raise ValueError(f"{path}: no android-integration blocks. For legacy notes use --markers-only --scope PATH")

    # An exclusive directory also claims its descendants, even after removal.
    for key, item in records.items():
        for file in item["owned"]:
            for parent in file.parents:
                if parent in owners:
                    raise ValueError(f"{key}: {file} is under {owners[parent]}'s exclusive path {parent}")
        for file in item["marked"] + item["shared"]:
            for path in (file, *file.parents):
                if path in owners:
                    raise ValueError(f"{key}: {file} conflicts with {owners[path]}'s exclusive path {path}")
    return records


def scan_files(path):
    if path.is_file():
        yield path
        return
    if not path.is_dir():
        raise ValueError(f"Missing scan path: {path}")
    for child in sorted(path.iterdir()):
        if child.name in SKIP and child.is_dir():
            continue
        # Path.is_junction is unavailable before Python 3.12 on Windows.
        attrs = getattr(child.lstat(), "st_file_attributes", 0)
        if child.is_symlink() or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked path in scope: {child}")
        yield from scan_files(child)


def inspect_file(path, label, tokens, expected, issues):
    text = path.read_text(encoding="utf-8-sig")
    if tokens:
        for n, line in enumerate(text.splitlines(), 1):
            hits = [token for token in tokens if token in line]
            if hits:
                issues.append(f"{label}:{n}: review possible residue {hits!r}")

    suffix = path.suffix.lower()
    if suffix == ".xml":
        syntax = "<!--" + MARKER + "-->"
        skip = r"<!\[CDATA\[.*?\]\]>"
    elif suffix in LINE_COMMENT:
        syntax = "//" + MARKER
        skip = r'""".*?"""|/\*.*?\*/'
    else:
        syntax = "#" + MARKER
        skip = r"""(?:'{3}.*?'{3}|"{3}.*?"{3})""" if suffix == ".toml" else None
    if skip:
        # Ignore typical multiline literals without shifting diagnostic line numbers.
        text = re.sub(skip, lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    lines = text.splitlines()
    opened = None
    blocks = []
    for n, line in enumerate(lines, 1):
        match = re.fullmatch(syntax, line.strip())
        if not match:
            continue
        if match[1] == "start":
            if opened is not None:
                issues.append(f"{label}:{n}: nested start (previous start at {opened})")
            opened = n
        elif opened is None:
            issues.append(f"{label}:{n}: end without start")
        else:
            block = "\n".join(lines[opened:n - 1])
            if not block.strip():
                issues.append(f"{label}:{opened}: empty marker block")
            blocks.append(block)
            opened = None
    if opened is not None:
        issues.append(f"{label}:{opened}: start without end")
    for key, required in expected.items():
        if not any(token in block for token in required for block in blocks):
            issues.append(f"{label}: no paired block matching tokens for {key}")
    return len(blocks)


def check_strings(root, files, prefixes, issues):
    """Limit the policy to explicit integration prefixes, never to shared host strings."""
    seen = {}
    found = set()
    for path in sorted(files):
        directory = path.parent
        if path.suffix != ".xml" or directory.parent.name != "res":
            continue
        if directory.name != "values" and not directory.name.startswith("values-"):
            continue
        label = path.relative_to(root).as_posix()
        try:
            resources = ET.parse(path).getroot()
        except ET.ParseError as exc:
            issues.append(f"{label}: invalid resource XML: {exc}")
            continue
        # Group Android source sets by module, but allow independent modules to reuse a name.
        source_set = directory.parent.parent
        standard_layout = source_set.parent.name == "src"
        module = source_set.parent.parent if standard_layout else source_set
        first = None
        for node in resources:
            key = node.get("name", "")
            string = node.tag == "string" or (node.tag == "item" and node.get("type") == "string")
            matching = [prefix for prefix in prefixes if string and key.startswith(prefix)]
            if not matching:
                if first is not None:
                    issues.append(f"{label}: {first} must be in the final string block")
                    first = None
                continue
            first = first or key
            found.update(matching)
            if directory.name != "values" or path.name != "strings.xml":
                issues.append(f"{label}: {key} belongs only in res/values/strings.xml")
            elif standard_layout and source_set.name != "main":
                issues.append(f"{label}: {key} belongs in the main source set")
            if node.tag != "string" or node.get("translatable") != "false":
                issues.append(f'{label}: {key} needs <string translatable="false">')
            previous = seen.get((module, key))
            if previous is not None:
                issues.append(f"{label}: duplicate string {key} (also in {previous})")
            seen[module, key] = label
    for prefix in sorted(set(prefixes) - found):
        issues.append(f"No string definitions in scope for prefix {prefix!r}")
    print(f"Integration strings: {len(seen)}")


def check(args):
    root = args.root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")
    issues = []
    marked = {}
    tokens = []

    if not args.markers_only:
        records = read_records(root, project_path(root, args.record or "docs/insert_qc_sources.md"))
        if args.removed is not None:
            if args.removed not in records:
                raise ValueError(f"Unknown removed source: {args.removed!r}")
            tokens = records[args.removed]["tokens"]
            if not tokens:
                raise ValueError(f"{args.removed}: provide source-specific tokens for removal checks")
        print("Records:", ", ".join(records))
        for key, record in records.items():
            removed = key == args.removed
            for file in record["owned"]:
                if removed and file.exists():
                    issues.append(f"{key}: exclusive path still exists: {file.relative_to(root)}")
                elif not removed and not (file.is_file() or file.is_dir()):
                    issues.append(f"{key}: missing exclusive path: {file.relative_to(root)}")
            for file in record["shared"] + record["marked"]:
                if not file.is_file():
                    issues.append(f"{key}: missing host/shared file: {file.relative_to(root)}")
            for file in record["marked"]:
                if file.suffix.lower() not in EXTENSIONS:
                    issues.append(f"{key}: unsupported marker syntax: {file.relative_to(root)}")
                elif file.is_file():
                    expected = marked.setdefault(file, {})
                    if not removed:
                        expected[key] = record["tokens"]

    files = set(marked)
    for scope in args.scope:
        scanned = set(scan_files(project_path(root, scope)))
        if not any(p.suffix.lower() in EXTENSIONS for p in scanned) and not (tokens and scanned):
            raise ValueError(f"{scope}: no supported files in scope")
        files.update(scanned)
    pairs = 0
    scanned_text = 0
    for file in sorted(files):
        label = file.relative_to(root).as_posix()
        if any(token in file.name for token in tokens):
            issues.append(f"{label}: review possible residue in file name")
        if file.suffix.lower() in EXTENSIONS:
            pairs += inspect_file(file, label, tokens, marked.get(file, {}), issues)
            scanned_text += 1
    if args.markers_only and not pairs:
        issues.append("No paired Insert qc markers in scope")
    if args.string_prefix:
        check_strings(root, files, args.string_prefix, issues)
    print(f"Files in scan: {len(files)}, text scanned: {scanned_text}, marker pairs: {pairs}, findings: {len(issues)}")
    for issue in issues:
        print(issue)
    return int(bool(issues))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Android project directory")
    parser.add_argument("--record", help="relative Markdown path (default: docs/insert_qc_sources.md)")
    parser.add_argument("--scope", action="append", default=[], help="relative file or directory to scan, repeatable")
    parser.add_argument("--string-prefix", action="append", default=[],
                        help="check default-only integration strings by exclusive prefix, repeatable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--markers-only", action="store_true", help="check marker pairs without a record")
    mode.add_argument("--removed", metavar="ID", help="look for traces using the pre-removal record")
    args = parser.parse_args()
    if args.string_prefix and (not args.scope or args.removed is not None):
        parser.error("--string-prefix needs --scope and cannot be used with --removed")
    if any(not prefix.strip() for prefix in args.string_prefix):
        parser.error("--string-prefix cannot be empty")
    if (args.markers_only or args.removed is not None) and not args.scope:
        parser.error("--markers-only and --removed require at least one --scope")
    if args.markers_only and args.record:
        parser.error("--markers-only does not take --record")
    try:
        return check(args)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Check incomplete: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
