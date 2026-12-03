"""같은 사건을 다룬 기사끼리 묶고, '전 세계적으로 얼마나 뜨거운지' 점수를 매긴다.

핵심 신호
- 보도 확산: 서로 다른 언론사가 몇 곳이나 같은 사건을 다루는가 (가장 중요)
- 최신성: 가장 최근 기사가 몇 시간 전인가
- 검색 급상승: 여러 나라 구글 트렌드 검색어와 겹치는가
- 편집 선정: 구글뉴스 '세계' 주요 기사에 올라왔는가
- 사진: 카드에 쓸 사진을 구할 수 있는가
"""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timezone
import hashlib
import math
import re

from config import HIGH_RISK_WORDS
from models import Article, Cluster

EN_STOP = set("""
a an the and or but of to in on for with from by at as is are was were be been being this that these those
it its into over after before about amid against says say said new will would could may might can not no
than then more most up down out off his her their they them he she we you our your who what when where why how
news live latest update updates report reports video watch photos analysis opinion just also first two one
""".split())
KO_STOP = {"속보", "단독", "종합", "영상", "사진", "포토", "뉴스", "현장영상", "뉴스UP", "오늘", "이유"}

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("분쟁·안보", ["war", "strike", "missile", "drone", "military", "troops", "army", "nato", "ceasefire", "attack",
                "invasion", "gaza", "hamas", "hezbollah", "kyiv", "전쟁", "공습", "미사일", "드론", "군사", "휴전", "나토", "병력"]),
    ("재난·사고", ["earthquake", "flood", "storm", "hurricane", "typhoon", "wildfire", "fire", "crash", "disaster",
                "killed", "dead", "volcano", "지진", "홍수", "폭우", "태풍", "산불", "화재", "추락", "사고", "참사", "폭설"]),
    ("경제", ["economy", "market", "stocks", "inflation", "tariff", "trade", "bank", "oil", "price", "gdp", "rate",
             "경제", "증시", "관세", "무역", "환율", "금리", "물가", "유가", "수출"]),
    ("테크", ["ai", "tech", "apple", "google", "microsoft", "openai", "nvidia", "chip", "robot", "space", "nasa",
             "spacex", "인공지능", "반도체", "로봇", "우주", "테크", "애플", "구글"]),
    ("과학·환경", ["climate", "science", "study", "species", "environment", "ebola", "virus", "outbreak", "health",
               "기후", "과학", "연구", "환경", "에볼라", "바이러스", "감염", "질병"]),
    ("스포츠", ["football", "soccer", "nba", "olympic", "world cup", "tennis", "f1", "cricket",
             "축구", "야구", "농구", "올림픽", "월드컵", "테니스"]),
    ("문화·연예", ["film", "movie", "music", "singer", "actor", "celebrity", "award", "festival",
               "영화", "음악", "가수", "배우", "시상식", "축제"]),
    ("국제정치", ["president", "prime minister", "election", "government", "minister", "summit", "parliament",
              "trump", "putin", "xi", "talks", "sanction", "대통령", "총리", "선거", "정부", "정상", "의회",
              "트럼프", "푸틴", "시진핑", "김정은", "회담", "제재", "외교"]),
]

HANGUL = re.compile(r"[가-힣]+")
WORD = re.compile(r"[a-z][a-z0-9'\-]+|\d+[a-z]*")


def normalize_title(s: str) -> str:
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tokens(text: str) -> list[str]:
    """영어는 단어(복수형 정리), 한글은 2글자 조각으로 쪼갠다. 조사가 붙어도 겹치도록."""
    text = normalize_title(text).lower()
    out: list[str] = []
    for w in WORD.findall(text):
        w = w.strip("'-").removesuffix("'s")
        if w.endswith("ies") and len(w) > 4:
            w = w[:-3] + "y"
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
            w = w[:-1]
        if len(w) >= 2 and w not in EN_STOP:
            out.append(w)
    for h in HANGUL.findall(text):
        if h in KO_STOP:
            continue
        if len(h) <= 2:
            out.append(h)
        else:
            out.extend(h[i:i + 2] for i in range(len(h) - 1))
    return out


def doc_text(a: Article) -> str:
    # 제목을 두 번 넣어 제목 비중을 키운다
    return f"{a.title} {a.title} {a.summary[:220]}"


