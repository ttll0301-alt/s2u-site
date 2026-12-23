-- 가짜 데이터 (실제 신청자 정보 아님)
insert into auth.users (id, email) values
  ('00000000-0000-0000-0000-00000000000a', 'admin@example.com'), ('00000000-0000-0000-0000-00000000000b', 'host@example.com'),
  ('00000000-0000-0000-0000-00000000000c', 'staff@example.com');
insert into rsvp_staff (user_id, role) values ('00000000-0000-0000-0000-00000000000a', 'admin'), ('00000000-0000-0000-0000-00000000000b', 'host');
insert into rsvp_events (id, slug, status, title, starts_at, is_paid, fee, bank_name, bank_account) values
  ('10000000-0000-0000-0000-000000000001', 'test-run', 'open', '시험 러닝 세션', now() + interval '1 day', false, null, null, null),
  ('10000000-0000-0000-0000-000000000002', 'test-paid', 'open', '시험 유료 행사', now() + interval '2 days', true, 10000, '시험은행', '000-000');
insert into rsvp_staff_events values ('00000000-0000-0000-0000-00000000000b', '10000000-0000-0000-0000-000000000001');
insert into rsvp_registrations (event_id, name, phone, phone_norm, token, rsvp, consent_ok, seat, applied_at, payment) values
  ('10000000-0000-0000-0000-000000000001', '김시험', '010-0000-0001', '01000000001', repeat('a', 64), 'attending', true, 'held', now(), 'not_required'),
  ('10000000-0000-0000-0000-000000000001', '김시험', '010-0000-0002', '01000000002', repeat('b', 64), 'attending', true, 'held', now(), 'not_required'),
  ('10000000-0000-0000-0000-000000000001', '박대기', '010-0000-0003', '01000000003', repeat('c', 64), 'attending', true, 'waitlist', now(), 'not_required'),
  ('10000000-0000-0000-0000-000000000002', '이다른', '010-0000-0004', '01000000004', repeat('d', 64), 'attending', true, 'held', now(), 'verified'),
  ('10000000-0000-0000-0000-000000000002', '최미납', '010-0000-0005', '01000000005', repeat('e', 64), 'attending', true, 'held', now(), 'pending'),
  ('10000000-0000-0000-0000-000000000001', '정오타', '010-0000-0006', '01000000006', repeat('f', 64), 'attending', true, 'held', now(), 'not_required');
