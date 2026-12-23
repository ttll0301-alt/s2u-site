# 임시 Postgres 클러스터를 만들고 끝나면 지운다. 유닉스 소켓만 열어 네트워크에 노출하지 않는다.
set -euo pipefail
SB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PGHOST="$(mktemp -d /tmp/s2u.XXXXXX)" PGUSER=postgres PGOPTIONS='-c client_min_messages=warning'
initdb -D "$PGHOST/data" -U postgres -A trust -E UTF8 --locale=C >/dev/null
pg_ctl -D "$PGHOST/data" -o "-c listen_addresses='' -k $PGHOST -c fsync=off" -w start >/dev/null
trap 'pg_ctl -D "$PGHOST/data" -m immediate stop >/dev/null; rm -rf "$PGHOST"' EXIT
run() { psql -X -q -v ON_ERROR_STOP=1 "$@"; }
# pg_cron·pg_net은 로컬에 없으므로 create extension 두 줄만 뺀다.
apply() { local db=$1; shift; cat "$@" | grep -vE '^create extension if not exists pg_(cron|net);' | run -d "$db" -1 >/dev/null; }
# 역할은 클러스터 공용이라 두 번째 DB부터는 create role을 뺀다.
newdb() { createdb "$1"; if [ "$(run -Atc "select count(*) from pg_roles where rolname='anon'")" = 0 ]; then run -d "$1" -f "$SB/tests/shim.sql"; else grep -v '^create role' "$SB/tests/shim.sql" | run -d "$1"; fi; }
