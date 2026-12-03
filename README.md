# 🌍 오늘의핫 GLOBAL — 세계 핫뉴스 인스타 카드뉴스 자동 업로드

**버튼 한 번** → 전 세계에서 지금 가장 많이 보도되는 뉴스 수집 → 사진 + 한국어 요약 카드뉴스 제작 → **인스타그램에 자동 게시**

Streamlit Community Cloud 진입 파일: `streamlit_app.py` (휴대폰 브라우저에서 앱 주소만 열면 됩니다)

---

## 어떻게 동작하나요?

| 단계 | 하는 일 |
|---|---|
| 1. 수집 | BBC · NYT · 알자지라 · 가디언 · France 24 · DW · NPR · CNBC · 구글뉴스 세계(영어/한국어) · 연합뉴스 국제 + 9개국 구글 검색 트렌드 |
| 2. 선정 | 같은 사건 기사끼리 묶고 **보도 확산(몇 개 언론이 동시에 다루나)** · 최신성 · 여러 나라 검색 급상승 · 사진 유무로 점수 |
| 3. 원고 | AI 편집장이 겹치지 않는 뉴스 N개를 골라 한국어 헤드라인 · 3줄 요약 · "왜 중요?" 작성 (수집된 기사 내용만 사용) |
| 4. 사진 | 기사 대표사진 → 없으면 위키미디어 자유이용 사진 → 그래도 없으면 디자인 카드 (사진 출처 자동 표기) |
| 5. 카드 | 표지 1장 + 뉴스 N장 + 마무리 1장, 인스타 규격 1080×1350 JPEG |
| 6. 업로드 | 이미지 호스팅(imgbb)에 올려 공개 주소를 만든 뒤 Instagram Graph API로 캐러셀 게시 |

같은 뉴스는 2일 안에 다시 올리지 않습니다.

---

## 1. 준비물

| 항목 | 필요? | 비용 |
|---|---|---|
| 인스타 **프로페셔널 계정** (비즈니스 또는 크리에이터) | 자동 업로드에 필수 | 무료 |
| Meta 개발자 앱 + 액세스 토큰 | 자동 업로드에 필수 | 무료 |
| imgbb API 키 | 자동 업로드에 필수 | 무료 |
| OpenAI API 키 | 강력 권장 (없으면 한국어 기사만으로 단순 요약) | 사용량 과금 |

## 2. Secrets 넣기

