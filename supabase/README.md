# S2:U RSVP · 입금 확인 · 자동 문자

홈페이지(GitHub Pages)는 서버가 없는 정적 사이트라서 신청·정원·입금 상태·예약 문자는 **Supabase**에서 처리합니다.
이 저장소는 공개이므로 `rsvp/config.js`에는 공개용 anon 키만 넣고, 문자 업체 키·service_role 키는 Supabase Secrets에만 둡니다.

| 파일 | 역할 |
|---|---|
| `rsvp/index.html` | 참여자용 초대·신청 페이지 (`/rsvp/?e=<주소>` 공통 링크, `&t=<토큰>` 개인 링크) |
| `admin/index.html` | 운영·호스트 화면 (`/admin/`, 이메일 로그인 링크) |
| `supabase/migrations/0001_rsvp.sql` | 테이블, 정원 잠금, 상태 계산, 문자 예약·발송 로직, RLS 권한 |
| `supabase/migrations/0008_rsvp_checkin.sql` | QR 체크인: 폰 등록, 1회용 QR, 입장·수령 기록, 체크인 전용 권한 |
| `supabase/migrations/0009_rsvp_name_fix.sql` | 확정 뒤 이름 오타 수정과 지울 수 없는 기록 |
| `supabase/functions/rsvp-otp` | 체크인 인증번호 문자를 바로 보내는 Edge Function |
| `supabase/tests/` | 로컬 시험 (실제 Supabase에 접속하지 않음) |
| `supabase/functions/sms-dispatch` | 5분마다 실행되어 예약 문자를 처리하는 Edge Function |
| `supabase/functions/_shared/sms.ts` | 문자 업체 어댑터 (Solapi, 개발용 console) |

## 설정 순서 (직접 해주셔야 하는 부분)

1. **Supabase 프로젝트 생성** (supabase.com, 리전은 Seoul 권장).
2. **DB 적용**: SQL Editor에서 `migrations/` 안의 파일을 번호 순서대로(또는 `setup-all.sql` 하나를) 실행. `setup-all.sql`은 마이그레이션을 그대로 이어 붙인 파일이라, 새 마이그레이션을 추가하면 `cat supabase/migrations/*.sql > supabase/setup-all.sql`로 다시 만듭니다.
3. **Auth 설정** (Authentication → Providers/URL):
   - Site URL: `https://sustaintoyou.com`, Redirect URLs에 `https://sustaintoyou.com/admin/` 추가.
   - 첫 로그인을 마친 뒤 **Allow new users to sign up 끄기**. 이후 담당자는 Dashboard → Authentication → Users → Invite user로 추가합니다. (가입해도 `rsvp_staff`에 없으면 아무 데이터도 볼 수 없지만, 불필요한 계정을 막기 위함)
4. **첫 관리자 지정**: `/admin/`에서 본인 이메일로 로그인 링크를 받아 한 번 로그인한 뒤 SQL Editor에서
   ```sql
   insert into rsvp_staff (user_id, role, name)
   select id, 'admin', '대표' from auth.users where email = 'you@example.com';
   ```
5. **사이트 연결**: Project Settings → API의 `Project URL`과 `anon public` 키를 `rsvp/config.js`에 넣고 커밋·푸시. (`service_role` 키는 절대 넣지 않음)
6. **Edge Function 배포**: `supabase functions deploy sms-dispatch --no-verify-jwt` (Supabase CLI). 함수가 `x-cron-secret` 헤더로 자체 인증하므로 JWT 검사는 끕니다.
7. **5분 주기 실행**: `0006_rsvp_cron.sql`이 pg_cron 작업(`rsvp-dispatch`)과 호출 비밀값(DB `rsvp_settings.cron_secret`, 무작위 생성)을 만듭니다. Secrets에 따로 넣을 값은 없습니다.
8. **담당자 권한**: 행사 담당자는 로그인 후 관리자가 `select rsvp_admin_grant('host@example.com', '<행사 id>');`로 행사별 권한을 부여합니다. 담당자는 배정된 행사만 보입니다(RLS).

## 실제 문자 발송을 켜기까지 (모두 만족해야 발송됨)

