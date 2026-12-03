"""설정값.

키/토큰은 코드에 직접 쓰지 말고 아래 둘 중 한 곳에 넣는다.
- Streamlit Cloud: 앱 Settings → Secrets (예시: .streamlit/secrets.toml.example)
- 내 PC: 프로젝트 폴더의 .env 파일
"""
from __future__ import annotations
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


def _secret(name: str, default: str = "") -> str:
    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_secret(name, str(default)))
    except Exception:
        return default


# ── AI 원고(번역·요약) ───────────────────────────────────────────
OPENAI_API_KEY = _secret("OPENAI_API_KEY")
OPENAI_MODEL = _secret("OPENAI_MODEL", "gpt-5.6-luna")

# ── 브랜드 ──────────────────────────────────────────────────────
BRAND_NAME = _secret("BRAND_NAME", "오늘의핫")
BRAND_HANDLE = _secret("BRAND_HANDLE", "@todayhot")
BRAND_FOOTER = _secret("BRAND_FOOTER", "세계가 주목한 뉴스, 핵심만 빠르게")

# 한 게시물에 넣을 뉴스 개수 (표지 1 + 뉴스 N + 마무리 1 ≤ 10장)
TOP_N = max(1, min(8, _int("TOP_N", 5)))

# 카드 비율: 4:5(1080x1350, 세로형 기본) / 1:1(1080x1080)
# 올린 게시물이 정사각형으로 잘려 보이면 1:1로 바꾸세요.
CARD_RATIO = _secret("CARD_RATIO", "4:5")

# ── 사진 ────────────────────────────────────────────────────────
# news : 기사 대표사진 사용(출처 표기) → 없으면 위키미디어 자유이용 사진
# free : 위키미디어 커먼즈 자유이용 사진만 사용 (저작권 안전)
# none : 사진 없이 디자인 카드
IMAGE_MODE = _secret("IMAGE_MODE", "news").lower()
# 위키미디어 요청에 붙일 연락처(내 인스타/웹사이트 주소). 비워둬도 동작한다.
WIKI_CONTACT = _secret("WIKI_CONTACT")

# ── 이미지 호스팅 (인스타 API는 '공개 URL'의 JPEG만 받는다) ──────────
IMGBB_API_KEY = _secret("IMGBB_API_KEY")
CLOUDINARY_CLOUD_NAME = _secret("CLOUDINARY_CLOUD_NAME")
CLOUDINARY_UPLOAD_PRESET = _secret("CLOUDINARY_UPLOAD_PRESET")

# ── 인스타그램 (프로페셔널 계정 + Graph API) ───────────────────────
IG_USER_ID = _secret("IG_USER_ID")
IG_ACCESS_TOKEN = _secret("IG_ACCESS_TOKEN")
# 인스타그램 로그인 방식 토큰(IG...로 시작) → graph.instagram.com
# 페이스북 페이지 연결 방식 토큰(EAA...로 시작) → graph.facebook.com
IG_API_HOST = _secret("IG_API_HOST") or (
    "graph.instagram.com" if IG_ACCESS_TOKEN.startswith("IG") else "graph.facebook.com")
IG_API_VERSION = _secret("IG_API_VERSION", "v27.0")

# 앱 잠금 비밀번호. 앱 주소를 아는 사람 누구나 내 인스타에 올릴 수 있으므로 꼭 설정 권장.
APP_PASSWORD = _secret("APP_PASSWORD")

# ── 뉴스 소스 ────────────────────────────────────────────────────
# (이름, URL, 언어, 가중치)
WORLD_FEEDS = [
    ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml", "en", 1.20),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "en", 1.15),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "en", 1.05),
    ("The Guardian", "https://www.theguardian.com/world/rss", "en", 1.10),
    ("France 24", "https://www.france24.com/en/rss", "en", 1.00),
    ("DW", "https://rss.dw.com/rdf/rss-en-world", "en", 1.00),
    ("NPR", "https://feeds.npr.org/1004/rss.xml", "en", 1.00),
    ("CNBC", "https://www.cnbc.com/id/100727362/device/rss/rss.html", "en", 0.95),
    ("Google News World", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en", "en", 1.10),
    ("구글뉴스 세계", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=ko&gl=KR&ceid=KR:ko", "ko", 1.10),
    ("연합뉴스", "https://www.yna.co.kr/rss/international.xml", "ko", 1.15),
]

# 여러 나라에서 동시에 검색이 뛰면 '전 세계적 화제'로 본다.
TREND_GEOS = ["US", "GB", "IN", "AU", "CA", "JP", "KR", "DE", "FR"]

HIGH_RISK_WORDS = {
    "전쟁", "공습", "사망", "살해", "테러", "총격", "선거", "대통령", "체포", "재판", "질병", "백신", "증시", "코인",
    "war", "strike", "killed", "dead", "death", "attack", "terror", "shooting", "election",
    "president", "arrest", "trial", "virus", "outbreak", "vaccine", "stocks", "bitcoin",
}
