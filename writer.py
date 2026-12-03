"""카드뉴스 원고 작성.

- OpenAI 키가 있으면: 해외 기사까지 후보로 넣고, AI 편집장이 겹치지 않는 N개를 골라
  한국어 헤드라인·3줄 요약·캡션을 쓴다 (수집된 근거만 사용).
- 키가 없으면: 한국어 기사(연합뉴스·구글뉴스 세계)만으로 규칙 기반 원고를 만든다.
"""
from __future__ import annotations
from datetime import datetime
import json
import re
from zoneinfo import ZoneInfo

from config import OPENAI_API_KEY, OPENAI_MODEL, BRAND_NAME, BRAND_HANDLE
from models import Cluster

KST = ZoneInfo("Asia/Seoul")
CATEGORIES = ["국제정치", "분쟁·안보", "경제", "테크", "과학·환경", "재난·사고", "사회", "스포츠", "문화·연예", "국제"]
WEEKDAY = "월화수목금토일"


def date_label(now: datetime | None = None) -> str:
    now = now or datetime.now(KST)
    return f"{now:%Y.%m.%d} ({WEEKDAY[now.weekday()]})"


def trim(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def parse_json(s: str) -> dict:
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s.strip())
    i, j = s.find("{"), s.rfind("}")
    return json.loads(s[i:j + 1])


def _sources(cluster: Cluster, k: int = 3) -> list[str]:
    return cluster.outlets[:k]


# ─────────────────────────── 규칙 기반 (AI 없음) ───────────────────────────

def _sentences(text: str) -> list[str]:
    """완결된 문장(…다.)만 뽑는다. RSS 요약은 중간에 잘린 경우가 많다."""
    text = re.sub(r"\s+", " ", text or "").strip()
    out = []
    for p in re.split(r"(?<=다)\.\s*", text):
        p = p.strip()
        if 10 <= len(p) <= 60 and p.endswith("다") and "…" not in p and "..." not in p:
            out.append(p)
    return out


def _similar(a: str, b: str) -> bool:
    from ranking import tokens
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) > 0.6


def fallback_story(cluster: Cluster) -> dict:
    """AI 없이: 같은 사건을 다룬 다른 매체 헤드라인 + 완결된 요약 문장으로 3줄을 만든다."""
    candidates: list[str] = []
    for a in cluster.articles:
        if a.kind != "news":
            continue
        if a.title != cluster.title:
            candidates.append(a.title)
        if a.is_aggregator and a.summary:
            candidates += [re.sub(r"\s+-\s+[^-]{1,30}$", "", h).strip() for h in a.summary.split(" / ")]
    for a in cluster.articles:
        if a.kind == "news" and not a.is_aggregator:
            candidates += _sentences(a.summary)
    points: list[str] = []
    for c in candidates:
        c = re.sub(r"\[[^\]]*\]|\((종합|속보|단독|1보|2보)[^)]*\)", "", c).strip()
        if not c or len(c) > 60 or _similar(c, cluster.title) or any(_similar(c, p) for p in points):
            continue
        points.append(trim(c, 48))
        if len(points) == 3:
            break
    if not points:
        points = ["자세한 내용은 출처 기사에서 확인하세요."]
    return {
        "cluster_id": cluster.cluster_id,
        "headline": trim(cluster.title, 44),
        "points": points,
        "why": "",
        "category": cluster.category,
        "region": "",
        "image_query": "",
    }


def fallback_digest(clusters: list[Cluster]) -> dict:
    stories = [fallback_story(c) for c in clusters]
    return finalize({
        "cover_title": "오늘 세계가 주목한 뉴스",
        "cover_sub": f"지금 꼭 알아야 할 {len(stories)}가지",
        "stories": stories,
        "caption_intro": "🌍 오늘 세계가 주목한 뉴스, 한 번에 정리했어요.",
        "hashtags": [],
    }, clusters, ai_used=False)


# ─────────────────────────────── AI 편집장 ───────────────────────────────

def _evidence(c: Cluster) -> dict:
    return {
        "id": c.cluster_id,
        "auto_category": c.category,
        "hot_score": c.score,
        "outlets": c.outlets[:8],
        "articles": [
            {
                "source": a.source,
                "title": a.title,
                "summary": a.summary[:300],
                "published": a.published_at[:16],
            }
            for a in c.articles[:6] if a.kind == "news"
        ],
        "search_trends": [
            {"keyword": a.title, "countries": a.trend_geos} for a in c.articles if a.kind == "trend"
        ][:3],
    }


