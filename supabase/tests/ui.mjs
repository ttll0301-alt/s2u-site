// local.sh가 켜진 상태에서 신청자 폰 두 대와 직원 폰을 흉내 내는 화면 시험. 카메라는 가짜 영상(QR 그림)으로 대신한다.
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
const pw = createRequire(import.meta.url)(process.env.PLAYWRIGHT || 'playwright');
const B = process.env.BASE || 'http://localhost:8787', OUT = process.argv[2] || '/tmp/s2u-checkin-shots';
mkdirSync(OUT, { recursive: true });
const PHONE = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };
const link = B + '/rsvp/?e=test-run&t=' + 'a'.repeat(64);
const ok = (n, c) => { if (!c) throw new Error('FAIL ' + n); console.log('ok  ', n); };

const run = async (name, type) => {
  const b = await type.launch({ executablePath: process.env.BROWSER_PATH }), shot = (p, n, o) => p.screenshot({ path: `${OUT}/${name}-${n}.png`, ...o });
  const phone = async (uid, init) => { const c = await b.newContext(PHONE); if (uid) await c.addInitScript(t => localStorage.setItem('sb-localhost-auth-token', t), JSON.stringify({ access_token: 'user.' + uid, refresh_token: 'x', token_type: 'bearer', expires_in: 9e6, expires_at: 4e9, user: { id: uid, email: 'test@example.com' } })); if (init) await c.addInitScript(init); const p = await c.newPage(); p.on('pageerror', e => { console.error('pageerror', e.message); process.exitCode = 1; }); p.on('dialog', d => d.accept()); return p; };
  const U = n => '00000000-0000-0000-0000-00000000000' + n;
  // 가짜 카메라: window.__qr(이미지)을 그리는 캔버스 영상
  const fakeCam = () => { const c = document.createElement('canvas'); c.width = 640; c.height = 480; const x = c.getContext('2d'); let img = null; setInterval(() => { x.fillStyle = '#777'; x.fillRect(0, 0, 640, 480); if (img) x.drawImage(img, 150, 70, 340, 340); }, 60); window.__qr = src => new Promise(r => { if (!src) { img = null; return r(); } const i = new Image(); i.onload = () => { img = i; r(); }; i.src = src; }); Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia: async () => c.captureStream(15) } }); };
  const reset = await phone(U('a')); await reset.goto(B + '/admin/#e=10000000-0000-0000-0000-000000000001');

  // 신청자 폰 A: 등록 → QR
  const A = await phone(); await A.goto(link);
  await A.click('#otpSend'); await A.waitForSelector('#otp'); await shot(A, '1-register');
  await A.fill('#otp', '000'); await A.click('#otpForm button'); await A.waitForFunction(() => document.getElementById('otpErr').textContent.includes('맞지')); ok('틀린 인증번호 안내', true);
  await A.fill('#otp', await (await fetch(B + '/__otp')).text()); await A.click('#otpForm button');
  await A.waitForSelector('.qr svg'); await shot(A, '2-qr');
  const grab = async () => 'data:image/png;base64,' + (await A.locator('.qr').screenshot()).toString('base64');
  await A.reload(); await A.waitForSelector('.qr svg'); ok('새로 열어도 등록 유지', true);

  // 폰 B: 링크만 받음
  const X = await phone(); await X.goto(link); await X.waitForSelector('#pass h3'); await shot(X, '3-other-phone');
  ok('다른 폰에는 QR 없음', await X.locator('.qr').count() === 0 && (await X.textContent('#pass')).includes('다른 폰에 등록'));

  // 직원 (체크인 전용)
  const S = await phone(U('c'), fakeCam); const seen = []; S.on('response', async r => { if (r.url().includes('/rest/')) seen.push(await r.text().catch(() => '')); });
  await S.goto(B + '/admin/'); await S.waitForSelector('#camOn'); await shot(S, '4-staff-idle');
  ok('체크인 권한에는 운영 탭이 없음', await S.locator('.tabs').count() === 0);
  const scan = async (img, want, file) => { await S.evaluate(i => window.__qr(i), img); await S.waitForSelector('.ck-res'); const t = await S.textContent('.ck-res'); if (file) await shot(S, file); ok(`스캔 → ${want}`, t.includes(want)); await S.evaluate(() => window.__qr(null)); await S.waitForTimeout(250); await S.click('.ck-res button'); };
  await S.click('#camOn');
  const q1 = await grab(); await scan(q1, '입장 통과', '5-pass'); await scan(q1, '이미 입장 처리됨', '6-already');
  await S.click('[data-act=goods]'); await scan(q1, '이미 사용한 QR');
  await A.click('#passNew'); await A.waitForFunction(() => document.querySelector('#pass')?.textContent.includes('입장 완료')); await A.waitForSelector('.qr svg');
  await scan(await grab(), '물품 수령 통과');
  await A.click('#passNew'); await A.waitForFunction(() => document.querySelector('#pass')?.textContent.includes('물품 수령 완료'));
  const shotQr = await grab(); console.log('     캡처 QR 만료 대기 41초'); const first = await A.innerHTML('.qr');
  await S.waitForTimeout(41000); await scan(shotQr, '만료된 QR', '7-expired');
  ok('30초 뒤 QR이 저절로 바뀜', first !== await A.innerHTML('.qr'));
  await S.fill('#ckQ', '김시험'); await S.waitForSelector('.ck-item'); await shot(S, '8-staff-search', { fullPage: true });
  ok('체크인 권한에는 예외 처리 버튼 없음', await S.locator('[data-m],[data-r]').count() === 0);
  ok('직원 화면이 받은 응답에 연락처·계좌 없음', !/010-?0000|phone|bank|depositor/.test(seen.join('')));

  // 책임자
  await reset.click('[data-tab=checkin]'); await reset.fill('#ckQ', '김시험'); await reset.waitForSelector('[data-m]'); await shot(reset, '9-manager', { fullPage: true });
  await reset.locator('.ck-item', { hasText: '0002' }).locator('[data-m]').click(); await reset.fill('#mR', '폰 방전'); await shot(reset, '10-manual'); await reset.click('#ok');
  await reset.waitForFunction(() => /처리했습니다|이미 처리됨/.test(document.getElementById('toast').textContent)); ok('책임자 예외 처리', true);
  await reset.click('[data-r]'); await reset.waitForFunction(() => !document.querySelector('[data-r]')); await A.click('#passNew'); await A.waitForSelector('#otpSend'); ok('초기화하면 옛 폰은 다시 등록 화면', true);
  await b.close();
};
await run(process.env.BROWSER || 'chromium', pw[process.env.BROWSER || 'chromium']);
