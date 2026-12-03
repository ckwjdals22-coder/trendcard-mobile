from __future__ import annotations
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import hmac
import json
import zipfile

import streamlit as st

import hosting
import instagram
from config import OPENAI_API_KEY, TOP_N, IMAGE_MODE, BRAND_NAME, APP_PASSWORD
from pipeline import run_pipeline, publish

st.set_page_config(page_title=BRAND_NAME, page_icon="🌍", layout="centered", initial_sidebar_state="collapsed")

st.markdown("""
<style>
.block-container{max-width:720px;padding:18px 12px 80px 12px}
header[data-testid="stHeader"]{background:transparent}
[data-testid="stToolbar"]{visibility:hidden}
h1{font-size:1.8rem!important;margin-bottom:.1rem!important}
div.stButton>button,div.stDownloadButton>button,a[data-testid="stBaseLinkButton-secondary"],
a[data-testid="stBaseLinkButton-primary"]{min-height:56px;border-radius:16px;font-weight:800;font-size:1.02rem}
[data-testid="stImage"] img{border-radius:14px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 14px}
.chip{font-size:.8rem;font-weight:700;padding:5px 10px;border-radius:999px;border:1px solid rgba(128,128,128,.3)}
.ok{background:rgba(46,204,113,.14)} .no{background:rgba(255,84,84,.12)} .mid{background:rgba(255,200,61,.16)}
.story{padding:12px 14px;border:1px solid rgba(128,128,128,.22);border-radius:16px;margin:8px 0}
.story b{font-size:1.02rem}
.small{color:#888;font-size:.85rem}
</style>
""", unsafe_allow_html=True)

# ── 앱 잠금 ── 주소만 알면 누구나 내 계정에 올릴 수 있으므로 비밀번호로 막는다
if APP_PASSWORD and not st.session_state.get("unlocked"):
    st.title(f"🌍 {BRAND_NAME} GLOBAL")
    pw = st.text_input("비밀번호", type="password")
    if pw:
        if hmac.compare_digest(pw.encode(), APP_PASSWORD.encode()):
            st.session_state["unlocked"] = True
            st.rerun()
        st.error("비밀번호가 맞지 않아요.")
    st.stop()

ig_ready = instagram.configured() and bool(hosting.provider())
ai_ready = bool(OPENAI_API_KEY)


def chip(label: str, state: str) -> str:
    return f'<span class="chip {state}">{label}</span>'


st.title(f"🌍 {BRAND_NAME} GLOBAL")
st.caption("버튼 한 번 → 세계 핫뉴스 수집 → 사진 카드뉴스 제작 → 인스타 자동 업로드")
st.markdown(
    '<div class="chips">'
    + chip("AI 번역·요약 ✓" if ai_ready else "AI 키 없음 (한국어 기사만)", "ok" if ai_ready else "mid")
    + chip("인스타 연결 ✓" if instagram.configured() else "인스타 미연결", "ok" if instagram.configured() else "no")
    + chip("이미지 호스팅 ✓" if hosting.provider() else "이미지 호스팅 없음", "ok" if hosting.provider() else "no")
    + chip({"news": "사진: 기사 사진", "free": "사진: 자유이용만", "none": "사진 없음"}.get(IMAGE_MODE, IMAGE_MODE), "mid")
    + "</div>",
    unsafe_allow_html=True,
)

with st.expander("⚙️ 설정"):
    top_n = st.slider("뉴스 개수 (표지·마무리 포함 최대 10장)", 3, 8, min(8, max(3, TOP_N)))
    preview_first = st.toggle("올리기 전에 미리보기로 확인하기", value=not ig_ready,
                              disabled=not ig_ready,
                              help="끄면 버튼 한 번에 바로 인스타에 게시됩니다.")
    if instagram.configured() and st.button("인스타 연결 확인", width="stretch"):
        try:
            info = instagram.account_info()
            st.success(f"@{info.get('username', '?')} 계정에 연결됐어요.")
            quota = instagram.publishing_quota()
            if quota:
                st.caption(f"최근 24시간 API 게시 수: {quota.get('quota_usage', '?')}")
        except Exception as e:
            st.error(str(e))
    if ig_ready and not APP_PASSWORD:
        st.warning("APP_PASSWORD가 없어요. 앱 주소를 아는 사람 누구나 내 인스타에 올릴 수 있으니 Secrets에 비밀번호를 설정하세요.")
    if not ig_ready:
        st.info("인스타에 자동으로 올리려면 Secrets에 IG_ACCESS_TOKEN · IMGBB_API_KEY를 넣어주세요. "
                "방법은 README의 '인스타 연결하기'를 보세요.")

auto_publish = ig_ready and not preview_first

# 방금 올렸는데 또 누르는 실수 방지
last = st.session_state.get("last_published_at")
recent = last and (datetime.now(timezone.utc) - last).total_seconds() < 600
confirm_again = True
if recent and auto_publish:
    st.warning("10분 안에 이미 한 번 올렸어요.")
    confirm_again = st.checkbox("그래도 새로 만들어서 또 올리기")