1. Solapi 가입, 발신번호 등록(통신사 인증), 충전.
2. `supabase secrets set SMS_MODE=live SOLAPI_API_KEY=… SOLAPI_API_SECRET=… SMS_FROM=<등록한 발신번호>`
3. 운영 화면 → 해당 행사 → 문자 탭에서 문구·대상 확인 후 **실발송 켜기** (행사별).

셋 중 하나라도 빠지면 문자는 만들어져 이력에 `테스트 기록 (미발송)`으로만 남습니다.
처음에는 본인 번호만 등록한 행사로 초대 → 신청 → 입금 확인 → 확정 문자까지 한 번 돌려 보세요.

## 동작 규칙 요약

- **확정 조건**: 참여 신청 + 필수 동의 + 자리 확보 + (무료 | 참가비 면제 | 운영자 입금 확인). 신청자의 "입금했어요"는 `입금 확인 요청`으로만 기록됩니다.
- **정원**: 신청·취소·만료 처리는 행사 행을 잠근 뒤 진행해 동시 신청에도 정원을 넘지 않습니다. 입금 대기자 자리는 `입금 기한`과 `확보 시간(N시간)` 중 이른 시점까지 유지되고, 이후 자동 해제되어 대기자가 순서대로 올라옵니다. 단 `입금 확인 요청`·`확인 필요` 상태는 운영자 검토 대상이라 자동 해제하지 않습니다.
- **미입금 안내**: 기본 D-3·D-2·D-1 오전 10시(KST). 5분마다 "지금 보낼 회차가 있는지"를 계산하므로 행사 일정을 바꾸면 자동으로 새 일정이 반영됩니다. 정해진 시각 이후에 신청한 사람은 그 회차를 건너뛰고, 서버가 멈췄다가 돌아와도 3시간이 지난 회차는 보내지 않습니다. 접수 안내와의 최소 간격(기본 6시간) 안이면 그 회차는 건너뜁니다.
- **발송 안전장치**: 동일 행사·참여자·종류·회차는 `dedupe_key`로 중복 방지, 발송 직전 최신 상태 재확인, 실패 시 5·15·60분 간격 재시도 후 `failed`, 운영 화면에서 수동 재시도.
- **`업체 접수`는 수신 보장이 아닙니다.** 이력의 `sent`는 문자 업체가 요청을 받았다는 뜻이며, 단말기 도착 여부(수신 결과)는 아직 조회하지 않습니다.

## 포스터 · 자리판

- 운영 화면 → 행사 → **포스터** 탭: 행사 정보로 포스터를 그립니다. 크기는 RSVP 대표 4:3(1600×1200), 인스타 피드 4:5(1080×1350), 스토리 9:16(1080×1920)이고, 배경은 레이스 번호표·붉은 원·속도선·사진 중에서 고릅니다. RSVP 링크 QR이 들어갑니다. 'RSVP 대표 이미지로 적용'을 누르면 Storage(`rsvp-posters`)에 올린 뒤 신청 페이지 상단 이미지로 연결합니다.
- 신청 페이지 **자리판**: 정원만큼 자리가 그려지고, 자리를 잡은 사람 수만큼 칸이 켜집니다. 본인 자리는 빨간색으로 표시됩니다. 이름은 노출하지 않고 개수만 보여줍니다. 입금 대기 중인 사람도 자리를 잡은 것으로 칩니다.

## QR 체크인

1. 확정자가 개인 링크를 열고 신청 번호로 받은 인증번호를 한 번 입력하면 그 폰의 브라우저가 등록됩니다.
2. 등록된 폰에만 QR이 뜨고 30초마다 바뀝니다. 코드는 40초 뒤 만료되고 한 번만 쓸 수 있으며, 판정은 서버가 합니다.
3. 직원은 `/admin/`의 **체크인**에서 `입장`이나 `물품 수령`을 고르고 카메라로 찍습니다. 두 항목은 따로 기록되고 각각 1인 1회입니다.
4. 폰 방전·QR 오류는 책임자(admin·host)가 이름을 찾아 사유를 적고 처리합니다. 폰을 바꾼 사람은 같은 곳에서 **폰 등록 초기화**를 누릅니다.

