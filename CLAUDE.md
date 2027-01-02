# S2:U (Sustain to You) site

Live: https://sustaintoyou.com — GitHub Pages, repo `ttll0301-alt/s2u-site`, branch `main`, served from `/`.
Single-file static site (`index.html`) with data arrays inline. No build step. Every push to `main` goes live in ~1 min.

## Where things live (index.html)

| Request | Edit | Array |
|---|---|---|
| 운동 프로그램 반영 | `sessions` | around line 1443 |
| 행사 추가/수정 | `events` | around line 1502 |
| 사진 세션 | `photoSessions` | around line 1860 |
| 영상/아카이브 (JOURNAL) | `WORKS` — **auto-generated, don't hand-edit** | see below |

### JOURNAL is generated from the profile (소개서)

`WORKS` in `index.html` is rebuilt by `scripts/sync-journal.py` from `profile/index.html` → `#sessions`
(each `article.feature` = one entry; films attach to the matching feature or become their own entry).
- New session / edit text → edit the profile only. The journal follows.
- Values the profile doesn't have (Instagram link, place) or old FYF items not in the profile → `scripts/journal-extra.json` (`overrides` by profile title, `manual` list).
- `.github/workflows/sync-journal.yml` runs the script on every push to `main` that touches those files and commits `index.html` if it changed. Locally: `python3 scripts/sync-journal.py`.

Line numbers drift: `grep -n "const sessions\|const events\|const photoSessions\|const WORKS" index.html`.
Copy an existing entry's shape exactly when adding one; keep date format `YYYY.MM.DD`.

### 홈 메뉴 (2026-12-29 윤형 결정)

ABOUT · COMMUNITY · PLAYLIST · JOURNAL. PRODUCT는 메뉴에서만 숨김(화면과 `#product` 주소는 유지, 다시 켜려면 주석 해제). **2027-01-02 윤형 결정:** FOR BRANDS는 메뉴(홈·저널 오버레이+viewbar)에서 숨김. 내용('여섯 가지 방식')은 `journal/index.html`의 `#for-brands` 섹션(production-shell.css `.fb-*` 재사용)으로 옮겨 일원화했고, 옛 `#for-brands` 주소는 `/journal/#for-brands`로 리다이렉트. 홈 `index.html`의 FOR BRANDS 섹션(`data-view="brands"`)은 비활성 보존(도달 불가). 커뮤니티 '이벤트 기록' 탭도 같은 날 숨김(기록은 저널로 일원화, panelEvents 비활성 보존). PROGRAMS는 ABOUT 안(`#programs`)으로 합침. **2027-01-01 윤형 결정:** 네 프로그램 카드(BUILD · ENGINE · MOVEMENT · RECOVERY)는 `journal/index.html` 맨 위(`/journal/#programs`)로 옮겨 기록 필터로 쓰고, ABOUT에는 소개 문구와 이동 버튼만 둔다. 사례 분류는 카드의 `data-program`(`|`로 여러 개). 메뉴를 바꾸면 `index.html`과 `journal/index.html`(탭 바 + 오버레이 메뉴)을 함께 고친다. 결제하기 버튼은 FOR BRANDS 탭에서 숨김. 머천다이즈의 "글로벌 스포츠 브랜드" 문구는 그대로 유지.

## Media

- Files sit in the repo root next to `index.html`; videos as `.mp4` with a same-name `.jpg` poster (`fyf-<slug>.mp4` / `.jpg`).
- Keep each file well under 100 MB (GitHub hard limit); aim for videos < 5 MB, photos < 300 KB.
- Resize photos with `sips -Z 1600 in.jpg --out out.jpg` (no ffmpeg installed).

## Tools

- `scripts/prep-media.sh <slug> <files...>` — resize photos, copy video + poster, then runs the check.
- `scripts/check-site.py` — must print OK before every push (missing media, >95 MB files, CNAME, data arrays).
- `scripts/export-content.py` — refreshes `~/s2u-data/` (content-bank.md, works.csv, partners.csv) for captions, pitches, newsletters. Private, outside the repo.
- Skills (user-level): `s2u-ship` (apply + deploy + verify), `s2u-media`, `s2u-content` (drafts only, never posts).

## Ship it

```
cd ~/s2u-site
git pull --rebase
# edit index.html / add media
git add -A && git commit -m "<what changed>" && git push
```

