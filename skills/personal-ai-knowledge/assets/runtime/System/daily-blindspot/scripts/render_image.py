# -*- coding: utf-8 -*-
"""把「每日认知盲区」信息图 JSON 规格渲染成 1080×1620 的 PNG 卡片。

用法:
  python render_image.py spec.json [--out out.png]

spec 字段:
  tag       左上角栏目词（维度名），如 "统计"
  date      日期字符串，默认今天
  title     主标题（必填）
  subtitle  副标题，一句话悬念
  blocks    [{label, text}]  4–6 个块，每块正文 ≤ 46–60 字
  question  底部「带走一个问题」
  source    底部来源一行，如 "来源：Charig et al. (1986) · BJU"
  accent    amber | teal | indigo | rose | green（默认 amber）
  out       输出路径（相对当前目录）；--out 可覆盖

文案按版式换行或缩小字号，仍放不下时提示删减相应字段。
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
for p in (os.path.join(SKILL_DIR, "vendor"),):
    if p not in sys.path:
        sys.path.insert(0, p)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

W, H = 1080, 1620
M = 84
FONT_DIR = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")
FONT_REG = os.path.join(FONT_DIR, "msyh.ttc")
FONT_BOLD = os.path.join(FONT_DIR, "msyhbd.ttc")
FONT_LAT = os.path.join(FONT_DIR, "arial.ttf")

INK = (30, 27, 22)
MUTED = (92, 85, 74)
PAPER = (246, 241, 230)

ACCENTS = {
    "amber": ((214, 138, 30), (252, 232, 196)),
    "teal": ((20, 140, 132), (205, 236, 232)),
    "indigo": ((66, 86, 190), (218, 224, 248)),
    "rose": ((201, 70, 106), (250, 219, 229)),
    "green": ((62, 140, 72), (213, 238, 216)),
}


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.truetype(FONT_REG, size)


def tokenize(text):
    """CJK 单字成 token；连续 ASCII 非空白成 token；空白单独成 token。"""
    tokens, buf = [], ""
    for ch in text:
        if ch == "\n":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append("\n")
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        elif ord(ch) < 0x2E80:
            buf += ch
        else:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
    if buf:
        tokens.append(buf)
    return tokens


FORBIDDEN_START = "，。；：、）》」』！？,.;:)!?%"


def wrap(text, fnt, maxw, draw):
    """贪心折行；避头标点（，。：等）挂在上一行行尾，允许极小溢出而不是掉到行首。"""
    lines, cur = [], ""
    for tok in tokenize(text):
        if tok == "\n":
            lines.append(cur.rstrip())
            cur = ""
            continue
        trial = cur + tok
        if draw.textlength(trial, font=fnt) <= maxw or not cur:
            cur = trial
        elif len(tok) == 1 and tok in FORBIDDEN_START:
            cur = trial
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())
    return [ln for ln in lines if ln != ""]


def fits_width(lines, fnt, width, draw):
    return all(draw.textbbox((0, 0), line, font=fnt)[2] <= width for line in lines)


def fit_text(text, path, size, min_size, width, draw, field, max_lines=None):
    for current in range(size, min(size, min_size) - 1, -1):
        fnt = font(path, current)
        lines = wrap(text, fnt, width, draw)
        if (max_lines is None or len(lines) <= max_lines) and fits_width(lines, fnt, width, draw):
            return fnt, lines
    raise SystemExit(f"{field} 放不下，请删减文案")


def draw_lines(draw, x, y, lines, fnt, fill, lh):
    for i, ln in enumerate(lines):
        draw.text((x, y + i * lh), ln, font=fnt, fill=fill)
    return y + len(lines) * lh


def render(spec, out_path):
    accent, soft = ACCENTS.get(spec.get("accent", "amber"), ACCENTS["amber"])
    accent_dark = tuple(int(c * 0.72) for c in accent)
    date = spec.get("date") or dt.date.today().isoformat()

    img = Image.new("RGB", (W, H), PAPER)
    # 纸张纹理：极淡的横向细线
    d0 = ImageDraw.Draw(img)
    for y in range(0, H, 6):
        d0.line([(0, y), (W, y)], fill=(242, 236, 224), width=1)
    # 顶部右上角装饰圆
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse([W - 320, -240, W + 180, 260], fill=accent + (26,))
    od.ellipse([-160, H - 260, 220, H + 140], fill=accent + (18,))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img)

    # ---------- 顶部 ----------
    y = 72
    f_tag = font(FONT_BOLD, 30)
    tag = "每日认知盲区"
    tw = d.textlength(tag, font=f_tag)
    d.rounded_rectangle([M, y, M + tw + 44, y + 52], radius=26, fill=accent)
    d.text((M + 22, y + 9), tag, font=f_tag, fill=(255, 255, 255))
    f_date, date_lines = fit_text(date, FONT_LAT, 26, 18, (W - 2 * M) // 2, d, "date", 1)
    date_width = d.textlength(date_lines[0], font=f_date) if date_lines else 0
    date_x = W - M - date_width
    if date_lines:
        d.text((date_x, y + 12), date_lines[0], font=f_date, fill=MUTED)
    if spec.get("tag"):
        tag_x = M + tw + 64
        f_section, section = fit_text("· " + spec["tag"], FONT_REG, 30, 20, date_x - tag_x - 24, d, "tag", 1)
        draw_lines(d, tag_x, y + 10, section, f_section, accent_dark, 32)

    # ---------- 底部固定区（先从下往上算） ----------
    footer = "每天打破一个认知盲区 · daily-blindspot"
    f_foot = font(FONT_REG, 24)
    fy = H - 70
    d.text((M, fy), footer, font=f_foot, fill=MUTED)

    fy_src = fy - 48
    src = spec.get("source") or ""
    f_src, src_lines = fit_text(src, FONT_REG, 25, 18, W - 2 * M, d, "source", 2)
    src_top = fy_src - (len(src_lines) - 1) * 36 if src_lines else fy_src
    if src_lines:
        draw_lines(d, M, src_top, src_lines, f_src, MUTED, 36)

    # 问题框
    q_text = (spec.get("question") or "").strip()
    if q_text:
        q_label = "带走一个问题"
        q_font, q_lines = fit_text(q_text, FONT_BOLD, 36, 24, W - 2 * M - 72, d, "question")
        q_line_height = int(q_font.size * 1.5)
        q_box_h = 30 + 34 + 14 + len(q_lines) * q_line_height + 30
        q_box_top = src_top - 44 - q_box_h
        d.rounded_rectangle([M, q_box_top, W - M, q_box_top + q_box_h], radius=24,
                            fill=(255, 253, 247), outline=accent, width=3)
        d.rectangle([M + 1, q_box_top + 22, M + 10, q_box_top + q_box_h - 22], fill=accent)
        d.text((M + 40, q_box_top + 26), q_label, font=font(FONT_BOLD, 27), fill=accent_dark)
        draw_lines(d, M + 40, q_box_top + 26 + 34 + 12, q_lines, q_font, INK, q_line_height)
        q_top = q_box_top - 44
    else:
        q_top = src_top - 44

    # ---------- 标题区 ----------
    title = spec.get("title", "").strip()
    tlen = len(title)
    if spec.get("title_size"):
        tsize = int(spec["title_size"])
    elif tlen <= 9:
        tsize = 104
    elif tlen <= 14:
        tsize = 92
    elif tlen <= 20:
        tsize = 80
    else:
        tsize = 70
    f_title, t_lines = fit_text(title, FONT_BOLD, tsize, 50, W - 2 * M, d, "title")
    title_top = y + 52 + 46
    lh_t = int(f_title.size * 1.22)
    ty = draw_lines(d, M, title_top, t_lines, f_title, INK, lh_t)

    sub = (spec.get("subtitle") or "").strip()
    sub_top = ty + 18
    if sub:
        f_sub, s_lines = fit_text(sub, FONT_REG, 36, 24, W - 2 * M, d, "subtitle")
        sy = draw_lines(d, M, sub_top, s_lines, f_sub, MUTED, int(f_sub.size * 52 / 36))
        sub_bottom = sy
    else:
        sub_bottom = sub_top

    # accent 短横线
    line_y = sub_bottom + 22
    d.rounded_rectangle([M, line_y, M + 96, line_y + 8], radius=4, fill=accent)

    # ---------- 中间内容块：自适应字号 ----------
    blocks = spec.get("blocks") or []
    region_top = line_y + 40
    region_bottom = q_top - 20
    avail = region_bottom - region_top

    def measure(body_size):
        f_label = font(FONT_BOLD, max(22, int(body_size * 0.72)))
        f_body = font(FONT_REG, body_size)
        lh = int(body_size * 1.5)
        gap = int(body_size * 0.62)
        items, total = [], 0
        for b in blocks:
            label = (b.get("label") or "").strip()
            text = (b.get("text") or "").strip()
            width = W - 2 * M - 30
            label_lines = wrap(label, f_label, width, d)
            tlines = wrap(text, f_body, width, d)
            if not fits_width(label_lines, f_label, width, d) or not fits_width(tlines, f_body, width, d):
                return None
            label_lh = f_label.size + 10
            label_h = len(label_lines) * label_lh
            h = label_h + len(tlines) * lh + gap
            items.append((label_lines, f_label, tlines, f_body, lh, label_lh, gap))
            total += h
        total -= gap if items else 0
        return items, total

    chosen = None
    for bs in range(44, 23, -2):
        measured = measure(bs)
        if measured is not None and measured[1] <= avail:
            chosen = measured
            break
    if chosen is None:
        raise SystemExit("内容放不下，请删减标题、问题或 blocks 文案")
    items, total = chosen
    # 有富余时垂直居中偏上一点
    cy = region_top + max(0, (avail - total) // 2)
    for label_lines, f_label, tlines, f_body, lh, label_lh, gap in items:
        if label_lines:
            # 标签：accent 小方块 + 加粗字
            lsize = f_label.size
            box = 14
            d.rounded_rectangle([M + 4, cy + (lsize - box) // 2 + 2, M + 4 + box, cy + (lsize - box) // 2 + 2 + box],
                                radius=4, fill=accent)
            cy = draw_lines(d, M + 30, cy, label_lines, f_label, accent_dark, label_lh)
        cy = draw_lines(d, M + 30, cy, tlines, f_body, INK, lh)
        cy += gap

    img.save(out_path, "PNG", optimize=True)
    return {"out": out_path, "size": [W, H], "body_font": bs, "blocks": len(blocks), "lines": len(items)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--out")
    a = ap.parse_args()
    with open(a.spec, "r", encoding="utf-8-sig") as f:
        sp = json.load(f)
    out = a.out or sp.get("out")
    if not out:
        raise SystemExit("缺少输出路径：spec.out 或 --out")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    print(json.dumps(render(sp, out), ensure_ascii=False))
