from __future__ import annotations
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import json
import re
import xml.etree.ElementTree as ET

from config import RSS_SOURCES, TREND_RSS
from models import Article

UA = "Mozilla/5.0 TrendCardV2/2.0"

def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", text).strip()

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def parse_dt(raw: str | None) -> str:
    if not raw:
        return now_iso()
    try:
        dt = parsedate_to_datetime(raw)
        if not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return now_iso()

def parse_volume(raw: str) -> int:
    s = (raw or "").upper().replace(",", "").replace("+", "").strip()
    m = re.search(r"([\d.]+)\s*([KMB]?)", s)
    if not m:
        return 0
    n = float(m.group(1))
    mult = {"":1, "K":1000, "M":1_000_000, "B":1_000_000_000}.get(m.group(2), 1)
    return int(n * mult)

def localname(tag: str) -> str:
    return tag.split("}")[-1].lower()

def child_text(elem, wanted: str) -> str:
    wanted = wanted.lower()
    for x in elem.iter():
        if localname(x.tag) == wanted:
            return clean(x.text or "")
    return ""

def collect_google_trends(requests, timeout=12) -> tuple[list[Article], list[str]]:
    items: list[Article] = []
    warnings: list[str] = []
    for source, url, region in TREND_RSS:
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for item in [x for x in root.iter() if localname(x.tag) == "item"][:40]:
                title = child_text(item, "title")
                traffic = child_text(item, "approx_traffic")
                pub = child_text(item, "pubdate")
                link = child_text(item, "link") or url

                related_news = []
                for x in item.iter():
                    if localname(x.tag) == "news_item_title" and x.text:
                        related_news.append(clean(x.text))
                summary = " / ".join(related_news[:3])

                if title:
                    items.append(Article(
                        title=title,
                        link=link,
                        source=source,
                        region=region,
                        published_at=parse_dt(pub),
                        summary=summary,
                        source_weight=1.15,
                        kind="trend",
                        trend_volume=parse_volume(traffic),
                        active=True,
                    ))
        except Exception as e:
            warnings.append(f"{source}: {type(e).__name__} - {e}")
    return items, warnings

def collect_news(requests, feedparser, limit_per_source=40, timeout=12) -> tuple[list[Article], list[str]]:
    out: list[Article] = []
    warnings: list[str] = []
    for source, url, region, weight in RSS_SOURCES:
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
            r.raise_for_status()
            feed = feedparser.parse(r.content)
            for entry in feed.entries[:limit_per_source]:
                title = clean(str(entry.get("title", "")))
                link = str(entry.get("link", "")).strip()
                if not title or not link:
                    continue
                outlet = source
                src = entry.get("source")
                if isinstance(src, dict) and src.get("title"):
                    outlet = clean(str(src.get("title")))
                elif source.startswith("Google News") and " - " in title:
                    possible = title.rsplit(" - ", 1)[-1].strip()
                    if 1 < len(possible) < 45:
                        outlet = possible

                pub = entry.get("published") or entry.get("updated") or ""
                summary = clean(str(entry.get("summary", entry.get("description", ""))))[:700]
                out.append(Article(
                    title=title,
                    link=link,
                    source=outlet,
                    region=region,
                    published_at=parse_dt(pub),
                    summary=summary,
                    source_weight=float(weight),
                    kind="news",
                ))
        except Exception as e:
            warnings.append(f"{source}: {type(e).__name__} - {e}")
    return out, warnings

def collect_live(max_retries=2) -> tuple[list[Article], list[str]]:
    try:
        import requests
        import feedparser
    except ImportError as e:
        return [], [f"필수 패키지 설치 필요: {e}"]

    all_items = []
    warnings = []
    for attempt in range(max_retries + 1):
        trends, w1 = collect_google_trends(requests)
        news, w2 = collect_news(requests, feedparser)
        all_items = trends + news
        warnings = w1 + w2
        if len(all_items) >= 10:
            break
    return all_items, warnings

