#!/usr/bin/env bash
# 로컬 임시 Postgres로 마이그레이션과 체크인 규칙을 시험한다. 실제 Supabase에는 접속하지 않는다.
# 필요: PostgreSQL 15 이상(initdb, pg_ctl, psql)   사용: supabase/tests/run.sh
. "$(dirname "$0")/lib.sh"
M="$SB/migrations"

cat "$M"/*.sql | cmp - "$SB/setup-all.sql" && echo "ok   setup-all.sql = 마이그레이션 전체"

newdb fresh; for f in "$M"/*.sql; do apply fresh "$f"; done; echo "ok   빈 DB에 0001부터 순서대로"
newdb setup; apply setup "$SB/setup-all.sql"; echo "ok   setup-all.sql 한 번에"
apply setup "$M/0008_rsvp_checkin.sql" "$M/0009_rsvp_name_fix.sql"; echo "ok   0008·0009 재실행"

# 기존 데이터가 있는 DB: 0007까지 → 데이터 → 0008. 신청·문자 행이 하나도 바뀌지 않아야 한다.
newdb old; apply old "$M"/000[1-7]*.sql; run -d old -f "$SB/tests/seed.sql"
snap() { run -d old -Atc "select md5(string_agg(x::text, '|' order by x::text)) from (select r::text x from rsvp_registrations r union all select o::text from rsvp_outbox o union all select s::text from rsvp_staff s) y"; }
before=$(snap); apply old "$M/0008_rsvp_checkin.sql"; apply old "$M/0009_rsvp_name_fix.sql"
[ "$before" = "$(snap)" ] && echo "ok   기존 데이터가 있는 DB에 0008·0009 (신청·문자·운영자 행 그대로)" || { echo "FAIL 기존 데이터가 바뀜"; exit 1; }

run -d old -f "$SB/tests/checkin.sql" 2>&1 | sed -E 's/^psql:[^ ]+ (NOTICE: +)?//'

# 동시 요청: 서로 다른 유효 QR 10개로 한 사람의 물품 수령을 동시에 누른다.
run -d setup -f "$SB/tests/seed.sql"
run -d setup -c "insert into rsvp_qr_codes select rsvp_sha('race'||i), (select id from rsvp_registrations where token=repeat('a',64)), now()+interval '1 minute' from generate_series(1,10) i"
many() { for i in $(seq 10); do run -d setup -At -c "select set_config('request.jwt.claims','{\"role\":\"authenticated\",\"sub\":\"00000000-0000-0000-0000-00000000000a\"}',false)" -c "set role authenticated" -c "select pg_sleep(0.3)" -c "select rsvp_checkin_scan('10000000-0000-0000-0000-000000000001','race$( [ "$2" = same ] && echo 1 || echo $i )','$1')->>'result'" | tail -1 & done; wait; }
r=$(many goods diff | sort | uniq -c | xargs); [ "$r" = "9 already 1 pass" ] && echo "ok   동시 10건(다른 QR) → 물품 수령 1회" || { echo "FAIL 동시 요청: $r"; exit 1; }
run -d setup -c "update rsvp_qr_codes set used_at=null"
r=$(many entry same | sort | uniq -c | xargs); [ "$r" = "9 already 1 pass" ] && echo "ok   동시 10건(같은 QR) → 입장 1회" || { echo "FAIL 동시 요청: $r"; exit 1; }

# 물품 수령이 진행 중일 때 이름 수정을 누르면, 끝날 때까지 기다렸다가 거절해야 한다.
as_admin=(-c "select set_config('request.jwt.claims','{\"role\":\"authenticated\",\"sub\":\"00000000-0000-0000-0000-00000000000a\"}',false)" -c "set role authenticated")
F="(select id from rsvp_registrations where phone_norm='01000000006')"
run -d setup -At "${as_admin[@]}" -c "begin" -c "select rsvp_checkin_manual($F,'goods','x')" -c "select pg_sleep(1)" -c "commit" >/dev/null & sleep 0.4
r=$(run -d setup -At "${as_admin[@]}" -c "select rsvp_admin_fix_name($F,'정정타','x')->>'error'" | tail -1); wait
[ "$r" = checked_in ] && echo "ok   수령과 이름 수정이 겹치면 수정 거절" || { echo "FAIL 겹친 수정: $r"; exit 1; }

# README의 백업·복구 명령이 실제로 되는지: 백업 → 데이터 훼손 → 복구. 복구가 문자를 새로 예약하지 않아야 한다.
sum() { run -d old -Atc "select (select md5(string_agg(r::text,'|' order by id)) from rsvp_registrations r) || (select count(*) from rsvp_outbox) || (select md5(string_agg(c::text,'|' order by registration_id)) from rsvp_checkins c) || (select md5(string_agg(n::text,'|' order by id)) from rsvp_name_changes n)"; }
a=$(sum); pg_dump -d old --data-only --schema=public --no-owner -f "$PGHOST/data.sql"
run -d old -c "delete from rsvp_registrations"
tables=$(run -d old -Atc "select string_agg(format('%I', tablename), ',') from pg_tables where schemaname='public' and tablename like 'rsvp\_%'")
run -d old --single-transaction -c "set session_replication_role = replica" -c "truncate $tables" -f "$PGHOST/data.sql" >/dev/null
[ "$a" = "$(sum)" ] && echo "ok   백업 → 복구 후 신청·문자·체크인 동일" || { echo "FAIL 복구 불일치"; exit 1; }
echo "모두 통과"
