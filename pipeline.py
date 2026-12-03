"""수집 → 선정 → 원고 → 사진 → 카드 → (업로드) 전체 흐름."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

import hosting
import instagram
from collector import collect_live
from config import TOP_N, IMAGE_MODE
from images import find_photo
from ranking import cluster_and_rank
from renderer import render_digest
from writer import write_digest

BASE = Path(__file__).parent
OUT = BASE / "outputs"
HISTORY = OUT / "history.json"
HISTORY_DAYS = 2


def _noop(pct: int, msg: str):
    pass


# ─────────────────────── 최근 게시 기록 (같은 뉴스 반복 방지) ───────────────────────

def load_history() -> list[dict]:
    try:
        items = json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=HISTORY_DAYS)
    return [h for h in items if datetime.fromisoformat(h["posted_at"]) >= cutoff]


def save_history(entry: dict):
    items = load_history() + [entry]
    OUT.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def recently_posted_ids(clusters) -> set[str]:
    posted_links = {link for h in load_history() for link in h.get("links", [])}
    return {c.cluster_id for c in clusters if any(a.link in posted_links for a in c.articles)}


# ─────────────────────────────── 메인 ───────────────────────────────

def build_cards(top_n: int | None = None, progress=_noop) -> dict:
    top_n = max(1, min(8, top_n or TOP_N))
    warnings: list[str] = []

    progress(8, "전 세계 뉴스와 검색 트렌드를 모으는 중...")
    news, trends, source_errors = collect_live()
    if len(news) < 5:
        raise RuntimeError("뉴스를 거의 가져오지 못했습니다. 잠시 후 다시 시도하세요. " + "; ".join(source_errors[:5]))

    progress(22, f"기사 {len(news)}건을 사건별로 묶고 화제성 점수를 매기는 중...")
    clusters = cluster_and_rank(news, trends)
    exclude = recently_posted_ids(clusters)

    progress(35, "AI 편집장이 오늘의 뉴스를 고르고 한국어로 정리하는 중...")
    digest, chosen, w = write_digest(clusters, top_n, exclude_ids=exclude)
    warnings += w
    if not digest["stories"]:
        raise RuntimeError("카드로 만들 뉴스를 고르지 못했습니다.")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = OUT / stamp
    progress(55, "뉴스마다 어울리는 사진을 찾는 중...")
    with ThreadPoolExecutor(max_workers=4) as ex:
        jobs = [
            ex.submit(find_photo, c, run_dir / "photos" / f"{i + 1:02d}.jpg", IMAGE_MODE, s.get("image_query", ""))
            for i, (s, c) in enumerate(zip(digest["stories"], chosen))
        ]
        for s, job in zip(digest["stories"], jobs):
            try:
                photo = job.result()
            except Exception:
                photo = None
            s["photo"] = photo.to_dict() if photo else None
    missing = sum(1 for s in digest["stories"] if not s["photo"])
    if missing and IMAGE_MODE != "none":
        warnings.append(f"사진을 못 찾은 뉴스 {missing}개는 디자인 카드로 만들었습니다.")

    progress(72, "카드 이미지를 그리는 중...")
    images = render_digest(digest, run_dir / "cards")

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "run_dir": str(run_dir),
        "news_count": len(news),
        "cluster_count": len(clusters),
        "digest": digest,
        "clusters": [c.to_dict() for c in chosen],
        "images": images,
        "caption": digest["caption"],
        "warnings": warnings,
        "source_errors": source_errors,
        "status": "draft",
        "instagram": None,
    }
    _save(manifest)
    return manifest


def publish(manifest: dict, progress=_noop) -> dict:
    """만들어 둔 카드를 이미지 호스팅에 올리고 인스타에 게시한다."""
    if not instagram.configured():
        raise RuntimeError("인스타그램 연결 정보(IG_ACCESS_TOKEN)가 없습니다.")
    if not hosting.provider():
        raise RuntimeError("이미지 호스팅 키(IMGBB_API_KEY)가 없습니다.")

    progress(80, "카드 이미지를 공개 주소로 올리는 중...")
    urls = hosting.upload_images(manifest["images"])
    manifest["image_urls"] = urls

    def ig_progress(msg):
        progress(90, msg + "...")

    result = instagram.publish_carousel(urls, manifest["caption"], progress=ig_progress)
    manifest["status"] = "published"
    manifest["instagram"] = result
    _save(manifest)
    save_history({
        "posted_at": datetime.now(timezone.utc).isoformat(),
        "permalink": result.get("permalink", ""),
        "headlines": [s["headline"] for s in manifest["digest"]["stories"]],
        "links": [a["link"] for c in manifest["clusters"] for a in c["articles"]],
    })
    progress(100, "업로드 완료!")
    return manifest


def run_pipeline(publish_now: bool = True, top_n: int | None = None, progress=_noop) -> dict:
    manifest = build_cards(top_n, progress)
    if publish_now:
        try:
            manifest = publish(manifest, progress)
        except Exception as e:
            manifest["status"] = "publish_failed"
            manifest["error"] = str(e)
            _save(manifest)
    else:
        progress(100, "카드 완성! (미리보기)")
    return manifest


def _save(manifest: dict):
    run_dir = Path(manifest["run_dir"])
    run_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2)
    (run_dir / "manifest.json").write_text(text, encoding="utf-8")
    (OUT / "latest.json").write_text(text, encoding="utf-8")
