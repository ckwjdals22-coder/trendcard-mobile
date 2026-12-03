"""인스타그램 API는 이미지를 '공개 URL'로만 받는다 → 카드 JPEG를 이미지 호스팅에 올린다.

지원: imgbb(무료, API 키 1개) / Cloudinary(무료, unsigned upload preset)
"""
from __future__ import annotations
import base64
from pathlib import Path

from config import IMGBB_API_KEY, CLOUDINARY_CLOUD_NAME, CLOUDINARY_UPLOAD_PRESET


class HostingError(RuntimeError):
    pass


def provider() -> str:
    if IMGBB_API_KEY:
        return "imgbb"
    if CLOUDINARY_CLOUD_NAME and CLOUDINARY_UPLOAD_PRESET:
        return "cloudinary"
    return ""


def _imgbb(requests, path: Path) -> str:
    r = requests.post(
        "https://api.imgbb.com/1/upload",
        data={
            "key": IMGBB_API_KEY,
            "image": base64.b64encode(path.read_bytes()).decode(),
            "name": path.stem,
            "expiration": 7 * 24 * 3600,   # 인스타가 가져간 뒤엔 필요 없으므로 7일 후 자동 삭제
        },
        timeout=60,
    )
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or not data.get("success"):
        raise HostingError(f"imgbb 업로드 실패 ({r.status_code}): {str(data.get('error') or r.text)[:200]}")
    return data["data"]["url"]


def _cloudinary(requests, path: Path) -> str:
    with path.open("rb") as f:
        r = requests.post(
            f"https://api.cloudinary.com/v1_1/{CLOUDINARY_CLOUD_NAME}/image/upload",
            data={"upload_preset": CLOUDINARY_UPLOAD_PRESET},
            files={"file": (path.name, f, "image/jpeg")},
            timeout=60,
        )
    data = r.json()
    if r.status_code != 200 or "secure_url" not in data:
        raise HostingError(f"Cloudinary 업로드 실패 ({r.status_code}): {str(data.get('error'))[:200]}")
    return data["secure_url"]


def upload_images(paths: list[str]) -> list[str]:
    import requests
    p = provider()
    if not p:
        raise HostingError("이미지 호스팅 키가 없습니다. IMGBB_API_KEY를 설정하세요.")
    fn = _imgbb if p == "imgbb" else _cloudinary
    return [fn(requests, Path(x)) for x in paths]
