"""카드 이미지(1080x1350, 4:5 JPEG) 렌더링.

표지 1장 + 뉴스당 1장 + 마무리 1장.
폰트는 저장소에 포함된 Pretendard(OFL)를 써서 어느 서버에서나 한글이 깨지지 않는다.
"""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
import math
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

from config import BRAND_NAME, BRAND_HANDLE, BRAND_FOOTER, CARD_RATIO

W = 1080
H = 1080 if CARD_RATIO.replace(" ", "") in ("1:1", "1") else 1350
PAD = 72
BG = (12, 13, 17)
WHITE = (255, 255, 255)
BRAND = (255, 200, 61)
FONT_DIR = Path(__file__).parent / "fonts"

ACCENTS = {
    "국제정치": (76, 141, 255),
    "분쟁·안보": (255, 84, 84),
    "경제": (46, 204, 113),
    "테크": (155, 108, 255),
    "과학·환경": (20, 184, 166),
    "재난·사고": (249, 115, 22),
    "사회": (234, 179, 8),
    "스포츠": (34, 197, 94),
    "문화·연예": (236, 72, 153),
    "국제": BRAND,
}
NUMS = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10"]


# ─────────────────────────────── 글꼴·텍스트 ───────────────────────────────

@lru_cache(maxsize=64)
def F(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    for name in (f"Pretendard-{weight}.otf", "Pretendard-Regular.otf"):
        p = FONT_DIR / name
        if p.exists():
            return ImageFont.truetype(str(p), size=size)
    for p in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", r"C:\Windows\Fonts\malgunbd.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u200D]")

# 국내 기사 제목의 한자 약어 → 한글 (Pretendard에는 한자가 없다)
HANJA = {
    "美": "미", "中": "중", "北": "북", "南": "남", "英": "영", "日": "일", "韓": "한", "獨": "독", "佛": "프",
    "露": "러", "伊": "이", "印": "인", "加": "캐", "濠": "호", "臺": "대", "與": "여", "野": "야", "軍": "군",
    "前": "전", "新": "신", "總": "총", "故": "고", "檢": "검", "尹": "윤", "李": "이", "文": "문", "朴": "박",
    "習": "시", "反": "반", "親": "친", "對": "대", "非": "비", "現": "현", "大": "대", "高": "고", "低": "저",
    "外": "외", "內": "내", "上": "상", "下": "하", "株": "주", "金": "금", "銀": "은", "油": "유", "車": "차",
    "核": "핵", "兆": "조", "億": "억", "萬": "만", "年": "년", "月": "월", "代": "대", "社": "사", "黨": "당",
    "法": "법", "院": "원", "國": "국", "民": "민", "主": "주", "王": "왕", "元": "원", "比": "비", "獨島": "독도",
}


@lru_cache(maxsize=4096)
def has_glyph(ch: str) -> bool:
    """폰트에 없는 글자는 네모(▯)로 찍히므로 미리 걸러낸다."""
    if ch.isspace() or ord(ch) < 128:
        return True
    f = F(40, "Bold")
    return bytes(f.getmask(ch)) != bytes(f.getmask("\u0378"))  # U+0378: 미할당 문자 = 빈 글리프


def safe(text: str) -> str:
    text = EMOJI.sub("", text or "")
    text = "".join(HANJA.get(c, c) for c in text)
    text = "".join(c for c in text if has_glyph(c))
    return re.sub(r"\s+", " ", text).strip()