- **켜는 순서**: 0008·0009 적용 → `supabase functions deploy rsvp-otp`(JWT 검사는 켠 채로) → 화면 배포 → 행사의 체크인 탭에서 **QR 체크인 켜기**. 켜기 전에는 신청자 화면이 그대로입니다. 인증번호 문자는 위 실발송 조건 세 가지를 모두 갖춰야 나갑니다. 시험 모드에서는 인증번호가 함수 로그에만 남습니다.
- **인증번호 제한**: 유효 5분, 입력 5번, 재발송 60초 간격, 24시간 안에 5번. 등록 초기화를 하면 횟수도 풀립니다.
- **체크인 담당자**: `/admin/`에 한 번 로그인하게 한 뒤, 관리자가 체크인 탭에서 이메일로 추가합니다. 배정된 행사의 이름과 상태만 볼 수 있습니다. 행사가 끝나면 SQL Editor에서 `delete from rsvp_staff where role = 'checkin';`으로 회수합니다.
- **확정 뒤 이름 오타**는 책임자(admin·host)만 현황 탭 → 신청자 **상세** → **이름 수정**에서 고칩니다. 사유가 필요하고, 입장이나 물품 수령이 끝나면 고칠 수 없습니다. 대리 수령이나 양도 용도로 쓰지 않습니다. 수정 전후 이름·사유·처리자·시각이 `rsvp_name_changes`에 남으며, SQL Editor에서도 일반 명령으로는 이 기록을 고치거나 지울 수 없고 기록 없이 이름만 바꿀 수도 없습니다. 신청 자체를 파기하면 기록도 함께 지워집니다.
- **막지 못하는 것**: 폰을 통째로 빌려준 경우, 신청자가 인증번호까지 알려 준 경우, QR을 40초 안에 실시간으로 전달해 먼저 찍은 경우.
- 아이폰 사파리는 오래 방문하지 않은 사이트의 저장값을 지울 수 있어, 화면에서 행사 전날이나 당일 등록을 권합니다.

## 시험용 DB

**내 컴퓨터(기본)**: PostgreSQL, node, deno가 있으면 됩니다. 임시 DB는 끝나면 지워집니다.
```bash
supabase/tests/run.sh      # 마이그레이션·권한·중복 처리 자동 시험
supabase/tests/local.sh    # 가짜 데이터로 화면을 직접 열어 보기 (출력되는 주소로 접속)
```

**별도 Supabase 프로젝트(실제 폰·카메라 시험용)**
1. 새 프로젝트를 만들고 SQL Editor에서 `setup-all.sql`을 실행합니다.
2. **바로 이어서** 주소를 시험 프로젝트로 바꿉니다. 기본값은 실제 운영 주소입니다.
   ```sql
   update rsvp_settings set value = 'https://<시험 ref>.supabase.co/functions/v1/sms-dispatch' where key = 'dispatch_url';
   update rsvp_settings set value = 'https://<시험 화면 주소>' where key = 'site_base';
   ```
3. `supabase functions deploy sms-dispatch --no-verify-jwt --project-ref <시험 ref>`와 `supabase functions deploy rsvp-otp --project-ref <시험 ref>`를 실행합니다. `SMS_MODE`는 넣지 않습니다.
4. `rsvp/config.js`는 시험용 사본에서만 바꾸고 커밋하지 않습니다. 카메라는 https 주소에서만 열립니다. 실제 신청자 정보는 넣지 않습니다.

## 백업과 복구

백업 파일에는 이름·연락처가 들어 있습니다. 저장소 밖의 암호화된 곳에 두고 보관 기간이 지나면 지웁니다. `DB_URL`은 Dashboard → Connect의 Session pooler 주소이며, `pg_dump`는 서버와 같거나 높은 버전을 씁니다.

```bash
# 백업: 마이그레이션 적용 직전과 행사 전날
pg_dump "$DB_URL" --data-only --schema=public --no-owner -f ~/s2u-backup-$(date +%Y%m%d-%H%M).sql
```

