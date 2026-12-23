// local.sh가 켜진 상태에서 책임자의 이름 수정 화면을 모바일·데스크톱으로 시험한다. (ui.mjs와 다른 신청을 써서 동시에 돌려도 됨)
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
const pw = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const B = process.env.BASE || 'http://localhost:8787', OUT = process.argv[2] || '/tmp/s2u-checkin-shots', name = process.env.BROWSER || 'chromium';
mkdirSync(OUT, { recursive: true });
const ok = (n, c) => { if (!c) throw new Error('FAIL ' + n); console.log('ok  ', n); };
const b = await pw[name].launch({ executablePath: process.env.BROWSER_PATH }), uid = '00000000-0000-0000-0000-00000000000b';
const names = ['정오타', '정모바', '정데스크'];
for (const [i, [view, opt]] of [['mobile', { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }], ['desktop', { viewport: { width: 1440, height: 900 } }]].entries()) {
  const c = await b.newContext(opt); await c.addInitScript(t => localStorage.setItem('sb-localhost-auth-token', t), JSON.stringify({ access_token: 'user.' + uid, refresh_token: 'x', token_type: 'bearer', expires_in: 9e6, expires_at: 4e9, user: { id: uid, email: 'host@example.com' } }));
  const p = await c.newPage(); p.on('pageerror', e => { console.error('pageerror', e.message); process.exitCode = 1; });
  const shot = n => p.screenshot({ path: `${OUT}/${name}-name-${view}-${n}.png` }), text = () => p.textContent('#dlg');
  await p.goto(B + '/admin/#e=10000000-0000-0000-0000-000000000001');
  const row = n => p.locator('#rows tr', { hasText: n }).first().locator('[data-a=detail]');
  await row(names[i]).waitFor(); await shot('1-list'); await row(names[i]).click(); await p.click('#fix');
  ok(`${view} 양도 금지 안내`, (await text()).includes('오타 수정용입니다. 다른 사람에게 넘기는 용도로 쓰지 마세요.'));
  await p.click('#ok'); await p.waitForFunction(() => document.getElementById('nE').textContent.includes('사유')); ok(`${view} 사유 없으면 저장 안 됨`, true);
  await p.fill('#nR', '받침 오타'); await p.click('#ok'); await p.waitForFunction(() => document.getElementById('nE').textContent.includes('같습니다')); ok(`${view} 같은 이름 거절`, true);
  await p.fill('#nN', names[i + 1]); await shot('2-edit');
  ok(`${view} 창 밖으로 넘친 글자 없음`, await p.evaluate(() => { const d = document.getElementById('dlg'); return d.scrollWidth <= d.clientWidth && d.getBoundingClientRect().right <= innerWidth; }));
  await p.click('#ok'); await p.waitForFunction(n => document.getElementById('dlg').textContent.includes(n), `${names[i]} → ${names[i + 1]}`); await shot('3-history');
  ok(`${view} 기록에 전후·사유·처리자`, /받침 오타.*host@example\.com/.test(await text()));
  await p.click('#x'); ok(`${view} 명단에 새 이름`, await row(names[i + 1]).count() === 1);
  await p.locator('#rows tr', { hasText: '박대기' }).locator('[data-a=detail]').click(); await p.waitForFunction(() => document.getElementById('dlg').textContent.includes('박대기')); ok(`${view} 미확정자는 수정 버튼 없음`, await p.locator('#fix').count() === 0);
  await c.close();
}
await b.close();
