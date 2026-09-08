from __future__ import annotations
from pathlib import Path
from io import BytesIO
import json
import zipfile
import streamlit as st

from pipeline import run_pipeline

st.set_page_config(
    page_title="오늘의핫",
    page_icon="🔥",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
.block-container{max-width:760px;padding:18px 12px 80px 12px}
header[data-testid="stHeader"]{background:transparent}
[data-testid="stToolbar"]{visibility:hidden}
h1{font-size:1.85rem!important;margin-bottom:.15rem!important}
div.stButton>button,div.stDownloadButton>button{
    width:100%;min-height:56px;border-radius:18px;font-weight:800;font-size:1.02rem
}
[data-testid="stImage"] img{border-radius:18px}
.hot-card{padding:15px;border:1px solid rgba(128,128,128,.22);border-radius:20px;margin:14px 0 12px}
.rank{font-size:.82rem;color:#888;font-weight:800}
.topic{font-size:1.17rem;font-weight:850;line-height:1.35;margin:.3rem 0}
.score{font-size:.9rem;font-weight:750}
.small-note{color:#777;font-size:.88rem}
@media(max-width:600px){
 .block-container{padding-left:9px;padding-right:9px}
 h1{font-size:1.68rem!important}
}
</style>
""", unsafe_allow_html=True)

def make_zip(manifest):
    bio = BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        for item in manifest.get("results", []):
            safe = "".join(c for c in item["cluster"]["title"][:30] if c not in '\\/:*?"<>|')
            folder = f'TOP{item["rank"]}_{safe}'
            for idx, p in enumerate(item["images"], 1):
                fp = Path(p)
                if fp.exists():
                    z.writestr(f"{folder}/{idx:02d}.png", fp.read_bytes())
            meta = {
                "title": item["cluster"]["title"],
                "score": item["cluster"]["score"],
                "caption": item["copy"]["caption"],
                "hashtags": item["copy"]["hashtags"],
                "sources": [
                    {"source": a["source"], "title": a["title"], "link": a["link"]}
                    for a in item["cluster"]["articles"][:10]
                ]
            }
            z.writestr(
                f"{folder}/caption_and_sources.json",
                json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")
            )
    return bio.getvalue()

st.title("🔥 오늘의핫")
st.caption("실시간 이슈 → TOP 3 → 인스타 카드뉴스 7장 자동 제작")

if st.button("✨ 오늘 카드뉴스 만들기", type="primary", use_container_width=True):
    bar = st.progress(5, text="실시간 트렌드를 모으는 중...")
    try:
        bar.progress(30, text="국내·해외 뉴스를 비교하는 중...")
        manifest = run_pipeline("live", top_n=3)
        bar.progress(90, text="카드뉴스 이미지를 만드는 중...")
        st.session_state["manifest"] = manifest
        bar.progress(100, text="완성!")
        st.success("TOP 3 카드뉴스를 만들었습니다.")
    except Exception as e:
        bar.empty()
        st.error(f"생성하지 못했습니다: {e}")

manifest = st.session_state.get("manifest")

if not manifest:
    st.info("위 버튼 하나만 누르면 됩니다. OpenAI API 키가 없어도 기본 원고로 작동합니다.")
    st.markdown(
        '<p class="small-note">웹앱을 한 번 배포한 뒤에는 갤럭시에서 주소만 열면 됩니다.</p>',
        unsafe_allow_html=True
    )
    st.stop()

if manifest.get("mode") == "sample-fallback":
    st.warning("실시간 수집이 충분하지 않아 샘플 데이터로 자동 우회했습니다.")
elif manifest.get("warnings"):
    with st.expander("일부 수집 기록"):
        for w in manifest["warnings"]:
            st.write("•", w)

st.download_button(
    "📦 TOP 3 카드뉴스 전체 저장",
    data=make_zip(manifest),
    file_name="오늘의핫_TOP3.zip",
    mime="application/zip",
    use_container_width=True
)

st.divider()

for item in manifest["results"]:
    cl = item["cluster"]
    risk = " · ⚠️ 검수필수" if cl["risk_level"] == "검수필수" else ""
    html = (
        '<div class="hot-card">'
        f'<div class="rank">TOP {item["rank"]}</div>'
        f'<div class="topic">{cl["title"]}</div>'
        f'<div class="score">HOT {cl["score"]:.1f} · {cl["category"]}{risk}</div>'
        '</div>'
    )
    st.markdown(html, unsafe_allow_html=True)

    cover = Path(item["images"][0])
    if cover.exists():
        st.image(str(cover), use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        if cover.exists():
            st.download_button(
                "1장 저장",
                data=cover.read_bytes(),
                file_name=f'TOP{item["rank"]}_01.png',
                mime="image/png",
                key=f'cover_{item["rank"]}',
                use_container_width=True,
            )
    with c2:
        with st.popover("전체 7장 보기", use_container_width=True):
            for idx, p in enumerate(item["images"], 1):
                fp = Path(p)
                if fp.exists():
                    st.image(str(fp), caption=f"{idx}/7", use_container_width=True)
                    st.download_button(
                        f"{idx}장 PNG 저장",
                        data=fp.read_bytes(),
                        file_name=f'TOP{item["rank"]}_{idx:02d}.png',
                        mime="image/png",
                        key=f'img_{item["rank"]}_{idx}',
                        use_container_width=True,
                    )

    with st.expander("캡션 · 출처 확인"):
        st.code(
            item["copy"]["caption"] + "\n\n" + " ".join(item["copy"]["hashtags"]),
            language=None
        )
        if cl["risk_level"] == "검수필수":
            st.warning("민감 주제입니다. 게시 전 원문 2개 이상 확인을 권장합니다.")
        st.write("**출처**")
        for a in cl["articles"][:8]:
            st.markdown(f'- [{a["source"]} · {a["title"]}]({a["link"]})')
    st.divider()

st.caption("TrendCard Mobile V3 · 생성한 이미지는 바로 저장해 두는 것을 권장합니다.")
