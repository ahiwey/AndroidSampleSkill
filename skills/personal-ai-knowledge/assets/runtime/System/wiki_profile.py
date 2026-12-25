"""Summarize classified user questions without retaining their text."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
import math
import re


DAY_SECONDS = 86400
WINDOWS = (7, 30, 90)
FEEDBACK_CUES = (
    ("指出问题或纠正", re.compile(
        r"^(?:(?:这(?:里|个|次)?|上一条|上次|刚才的|你的)(?:回答|结果|解释|实现|修改)?)?"
        r"(?:不对|有误|错了|没解决|没有解决|不符合要求)(?=$|[，、。！？：；,.!?:;\s])"
        r"|^(?:that(?:'s| is) (?:incorrect|wrong)|that (?:didn't|did not) fix it)\b",
        re.IGNORECASE,
    )),
    ("确认结果", re.compile(
        r"^(?:(?:这(?:里|个|次)?|刚才的|你的)(?:回答|结果|解释|实现|修改)?)?"
        r"(?:没问题|可以了|结果正确|已解决)(?=$|[，、。！？：；,.!?:;\s])"
        r"|^(?:that(?:'s| is) correct|that works|this fixes it)(?=$|[,!.:;])",
        re.IGNORECASE,
    )),
    ("要求复核", re.compile(
        r"^(?:请)?(?:再|重新)(?:检查|核对|复核|验证)"
        r"|^(?:please )?(?:double[- ]check|verify (?:it|this|that) again)\b",
        re.IGNORECASE,
    )),
)
PREFERENCE_LEAD = re.compile(
    r"^(?:(?:我希望(?:你)?|请)?(?:以后|今后|从现在(?:开始|起)|后续回复中|默认)[，、：,\s]*(?:都)?(?:请)?\s*"
    r"|(?:from now on|by default)\b[,:\s]*(?:please\s+)?)",
    re.IGNORECASE,
)
PREFERENCE_CUES = (
    ("先给结论", re.compile(r"^先(?:给|说|写)结论|^(?:lead|start) with the conclusion\b", re.IGNORECASE)),
    ("简洁回复", re.compile(
        r"^(?:用简洁的(?:方式|语言)|简洁(?:地)?(?:回答|回复)|(?:回答|回复)简洁)"
        r"|^keep (?:your )?(?:responses|answers) concise\b", re.IGNORECASE,
    )),
    ("详细解释", re.compile(r"^详细(?:地)?(?:解释|说明)|^(?:explain|answer) in detail\b", re.IGNORECASE)),
    ("简体中文回复", re.compile(r"^(?:使用|用|采用)简体中文|^reply in simplified chinese\b", re.IGNORECASE)),
    ("Markdown 格式", re.compile(
        r"^(?:使用|用|采用)\s*markdown(?:\s*(?:格式|排版)|\b)"
        r"|^(?:use|format (?:answers|responses) in) markdown\b", re.IGNORECASE,
    )),
)
SENTENCE_END = re.compile(r"[。！？!?]")


@dataclass(frozen=True, slots=True)
class _Question:
    mid: str
    session: str
    ts: float
    day: date
    text: str


def _epoch(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _collect(signals, start, now):
    questions = {}
    labels = defaultdict(set)
    conflicting = set()
    for signal in signals:
        if not isinstance(signal, dict):
            continue
        topic, mid, session, text = (signal.get(field) for field in ("topic", "mid", "session", "text"))
        if not all(isinstance(value, str) and value.strip() for value in (topic, mid, session, text)):
            continue
        topic = topic.strip()
        if topic == "其他提问":
            continue
        ts = _epoch(signal.get("ts"))
        if ts is None or not start <= ts <= now:
            continue
        try:
            day = datetime.fromtimestamp(ts).date()
        except (OverflowError, OSError, ValueError):
            continue
        question = _Question(mid, session, ts, day, text)
        if questions.setdefault(mid, question) != question:
            conflicting.add(mid)
        labels[mid].add(topic)

    by_topic = defaultdict(list)
    ordered = sorted(
        (question for mid, question in questions.items() if mid not in conflicting),
        key=lambda question: (-question.ts, question.mid),
    )
    for question in ordered:
        for topic in labels[question.mid]:
            by_topic[topic].append(question)
    return ordered, by_topic


def _counts(questions):
    return {
        "questions": len(questions),
        "sessions": len({question.session for question in questions}),
        "days": len({question.day for question in questions}),
    }


def _refs(questions):
    return [question.mid for question in questions[:3]]


def _revisit_refs(questions):
    latest = questions[0]
    different_day = next(question for question in questions if question.day != latest.day)
    different_session = next(question for question in questions if question.session != latest.session)
    return list(dict.fromkeys((latest.mid, different_day.mid, different_session.mid)))


def _focus(by_topic, cutoff):
    rows = []
    for topic, questions in by_topic.items():
        recent = [question for question in questions if question.ts >= cutoff]
        if recent:
            rows.append({"topic": topic, **_counts(recent), "refs": _refs(recent)})
    return sorted(rows, key=lambda row: (-row["questions"], -row["sessions"], -row["days"], row["topic"]))


def _growing(by_topic, now):
    current_start = now - 7 * DAY_SECONDS
    previous_start = now - 14 * DAY_SECONDS
    result = []
    for topic, questions in by_topic.items():
        recent = [question for question in questions if question.ts >= current_start]
        previous = sum(previous_start <= question.ts < current_start for question in questions)
        if len({question.day for question in recent}) >= 2 and len(recent) > previous:
            result.append({
                "topic": topic,
                "recent_questions": len(recent),
                "previous_questions": previous,
                "refs": _refs(recent),
            })
    return sorted(result, key=lambda row: (row["previous_questions"] - row["recent_questions"], row["topic"]))


def _cues(questions, rules, lead=None):
    by_label = defaultdict(list)
    for question in questions:
        first_line = question.text.lstrip().partition("\n")[0].strip().replace("’", "'")
        if lead is not None:
            match = lead.match(first_line)
            if match is None:
                continue
            first_line = first_line[match.end():]
            ending = SENTENCE_END.search(first_line)
            if ending and ending[0] in "？?":
                continue
        for label, pattern in rules:
            if pattern.match(first_line):
                by_label[label].append(question)
    return [
        {"label": label, "questions": len(matching), "refs": _refs(matching)}
        for label, matching in sorted(by_label.items(), key=lambda item: (-len(item[1]), item[0]))
    ]


def build_profile(signals: list[dict], now: float) -> dict:
    """Return a JSON-ready view of rolling windows of user-authored questions.

    The caller provides fixed topic labels and globally scoped message/session IDs.
    A question can count once per topic. Activity dates follow the machine timezone.
    """
    now = _epoch(now)
    if now is None:
        raise ValueError("统计时间须为有效的 Unix 秒。")
    questions, by_topic = _collect(signals, now - 90 * DAY_SECONDS, now)
    profile = {f"focus{days}": _focus(by_topic, now - days * DAY_SECONDS) for days in WINDOWS}
    profile["coverage"] = _counts(questions)
    profile["growing"] = _growing(by_topic, now)
    profile["revisit"] = [
        {**row, "refs": _revisit_refs(by_topic[row["topic"]])}
        for row in profile["focus90"]
        if row["days"] >= 2 and row["sessions"] >= 2
    ]
    profile["feedback"] = _cues(questions, FEEDBACK_CUES)
    profile["preferences"] = _cues(questions, PREFERENCE_CUES, PREFERENCE_LEAD)
    return profile


def render_profile(profile: dict, topic_link, evidence_link) -> str:
    """Render only a Markdown body using caller-supplied safe Obsidian links."""
    lines = [
        "按本人提问统计。7、30、90 天以连续 24 小时计算，活跃日期按本机时区统计。"
        "每条提问在同一主题下只计一次，可以同时计入多个主题。",
    ]
    coverage = profile["coverage"]
    lines.append(f"近 90 天有 {coverage['questions']} 条已归类提问，分布于 {coverage['sessions']} 个会话、{coverage['days']} 个活跃日期。")

    def evidence(row):
        return "。证据 " + "、".join(evidence_link(mid) for mid in row["refs"])

    def topic_counts(row):
        return f"{topic_link(row['topic'])} · {row['questions']} 条提问，{row['sessions']} 个会话，{row['days']} 个活跃日期"

    def trend(row):
        return f"{topic_link(row['topic'])} · 最近 7 天 {row['recent_questions']} 条，前 7 天 {row['previous_questions']} 条"

    def explicit(row):
        return f"{row['label']} · {row['questions']} 条提问"

    def section(title, rows, summary, method=""):
        lines.extend(("", f"## {title}", ""))
        if method:
            lines.extend((method, ""))
        if rows:
            lines.extend(f"- {summary(row)}{evidence(row)}" for row in rows)
        else:
            lines.append("暂无符合口径的记录。")

    for days in WINDOWS:
        section(f"最近 {days} 天的主题", profile[f"focus{days}"], topic_counts)
    section("近期提问增加", profile["growing"], trend, "按相邻的两个 7 天窗口比较。近期提问较多且分布在至少两个活跃日期时列出。")
    section("跨会话回访", profile["revisit"], topic_counts, "列出近 90 天在至少两个会话、两个活跃日期出现的主题。")
    section("明确反馈", profile["feedback"], explicit, "根据近 90 天提问开头的明确信号统计。")
    section("明确表达的偏好", profile["preferences"], explicit, "根据近 90 天提问开头明确用于以后或默认回复的要求统计。")
    return "\n".join(lines) + "\n"
