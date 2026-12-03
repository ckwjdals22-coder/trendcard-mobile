"""Instagram Graph API로 캐러셀(여러 장) 게시물을 올린다.

필요: 인스타 프로페셔널(비즈니스/크리에이터) 계정, IG_ACCESS_TOKEN
     (페이스북 페이지 연결 방식이면 IG_USER_ID도 필요)
흐름: 사진마다 컨테이너 생성 → 캐러셀 컨테이너 생성(캡션 포함) → 게시
"""
from __future__ import annotations
import time

from config import IG_USER_ID, IG_ACCESS_TOKEN, IG_API_HOST, IG_API_VERSION

MAX_ITEMS = 20   # 캐러셀 최대 장수 (공식 문서 기준)


class InstagramError(RuntimeError):
    pass


FRIENDLY = {
    190: "액세스 토큰이 만료됐거나 잘못됐습니다. 새 토큰을 발급해 IG_ACCESS_TOKEN을 바꿔주세요.",
    10: "앱 권한이 부족합니다. instagram_business_content_publish(페이스북 방식은 instagram_content_publish) 권한을 확인하세요.",
    200: "앱 권한이 부족합니다. 게시 권한이 포함된 토큰인지 확인하세요.",
    100: "요청 값이 잘못됐습니다. IG_USER_ID와 API 방식(IG_API_HOST)이 토큰 종류와 맞는지 확인하세요.",
    4: "API 호출 한도에 걸렸습니다. 잠시 후 다시 시도하세요.",
    9: "게시 한도에 걸렸습니다. 24시간 동안 올릴 수 있는 개수를 초과했어요.",
    9004: "인스타그램이 이미지 주소를 열지 못했습니다. 이미지 호스팅 설정을 확인하세요.",
}


_resolved_id = IG_USER_ID


def configured() -> bool:
    # 인스타그램 로그인 방식은 토큰만 있으면 계정 ID를 자동으로 찾는다
    return bool(IG_ACCESS_TOKEN and (IG_USER_ID or IG_API_HOST == "graph.instagram.com"))


def user_id() -> str:
    global _resolved_id
    if not _resolved_id:
        data = _call("GET", "me", fields="user_id,username")
        _resolved_id = str(data.get("user_id") or data.get("id") or "")
        if not _resolved_id:
            raise InstagramError("인스타 계정 ID를 찾지 못했습니다. IG_USER_ID를 직접 넣어주세요.")
    return _resolved_id


def _base() -> str:
    return f"https://{IG_API_HOST}/{IG_API_VERSION}"


def _call(method: str, path: str, _retry: bool = True, **params) -> dict:
    import requests
    params["access_token"] = IG_ACCESS_TOKEN
    url = f"{_base()}/{path.lstrip('/')}"
    attempts = 3 if _retry else 1
    for attempt in range(attempts):
        try:
            r = requests.request(method, url, params=params if method == "GET" else None,
                                 data=params if method != "GET" else None, timeout=60)
        except requests.RequestException as e:
            if attempt == attempts - 1:
                raise InstagramError(f"인스타그램 서버 연결 실패: {e}") from e
            time.sleep(2 * (attempt + 1))
            continue
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code < 400 and "error" not in data:
            return data
        err = data.get("error", {}) if isinstance(data, dict) else {}
        code = err.get("code")
        transient = err.get("is_transient") or code in (1, 2) or r.status_code >= 500
        if transient and attempt < attempts - 1:
            time.sleep(3 * (attempt + 1))
            continue
        hint = FRIENDLY.get(err.get("error_subcode")) or FRIENDLY.get(code) or ""
        detail = err.get("error_user_msg") or err.get("message") or r.text[:300]
        raise InstagramError(f"{hint} (code {code}: {detail})".strip())
    raise InstagramError("인스타그램 요청 실패")


def account_info() -> dict:
    """연결 확인용: 계정 이름을 가져온다."""
    return _call("GET", user_id(), fields="username")


def publishing_quota() -> dict | None:
    try:
        data = _call("GET", f"{user_id()}/content_publishing_limit", fields="quota_usage,config")
        return (data.get("data") or [None])[0]
    except InstagramError:
        return None


def _wait_ready(container_id: str, timeout: int = 300):
    start = time.time()
    while time.time() - start < timeout:
        data = _call("GET", container_id, fields="status_code,status")
        status = data.get("status_code")
        if status in ("FINISHED", "PUBLISHED"):
            return
        if status in ("ERROR", "EXPIRED"):
            raise InstagramError(f"인스타그램이 이미지를 처리하지 못했습니다: {data.get('status', status)}")
        time.sleep(5)
    raise InstagramError("인스타그램 이미지 처리 시간이 초과됐습니다.")


def publish_carousel(image_urls: list[str], caption: str, progress=None) -> dict:
    """공개 이미지 URL들로 캐러셀을 게시하고 {id, permalink}를 돌려준다."""
    if not configured():
        raise InstagramError("IG_ACCESS_TOKEN(페이스북 방식은 IG_USER_ID도)이 설정되지 않았습니다.")
    ig_id = user_id()
    urls = image_urls[:MAX_ITEMS]
    if len(urls) < 2:
        raise InstagramError("캐러셀은 이미지가 2장 이상 필요합니다.")

    def report(msg):
        if progress:
            progress(msg)

    children = []
    for i, u in enumerate(urls, 1):
        report(f"인스타에 사진 올리는 중 {i}/{len(urls)}")
        c = _call("POST", f"{ig_id}/media", image_url=u, is_carousel_item="true")
        children.append(c["id"])
    for cid in children:
        _wait_ready(cid)

    report("캐러셀 묶는 중")
    carousel = _call("POST", f"{ig_id}/media", media_type="CAROUSEL",
                     children=",".join(children), caption=caption)
    _wait_ready(carousel["id"])

    report("게시하는 중")
    # 게시는 재시도하지 않는다 (중복 게시 방지)
    published = _call("POST", f"{ig_id}/media_publish", _retry=False, creation_id=carousel["id"])
    media_id = published["id"]
    permalink = ""
    try:
        permalink = _call("GET", media_id, fields="permalink").get("permalink", "")
    except InstagramError:
        pass
    return {"id": media_id, "permalink": permalink}


def refresh_instagram_login_token() -> dict:
    """'인스타그램 로그인' 방식의 장기 토큰(60일)을 연장한다. 새 토큰을 돌려준다."""
    import requests
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": IG_ACCESS_TOKEN}, timeout=30)
    data = r.json()
    if "access_token" not in data:
        raise InstagramError(f"토큰 연장 실패: {data.get('error', data)}")
    return data
