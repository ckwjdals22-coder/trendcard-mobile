from __future__ import annotations
from pathlib import Path
import os, re, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from config import BRAND_NAME, BRAND_HANDLE, BRAND_FOOTER

W, H = 1080, 1350

def font_candidates(bold=False):
    if os.name == "nt":
        return [r"C:\Windows\Fonts\malgunbd.ttf" if bold else r"C:\Windows\Fonts\malgun.ttf"]
    return [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf" if bold else "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ]

def F(size, bold=False):
    for p in font_candidates(bold):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()

def theme(category):
    themes = {
        "AI·테크": ((15,23,42),(67,97,238),(129,230,217)),
        "경제": ((20,31,28),(46,125,98),(208,235,184)),
        "게임": ((28,17,48),(124,58,237),(245,185,66)),
        "스포츠": ((15,38,34),(5,150,105),(167,243,208)),
        "연예·문화": ((46,17,31),(219,39,119),(251,191,36)),
        "종합": ((22,25,34),(61,70,92),(255,196,61)),
    }
    return themes.get(category, themes["종합"])

def gradient_bg(c1, c2):
    # 1px 폭의 세로 그라데이션을 만든 뒤 확대해 카드 21장 생성도 빠르게 처리한다.
    strip = Image.new("RGB", (1, H))
    px = strip.load()
    for y in range(H):
        t = y/(H-1)
        mix = min(1.0, max(0.0, t*0.72))
        px[0,y] = tuple(int(c1[i]*(1-mix)+c2[i]*mix) for i in range(3))
    return strip.resize((W,H))

def wrap(draw, text, font, width):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text: return [""]
    lines, cur = [], ""
    for ch in text:
        test = cur + ch
        if draw.textbbox((0,0), test, font=font)[2] <= width:
            cur = test
        else:
            if cur: lines.append(cur)
            cur = ch
    if cur: lines.append(cur)
    return lines

def multiline(draw, x, y, text, font, fill, width, spacing=16, max_lines=7):
    for line in wrap(draw,text,font,width)[:max_lines]:
        draw.text((x,y), line, font=font, fill=fill)
        b = draw.textbbox((x,y), line, font=font)
        y = b[3]+spacing
    return y

def rounded_panel(draw, box, fill, outline=None, radius=34):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=2 if outline else 1)

