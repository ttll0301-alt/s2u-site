-- 로컬 Postgres를 Supabase처럼 보이게 하는 최소 대역 (시험 전용. 실제 프로젝트에 실행하지 않음)
create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls;
grant usage on schema public to anon, authenticated, service_role;
-- Supabase는 새 표·함수 권한을 기본으로 열어 둔다. 마이그레이션이 직접 회수하는지 시험하려고 똑같이 맞춘다.
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;

create schema extensions; create extension pgcrypto schema extensions;
create schema auth;
create table auth.users (id uuid primary key default gen_random_uuid(), email text);
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claims', true)::jsonb->>'sub', '')::uuid $$;
create function auth.role() returns text language sql stable as $$ select current_setting('request.jwt.claims', true)::jsonb->>'role' $$;
grant usage on schema auth to anon, authenticated, service_role;

create schema storage;
create table storage.buckets (id text primary key, name text, public boolean, file_size_limit bigint, allowed_mime_types text[]);
create table storage.objects (id uuid, bucket_id text, name text);
create function storage.foldername(name text) returns text[] language sql as $$ select string_to_array(name, '/') $$;

-- 0006의 pg_cron·pg_net: 실제로 아무것도 호출하지 않는다.
create schema cron; create table cron.job (jobname text);
create function cron.schedule(text, text, text) returns bigint language sql as $$ insert into cron.job values ($1); select 1::bigint $$;
create function cron.unschedule(text) returns boolean language sql as $$ delete from cron.job where jobname = $1; select true $$;
create schema net;
create function net.http_post(url text, headers jsonb, body jsonb, timeout_milliseconds int) returns bigint language sql as $$ select 1::bigint $$;
