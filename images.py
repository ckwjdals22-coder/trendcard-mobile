"""뉴스 카드에 쓸 사진을 찾는다.

우선순위 (IMAGE_MODE=news)
 1) RSS에 붙은 기사 사진
 2) 기사 페이지의 대표사진(og:image)
 3) 위키미디어 커먼즈 자유이용 사진 (라이선스·작가 표기)
IMAGE_MODE=free 이면 3)만 사용한다.
"""
from __future__ import annotations
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import html
import re

from PIL import Image

from collector import HEADERS, clean, upgrade_image_url
from config import WIKI_CONTACT
from models import Cluster

GOOD_W = 800             # 이 이상이면 바로 채택
MIN_W, MIN_H = 480, 300  # 더 좋은 게 없을 때 쓰는 하한선
MAX_BYTES = 15 * 1024 * 1024
MAX_DOWNLOADS = 6        # 뉴스 하나당 시도할 사진 수 (속도 제한)
# 위키미디어는 연락처가 담긴 User-Agent를 권장한다 (WIKI_CONTACT에 내 사이트/인스타 주소)
WIKI_UA = {"User-Agent": "TrendCardNews/1.0" + (f" ({WIKI_CONTACT})" if WIKI_CONTACT else " (news card generator)")}
FREE_LICENSES = ("cc0", "public domain", "pd", "cc by", "cc-by")

OG_PATTERNS = [
    r'<meta[^>]+property=["\']og:image(?::url)?["\'][^>]*content=["\']([^"\']+)',
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*property=["\']og:image(?::url)?["\']',
    r'<meta[^>]+name=["\']twitter:image(?::src)?["\'][^>]*content=["\']([^"\']+)',
]


@dataclass
class Photo:
    path: str
    credit: str          # 카드에 찍을 짧은 출처
    origin: str          # 사진 원본 주소
    kind: str            # news | free

    def to_dict(self):
        return self.__dict__.copy()


def _download(requests, url: str, headers=None) -> Image.Image | None:
    try:
        r = requests.get(url, headers=headers or HEADERS, timeout=12, stream=True)
        r.raise_for_status()
        data = r.raw.read(MAX_BYTES + 1, decode_content=True)
        if len(data) > MAX_BYTES:
            return None
        img = Image.open(BytesIO(data))
        img.load()
        if img.width < MIN_W or img.height < MIN_H:
            return None
        ratio = img.width / img.height
        if ratio > 3.0 or ratio < 0.45:      # 배너·로고 같은 극단 비율 제외
            return None
        return img.convert("RGB")
    except Exception:
        return None


def og_image(requests, page_url: str) -> str | None:
    try:
        r = requests.get(page_url, headers=HEADERS, timeout=10)
        if r.status_code >= 400:
            return None
        head = r.text[:400_000]
        for pat in OG_PATTERNS:
            m = re.search(pat, head, flags=re.I)
            if m:
                return upgrade_image_url(html.unescape(m.group(1)))
    except Exception:
        return None
    return None


def _looks_generic(url: str) -> bool:
    low = url.lower()
    return any(k in low for k in ("logo", "default", "placeholder", "fallback", "share-image", "og-default"))


def news_photo(requests, cluster: Cluster, max_articles: int = 5) -> tuple[Image.Image, str, str] | None:
    """충분히 큰 사진을 찾으면 바로 쓰고, 아니면 시도한 것 중 가장 큰 사진을 쓴다."""
    tried: set[str] = set()
    best = None
    candidates = [a for a in cluster.articles if not a.is_aggregator][:max_articles]
    for a in candidates:
        urls = list(a.images[:2])
        if not urls and a.link.startswith("http"):
            og = og_image(requests, a.link)
            if og:
                urls.append(og)
        for u in urls:
            if u in tried or _looks_generic(u) or len(tried) >= MAX_DOWNLOADS:
                continue
            tried.add(u)
            img = _download(requests, u)
            if img is None:
                continue
            found = (img, a.source.replace("Google Trends ", ""), u)
            if img.width >= GOOD_W:
                return found
            if best is None or img.width > best[0].width:
                best = found
    return best


def wiki_photo(requests, query: str) -> tuple[Image.Image, str, str] | None:
    query = re.sub(r"\s+", " ", query or "").strip()
    if not query:
        return None
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 12,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600,
    }
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", params=params, headers=WIKI_UA, timeout=12)
        if r.status_code != 200:
            return None
        pages = sorted((r.json().get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 99))
    except Exception:
        return None
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        if info.get("mime") not in ("image/jpeg", "image/png") or info.get("width", 0) < GOOD_W:
            continue
        meta = info.get("extmetadata", {})
        lic = clean(meta.get("LicenseShortName", {}).get("value", ""))
        if not lic or not any(k in lic.lower() for k in FREE_LICENSES):
            continue
        artist = clean(meta.get("Artist", {}).get("value", ""))[:40] or "Unknown"
        url = info.get("thumburl") or info.get("url")
        img = _download(requests, url, headers=WIKI_UA)
        if img is not None:
            return img, f"{artist} / Wikimedia Commons ({lic})", info.get("descriptionurl", url)
    return None


def english_keywords(cluster: Cluster, n: int = 4) -> str:
    from ranking import tokens
    en = [a for a in cluster.articles if a.lang == "en" and a.kind == "news"]
    if not en:
        return ""
    words = re.findall(r"[A-Z][a-zA-Z\-]+", en[0].title)      # 고유명사 위주
    words = [w for w in words if w.lower() not in {"the", "a", "an", "why", "how", "what", "inside"}]
    return " ".join(words[:n]) or " ".join(tokens(en[0].title)[:n])


def find_photo(cluster: Cluster, outpath: Path, mode: str = "news", query: str = "") -> Photo | None:
    if mode == "none":
        return None
    import requests

    found, kind = None, "news"
    if mode == "news":
        found = news_photo(requests, cluster)
    if found is None:
        kind = "free"
        for q in [query, english_keywords(cluster), cluster.title]:
            if q:
                found = wiki_photo(requests, q)
                if found:
                    break
    if found is None:
        return None
    img, credit, origin = found
    outpath.parent.mkdir(parents=True, exist_ok=True)
    if img.width > 2000:
        img = img.resize((2000, round(img.height * 2000 / img.width)), Image.LANCZOS)
    img.save(outpath, "JPEG", quality=92)
    return Photo(path=str(outpath), credit=credit, origin=origin, kind=kind)
