"""Offline QRing guide inventory. Only exact, enabled resources may be exported."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import struct

CONFIG = Path(__file__).resolve().parents[1] / "references/catalog.json"
DATA = json.loads(CONFIG.read_text(encoding="utf-8"))
DEVICES = DATA["devices"]
PROJECT = DATA["project"]
PACKAGE, LABEL, PREFIX = PROJECT["package"], PROJECT["label"], PROJECT["prefix"]


def reference(device: str, feature: str, lang: str = "zh") -> str:
    """Map a guide page locale to its actual resource, including shared English clips."""
    if device not in DEVICES or lang not in DATA["page_languages"]:
        raise ValueError(f"Unknown device or page locale: {device}/{lang}")
    spec = DEVICES[device]
    key = spec.get("aliases", {}).get(feature, feature)
    item = spec["items"].get(key)
    if not item or item["source"] != f"{DATA['reference_prefix']}_{device}_{key}_zh.mp4":
        raise ValueError(f"Unknown or inconsistent resource: {device}/{feature}")
    actual = spec.get("fallback", {}).get(lang, lang)
    return DATA["reference_base"] + item["source"].removesuffix("zh.mp4") + actual + ".mp4"


def filename(device: str, feature: str, lang: str = "zh") -> str:
    source = reference(device, feature, lang)
    if DEVICES[device].get("history") or lang not in PROJECT["export_languages"]:
        raise ValueError(f"Not enabled for export: {device}/{feature}/{lang}")
    if not source.endswith(f"_{lang}.mp4"):
        raise ValueError("A fallback language is not an export destination")
    name = PREFIX + source.removeprefix(DATA["reference_base"] + DATA["reference_prefix"])
    if not re.fullmatch(r"[A-Za-z0-9]+_[A-Za-z0-9]+_[A-Za-z0-9]+_[a-z]{2}\.mp4", name):
        raise ValueError(f"Invalid video name: {name}")
    return name


def active():
    for device, spec in DEVICES.items():
        if not spec.get("history"):
            for feature in spec["items"]:
                yield device, feature


def compare(label, expected, actual):
    missing = Counter(expected) - Counter(actual)
    extra = Counter(actual) - Counter(expected)
    if missing or extra:
        raise ValueError(f"{label} mismatch, missing={list(missing)}, unexpected={list(extra)}")


def check_doc(path: Path):
    """Read the contiguous UTF-16 main text used by the supplied legacy WPS document."""
    import olefile

    with olefile.OleFileIO(str(path)) as doc:
        stream = doc.openstream("WordDocument").read()
    start, end = struct.unpack_from("<II", stream, 24)
    text = stream[start:end].decode("utf-16-le")
    links = re.findall(r'\x13\s*HYPERLINK\s+"([^"]+)"', text)
    compare("document", [reference(*pair) for pair in active()], links)
    return len(links)


def _language_bindings(js, lang, module):
    # Read the shipped language table as text. Never evaluate a downloaded bundle.
    start = re.search(rf'"?{module}"?:function\(\w+,\w+\)\{{\w+\.exports=\{{message:', js)
    if not start:
        raise ValueError(f"Unrecognized H5 language module: {lang}")
    table = js[start.end():].split("other:{", 1)[0]
    for device, spec in DEVICES.items():
        items = spec["items"]
        group = next(iter(items.values()))["key"].split(".")[0]
        block = re.search(rf'\b{group}:\{{([^}}]+)\}}', table)
        if not block:
            raise ValueError(f"Missing H5 group: {lang}/{group}")
        expected = []
        for feature, item in items.items():
            for field in ("key", "hidden_key"):
                if field in item:
                    expected.append((item[field], reference(device, feature, lang)))
        links = re.findall(r'(\w+):"([^"]+\.mp4)"', block.group(1))
        compare(f"H5 {lang}/{group}", expected, [(f"{group}.{key}", url) for key, url in links])


def _js_hashes(index):
    # CSS and JS share chunk IDs but have different hashes.
    chunks = index.partition('"static/js/"')[2].partition('".js"')[0]
    return dict(re.findall(r'"(chunk-[a-f0-9]+)":"([a-f0-9]+)"', chunks))


def check_h5(project: Path):
    dist = project / "app/src/main/assets/dist"
    index = (dist / "index.html").read_text(encoding="utf-8")
    bundle = re.search(r"""src=["']?(static/js/app\.[a-f0-9]+\.js)""", index)
    if not bundle:
        raise ValueError("Missing H5 application script")
    js = (dist / bundle[1]).read_text(encoding="utf-8")
    hashes = _js_hashes(index)
    routes = dict(re.findall(r'path:"([^"]+)",name:"\w+",component:function\(\)\{return \w+\.e\("(chunk-\w+)"', js))

    def page(route):
        chunk = routes[route]
        return (dist / f"static/js/{chunk}.{hashes[chunk]}.js").read_text(encoding="utf-8")

    home = page("/home/:language/")
    shown = [spec["route"] for spec in DEVICES.values() if not spec.get("history")]
    compare("H5 navigation", shown + ["/Other"], re.findall(r'push\("(/\w+)"\)', home))
    for spec in DEVICES.values():
        route = spec["route"]
        view = page(route)
        keys = dict(re.findall(r'(urlText\d*):this\.\$t\("([\w.]+)"\)', view))
        sources = re.findall(r'src:\w+\.(urlText\d*)', view)
        actual = [keys[key] for key in sources]
        expected = [item["key"] for item in spec["items"].values()]
        if expected != actual or view.count('"video",') != len(expected):
            raise ValueError(f"H5 video controls changed: {route} {actual}")
    if '"video",' in page("/Other"):
        raise ValueError("New video on /Other requires a mapping")
    messages = re.search(r"messages:\{([^}]+)\}", js)
    if not messages:
        raise ValueError("Missing H5 locale map")
    languages = re.findall(r'([a-z]{2}):\w+\("(\w+)"\)', messages[1])
    compare("H5 locales", DATA["page_languages"], [lang for lang, _ in languages])
    for lang, module in languages:
        _language_bindings(js, lang, module)
    return len(languages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, help="Original WPS .doc (requires olefile)")
    parser.add_argument("--project", type=Path, help="Android project root with the bundled guide")
    args = parser.parse_args()
    try:
        pairs = list(active())
        names = [filename(*pair) for pair in pairs]
        if len(names) != len(set(name.casefold() for name in names)):
            raise ValueError("Duplicate output names")
        if args.doc:
            print(f"Document: {check_doc(args.doc)} links matched")
        if args.project:
            print(f"H5: {check_h5(args.project)} locales matched")
        for pair, name in zip(pairs, names):
            print(f"{reference(*pair)} -> {name}")
        history = sum(len(d["items"]) for d in DEVICES.values() if d.get("history"))
        print(f"Active: {len(names)}, historical: {history}")
    except (ImportError, KeyError, OSError, ValueError, struct.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
