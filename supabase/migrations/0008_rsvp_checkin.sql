-- 0008: QR 체크인 (폰 등록 · 30초마다 바뀌는 QR · 입장/물품 수령 기록 · 체크인 전용 권한)
--  흐름: 확정자의 개인 링크 → 신청 번호로 문자 인증번호 1회 → 그 폰(브라우저)에 기기 비밀값 저장 → 등록된 폰만 QR 발급
--  QR에는 서버가 만든 1회용 코드만 들어간다. 만료·재사용 판정은 모두 이 파일의 함수가 서버 시각으로 한다.
--  인증번호·기기 비밀값·QR 코드는 sha256 해시로만 저장한다.
--  행사별 checkin_enabled를 켜기 전에는 신청자 화면에 아무 변화가 없다.

-- ------------------------------------------------------------
-- 1) 권한: 체크인 전용 역할
-- ------------------------------------------------------------
alter table rsvp_staff drop constraint if exists rsvp_staff_role_check;
alter table rsvp_staff add constraint rsvp_staff_role_check check (role in ('admin', 'host', 'checkin'));

-- 표 읽기(RLS)와 운영 함수는 모두 이 함수로 판정한다. 배정만으로 통과하던 조건에 host를 명시해 checkin을 막는다.
create or replace function rsvp_can_manage(p_event uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (
    select 1 from rsvp_staff s
    where s.user_id = auth.uid()
      and (s.role = 'admin'
           or (s.role = 'host'
               and exists (select 1 from rsvp_staff_events se where se.user_id = s.user_id and se.event_id = p_event)))
  );
$$;

create or replace function rsvp_can_checkin(p_event uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select rsvp_can_manage(p_event) or exists (
    select 1 from rsvp_staff s join rsvp_staff_events se on se.user_id = s.user_id
    where s.user_id = auth.uid() and s.role = 'checkin' and se.event_id = p_event);
$$;

create or replace function rsvp_admin_grant(p_email text, p_event uuid, p_role text default 'host') returns void
language plpgsql security definer set search_path = public as $$
declare uid uuid; v_role text := case when p_role in ('admin', 'checkin') then p_role else 'host' end; v_now text;
begin
  if not rsvp_is_admin() then raise exception 'forbidden'; end if;
  select id into uid from auth.users where lower(email) = lower(p_email);
  if uid is null then raise exception 'user_not_found: 먼저 해당 이메일로 /admin/ 로그인을 한 번 하도록 안내하세요'; end if;
  insert into rsvp_staff (user_id, role) values (uid, v_role) on conflict (user_id) do nothing;
  select role into v_now from rsvp_staff where user_id = uid;
  -- 역할은 계정당 하나다. 체크인 전용으로 배정하려다 host 권한을 주는 일(또는 그 반대)을 막는다.
  if v_now <> v_role and 'checkin' in (v_now, v_role) then
    raise exception 'role_conflict: 이미 % 권한이 있는 계정입니다', v_now;
  end if;
  if p_event is not null then
    insert into rsvp_staff_events (user_id, event_id) values (uid, p_event) on conflict do nothing;
  end if;
end $$;

-- ------------------------------------------------------------
-- 2) 표: 직접 읽기 권한은 아무에게도 주지 않는다 (아래 함수로만 접근)
-- ------------------------------------------------------------
alter table rsvp_events add column if not exists checkin_enabled boolean not null default false;

create table if not exists rsvp_checkins (
  registration_id uuid primary key references rsvp_registrations(id) on delete cascade,
  otp_hash text,
  otp_expires_at timestamptz,
  otp_attempts int not null default 0,
  otp_sent_at timestamptz,
  otp_sent_count int not null default 0,
  device_hash text,
  device_at timestamptz,
  entry_at timestamptz,     -- 입장
  goods_at timestamptz      -- 물품 수령 (1인 1회)
);

create table if not exists rsvp_qr_codes (
  code_hash text primary key,
  registration_id uuid not null references rsvp_registrations(id) on delete cascade,
  expires_at timestamptz not null,
  used_at timestamptz
);
create index if not exists rsvp_qr_reg on rsvp_qr_codes (registration_id);

alter table rsvp_checkins enable row level security;
alter table rsvp_qr_codes enable row level security;
revoke all on rsvp_checkins, rsvp_qr_codes from public, anon, authenticated;

-- ------------------------------------------------------------
-- 3) 확정 뒤 이름 잠금
--    취소 후 재신청으로 우회하지 못하게, 확정 안내가 한 번이라도 만들어진 신청은 계속 잠근다.
--    SQL Editor(역할 없음)에서는 운영자가 오타를 고칠 수 있다.
-- ------------------------------------------------------------
create or replace function rsvp_name_lock() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if auth.role() in ('anon', 'authenticated')
     and (old.status = 'confirmed'
          or exists (select 1 from rsvp_outbox where registration_id = old.id and kind = 'confirmed')) then
    raise exception 'name_locked' using hint = '확정 후에는 이름을 바꿀 수 없습니다.';
  end if;
  return new;