def build_prompt(candidates: list[Cluster], n: int) -> str:
    evidence = [_evidence(c) for c in candidates]
    return f"""너는 한국 인스타그램 '세계 핫뉴스' 카드뉴스 계정의 편집장이다.
아래 후보 묶음(cluster)은 BBC·NYT·알자지라·연합뉴스 등 RSS에서 같은 사건끼리 묶은 것이다.

[할 일]
1) 후보 중 '전 세계적으로 가장 화제인' 뉴스 {n}개를 고른다.
   - 여러 언론이 동시에 다룬 것(outlets 수, hot_score)을 우선한다.
   - 같은 사건이 영어·한국어 묶음으로 중복될 수 있다. 같은 사건은 하나만 고른다.
   - 같은 전쟁·분쟁 관련 소식은 최대 2개. 지역·분야가 골고루 섞이게 한다.
   - 정치·전쟁만 있지 않도록, 후보에 있다면 테크·과학·경제·문화 소식도 1개 이상 넣는다.
   - 화제성 순서대로 나열한다.
2) 각 뉴스를 한국어 카드 원고로 쓴다.

[원칙 — 반드시 지킬 것]
- 아래 근거(articles)에 있는 내용만 쓴다. 외부 지식·추측·숫자 창작 금지.
- 매체마다 숫자가 다르면 '최소' 표현을 쓰거나 출처를 밝힌다.
- 주장·발언은 "~라고 밝혔다/주장했다"처럼 누가 말했는지 드러낸다.
- 자연스러운 한국어. 번역투·과장·낚시 금지. 사망·재난 소식은 담담하게.
- 외국 인명·지명은 국내 언론 표기(예: 젤렌스키, 네타냐후, 키이우)를 따른다.
- 한자 약어(美·中·北 등)와 이모지는 카드에 쓰지 않는다. 한글로 쓴다 (캡션 첫 줄 이모지 1개만 예외).

[분량]
- headline: 26자 이내, 핵심이 바로 보이게
- points: 정확히 3개, 각 42자 이내, 명사형/짧은 문장 (예: "독일 대사관 등 외교공관도 피해")
- why: "왜 중요?"에 대한 답 한 줄, 45자 이내
- region: 사건 무대 국가/지역 한국어 짧게 (예: "우크라이나", "중동", "미국")
- category: {", ".join(CATEGORIES)} 중 하나
- image_query: 자유이용 사진 검색용 영어 키워드 2~4개 (인물명·장소명 위주)
- cover_title: 표지 제목 18자 이내 (가장 큰 뉴스를 살린 문구)
- cover_sub: 표지 부제 24자 이내
- caption_intro: 인스타 캡션 첫 줄, 이모지 1개 포함, 40자 이내
- hashtags: 한국어/영어 해시태그 12개 (#포함)

[후보]
{json.dumps(evidence, ensure_ascii=False)}

JSON 하나만 출력:
{{
 "cover_title": "...",
 "cover_sub": "...",
 "caption_intro": "...",
 "stories": [
   {{"cluster_id": "후보 id", "headline": "...", "points": ["...", "...", "..."], "why": "...",
     "region": "...", "category": "...", "image_query": "..."}}
 ],
 "hashtags": ["#...", "..."]
}}"""


def ai_digest(candidates: list[Cluster], n: int) -> dict:
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_API_KEY)
    r = client.responses.create(model=OPENAI_MODEL, input=build_prompt(candidates, n))
    data = parse_json(r.output_text)

    by_id = {c.cluster_id: c for c in candidates}
    stories, chosen = [], []
    for s in data.get("stories", []):
        cid = str(s.get("cluster_id", ""))
        if cid not in by_id or cid in [c.cluster_id for c in chosen]:
            continue
        pts = [trim(p, 48) for p in (s.get("points") or []) if str(p).strip()][:3]
        if not s.get("headline") or not pts:
            continue
        cat = s.get("category") if s.get("category") in CATEGORIES else by_id[cid].category
        stories.append({
            "cluster_id": cid,
            "headline": trim(s["headline"], 34),
            "points": pts,
            "why": trim(s.get("why", ""), 52),
            "category": cat,
            "region": trim(s.get("region", ""), 10),
            "image_query": trim(s.get("image_query", ""), 60),
        })
        chosen.append(by_id[cid])
        if len(stories) >= n:
            break
    if not stories:
        raise ValueError("AI가 고른 뉴스가 없습니다")
    data["stories"] = stories
    return finalize(data, chosen, ai_used=True)


