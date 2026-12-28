-- 0100: 홈페이지 'Join the Waitlist' 이메일 저장
--  방문자(anon)는 site_waitlist_join()으로 등록만 가능. 명단 조회·삭제는 관리자(rsvp_is_admin)만.
create table if not exists site_waitlist (
  id uuid primary key default gen_random_uuid(),
  email text not null check (char_length(email) between 6 and 254),
  source text not null default 'home',
  consent_privacy_at timestamptz not null default now(),
  consent_marketing_at timestamptz not null default now(),
  consent_version text not null default 'v1',
  created_at timestamptz not null default now()
);
create unique index if not exists site_waitlist_email_key on site_waitlist (lower(email));
create index if not exists site_waitlist_created_idx on site_waitlist (created_at desc);

alter table site_waitlist enable row level security;
revoke all on site_waitlist from public, anon, authenticated;
grant select, delete on site_waitlist to authenticated;
drop policy if exists waitlist_admin_read on site_waitlist;
create policy waitlist_admin_read on site_waitlist for select to authenticated using ((select rsvp_is_admin()));
drop policy if exists waitlist_admin_delete on site_waitlist;
create policy waitlist_admin_delete on site_waitlist for delete to authenticated using ((select rsvp_is_admin()));

-- 이미 등록된 이메일도 같은 응답을 준다(등록 여부가 밖으로 드러나지 않도록).
create or replace function site_waitlist_join(p_email text, p_privacy boolean, p_marketing boolean, p_hp text default '')
returns text language plpgsql security definer set search_path = public as $$
declare v_email text := lower(btrim(coalesce(p_email, '')));
begin
  if coalesce(p_hp, '') <> '' then return 'ok'; end if;
  if char_length(v_email) not between 6 and 254 or v_email !~ '^[^@\s,;<>"]+@[^@\s,;<>"]+\.[^@\s,;<>".]{2,}$' then return 'invalid_email'; end if;
  if p_privacy is not true or p_marketing is not true then return 'consent_required'; end if;
  if (select count(*) from site_waitlist where created_at > now() - interval '1 minute') >= 30 then return 'rate_limited'; end if;
  insert into site_waitlist (email) values (v_email) on conflict (lower(email)) do nothing;
  return 'ok';
end $$;
revoke execute on function site_waitlist_join(text, boolean, boolean, text) from public, authenticated;
grant execute on function site_waitlist_join(text, boolean, boolean, text) to anon, authenticated;
