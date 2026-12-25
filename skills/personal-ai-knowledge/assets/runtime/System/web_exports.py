"""Read text messages from explicitly selected local web-chat exports."""

from datetime import datetime
import hashlib
from html.parser import HTMLParser
from io import BufferedReader
import json
import math
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError


SOURCES = {"chatgpt", "gemini", "deepseek-web"}
ROLES = {"user", "assistant"}
MAX_JSON_BYTES = 128 * 1024 * 1024
MAX_ZIP_BYTES = 512 * 1024 * 1024
MAX_ZIP_INDEX_BYTES = 16 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000
MAX_MEMBER_BYTES_TOTAL = 512 * 1024 * 1024
CHATGPT_MEMBER = re.compile(r"conversations(?:-[0-9]{1,6})?\.json", re.IGNORECASE)
GEMINI_ACTIVITY = {"my activity", "我的活动", "我的活動", "マイ アクティビティ"}
GEMINI_PRODUCTS = {"gemini apps", "gemini", "gemini 应用", "gemini 應用程式", "gemini アプリ"}
GEMINI_MEMBER = {"myactivity.json", "my activity.json", "マイアクティビティ.json"}
GEMINI_CHAT = re.compile(r"/(?:u/[0-9]+/)?(?:app/(?:c/)?|gem/[\w-]+/)([\w-]+)(?:/)?", re.ASCII)
GEMINI_PROMPT = re.compile(r"Prompted\s+(.+)", re.IGNORECASE | re.DOTALL)
DEEPSEEK_MEMBER = re.compile(r"chat_sessions/[a-zA-Z0-9_-]+\.json")
INVALID_UNICODE = re.compile(r"[\ud800-\udfff]")


def _identifier(value):
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str) and 0 < len(value) <= 512 and value.strip() == value:
        if "\x00" not in value and not INVALID_UNICODE.search(value):
            return value
    return None


def _timestamp(value):
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            timestamp = float(value)
            if timestamp >= 100_000_000_000:
                timestamp /= 1000
        elif isinstance(value, str):
            date = datetime.fromisoformat(value)
            if date.tzinfo is None:
                return None
            timestamp = date.timestamp()
        else:
            return None
    except (OverflowError, OSError, ValueError):
        return None
    return timestamp if math.isfinite(timestamp) and 0 <= timestamp < 253402300800 else None


def _message(session, mid, value, role, text):
    session, mid = _identifier(session), _identifier(mid)
    timestamp = _timestamp(value)
    if session is None or mid is None or timestamp is None or not isinstance(role, str) or role not in ROLES:
        return None
    if not isinstance(text, str) or not text.strip() or INVALID_UNICODE.search(text):
        return None
    return {"session": session, "mid": mid, "ts": timestamp, "role": role, "text": text}


def _dicts(value):
    if isinstance(value, list):
        return (item for item in value if isinstance(item, dict))
    return iter(())


def _branch(nodes, current, parent_key):
    """Follow the active path, or the only path when an unbranched export omits it."""
    if current is None:
        parents = {_identifier(node.get(parent_key)) for node in nodes.values()}
        leaves = [key for key in nodes if key not in parents]
        if len(leaves) != 1:
            return []
        current = leaves[0]

    path = []
    visited = set()
    while current is not None:
        if current in visited or current not in nodes:
            return []
        visited.add(current)
        node = nodes[current]
        path.append((current, node))
        current = _identifier(node.get(parent_key))
    return reversed(path)


def _chatgpt(conversation):
    session = conversation.get("conversation_id") or conversation.get("id")
    mapping = conversation.get("mapping")
    if not isinstance(mapping, dict):
        return
    nodes = {key: node for key, node in mapping.items() if isinstance(node, dict)}
    for node_id, node in _branch(nodes, _identifier(conversation.get("current_node")), "parent"):
        message = node.get("message")
        if not isinstance(message, dict) or message.get("recipient") not in (None, "all"):
            continue
        metadata = message.get("metadata")
        if isinstance(metadata, dict) and any(metadata.get(flag) for flag in (
            "is_visually_hidden_from_conversation", "is_hidden_from_conversation", "is_user_system_message",
        )):
            continue
        author = message.get("author")
        content = message.get("content")
        if not isinstance(author, dict) or not isinstance(content, dict):
            continue
        if author.get("role") == "assistant" and message.get("channel") not in (None, "final"):
            continue
        if content.get("content_type") not in ("text", "multimodal_text"):
            continue
        parts = content.get("parts")
        if not isinstance(parts, list):
            continue
        text = "\n".join(part for part in parts if isinstance(part, str))
        row = _message(session, message.get("id") or node_id, message.get("create_time"), author.get("role"), text)
        if row is not None:
            yield row