복구는 현재 데이터를 지우고 백업 시점으로 되돌립니다. 시험용 프로젝트에 먼저 해 보고, 실행 직전 상태도 한 번 더 백업하세요.
1. 문자 발송을 멈춥니다: `select cron.unschedule('rsvp-dispatch');`
2. 되돌립니다. `replica` 설정이 트리거를 꺼서 확정 문자가 다시 예약되지 않게 하고, 이름 수정 기록까지 복구할 수 있게 합니다. 순서를 바꾸지 마세요.
   ```bash
   T=$(psql "$DB_URL" -Atc "select string_agg(format('%I', tablename), ',') from pg_tables where schemaname = 'public' and tablename like 'rsvp\_%'")
   psql "$DB_URL" -v ON_ERROR_STOP=1 --single-transaction -c "set session_replication_role = replica" -c "truncate $T" -f <백업 파일>
   ```
3. 신청 수와 확정 수를 확인하고 `select * from rsvp_outbox where status in ('queued', 'sending');`에 다시 나가면 안 되는 문자가 없는지 봅니다.
4. 발송을 다시 켭니다: `select cron.schedule('rsvp-dispatch', '*/5 * * * *', 'select public.rsvp_cron_dispatch()');`

운영자 로그인 계정(`auth.users`)과 포스터 이미지(Storage)는 이 백업에 없습니다. 다른 프로젝트로 옮길 때는 운영자를 다시 초대하고 권한을 새로 줍니다.

## 행사 홈페이지 연결

`index.html`의 `events` 배열 항목에 `rsvp:'<행사 주소>'`를 넣으면 메인 사이트 행사 카드에 "RSVP · 신청하기" 버튼이 생깁니다.

## 아직 검증하지 못했거나 구현하지 않은 것

- 2026.10.30 Supabase 프로젝트(Seoul)에 0001–0005 적용 완료. DB에서 신청→입금 대기→입금 확인→확정, 정원 초과 대기, 중복 번호 차단, 취소 시 대기자 승격, 자리판 집계를 확인했습니다. 2026.10.30 `sms-dispatch` 배포·5분 주기 실행 시작(테스트 모드). 접수·확정 문구가 실제 값으로 만들어져 `테스트 기록 (미발송)`으로 남는 것과 잘못된 비밀값 호출이 401로 막히는 것을 확인했습니다.
- QR 체크인은 로컬 임시 DB와 크로미움·웹킷 화면 시험까지 했습니다. 실제 아이폰·안드로이드 카메라, 실제 Supabase, 실제 인증번호 문자는 시험하지 않았습니다.
- Solapi 연동 코드는 공개 문서 기준으로 작성했고 실제 계정으로 호출해 보지 않았습니다.
- **결제(PG)·가상계좌 자동 입금 확인은 없습니다.** 연동할 때는 업체 웹훅을 받는 Edge Function에서 서명을 검증한 뒤 `rsvp_system_record_payment(신청id, 금액, 업체명, 거래번호, 입금자명)`를 service_role로 호출하면 됩니다. 같은 거래번호는 한 번만 반영되고, 금액 부족·이름 불일치·중복은 확정하지 않고 '확인 필요'로 표시합니다.
- 스팸·봇 방어는 허니팟과 행사별 신청 속도 제한(행사 설정, 기본 1분 20건)뿐입니다. 공통 링크를 SNS에 공개하면 Cloudflare Turnstile 같은 캡차를 추가하세요.
- 신청 확인 링크(토큰)는 평문으로 DB에 저장됩니다(전화번호와 같은 수준으로 보호됨). 문자로 받은 링크를 가진 사람은 그 신청을 보고 고칠 수 있습니다.
- 동의 문구 기본값은 초안입니다. 개인정보 보유기간·위탁(문자 업체) 고지 등은 법률 검토 후 수정하세요. 광고성 문자 발송 동의(선택)는 기록만 하며 이 시스템은 광고성 문자를 보내지 않습니다.
- 요청서의 "8. 구현 우선순위" 이후 내용이 붙여넣기에서 잘려 있어 반영하지 못했습니다.