def text_w(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    return int(draw.textlength(text, font=font))


def wrap(draw, text: str, font, width: int) -> list[str]:
    """단어 단위로 줄바꿈하고, 한 단어가 너무 길면 글자 단위로 자른다."""
    text = safe(text)
    if not text:
        return []
    lines: list[str] = []
    cur = ""
    for word in text.split(" "):
        cand = f"{cur} {word}" if cur else word
        if text_w(draw, cand, font) <= width:
            cur = cand
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if text_w(draw, cur + ch, font) <= width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def line_h(font, spacing: float = 1.28) -> int:
    asc, desc = font.getmetrics()
    return int((asc + desc) * spacing)


def draw_lines(draw, x, y, lines, font, fill, spacing=1.28) -> int:
    lh = line_h(font, spacing)
    for ln in lines:
        draw.text((x, y), ln, font=font, fill=fill)
        y += lh
    return y


def clamp_lines(draw, lines: list[str], font, width: int, max_lines: int) -> list[str]:
    if len(lines) <= max_lines:
        return lines
    keep = lines[:max_lines]
    last = keep[-1]
    while last and text_w(draw, last + "…", font) > width:
        last = last[:-1]
    keep[-1] = last.rstrip() + "…"
    return keep


# ─────────────────────────────── 그래픽 도구 ───────────────────────────────

def vgrad(size, color, a0: int, a1: int, y0: float = 0.0, y1: float = 1.0) -> Image.Image:
    """세로 방향으로 투명도가 바뀌는 단색 레이어."""
    w, h = size
    col = Image.new("L", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        if t <= y0:
            a = a0
        elif t >= y1:
            a = a1
        else:
            k = (t - y0) / (y1 - y0)
            k = k * k * (3 - 2 * k)  # smoothstep
            a = a0 + (a1 - a0) * k
        px[0, y] = int(a)
    alpha = col.resize((w, h))
    layer = Image.new("RGBA", (w, h), (*color, 0))
    layer.putalpha(alpha)
    return layer


def glow(canvas: Image.Image, center, radius: int, color, alpha: int):
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = center
    d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(*color, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(radius // 2))
    canvas.alpha_composite(layer)


def globe(canvas: Image.Image, center, r: int, color, alpha: int = 70, width: int = 3):
    """위도·경도 선으로 된 지구본 모티프 (사진이 없을 때 배경)."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = center
    c = (*color, alpha)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c, width=width)
    for k in (0.25, 0.55, 0.82):
        rx = int(r * k)
        d.ellipse((cx - rx, cy - r, cx + rx, cy + r), outline=c, width=width)
    d.line((cx, cy - r, cx, cy + r), fill=c, width=width)
    for lat in (-0.66, -0.33, 0, 0.33, 0.66):
        y = cy + int(r * lat)
        half = int(math.sqrt(max(0, r * r - (y - cy) ** 2)))
        d.line((cx - half, y, cx + half, y), fill=c, width=width)
    canvas.alpha_composite(layer)


def fit_photo(path: str | None, size) -> Image.Image | None:
    if not path or not Path(path).exists():
        return None
    try:
        img = Image.open(path).convert("RGB")
        return ImageOps.fit(img, size, method=Image.LANCZOS, centering=(0.5, 0.38))
    except Exception:
        return None


def pill(draw, x, y, text, font, fg, bg, padx=18, pady=9, radius=None) -> int:
    tw = text_w(draw, text, font)
    asc, desc = font.getmetrics()
    h = asc + desc + pady * 2
    draw.rounded_rectangle((x, y, x + tw + padx * 2, y + h), radius=radius or h // 2, fill=bg)
    draw.text((x + padx, y + pady), text, font=font, fill=fg)
    return x + tw + padx * 2


def brand_bar(draw, page: int, total: int, dark_text=False):
    fg = (20, 20, 20) if dark_text else WHITE
    draw.text((PAD, 58), BRAND_NAME, font=F(32, "ExtraBold"), fill=(*fg, 255))
    tag_x = PAD + text_w(draw, BRAND_NAME, F(32, "ExtraBold")) + 16
    draw.text((tag_x, 67), "GLOBAL", font=F(20, "Bold"), fill=(*BRAND, 255))
    label = f"{page}/{total}"
    draw.text((W - PAD - text_w(draw, label, F(24, "SemiBold")), 64), label, font=F(24, "SemiBold"),
              fill=(*fg, 170))


def credit_text(draw, x_right, y, text):
    if not text:
        return
    t = safe(f"사진: {text}")
    font = F(19, "Regular")
    while text_w(draw, t, font) > 620 and len(t) > 10:
        t = t[:-2]
    tw = text_w(draw, t, font)
    draw.text((x_right - tw, y), t, font=font, fill=(255, 255, 255, 175))


def save_jpeg(canvas: Image.Image, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(path, "JPEG", quality=92, optimize=True, progressive=True)
    return str(path)


# ─────────────────────────────── 표지 ───────────────────────────────

def render_cover(digest: dict, path: Path, total: int) -> str:
    stories = digest["stories"]
    lead = stories[0] if stories else {}
    photo = fit_photo((lead.get("photo") or {}).get("path"), (W, H))
    canvas = Image.new("RGBA", (W, H), (*BG, 255))
    if photo:
        canvas.paste(photo, (0, 0))
        canvas.alpha_composite(vgrad((W, H), (0, 0, 0), 150, 0, 0.0, 0.22))
        canvas.alpha_composite(vgrad((W, H), BG, 0, 248, 0.28, 0.74))
    else:
        glow(canvas, (W - 120, 260), 360, BRAND, 70)
        glow(canvas, (120, 1150), 300, (76, 141, 255), 60)
        globe(canvas, (W - 250, 380), 300, WHITE, 45)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))   # 글자·도형은 투명 레이어에 그린 뒤 합성
    d = ImageDraw.Draw(ov)
    brand_bar(d, 1, total)

    # 하단부터 위로 쌓는다: 목록 → 부제 → 제목 → 킥커
    list_font = F(29, "SemiBold")
    rows = stories[:6] if H > 1200 else stories[:5]
    row_h = 58 if H > 1200 else 50
    list_top = H - 118 - row_h * len(rows)
    y = list_top
    for i, s in enumerate(rows):
        num = NUMS[i]
        d.text((PAD, y + 8), num, font=F(26, "ExtraBold"), fill=(*BRAND, 255))
        line = clamp_lines(d, wrap(d, s["headline"], list_font, W - PAD * 2 - 70), list_font, W - PAD * 2 - 70, 1)
        d.text((PAD + 62, y + 5), line[0] if line else "", font=list_font, fill=(255, 255, 255, 235))
        y += row_h
    d.line((PAD, list_top - 26, W - PAD, list_top - 26), fill=(255, 255, 255, 70), width=2)

    title_font = F(86 if H > 1200 else 74, "ExtraBold")
    title_lines = clamp_lines(d, wrap(d, digest["cover_title"], title_font, W - PAD * 2), title_font, W - PAD * 2,
                              3 if H > 1200 else 2)
    sub_font = F(36, "SemiBold")
    sub_lines = clamp_lines(d, wrap(d, digest["cover_sub"], sub_font, W - PAD * 2), sub_font, W - PAD * 2, 2)
    block_h = line_h(title_font, 1.18) * len(title_lines) + 22 + line_h(sub_font) * len(sub_lines)
    ty = list_top - 70 - block_h
    kicker = f"TODAY'S WORLD  ·  {digest['date_label']}"
    d.text((PAD, ty - 62), kicker, font=F(27, "Bold"), fill=(*BRAND, 255))
    ty = draw_lines(d, PAD, ty, title_lines, title_font, WHITE, 1.18)
    draw_lines(d, PAD, ty + 22, sub_lines, sub_font, (255, 255, 255, 205))

    hint = "옆으로 넘겨서 보기  →"
    d.text((PAD, H - 78), hint, font=F(23, "SemiBold"), fill=(255, 255, 255, 160))
    if photo:
        credit_text(d, W - PAD, H - 74, lead["photo"]["credit"])
    canvas.alpha_composite(ov)
    return save_jpeg(canvas, path)


# ─────────────────────────────── 뉴스 카드 ───────────────────────────────

PHOTO_MIN, PHOTO_MAX = int(H * 0.52), int(H * 0.64)
TEXT_OVERLAP = 110          # 사진 아래쪽 그라데이션 위로 제목이 겹쳐 올라오는 높이
BODY_BOTTOM = H - 112


def _layout_story(d, story: dict, width: int, avail: int):
    """제목·요약이 공간에 들어갈 때까지 글자 크기를 줄여가며 배치를 정한다."""
    for hs, bs in ((66, 35), (60, 33), (56, 31), (52, 30), (48, 28), (44, 27)):
        hf, bf = F(hs, "ExtraBold"), F(bs, "SemiBold")
        head = clamp_lines(d, wrap(d, story["headline"], hf, width), hf, width, 3)
        pts = [clamp_lines(d, wrap(d, p, bf, width - 44), bf, width - 44, 2) for p in story["points"]]
        why_f = F(max(24, bs - 6), "Regular")
        why = wrap(d, story.get("why", ""), why_f, width - 160)[:2]
        h_head = line_h(hf, 1.16) * len(head)
        h_pts = sum(line_h(bf, 1.3) * len(p) + 18 for p in pts)
        h_why = (line_h(why_f, 1.3) * len(why) + 44 + 34) if why else 0
        total = h_head + 34 + h_pts + h_why
        if total <= avail:
            return hf, bf, why_f, head, pts, why, total
    # 가장 작은 글자로도 넘치면 '왜 중요?' 상자를 뺀다
    return hf, bf, why_f, head, pts, [], total - h_why


def render_story(idx: int, story: dict, path: Path, page: int, total: int) -> str:
    accent = ACCENTS.get(story.get("category"), BRAND)
    width = W - PAD * 2
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    photo_path = (story.get("photo") or {}).get("path")
    has_photo = bool(photo_path and Path(photo_path).exists())

    if has_photo:
        hf, bf, why_f, head, pts, why, used = _layout_story(
            probe, story, width, BODY_BOTTOM - (PHOTO_MIN - TEXT_OVERLAP))
        photo_h = max(PHOTO_MIN, min(PHOTO_MAX, BODY_BOTTOM - used - 30 + TEXT_OVERLAP))
        top = photo_h - TEXT_OVERLAP
    else:
        top = int(H * 0.44)
        hf, bf, why_f, head, pts, why, used = _layout_story(probe, story, width, BODY_BOTTOM - top)
        photo_h = 0

    canvas = Image.new("RGBA", (W, H), (*BG, 255))
    photo = fit_photo(photo_path, (W, photo_h)) if has_photo else None
    if photo:
        canvas.paste(photo, (0, 0))
        canvas.alpha_composite(vgrad((W, H), (0, 0, 0), 140, 0, 0.0, 0.16))
        canvas.alpha_composite(vgrad((W, photo_h), BG, 0, 255, 0.55, 1.0), (0, 0))
    else:
        glow(canvas, (W - 160, 200), 380, accent, 85)
        glow(canvas, (160, 560), 260, BRAND, 35)
        globe(canvas, (W - 230, 360), 270 if H > 1200 else 220, WHITE, 40)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if not photo:
        d.text((PAD - 10, 150), NUMS[idx], font=F(300, "ExtraBold"), fill=(255, 255, 255, 26))
    brand_bar(d, page, total)

    # 번호 + 분야 + 지역 배지
    y_badge = 128
    x = pill(d, PAD, y_badge, NUMS[idx], F(34, "ExtraBold"), (15, 15, 15), (*accent, 255), padx=16, pady=6, radius=12)
    x = pill(d, x + 12, y_badge + 4, story.get("category", "국제"), F(24, "Bold"), WHITE, (0, 0, 0, 150), padx=16, pady=8)
    if story.get("region"):
        pill(d, x + 10, y_badge + 4, safe(story["region"]), F(24, "Bold"), WHITE, (0, 0, 0, 150), padx=16, pady=8)
    if photo:
        credit_text(d, W - PAD, top - 44, story["photo"]["credit"])

    # 본문
    y = top if photo else top + max(0, (BODY_BOTTOM - top - used) // 3)
    y = draw_lines(d, PAD, y, head, hf, WHITE, 1.16)
    y += 34
    for p in pts:
        lh = line_h(bf, 1.3)
        d.rounded_rectangle((PAD, y + lh // 2 - 7, PAD + 14, y + lh // 2 + 7), radius=3, fill=(*accent, 255))
        y = draw_lines(d, PAD + 40, y, p, bf, (255, 255, 255, 228), 1.3)
        y += 18
    if why:
        y += 16
        label_f = F(22, "Bold")
        lw = text_w(d, "왜 중요?", label_f) + 16
        why_w = width - 56 - lw
        why_lines = clamp_lines(d, wrap(d, story["why"], why_f, why_w), why_f, why_w, 2)
        box_h = line_h(why_f, 1.3) * len(why_lines) + 40
        d.rounded_rectangle((PAD, y, W - PAD, y + box_h), radius=22, fill=(255, 255, 255, 20))
        d.rounded_rectangle((PAD, y, PAD + 8, y + box_h), radius=4, fill=(*accent, 255))
        asc_l = label_f.getmetrics()[0]
        asc_w = why_f.getmetrics()[0]
        d.text((PAD + 28, y + 20 + asc_w - asc_l), "왜 중요?", font=label_f, fill=(*accent, 255))
        draw_lines(d, PAD + 28 + lw, y + 20, why_lines, why_f, (255, 255, 255, 215), 1.3)

    # 하단 출처
    d.line((PAD, H - 92, W - PAD, H - 92), fill=(255, 255, 255, 40), width=2)
    src = "출처  " + " · ".join(story.get("sources", [])[:3])
    d.text((PAD, H - 72), safe(src), font=F(21, "Regular"), fill=(255, 255, 255, 150))
    hd = BRAND_HANDLE
    d.text((W - PAD - text_w(d, hd, F(21, "Bold")), H - 72), hd, font=F(21, "Bold"), fill=(255, 255, 255, 170))
    canvas.alpha_composite(ov)
    return save_jpeg(canvas, path)


# ─────────────────────────────── 마무리 ───────────────────────────────

def render_outro(digest: dict, path: Path, total: int) -> str:
    canvas = Image.new("RGBA", (W, H), (*BG, 255))
    glow(canvas, (W // 2, H // 4), 420, BRAND, 60)
    globe(canvas, (W // 2, H // 2 - 255), 230 if H < 1200 else 260, WHITE, 38)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    brand_bar(d, total, total)

    y0 = H - 590
    d.text((PAD, y0), "오늘의 세계 뉴스는", font=F(64, "ExtraBold"), fill=WHITE)
    d.text((PAD, y0 + 86), "여기까지!", font=F(64, "ExtraBold"), fill=(*BRAND, 255))
    d.text((PAD, y0 + 190), safe(BRAND_FOOTER), font=F(31, "SemiBold"), fill=(255, 255, 255, 200))

    x = PAD
    for label in ("저장", "공유", "팔로우"):
        x = pill(d, x, y0 + 290, label, F(30, "Bold"), (15, 15, 15), (*BRAND, 255), padx=30, pady=14) + 16
    d.text((PAD, y0 + 400), BRAND_HANDLE, font=F(40, "ExtraBold"), fill=WHITE)
    d.text((PAD, H - 80), "국내외 보도를 요약했습니다 · 사진 출처는 각 장에 표기",
           font=F(20, "Regular"), fill=(255, 255, 255, 120))
    canvas.alpha_composite(ov)
    return save_jpeg(canvas, path)


def render_digest(digest: dict, outdir: Path) -> list[str]:
    outdir.mkdir(parents=True, exist_ok=True)
    stories = digest["stories"]
    total = len(stories) + 2
    paths = [render_cover(digest, outdir / "01.jpg", total)]
    for i, s in enumerate(stories):
        paths.append(render_story(i, s, outdir / f"{i + 2:02d}.jpg", i + 2, total))
    paths.append(render_outro(digest, outdir / f"{total:02d}.jpg", total))
    return paths