end $$;
drop trigger if exists rsvp_name_lock_t on rsvp_registrations;
create trigger rsvp_name_lock_t before update on rsvp_registrations
  for each row when (new.name is distinct from old.name) execute function rsvp_name_lock();

-- ------------------------------------------------------------
-- 4) 신청자: 폰 등록과 QR
-- ------------------------------------------------------------
create or replace function rsvp_sha(p text) returns text
language sql immutable set search_path = public as $$ select encode(sha256(convert_to(p, 'UTF8')), 'hex') $$;

-- 개인 링크가 체크인 대상인지 확인한다. 통과하면 err가 null이다.
create or replace function rsvp_checkin_gate(p_slug text, p_token text, out reg uuid, out err jsonb)
language plpgsql stable security definer set search_path = public as $$
declare e rsvp_events; v_status text;
begin
  select * into e from rsvp_events where slug = p_slug and status in ('open', 'closed');
  select id, status into reg, v_status from rsvp_registrations where event_id = e.id and token = p_token;
  if reg is null then err := rsvp_err('invalid_link', '유효하지 않은 링크입니다.');
  elsif not e.checkin_enabled then err := rsvp_err('disabled', '체크인을 사용하지 않는 행사입니다.');
  elsif v_status <> 'confirmed' then err := rsvp_err('not_confirmed', '참여가 확정된 뒤에 사용할 수 있습니다.');
  end if;
end $$;

-- 인증번호 발급. 원문은 문자를 보낼 Edge Function(service_role)에만 돌려준다.
-- 제한: 60초 간격, 24시간 안에 5번, 유효 5분, 번호당 입력 5번.
create or replace function rsvp_otp_issue(p_slug text, p_token text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare g record; c rsvp_checkins; r rsvp_registrations; v_code text; v_count int;
begin
  select * into g from rsvp_checkin_gate(p_slug, p_token);
  if g.err is not null then return g.err; end if;
  insert into rsvp_checkins (registration_id) values (g.reg) on conflict do nothing;
  select * into c from rsvp_checkins where registration_id = g.reg for update;
  if c.device_hash is not null then return rsvp_err('device_registered', '이미 다른 폰에 등록된 신청입니다. 현장 운영진에게 말씀해 주세요.'); end if;
  if c.otp_sent_at > clock_timestamp() - interval '60 seconds' then
    return rsvp_err('too_soon', '인증번호는 1분에 한 번 받을 수 있습니다. 잠시 후 다시 눌러 주세요.');
  end if;
  v_count := case when c.otp_sent_at > now() - interval '24 hours' then c.otp_sent_count else 0 end;
  if v_count >= 5 then return rsvp_err('too_many', '인증번호 요청 횟수를 넘었습니다. 운영진에게 문의해 주세요.'); end if;

  -- random()은 예측할 수 있어 쓰지 않는다. uuid v4의 앞 32비트는 암호학적 난수다.
  v_code := lpad((('x' || left(gen_random_uuid()::text, 8))::bit(32)::bigint % 1000000)::text, 6, '0');
  update rsvp_checkins set otp_hash = rsvp_sha(g.reg || v_code), otp_expires_at = clock_timestamp() + interval '5 minutes',
    otp_attempts = 0, otp_sent_at = clock_timestamp(), otp_sent_count = v_count + 1
  where registration_id = g.reg;
  select * into r from rsvp_registrations where id = g.reg;
  perform rsvp_log(r.event_id, r.id, 'otp_issued', null);
  return jsonb_build_object('ok', true, 'to', r.phone_norm, 'code', v_code,
    'live', (select sms_live from rsvp_events where id = r.event_id));
end $$;

-- 인증번호 확인 → 이 폰의 기기 비밀값을 한 번만 돌려준다.
create or replace function rsvp_otp_verify(p_slug text, p_token text, p_code text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare g record; c rsvp_checkins; v_device text := rsvp_new_token();
begin
  select * into g from rsvp_checkin_gate(p_slug, p_token);
  if g.err is not null then return g.err; end if;
  select * into c from rsvp_checkins where registration_id = g.reg for update;
  if c.device_hash is not null then return rsvp_err('device_registered', '이미 다른 폰에 등록된 신청입니다. 현장 운영진에게 말씀해 주세요.'); end if;
  if c.otp_hash is null or c.otp_expires_at <= clock_timestamp() then
    return rsvp_err('otp_expired', '인증번호가 만료되었습니다. 다시 받아 주세요.');
  end if;
  if c.otp_attempts >= 5 then return rsvp_err('otp_locked', '입력 횟수를 넘었습니다. 인증번호를 다시 받아 주세요.'); end if;
  if p_code is null or c.otp_hash <> rsvp_sha(g.reg || p_code) then
    update rsvp_checkins set otp_attempts = otp_attempts + 1 where registration_id = g.reg;
    return rsvp_err('otp_wrong', '인증번호가 맞지 않습니다. (남은 횟수 ' || 4 - c.otp_attempts || '번)');
  end if;
  update rsvp_checkins set otp_hash = null, otp_expires_at = null, device_hash = rsvp_sha(v_device), device_at = now()
  where registration_id = g.reg;
  perform rsvp_log((select event_id from rsvp_registrations where id = g.reg), g.reg, 'device_registered', null);
  return jsonb_build_object('ok', true, 'device', v_device);
end $$;

-- QR 코드 발급. 화면은 30초마다 새로 받고, 코드는 통신 지연 10초를 더해 40초 뒤 만료된다.
create or replace function rsvp_checkin_qr(p_slug text, p_token text, p_device text default null) returns jsonb
language plpgsql security definer set search_path = public as $$
declare g record; c rsvp_checkins; v_code text;
begin
  select * into g from rsvp_checkin_gate(p_slug, p_token);
  if g.err is not null then return g.err; end if;
  select * into c from rsvp_checkins where registration_id = g.reg;
  if c.device_hash is null or p_device is null or c.device_hash <> rsvp_sha(p_device) then
    return rsvp_err('device_required', '폰 등록이 필요합니다.') || jsonb_build_object('registered', c.device_hash is not null);
  end if;
  delete from rsvp_qr_codes where registration_id = g.reg and expires_at < now() - interval '10 minutes';
  v_code := 'S2U-' || upper(replace(gen_random_uuid()::text, '-', ''));
  insert into rsvp_qr_codes (code_hash, registration_id, expires_at)
  values (rsvp_sha(v_code), g.reg, now() + interval '40 seconds');
  return jsonb_build_object('ok', true, 'code', v_code, 'refresh_sec', 30, 'ttl_sec', 40,
    'entry_at', c.entry_at, 'goods_at', c.goods_at);
end $$;

-- ------------------------------------------------------------
-- 5) 직원: 스캔·검색 (체크인 전용 권한 포함) / 예외 처리·등록 초기화 (admin·host)
--    체크인 권한에는 이름과 상태만 돌려준다.
-- ------------------------------------------------------------
create or replace function rsvp_checkin_events() returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object('id', id, 'title', title, 'starts_at', starts_at) order by starts_at desc), '[]'::jsonb)
  from rsvp_events where status in ('open', 'closed') and rsvp_can_checkin(id);
