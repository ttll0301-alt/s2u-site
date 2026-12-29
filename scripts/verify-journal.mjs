#!/usr/bin/env node
// S2:U 저널 포맷 보호 결정론적 검증기 (Node 내장 모듈만 사용, 외부 API 0원)
// 모드:
//   node scripts/verify-journal.mjs                 기본 검증 (회귀 발견 시 exit 1)
//   node scripts/verify-journal.mjs --baseline-audit 최초 기준선 생성 + 레거시 WARN 분리 (항상 exit 0)
//   node scripts/verify-journal.mjs --update-baseline 승인 후 기준선 상향 (하향 시 거부 exit 1)
//
// 설계 원칙: 기존 레거시는 기준선에 '현재 개수'로 기록하고, 기본 검증은 그 개수를 "초과"(신규 회귀)할 때만 FAIL.
// baseline-audit은 절대 FAIL/삭제하지 않는다(보고 전용). 파일을 임의로 수정하지 않는다.

import { readFileSync, writeFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { join, relative, extname } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname.replace(/\/$/, "");
const BASELINE = join(ROOT, "scripts", "journal-baseline.json");
const MODE = process.argv.includes("--baseline-audit") ? "audit"
  : process.argv.includes("--update-baseline") ? "update" : "verify";

const problems = [];   // 기본 검증에서 FAIL로 취급
const warns = [];       // 레거시/미실행/주의 (FAIL 아님)
const fail = (m) => problems.push(m);
const warn = (m) => warns.push(m);

// ---- 파일 수집 ----
const SKIP_DIRS = new Set([".git", "node_modules"]);
const TEXT_EXT = new Set([".html", ".htm", ".json", ".xml", ".txt", ".js", ".mjs", ".css", ".md", ".svg"]);
function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (SKIP_DIRS.has(name)) continue;
    const p = join(dir, name);
    const st = statSync(p);
    if (st.isDirectory()) walk(p, out);
    else out.push(p);
  }
  return out;
}
const ALL = walk(ROOT);
const rel = (p) => relative(ROOT, p);
const read = (p) => { try { return readFileSync(p, "utf8"); } catch { return ""; } };

// 공개 배포 출력물(화면 노출 텍스트): .html + llms.txt + sitemap.xml + robots.txt. (소스/툴 제외)
const PUBLIC = ALL.filter((p) => {
  const r = rel(p);
  if (r.startsWith(".claude/") || r === "CLAUDE.md" || r.startsWith("scripts/")) return false;
  if (r.endsWith(".html")) return true;
  return ["llms.txt", "sitemap.xml", "robots.txt"].includes(r);
});
// 자기 자신/툴 정의 파일 (term 스캔에서 제외)
const SELF = new Set(["scripts/verify-journal.mjs", "CLAUDE.md"]);

// 저널 페이지 디렉터리 (sessions + projects)
function journalSlugs(kind) {
  const base = join(ROOT, "journal", kind);
  if (!existsSync(base)) return [];
  return readdirSync(base).filter((n) => existsSync(join(base, n, "index.html"))).map((n) => `journal/${kind}/${n}`);
}
const sessionPaths = journalSlugs("sessions");
const projectPaths = journalSlugs("projects");
const journalPages = [...sessionPaths, ...projectPaths];
// 목록·sitemap에서 일부러 뺀 사례(상세 페이지는 noindex로 보존). 2026-12-29 윤형 결정.
const HIDDEN = new Set(["journal/projects/fila-arc-trial", "journal/projects/sunday-morning", "journal/projects/animal-flow", "journal/projects/north-face-night-run", "journal/projects/world-cup-running"]);

