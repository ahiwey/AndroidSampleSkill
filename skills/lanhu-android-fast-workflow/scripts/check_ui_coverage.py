"""Check an Android UI review ledger against a separately captured design inventory.

Read only. A clean ledger is not a visual verdict or proof of runtime resource resolution.
"""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from local_assets import MAX_FILE, png_metadata, raster_metadata, safe_member
from resource_usage import without_comments


DENSITIES = {'mdpi': 1, 'hdpi': 1.5, 'xhdpi': 2, 'xxhdpi': 3, 'xxxhdpi': 4}


def text(value):
    return value.strip() if isinstance(value, str) else ''


def file(root, value):
    if not text(value):
        raise ValueError('missing path')
    path = (root / value).resolve()
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('missing or empty file')
    return path


def original(root, name, target):
    source, _, member = text(name).partition('!')
    path = file(root, source)
    target_size = target.stat().st_size
    if target_size > MAX_FILE:
        raise ValueError('asset exceeds inspection limit')
    if member:
        with ZipFile(path) as archive:
            entry = archive.getinfo(member)
            if not safe_member(entry) or entry.file_size != target_size:
                return False
            data = archive.read(entry)
    else:
        if path.samefile(target):
            raise ValueError('source must be independent')
        if path.stat().st_size != target_size:
            return False
        data = path.read_bytes()
    raster_metadata(data, target.suffix.lower())
    return data == target.read_bytes()


@lru_cache(maxsize=128)
def bindings(path):
    if path.suffix not in {'.kt', '.java', '.xml'} or any(
        part in path.parts for part in ('test', 'androidTest', 'paparazzi')
    ):
        raise ValueError('expected production binding')
    source = path.read_text(encoding='utf-8-sig')
    if path.suffix == '.xml':
        preview = '{http://schemas.android.com/tools}'
        return {v.strip() for node in ET.fromstring(source).iter()
                for k, v in [('', node.text or ''), *node.attrib.items()]
                if not k.startswith(preview) and v.strip().startswith('@')}
    source = without_comments(source)
    source = re.sub(r'"""[\s\S]*?"""|"(?:\\.|[^"\\])*"', ' ', source)
    return {'@' + kind + '/' + name for kind, name in
            re.findall(r'\bR\.(drawable|mipmap)\.(\w+)', source)}


def check_asset(root, row, density):
    if not isinstance(row, dict):
        raise ValueError('expected asset object')
    res = file(root, row.get('res'))
    folder = res.parent.name
    kind, _, qualifiers = folder.partition('-')
    if (res.parent.parent.name != 'res' or kind not in {'mipmap', 'drawable'}
            or res.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}
            or (density and density != folder)):
        raise ValueError('unexpected bitmap directory or type')
    if not original(root, row.get('source'), res):
        raise ValueError('bytes differ from original')
    scale = row.get('scale')
    if type(scale) not in (int, float) or not 0 < scale <= 16:
        raise ValueError('missing or invalid source scale')
    label = re.search(r'@(\d+(?:\.\d+)?)x(?:\(\d+\))?\.[^.]+$', row['source'], re.I)
    if label and scale != float(label[1]):
        raise ValueError('scale conflicts with export name')
    target = next((DENSITIES[q] for q in qualifiers.split('-') if q in DENSITIES), None)
    if target != scale and not text(row.get('size')):
        raise ValueError('source density differs; document measured display size')
    bound = file(root, row.get('binding'))
    if '@' + kind + '/' + res.name.split('.')[0] not in bindings(bound):
        raise ValueError('missing direct production reference')
    return [bound, res]


def screenshot(path):
    data = path.read_bytes()
    meta = png_metadata(data)
    if not meta or b'IDAT' not in data or min(meta['width'], meta['height']) < 2:
        raise ValueError('expected rendered PNG')
    return sha256(data).digest()


def record_decision(row, page_id, label, errors, decisions):
    """Collect human-identified choices. Never infer permission from a ledger."""
    issue_id, question, lookup = (text(row.get(k)) for k in ('issue_id', 'question', 'lookup'))
    thread = text(row.get('thread_id'))
    if not issue_id or not question or not lookup or ('thread_id' in row and not thread):
        errors.append(f'{label} incomplete decision record')
        return
    issue = decisions.setdefault(issue_id, {'question': question, 'regions': []})
    if issue['question'] != question or (thread and thread != issue.get('thread_id', thread)):
        errors.append(f'{label} conflicting decision ID: {issue_id}')
        issue['conflict'] = True
    if thread:
        issue['thread_id'] = thread
    issue['regions'].append({'page': page_id, 'region': text(row.get('region')), 'lookup': lookup})


def check_regions(page, errors, doc, recheck, decisions):
    rows = page.get('checks')
    if not isinstance(rows, list) or not rows:
        errors.append('missing region checks')
        return
    shots = page.get('screenshot')
    shots = shots if isinstance(shots, list) else [shots]
    seen = set()
    for index, row in enumerate(rows):
        label = f'checks[{index}]'
        if not isinstance(row, dict):
            errors.append(f'{label} invalid check')
            continue
        region, expected, observed, frame, status = (
            text(row.get(k)) for k in ('region', 'expected', 'observed', 'frame', 'status')
        )
        if not region or not expected or not observed or observed.lower() in {
            'ok', 'pass', 'passed', '通过', '一致', '已对齐', '截图已生成', '符合设计'
        }:
            errors.append(f'{label} incomplete region comparison')
        if not frame or frame not in shots:
            errors.append(f'{label} frame not listed on page')
        if (region, frame) in seen:
            errors.append(f'{label} repeated region in frame')
        seen.add((region, frame))
        if status == 'retained':
            quote = text(row.get('difference'))
            if quote:
                if doc.count(quote) != 1:
                    errors.append(f'{label} decision missing or ambiguous in difference log')
            elif recheck or 'difference' in row or not text(page.get('difference')):
                errors.append(f'{label} retained without decision')
        elif status in {'pending', 'runtime'}:
            errors.append(f'{label} {status}: {region}')
            if status == 'pending':
                if row.get('resolution') == 'decision':
                    record_decision(row, page['id'], label, errors, decisions)
                elif recheck and row.get('resolution') != 'fix':
                    errors.append(f'{label} specify fix or decision')
        elif status != 'matched':
            errors.append(f'{label} unknown status')