$$;

-- 입장/수령 기록. 행을 잠그므로 동시에 여러 번 눌러도 한 번만 pass가 나온다. 권한 확인은 호출하는 함수가 한다.
create or replace function rsvp_checkin_mark(p_reg uuid, p_action text, p_reason text default null) returns jsonb
language plpgsql security definer set search_path = public as $$
declare r rsvp_registrations; c rsvp_checkins; v_at timestamptz; v_who jsonb;
begin
  if p_action is null or p_action not in ('entry', 'goods') then raise exception 'bad_action'; end if;
  select * into r from rsvp_registrations where id = p_reg;
  v_who := jsonb_build_object('name', r.name, 'status', r.status);
  if r.status <> 'confirmed' or exists (select 1 from rsvp_events where id = r.event_id and status = 'cancelled') then
    return v_who || jsonb_build_object('result', 'not_confirmed');
  end if;
  insert into rsvp_checkins (registration_id) values (p_reg) on conflict do nothing;
  select * into c from rsvp_checkins where registration_id = p_reg for update;
  v_at := case p_action when 'entry' then c.entry_at else c.goods_at end;
  if v_at is not null then return v_who || jsonb_build_object('result', 'already', 'at', v_at); end if;
  v_at := clock_timestamp();
  if p_action = 'entry' then update rsvp_checkins set entry_at = v_at where registration_id = p_reg;
  else update rsvp_checkins set goods_at = v_at where registration_id = p_reg; end if;
  perform rsvp_log(r.event_id, p_reg, 'checkin_' || p_action, case when p_reason is not null then jsonb_build_object('reason', p_reason) end);
  return v_who || jsonb_build_object('result', 'pass', 'at', v_at);
end $$;

