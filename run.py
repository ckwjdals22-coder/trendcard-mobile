"""명령줄 실행 (PC·서버에서 예약 실행할 때).

  python run.py              # 만들고 바로 인스타에 업로드
  python run.py --preview    # 카드만 만들기 (outputs/ 폴더에 저장)
  python run.py --n 6        # 뉴스 6개로 만들기
  python run.py --refresh-token   # '인스타그램 로그인' 방식 토큰(60일) 연장
"""
from __future__ import annotations
import argparse
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description="세계 핫뉴스 인스타 카드뉴스 자동 업로드")
    ap.add_argument("--preview", action="store_true", help="업로드 없이 카드만 만든다")
    ap.add_argument("--n", type=int, default=None, help="뉴스 개수 (1~8)")
    ap.add_argument("--refresh-token", action="store_true", help="인스타그램 로그인 방식 장기 토큰 연장")
    args = ap.parse_args()

    if args.refresh_token:
        from instagram import refresh_instagram_login_token
        data = refresh_instagram_login_token()
        days = int(data.get("expires_in", 0)) // 86400
        print(f"연장 완료: 앞으로 약 {days}일 유효합니다.")
        print("새 토큰(바뀐 경우 Secrets/.env의 IG_ACCESS_TOKEN을 교체하세요):")
        print(data["access_token"])
        return 0

    from pipeline import run_pipeline
    m = run_pipeline(publish_now=not args.preview, top_n=args.n,
                     progress=lambda p, msg: print(f"[{p:3d}%] {msg}", flush=True))
    for w in m.get("warnings", []):
        print("ℹ️ ", w)
    print("\n카드:", *m["images"], sep="\n  ")
    print("\n캡션:\n" + m["caption"])
    if m["status"] == "published":
        print("\n✅ 게시 완료:", (m.get("instagram") or {}).get("permalink", ""))
    elif m["status"] == "publish_failed":
        print("\n❌ 업로드 실패:", m.get("error"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