# ─────────────────────────────── 마무리 ───────────────────────────────

def build_caption(intro: str, stories: list[dict], clusters: list[Cluster], hashtags: list[str],
                  translated: bool = True) -> str:
    nums = "①②③④⑤⑥⑦⑧⑨⑩"
    lines = [intro.strip(), ""]
    for i, s in enumerate(stories):
        lines.append(f"{nums[i]} {s['headline']}")
        lines.append(f"   → {s['points'][0]}")
    outlets: list[str] = []
    for c in clusters:
        for o in c.outlets[:3]:
            if o not in outlets:
                outlets.append(o)
    lines += [
        "",
        f"📰 출처: {', '.join(outlets[:10])}",
        "※ " + ("해외 보도를 요약·번역한" if translated else "국내외 보도를 요약한") + " 내용입니다. 자세한 내용은 원문을 확인하세요.",
        "",
        f"매일 세계 뉴스를 카드로 정리합니다 👉 {BRAND_HANDLE}",
        "",
        " ".join(hashtags),
    ]
    caption = "\n".join(lines)
    return caption[:2150]


def finalize(data: dict, clusters: list[Cluster], ai_used: bool) -> dict:
    base_tags = ["#세계뉴스", "#해외뉴스", "#오늘의뉴스", "#카드뉴스", "#뉴스요약", "#국제뉴스", f"#{BRAND_NAME.replace(' ', '')}"]
    tags: list[str] = []
    for t in base_tags + list(data.get("hashtags") or []):
        t = "#" + str(t).lstrip("#").replace(" ", "")
        if len(t) > 1 and t not in tags:
            tags.append(t)
    tags = tags[:20]

    stories = data["stories"]
    for s, c in zip(stories, clusters):
        s["sources"] = _sources(c)
        s["links"] = [a.link for a in c.articles if a.kind == "news"][:5]
        s["sensitive"] = c.sensitive
        s["score"] = c.score

    intro = data.get("caption_intro") or "🌍 오늘 세계가 주목한 뉴스"
    return {
        "date_label": date_label(),
        "cover_title": trim(data.get("cover_title") or "오늘 세계가 주목한 뉴스", 24),
        "cover_sub": trim(data.get("cover_sub") or f"꼭 알아야 할 {len(stories)}가지", 30),
        "stories": stories,
        "caption": build_caption(intro, stories, clusters, tags, translated=ai_used),
        "hashtags": tags,
        "ai_used": ai_used,
    }


def write_digest(all_clusters: list[Cluster], n: int, exclude_ids: set[str] | None = None) -> tuple[dict, list[Cluster], list[str]]:
    """(원고, 선택된 묶음, 경고)를 돌려준다."""
    from ranking import pick_diverse
    warnings: list[str] = []
    if OPENAI_API_KEY:
        candidates = pick_diverse(all_clusters, n * 3, max_overlap=0.6, exclude_ids=exclude_ids, max_per_category=5)
        try:
            digest = ai_digest(candidates, n)
            chosen_ids = [s["cluster_id"] for s in digest["stories"]]
            by_id = {c.cluster_id: c for c in candidates}
            return digest, [by_id[i] for i in chosen_ids], warnings
        except Exception as e:
            warnings.append(f"AI 원고 실패 → 한국어 기사 기본 원고로 대체 ({type(e).__name__}: {str(e)[:120]})")
    else:
        warnings.append("OPENAI_API_KEY가 없어 한국어 기사만으로 기본 원고를 만들었습니다 (해외 기사 번역·요약은 키 필요).")

    ko = [c for c in all_clusters if c.lang == "ko"]
    chosen = pick_diverse(ko, n, exclude_ids=exclude_ids)
    return fallback_digest(chosen), chosen, warnings