def check(ledger, inventory, root, density=None, fresh=False, recheck=False):
    if not isinstance(inventory, list) or not inventory or any(not text(k) or k != text(k) for k in inventory):
        raise ValueError('inventory must contain nonempty string IDs')
    if len(set(inventory)) != len(inventory):
        raise ValueError('duplicate inventory ID')
    if not isinstance(ledger, dict) or not isinstance(ledger.get('pages'), list):
        raise ValueError('expected object with pages array')
    if density and not re.fullmatch(r'(mipmap|drawable)-(?:[a-zA-Z0-9+]+-)*[a-zA-Z0-9+]+', density):
        raise ValueError('expected a resource directory such as mipmap-xxxhdpi')
    bindings.cache_clear()
    decisions = {}
    gaps = defaultdict(list)
    hashes = {}
    expected = set(inventory)
    pages = ledger['pages']
    if not all(isinstance(p, dict) and text(p.get('id')) for p in pages):
        raise ValueError('each page needs a string ID')
    for key, count in Counter(p['id'] for p in pages).items():
        if count > 1:
            gaps[key].append('duplicate page')
        if key not in expected:
            gaps[key].append('outside inventory')
    doc = ''
    if ledger.get('differences'):
        doc = file(root, ledger['differences']).read_text(encoding='utf-8-sig')
    elif (root / 'docs/UI设计差异记录.md').exists() or not text(ledger.get('difference_check')):
        raise ValueError('supply differences file or explain search when absent')
    for page in pages:
        key = page['id']
        if key not in expected:
            continue
        errors = gaps[key]
        if page.get('pending'):
            errors.append('pending')
        if not text(page.get('review')) or text(page.get('review')).lower() in {
            'ok', 'passed', 'pass', 'todo', 'pending', '通过', '待核对', '截图已生成'
        }:
            errors.append('missing visual comparison')
        if 'difference' in page and not (text(page['difference']) and text(page['difference']) in doc):
            errors.append('difference not recorded')
        design = text(page.get('design'))
        design_hash = None
        if not re.match(r'https?://[^/ ]+/\S+', design):
            try:
                design_hash = sha256(file(root, design).read_bytes()).digest()
            except (OSError, ValueError):
                errors.append('missing design')
        inputs = []
        try:
            bound = file(root, page.get('binding'))
            bindings(bound)
            inputs.append(bound)
        except (OSError, ValueError, ET.ParseError):
            errors.append('missing production binding')
        if recheck or 'checks' in page:
            check_regions(page, errors, doc, recheck, decisions)
        dependencies = page.get('dependencies', [])
        if not isinstance(dependencies, list):
            errors.append('invalid dependencies')
        else:
            for index, dependency in enumerate(dependencies):
                try:
                    inputs.append(file(root, dependency))
                except (OSError, ValueError):
                    errors.append(f'missing dependency[{index}]')
        assets = page.get('assets')
        if not isinstance(assets, list) or (not assets and not text(page.get('no_assets'))):
            errors.append('inventory assets or explain absence')
        else:
            for i, asset in enumerate(assets):
                try:
                    inputs.extend(check_asset(root, asset, density))
                except (OSError, ValueError, KeyError, ET.ParseError, BadZipFile, RuntimeError, struct.error) as exc:
                    reason = str(exc) if type(exc) is ValueError else 'unreadable input'
                    errors.append(f'asset[{i}] {reason}')
        shots = page.get('screenshot')
        for name in shots if isinstance(shots, list) and shots else [shots]:
            try:
                shot = file(root, name)
                digest = screenshot(shot)
                if digest == design_hash:
                    errors.append('design used as screenshot')
                if digest in hashes:
                    other = hashes[digest]
                    errors.append(f'repeated frame from {other}')
                    if key != other:
                        gaps[other].append(f'repeated frame in {key}')
                hashes[digest] = key
                if fresh and any(p.stat().st_mtime > shot.stat().st_mtime for p in inputs):
                    errors.append('frame predates inputs')
            except (OSError, ValueError, struct.error):
                errors.append('missing or invalid screenshot')
    for key in inventory:
        if key not in gaps:
            gaps[key].append('missing page')
    report = {'expected': len(expected), 'documented': sum(not gaps[k] for k in inventory),
              'gaps': {k: v for k, v in gaps.items() if v}}
    if decisions:
        report['decisions'] = decisions
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    parser.add_argument('--inventory', required=True, type=Path)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--density', help='exact required resource directory')
    parser.add_argument('--fresh', action='store_true', help='flag captures older than listed bindings/assets')
    parser.add_argument('--recheck', action='store_true', help='require observed region and state evidence per page')
    args = parser.parse_args()
    try:
        report = check(json.loads(args.ledger.read_text(encoding='utf-8-sig')),
                       json.loads(args.inventory.read_text(encoding='utf-8-sig')),
                       args.root, args.density, args.fresh, args.recheck)
    except (OSError, ValueError) as exc:
        print('Invalid audit input:', exc, file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report['gaps']))


if __name__ == '__main__':
    raise SystemExit(main())
