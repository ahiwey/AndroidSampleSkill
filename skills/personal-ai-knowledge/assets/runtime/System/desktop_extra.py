"""Project local Harness and Claude Code transcripts with attribution evidence."""

from collections.abc import Iterator
from compression import zstd
from datetime import datetime
import json
import math
from pathlib import Path
import re
import stat
from typing import TypedDict


class Message(TypedDict):
    session: str
    mid: str
    ts: float
    role: str
    text: str
    evidence: str


_DSH = 'deepseek-harness'
_CLAUDE = 'claude-code'
_CREATION_TOLERANCE = 5.0
_ID = re.compile(r'[a-zA-Z0-9_.:-]{1,128}')
_UUID = re.compile(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}')
_TYPE_FIELD = re.compile(r'[{,]\s*"type"\s*:\s*"([^"\\]+)"')
_DSH_TYPES = {'session', 'session/end-seed', 'turn/start', 'turn/end', 'user/message', 'assistant/message'}
_CLAUDE_TYPES = {'user', 'assistant'}
_EXTERNAL_MARKERS = (
    'isSidechain', 'isImported', 'importedFrom', 'isSynced', 'syncedFrom',
    'isFork', 'forkedFrom', 'parentSessionId', 'copiedFrom', 'agentId',
    'teamName', 'isAutomated', 'isScheduled', 'isSynthetic', 'isNonInteractive',
)
_CLAUDE_META = ('isMeta', 'isCompactSummary', 'isVisibleInTranscriptOnly', 'isApiErrorMessage')
_CLAUDE_GENERATED = re.compile(
    r'<(?:/?(?:local-command[\w-]*|command-(?:name|message|args)|'
    r'system-reminder|task-notification|teammate-message|user-prompt-submit-hook|'
    r'scheduled-task|available-deferred-tools)(?:\s|>|/))|\[Request interrupted by user',
    re.IGNORECASE,
)


def _node(path: Path) -> stat.stat_result | None:
    """Do not enter symlinks, Windows junctions, or other reparse points."""
    try:
        info = path.lstat()
    except OSError:
        return None
    if stat.S_ISLNK(info.st_mode):
        return None
    if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return None
    return info


def _directory(path: Path) -> bool:
    info = _node(path)
    return info is not None and stat.S_ISDIR(info.st_mode)


def _recent_file(path: Path, since: float) -> stat.stat_result | None:
    info = _node(path)
    if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mtime < since:
        return None
    return info


def discover(home: Path, since: float) -> Iterator[tuple[str, Path]]:
    """Find recent logs under native roots without following linked directories."""
    harness = home / '.dsh' / 'sessions'
    if _directory(harness.parent) and _directory(harness):
        for directory, subdirectories, files in harness.walk(follow_symlinks=False):
            subdirectories[:] = [name for name in subdirectories if _directory(directory / name)]
            for name in files:
                path = directory / name
                if name.startswith('session') and name.endswith('.jsonl.zstd') and _recent_file(path, since):
                    yield _DSH, path

    projects = home / '.claude' / 'projects'
    if _directory(projects.parent) and _directory(projects):
        for path in projects.glob('*.jsonl'):
            if _recent_file(path, since):
                yield _CLAUDE, path
        for project in projects.iterdir():
            if project.name not in {'subagents', 'agents'} and _directory(project):
                for path in project.glob('*.jsonl'):
                    if _recent_file(path, since):
                        yield _CLAUDE, path


