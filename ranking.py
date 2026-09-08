from __future__ import annotations
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib, math, re

from config import HIGH_RISK_WORDS
from models import Article, TrendCluster

STOP = {
    "속보","단독","종합","영상","사진","the","a","an","and","or","of","to","in","on","for","with",
    "from","new","says","as","at","by","is","are","this","that","after","over"
}

CATEGORY_RULES = {
    "AI·테크": ["ai","인공지능","챗gpt","openai","구글","애플","삼성","반도체","로봇","테크","software","iphone","android"],
    "경제": ["경제","금리","은행","증시","주가","환율","부동산","물가","고용","stock","market","economy","rate"],
    "게임": ["게임","스팀","플레이스테이션","닌텐도","xbox","game","gaming"],
    "스포츠": ["축구","야구","농구","배구","골프","월드컵","mlb","nba","football","soccer"],
    "연예·문화": ["가수","배우","드라마","영화","예능","아이돌","music","movie","actor","singer"],
}

def normalize(s: str) -> str:
    s = re.sub(r"\[[^\]]+\]|\([^\)]+\)", " ", s)
    s = re.sub(r"\s+-\s+[^-]{1,45}$", " ", s)
    s = re.sub(r"[^\w가-힣 ]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()

def toks(s: str) -> set[str]:
    return {x for x in normalize(s).split() if len(x) >= 2 and x not in STOP}

def sim(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    sa, sb = toks(a), toks(b)
    jac = len(sa & sb) / max(1, len(sa | sb))
    seq = SequenceMatcher(None, na, nb).ratio()
    # Google Trend의 짧은 검색어가 기사 제목 안에 그대로 들어간 경우 강하게 연결
    contains = 0.80 if (len(na) >= 2 and (na in nb or nb in na)) else 0
    return max(jac, seq * 0.80, contains)

def age_h(a: Article, now: datetime) -> float:
    return max(0.0, (now - a.published_dt.astimezone(timezone.utc)).total_seconds()/3600)

def category_of(title: str) -> str:
    n = normalize(title)
    best = ("종합", 0)
    for cat, words in CATEGORY_RULES.items():
        c = sum(1 for w in words if w.lower() in n)
        if c > best[1]:
            best = (cat, c)
    return best[0]

def risk_of(title: str) -> str:
    n = normalize(title)
    return "검수필수" if any(w.lower() in n for w in HIGH_RISK_WORDS) else "일반"

def score_group(items: list[Article], now: datetime):
    news = [a for a in items if a.kind == "news"]
    trends = [a for a in items if a.kind == "trend"]

    newest = min([age_h(a, now) for a in items] or [999])
    freshness = 25.0 * math.exp(-newest / 11.0)

    max_vol = max([a.trend_volume for a in trends] or [0])
    if max_vol:
        # 1천 검색 ≈ 10점, 1만 ≈ 20점, 10만+ ≈ 30점
        search_buzz = min(30.0, 10.0 + 10.0 * max(0.0, math.log10(max_vol / 1000)))
    else:
        search_buzz = 0.0

    news_count = len(news)
    repetition = min(20.0, 4.0 + news_count * 4.0) if news_count else 0.0

    unique_news_sources = len({a.source for a in news})
    diversity = min(10.0, unique_news_sources * 3.0)

    regions = {a.region for a in items}
    cross = 5.0 if len(regions) >= 2 else 0.0

    # 카드뉴스화 적합도: 검색 트렌드+복수 기사이면 높음.
    fit = 3.0
    if trends: fit += 3.0
    if news_count >= 2: fit += 2.0
    if unique_news_sources >= 2: fit += 2.0
    fit = min(10.0, fit)

    total = min(100.0, freshness + search_buzz + repetition + diversity + cross + fit)
    return round(total, 1), {
        "검색급상승": round(search_buzz,1),
        "최신성": round(freshness,1),
        "언론반복": round(repetition,1),
        "출처다양성": round(diversity,1),
        "국내외교차": round(cross,1),
        "콘텐츠적합": round(fit,1),
    }

def cluster_and_rank(articles: list[Article], threshold=0.47) -> list[TrendCluster]:
    now = datetime.now(timezone.utc)
    groups: list[list[Article]] = []

    # 트렌드 신호를 먼저 그룹의 씨앗으로 사용
    ordered = sorted(articles, key=lambda a: (a.kind != "trend", -a.trend_volume, age_h(a, now)))
    for a in ordered:
        best_i, best_s = None, 0.0
        for i, g in enumerate(groups):
            s = max((sim(a.title, x.title) for x in g[:7]), default=0.0)
            if s > best_s:
                best_i, best_s = i, s
        if best_i is not None and best_s >= threshold:
            groups[best_i].append(a)
        else:
            groups.append([a])

    out = []
    for g in groups:
        score, detail = score_group(g, now)
        trend_items = [a for a in g if a.kind == "trend"]
        news_items = [a for a in g if a.kind == "news"]
        if trend_items:
            canonical = max(trend_items, key=lambda x: x.trend_volume)
        elif news_items:
            canonical = max(news_items, key=lambda x: (x.source_weight, -age_h(x, now)))
        else:
            canonical = g[0]

        cid = hashlib.sha1("|".join(sorted(a.link + a.title for a in g)).encode()).hexdigest()[:10]
        out.append(TrendCluster(
            cluster_id=cid,
            title=canonical.title,
            articles=g,
            score=score,
            score_detail=detail,
            category=category_of(canonical.title),
            risk_level=risk_of(canonical.title),
        ))

    # 기사 하나뿐이고 검색트렌드 신호도 없는 약한 후보는 후순위로 자연스럽게 밀림
    return sorted(out, key=lambda x: (x.score, len(x.articles)), reverse=True)