class Vectorizer:
    def __init__(self, docs: list[list[str]]):
        df = Counter(t for d in docs for t in set(d))
        n = max(1, len(docs))
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1.0 for t, c in df.items()}

    def vec(self, toks: list[str]) -> dict[str, float]:
        tf = Counter(toks)
        v = {t: (1 + math.log(c)) * self.idf.get(t, 1.0) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def age_hours(a: Article, now: datetime) -> float:
    return max(0.0, (now - a.published_dt).total_seconds() / 3600)


def category_of(text: str) -> str:
    low = " " + text.lower() + " "
    best, best_n = "국제", 0
    for cat, words in CATEGORY_RULES:
        n = 0
        for w in words:
            if HANGUL.match(w):
                n += w in low
            else:
                n += re.search(rf"\b{re.escape(w)}", low) is not None
        if n > best_n:
            best, best_n = cat, n
    return best


def is_sensitive(text: str) -> bool:
    low = text.lower()
    return any((w in low) if HANGUL.match(w) else re.search(rf"\b{w}", low) for w in HIGH_RISK_WORDS)


def _trend_match(trend: Article, title_tokens: list[set[str]]) -> bool:
    """검색어의 모든 단어가 기사 제목에 들어 있어야 매칭.
    한 단어짜리 검색어(예: 'test')는 우연히 겹치기 쉬워 제목 2개 이상에서 나와야 인정."""
    tt = tokens(trend.title)
    if not tt:
        return False
    hits = sum(1 for ts in title_tokens if all(t in ts for t in tt))
    return hits >= (1 if len(tt) >= 2 else 2)


def score_cluster(items: list[Article], trends: list[Article], now: datetime):
    news = [a for a in items if a.kind == "news"]
    outlets = {a.source for a in news}
    related = max([a.related_count for a in news] or [0])
    eff = len(outlets) + 0.6 * max(0, related - 1)
    coverage = min(40.0, 14.0 * math.log2(1 + eff))

    newest = min([age_hours(a, now) for a in news] or [48])
    freshness = 20.0 * math.exp(-newest / 12.0)

    title_tokens = [set(tokens(a.title)) for a in news]
    matched = [t for t in trends if _trend_match(t, title_tokens)]
    if matched:
        geos = set(g for t in matched for g in t.trend_geos)
        vol = sum(t.trend_volume for t in matched)
        buzz = min(20.0, 6.0 * len(geos) + 4.0 * math.log10(1 + vol / 1000))
    else:
        buzz = 0.0

    editor = 5.0 if any(a.is_aggregator for a in news) else 0.0
    photo = 5.0 if any(a.images or not a.is_aggregator for a in news) else 0.0
    quality = 10.0 * min(1.0, max([a.source_weight for a in news] or [1.0]) - 0.2)

    total = min(100.0, coverage + freshness + buzz + editor + photo + quality)
    detail = {
        "보도확산": round(coverage, 1),
        "최신성": round(freshness, 1),
        "검색급상승": round(buzz, 1),
        "편집선정": editor,
        "사진": photo,
        "출처신뢰": round(quality, 1),
    }
    return round(total, 1), detail, matched


def _cluster_lang(articles: list[Article], vz: Vectorizer, threshold: float) -> list[list[Article]]:
    now = datetime.now(timezone.utc)
    ordered = sorted(articles, key=lambda a: (-a.source_weight, age_hours(a, now)))
    groups: list[list[Article]] = []
    centroids: list[dict[str, float]] = []
    for a in ordered:
        v = vz.vec(tokens(doc_text(a)))
        best_i, best_s = -1, 0.0
        for i, c in enumerate(centroids):
            s = cosine(v, c)
            if s > best_s:
                best_i, best_s = i, s
        if best_i >= 0 and best_s >= threshold:
            groups[best_i].append(a)
            # 묶음의 중심을 갱신(평균)
            c = centroids[best_i]
            k = len(groups[best_i])
            merged = {t: c.get(t, 0) * (k - 1) / k + v.get(t, 0) / k for t in set(c) | set(v)}
            norm = math.sqrt(sum(x * x for x in merged.values())) or 1.0
            centroids[best_i] = {t: x / norm for t, x in merged.items()}
        else:
            groups.append([a])
            centroids.append(v)
    return groups


def cluster_and_rank(news: list[Article], trends: list[Article], threshold: float = 0.18) -> list[Cluster]:
    now = datetime.now(timezone.utc)
    out: list[Cluster] = []
    for lang in ("en", "ko"):
        items = [a for a in news if a.lang == lang]
        if not items:
            continue
        vz = Vectorizer([tokens(doc_text(a)) for a in items])
        for g in _cluster_lang(items, vz, threshold):
            score, detail, matched = score_cluster(g, trends, now)
            direct = [a for a in g if not a.is_aggregator] or g
            canonical = max(direct, key=lambda a: (a.source_weight, -age_hours(a, now)))
            text = " ".join(a.title + " " + a.summary[:150] for a in g[:6])
            cid = hashlib.sha1("|".join(sorted(a.link for a in g)).encode()).hexdigest()[:10]
            out.append(Cluster(
                cluster_id=cid,
                title=normalize_title(canonical.title),
                lang=lang,
                articles=sorted(g, key=lambda a: (a.is_aggregator, -a.source_weight)) + matched,
                score=score,
                score_detail=detail,
                category=category_of(text),
                sensitive=is_sensitive(text),
            ))
    return sorted(out, key=lambda c: (c.score, len(c.articles)), reverse=True)


def cluster_similarity(a: Cluster, b: Cluster) -> float:
    ta = Counter(t for x in a.articles[:5] for t in tokens(x.title))
    tb = Counter(t for x in b.articles[:5] for t in tokens(x.title))
    if not ta or not tb:
        return 0.0
    inter = sum((ta & tb).values())
    return inter / max(1, min(sum(ta.values()), sum(tb.values())))


def pick_diverse(clusters: list[Cluster], n: int, max_overlap: float = 0.35,
                 exclude_ids: set[str] | None = None, max_per_category: int = 2) -> list[Cluster]:
    """비슷한 사건이 두 번 뽑히지 않고, 한 분야로 쏠리지 않게 상위권에서 골고루 고른다."""
    exclude_ids = exclude_ids or set()
    picked: list[Cluster] = []
    per_cat: Counter = Counter()
    for c in clusters:
        if c.cluster_id in exclude_ids:
            continue
        if per_cat[c.category] >= max_per_category:
            continue
        if any(cluster_similarity(c, p) > max_overlap for p in picked):
            continue
        picked.append(c)
        per_cat[c.category] += 1
        if len(picked) >= n:
            break
    return picked