// ---- 1. 기준선 카운트 ----
const mp4Count = ALL.filter((p) => p.toLowerCase().endsWith(".mp4")).length;
let sourceLinks = 0;
for (const p of journalPages) {
  const html = read(join(ROOT, p, "index.html"));
  sourceLinks += (html.match(/href="https?:\/\/[^"]+"/g) || []).length;
}
const counts = { sessions: sessionPaths.length, projects: projectPaths.length, journalPages: journalPages.length, mp4: mp4Count, sourceLinks };

// ---- 2. JSON-LD 구문 무결성 ----
const LD_RE = /<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi;
let ldOk = 0, ldBad = 0;
for (const p of PUBLIC.filter((x) => x.endsWith(".html"))) {
  const html = read(p);
  let m;
  while ((m = LD_RE.exec(html))) {
    try { JSON.parse(m[1].trim()); ldOk++; }
    catch { ldBad++; fail(`JSON-LD 파싱 실패: ${rel(p)}`); }
  }
}

// ---- 3. Instagram 임베드 정규화 ----
const IG_OK = /^https:\/\/www\.instagram\.com\/(p|reel)\/[A-Za-z0-9_-]+\/embed\/$/;
const IG_IN_SRC = /(?:data-)?src\s*=\s*["']([^"']*instagram\.com[^"']*)["']/gi;
let igConform = 0;
const igBad = [];
for (const p of PUBLIC.filter((x) => x.endsWith(".html"))) {
  const html = read(p);
  let m;
  while ((m = IG_IN_SRC.exec(html))) {
    const u = m[1];
    if (IG_OK.test(u)) igConform++;
    else igBad.push(`${rel(p)} :: ${u}`);
  }
}

// ---- 4. Google News 중계 URL ----
const newsRelay = [];
for (const p of PUBLIC) {
  const t = read(p);
  const mm = t.match(/news\.google\.com\/[^\s"'<>]+/g);
  if (mm) newsRelay.push(`${rel(p)} (${mm.length}건)`);
}

// ---- 5. 대외 표기 / 내부 용어 / 비밀값·PII ----
// (가) 하드 금지(기본검증 FAIL 대상): findurflow__ 홍보링크, JD SPEEDLAB 대표
// (나) 레거시 WARN: 글로벌 스포츠 브랜드, LE LABO(숨결), 내부용어
const termCount = (re) => {
  let n = 0;
  for (const p of PUBLIC) { if (SELF.has(rel(p))) continue; const c = (read(p).match(re) || []).length; n += c; }
  return n;
};
const legacy = {
  findurflow: termCount(/findurflow__/g),
  jd_speedlab: termCount(/JD\s*SPEEDLAB\s*대표/g),
  global_sports: termCount(/글로벌 스포츠 브랜드/g),
  internal_terms: termCount(/ANSWER CAPSULE|Tier B|manifest\.sha256|(?:^|[^a-z])handoff\//g),
};
// LE LABO: 숨결(recov-sumgyeol) 상세에서만 오기로 간주
let leLaboSumgyeol = 0;
for (const p of PUBLIC) {
  const r = rel(p);
  if (/recov-sumgyeol|숨결/.test(r) || /숨결/.test(read(p))) {
    if (/recov-sumgyeol/.test(r)) leLaboSumgyeol += (read(p).match(/LE\s*LABO/gi) || []).length;
  }
}
legacy.le_labo_sumgyeol = leLaboSumgyeol;

// 비밀값·PII (소스+출력, .git/node_modules/*.zip/미디어/자기자신 제외)
const SECRET_RES = [
  [/EAA[A-Za-z0-9]{20,}/g, "FB 토큰"],
  [/ntn_[A-Za-z0-9]{20,}/g, "Notion 토큰"],
  [/secret_[A-Za-z0-9]{20,}/g, "secret_ 토큰"],
  [/AIza[A-Za-z0-9_-]{30,}/g, "Google API 키"],
  [/(?:gho|ghp|github_pat)_[A-Za-z0-9_]{20,}/g, "GitHub 토큰"],
  [/\b\d{8,10}:[A-Za-z0-9_-]{35}\b/g, "Telegram 봇 토큰"],
];
// 비밀값 토큰 = 항상 HARD. 전화/사업자번호 = baseline 추적 WARN (플레이스홀더·공개 대표번호 제외)
const PHONE_WHITELIST = new Set(["010-2336-4336"]); // 소개서 공개 대표 연락처(의도된 공개)
const PHONE_RE = /010[-.\s]?\d{4}[-.\s]?\d{4}/g;
const BIZNO_RE = /\b\d{3}-\d{2}-\d{5}\b/g;
const last8 = (s) => s.replace(/\D/g, "").slice(-8);
const canonPhone = (s) => { const t = last8(s); return `010-${t.slice(0, 4)}-${t.slice(4)}`; };
const isPlaceholderPhone = (s) => { const t = last8(s); return /^0+$/.test(t) || ["12345678", "22223333", "11112222", "33334444", "12341234", "56785678"].includes(t); };
const secretHits = [];         // HARD (실제 토큰 유출)
let piiPhone = 0, piiBiz = 0;
const piiFiles = new Set();
for (const p of ALL) {
  const r = rel(p);
  if (r === "scripts/verify-journal.mjs") continue;        // 패턴 정의 파일 제외
  if (p.toLowerCase().endsWith(".zip")) continue;
  if (!TEXT_EXT.has(extname(p).toLowerCase())) continue;
  const t = read(p);
  for (const [re, label] of SECRET_RES) if (re.test(t)) secretHits.push(`${label}: ${r}`);
  for (const m of (t.match(PHONE_RE) || [])) { if (isPlaceholderPhone(m) || PHONE_WHITELIST.has(canonPhone(m))) continue; piiPhone++; piiFiles.add(r); }
  for (const _ of (t.match(BIZNO_RE) || [])) { piiBiz++; piiFiles.add(r); }
}
legacy.pii_phone = piiPhone;
legacy.pii_bizno = piiBiz;

// ---- 6. sitemap / llms 동기화 ----
const sitemap = read(join(ROOT, "sitemap.xml"));
const llms = read(join(ROOT, "llms.txt"));
const syncMiss = [];
for (const jp of journalPages) {
  if (HIDDEN.has(jp)) continue;
  const url = `/${jp}/`;
  if (!sitemap.includes(url) && !sitemap.includes(`https://sustaintoyou.com${url}`)) syncMiss.push(`sitemap 누락: ${url}`);
}
// 죽은 경로(sitemap에 있으나 실제 디렉터리 없음)
const locRe = /<loc>\s*([^<]+?)\s*<\/loc>/g; let lm;
while ((lm = locRe.exec(sitemap))) {
  const m2 = lm[1].match(/\/journal\/(sessions|projects)\/([^/]+)\//);
  if (m2 && !existsSync(join(ROOT, "journal", m2[1], m2[2], "index.html"))) syncMiss.push(`sitemap 죽은 경로: ${lm[1]}`);
}

// ---- 6-2. 출처 목록 ↔ JSON-LD citation 일치 ----
// 프로젝트는 항상 일치해야 하고, 세션은 citation이 아직 없는 기존 페이지만 WARN으로 둔다.
const unesc = (u) => u.replace(/&amp;/g, "&");
const noCitation = [];
for (const jp of journalPages) {
  const html = read(join(ROOT, jp, "index.html"));
  let shown = [...html.matchAll(/<article class="case-source"[\s\S]*?<a href="([^"]+)"/g)].map((m) => unesc(m[1]));
  if (!shown.length) {
    const ul = html.match(/<ul class="press">([\s\S]*?)<\/ul>/);
    if (ul) shown = [...ul[1].matchAll(/href="([^"]+)"/g)].map((m) => unesc(m[1]));
  }
  const cited = [];
  for (const m of html.matchAll(/<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi)) {
    let d; try { d = JSON.parse(m[1].trim()); } catch { continue; }
    for (const g of d["@graph"] || [d]) for (const c of [].concat(g.citation || [])) cited.push(typeof c === "string" ? c : c.url);
  }
  if (!shown.length) { fail(`출처 링크 없음: ${jp}`); continue; }
  if (!cited.length && jp.startsWith("journal/sessions/")) { noCitation.push(jp); continue; }
  for (const u of shown) if (!cited.includes(u)) fail(`출처가 citation에 없음: ${jp} :: ${u}`);
  for (const u of cited) if (!shown.includes(u)) fail(`citation이 출처 목록에 없음: ${jp} :: ${u}`);
}
if (noCitation.length) warn(`citation이 없는 기존 세션 페이지: ${noCitation.length}건 — ${noCitation.join(", ")}`);

// ---- 6-3. 저널 페이지의 이미지·영상 파일 존재 ----
for (const jp of ["journal", ...journalPages]) {
  const html = read(join(ROOT, jp, "index.html"));
  const refs = new Set();
  for (const m of html.matchAll(/\s(?:data-)?(?:src|poster)="([^"]+)"/g)) refs.add(m[1]);
  for (const m of html.matchAll(/\s(?:data-)?srcset="([^"]+)"/g)) for (const x of m[1].split(",")) refs.add(x.trim().split(/\s+/)[0]);
  for (const r0 of refs) {
    if (/^(https?:|\/\/|data:|blob:|#|\$\{)/.test(r0)) continue;
    let r; try { r = decodeURIComponent(r0.split(/[?#]/)[0]); } catch { r = r0; }
    if (r && !existsSync(r.startsWith("/") ? join(ROOT, r) : join(ROOT, jp, r))) fail(`없는 파일 참조: ${jp} :: ${r0}`);
  }
}

// ---- 6-4. 새 저널 디자인 유지 (build-blog.py 실행으로 예전 목록이 덮이는 것 방지) ----
{
  const j = read(join(ROOT, "journal", "index.html"));
  const missing = projectPaths.filter((p) => !HIDDEN.has(p) && !j.includes(`${p.replace("journal/", "")}/`));
  if (missing.length) fail(`저널 목록에서 프로젝트 링크 빠짐(예전 디자인으로 덮였는지 확인): ${missing.length}건`);
}

// ---- 7. 링크·미디어 기본 무결성 ----
const linkIssues = [];
for (const p of PUBLIC.filter((x) => x.endsWith(".html"))) {
  const html = read(p);
  if (/href=["'](#|)["']/.test(html) && /class=["'][^"']*(source|출처|case-ig)/.test(html)) {
    // 출처 영역 빈 링크만 주의 (느슨)
  }
  if ((html.match(/<video[^>]+autoplay/gi) || []).length > 0) linkIssues.push(`autoplay video: ${rel(p)}`);
}

// ---- 8. 한국어 텍스트 핏 (외부 도구 가용 시에만) ----
warn("한국어 텍스트 핏 & 반응형(1440/390/320px) 확인: 이 환경에선 미실행 — 브라우저/실기기 확인 필요");

// =================== 집계/판정 ===================
function loadBaseline() { try { return JSON.parse(read(BASELINE)); } catch { return null; } }

// 레거시 WARN 정리
// FYF는 'FYF 커뮤니티'로 분리 표기 (2026-12-29 결정)
const fyfMixed = termCount(/자체 게시물 · findurflow__/g);
if (fyfMixed) fail(`FYF가 S2:U 자체 게시물로 섞임: ${fyfMixed}건`);
if (legacy.jd_speedlab) warn(`레거시 'JD SPEEDLAB 대표' 표기: ${legacy.jd_speedlab}건`);
if (legacy.global_sports) warn(`레거시 '글로벌 스포츠 브랜드' 억지 치환: ${legacy.global_sports}건 (파트너 실명 허용됨 → 정비 후보)`);
// 숨결의 LE LABO 제품 표기는 유지하기로 결정 (2026-12-29)
if (legacy.internal_terms) warn(`내부 개발/SEO 용어 노출: ${legacy.internal_terms}건`);
if (piiPhone) warn(`개인 휴대폰 번호(플레이스홀더·공개 대표번호 제외): ${piiPhone}건 — ${[...piiFiles].join(", ")}`);
if (piiBiz) warn(`사업자등록번호 패턴: ${piiBiz}건`);
if (igBad.length) warn(`인스타 임베드 비정규화(계정명/쿼리 등): ${igBad.length}건 — 예) ${igBad.slice(0, 3).join(" | ")}`);
if (newsRelay.length) warn(`news.google.com 중계 URL: ${newsRelay.join(", ")}`);
if (syncMiss.length) warn(`sitemap/llms 동기화 주의: ${syncMiss.length}건 — ${syncMiss.slice(0, 5).join("; ")}`);

// 비밀값/PII는 모드 불문 하드 FAIL
if (secretHits.length) for (const h of secretHits) fail(`비밀값/PII 의심: ${h}`);

const snapshot = {
  updated_at: new Date().toISOString(),
  counts,
  legacy,
  ig_nonconform: igBad.length,
  news_relay_files: newsRelay.length,
};

if (MODE === "audit") {
  writeFileSync(BASELINE, JSON.stringify(snapshot, null, 2) + "\n");
  console.log("=== verify-journal: BASELINE AUDIT ===");
  console.log("counts:", JSON.stringify(counts));
  console.log(`JSON-LD: ok=${ldOk} bad=${ldBad}`);
  console.log(`IG embed: conform=${igConform} nonconform=${igBad.length}`);
  console.log("\n-- LEGACY/WARN (임의 수정 금지, 윤형 확인용) --");
  (warns.length ? warns : ["(없음)"]).forEach((w) => console.log(" •", w));
  if (problems.length) { console.log("\n-- HARD (비밀값/PII 등, 즉시 정비 필요) --"); problems.forEach((p) => console.log(" ✗", p)); }
  console.log(`\n기준선 기록: scripts/journal-baseline.json`);
  console.log(`RESULT: AUDIT COMPLETE${secretHits.length ? " (단, 실제 토큰 유출 발견 — 즉시 정비 필요)" : ""}`);
  process.exit(secretHits.length ? 1 : 0);
}

if (MODE === "update") {
  const base = loadBaseline();
  if (base) {
    for (const k of Object.keys(counts)) if (counts[k] < (base.counts?.[k] ?? 0)) fail(`기준선 하향 거부: ${k} ${base.counts[k]} → ${counts[k]}`);
    for (const k of Object.keys(legacy)) if (legacy[k] > (base.legacy?.[k] ?? 0)) fail(`레거시 증가(회귀) 차단: ${k} ${base.legacy?.[k] ?? 0} → ${legacy[k]}`);
    if (igBad.length > (base.ig_nonconform ?? 0)) fail(`인스타 비정규화 증가: ${base.ig_nonconform} → ${igBad.length}`);
  }
  if (problems.length) { console.log("UPDATE-BASELINE 거부:"); problems.forEach((p) => console.log(" ✗", p)); process.exit(1); }
  writeFileSync(BASELINE, JSON.stringify(snapshot, null, 2) + "\n");
  console.log("기준선 상향 갱신 완료:", JSON.stringify(counts));
  process.exit(0);
}

// MODE === verify : 기준선 대비 회귀만 FAIL
const base = loadBaseline();
if (!base) { console.log("기준선 없음 → 먼저 `--baseline-audit`를 실행하세요."); process.exit(1); }
for (const k of Object.keys(counts)) if (counts[k] < (base.counts?.[k] ?? 0)) fail(`기준선 감소(삭제 의심): ${k} ${base.counts[k]} → ${counts[k]}`);
for (const k of Object.keys(legacy)) if (legacy[k] > (base.legacy?.[k] ?? 0)) fail(`레거시 신규 추가(회귀): ${k} ${base.legacy?.[k] ?? 0} → ${legacy[k]}`);
if (igBad.length > (base.ig_nonconform ?? 0)) fail(`인스타 임베드 비정규화 신규 추가: ${base.ig_nonconform} → ${igBad.length}`);
for (const x of syncMiss) fail(x);
if (newsRelay.length > (base.news_relay_files ?? 0)) fail(`news.google.com 중계 URL 신규 유입: ${newsRelay.join(", ")}`);

console.log("=== verify-journal: VERIFY ===");
console.log("counts:", JSON.stringify(counts), "/ baseline:", JSON.stringify(base.counts));
if (warns.length) { console.log("\n-- WARN --"); warns.forEach((w) => console.log(" •", w)); }
if (problems.length) {
  console.log("\n-- FAIL --"); problems.forEach((p) => console.log(" ✗", p));
  console.log(`\nRESULT: FAIL ${problems.length}건`);
  process.exit(1);
}
console.log("\nRESULT: PASS (FAIL 0건)");
process.exit(0);
