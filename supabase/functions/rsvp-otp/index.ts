// 체크인용 폰 등록 인증번호를 바로 보냅니다. (예약 문자는 5분 주기라 인증번호에 쓸 수 없음)
// 신청자 화면이 개인 링크의 {slug, token}으로 호출하고, 횟수·간격 제한은 DB의 rsvp_otp_issue가 합니다.
// 실제 발송 조건은 sms-dispatch와 같습니다: SMS_MODE=live + 업체 설정 + 행사별 실발송.
// 하나라도 아니면 보내지 않고, 시험할 수 있도록 함수 로그에만 인증번호를 남깁니다. 번호는 응답에 절대 넣지 않습니다.
import { createClient } from "npm:@supabase/supabase-js@2";
import { getProvider } from "../_shared/sms.ts";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
};
const FAIL = { ok: false, error: "send_failed", message: "인증번호를 보내지 못했습니다. 1분 뒤 다시 눌러 주세요." };

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const { slug, token } = await req.json().catch(() => ({}));
  if (typeof slug !== "string" || typeof token !== "string") return Response.json({ ok: false, error: "bad_request" }, { status: 400, headers: CORS });

  const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
    auth: { persistSession: false },
  });
  const { data, error } = await sb.rpc("rsvp_otp_issue", { p_slug: slug, p_token: token });
  if (error) { console.error(error.message); return Response.json(FAIL, { headers: CORS }); }
  if (!data.ok) return Response.json(data, { headers: CORS });

  const provider = getProvider();
  const live = (Deno.env.get("SMS_MODE") ?? "test") === "live" && provider.configured() && data.live;
  if (!live) {
    console.log(`[otp-test] ${data.code}`);
    return Response.json({ ok: true, live: false }, { headers: CORS });
  }
  try {
    await provider.send({
      to: data.to, from: Deno.env.get("SMS_FROM") ?? "",
      text: `[S2:U] 인증번호 ${data.code} (5분 안에 입력) 다른 사람에게 알려주지 마세요.`,
    });
    return Response.json({ ok: true, live: true }, { headers: CORS });
  } catch (err) {
    console.error(String((err as Error).message ?? err).slice(0, 500));
    return Response.json(FAIL, { headers: CORS });
  }
});
