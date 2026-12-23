// 가짜 Supabase API (시험 전용): /rest/v1/rpc, 단순 표 읽기·수정, 함수 프록시, 정적 파일.
// 요청마다 psql로 역할과 JWT 내용을 바꿔 실행하므로 RLS와 함수 권한이 실제처럼 적용된다. local.sh가 실행한다.
import http from 'node:http';
import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { join, normalize, extname } from 'node:path';

const PORT = +process.env.PORT, ROOT = join(import.meta.dirname, '../..');
const lit = v => v === null || v === undefined ? 'null' : `'${String(typeof v === 'object' ? JSON.stringify(v) : v).replace(/'/g, "''")}'`;
const id = s => { if (!/^[a-z_]+$/.test(s)) throw new Error('bad identifier'); return s; };
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.jpg': 'image/jpeg' };

// 토큰은 'user.<uuid>' = 로그인 사용자, 'service' = service_role, 그 밖은 anon
function sql(auth, q) {
  const t = (auth || '').replace('Bearer ', ''), role = t === 'service' ? 'service_role' : t.startsWith('user.') ? 'authenticated' : 'anon';
  const claims = lit({ role, sub: t.startsWith('user.') ? t.slice(5) : '' });
  return new Promise((ok, no) => execFile('psql', ['-XqAt', '-v', 'ON_ERROR_STOP=1', '-c', `do $x$ begin perform set_config('request.jwt.claims', ${claims}, false); end $x$`, '-c', `set role ${role}`, '-c', q],
    (e, out, err) => e ? no(new Error(err.match(/ERROR: +(.*)/)?.[1] || err)) : ok(out.trim())));
}
const where = u => { const w = [...u.searchParams].filter(([, v]) => v.startsWith('eq.')).map(([k, v]) => `${id(k)} = ${lit(v.slice(3))}`); return w.length ? ' where ' + w.join(' and ') : ''; };

http.createServer(async (req, res) => {
  const u = new URL(req.url, `http://localhost:${PORT}`), p = u.pathname;
  const send = (c, b, t = 'application/json') => { res.writeHead(c, { 'Content-Type': t, 'Cache-Control': 'no-store' }); res.end(b); };
  let raw = ''; for await (const d of req) raw += d;
  try {
    if (p.startsWith('/rest/v1/rpc/')) {
      const args = Object.entries(JSON.parse(raw || '{}')).map(([k, v]) => `${id(k)} => ${lit(v)}`).join(', ');
      return send(200, await sql(req.headers.authorization, `select coalesce(to_json(${id(p.slice(13))}(${args}))::text, 'null')`) || 'null');
    }
    if (p.startsWith('/rest/v1/')) {
      const t = id(p.slice(9));
      if (req.method === 'PATCH') { await sql(req.headers.authorization, `update ${t} set ${Object.entries(JSON.parse(raw)).map(([k, v]) => `${id(k)} = ${lit(v)}`).join(', ')}${where(u)}`); return send(204, ''); }
      const rows = await sql(req.headers.authorization, `select coalesce(json_agg(x), '[]') from ${t} x${where(u)}`);
      return send(200, req.headers.accept?.includes('pgrst.object') ? JSON.stringify(JSON.parse(rows)[0] ?? null) : rows);
    }
    if (p === '/functions/v1/rsvp-otp') { const r = await fetch(`http://127.0.0.1:${PORT + 1}`, { method: req.method, body: raw, headers: { 'Content-Type': 'application/json' } }); return send(r.status, await r.text()); }
    if (p === '/__otp') return send(200, (await readFile(process.env.OTP_LOG, 'utf8')).match(/\[otp-test\] (\d{6})/g)?.at(-1).slice(-6) || '');   // 시험 자동화용
    if (p === '/rsvp/config.js') return send(200, `window.S2_RSVP = { url: location.origin, anonKey: 'anon' };`, TYPES['.js']);          // 실제 프로젝트 주소를 절대 쓰지 않는다
    const f = normalize(p.endsWith('/') ? p + 'index.html' : p);
    return send(200, await readFile(join(ROOT, f)), TYPES[extname(f)] || 'application/octet-stream');
  } catch (e) { return send(e.code === 'ENOENT' ? 404 : 400, JSON.stringify({ message: e.message })); }
}).listen(PORT, 'localhost', () => console.log(`신청자: http://localhost:${PORT}/rsvp/?e=test-run&t=${'a'.repeat(64)}\n인증번호는 이 창에 [otp-test]로 표시됩니다.`));
