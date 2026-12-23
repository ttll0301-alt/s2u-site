-- 체크인 규칙 시험. 하나라도 틀리면 예외로 멈춘다. (0008까지 적용 + seed.sql 뒤에 실행)
\set ON_ERROR_STOP 1
create schema t; grant usage on schema t to public;
create function t.eq(label text, got text, want text) returns void language plpgsql as $$
begin if got is distinct from want then raise exception 'FAIL %: got %, want %', label, got, want; end if; raise notice 'ok   %', label; end $$;
create function t.eq(label text, got boolean, want text) returns void language sql as $$ select t.eq(label, got::text, want) $$;
-- 지정한 역할로 SQL 한 줄을 실행하고 결과(또는 오류 문구)를 돌려준다.
create function t.run(p_role text, p_uid text, p_sql text) returns text language plpgsql as $$
declare v text;
begin
  perform set_config('request.jwt.claims', json_build_object('role', p_role, 'sub', p_uid)::text, true);
  execute format('set local role %I', p_role);
  begin execute p_sql into v; exception when others then v := 'ERR ' || sqlerrm; end;
  reset role; perform set_config('request.jwt.claims', '', true);
  return v;
end $$;
create function t.anon(s text) returns text language sql as $$ select t.run('anon', '', s) $$;
create function t.admin(s text) returns text language sql as $$ select t.run('authenticated', '00000000-0000-0000-0000-00000000000a', s) $$;
create function t.host(s text) returns text language sql as $$ select t.run('authenticated', '00000000-0000-0000-0000-00000000000b', s) $$;
create function t.staff(s text) returns text language sql as $$ select t.run('authenticated', '00000000-0000-0000-0000-00000000000c', s) $$;
create function t.svc(s text) returns text language sql as $$ select t.run('service_role', '', s) $$;
create function t.scan(code text, act text, ev int default 1) returns text language sql as $$
  select t.staff(format('select rsvp_checkin_scan(%L, %L, %L)', '10000000-0000-0000-0000-00000000000' || ev, code, act)) $$;
set client_min_messages = notice;

do $$
declare
  A text := repeat('a', 64); B text := repeat('b', 64); W text := repeat('c', 64); D text := repeat('d', 64);
  issue text := 'select rsvp_otp_issue(''test-run'', %L)'; verify text := 'select rsvp_otp_verify(''test-run'', %L, %L)'; qr text := 'select rsvp_checkin_qr(%L, %L, %L)';
  j jsonb; code text; dev text; dev2 text; q1 text; q2 text; rid uuid; s text; i int;
