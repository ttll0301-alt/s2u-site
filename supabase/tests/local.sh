#!/usr/bin/env bash
# 로컬 시험 환경: 임시 Postgres + 가짜 Supabase API + 실제 rsvp-otp 함수(시험 모드) + 사이트 화면.
# 실제 Supabase·문자 업체에는 접속하지 않는다. Ctrl+C로 끄면 모두 지워진다.
# 필요: PostgreSQL, node, deno   사용: supabase/tests/local.sh [포트]
#   이어서 화면 시험: PLAYWRIGHT=<playwright 모듈 경로> node supabase/tests/ui.mjs [캡처 폴더]  (이름 수정은 ui-name.mjs)
. "$(dirname "$0")/lib.sh"
export PORT="${1:-8787}"
newdb app; apply app "$SB/setup-all.sql"; run -d app -f "$SB/tests/seed.sql"
run -d app -c "insert into rsvp_staff values ('00000000-0000-0000-0000-00000000000c','checkin'); insert into rsvp_staff_events values ('00000000-0000-0000-0000-00000000000c','10000000-0000-0000-0000-000000000001'); update rsvp_events set checkin_enabled = true where slug = 'test-run'"
export PGDATABASE=app
env -u SOLAPI_API_KEY -u SOLAPI_API_SECRET SMS_MODE=test SMS_PROVIDER=console SUPABASE_URL="http://localhost:$PORT" SUPABASE_SERVICE_ROLE_KEY=service DENO_SERVE_ADDRESS="tcp:127.0.0.1:$((PORT + 1))" \
  deno run --quiet --no-lock --node-modules-dir=none --allow-env --allow-net=localhost,127.0.0.1 "$SB/functions/rsvp-otp/index.ts" > >(tee "$PGHOST/otp.log") 2>&1 &
OTP_PID=$!
trap 'kill $OTP_PID 2>/dev/null; pg_ctl -D "$PGHOST/data" -m immediate stop >/dev/null; rm -rf "$PGHOST"' EXIT
OTP_LOG="$PGHOST/otp.log" node "$SB/tests/server.mjs"
