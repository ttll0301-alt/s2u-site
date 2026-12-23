-- 0009: 확정 뒤 이름 오타 수정 (책임자 전용, 지울 수 없는 기록)
--  확정된 신청의 이름은 rsvp_admin_fix_name으로만, 입장·물품 수령 전에만 바뀐다. 이름 말고는 아무 값도 바꾸지 않는다.

create table if not exists rsvp_name_changes (
  id bigserial primary key,
  registration_id uuid not null references rsvp_registrations(id) on delete cascade,
  old_name text not null,
  new_name text not null,
  reason text not null check (btrim(reason) <> ''),
  actor uuid not null,
  actor_name text,                                   -- 운영자 계정이 나중에 지워져도 누구였는지 남긴다
  at timestamptz not null default clock_timestamp(),
  tx xid8 not null default pg_current_xact_id()      -- 이름 잠금이 '같은 작업에서 남긴 기록'인지 확인하는 값
);
create index if not exists rsvp_name_changes_reg on rsvp_name_changes (registration_id);
alter table rsvp_name_changes enable row level security;
revoke all on rsvp_name_changes from public, anon, authenticated, service_role;
revoke all on sequence rsvp_name_changes_id_seq from public, anon, authenticated, service_role;

-- 권한 회수에 더해, 표 소유자(SQL Editor)의 실수도 막는다. 신청 자체를 파기할 때 함께 지워지는 것만 허용한다.
create or replace function rsvp_name_changes_guard() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if tg_op = 'DELETE' then
    if not exists (select 1 from rsvp_registrations where id = old.registration_id) then return old; end if;
  end if;
  raise exception 'name_history_locked' using hint = '이름 수정 기록은 고치거나 지울 수 없습니다.';
end $$;
drop trigger if exists rsvp_name_changes_guard_t on rsvp_name_changes;
create trigger rsvp_name_changes_guard_t before update or delete on rsvp_name_changes
  for each row execute function rsvp_name_changes_guard();
drop trigger if exists rsvp_name_changes_truncate_t on rsvp_name_changes;
create trigger rsvp_name_changes_truncate_t before truncate on rsvp_name_changes
  for each statement execute function rsvp_name_changes_guard();

-- 0008의 이름 잠금 교체: 누가 바꾸든 같은 작업에서 남긴 기록이 없으면 거절한다.
create or replace function rsvp_name_lock() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if (old.status = 'confirmed'
      or exists (select 1 from rsvp_outbox where registration_id = old.id and kind = 'confirmed'))
     and not exists (select 1 from rsvp_name_changes where registration_id = old.id
                     and old_name = old.name and new_name = new.name and tx = pg_current_xact_id()) then
    raise exception 'name_locked' using hint = '확정 후에는 이름을 바꿀 수 없습니다.';
  end if;
  return new;
end $$;

-- 0001의 상태 재계산: 이름만 바뀐 경우에는 건너뛴다.
-- (확정 뒤 행사가 유료로 바뀌었으면 재계산이 확정을 풀고 문자를 예약하기 때문)
create or replace function rsvp_reg_before() returns trigger
language plpgsql security definer set search_path = public as $$
declare e rsvp_events;
begin
  if tg_op = 'UPDATE' then
    if new.name is distinct from old.name and to_jsonb(new) - 'name' = to_jsonb(old) - 'name' then return new; end if;
  end if;
  select * into e from rsvp_events where id = new.event_id;
  new.updated_at := now();
  new.status := rsvp_calc_status(new, e);
  if new.status = 'confirmed' then
    if tg_op = 'INSERT' then
      new.confirmed_at := now();
    elsif old.status is distinct from 'confirmed' then
      new.confirmed_at := now();
    end if;
  else
    new.confirmed_at := null;
  end if;
  return new;
end $$;

create or replace function rsvp_admin_fix_name(p_reg uuid, p_name text, p_reason text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare r rsvp_registrations; c rsvp_checkins; v_name text; v_reason text := left(btrim(coalesce(p_reason, '')), 200);
begin
  if not coalesce(rsvp_can_manage((select event_id from rsvp_registrations where id = p_reg)), false) then raise exception 'forbidden'; end if;
  -- 보이지 않는 공백만 넣은 이름과, 자모가 풀려 저장된 같은 이름(맥 입력)도 걸러낸다.
  v_name := btrim(regexp_replace(normalize(coalesce(p_name, ''), NFC), '[\s\u00a0\u200b-\u200d\u2060\u3000\u3164\ufeff]+', ' ', 'g'));
  if v_name = '' or length(v_name) > 40 then return rsvp_err('bad_name', '이름을 1~40자로 입력해 주세요.'); end if;
  if v_reason = '' then return rsvp_err('reason_required', '사유를 입력해 주세요.'); end if;

  -- 체크인과 같은 행을 먼저 잠가, 입장·수령 처리와 동시에 일어나도 순서가 하나로 정해지게 한다.
  insert into rsvp_checkins (registration_id) values (p_reg) on conflict do nothing;
  select * into c from rsvp_checkins where registration_id = p_reg for update;
  if c.entry_at is not null or c.goods_at is not null then
    return rsvp_err('checked_in', '입장이나 물품 수령이 끝난 신청은 이름을 바꿀 수 없습니다.');
  end if;
  select * into r from rsvp_registrations where id = p_reg for no key update;
  if r.status <> 'confirmed' then return rsvp_err('not_confirmed', '참여가 확정된 신청만 수정할 수 있습니다.'); end if;
  if v_name = normalize(btrim(r.name), NFC) then return rsvp_err('same_name', '지금 이름과 같습니다.'); end if;

  insert into rsvp_name_changes (registration_id, old_name, new_name, reason, actor, actor_name)
  values (p_reg, r.name, v_name, v_reason, auth.uid(),
          coalesce((select nullif(btrim(name), '') from rsvp_staff where user_id = auth.uid()), (select email from auth.users where id = auth.uid())));
  update rsvp_registrations set name = v_name where id = p_reg;
  perform rsvp_log(r.event_id, p_reg, 'name_fixed', null);
  return jsonb_build_object('ok', true, 'name', v_name);
end $$;

-- 상세 화면: 체크인 시각과 이름 수정 기록
create or replace function rsvp_admin_detail(p_reg uuid) returns jsonb
language plpgsql stable security definer set search_path = public as $$
begin
  if not coalesce(rsvp_can_manage((select event_id from rsvp_registrations where id = p_reg)), false) then raise exception 'forbidden'; end if;
  return jsonb_build_object(
    'entry_at', (select entry_at from rsvp_checkins where registration_id = p_reg),
    'goods_at', (select goods_at from rsvp_checkins where registration_id = p_reg),
    'name_changes', (select coalesce(jsonb_agg(jsonb_build_object('old', old_name, 'new', new_name, 'reason', reason, 'by', actor_name, 'at', at) order by id desc), '[]'::jsonb)
                     from rsvp_name_changes where registration_id = p_reg));
end $$;

revoke execute on function rsvp_name_changes_guard(), rsvp_admin_fix_name(uuid, text, text), rsvp_admin_detail(uuid) from public, anon, authenticated;
grant execute on function rsvp_admin_fix_name(uuid, text, text), rsvp_admin_detail(uuid) to authenticated;
