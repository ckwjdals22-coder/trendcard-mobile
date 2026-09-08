from __future__ import annotations
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

def _secret(name: str, default=""):
    try:
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()

OPENAI_API_KEY = _secret("OPENAI_API_KEY", "")
OPENAI_MODEL = _secret("OPENAI_MODEL", "gpt-5.6-luna")

BRAND_NAME = _secret("BRAND_NAME", "오늘의핫")
BRAND_HANDLE = _secret("BRAND_HANDLE", "@todayhot")
BRAND_FOOTER = _secret("BRAND_FOOTER", "오늘 뜨는 이유, 핵심만 빠르게")

DAILY_RUN_AT = _secret("DAILY_RUN_AT", "07:10")
try:
    TOP_N = int(_secret("TOP_N", "3"))
except Exception:
    TOP_N = 3

RSS_SOURCES = [
    ("Google News KR", "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko", "KR", 1.00),
    ("Google News US", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en", "GLOBAL", 1.00),
    ("연합뉴스", "https://www.yna.co.kr/rss/news.xml", "KR", 1.15),
    ("한겨레", "https://www.hani.co.kr/rss/", "KR", 1.00),
    ("동아일보", "https://rss.donga.com/total.xml", "KR", 1.00),
    ("Hacker News", "https://hnrss.org/frontpage", "GLOBAL", 0.85),
]

TREND_RSS = [
    ("Google Trends KR", "https://trends.google.com/trending/rss?geo=KR", "KR"),
    ("Google Trends US", "https://trends.google.com/trending/rss?geo=US", "GLOBAL"),
]

HIGH_RISK_WORDS = {
    "대통령","국회","선거","정당","전쟁","북한","김정은","사망","살인","범죄","재판","체포",
    "주가","증시","코인","비트코인","금리","대출","질병","암","의료","치료","약물","백신",
    "president","election","war","killed","death","stock","bitcoin","cancer","vaccine"
}
