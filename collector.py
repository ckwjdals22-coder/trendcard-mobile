"""전 세계 뉴스 RSS + 여러 나라 구글 트렌드를 모은다."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import re
import xml.etree.ElementTree as ET

from config import WORLD_FEEDS, TREND_GEOS
from models import Article

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9,ko;q=0.8"}


def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_dt(raw: str | None) -> str:
    if not raw:
        return now_iso()
    try:
        dt = parsedate_to_datetime(raw)
    except Exception:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            return now_iso()
    if not dt.tzinfo:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def parse_volume(raw: str) -> int:
    s = (raw or "").upper().replace(",", "").replace("+", "").strip()
    m = re.search(r"([\d.]+)\s*([KMB]?)", s)
    if not m:
        return 0
    mult = {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[m.group(2)]
    return int(float(m.group(1)) * mult)


def upgrade_image_url(url: str) -> str:
    """RSS 썸네일은 작은 경우가 많아 같은 사진의 큰 버전 주소로 바꾼다."""
    url = html.unescape(url or "").strip()
    url = re.sub(r"(ichef\.bbci\.co\.uk/ace/(?:standard|branded_news))/\d+/", r"\1/1024/", url)
    url = url.replace("/ace/branded_news/", "/ace/standard/")   # BBC 로고 박힌 버전 대신 원본
    url = re.sub(r"(img\d?\.yna\.co\.kr/.+_i_)P\d(\.jpg)", r"\1P4\2", url)
    url = re.sub(r"/w:\d+/", "/w:1280/", url)                   # France 24
    return url


def entry_images(entry) -> list[str]:
    urls: list[str] = []
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            u = m.get("url")
            medium = (m.get("medium") or m.get("type") or "image").lower()
            if u and ("image" in medium or u.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp"))):
                urls.append(upgrade_image_url(u))
    for enc in entry.get("enclosures") or []:
        if "image" in (enc.get("type") or "image") and enc.get("href"):
            urls.append(upgrade_image_url(enc["href"]))
    out: list[str] = []
    for u in urls:
        if u not in out:
            out.append(u)
    return out


def _fetch(requests, url: str, timeout: int = 12) -> bytes:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.content


def _parse_feed(requests, feedparser, source, url, lang, weight, limit=40):
    feed = feedparser.parse(_fetch(requests, url))
    out: list[Article] = []
    is_gnews = "news.google.com" in url
    for e in feed.entries[:limit]:
        title = clean(str(e.get("title", "")))
        link = str(e.get("link", "")).strip()
        if not title or not link:
            continue
        outlet = source
        raw_summary = str(e.get("summary", e.get("description", "")))
        related = 0
        if is_gnews:
            # "제목 - 언론사" 형태. 실제 언론사 이름을 출처로 쓴다.
            if " - " in title:
                head, tail = title.rsplit(" - ", 1)
                if 1 < len(tail) < 45:
                    title, outlet = head.strip(), tail.strip()
            src = e.get("source")
            if isinstance(src, dict) and src.get("title"):
                outlet = clean(str(src["title"]))
            outlet = re.sub(r"^the\s+", "", outlet, flags=re.I)
            related = raw_summary.count("<li>")
            # 설명란은 '관련 기사 목록'이라 다른 매체 헤드라인을 근거로 남긴다
            heads = [clean(x) for x in re.findall(r"<a [^>]*>(.*?)</a>", raw_summary)]
            summary = " / ".join(h for h in heads[1:4] if h)
        else:
            summary = clean(raw_summary)
            # "(서울=연합뉴스) 홍길동 기자 = " 같은 바이라인 제거
            summary = re.sub(r"^\([^)]{0,30}=[^)]{0,20}\)[^=]{0,60}=\s*", "", summary)
        out.append(Article(
            title=title,
            link=link,
            source=outlet,
            published_at=parse_dt(e.get("published") or e.get("updated")),
            lang=lang,
            summary=summary[:600],
            source_weight=weight,
            images=entry_images(e),
            related_count=related,
        ))
    return out


def _localname(tag: str) -> str:
    return tag.split("}")[-1].lower()


def _parse_trends(requests, geo: str) -> list[Article]:
    root = ET.fromstring(_fetch(requests, f"https://trends.google.com/trending/rss?geo={geo}"))
    out: list[Article] = []
    for item in [x for x in root.iter() if _localname(x.tag) == "item"][:30]:
        fields = {_localname(c.tag): clean(c.text or "") for c in item}
        title = fields.get("title", "")
        if not title:
            continue
        news_titles, news_urls = [], []
        for n in item.iter():
            name = _localname(n.tag)
            if name == "news_item_title" and n.text:
                news_titles.append(clean(n.text))
            elif name == "news_item_url" and n.text:
                news_urls.append(n.text.strip())
        out.append(Article(
            title=title,
            link=news_urls[0] if news_urls else f"https://trends.google.com/trending?geo={geo}",
            source=f"Google Trends {geo}",
            published_at=parse_dt(fields.get("pubdate")),
            lang="ko" if geo == "KR" else "en",
            summary=" / ".join(news_titles[:3]),
            kind="trend",
            trend_volume=parse_volume(fields.get("approx_traffic", "")),
            trend_geos=[geo],
        ))
    return out


def merge_trends(items: list[Article]) -> list[Article]:
    """같은 검색어가 여러 나라에서 동시에 뜨면 하나로 합친다."""
    merged: dict[str, Article] = {}
    for a in items:
        key = a.title.lower().strip()
        if key in merged:
            m = merged[key]
            m.trend_volume += a.trend_volume
            m.trend_geos = sorted(set(m.trend_geos) | set(a.trend_geos))
            if not m.summary:
                m.summary = a.summary
        else:
            merged[key] = a
    return list(merged.values())


def collect_live() -> tuple[list[Article], list[Article], list[str]]:
    """(뉴스 기사, 검색 트렌드, 경고 메시지)를 돌려준다."""
    try:
        import requests
        import feedparser
    except ImportError as e:
        return [], [], [f"필수 패키지 설치 필요: {e}"]

    warnings: list[str] = []
    news: list[Article] = []
    trends: list[Article] = []

    with ThreadPoolExecutor(max_workers=10) as ex:
        feed_jobs = {
            ex.submit(_parse_feed, requests, feedparser, *spec): spec[0] for spec in WORLD_FEEDS
        }
        trend_jobs = {ex.submit(_parse_trends, requests, geo): geo for geo in TREND_GEOS}
        for fut, name in feed_jobs.items():
            try:
                news.extend(fut.result())
            except Exception as e:
                warnings.append(f"{name}: {type(e).__name__}")
        for fut, geo in trend_jobs.items():
            try:
                trends.extend(fut.result())
            except Exception as e:
                warnings.append(f"Google Trends {geo}: {type(e).__name__}")

    seen, uniq = set(), []
    for a in news:
        if a.link not in seen:
            seen.add(a.link)
            uniq.append(a)
    return uniq, merge_trends(trends), warnings