def _records(path: Path, source: str) -> Iterator[dict]:
    allowed = _DSH_TYPES if source == _DSH else _CLAUDE_TYPES
    opener = zstd.open if source == _DSH else Path.open
    with opener(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            # The native envelope puts its discriminant before any message parts.
            match = _TYPE_FIELD.search(line)
            if match is None or match.group(1) not in allowed:
                continue
            row = json.loads(line)
            if isinstance(row, dict) and row.get('type') == match.group(1):
                yield row


def _timestamp(value: object) -> float | None:
    if type(value) in (int, float):
        seconds = float(value)
        if 1_000_000_000_000 <= seconds:
            seconds /= 1000
        return seconds if math.isfinite(seconds) else None
    if isinstance(value, str):
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is not None:
            return moment.timestamp()
    return None


def _origin_is_local(info: stat.stat_result, created: float) -> bool | None:
    birth = getattr(info, 'st_birthtime', None)
    return None if birth is None else abs(birth - created) <= _CREATION_TOLERANCE


def _identifier(value: object, pattern: re.Pattern = _ID) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _visible_text(content: object, allow_string: bool = False) -> str:
    if allow_string and isinstance(content, str):
        return content if content.strip() else ''
    if not isinstance(content, list):
        return ''
    return '\n'.join(
        block['text'] for block in content
        if isinstance(block, dict) and block.get('type') == 'text'
        and isinstance(block.get('text'), str) and block['text'].strip()
    )


def _envelope(session: str, mid: str, ts: float, role: str, text: str, evidence: str) -> Message:
    return {'session': session, 'mid': mid, 'ts': ts, 'role': role,
            'text': text if evidence != 'unknown' else '', 'evidence': evidence}


def _harness(path: Path, since: float, info: stat.stat_result) -> list[Message]:
    records = _records(path, _DSH)
    header = next(records, {})
    session = header.get('id')
    depth = header.get('delegationDepth')
    if (header.get('type') != 'session' or header.get('version') != 4
            or header.get('isSeeded') is not False or type(depth) is not int or depth != 0
            or not _identifier(session) or any(header.get(key) for key in _EXTERNAL_MARKERS)):
        return []
    created = _timestamp(header.get('createdAt'))
    if created is None:
        return []
    local = _origin_is_local(info, created)
    if local is False:
        return []
    evidence = 'local:harness-interactive-rpc' if local else 'unknown'

    accepted: list[Message] = []
    message_ids: set[str] = set()
    rpc_ids: set[str] = set()
    active_turn = None
    direct_operation = None
    seen_seed_end = False
    previous_sequence = -1
    for row in records:
        kind = row['type']
        sequence = row.get('seq')
        if kind == 'session' or type(sequence) is not int or sequence <= previous_sequence:
            return []
        previous_sequence = sequence
        data = row.get('data')
        if kind == 'session/end-seed':
            if not seen_seed_end:
                accepted.clear()
                message_ids.clear()
                rpc_ids.clear()
            seen_seed_end = True
            active_turn = direct_operation = None
            continue
        if not isinstance(data, dict):
            continue
        if kind == 'turn/start':
            active_turn = data.get('turn') if active_turn is None and type(data.get('turn')) is int else None
            direct_operation = None
            continue
        if kind == 'turn/end':
            active_turn = direct_operation = None
            continue
        if active_turn is None:
            continue
        message = data if kind == 'user/message' else data.get('message')
        role = 'user' if kind == 'user/message' else 'assistant'
        if not isinstance(message, dict) or message.get('role') != role:
            continue
        source = message.get('source')
        mid = message.get('id')
        operation = row.get('surfaceOp')
        ts = _timestamp(row.get('time'))
        if (not isinstance(source, dict) or not _identifier(operation) or not _identifier(mid)
                or mid in message_ids or ts is None or ts < max(created, since)):
            continue
        if role == 'user':
            if source.get('kind') != 'user':
                continue
            rpc_id = source.get('rpcId')
            if (direct_operation is not None or not _identifier(rpc_id) or rpc_id in rpc_ids
                    or not isinstance(source.get('clientTimeZone'), str) or not source['clientTimeZone'].strip()
                    or set(source) != {'kind', 'rpcId', 'clientTimeZone'}):
                direct_operation = None
                continue
            rpc_ids.add(rpc_id)
            direct_operation = operation
        elif source.get('kind') != 'model' or operation != direct_operation or data.get('turn') != active_turn:
            continue

        text = _visible_text(message.get('content'))
        if text:
            message_ids.add(mid)
            accepted.append(_envelope(session, mid, ts, role, text, evidence))
    return accepted


def _claude(path: Path, since: float, info: stat.stat_result, confirmed: bool) -> Iterator[Message]:
    session = path.stem
    if not _identifier(session, _UUID):
        return
    nodes: dict[str, str] = {}
    root_seen = False
    local = None
    for row in _records(path, _CLAUDE):
        role = row['type']
        if (row.get('sessionId') != session or row.get('isSidechain') is not False
                or row.get('entrypoint', 'cli') != 'cli' or row.get('isInteractive') is False
                or any(row.get(key) for key in _EXTERNAL_MARKERS + _CLAUDE_META)):
            continue
        mid = row.get('uuid')
        parent = row.get('parentUuid')
        ts = _timestamp(row.get('timestamp'))
        message = row.get('message')
        if (not _identifier(mid, _UUID) or mid in nodes or ts is None
                or not isinstance(message, dict) or message.get('role') != role):
            continue
        if not root_seen:
            if role != 'user' or 'parentUuid' not in row or parent is not None:
                return
            root_seen = True
            local = _origin_is_local(info, ts)
            if local is False:
                return
        elif not _identifier(parent, _UUID) or parent not in nodes:
            continue

        content = message.get('content')
        text = _visible_text(content, allow_string=True)
        if not text or _CLAUDE_GENERATED.search(text):
            continue
        if role == 'user':
            if row.get('entrypoint') != 'cli' or row.get('userType') != 'external':
                continue
            if isinstance(content, list) and any(
                not isinstance(block, dict) or block.get('type') != 'text' for block in content
            ):
                continue
            # A CLI entrypoint is shared by interactive and headless invocations.
            evidence = 'unknown'
            if row.get('isInteractive') is True:
                if local:
                    evidence = 'local:claude-interactive-cli'
                elif confirmed:
                    evidence = 'local:claude-confirmed-interactive-cli'
        else:
            evidence = nodes[parent]
        nodes[mid] = evidence
        if ts >= since:
            yield _envelope(session, mid, ts, role, text, evidence)


def parse(source: str, path: Path, since: float, confirmed: bool = False) -> Iterator[Message]:
    """Only yield text from a native, attributable interactive transcript."""
    if source not in {_DSH, _CLAUDE}:
        return
    info = _recent_file(path, since)
    if info is None or any(not _directory(parent) for parent in path.absolute().parents):
        return
    try:
        records = (_harness(path, since, info) if source == _DSH
                   else list(_claude(path, since, info, confirmed)))
    except (OSError, ValueError, EOFError, OverflowError, zstd.ZstdError):
        return
    current = _recent_file(path, since)
    if current is not None and (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns) == (
        info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    ):
        yield from records
