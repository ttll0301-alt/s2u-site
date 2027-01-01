---
name: s2u-journal-sync
description: 노션 '외부 언급(UGC) 수집' DB의 기사·유튜브·인스타 링크를 sustaintoyou.com 저널에 기존 포맷·디자인·JSON-LD·표기 규칙을 깨지 않고 반영하는 루프. "저널 최신화해줘", "노션 UGC 저널에 반영해줘" 요청 시 사용.
---

# S2:U 저널 자동 반영 · 포맷 보호 루프

`sustaintoyou.com` 저장소 전담. 노션 `외부 언급(UGC) 수집` DB에 쌓이는 링크를 홈페이지 저널에
**기존 디자인·구조·AEO/SEO 포맷을 단 한 줄도 깨뜨리지 않고** 반복 최신화한다.

## 이 저장소의 실제 구조 (반영 전 반드시 숙지)

- 홈 `index.html` 의 `const WORKS` 배열 = **자동 생성**. 직접 편집 금지. `profile/index.html` → `scripts/sync-journal.py` 가 생성.
- 저널 상세 페이지 = `journal/sessions/<slug>/index.html`, `journal/projects/<slug>/index.html`.
  새 디자인 이후에는 **상세 HTML이 원본**이다. `scripts/build-blog.py` 는 2027-01-01에 현재 디자인(r7 + 저널 상단 프로그램 선택)과 똑같이 나오도록 맞췄다. 원본 데이터는 `scripts/journal-posts.json`·`scripts/journal-citations.json`. 실행 전후로 `git diff` 를 확인하고, 의도하지 않은 변경이 있으면 되돌린다.
- 인스타 임베드는 `index.html` 의 동적 `caseEmbed` iframe 한 곳에서만 쓰며, 이미 정규화 함수를 거친다.
  저널 상세의 `instagram.com/<계정>/...` 는 **출처/인용 링크**이므로 계정명을 그대로 둔다(임베드 아님).
- `scripts/check-site.py` (기존), `scripts/verify-journal.mjs` (포맷 게이트), `scripts/journal-baseline.json` (기준선).

## 절대 원칙 (위반 금지)

1. **승인 전 배포 금지.** 윤형이 변경 요약표 + 로컬 미리보기를 보고 "승인"하기 전에는 `git push`·배포 금지.
2. **Append-Only.** 기존 사례·영상·출처·셸·CSS를 임의 삭제/리디자인 금지. 신규 Diff와 지정된 정정만 최소 반영.
3. **사실 창작 금지.** 노션·공식 출처에 없는 수치·날짜·장소·파트너명·후기를 지어내지 않는다.
4. **보안·PII 금지.** 토큰·키·비밀번호·개인 전화/이메일·사업자번호·노션 `검수메모` 원문을 산출물·로그·커밋에 넣지 않는다.
5. **구조 존중·안전 병합.** 작업 전 `git status` 와 실제 구조 확인. 기존 파일은 덮어쓰지 말고 diff 병합. 충돌 시 즉시 멈추고 보고.

## "저널 최신화해줘" → 5단계

### 1. 노션 UGC 조회 (읽기 전용)
- 노션 MCP 연결 확인. 실패 시 스크래핑·추정 없이 즉시 중단, "노션 MCP 연결 필요" 보고.
- `외부 언급(UGC) 수집` DB (ID는 공개 저장소에 적지 않는다. 노션에서 이름으로 검색) + 연결 `프로젝트` DB 조회.
- 각 항목: 제목·출처·URL·수집일·프로젝트·공개가능여부·게시대기동의·키워드·검수메모(검수메모는 내부 판별용 읽기만, 산출물에 복사 금지).
- **중복 판별 키**는 프로토콜/호스트 소문자화 + `utm_*`·`igsh`·`fbclid`·`gclid`·`#fragment`·끝 슬래시만 제거하되 **식별 쿼리(`?v=`,`?no=`,`?idxno=`,`?articleId=`)는 보존**. 이미 저널에 있는 키는 제외, 순수 신규만.
- **분류 A/B1/B2/C:**
  - **A** 기존 사례 출처 바로 반영: `공개가능여부=true` + 검수메모 경고 없음 + `프로젝트`가 기존 저널 사례에 매칭(언론·유튜브·파트너/외부 인스타 링크).
  - **B1** 윤형 확인 필요: `공개가능여부=false`, 검수메모 경고 있음, 초상권 확인 필요 등.
  - **B2** 신규 행사 사례 생성 필요: `프로젝트`가 아직 저널 페이지로 없는 신규 행사.
  - **C** 제외: `news.google.com` 중계 URL, 깨진 URL(4xx/5xx), 중복.

### 2. 최소 범위 반영 (포맷 불변)
- **A**: 해당 사례의 상세 HTML에 출처 링크와 JSON-LD `citation` 을 함께 최소 추가. 상세 HTML을 직접 고쳤으면 데이터 파일에도 같은 내용을 넣어 `build-blog.py` 결과와 어긋나지 않게 한다.
- **B1**: 윤형이 이번 턴에 명시 지정한 항목만 A와 동일 처리.
- **B2**: 승인 + (일시·장소·역할·공식 출처 1건 이상·포스터 근거) 전부 확보 시에만 기존 템플릿 복제 생성. 재료 누락 시 생성 금지·보류·누락 재료 요청.
- JSON-LD(`citation`·`BlogPosting`)·`sitemap.xml`·`llms.txt` 함께 갱신. 인스타 임베드 URL은 정규화 형식만.

### 3. 검증·자가수정 루프 (최대 3회)
- `node scripts/verify-journal.mjs` 실행. FAIL 시 원인 파일만 최소 수정 후 재실행.
- 3회 반복에도 FAIL이면 중단. `git reset --hard`·`git checkout --` 로 사용자 변경 덮어쓰기 금지. 수정 파일·diff·실패 항목 보고 후 롤백 여부 확인.
- 기존 `scripts/check-site.py` 도 OK 확인.

### 4. 로컬 미리보기 + 변경 요약표 보고 (여기서 멈춤)
- 로컬 정적 서버(`127.0.0.1` 임의 포트) + 비로그인 브라우저(Playwright/Headless Chromium 가용 시) 1440/390/320px 에서 신규 링크·임베드·가로 오버플로 0px·줄꺾임 확인.
- 보고 4종만: ①신규 반영 표(프로젝트·출처·제목·URL) ②미반영 보류(B1·B2) 표 ③`verify-journal.mjs` 결과(FAIL 0건; 미실행/실기기 항목 분리) ④미리보기 URL + `git status --short`.

### 5. 승인 후 배포 + 기준선 상향
- 윤형이 **"승인"** 한 경우에만 `node scripts/verify-journal.mjs --update-baseline` (하향 시 거부) 후 커밋·푸시(기존 배포 방식).
- 배포 후 `https://sustaintoyou.com/journal/` HTTP 200 + 신규 노출 확인, 1줄 완료 보고.

## 레거시 정비 (별건, 자동 금지)
`--baseline-audit` 가 WARN으로 분리하는 항목(`글로벌 스포츠 브랜드` 등)은
윤형이 건별로 지시할 때만 정비한다. 임의 일괄 수정 금지. 정비 반영 시에도 4단계 승인 게이트를 거친다.
