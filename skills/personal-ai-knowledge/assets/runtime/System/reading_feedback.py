"""Synchronize Obsidian article feedback into daily-blindspot memory."""

from datetime import date, datetime, timedelta, timezone
import html
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile


_CHOICES = {
    'mastered': '已经掌握',
    'shallow': '内容太浅',
    'hard': '内容太难',
    'review': '没有理解',
    'deeper': '希望继续深入',
    'switch': '下次换个领域',
}
_CHOICE_KEYS = {label: key for key, label in _CHOICES.items()}
_ARTICLE_DIR = ('KnowledgeVault', '04-Daily-Blindspot', 'daily')
_MEMORY_DIR = ('PrivateData', 'blindspot', 'memory')
_LEVELS = ('入门', '进阶', '深入')
_HEADING = re.compile(r'^[ ]{0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
_FENCE = re.compile(r'^[ ]{0,3}(`{3,}|~{3,})(.*)$')
_CHECKBOX = re.compile(r'^[ ]{0,3}[-*+]\s+\[([ xX])\]\s+(.+?)\s*$')
_NOTE = re.compile(r'^[ ]{0,3}(?:(?:#{3,6}|[-*+])[ \t]+)?(?:\*\*)?个人备注(?:\*\*)?[：:]?[ \t]*$')
_BASE_ID = re.compile(r'-v\d+$')
_VERSION = 1


def footer() -> str:
    """Create the editable section at the end of a new article."""
    items = '\n'.join(f'- [ ] {label}' for label in _CHOICES.values())
    return f'## 阅读反馈\n\n{items}\n\n### 个人备注\n\n'


def _content_lines(text: str) -> list[tuple[str, bool]]:
    lines = []
    fence = ''
    for line in text.splitlines():
        token = _FENCE.match(line)
        if token and not fence:
            fence = token[1]
            lines.append((line, False))
        elif fence:
            if token and token[1][0] == fence[0] and len(token[1]) >= len(fence) and not token[2].strip():
                fence = ''
            lines.append((line, False))
        else:
            lines.append((line, True))
    return lines


def _read_footer(text: str) -> tuple[dict[str, bool], str | None] | None:
    lines = _content_lines(text)
    start = None
    for index, (line, outside) in enumerate(lines):
        heading = _HEADING.fullmatch(line) if outside else None
        if heading and heading.groups() == ('##', '阅读反馈'):
            start = index + 1
    if start is None:
        return None

    checks = {}
    note = None
    for line, outside in lines[start:]:
        heading = _HEADING.fullmatch(line) if outside else None
        if heading and len(heading[1]) <= 2:
            break
        if note is not None:
            note.append(line)
        elif outside and _NOTE.fullmatch(line):
            note = []
        elif outside:
            box = _CHECKBOX.fullmatch(line)
            if box and box[2] in _CHOICE_KEYS:
                key = _CHOICE_KEYS[box[2]]
                if key in checks:
                    raise ValueError('反馈选项出现多次')
                checks[key] = box[1].lower() == 'x'
    if not checks and note is None:
        return None
    return checks, '\n'.join(note).strip() if note is not None else None


def _check_path(root: Path, path: Path, *, directory: bool = False) -> None:
    """Reject any linked entry or non-regular file in the expected workspace."""
    if not path.is_relative_to(root):
        raise ValueError('路径超出工作区')
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('反馈路径不可经由链接访问')
        if part != path or directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError('反馈目录不是普通目录')
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('反馈文件不是普通文件')
        if part == root:
            break


def _article_record(row: dict) -> tuple[str, dict]:
    values = {key: row.get(key) for key in ('date', 'topic_id', 'dim', 'title', 'file')}
    if any(not isinstance(value, str) or not value.strip() for value in values.values()):
        raise ValueError('文章记录缺少必要字段')
    day = values['date']
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError('文章日期格式有误')
    path = values['file'].replace('\\', '/')
    pieces = path.split('/')
    if (len(pieces) != len(_ARTICLE_DIR) + 1 or tuple(pieces[:-1]) != _ARTICLE_DIR
            or not pieces[-1].startswith(f'{day}-文章-') or not pieces[-1].endswith('.md')
            or any(char in path for char in '\x00\r\n<>:"|?*')):
        raise ValueError('文章路径与日期或归档目录不符')
    values['file'] = path
    return f"{day}/{values['topic_id']}", values


def _choice(checks: dict, options: tuple[str, str], previous: str | None) -> str | None:
    selected = [key for key in options if checks.get(key)]
    if len(selected) == 2:
        return previous
    return selected[0] if selected else None


def _merge_article(record: dict, previous: dict, checks: dict, note: str | None) -> dict:
    old_checks = previous.get('checks', {})
    checks = {key: checks.get(key, old_checks.get(key, False)) for key in _CHOICES}
    pairs = {'understanding': ('mastered', 'review'), 'difficulty': ('shallow', 'hard')}
    conflicts = [name for name, choices in pairs.items() if all(checks.get(key) for key in choices)]
    result = {**record, 'checks': checks, 'note': previous.get('note', '') if note is None else note,
              'conflicts': conflicts}
    for name, options in pairs.items():
        result[name] = _choice(checks, options, previous.get(name))
    return result


def _audit(previous: dict, current: dict, day: str) -> dict:
    old = previous.get('checks', {})
    new = current['checks']
    return {
        'date': day, 'article_date': current['date'], 'topic_id': current['topic_id'],
        'title': current['title'],
        'selected': [label for key, label in _CHOICES.items() if new.get(key) and not old.get(key)],
        'deselected': [label for key, label in _CHOICES.items() if old.get(key) and not new.get(key)],
        'conflicts': current['conflicts'], 'note_changed': previous.get('note', '') != current['note'],
    }


def _order(article: dict) -> tuple[str, str]:
    return article['date'], article['topic_id']


def _public(article: dict) -> dict:
    return {key: article[key] for key in ('date', 'topic_id', 'dim', 'title', 'file', 'note')}


def _queues(articles: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    understanding = {}
    deeper = {}
    for article in articles:
        base = _BASE_ID.sub('', article['topic_id'])
        if article['understanding']:
            understanding[base] = article
        if article['checks'].get('deeper'):
            deeper[base] = article
    mastered = [_public(row) for row in understanding.values() if row['understanding'] == 'mastered']
    review = [_public(row) for row in understanding.values() if row['understanding'] == 'review']
    return tuple(sorted(queue, key=_order, reverse=True) for queue in (mastered, review, list(map(_public, deeper.values()))))


def _difficulty(profile: dict, state: dict, current: dict) -> dict:
    level = profile.get('level', '进阶')
    previous = state.get('difficulty', {})
    base = previous.get('base', level)
    suppressed = previous.get('suppressed', {})
    if previous and level != previous.get('effective'):
        base = level
        suppressed = {key: article['difficulty'] for key, article in state['articles'].items() if article['difficulty']}
    suppressed = {key: choice for key, choice in suppressed.items()
                  if key in current and current[key]['difficulty'] == choice}

    if base in _LEVELS:
        index = _LEVELS.index(base)
        for key, article in sorted(current.items(), key=lambda item: _order(item[1])):
            choice = article['difficulty']
            if choice and key not in suppressed:
                index = max(0, min(len(_LEVELS) - 1, index + (1 if choice == 'shallow' else -1)))
        level = _LEVELS[index]
    return {'base': base, 'effective': level, 'suppressed': suppressed}


def _avoid(profile: dict, state: dict, articles: list[dict]) -> tuple[list, list[str], list[str]]:
    current = profile.get('avoid', [])
    if not isinstance(current, list):
        raise ValueError('画像的 avoid 应为数组')
    old_owned = state.get('avoid_owned', [])
    manual = [entry for entry in current if entry not in old_owned]
    desired = list(dict.fromkeys(article['dim'] for article in articles if article['checks'].get('switch')))
    suppressed = [dim for dim in desired if dim in state.get('avoid_suppressed', []) or (dim in old_owned and dim not in current)]
    owned = [dim for dim in desired if dim not in manual and dim not in suppressed]
    return manual + owned, owned, suppressed


def _literal(text: str) -> str:
    text = ' '.join(text.splitlines())
    escaped = html.escape(text, quote=False)
    return re.sub(r'[\\`*_{}\[\]()#|~$]', lambda match: f'&#{ord(match[0])};', escaped)


def _topic_line(article: dict) -> str:
    line = f"- {article['date']} · {_literal(article['dim'])} / {_literal(article['title'])}"
    return line + (f" · 备注 {_literal(article['note'])}" if article['note'] else '')


def _audit_line(item: dict) -> str:
    details = []
    if item['selected']:
        details.append('勾选 ' + '、'.join(item['selected']))
    if item['deselected']:
        details.append('取消 ' + '、'.join(item['deselected']))
    if item['conflicts']:
        details.append('冲突选项沿用上次明确选择')
    if item['note_changed']:
        details.append('个人备注已更新')
    return f"- {item['date']} · {_literal(item['title'])} · " + '，'.join(details or ['记录已更新'])


def _patch_profile(text: str, section: str, marker: str, lines: list[str]) -> str:
    start = f'<!-- obsidian-reading-feedback:{marker}:start -->'
    stop = f'<!-- obsidian-reading-feedback:{marker}:end -->'
    block = '\n'.join((start, *lines, stop))
    if start in text or stop in text:
        if text.count(start) != 1 or text.count(stop) != 1 or text.index(start) > text.index(stop):
            raise ValueError('画像中的反馈块边界有误')
        return text[:text.index(start)] + block + text[text.index(stop) + len(stop):]
    if not lines:
        return text
    heading = re.search(rf'^##[ \t]+{re.escape(section)}[ \t]*$', text, re.MULTILINE)
    if heading:
        end = heading.end()
        return text[:end] + '\n\n' + block + text[end:]
    return text.rstrip('\n') + f'\n\n## {section}\n\n{block}\n'


def _render_profile(text: str, state: dict) -> str:
    level = state['difficulty']['effective']
    sections = (
        ('不想看', 'avoid', [f'- {_literal(dim)}' for dim in state['avoid_owned']]),
        ('已点亮', 'mastered', list(map(_topic_line, state['mastered']))),
        ('待重讲', 'review', list(map(_topic_line, state['review']))),
        ('继续深入', 'deeper', list(map(_topic_line, state['deeper']))),
        ('阅读难度', 'difficulty', [f'- 当前难度 {level}'] if level in _LEVELS else []),
        ('反馈记录', 'audit', list(map(_audit_line, state['audit']))),
    )
    for section, marker, lines in sections:
        text = _patch_profile(text, section, marker, lines)
    return text


def _write_if_changed(path: Path, before: bytes, after: bytes) -> int:
    if before == after:
        return 0
    handle = NamedTemporaryFile(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp', delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(after)
        if path.read_bytes() != before:
            raise RuntimeError('同步期间画像内容已变化，请重试')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return 1


def sync(root: Path, mem: Path, history: list[dict]) -> dict[str, int]:
    """Read tracked article feedback under the caller's workspace lock."""
    root, mem = root.absolute(), mem.absolute()
    if mem != root.joinpath(*_MEMORY_DIR):
        raise ValueError('画像目录不在工作区约定位置')
    profile_path, markdown_path = mem / 'profile.json', mem / 'profile.md'
    for path in (profile_path, markdown_path):
        _check_path(root, path)
    profile_bytes = profile_path.read_bytes()
    profile = json.loads(profile_bytes.decode('utf-8-sig'))
    state = profile.get('reading_feedback', {})
    if state and state.get('version') != _VERSION:
        raise ValueError('画像的阅读反馈版本不受支持')
    articles = dict(state.get('articles', {}))
    audit = list(state.get('audit', []))
    counts = dict(scanned=0, changed=0, missing=0, invalid=0, conflicts=0,
                  mastered=0, review=0, deeper=0, avoided=0, notes=0, files_written=0)
    candidates = {}
    ambiguous = set()
    for row in history:
        if not isinstance(row, dict) or row.get('type') != '文章':
            continue
        try:
            key, record = _article_record(row)
        except ValueError:
            counts['invalid'] += 1
            continue
        if key in candidates and candidates[key] != record:
            ambiguous.add(key)
        candidates[key] = record

    day = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    counts['invalid'] += len(ambiguous)
    for key, record in sorted(candidates.items()):
        if key in ambiguous:
            continue
        path = root / record['file']
        try:
            _check_path(root, path)
            feedback = _read_footer(path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            counts['missing'] += 1
            continue
        except (OSError, ValueError):
            counts['invalid'] += 1
            continue
        counts['scanned'] += 1
        if feedback is None:
            continue
        previous = articles.get(key, {})
        current = _merge_article(record, previous, *feedback)
        if current == previous or (not previous and not current['note'] and not any(current['checks'].values())):
            continue
        articles[key] = current
        audit.append(_audit(previous, current, day))
        counts['changed'] += 1

    if not articles and not state:
        return counts
    ordered = sorted(articles.values(), key=_order)
    mastered, review, deeper = _queues(ordered)
    difficulty = _difficulty(profile, state, articles)
    avoid, owned, suppressed = _avoid(profile, state, ordered)
    updated = {
        **state, 'version': _VERSION, 'articles': articles, 'audit': audit,
        'mastered': mastered, 'review': review, 'deeper': deeper,
        'difficulty': difficulty, 'avoid_owned': owned, 'avoid_suppressed': suppressed,
    }
    profile['reading_feedback'] = updated
    if 'level' in profile or difficulty['effective'] != '进阶':
        profile['level'] = difficulty['effective']
    if 'avoid' in profile or avoid:
        profile['avoid'] = avoid

    markdown_before = markdown_path.read_bytes()
    markdown = markdown_before.decode('utf-8-sig')
    newline = '\r\n' if '\r\n' in markdown else '\n'
    rendered = _render_profile(markdown.replace('\r\n', '\n'), updated).replace('\n', newline)
    profile_encoding = 'utf-8-sig' if profile_bytes.startswith(b'\xef\xbb\xbf') else 'utf-8'
    markdown_encoding = 'utf-8-sig' if markdown_before.startswith(b'\xef\xbb\xbf') else 'utf-8'
    if profile != json.loads(profile_bytes.decode('utf-8-sig')):
        updated_profile = (json.dumps(profile, ensure_ascii=False, indent=2) + '\n').encode(profile_encoding)
        counts['files_written'] += _write_if_changed(profile_path, profile_bytes, updated_profile)
    counts['files_written'] += _write_if_changed(markdown_path, markdown_before, rendered.encode(markdown_encoding))
    counts.update(mastered=len(mastered), review=len(review), deeper=len(deeper), avoided=len(owned),
                  notes=sum(bool(row['note']) for row in ordered), conflicts=sum(bool(row['conflicts']) for row in ordered))
    return counts
