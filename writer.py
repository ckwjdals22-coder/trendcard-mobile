from __future__ import annotations
import json, re
from config import OPENAI_API_KEY, OPENAI_MODEL
from models import TrendCluster

def trim(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s[:n].rstrip()

def metrics(cluster: TrendCluster):
    trends = [a for a in cluster.articles if a.kind == "trend"]
    news = [a for a in cluster.articles if a.kind == "news"]
    max_volume = max([a.trend_volume for a in trends] or [0])
    return {
        "trend_volume": max_volume,
        "news_count": len(news),
        "source_count": len({a.source for a in news}),
        "regions": sorted({a.region for a in cluster.articles}),
    }

def fallback(cluster: TrendCluster):
    m = metrics(cluster)
    news = [a for a in cluster.articles if a.kind == "news"]
    source_names = sorted({a.source for a in news})
    summary = next((trim(a.summary, 170) for a in news if a.summary), "")
    if not summary:
        summary = "검색 관심도가 빠르게 올라온 주제입니다. 관련 기사 원문을 확인한 뒤 게시하는 것을 권장합니다."
    volume_txt = f"{m['trend_volume']:,}+" if m["trend_volume"] else "급상승 신호 없음"

    cards = [
        {"kicker": cluster.category, "title": trim(cluster.title, 46), "body": "지금 사람들이 검색하고 있는 이유를 빠르게 정리했습니다.", "layout":"cover"},
        {"kicker":"무슨 일이야?", "title":"핵심부터 보면", "body": summary, "layout":"story"},
        {"kicker":"숫자로 보기", "title": volume_txt, "body": f"Google Trends 검색량 신호 · 관련 뉴스 {m['news_count']}건 · 서로 다른 출처 {m['source_count']}곳", "layout":"number"},
        {"kicker":"반응 체크", "title":"한 곳만의 얘기일까?", "body": f"확인된 출처: {', '.join(source_names[:5]) or '추가 기사 확인 필요'}", "layout":"story"},
        {"kicker":"왜 지금 뜨나", "title": f"HOT {cluster.score:.1f}", "body": "검색 급상승·최신성·언론 반복·출처 다양성·국내외 교차 신호를 합산했습니다.", "layout":"score"},
        {"kicker":"게시 전 체크", "title": "팩트 검수 포인트", "body": "제목만으로 단정하지 말고 원문 2개 이상을 확인하세요. 정치·사건·의료·금융 이슈는 자동 게시하지 않는 것을 권장합니다.", "layout":"check"},
        {"kicker":"한 줄 정리", "title": trim(cluster.title, 54), "body": "저장해두고 오늘 대화 소재로 써보세요.", "layout":"end"},
    ]
    return {
        "headline": trim(cluster.title, 46),
        "cards": cards,
        "caption": f"🔥 오늘의 HOT\n\n{cluster.title}\n\n검색 급상승과 국내외 보도 흐름을 함께 본 자동 카드뉴스 초안입니다. 중요한 사실은 원문에서 다시 확인하세요.",
        "hashtags": ["#오늘의핫","#오늘의이슈","#트렌드","#카드뉴스","#뉴스요약"],
        "fact_warning": "기본 모드: 수집된 RSS/Google Trends 신호 기반. 게시 전 원문 확인 권장.",
        "ai_used": False,
    }

def parse_json(s):
    s = s.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    i, j = s.find("{"), s.rfind("}")
    return json.loads(s[i:j+1])

def write_copy(cluster: TrendCluster):
    if not OPENAI_API_KEY:
        return fallback(cluster)
    try:
        from openai import OpenAI
        c = OpenAI(api_key=OPENAI_API_KEY)
        evidence = [a.to_dict() for a in cluster.articles[:12]]
        prompt = f"""
너는 대한민국 인스타그램 카드뉴스 편집장이다.
아래 수집 증거만 사용한다. 외부지식·추측·사실 창작 금지.
검색 트렌드는 '관심 신호'일 뿐 사실 증거가 아니다.
뉴스 RSS 제목/요약도 원문 전체가 아니므로 강한 단정은 피한다.
정치, 사건사고, 의료, 금융처럼 민감하면 반드시 검수 필요 문구를 넣는다.
문장은 사람이 쓴 것처럼 자연스럽고 짧게. 번역체 금지.
각 카드 body 최대 130자.

이슈: {cluster.title}
카테고리: {cluster.category}
HOT 점수: {cluster.score}
리스크: {cluster.risk_level}
점수 구성: {json.dumps(cluster.score_detail, ensure_ascii=False)}
증거: {json.dumps(evidence, ensure_ascii=False)}

JSON 하나만 출력:
{{
 "headline":"...",
 "cards":[
   {{"kicker":"카테고리","title":"첫 장 제목","body":"보조문구","layout":"cover"}},
   {{"kicker":"무슨 일이야?","title":"...","body":"...","layout":"story"}},
   {{"kicker":"숫자로 보기","title":"...","body":"...","layout":"number"}},
   {{"kicker":"반응 체크","title":"...","body":"...","layout":"story"}},
   {{"kicker":"왜 지금 뜨나","title":"...","body":"...","layout":"score"}},
   {{"kicker":"게시 전 체크","title":"...","body":"...","layout":"check"}},
   {{"kicker":"한 줄 정리","title":"...","body":"...","layout":"end"}}
 ],
 "caption":"...",
 "hashtags":["#...","#...","#...","#...","#..."],
 "fact_warning":"..."
}}
"""
        r = c.responses.create(model=OPENAI_MODEL, input=prompt)
        data = parse_json(r.output_text)
        if len(data.get("cards", [])) != 7:
            raise ValueError("7장 형식 오류")
        data["ai_used"] = True
        return data
    except Exception as e:
        data = fallback(cluster)
        data["fact_warning"] = f"AI 원고 실패로 기본 원고 사용: {type(e).__name__}"
        return data