def collect_sample() -> list[Article]:
    data = json.loads(r'''[
  {
    "title": "AI 에이전트",
    "link": "https://trends.google.com/sample-ai",
    "source": "Google Trends KR",
    "region": "KR",
    "published_at": "2026-09-08T00:30:00+00:00",
    "summary": "AI 에이전트 업무 자동화 관련 검색이 증가",
    "source_weight": 1.15,
    "kind": "trend",
    "trend_volume": 50000,
    "trend_change_pct": 1000.0,
    "active": true
  },
  {
    "title": "AI agents push deeper into everyday work automation",
    "link": "https://example.com/ai1",
    "source": "Sample Global Tech",
    "region": "GLOBAL",
    "published_at": "2026-09-08T00:10:00+00:00",
    "summary": "AI agents are increasingly being connected to workplace tools and repetitive workflows.",
    "source_weight": 1.0,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  },
  {
    "title": "AI 에이전트 업무 자동화 경쟁 확대",
    "link": "https://example.com/ai2",
    "source": "샘플경제",
    "region": "KR",
    "published_at": "2026-09-07T23:40:00+00:00",
    "summary": "기업용 AI 서비스가 단순 답변을 넘어 여러 업무 단계를 실행하는 기능을 강화하고 있다는 내용입니다.",
    "source_weight": 1.1,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  },
  {
    "title": "AI 에이전트 시대, 기업 소프트웨어 경쟁 재편",
    "link": "https://example.com/ai3",
    "source": "샘플테크",
    "region": "KR",
    "published_at": "2026-09-07T22:55:00+00:00",
    "summary": "기업 소프트웨어에서 AI 자동 실행 기능이 핵심 경쟁 요소로 떠오른다는 분석입니다.",
    "source_weight": 1.0,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  },
  {
    "title": "숏폼 검색",
    "link": "https://trends.google.com/sample-short",
    "source": "Google Trends KR",
    "region": "KR",
    "published_at": "2026-09-07T23:50:00+00:00",
    "summary": "숏폼 검색과 쇼핑 관련 검색 관심도 상승",
    "source_weight": 1.15,
    "kind": "trend",
    "trend_volume": 20000,
    "trend_change_pct": 500.0,
    "active": true
  },
  {
    "title": "숏폼 플랫폼 검색 기능 강화…상품 발견까지 확장",
    "link": "https://example.com/s1",
    "source": "샘플미디어",
    "region": "KR",
    "published_at": "2026-09-07T23:20:00+00:00",
    "summary": "짧은 영상 플랫폼이 영상 소비를 넘어 검색과 상품 탐색 기능을 강화하고 있습니다.",
    "source_weight": 1.0,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  },
  {
    "title": "Short video apps expand search and discovery features",
    "link": "https://example.com/s2",
    "source": "Sample Media US",
    "region": "GLOBAL",
    "published_at": "2026-09-07T22:15:00+00:00",
    "summary": "Short-form platforms are putting more emphasis on search and product discovery.",
    "source_weight": 1.0,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  },
  {
    "title": "모바일 게임 신작",
    "link": "https://trends.google.com/sample-game",
    "source": "Google Trends KR",
    "region": "KR",
    "published_at": "2026-09-07T22:35:00+00:00",
    "summary": "모바일 게임 신작 검색 증가",
    "source_weight": 1.15,
    "kind": "trend",
    "trend_volume": 10000,
    "trend_change_pct": 300.0,
    "active": true
  },
  {
    "title": "모바일 게임 신작, 짧은 세션과 반복 성장 구조 주목",
    "link": "https://example.com/g1",
    "source": "샘플게임",
    "region": "KR",
    "published_at": "2026-09-07T21:55:00+00:00",
    "summary": "짧은 플레이와 반복 성장을 결합한 신작 게임이 관심을 받고 있다는 샘플 기사입니다.",
    "source_weight": 1.0,
    "kind": "news",
    "trend_volume": 0,
    "trend_change_pct": 0.0,
    "active": false
  }
]''')
    return [Article.from_dict(x) for x in data]