def render_card(page, card, cluster, path):
    dark, accent, light = theme(cluster.category)
    img = gradient_bg(dark, tuple(max(0,x-12) for x in dark))
    draw = ImageDraw.Draw(img, "RGBA")

    # Decorative editorial shapes
    draw.ellipse((760,-180,1240,300), fill=(*accent,55))
    draw.ellipse((-190,950,330,1470), fill=(*light,24))
    draw.arc((720,-70,1160,370), 20, 220, fill=(*light,140), width=4)

    # Top line / brand
    draw.text((66,60), BRAND_NAME, font=F(34,True), fill=(255,255,255,245))
    draw.text((879,68), f"{page:02d}/07", font=F(25), fill=(255,255,255,150))
    draw.rounded_rectangle((66,125,210,169), radius=20, fill=(*accent,255))
    draw.text((88,132), cluster.category, font=F(21,True), fill=(255,255,255,255))

    kicker = card.get("kicker","")
    title = card.get("title","")
    body = card.get("body","")
    layout = card.get("layout","story")

    if layout == "cover":
        draw.text((66,245), "WHY TRENDING", font=F(31,True), fill=(*light,255))
        y = multiline(draw,66,320,title,F(70,True),(255,255,255,255),900,22,5)
        y += 38
        multiline(draw,66,y,body,F(32),(255,255,255,190),860,14,4)

        # HOT score pill
        rounded_panel(draw,(66,1015,508,1168),(255,255,255,22),(255,255,255,32),34)
        draw.text((96,1047),"HOT SCORE",font=F(24,True),fill=(255,255,255,150))
        draw.text((96,1081),f"{cluster.score:.1f}",font=F(52,True),fill=(*light,255))
        draw.text((285,1095),"/ 100",font=F(25),fill=(255,255,255,135))

    elif layout == "number":
        draw.text((66,245), kicker, font=F(28,True), fill=(*light,255))
        rounded_panel(draw,(66,330,1014,930),(255,255,255,20),(255,255,255,38),42)
        multiline(draw,105,405,title,F(82,True),(255,255,255,255),830,20,4)
        multiline(draw,105,680,body,F(32),(255,255,255,190),830,16,6)

    elif layout == "score":
        draw.text((66,245), kicker, font=F(28,True), fill=(*light,255))
        multiline(draw,66,315,title,F(74,True),(255,255,255,255),900,20,3)
        y = 555
        total_max = {"검색급상승":30,"최신성":25,"언론반복":20,"출처다양성":10,"국내외교차":5,"콘텐츠적합":10}
        for name, val in cluster.score_detail.items():
            draw.text((66,y),name,font=F(24,True),fill=(255,255,255,205))
            mx = total_max.get(name,10)
            x1,x2 = 315, 948
            draw.rounded_rectangle((x1,y+7,x2,y+31), radius=12, fill=(255,255,255,28))
            w = int((x2-x1)*min(1,val/max(1,mx)))
            draw.rounded_rectangle((x1,y+7,x1+w,y+31), radius=12, fill=(*accent,235))
            draw.text((964,y),f"{val:g}",font=F(20,True),fill=(255,255,255,165),anchor="ra")
            y += 78
        multiline(draw,66,1080,body,F(26),(255,255,255,170),900,10,3)

    elif layout == "check":
        draw.text((66,245), kicker, font=F(28,True), fill=(*light,255))
        multiline(draw,66,320,title,F(62,True),(255,255,255,255),900,20,3)
        rounded_panel(draw,(66,555,1014,1000),(255,255,255,20),(255,255,255,40),38)
        multiline(draw,108,620,body,F(34),(255,255,255,210),820,22,7)
        if cluster.risk_level == "검수필수":
            draw.rounded_rectangle((66,1040,360,1102),radius=28,fill=(255,183,77,235))
            draw.text((96,1055),"⚠ 검수 필수 주제",font=F(24,True),fill=(30,30,30,255))

    elif layout == "end":
        draw.text((66,245), kicker, font=F(28,True), fill=(*light,255))
        multiline(draw,66,340,title,F(65,True),(255,255,255,255),900,22,5)
        draw.rounded_rectangle((66,880,1014,1050),radius=36,fill=(*accent,210))
        draw.text((110,922),"SAVE  ·  SHARE  ·  FOLLOW",font=F(34,True),fill=(255,255,255,255))
        multiline(draw,66,1110,body,F(28),(255,255,255,170),880,12,3)

    else:
        draw.text((66,245), kicker, font=F(28,True), fill=(*light,255))
        y = multiline(draw,66,325,title,F(61,True),(255,255,255,255),900,20,4)
        y += 52
        rounded_panel(draw,(66,y,1014,min(1085,y+470)),(255,255,255,20),(255,255,255,38),38)
        multiline(draw,108,y+60,body,F(34),(255,255,255,215),820,21,8)

    # Footer
    draw.text((66,1255),BRAND_FOOTER,font=F(22),fill=(255,255,255,110))
    draw.text((870,1255),BRAND_HANDLE,font=F(22,True),fill=(255,255,255,150))

    path.parent.mkdir(parents=True,exist_ok=True)
    img.save(path,"PNG",optimize=True)

def render_set(copy, cluster, outdir):
    outdir.mkdir(parents=True,exist_ok=True)
    result=[]
    for i,card in enumerate(copy["cards"],1):
        p=outdir/f"{i:02d}.png"
        render_card(i,card,cluster,p)
        result.append(str(p))
    return result