class _AnswerText(HTMLParser):
    BLOCKS = {"br", "p", "div", "li", "pre", "blockquote", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
    SKIP = {"script", "style", "template", "iframe", "object", "svg", "details", "head", "noscript"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.suppressed = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.suppressed or tag in self.SKIP or "hidden" in attrs or attrs.get("aria-hidden") == "true":
            if tag not in self.VOID:
                self.suppressed.append(tag)
        elif tag in self.BLOCKS:
            self.parts.append("\n")
        elif tag in ("th", "td"):
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if self.suppressed:
            if tag == self.suppressed[-1]:
                self.suppressed.pop()
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


def _gemini_session(record):
    links = [record.get("titleUrl")]
    links.extend(item.get("url") for item in _dicts(record.get("details")))
    for link in links:
        if not isinstance(link, str):
            continue
        try:
            url = urlsplit(link)
        except ValueError:
            continue
        if url.scheme == "https" and url.netloc.lower() == "gemini.google.com":
            match = GEMINI_CHAT.fullmatch(url.path)
            if match:
                return _identifier(match[1])
    return None


def _gemini(record):
    title = record.get("title")
    if not isinstance(title, str):
        return
    prompted = GEMINI_PROMPT.fullmatch(title)
    timestamp = _timestamp(record.get("time"))
    if prompted is None or timestamp is None or INVALID_UNICODE.search(title):
        return
    session = _gemini_session(record)
    header = record.get("header")
    products = record.get("products")
    labels = [header, *(products if isinstance(products, list) else [])]
    if session is None and not any(isinstance(label, str) and label.casefold() in GEMINI_PRODUCTS for label in labels):
        return
    prompt = prompted[1].strip()
    if not prompt:
        return
    key = json.dumps([session, timestamp, prompt], ensure_ascii=False).encode("utf-8")
    turn = hashlib.sha256(key).hexdigest()
    session = session or "activity-" + turn
    answers = []
    for item in _dicts(record.get("safeHtmlItem")):
        html = item.get("html")
        if isinstance(html, str):
            parser = _AnswerText()
            parser.feed(html)
            parser.close()
            answers.append("".join(parser.parts).strip())
    for role, text in (("user", prompt), ("assistant", "\n\n".join(filter(None, answers)))):
        row = _message(session, f"{turn}:{role}", timestamp, role, text)
        if row is not None:
            yield row


def _deepseek(conversation):
    session = conversation.get("id")
    current = _identifier(conversation.get("current_message_id"))
    mapping = conversation.get("mapping")
    if isinstance(mapping, dict):
        nodes = {key: node for key, node in mapping.items() if isinstance(node, dict)}
        parent_key = "parent"
    else:
        nodes = {
            identifier: node
            for node in _dicts(conversation.get("messages"))
            if (identifier := _identifier(node.get("id"))) is not None
        }
        parent_key = "parent_id"
    ordered = _branch(nodes, current, parent_key) if current is not None else nodes.items()
    for node_id, node in ordered:
        message = node.get("message", node)
        if not isinstance(message, dict):
            continue
        explicit_role = message.get("role")
        fragments = list(_dicts(message.get("fragments")))
        for kind, role in (("REQUEST", "user"), ("RESPONSE", "assistant")):
            if explicit_role is not None and (not isinstance(explicit_role, str) or explicit_role.lower() != role):
                continue
            text = "\n".join(
                fragment["content"] for fragment in fragments
                if fragment.get("type") == kind and isinstance(fragment.get("content"), str)
            )
            row = _message(session, f"{node_id}:{role}", message.get("inserted_at"), role, text)
            if row is not None:
                yield row


def _is_manual(record):
    return {"session", "mid", "ts", "role", "text"} <= record.keys()


def _rows(source, data, *, manual_only=False, official_only=False):
    if isinstance(data, dict):
        if not manual_only:
            records = data.get("activity" if source == "gemini" else "conversations")
        else:
            records = None
        data = records if isinstance(records, list) else [data]
    if not isinstance(data, list):
        raise ValueError("导出 JSON 须包含记录对象或数组。")

    recognized = not data
    for record in _dicts(data):
        if not official_only and _is_manual(record):
            recognized = True
            if record.get("source", source) != source:
                continue
            row = _message(record["session"], record["mid"], record["ts"], record["role"], record["text"])
            if row is not None:
                yield row
        elif not manual_only and source == "chatgpt" and isinstance(record.get("mapping"), dict):
            recognized = True
            yield from _chatgpt(record)
        elif not manual_only and source == "gemini" and {"title", "time"} <= record.keys():
            recognized = True
            yield from _gemini(record)
        elif not manual_only and source == "deepseek-web" and (
            isinstance(record.get("mapping"), dict) or isinstance(record.get("messages"), list)
        ):
            recognized = True
            yield from _deepseek(record)
    if not recognized:
        raise ValueError("JSON 记录不符合所选来源的导出格式。")


def _read_payload(stream):
    payload = stream.read(MAX_JSON_BYTES + 1)
    if len(payload) > MAX_JSON_BYTES:
        raise ValueError("单个导出 JSON 超过 128 MiB。")
    try:
        return payload.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("导出文件须使用 UTF-8 编码。") from None


def _decode_json(payload):
    try:
        return json.loads(payload)
    except (ValueError, RecursionError):
        raise ValueError("导出文件含无效或嵌套过深的 JSON。") from None


def _matches_member(source, member):
    name = member.orig_filename
    parts = name.split("/")
    if member.is_dir() or any(part in ("", ".", "..") for part in parts):
        return False
    if any(character in name for character in ("\\", ":", "\x00")):
        return False
    if source == "chatgpt":
        return len(parts) == 1 and CHATGPT_MEMBER.fullmatch(name) is not None
    if source == "deepseek-web":
        return name == "conversations.json" or DEEPSEEK_MEMBER.fullmatch(name) is not None
    if len(parts) == 4 and parts[0].casefold() == "takeout":
        parts = parts[1:]
    return len(parts) == 3 and all(part.casefold() in labels for part, labels in zip(
        parts, (GEMINI_ACTIVITY, GEMINI_PRODUCTS, GEMINI_MEMBER), strict=True,
    ))


class _ZipIndexReader(BufferedReader):
    index_only = True

    def read(self, size=-1, /):
        # ZipFile reads the full central directory before exposing the entry count.
        if not self.index_only:
            return super().read(size)
        if size > MAX_ZIP_INDEX_BYTES:
            raise ValueError("ZIP 文件目录超过 16 MiB。")
        data = super().read(MAX_ZIP_INDEX_BYTES + 1 if size < 0 else size)
        if len(data) > MAX_ZIP_INDEX_BYTES:
            raise ValueError("ZIP 文件目录超过 16 MiB。")
        return data


def _zip_rows(source, path):
    if path.stat().st_size > MAX_ZIP_BYTES:
        raise ValueError("ZIP 超过 512 MiB，请选择所需的 JSON 文件。")
    try:
        with _ZipIndexReader(path.open("rb", buffering=0)) as indexed_stream, ZipFile(indexed_stream) as archive:
            indexed_stream.index_only = False
            members = archive.infolist()
            if len(members) > MAX_ZIP_ENTRIES:
                raise ValueError("ZIP 条目超过 10,000 个，请选择所需的 JSON 文件。")
            matches = sorted(
                (member for member in members if _matches_member(source, member)),
                key=lambda member: member.filename,
            )
            if not matches:
                raise ValueError("ZIP 内未找到所选来源的导出 JSON。")
            if len({member.filename.casefold() for member in matches}) != len(matches):
                raise ValueError("ZIP 内有重名的导出 JSON。")
            if any(member.file_size > MAX_JSON_BYTES for member in matches):
                raise ValueError("ZIP 内单个导出 JSON 解压后超过 128 MiB。")
            if sum(member.file_size for member in matches) > MAX_MEMBER_BYTES_TOTAL:
                raise ValueError("ZIP 内导出 JSON 解压后的合计超过 512 MiB。")
            for member in matches:
                file_type = stat.S_IFMT(member.external_attr >> 16)
                if file_type not in (0, stat.S_IFREG) or member.flag_bits & 1:
                    raise ValueError("ZIP 内的目标 JSON 须为普通未加密文件。")
                if member.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise ValueError("ZIP 内的目标 JSON 使用了未支持的压缩方法。")
            for member in matches:
                with archive.open(member) as stream:
                    yield from _rows(source, _decode_json(_read_payload(stream)), official_only=True)
    except (BadZipFile, EOFError, NotImplementedError, RuntimeError, ZlibError) as error:
        raise ValueError("ZIP 文件损坏或使用了未支持的格式。") from error


def iter_export(source: str, path: Path):
    """Yield normalized messages. The caller selects sessions and enforces its date window."""
    if source not in SOURCES:
        raise ValueError("来源须为 chatgpt、gemini 或 deepseek-web。")
    path = Path(path)
    if path.drive.startswith("\\\\") or not path.is_file():
        raise ValueError("请选择一个本地导出文件。")
    extension = path.suffix.lower()
    if extension == ".zip":
        yield from _zip_rows(source, path)
        return
    if extension not in (".json", ".jsonl"):
        raise ValueError("请选择 UTF-8 JSON、JSONL 或官方 ZIP 导出文件。")
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError("单个导出 JSON 或 JSONL 超过 128 MiB。")
    with path.open("rb") as stream:
        payload = _read_payload(stream)
    if extension == ".jsonl":
        for line in payload.split("\n"):
            if line.strip():
                record = _decode_json(line)
                if not isinstance(record, dict):
                    raise ValueError("JSONL 每行须包含一个手动记录对象。")
                yield from _rows(source, record, manual_only=True)
    else:
        yield from _rows(source, _decode_json(payload))