begin
  select id into rid from rsvp_registrations where token = A;
  -- 켜기 전
  perform t.eq('꺼진 행사는 QR 없음', t.anon(format(qr, 'test-run', A, null))::jsonb->>'error', 'disabled');
  perform t.eq('꺼진 행사는 인증번호 없음', t.svc(format(issue, A))::jsonb->>'error', 'disabled');
  update rsvp_events set checkin_enabled = true;

  -- 권한 부여
  perform t.eq('host는 권한을 줄 수 없음', t.host($q$select rsvp_admin_grant('staff@example.com', '10000000-0000-0000-0000-000000000001', 'checkin')::text$q$), 'ERR forbidden');
  perform t.admin($q$select rsvp_admin_grant('staff@example.com', '10000000-0000-0000-0000-000000000001', 'checkin')::text$q$);
  perform t.eq('checkin 역할로 저장', (select role from rsvp_staff where user_id = '00000000-0000-0000-0000-00000000000c'), 'checkin');
  perform t.eq('host 계정을 checkin으로 배정하면 거절', left(t.admin($q$select rsvp_admin_grant('host@example.com', '10000000-0000-0000-0000-000000000002', 'checkin')::text$q$), 17), 'ERR role_conflict');
  perform t.eq('거절된 배정은 남지 않음', (select count(*)::text from rsvp_staff_events where user_id = '00000000-0000-0000-0000-00000000000b'), '1');

  -- 인증번호
  perform t.eq('anon은 인증번호 원문 함수 호출 불가', t.anon(format(issue, A)) like 'ERR permission denied%', 'true');
  perform t.eq('로그인 사용자도 불가', t.admin(format(issue, A)) like 'ERR permission denied%', 'true');
  perform t.eq('미확정자는 인증번호 불가', t.svc(format(issue, W))::jsonb->>'error', 'not_confirmed');
  perform t.eq('다른 행사 주소 + 토큰', t.svc(format(issue, D))::jsonb->>'error', 'invalid_link');
  j := t.svc(format(issue, A))::jsonb; code := j->>'code';
  perform t.eq('인증번호 6자리', (code ~ '^\d{6}$')::text, 'true');
  perform t.eq('원문 저장 안 함', (select (c::text like '%' || code || '%')::text from rsvp_checkins c where registration_id = rid), 'false');
  perform t.eq('60초 안 재발송 거절', t.svc(format(issue, A))::jsonb->>'error', 'too_soon');
  for i in 1..5 loop s := t.anon(format(verify, A, 'x' || i))::jsonb->>'error'; end loop;
  perform t.eq('틀린 번호', s, 'otp_wrong');
  perform t.eq('5번 틀리면 맞는 번호도 거절', t.anon(format(verify, A, code))::jsonb->>'error', 'otp_locked');
  update rsvp_checkins set otp_sent_at = now() - interval '61 seconds' where registration_id = rid;
  code := t.svc(format(issue, A))::jsonb->>'code';
  update rsvp_checkins set otp_expires_at = now() - interval '1 second' where registration_id = rid;
  perform t.eq('만료된 인증번호', t.anon(format(verify, A, code))::jsonb->>'error', 'otp_expired');
  update rsvp_checkins set otp_sent_at = now() - interval '61 seconds', otp_sent_count = 5 where registration_id = rid;
  perform t.eq('24시간 5번 초과', t.svc(format(issue, A))::jsonb->>'error', 'too_many');
  update rsvp_checkins set otp_sent_at = now() - interval '25 hours' where registration_id = rid;
  code := t.svc(format(issue, A))::jsonb->>'code';
  perform t.eq('남의 링크에 쓴 인증번호', t.anon(format(verify, B, code))::jsonb->>'error', 'otp_expired');
  j := t.anon(format(verify, A, code))::jsonb; dev := j->>'device';
  perform t.eq('폰 등록', j->>'ok', 'true');
  perform t.eq('기기 비밀값 원문 저장 안 함', (select (c::text like '%' || dev || '%')::text from rsvp_checkins c where registration_id = rid), 'false');
  perform t.eq('같은 인증번호 재사용', t.anon(format(verify, A, code))::jsonb->>'error', 'device_registered');

  -- 다른 폰
  j := t.anon(format(qr, 'test-run', A, null))::jsonb;
  perform t.eq('다른 폰에서 링크만 열면 QR 없음', (j->>'error') || (j->>'registered') || coalesce(j->>'code', ''), 'device_requiredtrue');
  perform t.eq('틀린 비밀값', t.anon(format(qr, 'test-run', A, 'nope'))::jsonb->>'error', 'device_required');
  perform t.eq('다른 폰은 인증번호도 못 받음', t.svc(format(issue, A))::jsonb->>'error', 'device_registered');

  -- 스캔
  q1 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  perform t.eq('QR 원문 저장 안 함', (select count(*)::text from rsvp_qr_codes c where c::text like '%' || q1 || '%'), '0');
  perform t.eq('비로그인 스캔 차단', t.anon(format('select rsvp_checkin_scan(%L, %L, ''entry'')', '10000000-0000-0000-0000-000000000001', q1)) like 'ERR permission denied%', 'true');
  j := t.scan(q1, 'entry')::jsonb;
  perform t.eq('입장 통과', j->>'result', 'pass');
  perform t.eq('응답은 이름·상태·결과·시각뿐', (select string_agg(k, ',' order by k) from jsonb_object_keys(j) k), 'at,name,result,status');
  perform t.eq('같은 QR 다시 → 이미 처리됨+시각', (t.scan(q1, 'entry')::jsonb->>'result') || (t.scan(q1, 'entry')::jsonb ? 'at')::text, 'alreadytrue');
  perform t.eq('쓴 QR로 물품 수령 불가', t.scan(q1, 'goods')::jsonb->>'result', 'used');
  q2 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  perform t.eq('QR은 매번 다름', (q1 <> q2)::text, 'true');
  update rsvp_qr_codes set expires_at = now() - interval '1 second' where used_at is null;
  perform t.eq('만료(캡처) QR', t.scan(q2, 'goods')::jsonb->>'result', 'expired');
  perform t.eq('지어낸 QR', t.scan('S2U-0', 'goods')::jsonb->>'result', 'expired');
  q2 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  perform t.eq('물품 수령 통과', t.scan(q2, 'goods')::jsonb->>'result', 'pass');
  q2 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  perform t.eq('새 QR이어도 물품은 1회', t.scan(q2, 'goods')::jsonb->>'result', 'already');

  -- 다른 행사
  code := t.svc(format('select rsvp_otp_issue(''test-paid'', %L)', D))::jsonb->>'code';
  dev2 := t.anon(format('select rsvp_otp_verify(''test-paid'', %L, %L)', D, code))::jsonb->>'device';
  q2 := t.anon(format(qr, 'test-paid', D, dev2))::jsonb->>'code';
  perform t.eq('다른 행사 QR (이름도 안 나감)', t.scan(q2, 'entry'), '{"result": "other_event"}');
  perform t.eq('배정 안 된 행사 스캔', t.scan(q2, 'entry', 2), 'ERR forbidden');

  -- 발급 뒤 확정이 풀린 사람
  q2 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  update rsvp_registrations set seat = 'waitlist' where id = rid;
  perform t.eq('확정자 아님', t.scan(q2, 'entry')::jsonb->>'result', 'not_confirmed');
  perform t.eq('미확정자 QR 발급 불가', t.anon(format(qr, 'test-run', A, dev))::jsonb->>'error', 'not_confirmed');
  update rsvp_registrations set seat = 'held' where id = rid;

  -- 체크인 권한이 볼 수 있는 것
  foreach s in array array['rsvp_registrations', 'rsvp_events', 'rsvp_outbox', 'rsvp_audit'] loop
    perform t.eq('checkin은 ' || s || ' 0건', t.staff('select count(*)::text from ' || s), '0');
  end loop;
  foreach s in array array['rsvp_checkins', 'rsvp_qr_codes', 'rsvp_settings', 'rsvp_payment_events', 'rsvp_name_changes'] loop
    perform t.eq('checkin은 ' || s || ' 거부', t.staff('select count(*)::text from ' || s) like 'ERR permission denied%', 'true');
    perform t.eq('admin도 직접 읽기 거부 ' || s, t.admin('select count(*)::text from ' || s) like 'ERR permission denied%', 'true');
    perform t.eq('anon은 거부 ' || s, t.anon('select count(*)::text from ' || s) like 'ERR permission denied%', 'true');
  end loop;
  perform t.eq('checkin 행사 목록은 배정분만', jsonb_array_length(t.staff('select rsvp_checkin_events()')::jsonb)::text, '1');
  j := t.staff($q$select rsvp_checkin_search('10000000-0000-0000-0000-000000000001', '김')$q$)::jsonb;
  perform t.eq('checkin 검색 필드', (select string_agg(k, ',' order by k) from jsonb_object_keys(j->0) k), 'entry_at,goods_at,id,name,status');
  perform t.eq('검색 결과에 연락처 없음', (j::text ~ '0100000|010-')::text, 'false');
  perform t.eq('host 검색은 뒷자리 포함', (t.host($q$select rsvp_checkin_search('10000000-0000-0000-0000-000000000001', '김')$q$)::jsonb->0 ? 'phone_tail')::text, 'true');
  perform t.eq('배정 안 된 행사 검색', t.staff($q$select rsvp_checkin_search('10000000-0000-0000-0000-000000000002', '이')$q$), 'ERR forbidden');
  perform t.eq('비로그인 검색', t.anon($q$select rsvp_checkin_search('10000000-0000-0000-0000-000000000001', '김')$q$) like 'ERR permission denied%', 'true');
  foreach s in array array['rsvp_admin_cancel(%L)', 'rsvp_admin_waive_fee(%L, true)', 'rsvp_admin_payment(%L, ''verify'')', 'rsvp_checkin_reset_device(%L)', 'rsvp_checkin_manual(%L, ''goods'', ''x'')'] loop
    perform t.eq('checkin은 ' || split_part(s, '(', 1) || ' 불가', t.staff(format('select ' || s || '::text', rid)), 'ERR forbidden');
  end loop;
  perform t.eq('내부 기록 함수 직접 호출 불가', t.admin(format('select rsvp_checkin_mark(%L, ''goods'')', rid)) like 'ERR permission denied%', 'true');

  -- 예외 처리
  select id into rid from rsvp_registrations where token = B;
  perform t.eq('사유 없으면 거절', t.host(format('select rsvp_checkin_manual(%L, ''goods'', '' '')', rid)), 'ERR reason_required');
  perform t.eq('책임자 예외 처리', t.host(format('select rsvp_checkin_manual(%L, ''goods'', ''폰 방전'')', rid))::jsonb->>'result', 'pass');
  perform t.eq('예외 처리도 1회', t.host(format('select rsvp_checkin_manual(%L, ''goods'', ''폰 방전'')', rid))::jsonb->>'result', 'already');
  perform t.eq('사유·처리자 이력', (select detail->>'reason' || right(actor::text, 1) from rsvp_audit where registration_id = rid and action = 'checkin_goods'), '폰 방전b');
  perform t.eq('다른 행사 host는 불가', t.host(format('select rsvp_checkin_manual(%L, ''goods'', ''x'')', (select id from rsvp_registrations where token = D))), 'ERR forbidden');
  perform t.eq('없는 신청', t.host('select rsvp_checkin_manual(gen_random_uuid(), ''goods'', ''x'')'), 'ERR forbidden');

  -- 등록 초기화
  select id into rid from rsvp_registrations where token = A;
  q2 := t.anon(format(qr, 'test-run', A, dev))::jsonb->>'code';
  perform t.host(format('select rsvp_checkin_reset_device(%L)::text', rid));
  perform t.eq('초기화하면 옛 폰 QR 무효', t.anon(format(qr, 'test-run', A, dev))::jsonb->>'error', 'device_required');
  perform t.eq('초기화 전에 뜬 QR도 무효', t.scan(q2, 'entry')::jsonb->>'result', 'expired');
  perform t.eq('새 폰은 바로 인증번호 가능', t.svc(format(issue, A))::jsonb->>'ok', 'true');
  perform t.eq('초기화해도 수령 기록 유지', (select (goods_at is not null)::text from rsvp_checkins where registration_id = rid), 'true');

  -- 이름 잠금
  s := 'select rsvp_submit(''test-run'', %L, %L)';
  perform t.eq('확정 뒤 이름 변경 차단', t.anon(format(s, A, '{"rsvp":"attending","name":"딴사람","consents":{"privacy":true,"notice":true}}')), 'ERR name_locked');
  perform t.eq('같은 이름 응답 수정은 가능', t.anon(format(s, A, '{"rsvp":"attending","name":"김시험","consents":{"privacy":true,"notice":true}}'))::jsonb->>'ok', 'true');
  perform t.eq('불참으로 바꾸며 이름 변경 차단', t.anon(format(s, A, '{"rsvp":"declined","name":"딴사람"}')), 'ERR name_locked');
  perform t.anon(format(s, A, '{"rsvp":"declined"}'));
  perform t.eq('취소 후 재신청으로 이름 변경 차단', t.anon(format(s, A, '{"rsvp":"attending","name":"딴사람","consents":{"privacy":true,"notice":true}}')), 'ERR name_locked');
  perform t.eq('확정 전에는 이름 변경 가능', t.anon(format('select rsvp_submit(''test-paid'', %L, %L)', repeat('e', 64), '{"rsvp":"attending","name":"최새이름","depositor_name":"x","consents":{"privacy":true,"notice":true}}'))::jsonb->'registration'->>'name', '최새이름');

  -- 기존 권한이 그대로인지
  perform t.eq('host는 배정 행사 명단을 봄', t.host('select count(*)::text from rsvp_registrations'), '4');
  perform t.eq('admin은 전체를 봄', t.admin('select count(*)::text from rsvp_registrations'), '6');
