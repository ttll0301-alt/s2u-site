-- 0007: optional image gallery on the public RSVP page (list of {src, alt}).
alter table rsvp_events add column if not exists gallery jsonb not null default '[]'::jsonb;

create or replace function rsvp_public_event(p_slug text) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare e rsvp_events; held int; v_state text; v_conf int; v_wait int;
begin
  select * into e from rsvp_events where slug = p_slug and status <> 'draft';
  if not found then return jsonb_build_object('ok', false, 'error', 'not_found'); end if;
  select count(*) filter (where seat = 'held'), count(*) filter (where status = 'confirmed'), count(*) filter (where status = 'waitlist')
    into held, v_conf, v_wait from rsvp_registrations where event_id = e.id;
  v_state := case
    when e.status = 'cancelled' then 'cancelled'
    when e.status = 'closed' or (e.apply_deadline is not null and e.apply_deadline < now()) or e.starts_at < now() then 'closed'
    else 'open' end;
  return jsonb_build_object('ok', true, 'event', jsonb_build_object(
    'slug', e.slug, 'title', e.title, 'hero_image', e.hero_image, 'gallery', e.gallery, 'intro', e.intro, 'hosts', e.hosts, 'partners', e.partners,
    'starts_at', e.starts_at, 'ends_at', e.ends_at, 'venue', e.venue, 'map_url', e.map_url,
    'sessions', e.sessions, 'apply_deadline', e.apply_deadline, 'allow_open_signup', e.allow_open_signup,
    'is_paid', e.is_paid, 'fee', case when e.is_paid then e.fee end,
    'prep', e.prep, 'guide', e.guide, 'refund_policy', e.refund_policy, 'contact', e.contact,
    'extra_questions', e.extra_questions, 'consent_defs', e.consent_defs,
    'state', v_state,
    'seats_left', case when e.capacity is null then null else greatest(e.capacity - held, 0) end,
    'seat_board', jsonb_build_object('capacity', e.capacity, 'filled', held, 'confirmed', v_conf, 'waitlist', v_wait),
    'payment_deadline', case when e.is_paid then e.payment_deadline end));
end $$;