-- result: pass | already(at) | expired | used | not_confirmed | other_event
create or replace function rsvp_checkin_scan(p_event uuid, p_code text, p_action text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare q rsvp_qr_codes; v_done timestamptz; v_name text; v_status text;
begin
  if not rsvp_can_checkin(p_event) then raise exception 'forbidden'; end if;
  if p_action is null or p_action not in ('entry', 'goods') then raise exception 'bad_action'; end if;
  select * into q from rsvp_qr_codes where code_hash = rsvp_sha(p_code) for update;
  if not found or q.expires_at <= clock_timestamp() then return jsonb_build_object('result', 'expired'); end if;
  if not exists (select 1 from rsvp_registrations where id = q.registration_id and event_id = p_event) then
    return jsonb_build_object('result', 'other_event');
  end if;
  if q.used_at is not null then
    select case p_action when 'entry' then c.entry_at else c.goods_at end, r.name, r.status into v_done, v_name, v_status
      from rsvp_registrations r left join rsvp_checkins c on c.registration_id = r.id where r.id = q.registration_id;
    if v_done is null then return jsonb_build_object('result', 'used'); end if;
    return jsonb_build_object('result', 'already', 'at', v_done, 'name', v_name, 'status', v_status);
  end if;
  update rsvp_qr_codes set used_at = clock_timestamp() where code_hash = q.code_hash;
  return rsvp_checkin_mark(q.registration_id, p_action);
end $$;

create or replace function rsvp_checkin_search(p_event uuid, p_q text) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare v_manage boolean := rsvp_can_manage(p_event); v_q text := lower(btrim(coalesce(p_q, '')));
begin
  if not rsvp_can_checkin(p_event) then raise exception 'forbidden'; end if;
  if v_q = '' then return '[]'::jsonb; end if;
  return (select coalesce(jsonb_agg(x.j order by x.name), '[]'::jsonb) from (
    select r.name, jsonb_build_object('id', r.id, 'name', r.name, 'status', r.status, 'entry_at', c.entry_at, 'goods_at', c.goods_at)
      -- 동명이인 구분용 뒷 4자리와 폰 등록 여부는 책임자에게만
      || case when v_manage then jsonb_build_object('phone_tail', right(r.phone_norm, 4), 'device', c.device_hash is not null) else '{}'::jsonb end as j
    from rsvp_registrations r left join rsvp_checkins c on c.registration_id = r.id
    where r.event_id = p_event and position(v_q in lower(r.name)) > 0
    order by r.name limit 30) x);
end $$;

create or replace function rsvp_checkin_manual(p_reg uuid, p_action text, p_reason text) returns jsonb
language plpgsql security definer set search_path = public as $$
begin
  if not coalesce(rsvp_can_manage((select event_id from rsvp_registrations where id = p_reg)), false) then raise exception 'forbidden'; end if;
  if btrim(coalesce(p_reason, '')) = '' then raise exception 'reason_required'; end if;
  return rsvp_checkin_mark(p_reg, p_action, left(btrim(p_reason), 200));
end $$;

-- 폰을 바꿨거나 브라우저 저장값이 지워진 사람: 등록과 인증번호 횟수를 지워 다시 등록하게 한다. 입장·수령 기록은 남긴다.
create or replace function rsvp_checkin_reset_device(p_reg uuid) returns void
language plpgsql security definer set search_path = public as $$
declare v_event uuid := (select event_id from rsvp_registrations where id = p_reg);
begin
  if not coalesce(rsvp_can_manage(v_event), false) then raise exception 'forbidden'; end if;
  update rsvp_checkins set device_hash = null, device_at = null, otp_hash = null, otp_expires_at = null,
    otp_attempts = 0, otp_sent_at = null, otp_sent_count = 0 where registration_id = p_reg;
  delete from rsvp_qr_codes where registration_id = p_reg;
  perform rsvp_log(v_event, p_reg, 'device_reset', null);
end $$;

-- ------------------------------------------------------------
-- 권한
-- ------------------------------------------------------------
revoke execute on function rsvp_can_checkin(uuid), rsvp_name_lock(), rsvp_sha(text), rsvp_checkin_gate(text, text),
  rsvp_otp_issue(text, text), rsvp_otp_verify(text, text, text), rsvp_checkin_qr(text, text, text), rsvp_checkin_events(),
  rsvp_checkin_mark(uuid, text, text), rsvp_checkin_scan(uuid, text, text), rsvp_checkin_search(uuid, text),
  rsvp_checkin_manual(uuid, text, text), rsvp_checkin_reset_device(uuid) from public, anon, authenticated;
grant execute on function rsvp_otp_issue(text, text) to service_role;
grant execute on function rsvp_otp_verify(text, text, text), rsvp_checkin_qr(text, text, text) to anon, authenticated;
grant execute on function rsvp_checkin_events(), rsvp_checkin_scan(uuid, text, text), rsvp_checkin_search(uuid, text),
  rsvp_checkin_manual(uuid, text, text), rsvp_checkin_reset_device(uuid) to authenticated;