end $$;

-- 이름 수정 (0009)
do $$
declare
  F text := repeat('f', 64); rid uuid; bid uuid; did uuid; wid uuid; code text; dev text; before jsonb; after jsonb; n int; s text; j jsonb;
  fix text := 'select rsvp_admin_fix_name(%L, %L, %L)'; sub text := 'select rsvp_submit(''test-run'', %L, %L)';
begin
  select id into rid from rsvp_registrations where token = F;
  select id into bid from rsvp_registrations where token = repeat('b', 64);
  select id into did from rsvp_registrations where token = repeat('d', 64);
  select id into wid from rsvp_registrations where token = repeat('e', 64);
  code := t.svc(format('select rsvp_otp_issue(''test-run'', %L)', F))::jsonb->>'code';
  dev := t.anon(format('select rsvp_otp_verify(''test-run'', %L, %L)', F, code))::jsonb->>'device';

  -- 권한
  perform t.eq('이름 수정: 비로그인 불가', t.anon(format(fix, rid, '정정타', 'x')) like 'ERR permission denied%', 'true');
  perform t.eq('이름 수정: 체크인 권한 불가', t.staff(format(fix, rid, '정정타', 'x')), 'ERR forbidden');
  perform t.eq('이름 수정: 배정 안 된 행사의 host 불가', t.host(format(fix, did, '이정정', 'x')), 'ERR forbidden');
  perform t.eq('이름 수정: 없는 신청', t.host(format(fix, gen_random_uuid(), '정정타', 'x')), 'ERR forbidden');
  perform t.eq('상세 기록: 체크인 권한 불가', t.staff(format('select rsvp_admin_detail(%L)', rid)), 'ERR forbidden');
  perform t.eq('상세 기록: 비로그인 불가', t.anon(format('select rsvp_admin_detail(%L)', rid)) like 'ERR permission denied%', 'true');
  -- 입력값
  perform t.eq('빈 이름', t.host(format(fix, rid, '  ', 'x'))::jsonb->>'error', 'bad_name');
  perform t.eq('보이지 않는 글자뿐인 이름', t.host(format(fix, rid, U&'\200B\3164\00A0', 'x'))::jsonb->>'error', 'bad_name');
  perform t.eq('41자 이름', t.host(format(fix, rid, repeat('가', 41), 'x'))::jsonb->>'error', 'bad_name');
  perform t.eq('같은 이름', t.host(format(fix, rid, ' 정오타 ', 'x'))::jsonb->>'error', 'same_name');
  perform t.eq('자모가 풀린 같은 이름', t.host(format(fix, rid, normalize('정오타', NFD), 'x'))::jsonb->>'error', 'same_name');
  perform t.eq('사유 없음', t.host(format(fix, rid, '정정타', ' '))::jsonb->>'error', 'reason_required');
  perform t.eq('확정 전 신청', t.admin(format(fix, wid, '최정정', 'x'))::jsonb->>'error', 'not_confirmed');
  perform t.eq('거절된 시도는 기록 없음', (select count(*)::text from rsvp_name_changes), '0');

  -- 확정 뒤 행사가 유료로 바뀐 최악의 경우에도 이름 말고는 그대로여야 한다.
  update rsvp_events set is_paid = true, fee = 5000 where slug = 'test-run';
  select to_jsonb(r) - 'name' || jsonb_build_object('checkin', to_jsonb(c)) into before from rsvp_registrations r join rsvp_checkins c on c.registration_id = r.id where r.id = rid;
  select count(*) into n from rsvp_outbox;
  perform t.eq('host 이름 수정', t.host(format(fix, rid, '정정타', '받침 오타'))::jsonb->>'name', '정정타');
  select to_jsonb(r) - 'name' || jsonb_build_object('checkin', to_jsonb(c)) into after from rsvp_registrations r join rsvp_checkins c on c.registration_id = r.id where r.id = rid;
  perform t.eq('번호·폰·체크인·상태·동의 등 나머지 전부 그대로', before = after, 'true');
  perform t.eq('새 문자 예약 없음', (select count(*)::text from rsvp_outbox), n::text);
  update rsvp_events set is_paid = false, fee = null where slug = 'test-run';
  perform t.eq('등록된 폰의 QR 그대로 사용', t.anon(format('select rsvp_checkin_qr(''test-run'', %L, %L)', F, dev))::jsonb->>'ok', 'true');

  -- 기록
  j := t.host(format('select rsvp_admin_detail(%L)', rid))::jsonb->'name_changes'->0;
  perform t.eq('기록: 전·후·사유·사람', concat_ws('|', j->>'old', j->>'new', j->>'reason', j->>'by'), '정오타|정정타|받침 오타|host@example.com');
  perform t.eq('기록: 시각', (j->>'at')::timestamptz > now() - interval '1 minute', 'true');
  foreach s in array array['update rsvp_name_changes set reason = ''조작''', 'delete from rsvp_name_changes', 'truncate rsvp_name_changes'] loop
    perform t.eq('admin은 기록 ' || split_part(s, ' ', 1) || ' 불가', t.admin(s) like 'ERR permission denied%', 'true');
    perform t.eq('service_role도 ' || split_part(s, ' ', 1) || ' 불가', t.svc(s) like 'ERR permission denied%', 'true');
    begin execute s; code := 'done'; exception when others then code := sqlerrm; end;
    perform t.eq('표 소유자도 ' || split_part(s, ' ', 1) || ' 불가', code, 'name_history_locked');
  end loop;
  perform t.eq('기록 직접 추가 불가', t.admin(format('insert into rsvp_name_changes (registration_id, old_name, new_name, reason, actor) values (%L, ''a'', ''b'', ''c'', gen_random_uuid())', rid)) like 'ERR permission denied%', 'true');

  -- 잠금 우회
  perform t.eq('수정 뒤에도 신청자는 변경 불가', t.anon(format(sub, F, '{"rsvp":"attending","name":"딴사람","consents":{"privacy":true,"notice":true}}')), 'ERR name_locked');
  perform t.eq('신청자가 옛 이름으로 되돌리기 불가', t.anon(format(sub, F, '{"rsvp":"attending","name":"정오타","consents":{"privacy":true,"notice":true}}')), 'ERR name_locked');
  perform t.eq('표 직접 수정 불가', t.admin(format('update rsvp_registrations set name = ''딴사람'' where id = %L', rid)) like 'ERR permission denied%', 'true');
  perform t.eq('service_role도 기록 없이는 불가', t.svc(format('update rsvp_registrations set name = ''딴사람'' where id = %L', rid)), 'ERR name_locked');
  begin update rsvp_registrations set name = '딴사람' where id = rid; code := 'done'; exception when others then code := sqlerrm; end;
  perform t.eq('SQL Editor도 기록 없이는 불가', code, 'name_locked');

  -- 입장·수령 뒤
  perform t.eq('물품 수령 뒤 수정 불가', t.host(format(fix, bid, '김정정', 'x'))::jsonb->>'error', 'checked_in');
  code := t.anon(format('select rsvp_checkin_qr(''test-run'', %L, %L)', F, dev))::jsonb->>'code';
  perform t.eq('고친 이름으로 입장', t.scan(code, 'entry')::jsonb->>'name', '정정타');
  perform t.eq('입장 뒤 수정 불가', t.admin(format(fix, rid, '정또타', 'x'))::jsonb->>'error', 'checked_in');
  perform t.host(format('select rsvp_checkin_reset_device(%L)::text', rid));
  perform t.eq('폰 초기화로도 못 풂', t.admin(format(fix, rid, '정또타', 'x'))::jsonb->>'error', 'checked_in');

  -- 신청 파기(보유 기간 경과)는 막지 않는다.
  insert into rsvp_registrations (event_id, name, phone, phone_norm, rsvp, consent_ok, seat, applied_at) values ('10000000-0000-0000-0000-000000000001', '파기', '0', '01000000009', 'attending', true, 'held', now()) returning id into wid;
  perform t.admin(format(fix, wid, '파기됨', 'x'));
  delete from rsvp_registrations where id = wid;
  perform t.eq('신청을 파기하면 기록도 함께 파기', (select count(*)::text from rsvp_name_changes where registration_id = wid), '0');
end $$;