Streamlit Cloud → 내 앱 → **⋮ → Settings → Secrets** 에
[`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) 내용을 붙여넣고 값을 채우세요.

> ⚠️ **`APP_PASSWORD`는 꼭 설정하세요.** Streamlit 앱 주소는 공개라서, 비밀번호가 없으면 주소를 아는 누구나 버튼을 눌러 내 인스타에 글을 올릴 수 있습니다.

## 3. 인스타 연결하기 (인스타그램 로그인 방식 — 페이스북 페이지 필요 없음)

1. **프로페셔널 계정으로 전환**: 인스타 앱 → 프로필 → ☰ → *계정 유형 및 도구* → *프로페셔널 계정으로 전환*
2. **Meta 개발자 앱 만들기**: [developers.facebook.com](https://developers.facebook.com) 로그인 → *내 앱* → *앱 만들기* → 사용 사례에서 **Instagram API**(인스타그램 메시지·콘텐츠 관리) 선택, 앱 유형은 **비즈니스**
3. 앱 대시보드 왼쪽 메뉴 **Instagram → API setup with Instagram business login**
4. 내 인스타 계정 옆 **Generate token** → 인스타 로그인 → 권한 허용 → 나온 토큰(`IGAA…`)을 복사해서 `IG_ACCESS_TOKEN`에 넣기
   - 필요한 권한: `instagram_business_basic`, `instagram_business_content_publish`
   - 내 계정에만 올리는 용도라 앱 검수(App Review)는 필요 없습니다.
5. 앱 → ⚙️ 설정 → **인스타 연결 확인** 버튼을 눌러 `@내계정`이 나오면 끝!

**토큰은 60일 동안 유효합니다.** 만료 전에 같은 화면에서 다시 *Generate token* → Secrets의 `IG_ACCESS_TOKEN` 교체.
(PC가 있다면 `python run.py --refresh-token`으로 연장할 수도 있어요.)

<details>
<summary>페이스북 페이지 연결 방식을 쓰고 싶다면</summary>

- 인스타 계정을 페이스북 페이지에 연결하고, 권한 `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`로 **페이지 액세스 토큰**(`EAA…`)을 발급합니다.
- `IG_ACCESS_TOKEN`에 페이지 토큰, `IG_USER_ID`에 `GET /{페이지ID}?fields=instagram_business_account` 로 얻은 ID를 넣으세요. (API 주소는 토큰 모양으로 자동 판별)
</details>

## 4. imgbb 키 받기

인스타 API는 "인터넷 공개 주소에 있는 JPEG"만 받기 때문에 카드 이미지를 먼저 imgbb에 올립니다.
[imgbb.com](https://imgbb.com) 가입 → [api.imgbb.com](https://api.imgbb.com) → **Get API key** → `IMGBB_API_KEY`에 넣기.
(올린 이미지는 7일 뒤 자동 삭제 — 인스타에는 이미 복사돼 있어 상관없음)

## 5. 사용법

1. 휴대폰으로 앱 주소 열기 → 비밀번호 입력
2. **🚀 세계 핫뉴스 만들고 인스타에 올리기** 누르기 (1~2분)
3. "게시했어요!" → **게시물 보러 가기**

⚙️ 설정에서
- **뉴스 개수** 3~8개
- **올리기 전에 미리보기로 확인하기** — 켜면 카드를 먼저 보여주고 `📤 이대로 인스타에 올리기`를 눌러야 게시됩니다. **처음 며칠은 켜두고 결과를 확인하는 걸 추천**합니다.

---

## ⚠️ 꼭 알아두세요

- **사진 저작권**: 기사 대표사진은 언론사·통신사(AP, 로이터, 게티 등)의 저작물입니다. 출처를 적어도 허락 없이 쓰면 저작권 침해가 될 수 있고, 권리자 신고로 게시물 삭제·계정 제재를 받을 수 있습니다. 안전하게 운영하려면 `IMAGE_MODE = "free"`(위키미디어 자유이용 사진만)로 바꾸세요.
- **AI 요약 검수**: 수집된 기사 내용만 쓰도록 지시했지만 번역·요약 오류가 있을 수 있습니다. 전쟁·사망·선거 같은 민감 주제는 앱의 *출처·사진 확인*에 ⚠️로 표시됩니다.
- **구글 뉴스 RSS**는 "개인적·비상업적 용도"로 제공됩니다. 계정으로 수익을 낸다면 `config.py`의 `WORLD_FEEDS`에서 구글뉴스 두 줄을 빼는 걸 고려하세요.
- **게시 한도**: 인스타 API는 24시간당 게시 수 제한이 있습니다 (⚙️ 설정 → 인스타 연결 확인에서 사용량 확인).
- **카드가 정사각형으로 잘려 보이면** Secrets에 `CARD_RATIO = "1:1"`을 넣으세요.
- Streamlit Cloud는 잠들었다 깨면 저장 공간이 초기화됩니다. 만든 카드는 ZIP으로 저장해 두세요. (재게시 방지 기록도 이때 초기화)

---

## 파일 구조

| 파일 | 역할 |
|---|---|
| `streamlit_app.py` | 휴대폰용 화면 (버튼 하나) |
| `pipeline.py` | 전체 흐름: 수집 → 선정 → 원고 → 사진 → 카드 → 업로드 |
| `collector.py` | 세계 뉴스 RSS · 구글 트렌드 수집 |
| `ranking.py` | 같은 사건 묶기 · 화제성 점수 · 골고루 뽑기 |
| `writer.py` | AI 편집장 원고 (OpenAI) / 키 없을 때 기본 원고 |
| `images.py` | 기사 사진 · 위키미디어 사진 찾기 |
| `renderer.py` | 카드 이미지 그리기 |
| `hosting.py` | imgbb / Cloudinary 업로드 |
| `instagram.py` | Instagram Graph API 캐러셀 게시 |
| `run.py` | 명령줄 실행 (예약 실행용) |
| `fonts/` | Pretendard 폰트 (SIL OFL) — 어느 서버에서도 한글이 안 깨지도록 포함 |

## 내 PC에서 실행

```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # 값 채우기 (또는 .env)
streamlit run streamlit_app.py      # 화면으로
python run.py --preview             # 카드만 만들기 → outputs/ 폴더
python run.py                       # 만들고 바로 업로드 (작업 스케줄러/cron에 걸면 매일 자동)
```