label = "🚀 세계 핫뉴스 만들고 인스타에 올리기" if auto_publish else "✨ 세계 핫뉴스 카드 만들기 (미리보기)"
if st.button(label, type="primary", width="stretch", disabled=not confirm_again):
    bar = st.progress(2, text="시작합니다...")
    try:
        manifest = run_pipeline(publish_now=auto_publish, top_n=top_n,
                                progress=lambda p, m: bar.progress(min(100, p), text=m))
        st.session_state["manifest"] = manifest
        if manifest["status"] == "published":
            st.session_state["last_published_at"] = datetime.now(timezone.utc)
            st.balloons()
    except Exception as e:
        bar.empty()
        st.error(f"만들지 못했습니다: {e}")

manifest = st.session_state.get("manifest")
if not manifest:
    st.markdown('<p class="small">BBC·NYT·알자지라·France24·DW·연합뉴스 등에서 지금 가장 많이 보도되는 '
                '세계 뉴스를 골라 사진과 함께 카드로 정리합니다.</p>', unsafe_allow_html=True)
    st.stop()

# ───────────────────────────── 결과 ─────────────────────────────
status = manifest["status"]
if status == "published":
    link = (manifest.get("instagram") or {}).get("permalink")
    st.success("인스타그램에 게시했어요! 🎉")
    if link:
        st.link_button("📱 게시물 보러 가기", link, width="stretch")
elif status == "publish_failed":
    st.error(f"카드는 만들었지만 업로드에 실패했어요.\n\n{manifest.get('error', '')}")
    if st.button("🔁 다시 올리기", width="stretch"):
        with st.spinner("다시 올리는 중..."):
            try:
                st.session_state["manifest"] = publish(manifest)
                st.session_state["last_published_at"] = datetime.now(timezone.utc)
                st.rerun()
            except Exception as e:
                st.error(str(e))
elif status == "draft":
    if ig_ready:
        if st.button("📤 이대로 인스타에 올리기", type="primary", width="stretch"):
            bar = st.progress(75, text="올리는 중...")
            try:
                st.session_state["manifest"] = publish(manifest, progress=lambda p, m: bar.progress(p, text=m))
                st.session_state["last_published_at"] = datetime.now(timezone.utc)
                st.rerun()
            except Exception as e:
                bar.empty()
                st.error(str(e))
    else:
        st.info("미리보기 모드예요. 아래 이미지를 저장해 직접 올리거나, 인스타를 연결하면 자동 업로드됩니다.")

for w in manifest.get("warnings", []):
    st.caption("ℹ️ " + w)
if manifest.get("source_errors"):
    with st.expander("일부 뉴스 소스 접속 실패 (나머지 소스로 정상 제작됨)"):
        for w in manifest["source_errors"]:
            st.write("•", w)


def make_zip(m: dict) -> bytes:
    bio = BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        for p in m["images"]:
            fp = Path(p)
            if fp.exists():
                z.writestr(f"cards/{fp.name}", fp.read_bytes())
        z.writestr("caption.txt", m["caption"])
        sources = [
            {"headline": s["headline"], "links": s.get("links", []), "photo": s.get("photo")}
            for s in m["digest"]["stories"]
        ]
        z.writestr("sources.json", json.dumps(sources, ensure_ascii=False, indent=2))
    return bio.getvalue()


images = [p for p in manifest["images"] if Path(p).exists()]
if images:
    st.image(images[0], width="stretch")
    cols = st.columns(2)
    for i, p in enumerate(images[1:]):
        cols[i % 2].image(p, caption=f"{i + 2}/{len(images)}", width="stretch")
    st.download_button("📦 카드 전체 + 캡션 저장 (ZIP)", data=make_zip(manifest),
                       file_name=f"{BRAND_NAME}_{Path(manifest['run_dir']).name}.zip",
                       mime="application/zip", width="stretch")
else:
    st.warning("이 서버가 재시작되어 이전 카드 이미지가 사라졌어요. 다시 만들어 주세요.")

st.markdown("**캡션**")
st.code(manifest["caption"], language=None, wrap_lines=True)

with st.expander("📰 뉴스별 출처 · 사진 확인"):
    for i, s in enumerate(manifest["digest"]["stories"], 1):
        photo = s.get("photo") or {}
        flag = " · ⚠️ 민감 주제" if s.get("sensitive") else ""
        st.markdown(
            f'<div class="story"><b>{i:02d}. {s["headline"]}</b><br>'
            f'<span class="small">{s.get("category", "")}{flag} · 사진: {photo.get("credit", "없음")}</span></div>',
            unsafe_allow_html=True,
        )
        for link in s.get("links", [])[:4]:
            st.markdown(f"- {link}")

st.caption(f"{BRAND_NAME} GLOBAL · 생성 {manifest['created_at'][:16].replace('T', ' ')} UTC")