Push uses the repo deploy key (`~/.ssh/s2u_deploy`, host alias `github-s2u`). Never use or ask for account passwords/tokens.
After pushing, verify: `curl -s https://sustaintoyou.com | grep -c "<new title>"` (allow ~1 min).

## RSVP (행사 초대·신청·입금 확인·자동 문자)

Separate from the static site: `rsvp/` (participant page), `admin/` (host console), `supabase/` (SQL + Edge Function). Backend is Supabase; setup and rules in `supabase/README.md`. `rsvp/config.js` holds only the public URL/anon key (empty = feature off). SMS keys live in Supabase secrets, never in the repo.

## Do not touch

- `CNAME` (domain binding), DNS, GitHub Pages settings.
- `index (1).html` is an old copy; ignore it.
- This repo is public: nothing private in commits or in this file.

## S2:U 저널 불변 규칙

저널(홈 `WORKS` + `journal/**`) 작업 시 영구 고정. 위반 금지. 전용 루프는 `.claude/skills/s2u-journal-sync` + `scripts/verify-journal.mjs`.

- **하우스 디자인 토큰 불변:** 배경 `#0c0c0d`(`--off-black`), 보조 `#141416`(`--black-2`), 본문 `#f4f2ed`(`--bone`), 신호색 2종만(움직임 `#ff3d2e`, 회복 `#5b93d6`), 폰트 `Bebas Neue` + `Pretendard`, 헤어라인 구획(`1px solid rgba(244,242,237,0.14)`). 둥근 SaaS 카드·과장 마케팅 슬롭·내부 SEO 용어(`ANSWER CAPSULE`, `Tier B`, `handoff/`, `manifest.sha256`) 화면 노출 금지.
- **대외 표기 규칙 (2026-12-26 현행):**
  1. 팔로우·홍보 링크는 공식 인스타그램 **`@s2useoul`** (`https://www.instagram.com/s2useoul/`)만. FYF(`@findurflow__`)는 S2:U 자체 게시물과 섞지 않고 **'FYF 커뮤니티'** 로 따로 묶어 표기한다(2026-12-29 윤형 결정). `자체 게시물 · findurflow__` 표기 금지.
  2. 코치 직함 고정: **임창현 = "S2:U 퍼포먼스 디렉터"** (2027-01-03 윤형 확정, 옛 표기 "나이키 트레이닝 코치" 사용 금지), **정다움 = "S2:U 대표 코치"** (`JD SPEEDLAB 대표` 아님).
  3. 브랜드 정의 문장 유지: *"S2:U는 운동을 끝까지 설계한다. 깨우는 것부터 회복까지, 한 세션이 한 공연처럼 마무리된다."*
  4. 파트너사 실명 표기 허용(가민 등을 "글로벌 스포츠 브랜드"로 억지 치환하지 않음). `RE:COV SESSION · 숨결` 상세의 `르 라보(LE LABO)` 제품 표기는 그대로 유지한다(2026-12-29 윤형 결정).
- **Instagram 링크·임베드 정규화 (2026-12-28~29):**
  - iframe 삽입은 공통 함수에서 호스트(`instagram.com`/`www.instagram.com`) 검증 후 계정명 경로·쿼리·`#fragment` 제거 → 반드시 `https://www.instagram.com/{p|reel}/{코드}/embed/` (코드 대소문자 보존, `/embed/` 1회)로만. 유효하지 않으면 iframe 없이 원문 버튼·정보만.
  - `인스타그램에서 보기` 원문 버튼은 등록 원문 URL을 `target="_blank" rel="noopener noreferrer"` 로 그대로. 저널 상세의 출처/인용 `instagram.com/<계정>/...` 링크는 임베드가 아니므로 계정명 유지.
- **미디어·필터·접근성·기준선:** 초기 진입 MP4 자동 로드 0건·동시 재생 최대 1편·무음 원본에 가짜 소리 버튼 금지. 빈 필터(결과 0건) 버튼 노출 금지. 모든 사례는 공식 출처 링크 1건 이상 + 출처 목록↔JSON-LD(`citation`/`BlogPosting`) 100% 일치. 새 페이지 추가 시 `sitemap.xml`·`llms.txt` 동시 갱신. `scripts/journal-baseline.json` 임의 하향·재생성 금지(승인 배포 시 `--update-baseline` 상향만).
