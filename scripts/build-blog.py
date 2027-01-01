#!/usr/bin/env python3
"""S2:U 웹블로그(/journal/) 정적 페이지 생성기 (r7 라이브 동기화 버전).

입력  scripts/journal-posts.json      허브(r7)·세션 5편·프로젝트 21편(noindex 5편 포함)·프로그램·코치·FAQ
      scripts/journal-citations.json  사례별 공개 출처(비인스타 기사·유튜브·네이버블로그·웹·외부 인스타) 및 /journal/sources/
      scripts/journal-mentions.json   세션 COMMUNITY VOICES 용 인스타그램 원문 링크(사진 미저장)
      profile/index.html 등           홈 저널 목록(scripts/sync-journal.py 재사용)
출력  journal/index.html
      journal/sessions/<slug>/index.html  (5편)
      journal/projects/<slug>/index.html  (21편: 공개 16 + noindex 보관 5)
      journal/sources/index.html
      llms.txt
      sitemap.xml
index.html 과 profile/ 은 읽기만 한다.

  python3 scripts/build-blog.py             실제 반영용. approved:true 항목만 생성
  python3 scripts/build-blog.py --check     디스크 변경 없이 린트 + 현재 파일과의 diff 여부만 검사
  python3 scripts/build-blog.py --preview   _preview/ 용. 상대 경로 + 사진 복사 + 승인 전 항목까지 표시
  python3 scripts/build-blog.py --lint      생성된 파일만 다시 검사
대외 표기·구조 규칙을 하나라도 어기면 아무 파일도 쓰지 않고 종료 코드 1로 끝난다.
"""
import html as H
import importlib.util
import json
import os
import re
import shutil
import sys
import urllib.parse

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
PREVIEW = "--preview" in sys.argv
CHECK = "--check" in sys.argv
SITE_ROOT = os.path.dirname(OUT) if os.path.basename(OUT) == "_preview" else OUT

DATA = json.load(open(os.path.join(HERE, "journal-posts.json"), encoding="utf-8"))
MENTIONS = json.load(open(os.path.join(HERE, "journal-mentions.json"), encoding="utf-8"))
CITATIONS_PATH = os.path.join(HERE, "journal-citations.json")
CITATIONS = json.load(open(CITATIONS_PATH, encoding="utf-8")) if os.path.exists(CITATIONS_PATH) else {"cases": {}, "sources_page": {}}

SITE = DATA["site"]
BRAND = DATA["brand_sentence"]
POSTS = DATA["posts"]
PROJECTS = DATA.get("projects", [])
HUB = DATA.get("r7_hub", {})
IG = "https://www.instagram.com/s2useoul/"
PHOTO = "/profile/media/s/"
ORG_ID = SITE + "/#organization"
VALID_SOURCE_TYPES = {"news", "official", "youtube", "naver_blog", "blog", "web", "instagram", "playlist"}

e = lambda s: H.escape(str(s), quote=True)


def e_attr(s):
    """HTML 속성 이스케이프 (&, <, >, " 만 이스케이프; 아포스트로피는 원형 보존)."""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def e_text(s):
    """HTML 텍스트 노드 이스케이프 (&, <, > 만 이스케이프)."""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plain_title(s):
    """NBSP를 일반 공백으로 정규화한 제목(aria-label·JSON-LD 용)."""
    return str(s).replace("\u00a0", " ")


# ---------------------------------------------------------------- Instagram 임베드 정규화 (2026-12-28~29 규칙)
IG_EMBED_CANON_RE = re.compile(r"^https://www\.instagram\.com/(p|reel)/[A-Za-z0-9_-]+/embed/$")


IG_RESERVED_SEGMENTS = {
    "share", "embed", "explore", "accounts", "stories", "reel", "reels",
    "p", "tv", "direct", "api", "graphql", "oauth", "developer", "about",
}
IG_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def normalize_instagram_embed_url(url):
    """Instagram iframe embed URL 정규화.

    - 호스트는 instagram.com / www.instagram.com 만 허용 (포트·인증정보·공백·제어문자 거부)
    - 계정명 경로(/s2useoul/ 등), 쿼리 문자열(?...), #fragment 제거
    - 반드시 https://www.instagram.com/{p|reel}/{code}/embed/ 형식으로만 반환
    - 게시물 코드 대소문자 보존, /embed/ 는 정확히 1회만 부착
    - 유효하지 않으면 None 반환 (호출부는 iframe 없이 원문 링크만 출력)
    """
    if not isinstance(url, str):
        return None
    raw = url.strip()
    if not raw or any(ord(ch) < 32 or ch.isspace() for ch in raw):
        return None
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.netloc.lower() not in ("instagram.com", "www.instagram.com"):
        return None
    segs = [seg for seg in parsed.path.split("/") if seg]
    while segs and segs[-1].lower() in ("embed", "captioned"):
        segs.pop()
    if len(segs) == 2:
        kind, code = segs[0].lower(), segs[1]
    elif len(segs) == 3:
        user = segs[0]
        if user.lower() in IG_RESERVED_SEGMENTS or not IG_USERNAME_RE.fullmatch(user):
            return None
        kind, code = segs[1].lower(), segs[2]
    else:
        return None
    if kind not in ("p", "reel") or not re.fullmatch(r"[A-Za-z0-9_-]+", code):
        return None
    return f"https://www.instagram.com/{kind}/{code}/embed/"


def render_instagram_embed(url, title="Instagram 게시물"):
    """정규화된 Instagram iframe HTML 반환. 유효하지 않은 URL이면 빈 문자열 반환."""
    embed_url = normalize_instagram_embed_url(url)
    if not embed_url:
        return ""
    return (
        f'<iframe class="ig-embed" src="{e_attr(embed_url)}" '
        f'title="{e_attr(title)}" loading="lazy" allowtransparency="true" frameborder="0"></iframe>'
    )


# ---------------------------------------------------------------- 데이터
def mask(s):
    """세션 기록은 파트너 실명을 그대로 쓴다 (2026-12-28 결정)."""
    return s


def date_key(d):
    n = [int(x) for x in re.findall(r"\d+", d or "")][:3]
    return tuple(n + [0] * (3 - len(n)))


def archive():
    """홈 저널과 같은 목록. 소개서가 바뀌면 여기도 따라온다."""
    path = os.path.join(SITE_ROOT, "scripts", "sync-journal.py")
    spec = importlib.util.spec_from_file_location("sync_journal", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows, used = [], set()
    for w in mod.build():
        o = DATA["archive_overrides"].get(w["t"], {})
        if o:
            used.add(w["t"])
        r = {k: mask(str(o.get(k, w[k]))) for k in ("t", "d", "cat", "date", "place")}
        r["slug"] = o.get("slug", "")
        rows.append(r)
    for t in set(DATA["archive_overrides"]) - used:
        print("warn: archive_overrides 제목이 홈 저널에 없음:", t)
    dated = sorted([r for r in rows if r["date"]], key=lambda r: date_key(r["date"]), reverse=True)
    return dated + [r for r in rows if not r["date"]]


def mentions(slug=None):
    seen, out = set(), []
    for m in MENTIONS:
        if m["post_id"] in seen or not (m.get("approved", True) or PREVIEW):
            continue
        if slug is None or m["session_slug"] == slug:
            seen.add(m["post_id"])
            out.append(m)
    return out


def case_citations(case_key):
    """사례별 공개 출처 목록(approved:true 또는 --preview)."""
    items = CITATIONS.get("cases", {}).get(case_key, [])
    return [c for c in items if c.get("approved", True) or PREVIEW]


def citation_meta(c):
    rel = c.get("relation", "").strip()
    pub = c.get("publisher", "").strip()
    return f"{rel} · {pub}" if rel and pub else (rel or pub)


# ---------------------------------------------------------------- 세션 스타일 (기존 세션 상세 5편 유지)
SESSION_CSS = """
/* S2:U house style: off-black club night, bone type, Bebas numerals; Movement red / Recovery blue as the only two signals */
:root{--off-black:#0c0c0d;--black-2:#141416;--bone:#f4f2ed;--bone-dim:rgba(244,242,237,0.62);--fog:#c9cdd0;--line:rgba(244,242,237,0.14);--line-strong:rgba(244,242,237,0.28);--move-red:#ff3d2e;--recover-blue:#5b93d6;--display:'Bebas Neue','Oswald',Impact,sans-serif;--body:'Pretendard','Noto Sans KR',-apple-system,sans-serif;color-scheme:dark}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%;background:var(--off-black)}
body{margin:0;overflow-x:hidden;background:var(--off-black);color:var(--bone);font-family:var(--body);font-size:16px;line-height:1.75;-webkit-font-smoothing:antialiased;word-break:keep-all;overflow-wrap:anywhere}
img{display:block;max-width:100%;height:auto}
h1,h2,h3,p,ul,ol,dl,dd,figure{margin:0;padding:0}h1,h2,h3{text-wrap:balance}ul,ol{list-style:none}
a{color:inherit;text-decoration:none}
a:focus-visible{outline:2px solid var(--move-red);outline-offset:3px}
.wrap{max-width:1240px;margin:0 auto;padding-inline:clamp(16px,4vw,48px)}
.eyebrow{font-family:var(--display);font-size:20px;letter-spacing:.14em;color:var(--bone-dim)}
section{padding-block:clamp(64px,10vw,128px);border-top:1px solid var(--line)}
.top{display:flex;justify-content:space-between;align-items:center;gap:16px;padding-block:22px;position:relative;z-index:2}
.top .sym{display:flex;align-items:center;gap:14px}
.top img{height:40px;width:auto}
.top span,.top nav a{font-family:var(--display);letter-spacing:.16em;font-size:15px;color:var(--bone-dim)}
.top nav{display:flex;gap:20px}.top nav a{padding-block:10px;transition:color .25s}.top nav a:hover{color:var(--move-red)}
.glow{position:relative;overflow:hidden}
.glow::before{content:'';position:absolute;inset:0;pointer-events:none;background:linear-gradient(180deg,transparent 55%,#0c0c0d),radial-gradient(62% 52% at 84% 14%,rgba(255,61,46,.42),transparent 68%),radial-gradient(70% 58% at 10% 74%,rgba(43,108,176,.52),transparent 70%)}
.glow>*{position:relative}
.hero{border-top:none;padding-block:clamp(72px,12vw,168px) clamp(56px,9vw,112px)}
.hero h1{font-family:var(--display);font-weight:400;font-size:clamp(72px,15vw,208px);line-height:.84;letter-spacing:.005em;margin-top:10px}
em{font-style:normal;color:var(--move-red)}
.hero-row{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:clamp(24px,5vw,72px);align-items:end;margin-top:clamp(28px,4vw,48px)}
.flow{display:flex;flex-wrap:wrap;gap:6px 14px;font-family:var(--display);font-size:clamp(24px,3vw,38px);letter-spacing:.05em;line-height:1.2}
.flow .m{color:var(--move-red)}.flow .r{color:var(--recover-blue)}.flow i{font-style:normal;color:var(--bone-dim)}
.lede{color:var(--bone-dim);font-size:clamp(16px,1.5vw,18px);max-width:36em}.lede b{color:var(--bone);font-weight:700}
.head{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:clamp(16px,4vw,56px);align-items:end;margin-bottom:clamp(32px,5vw,64px)}
.head h2{font-family:var(--display);font-weight:400;font-size:clamp(48px,7vw,96px);line-height:.9;letter-spacing:.01em;margin-top:8px}
.head p:not(.eyebrow){color:var(--bone-dim);max-width:36em}
.feature{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:clamp(20px,3vw,40px);align-items:start;padding-block:clamp(28px,4vw,44px);border-top:1px solid var(--line)}
.feature:first-of-type{border-top:none;padding-top:0}
.media{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.media img{width:100%;aspect-ratio:16/10;object-fit:cover;border-radius:2px;background:var(--black-2)}
.media img:first-child{grid-column:span 2;aspect-ratio:16/8}
.meta{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;margin-bottom:14px}
.tag{font-family:var(--display);letter-spacing:.12em;font-size:15px;padding:3px 10px;border:1px solid var(--line-strong);border-radius:999px;line-height:1.3}
.tag.m{border-color:var(--move-red);color:var(--move-red)}.tag.r{border-color:var(--recover-blue);color:var(--recover-blue)}
.date{font-family:var(--display);letter-spacing:.1em;color:var(--bone-dim);font-size:17px}
.feature h3{font-size:clamp(24px,2.6vw,32px);font-weight:900;line-height:1.25;letter-spacing:-.01em}
.feature h3 a{transition:color .25s}.feature h3 a:hover{color:var(--move-red)}
.with{font-family:var(--display),var(--body);letter-spacing:.1em;color:var(--fog);font-size:18px;margin-top:6px;line-height:1.45}
.desc{color:var(--bone-dim);margin-top:14px;font-size:15.5px}
.dash{margin-top:14px;display:flex;flex-direction:column;gap:6px;font-size:14.5px;color:var(--fog)}
.dash li::before{content:"— ";color:var(--move-red)}
.more{display:inline-block;margin-top:20px;font-family:var(--display);letter-spacing:.12em;font-size:18px;border-bottom:1px solid var(--line-strong);transition:color .25s,border-color .25s}
.more:hover{color:var(--move-red);border-color:var(--move-red)}
.works{border-top:1px solid var(--line-strong)}
.work{display:grid;grid-template-columns:52px minmax(0,1.15fr) minmax(0,1.5fr) 72px;align-items:baseline;gap:clamp(14px,3vw,36px);padding:clamp(20px,2.6vw,30px) 6px;border-bottom:1px solid var(--line);transition:background .3s ease,padding-left .3s ease}
.work-i{font-family:var(--display);font-size:15px;color:var(--bone-dim);letter-spacing:.06em}
.work-t{display:block;font-family:var(--display),var(--body);font-size:clamp(21px,2.6vw,30px);line-height:1.1;letter-spacing:.02em;transition:color .3s ease}
.work-c{display:block;margin-top:8px;font-size:12px;letter-spacing:.1em;color:var(--bone-dim);line-height:1.5}
.work-d{font-size:14px;line-height:1.65;color:var(--bone-dim)}
.work-go{font-family:var(--display);font-size:16px;letter-spacing:.12em;white-space:nowrap;text-align:right;transition:color .3s}
.work:hover{background:rgba(244,242,237,.032);padding-left:16px}.work:hover .work-t,.work:hover .work-go{color:var(--move-red)}
.pillars{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-top:1px solid var(--line-strong)}
.pillar{padding:26px 22px 8px 0;min-width:0}.pillar+.pillar{padding-left:22px;border-left:1px solid var(--line)}
.pillar span{font-family:var(--display);letter-spacing:.14em;font-size:18px;color:var(--bone-dim)}
.pillar h3{font-family:var(--display);font-weight:400;font-size:clamp(30px,3vw,42px);letter-spacing:.03em;line-height:1;margin-top:6px}
.pillar:nth-child(1) h3{color:var(--move-red)}.pillar:nth-child(4) h3{color:var(--recover-blue)}
.pillar p{color:var(--bone-dim);font-size:15px;margin-top:10px}
.sub{font-family:var(--display);font-weight:400;font-size:clamp(30px,3.4vw,46px);letter-spacing:.03em;line-height:1;margin:clamp(48px,7vw,88px) 0 22px}
.hair-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line)}
.hair-grid.four{grid-template-columns:repeat(4,minmax(0,1fr))}
.hair-grid>*{background:#0c0c0d;padding:clamp(20px,2.4vw,28px);min-width:0;display:flex;flex-direction:column;gap:8px}
.hair-grid .k{font-family:var(--display);font-size:26px;letter-spacing:.04em;line-height:1.05}
.hair-grid h4{margin:0;font-size:19px;font-weight:700;line-height:1.4}
.hair-grid .t{font-size:14px;color:var(--fog)}
.hair-grid p{color:var(--bone-dim);font-size:14.5px;line-height:1.65}
.voice .handle{font-family:var(--display);letter-spacing:.08em;color:var(--move-red);font-size:19px}
.voice .go{margin-top:auto;padding-top:8px;font-family:var(--display);letter-spacing:.12em;font-size:15px;color:var(--bone-dim);transition:color .25s}
a.voice{transition:background .25s}a.voice:hover{background:var(--black-2)}a.voice:hover .go{color:var(--bone)}
a.voice:focus-visible{outline-offset:-3px}
.net{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.6fr);gap:clamp(24px,5vw,72px);align-items:start;margin-bottom:clamp(36px,5vw,64px)}
.net h2{font-family:var(--display);font-weight:400;font-size:clamp(34px,4vw,54px);line-height:.95;margin-top:14px}
.net p:not(.eyebrow){margin-top:14px;color:var(--bone-dim);max-width:24em}
.big{font-family:var(--display);font-size:clamp(120px,18vw,240px);line-height:.8;color:var(--move-red);margin-top:14px}
.handles{display:flex;flex-wrap:wrap;gap:8px}
.handles a{font-size:13px;border:1px solid var(--line-strong);border-radius:999px;padding:4px 11px;color:var(--bone-dim);transition:color .15s,border-color .15s}
.handles a:hover{color:var(--bone);border-color:var(--move-red)}
.faq{border-top:1px solid var(--line-strong)}
.faq>div{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:8px clamp(16px,4vw,56px);padding-block:24px;border-bottom:1px solid var(--line)}
.faq dt{font-weight:700;font-size:17px;line-height:1.5}.faq dd{color:var(--bone-dim);font-size:15.5px}
.contact{display:flex;justify-content:space-between;align-items:end;gap:28px;flex-wrap:wrap}
.contact h2{font-family:var(--display);font-weight:400;font-size:clamp(64px,10vw,140px);line-height:.85}
.contact dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:8px 20px}
.contact dt{font-family:var(--display);letter-spacing:.14em;color:var(--bone-dim)}
.contact a{border-bottom:1px solid var(--line-strong)}.contact a:hover{color:var(--move-red)}
footer{padding-block:28px 52px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-family:var(--display);letter-spacing:.14em;color:var(--bone-dim);border-top:1px solid var(--line)}
/* 글 상세 */
.case-hero{border-top:none;padding-block:clamp(44px,7vw,96px) clamp(36px,5vw,64px)}
.case-hero h1 .d{display:block;font-family:var(--display);font-weight:400;font-size:clamp(56px,10.5vw,148px);line-height:.86;letter-spacing:.01em}
.case-hero h1 .ko{display:block;font-size:clamp(22px,2.8vw,36px);font-weight:900;line-height:1.35;letter-spacing:-.01em;margin-top:clamp(20px,3vw,32px)}
.case-hero .lede{margin-top:16px;max-width:42em;color:var(--fog)}
.case-media img{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:2px;background:var(--black-2)}
.case-body{max-width:1100px;margin:0 auto;padding:clamp(32px,5vw,64px) clamp(16px,4vw,48px) clamp(56px,8vw,104px)}
.case-meta{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:22px 30px;padding-block:24px;border-block:1px solid var(--line)}
.case-meta dt{font-family:var(--display);font-size:15px;letter-spacing:.14em;color:var(--bone-dim)}
.case-meta dd{margin-top:6px;font-size:15px;line-height:1.6}
.qa{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:12px clamp(16px,4vw,56px);padding-block:clamp(30px,4vw,48px);border-bottom:1px solid var(--line)}
.qa h2{font-size:clamp(21px,2.2vw,28px);font-weight:900;line-height:1.4;letter-spacing:-.01em}
.qa p{color:var(--bone-dim);font-size:16.5px;line-height:1.85}
.steps{margin-top:16px;display:flex;flex-direction:column;gap:8px;color:var(--fog);font-size:15.5px;counter-reset:s}
.steps li{counter-increment:s;display:flex;gap:14px;align-items:baseline}.steps li::before{content:counter(s,decimal-leading-zero);font-family:var(--display);font-size:18px;color:var(--move-red)}
.gallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:clamp(32px,5vw,56px)}
.gallery img{width:100%;aspect-ratio:3/4;object-fit:cover;border-radius:2px;background:var(--black-2)}
.gallery figcaption{margin-top:8px;font-size:13.5px;color:var(--bone-dim);line-height:1.5}
.block{margin-top:clamp(52px,7vw,88px)}
.block .eyebrow{margin-bottom:18px}
.case-next{margin-top:clamp(52px,7vw,90px);padding-block:26px;border-block:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;gap:16px;transition:padding-left .3s}
.case-next small{display:block;font-family:var(--display);font-size:16px;letter-spacing:.14em;color:var(--bone-dim)}
.case-next b{display:block;font-weight:900;font-size:clamp(20px,2.6vw,32px);line-height:1.35;margin-top:8px;transition:color .3s}
.case-next i{font-style:normal;font-size:26px;color:var(--bone-dim)}
.case-next:hover{padding-left:16px}.case-next:hover b{color:var(--move-red)}
@media (max-width:960px){.hero-row,.head,.feature,.net{grid-template-columns:minmax(0,1fr)}.pillars{grid-template-columns:repeat(2,minmax(0,1fr))}.pillar:nth-child(3){padding-left:0;border-left:none}.pillar:nth-child(n+3){border-top:1px solid var(--line)}.hair-grid,.hair-grid.four{grid-template-columns:repeat(2,minmax(0,1fr))}.case-meta{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:760px){.work{grid-template-columns:30px minmax(0,1fr);gap:12px}.work-d{grid-column:2/-1}.work-go{grid-column:2/-1;text-align:left}.work-go:empty{display:none}.faq>div,.qa{grid-template-columns:minmax(0,1fr)}.handles a{padding:9px 14px;font-size:14px}}
@media (max-width:560px){.hair-grid,.hair-grid.four{grid-template-columns:minmax(0,1fr)}.top span{display:none}.gallery{grid-template-columns:repeat(2,minmax(0,1fr))}.gallery figure:first-child{grid-column:span 2}.case-media img,.gallery figure:first-child img{aspect-ratio:3/4}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""

PRESS_CSS = (
    "<style>.press{list-style:none;margin:0;padding:0;border-top:1px solid rgba(244,241,236,.16)}"
    ".press li{border-bottom:1px solid rgba(244,241,236,.16)}"
    ".press a{display:block;padding:16px 0;color:inherit;text-decoration:none}"
    ".press a:hover b{text-decoration:underline}"
    ".press small{display:block;opacity:.62;font-size:13px;margin-bottom:4px}"
    ".press b{font-weight:500;line-height:1.5}"
    ".press-more summary{cursor:pointer;padding:16px 0;opacity:.8}</style>"
)

SOUND_BTN_SVG = (
    '<svg aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" '
    'stroke-linejoin="round" stroke-width="1.9" viewbox="0 0 24 24">'
    '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>'
    '<line x1="22" x2="16" y1="9" y2="15"></line>'
    '<line x1="16" x2="22" y1="9" y2="15"></line></svg>'
)

CARD_SIZES = "(max-width: 500px) calc(100vw - 40px), (max-width: 830px) 45vw, (max-width: 1120px) 29vw, calc((100vw - 172px) / 3)"


# ---------------------------------------------------------------- 공통 조각
def dims(src):
    """JPEG 크기(레이아웃 밀림 방지용 width/height)."""
    with open(SITE_ROOT + PHOTO + src, "rb") as f:
        b = f.read()
    i = 2
    while i < len(b):
        mk, ln = b[i + 1], int.from_bytes(b[i + 2:i + 4], "big")
        if mk in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + ln
    return 1600, 1000


def img(m, lazy=True):
    w, h = dims(m["src"])
    pos = ' style="object-position:%s"' % e(m["pos"]) if m.get("pos") else ""
    load = ' loading="lazy" decoding="async"' if lazy else ' fetchpriority="high"'
    return '<img src="%s%s" alt="%s" width="%d" height="%d"%s%s>' % (PHOTO, m["src"], e(m["alt"]), w, h, pos, load)


def tags(p):
    return "".join('<span class="tag %s">%s</span>' % (c, t) for t, c in p["tags"])


def post_url(p):
    return "/journal/sessions/%s/" % p["slug"]


def project_url(pr):
    return "/journal/projects/%s/" % pr["slug"]


def faq(items):
    return '<dl class="faq">%s</dl>' % "".join(
        "<div><dt>%s</dt><dd>%s</dd></div>" % (e(i["q"]), e(i["a"])) for i in items)


def voices(items):
    role = {"official": "S2:U", "partner": "파트너", "creator": "크리에이터", "participant": "참가자", "external": "외부"}
    return "".join(
        '<a class="voice" href="%s" target="_blank" rel="noopener"><span class="handle">%s</span><span class="t">%s</span><p>%s</p><span class="go">INSTAGRAM →</span></a>'
        % (e(m["url"]), e(m["handle"]), role.get(m["role"], "외부"), e(m["summary_ko"])) for m in items)


def ld_session(obj):
    return '<script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def ld_r7(obj):
    return '<script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def org_session():
    return {"@type": "Organization", "@id": ORG_ID, "name": "에스투유", "alternateName": ["S2:U", "S2U", "Sustain to You"],
            "url": SITE + "/", "logo": SITE + "/s2u-symbol-white.png", "email": "contact@sustaintoyou.com",
            "description": BRAND, "sameAs": [IG]}


def org_r7():
    return {"@type": "Organization", "@id": ORG_ID, "name": "S2:U",
            "url": SITE + "/", "logo": SITE + "/s2u-symbol-white.png",
            "email": "contact@sustaintoyou.com", "sameAs": [IG]}


def faq_ld(items, url):
    return {"@type": "FAQPage", "@id": url + "#faq", "mainEntity": [
        {"@type": "Question", "name": i["q"], "acceptedAnswer": {"@type": "Answer", "text": i["a"]}} for i in items]}


def crumbs(*pairs):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n + 1, "name": a, "item": SITE + b} for n, (a, b) in enumerate(pairs)]}


def session_top(label):
    return ('<header class="wrap top"><a class="sym" href="/" aria-label="S2:U 홈으로"><img src="/s2u-symbol-white.png?v=2" alt="S2:U 심볼">'
            '<span>%s</span></a><nav aria-label="주요 메뉴"><a href="/journal/">JOURNAL</a><a href="%s" target="_blank" rel="noopener">INSTAGRAM</a></nav></header>' % (label, IG))


SESSION_FOOT = '<footer class="wrap"><span>S2:U — SUSTAIN TO YOU</span><span>SEOUL, KR</span></footer>'


def case_lookup():
    """모든 사례(세션 5 + 프로젝트 21)를 key('sessions/<slug>'|'projects/<slug>')로 조회."""
    idx = {}
    for p in POSTS:
        idx[f"sessions/{p['slug']}"] = ("sessions", p)
    for pr in PROJECTS:
        idx[f"projects/{pr['slug']}"] = ("projects", pr)
    return idx


def visible_hub_cases():
    """허브·llms에 노출할 사례 순서(noindex/hidden 및 card 누락 항목 제외)."""
    lookup = case_lookup()
    out = []
    for k in HUB.get("cases_order", []):
        if k not in lookup:
            continue
        kind, obj = lookup[k]
        if kind == "projects" and (obj.get("hidden") or obj.get("noindex")):
            continue
        if not obj.get("card"):
            continue
        out.append((k, kind, obj))
    return out


# ---------------------------------------------------------------- r7 허브 (journal/index.html)
def render_hub_card(case_key, kind, obj):
    slug = obj["slug"]
    card = obj["card"]
    href = f"{kind}/{slug}/index.html"
    title_html = e_text(card["title"])
    title_plain = plain_title(card["title"])
    thumb = card["thumb"]
    if card.get("video_preview"):
        vp = card["video_preview"]
        vclass = f' class="{e_attr(vp["video_class"])}"' if vp.get("video_class") else ""
        has_audio = "true" if vp.get("has_audio", True) else "false"
        media_html = (
            f'<div class="{e_attr(vp["wrapper_class"])}" data-case-slug="{e_attr(slug)}" '
            f'data-has-audio="{has_audio}" data-title="{e_attr(vp["title"])}">'
            f'<video aria-hidden="true"{vclass} controlslist="nodownload noremoteplayback nofullscreen" '
            f'disablepictureinpicture="" id="{e_attr(vp["id"])}" muted="" playsinline="" preload="none" tabindex="-1">'
            f'<source data-src="{e_attr(vp["src"])}" type="video/mp4"/></video>'
            f'<img alt="{e_attr(thumb["alt"])}" class="media-poster frame-fill" decoding="async" '
            f'height="{thumb["height"]}" loading="{e_attr(thumb["loading"])}" sizes="{CARD_SIZES}" '
            f'src="{e_attr(thumb["src"])}" srcset="{e_attr(thumb["srcset"])}" width="{thumb["width"]}"/>'
            f'<p aria-live="polite" class="media-status" role="status"></p>'
            f'<a aria-label="{e_attr(title_plain)} 상세 보기" class="card-frame-link" data-case-link="" href="{e_attr(href)}"></a>'
            f'<button aria-label="{e_attr(title_plain)} 소리 켜기" aria-pressed="false" class="media-sound-btn" '
            f'data-sound-icon="muted" type="button">{SOUND_BTN_SVG}</button></div>'
        )
    else:
        media_html = (
            f'<a aria-label="{e_attr(title_plain)} 상세 보기" class="scene-image card-frame" data-case-link="" href="{e_attr(href)}">'
            f'<img alt="{e_attr(thumb["alt"])}" class="frame-fill" decoding="async" '
            f'height="{thumb["height"]}" loading="{e_attr(thumb["loading"])}" sizes="{CARD_SIZES}" '
            f'src="{e_attr(thumb["src"])}" srcset="{e_attr(thumb["srcset"])}" width="{thumb["width"]}"/></a>'
        )
    prog = HUB.get("case_programs", {}).get(slug, "")
    prog_attr = f' data-program="{e_attr(prog)}"' if prog else ""
    copy_parts = []
    if card.get("editorial_purpose"):
        copy_parts.append(f'<p class="editorial-purpose">{e_text(card["editorial_purpose"])}</p>')
    copy_parts.append(f'<p class="eyebrow">{e_text(card["date"])}</p>')
    copy_parts.append(f'<h2><a data-case-link="" href="{e_attr(href)}">{title_html}</a></h2>')
    if card.get("actual_role"):
        copy_parts.append(f'<p class="actual-role"><span>S2:U</span> {e_text(card["actual_role"])}</p>')
    elif card.get("card_summary"):
        copy_parts.append(f'<p class="card-summary">{e_text(card["card_summary"])}</p>')
    copy_parts.append(f'<a class="read-case" data-case-link="" href="{e_attr(href)}">장면과 실제 역할 보기 ↗</a>')
    return (
        f'<article class="card" data-case="{e_attr(slug)}"{prog_attr} data-category="{e_attr(card.get("category", ""))}" '
        f'data-purpose="{e_attr(card.get("purpose", ""))}" data-way="{e_attr(card.get("way", ""))}">'
        f'{media_html}<div class="card-copy">{"".join(copy_parts)}</div></article>'
    )


def hub():
    vis = visible_hub_cases()
    css_ver = HUB.get("hub_css_version") or HUB.get("css_version", "1229")
    js_ver = HUB.get("experience_js_version", "")
    js_q = f"?v={e_attr(js_ver)}" if js_ver else ""
    programs_html = HUB.get("program_section_html", "")
    all_btn = ('<button aria-pressed="true" class="program-all" data-axis="program" data-value="" type="button">전체 기록 보기</button>'
               if programs_html else "")
    hub_title = HUB["title"]
    hub_desc = HUB["description"]
    hub_og = HUB["og_image"]

    item_list = [
        {"@type": "ListItem", "position": i + 1, "name": plain_title(obj["card"]["title"]),
         "url": f"{SITE}/journal/{kind}/{obj['slug']}/"}
        for i, (_, kind, obj) in enumerate(vis)
    ]
    graph = [
        org_r7(),
        {
            "@type": "CollectionPage",
            "@id": f"{SITE}/journal/#journal",
            "url": f"{SITE}/journal/",
            "headline": "S2:U 저널",
            "description": hub_desc,
            "inLanguage": "ko",
            "publisher": {"@id": ORG_ID},
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(vis), "itemListElement": item_list},
        },
    ]

    cards_html = "".join(render_hub_card(k, kind, obj) for k, kind, obj in vis)
    sf = HUB["separate_film"]
    sf_audio = "true" if sf.get("has_audio", True) else "false"

    pl_html = "\n".join(
        f'<a aria-controls="plDock" aria-expanded="false" class="hero-pl-c" data-pl="{e_attr(pl["id"])}" '
        f'data-provider="{e_attr(pl["provider"])}" href="{e_attr(pl["href"])}" rel="noopener noreferrer" target="_blank">\n'
        f'<span class="pl-cover"><img alt="" class="ready" decoding="async" height="180" loading="lazy" '
        f'src="{e_attr(pl["cover"])}" width="180"/></span>\n'
        f'<span class="pl-name">{e_text(pl["name"])}</span><span class="pl-src">{e_text(pl["provider"])}</span>\n'
        f'</a>'
        for pl in HUB["playlists"]
    )
    partners_html = "\n".join(
        f'<img alt="{e_attr(pt["alt"])}" loading="lazy" src="{e_attr(pt["src"])}" style="{e_attr(pt["style"])}"/>'
        for pt in HUB["partners"]
    )

    return f"""<!DOCTYPE html>

<html lang="ko"><head>
<meta charset="utf-8"/>
<meta content="width=device-width,initial-scale=1,viewport-fit=cover" name="viewport"/>
<meta content="#0c0c0d" name="theme-color"/>
<title>{e_text(hub_title)}</title>
<meta content="{e_attr(hub_desc)}" name="description"/>
<link href="{SITE}/journal/" rel="canonical"/>
<meta content="website" property="og:type"/>
<meta content="{e_attr(hub_title)}" property="og:title"/>
<meta content="{e_attr(hub_desc)}" property="og:description"/>
<meta content="{SITE}/journal/" property="og:url"/>
<meta content="{e_attr(hub_og)}" property="og:image"/>
<meta content="ko_KR" property="og:locale"/>
<meta content="S2:U" property="og:site_name"/>
<meta content="summary_large_image" name="twitter:card"/>
<link href="../s2u-symbol-white.png" rel="icon"/>
<link href="../assets/local-fonts.css" rel="stylesheet"/>
<link href="../assets/production-shell.css" rel="stylesheet"/>
<link href="../assets/r7.css?v={e_attr(css_ver)}" rel="stylesheet"/>
{ld_r7({"@context": "https://schema.org", "@graph": graph})}
<script defer="" src="../assets/production-ecg.js"></script><script defer="" src="../assets/quiet-media.js"></script><script defer="" src="../assets/experience.js{js_q}"></script><script defer="" src="../assets/journal-shell.js"></script></head><body class="r6-index"><a class="journal-link-skip" href="#journal">저널 목록으로</a><div class="promo-bar">
<span>SEOUL · PERFORMANCE CULTURE BRAND</span>
<!-- 숨김 2026-12-29(윤형): 멤버십 <a href="https://sustaintoyou.com/#membership" rel="noopener noreferrer">얼리 멤버십</a> -->
</div><div class="topbar">
<a aria-label="S2:U 처음으로" class="logo" href="#top"><span class="logo-3d"><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(-2.5px)"/><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(-1.5px)"/><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(-0.5px)"/><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(0.5px)"/><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(1.5px)"/><img alt="" class="lg-c" src="../s2u-symbol-white.png" style="transform:translateZ(2.5px)"/><img alt="" class="lg-b" src="../s2u-symbol-white.png"/><img alt="에스투유 S2:U 심볼" class="lg-f" src="../s2u-symbol-white.png"/></span></a>
<div class="top-right">
<a aria-label="S2:U Instagram (@s2useoul)" class="ig-icon" href="{IG}" rel="noopener noreferrer" target="_blank">
<svg aria-hidden="true" fill="none" height="22" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" viewbox="0 0 24 24" width="22"><rect height="18" rx="5" width="18" x="3" y="3"></rect><circle cx="12" cy="12" r="4.2"></circle><circle cx="17.3" cy="6.7" fill="currentColor" r="1" stroke="none"></circle></svg>
</a>
<button aria-controls="overlayNav" aria-expanded="false" class="menu-btn" id="menuOpen" type="button">
        MENU
        <span class="bars"><span></span><span></span></span>
</button>
</div>
</div><nav class="overlay-nav" id="overlayNav" inert="">
<button class="close-btn" id="menuClose" type="button">CLOSE ✕</button>
<ul class="nav-list">
<li><a href="https://sustaintoyou.com/#about" rel="noopener noreferrer"><span class="num">01</span>ABOUT</a></li>
<li><a href="https://sustaintoyou.com/#for-brands" rel="noopener noreferrer"><span class="num">02</span>FOR BRANDS</a></li>
<li><a href="https://sustaintoyou.com/#club" rel="noopener noreferrer"><span class="num">03</span>COMMUNITY</a></li>
<!-- 숨김 2026-12-29(윤형): 프로덕트 <li><a href="https://sustaintoyou.com/#product" rel="noopener noreferrer"><span class="num">04</span>PRODUCT</a></li> -->
<li><a href="#playlist"><span class="num">04</span>LIFESTYLE</a></li>
<li><a aria-current="page" href="#journal"><span class="num">05</span>JOURNAL</a></li>
</ul>
<div class="nav-foot">
<span>SEOUL, KR</span>
<a href="{IG}" rel="noopener noreferrer" target="_blank">INSTAGRAM</a>

<a href="https://sustaintoyou.com/profile/" rel="noopener noreferrer">COMPANY PROFILE</a>
<a href="#waitlist">WAITLIST</a>
</div>
</nav><header class="hero" id="top">
<div class="hero-bpm">
<div class="bpm-n"><span id="bpm">62</span><span>BPM</span></div>
<div class="bpm-hint"><i class="bpm-dot" id="bpmDot"></i>손가락으로 살짝 문질러보세요</div>
<div class="bpm-en">MOVE TO RAISE YOUR HEART RATE</div>
</div>
<div class="ecg-wrap"><canvas aria-hidden="true" class="ecg-band" id="ecg"></canvas></div>
<h1 class="hero-title">Sustain to <em>You</em></h1>
<div class="flow-chain" id="flowChain">
<button class="flow-w on" data-flow="join" data-href="https://sustaintoyou.com/#club" type="button">Movement</button>
<span class="flow-arr">→</span>
<button class="flow-w" data-flow="service" data-href="https://sustaintoyou.com/#club" type="button">Recovery</button>
<span class="flow-arr">→</span>
<button class="flow-w" data-flow="events" data-href="https://sustaintoyou.com/#club" type="button">Community</button>
<span class="flow-arr">→</span>
<button class="flow-w" data-flow="photo" data-href="https://sustaintoyou.com/#club" type="button">You</button>
</div>
<div class="scroll-cue"><i></i>SCROLL</div>
</header><nav class="viewbar" id="viewbar">
<div class="viewbar-in">
<button data-go="about" data-href="https://sustaintoyou.com/#about" type="button">ABOUT</button>
<button data-go="brands" data-href="https://sustaintoyou.com/#for-brands" type="button">FOR BRANDS</button>
<button data-go="club" data-href="https://sustaintoyou.com/#club" type="button">COMMUNITY</button>
<!-- 숨김 2026-12-29(윤형): 프로덕트 <button data-go="product" data-href="https://sustaintoyou.com/#product" type="button">PRODUCT</button> -->
<button data-go="playlist" data-section="playlist" type="button">PLAYLIST</button>
<button aria-current="page" class="on" data-go="journal" data-section="journal" type="button">JOURNAL</button>
</div>
</nav><main class="brand view on" data-view="journal" id="journal" tabindex="-1"><div class="brand-sec">{programs_html}<div id="archive"></div><h2 class="brand-h">S2:U 저널</h2><section class="collaborations" id="collaborations"><details class="experience-filter" id="experience-filter"><summary>경험과 역할로 찾기 <span aria-hidden="true">＋</span></summary><form data-experience-form=""><fieldset><legend>어떤 경험을 만들고 싶나요?</legend><div class="filter-buttons"><button aria-pressed="true" data-axis="purpose" data-value="" type="button">모두 보기</button><button aria-pressed="false" data-axis="purpose" data-value="experience" type="button">제품을 직접 경험하게</button><button aria-pressed="false" data-axis="purpose" data-value="space" type="button">공간에 새로운 장면을</button><button aria-pressed="false" data-axis="purpose" data-value="community" type="button">사람들이 다시 모이게</button><button aria-pressed="false" data-axis="purpose" data-value="recovery" type="button">운동 뒤 회복까지</button></div></fieldset><fieldset><legend>어떤 역할이 필요한가요?</legend><div class="filter-buttons"><button aria-pressed="true" data-axis="way" data-value="" type="button">모두 보기</button><button aria-pressed="false" data-axis="way" data-value="directing" type="button">디렉팅</button><button aria-pressed="false" data-axis="way" data-value="production" type="button">프로덕션</button><button aria-pressed="false" data-axis="way" data-value="promotion" type="button">프로모션</button><button aria-pressed="false" data-axis="way" data-value="merchandise" type="button">머천다이즈</button><button aria-pressed="false" data-axis="way" data-value="content" type="button">PR·콘텐츠</button><button aria-pressed="false" data-axis="way" data-value="talent" type="button">인력·커뮤니티</button></div></fieldset><div class="filter-actions"><button data-reset="" type="button">조건 초기화</button></div></form></details><div class="browse-status"><p aria-live="polite" data-count="">사례 {len(vis)}개</p>{all_btn}</div><noscript><p>모든 사례를 아래에서 읽을 수 있습니다.</p></noscript><div data-empty="" hidden=""><h2>이 조합의 기록은 아직 없어요.</h2><p>선택을 초기화하거나 만들고 싶은 경험을 문의해 주세요.</p><button data-reset="" type="button">조건 지우고 전체 보기</button><a href="#contact">협업 문의</a></div><div class="experience-grid" data-initial-count="{HUB.get('initial_count', 15)}" id="case-grid">{cards_html}</div><div class="case-more-action" data-more-action="" hidden=""><button aria-controls="case-grid" aria-expanded="false" type="button">{e_text(HUB.get('more_button_label', '더 보기'))}</button></div>
<details class="separate-film" data-separate-film="" hidden="">
<summary>{e_text(sf['summary'])}</summary>
<figure>
<div class="card-frame quiet-media" data-case-slug="{e_attr(sf['case_slug'])}" data-has-audio="{sf_audio}" data-title="{e_attr(sf['title'])}">
<video aria-hidden="true" class="frame-fill" muted="" playsinline="" preload="none" tabindex="-1">
<source data-src="{e_attr(sf['video_src'])}" type="video/mp4"/>
</video>
<img alt="" class="media-poster frame-fill" decoding="async" height="{sf['poster_height']}" loading="lazy" src="{e_attr(sf['poster_src'])}" width="{sf['poster_width']}"/>
<a aria-label="{e_attr(sf['aria_label'])}" class="card-frame-link" data-case-link="" href="{e_attr(sf['href'])}"></a>
<button aria-label="{e_attr(sf['title'])} 소리 켜기" aria-pressed="false" class="media-sound-btn" data-sound-icon="muted" type="button">{SOUND_BTN_SVG}</button>
<p class="media-status" role="status"></p>
</div>
<figcaption>{e_text(sf['caption'])}<br/><a data-case-link="" href="{e_attr(sf['href'])}">{e_text(sf['caption_link_label'])}</a></figcaption>
</figure>
</details></section><section id="contact"><h2>협업 문의</h2>
<div class="contact-panel">
<div class="contact-actions">
<a class="contact-action contact-primary" href="mailto:contact@sustaintoyou.com">이메일 문의하기</a>
<button class="contact-action" data-copy-email="" hidden="" type="button">이메일 주소 복사</button>
<a class="contact-action" href="{IG}" rel="noopener noreferrer" target="_blank">Instagram @s2useoul</a>
</div>
<p class="contact-address" data-contact-email="">contact@sustaintoyou.com</p>
<p class="r6-sr-only" data-copy-status="" role="status"></p>
</div></section></div></main><div aria-label="서울공예박물관 나이트 세션 필름" class="wait-art" role="img"><img alt="" decoding="async" height="720" id="waitFilmPoster" loading="lazy" src="../s2u-wait-film.jpg" width="1280"/><video aria-hidden="true" data-src="../s2u-wait-film.mp4" hidden="" id="waitFilm" loop="" muted="" playsinline="" preload="none"></video></div><div class="pl-strip" id="playlist">
<div aria-label="세션 플레이리스트" class="hero-pl" id="heroPl">
<div class="hero-pl-h">SESSION PLAYLIST<span>세션에서 함께 들은 음악</span></div>
<div class="hero-pl-row" id="heroPlRow">
{pl_html}</div>
</div>
</div><section class="wait" id="waitlist">
<h2 class="wait-h">Join the<br/>Waitlist</h2>
<p class="wait-p">오픈 소식, 프로그램 미리보기, 커뮤니티 초대를 가장 먼저 받아보세요.</p>
<p><a class="contact-action contact-primary" href="{IG}" rel="noopener noreferrer" target="_blank">@s2useoul에서 소식 받기 ↗</a></p></section><button aria-label="세션 플레이리스트 보기" class="mix-b" id="mixSnd" type="button">♪</button><section aria-label="파트너사" class="partners" id="partners">
<p class="p-eyebrow">PARTNERS</p>
<div class="plogos">
{partners_html}
</div>
<a class="p-cta" href="mailto:contact@sustaintoyou.com?subject=%5BS2%3AU%5D%20%EB%B8%8C%EB%9E%9C%EB%93%9C%20%ED%98%91%EC%97%85%20%EB%AC%B8%EC%9D%98">브랜드 협업 →</a>
</section><footer>
<span>© 2026 S2:U — SUSTAIN TO YOU · Seoul, Korea · <a href="{IG}" rel="noopener noreferrer" target="_blank">@s2useoul</a></span>
<span style="flex-basis:100%;line-height:1.9;">상호: 에스투유 (S2:U) · 대표자: 김윤형 · 이메일: <a href="mailto:contact@sustaintoyou.com">contact@sustaintoyou.com</a> · <a href="../terms.html">이용약관</a> · <a href="../terms.html#refund">환불 규정</a> · 호스팅 서비스 제공자: GitHub Pages</span>
<a class="footer-sources" href="sources/index.html">공개 자료 출처</a></footer>
<div class="pl-dock" id="plDock" inert="">
<div class="pl-dock-bar">
<span class="pl-dock-t"></span>
<button aria-label="플레이리스트 닫기" class="pl-dock-x" type="button">CLOSE ✕</button>
</div>
<div class="pl-dock-frame r6-playlist-destination">
<a rel="noopener noreferrer" target="_blank"></a>
</div>
</div></body></html>"""


# ---------------------------------------------------------------- 세션 상세 (journal/sessions/<slug>/index.html)
def session_press_block(cites, visible=3):
    if not cites:
        return ""

    def li(c):
        embed_html = render_instagram_embed(c["url"], c["title"]) if c.get("embed") else ""
        return (
            f'<li><a href="{e_attr(c["url"])}" target="_blank" rel="noopener">'
            f'<small>{e_text(citation_meta(c))}</small><b>{e_text(c["title"])} ↗</b></a>{embed_html}</li>'
        )

    head = "".join(li(c) for c in cites[:visible])
    tail = cites[visible:]
    more = (
        f'<details class="press-more"><summary>{len(tail)}건 더 보기</summary>'
        f'<ul class="press">{"".join(li(c) for c in tail)}</ul></details>'
    ) if tail else ""
    return f'<div class="block"><p class="eyebrow">관련 기사 · 공개 기록</p><ul class="press">{head}</ul>{more}</div>'


def session_page(title, desc, path, image, graph, body, kind="article", extra="", extra_head=""):
    url = SITE + path
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0c0c0d">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{kind}">
<meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="에스투유 S2:U">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}{image}">
<meta name="twitter:card" content="summary_large_image">{extra}
<link rel="icon" href="/s2u-symbol-white.png?v=2">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bebas+Neue&display=swap">
{ld_session({"@context": "https://schema.org", "@graph": graph})}
<style>{SESSION_CSS}</style>{extra_head}
</head>
<body>
{body}
</body>
</html>
"""


def post(n, p):
    nx = POSTS[(n + 1) % len(POSTS)]
    path, url = post_url(p), SITE + post_url(p)
    qa = "".join('<div class="qa"><h2>%s</h2><div>%s%s</div></div>' % (
        e(s["q"]), "".join("<p>%s</p>" % e(x) for x in s["p"]),
        '<ol class="steps">%s</ol>' % "".join("<li>%s</li>" % e(x) for x in s["list"]) if s.get("list") else "") for s in p["sections"])
    vs = mentions(p["slug"])
    cells = voices(vs)
    for _ in range(-len(vs) % 2 if len(vs) else 0):
        cells += '<div><span class="k">함께한 순간을 남겨주세요</span><p>세션 사진을 올릴 때 @s2useoul을 태그해 주세요.</p></div>'
    vblock = '<div class="block"><p class="eyebrow">COMMUNITY VOICES</p><div class="hair-grid" style="grid-template-columns:repeat(auto-fit,minmax(min(100%%,280px),1fr))">%s</div></div>' % cells if vs else ""
    scent = '<div class="block"><p class="eyebrow">SCENT</p><div class="gallery" style="margin-top:0">%s</div></div>' % "".join("<figure>%s<figcaption>%s</figcaption></figure>" % (img(g), e(g["cap"])) for g in p["scent"]) if p.get("scent") else ""
    if p.get("exhibition"):
        scent += '<div class="block"><p class="eyebrow">EXHIBITION</p><div class="gallery" style="margin-top:0">%s</div></div>' % "".join("<figure>%s<figcaption>%s</figcaption></figure>" % (img(g), e(g["cap"])) for g in p["exhibition"])
    mu = p.get("music")
    music = '<div class="block"><p class="eyebrow">SESSION MUSIC</p><a class="case-next" style="margin-top:0" href="%s" target="_blank" rel="noopener"><span><small>%s</small><b>%s</b></span><i aria-hidden="true">→</i></a></div>' % (e(mu["url"]), e(mu.get("label", "SPOTIFY")), e(mu["title"])) if mu else ""
    cites = case_citations(f"sessions/{p['slug']}")
    press_html = session_press_block(cites, p.get("visible_citations", 3))
    press_line = ("\n  " + press_html) if press_html else ""
    extra_head = ("\n" + PRESS_CSS) if press_html else ""
    meta = [("DATE", p["date"]), ("PLACE", p["place"]), ("WITH", p["with"]), ("PROGRAM", p["program"])]
    body = f"""<div class="glow">{session_top("S2:U JOURNAL")}
<section class="case-hero wrap">
  <div class="meta">{tags(p)}<span class="date">{p["date"]}</span></div>
  <h1><span class="d">{p["display"].replace(" & ", " &amp; ")}</span><span class="ko">{e(p["title"])}</span></h1>
  <p class="lede">{e(p["summary"])}</p>
</section></div>
<main><article>
<div class="wrap case-media">{img(p["cover"], lazy=False)}</div>
<div class="case-body">
  <dl class="case-meta">{"".join("<div><dt>%s</dt><dd>%s</dd></div>" % (a, e(b)) for a, b in meta)}</dl>
  {qa}
  <div class="gallery">{"".join("<figure>%s<figcaption>%s</figcaption></figure>" % (img(g), e(g["cap"])) for g in p["gallery"])}</div>
  {scent}
  {music}
  {vblock}{press_line}
  <div class="block"><p class="eyebrow">FAQ</p>{faq(p["faq"])}</div>
  <a class="case-next" href="{post_url(nx)}"><span><small>NEXT JOURNAL →</small><b>{e(nx["title"])}</b></span><i aria-hidden="true">→</i></a>
</div></article></main>
{SESSION_FOOT}"""
    places = [{"@type": "Place", "name": l["name"], "address": {k: v for k, v in {
        "@type": "PostalAddress", "addressLocality": l.get("district"), "addressRegion": "서울특별시", "addressCountry": "KR"}.items() if v}} for l in p["locations"]]
    photos = [SITE + PHOTO + s for s in dict.fromkeys([p["cover"]["src"]] + [g["src"] for g in p["gallery"] + p.get("scent", []) + p.get("exhibition", [])])]
    blog_posting = {
        "@type": "BlogPosting", "@id": url + "#post", "mainEntityOfPage": url, "url": url,
        "headline": p["title"], "description": p["summary"], "inLanguage": "ko",
        "datePublished": p["published"], "dateModified": p["modified"],
        "author": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID}, "image": photos,
        "isPartOf": {"@id": SITE + "/journal/#blog"}, "about": {"@id": url + "#event"},
    }
    if p.get("ld_citation", True) and cites:
        blog_posting["citation"] = [c["url"] for c in cites]
    graph = [org_session(), blog_posting,
             {"@type": "Event", "@id": url + "#event", "name": H.unescape(re.sub(r"<[^>]+>", "", p["display"])), "description": p["summary"],
              "startDate": p["start"], "endDate": p["start"], "eventStatus": "https://schema.org/EventScheduled",
              "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "location": places[0] if len(places) == 1 else places, "image": photos,
              "organizer": [{"@id": ORG_ID} if o == "S2:U" else {"@type": "Organization", "name": o} for o in p["organizers"]]},
             faq_ld(p["faq"], url), crumbs(("S2:U", "/"), ("JOURNAL", "/journal/"), (p["title"], path))]
    extra = '\n<meta property="article:published_time" content="%s">' % p["published"]
    return session_page(p["title"] + " | S2:U 저널", p["summary"], path, PHOTO + p["cover"]["src"], graph, body, "article", extra, extra_head)


# ---------------------------------------------------------------- 프로젝트 상세 (journal/projects/<slug>/index.html)
def render_case_source(c):
    id_attr = f' id="{e_attr(c["id"])}"' if c.get("id") else ""
    note_html = f'<p class="source-note">{e_text(c["note"])}</p>' if c.get("note") else ""
    embed_html = render_instagram_embed(c["url"], c["title"]) if c.get("embed") else ""
    return (
        f'<article class="case-source"{id_attr}><p class="source-meta">{e_text(citation_meta(c))}</p>'
        f'<h3><a href="{e_attr(c["url"])}" rel="noopener noreferrer" target="_blank">'
        f'{e_text(c["title"])}<span aria-hidden="true" class="source-arrow"> ↗</span></a></h3>'
        f'{note_html}{embed_html}</article>'
    )


def render_project_hero(hero):
    fid = f' id="{e_attr(hero["figure_id"])}"' if hero.get("figure_id") else ""
    fcls = e_attr(hero["figure_class"])
    if hero["kind"] == "video":
        attrs = [f'aria-label="{e_attr(hero["aria_label"])}"']
        if hero.get("video_class"):
            attrs.append(f'class="{e_attr(hero["video_class"])}"')
        attrs.append('controls=""')
        attrs.append(f'data-has-audio="{"true" if hero.get("has_audio") else "false"}"')
        attrs.append(f'height="{hero["height"]}"')
        if hero.get("muted"):
            attrs.append('muted=""')
        attrs.append('playsinline=""')
        attrs.append(f'poster="{e_attr(hero["poster"])}"')
        attrs.append('preload="none"')
        attrs.append(f'src="{e_attr(hero["src"])}"')
        attrs.append(f'width="{hero["width"]}"')
        return f'<figure class="{fcls}"{fid}><video {" ".join(attrs)}></video></figure>'
    attrs = [f'alt="{e_attr(hero["alt"])}"']
    if hero.get("img_class"):
        attrs.append(f'class="{e_attr(hero["img_class"])}"')
    if hero.get("decoding"):
        attrs.append(f'decoding="{e_attr(hero["decoding"])}"')
    attrs.append(f'height="{hero["height"]}"')
    if hero.get("loading"):
        attrs.append(f'loading="{e_attr(hero["loading"])}"')
    attrs.append(f'sizes="{e_attr(hero["sizes"])}"')
    attrs.append(f'src="{e_attr(hero["src"])}"')
    attrs.append(f'srcset="{e_attr(hero["srcset"])}"')
    attrs.append(f'width="{hero["width"]}"')
    return f'<figure class="{fcls}"{fid}><img {" ".join(attrs)}/></figure>'


def project(pr):
    slug = pr["slug"]
    path = project_url(pr)
    url = SITE + path
    title = pr["title"]
    desc = pr["description"]
    css_ver = HUB.get("css_version", "1229")
    cites = case_citations(f"projects/{slug}")

    bp = {
        "@type": "BlogPosting",
        "@id": url + "#post",
        "url": url,
        "headline": title,
        "description": desc,
        "inLanguage": "ko",
        "publisher": {"@id": ORG_ID},
        "author": {"@id": ORG_ID},
        "mainEntityOfPage": url,
        "isPartOf": {"@id": f"{SITE}/journal/#journal"},
    }
    if pr.get("ld_image", True):
        bp["image"] = pr["og_image"]
    bp["citation"] = [c["url"] for c in cites]

    graph = [
        org_r7(),
        bp,
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "S2:U 저널", "item": f"{SITE}/journal/"},
                {"@type": "ListItem", "position": 2, "name": title, "item": url},
            ],
        },
    ]

    robots_tag = '<meta content="noindex,follow" name="robots"/>' if pr.get("noindex") else ""
    anchors_html = "".join(
        f'<span aria-hidden="true" data-archive-anchor="" id="{e_attr(a)}"></span>'
        for a in pr.get("archive_anchors", [])
    )
    facts_html = "".join(
        f'<div><dt>{e_text(f["label"])}</dt><dd>{e_text(f["value"])}</dd></div>'
        for f in pr["facts"]
    )

    extra_sections = []
    if pr.get("gallery"):
        gal = pr["gallery"]
        g_imgs = []
        for gi in gal["images"]:
            gattrs = [f'alt="{e_attr(gi["alt"])}"']
            if gi.get("decoding"):
                gattrs.append(f'decoding="{e_attr(gi["decoding"])}"')
            gattrs.append(f'height="{gi["height"]}"')
            if gi.get("loading"):
                gattrs.append(f'loading="{e_attr(gi["loading"])}"')
            gattrs.append(f'src="{e_attr(gi["src"])}"')
            gattrs.append(f'width="{gi["width"]}"')
            g_imgs.append(f'<img {" ".join(gattrs)}/>')
        extra_sections.append(
            f'<section class="case-section" id="field-record"><h2>{e_text(gal["heading"])}</h2>'
            f'<div class="case-gallery">{"".join(g_imgs)}</div></section>'
        )

    if pr.get("extra_video"):
        ev = pr["extra_video"]
        ev_attrs = [
            f'aria-label="{e_attr(ev["aria_label"])}"',
            'controls=""',
            f'data-has-audio="{"true" if ev.get("has_audio") else "false"}"',
            f'height="{ev["height"]}"',
        ]
        if ev.get("muted"):
            ev_attrs.append('muted=""')
        ev_attrs += [
            'playsinline=""',
            f'poster="{e_attr(ev["poster"])}"',
            'preload="none"',
            f'src="{e_attr(ev["src"])}"',
            f'width="{ev["width"]}"',
        ]
        extra_sections.append(
            f'<section class="case-section case-separate-film" id="{e_attr(ev["id"])}">'
            f'<h2>{e_text(ev["heading"])}</h2><p class="source-note">{e_text(ev["note"])}</p>'
            f'<figure class="{e_attr(ev["figure_class"])}"><video {" ".join(ev_attrs)}></video></figure></section>'
        )

    vis_n = pr.get("visible_citations", 3)
    src_head = "".join(render_case_source(c) for c in cites[:vis_n])
    src_tail = cites[vis_n:]
    src_more = (
        f'<details class="case-sources-more"><summary>공개 기록 {len(src_tail)}건 더 보기</summary>'
        f'{"".join(render_case_source(c) for c in src_tail)}</details>'
    ) if src_tail else ""
    cross_html = (
        f'<a class="case-crosslink" href="{e_attr(pr["crosslink"]["href"])}">{e_text(pr["crosslink"]["label"])}</a>'
    ) if pr.get("crosslink") else ""

    subject = urllib.parse.quote(f"[S2:U 협업 문의] {title}", safe="")
    page_title = f"{title} | S2:U 저널"

    return f"""<!DOCTYPE html>

<html lang="ko"><head>{robots_tag}
<meta charset="utf-8"/>
<meta content="width=device-width,initial-scale=1,viewport-fit=cover" name="viewport"/>
<meta content="#0c0c0d" name="theme-color"/>
<title>{e_text(page_title)}</title>
<meta content="{e_attr(desc)}" name="description"/>
<link href="{url}" rel="canonical"/>
<meta content="article" property="og:type"/>
<meta content="{e_attr(page_title)}" property="og:title"/>
<meta content="{e_attr(desc)}" property="og:description"/>
<meta content="{url}" property="og:url"/>
<meta content="{e_attr(pr["og_image"])}" property="og:image"/>
<meta content="ko_KR" property="og:locale"/>
<meta content="S2:U" property="og:site_name"/>
<meta content="summary_large_image" name="twitter:card"/>
<link href="../../../s2u-symbol-white.png" rel="icon"/>
<link href="../../../assets/local-fonts.css" rel="stylesheet"/>
<link href="../../../assets/r7.css?v={e_attr(css_ver)}" rel="stylesheet"/>
{ld_r7({"@context": "https://schema.org", "@graph": graph})}
<script defer="" src="../../../assets/experience.js"></script></head><body class="r6-detail">
<a class="journal-link-skip" href="#main">본문으로</a>
<header class="detail-top detail-wrap">
<a data-back="" href="../../index.html#journal"><img alt="S2:U" height="34" src="../../../s2u-symbol-white.png" width="22"/> 저널 목록</a>
<a href="{IG}" rel="noopener noreferrer" target="_blank">@s2useoul</a>
</header><main class="detail-wrap" id="main" tabindex="-1"><header class="case-header"><p class="case-date">{e_text(pr["date"])}</p><h1>{e_text(title)}</h1></header>{render_project_hero(pr["hero"])}<section class="case-section" id="collaboration">{anchors_html}<p class="case-summary">{e_text(pr["summary"])}</p><dl class="case-facts">{facts_html}</dl><div class="case-role"><h2>{e_text(pr["role"]["heading"])}</h2><p>{e_text(pr["role"]["text"])}</p></div></section>{"".join(extra_sections)}<section class="case-section" id="sources"><h2>관련 기사·공개 기록</h2>{src_head}{src_more}{cross_html}</section><section class="case-section" id="case-contact"><h2>협업 문의</h2>
<div class="contact-panel">
<div class="contact-actions">
<a class="contact-action contact-primary" href="mailto:contact@sustaintoyou.com?subject={subject}">이메일 문의하기</a>
<button class="contact-action" data-copy-email="" hidden="" type="button">이메일 주소 복사</button>
<a class="contact-action" href="{IG}" rel="noopener noreferrer" target="_blank">Instagram @s2useoul</a>
</div>
<p class="contact-address" data-contact-email="">contact@sustaintoyou.com</p>
<p class="r6-sr-only" data-copy-status="" role="status"></p>
</div><a class="case-list-link" data-back="" href="../../index.html#journal">← 저널 목록으로</a></section></main>
<footer class="detail-footer detail-wrap">
<span>S2:U — SUSTAIN TO YOU</span><a href="../../sources/index.html">공개 자료 출처</a>
</footer></body></html>"""


# ---------------------------------------------------------------- 공개 자료 출처 (journal/sources/index.html)
def sources_page():
    sp = CITATIONS["sources_page"]
    css_ver = HUB.get("css_version", "1229")
    url = f"{SITE}/journal/sources/"
    group_sections = []
    rendered_items = 0
    for grp in sp["groups"]:
        items = [c for c in grp["items"] if c.get("approved", True) or PREVIEW]
        if not items:
            continue
        rendered_items += len(items)
        summary_html = f'<p class="case-summary">{e_text(grp["summary"])}</p>' if grp.get("summary") else ""
        articles = "".join(render_case_source(c) for c in items)
        group_sections.append(
            f'<section class="case-section"><h2>{e_text(grp["heading"])} · {len(items)}건</h2>'
            f'{summary_html}<details class="case-sources-more"><summary>출처 링크 보기</summary>'
            f'{articles}</details></section>'
        )
    prog_articles = "".join(
        f'<article class="case-source" id="{e_attr(rec["id"])}"><p class="source-meta">{e_text(rec["meta"])}</p>'
        f'<h3>{e_text(rec["title"])}</h3>'
        + (f'<p class="source-note">{e_text(rec["note"])}</p>' if rec.get("note") else "")
        + "</article>"
        for rec in sp["program_records"]
    )
    ld_count = sp.get("ld_number_of_items")
    if ld_count is None:
        ld_count = rendered_items + len(sp["program_records"])
    graph = [
        org_r7(),
        {
            "@type": "CollectionPage",
            "@id": url + "#page",
            "url": url,
            "headline": sp["headline"],
            "description": sp["description"],
            "inLanguage": "ko",
            "publisher": {"@id": ORG_ID},
            "mainEntity": {"@type": "ItemList", "numberOfItems": ld_count},
        },
    ]

    case_lis = "".join(
        f'<li><a href="../{e_attr(cl["key"])}/index.html">{e_text(cl["label"])}</a></li>'
        for cl in sp["case_links"]
    )

    return f"""<!DOCTYPE html>

<html lang="ko"><head>
<meta charset="utf-8"/>
<meta content="width=device-width,initial-scale=1,viewport-fit=cover" name="viewport"/>
<meta content="#0c0c0d" name="theme-color"/>
<title>{e_text(sp["title"])}</title>
<meta content="{e_attr(sp["description"])}" name="description"/>
<link href="{url}" rel="canonical"/>
<meta content="website" property="og:type"/>
<meta content="{e_attr(sp["title"])}" property="og:title"/>
<meta content="{e_attr(sp["description"])}" property="og:description"/>
<meta content="{url}" property="og:url"/>
<meta content="{e_attr(sp["og_image"])}" property="og:image"/>
<meta content="ko_KR" property="og:locale"/>
<meta content="S2:U" property="og:site_name"/>
<meta content="summary_large_image" name="twitter:card"/>
<link href="../../s2u-symbol-white.png" rel="icon"/>
<link href="../../assets/local-fonts.css" rel="stylesheet"/>
<link href="../../assets/r7.css?v={e_attr(css_ver)}" rel="stylesheet"/>
{ld_r7({"@context": "https://schema.org", "@graph": graph})}
<script defer="" src="../../assets/experience.js"></script></head><body class="r6-detail">
<a class="journal-link-skip" href="#main">본문으로</a>
<header class="detail-top detail-wrap">
<a data-back="" href="../index.html#journal"><img alt="S2:U" height="34" src="../../s2u-symbol-white.png" width="22"/> 저널 목록</a>
<a href="{IG}" rel="noopener noreferrer" target="_blank">@s2useoul</a>
</header><main class="detail-wrap" id="main"><header class="case-header"><h1>{e_text(sp["headline"])}</h1></header><section class="case-section"><p class="case-summary">{e_text(sp["description"])}</p><h2>사례별 기록</h2><ul class="source-cases">{case_lis}</ul></section>{"".join(group_sections)}<section class="case-section"><h2>프로그램과 사진 목록</h2>{prog_articles}</section><div class="case-section"><a class="case-list-link" data-back="" href="../index.html#journal">← 저널 목록으로</a></div></main>
<footer class="detail-footer detail-wrap">
<span>S2:U — SUSTAIN TO YOU</span><a href="index.html">공개 자료 출처</a>
</footer></body></html>"""


# ---------------------------------------------------------------- llms.txt / sitemap.xml
def llms(rows):
    vis = visible_hub_cases()
    L = ["# S2:U (에스투유, Sustain to You)", "", "> " + BRAND, "",
         "S2:U는 움직임과 문화를 결합한 서울의 퍼포먼스 컬처 브랜드입니다. 브랜드 세션과 커뮤니티 세션을 기획하고 운영합니다.", "",
         "- 홈페이지: %s/" % SITE, "- 공식 인스타그램: @s2useoul (%s)" % IG, "- 문의: contact@sustaintoyou.com", "", "## 저널", "",
         "- [S2:U 저널](%s/journal/): 세션 기록과 프로그램, 코치, 브랜드 협업 방식" % SITE]
    L += ["- [%s](%s%s): %s" % (p["title"], SITE, post_url(p), p["summary"]) for p in POSTS]
    L += ["", "## 프로그램", ""] + ["- %s %s: %s" % (p["code"], p["name"], p["desc"]) for p in DATA["programs"]]
    L += ["", "## 브랜드 협업", ""] + ["- %s(%s): %s" % (b["ko"], b["en"], b["desc"]) for b in DATA["brands"]]
    L += ["", "## 코치", ""] + ["- %s, %s: %s" % (c["name"], c["title"], c["desc"]) for c in DATA["coaches"]]
    L += ["", "## 세션 기록", ""] + ["- %s%s: %s" % (r["date"] + " " if r["date"] else "", r["t"], r["d"]) for r in rows]
    L += ["", "## 자주 묻는 질문", ""]
    for i in DATA["hub_faq"]:
        L += ["### " + i["q"], "", i["a"], ""]
    L += ["## 저널 사례 %d" % len(vis), ""]
    for _, kind, obj in vis:
        card = obj["card"]
        d = card.get("llms_date", card["date"])
        L.append("- [%s](%s/journal/%s/%s/) · %s" % (card["title"], SITE, kind, obj["slug"], d))
    return "\n".join(L).rstrip() + "\n"


def sitemap():
    """기존 sitemap.xml 의 비저널 주소는 유지하고, /journal/·세션·공개 프로젝트·/journal/sources/ 만 갱신한다.
    noindex / hidden 프로젝트는 절대 sitemap.xml 에 포함하지 않는다."""
    old = open(os.path.join(SITE_ROOT, "sitemap.xml"), encoding="utf-8").read()
    keep = [(l, m) for l, m in re.findall(r"<url><loc>(.*?)</loc><lastmod>(.*?)</lastmod></url>", old) if "/journal/" not in l]
    if not keep:
        sys.exit("sitemap.xml 형식을 읽지 못했습니다. 덮어쓰지 않고 멈춥니다.")
    lookup = case_lookup()
    urls = list(keep)
    urls.append((f"{SITE}/journal/", HUB.get("lastmod", "2026-12-29")))
    seen_keys = set()
    for k in HUB.get("sitemap_order", []):
        if k not in lookup:
            continue
        kind, obj = lookup[k]
        if kind == "projects" and (obj.get("noindex") or obj.get("hidden")):
            continue
        seen_keys.add(k)
        lm = obj.get("sitemap_lastmod", obj.get("lastmod", obj.get("modified", "2026-12-29")))
        urls.append((f"{SITE}/journal/{kind}/{obj['slug']}/", lm))
    # sitemap_order 에 아직 없는 신규 공개 세션/프로젝트도 자동 포함
    for p in POSTS:
        k = f"sessions/{p['slug']}"
        if k not in seen_keys:
            urls.append((f"{SITE}{post_url(p)}", p.get("sitemap_lastmod", p["modified"])))
    for pr in PROJECTS:
        k = f"projects/{pr['slug']}"
        if k not in seen_keys and not pr.get("noindex") and not pr.get("hidden"):
            urls.append((f"{SITE}{project_url(pr)}", pr.get("lastmod", "2026-12-29")))
    urls.append((f"{SITE}/journal/sources/", HUB.get("sources_lastmod", "2026-12-29")))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n'
            % "".join("  <url><loc>%s</loc><lastmod>%s</lastmod></url>\n" % u for u in urls))


# ---------------------------------------------------------------- 대외 표기·무결성 검사
JARGON = r"AI 직답|Answer Capsule|JSON-?LD|정적 HTML|Tier\s*[AB]\b|llms\.txt|\b(?:GEO|AEO|SEO)\b|크롤러"
COACH_RULES = {
    "정다움": ("S2:U 대표 코치",),
    "임창현": ("S2:U 퍼포먼스 디렉터", "나이키 트레이닝 코치"),
}


def lint(files):
    bad = []
    hidden_project_slugs = {pr["slug"] for pr in PROJECTS if pr.get("noindex") or pr.get("hidden")}
    valid_case_keys = {f"sessions/{p['slug']}" for p in POSTS} | {f"projects/{pr['slug']}" for pr in PROJECTS}

    for name, s in files.items():
        hit = lambda msg, n=name: bad.append(f"{n}: {msg}")
        # 1 FYF 분리 표기 (자체 게시물에 findurflow__ 섞임 금지)
        if re.search(r"자체 게시물 · findurflow__", s):
            hit("FYF(@findurflow__)가 S2:U 자체 게시물로 섞임")
        if name.endswith((".html", "llms.txt")) and "s2useoul" not in s:
            hit("@s2useoul 링크 없음")
        # 2 코치 직함
        flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))
        if re.search(r"JD\s*SPEEDLAB\s*대표", flat):
            hit("허용되지 않은 직함 'JD SPEEDLAB 대표'")
        for who, allowed_titles in COACH_RULES.items():
            for m in re.finditer(who, flat):
                win = flat[max(0, m.start() - 40):m.end() + 40]
                if not any(t in win for t in allowed_titles):
                    hit(f"{who} 직함이 허용 목록({allowed_titles})과 불일치")
        # 3 브랜드 문장 (llms.txt)
        if name == "llms.txt" and BRAND not in s[:400]:
            hit("첫 문단에 브랜드 문장 없음")
        # 4 sitemap / hub / llms 에 noindex·hidden 프로젝트 누출 금지
        if name == "sitemap.xml":
            for hs in hidden_project_slugs:
                if f"/journal/projects/{hs}/" in s:
                    hit(f"noindex/hidden 프로젝트가 sitemap.xml에 포함됨: {hs}")
        if name == "journal/index.html":
            for hs in hidden_project_slugs:
                if f'data-case="{hs}"' in s:
                    hit(f"noindex/hidden 프로젝트가 저널 목록에 노출됨: {hs}")
        if name == "llms.txt" and "## 저널 사례" in s:
            tail = s.split("## 저널 사례", 1)[1]
            for hs in hidden_project_slugs:
                if f"/journal/projects/{hs}/" in tail:
                    hit(f"noindex/hidden 프로젝트가 llms.txt 저널 사례에 노출됨: {hs}")
        if not name.endswith(".html"):
            continue
        # 5 화면에 보이는 내부 용어
        vis = re.sub(r"<(script|style|head)\b.*?</\1>", " ", s, flags=re.S)
        for m in re.finditer(JARGON, re.sub(r"<[^>]+>", " ", vis)):
            hit(f"화면에 내부 용어 '{m.group(0)}'")
        # 6 inline <style> border-radius 검사
        for blk in re.findall(r"<style[^>]*>(.*?)</style>", s, re.S):
            for r in re.findall(r"border-radius:([^;}]+)", blk):
                if r.strip() not in ("2px", "999px"):
                    hit("허용되지 않은 border-radius " + r)
        # 7 Instagram iframe/src 임베드 정규화 검사
        for m in re.finditer(r'(?:data-)?src\s*=\s*["\']([^"\']*instagram\.com[^"\']*)["\']', s, re.I):
            u = m.group(1)
            if not IG_EMBED_CANON_RE.match(u):
                hit(f"비정규화 Instagram embed src: {u}")
        # 8 JSON-LD 구문 및 프로젝트 citation 100% 일치 검사
        cited_urls = []
        for j in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
            doc = json.loads(j)
            for g in doc.get("@graph", [doc]):
                for c in g.get("citation", []) if isinstance(g.get("citation"), list) else ([g["citation"]] if g.get("citation") else []):
                    cited_urls.append(c if isinstance(c, str) else c.get("url", ""))
        if name.startswith("journal/projects/"):
            shown_urls = [H.unescape(m.group(1)) for m in re.finditer(r'<article class="case-source"[\s\S]*?<a href="([^"]+)"', s)]
            if not shown_urls:
                hit("프로젝트 출처 링크 없음")
            elif shown_urls != cited_urls:
                hit("프로젝트 출처 목록과 JSON-LD citation 불일치")
        # 9 news.google.com 중계 URL 차단
        if "news.google.com/" in s:
            hit("news.google.com 중계 URL 포함")

    # 10 journal-mentions.json 검사 (기존 스키마 호환 + 외부 인스타 허용)
    ids = [m["post_id"] for m in MENTIONS]
    for i in {x for x in ids if ids.count(x) > 1}:
        bad.append("journal-mentions.json: 중복 post_id " + i)
    slugs = {p["slug"] for p in POSTS} | {pr["slug"] for pr in PROJECTS} | {""}
    for m in MENTIONS:
        if not (m.get("handle", "").startswith("@") and m.get("url", "").startswith(("https://", "http://")) and m.get("summary_ko")):
            bad.append(f"journal-mentions.json: {m.get('post_id')} 필수 값 오류")
        if m.get("session_slug", "") not in slugs or ({"image", "media", "video"} & set(m)):
            bad.append(f"journal-mentions.json: {m.get('post_id')} 세션·미디어 규칙 위반")
        if m.get("embed") and not normalize_instagram_embed_url(m.get("url", "")):
            bad.append(f"journal-mentions.json: {m.get('post_id')} 임베드 불가 URL")

    # 11 journal-citations.json 스키마 검사 (비인스타 + 외부 미태그 인스타 모두 지원)
    def lint_citation_item(prefix, c):
        url = c.get("url", "")
        if not url.startswith(("https://", "http://")):
            bad.append(f"{prefix}: 유효하지 않은 URL {url!r}")
        if "news.google.com/" in url:
            bad.append(f"{prefix}: news.google.com 중계 URL 금지")
        if not c.get("title") or not c.get("relation"):
            bad.append(f"{prefix}: title 또는 relation 누락")
        st = c.get("source_type")
        if st not in VALID_SOURCE_TYPES:
            bad.append(f"{prefix}: 허용되지 않은 source_type {st!r}")
        if c.get("relation") == "자체 게시물" and "findurflow" in url.lower():
            bad.append(f"{prefix}: FYF 계정을 자체 게시물로 분류 금지")
        if {"image", "media", "video"} & set(c):
            bad.append(f"{prefix}: 로컬 미디어 저장 필드 금지")
        if c.get("embed") and not normalize_instagram_embed_url(url):
            bad.append(f"{prefix}: embed:true 인데 Instagram 임베드 정규화 불가 URL")

    if CITATIONS.get("_schema") != "s2u-journal-citations/v1":
        bad.append("journal-citations.json: _schema 버전 불일치")
    for ck, items in CITATIONS.get("cases", {}).items():
        if ck not in valid_case_keys:
            bad.append(f"journal-citations.json: 알 수 없는 사례 키 {ck}")
        for idx, c in enumerate(items):
            lint_citation_item(f"journal-citations.json[cases.{ck}][{idx}]", c)
    for gidx, grp in enumerate(CITATIONS.get("sources_page", {}).get("groups", [])):
        gname = grp.get("heading", str(gidx))
        for idx, c in enumerate(grp.get("items", [])):
            lint_citation_item(f"journal-citations.json[sources_page.{gname}][{idx}]", c)
    # 12 cases_order 에 포함된 공개 사례의 card 누락 검사
    lookup = case_lookup()
    for ck in HUB.get("cases_order", []):
        if ck not in lookup:
            bad.append(f"journal-posts.json: r7_hub.cases_order 알 수 없는 키 {ck}")
            continue
        kind, obj = lookup[ck]
        if kind == "projects" and (obj.get("hidden") or obj.get("noindex")):
            continue
        if not obj.get("card"):
            bad.append(f"journal-posts.json: 공개 사례 {ck} 에 card 필드 누락")
    return bad


# ---------------------------------------------------------------- 출력
def relative(name, s):
    """미리보기를 파일로 바로 열 수 있게 사이트 내부 주소를 상대 경로로 바꾼다."""
    up = "../" * name.count("/")

    def fix(m):
        raw_path = m.group(2)
        if raw_path == "/":
            return '%s="%s/"' % (m.group(1), SITE)
        frag = ""
        if "#" in raw_path:
            raw_path, f = raw_path.split("#", 1)
            frag = "#" + f
        return '%s="%s%s%s"' % (m.group(1), up, raw_path[1:] + ("index.html" if raw_path.endswith("/") else ""), frag)
    return re.sub(r'\b(href|src)="(/[^"/][^"]*|/)"', fix, s)


def target_file_names():
    names = ["journal/index.html", "journal/sources/index.html", "llms.txt", "sitemap.xml"]
    names += [post_url(p)[1:] + "index.html" for p in POSTS]
    names += [project_url(pr)[1:] + "index.html" for pr in PROJECTS]
    return names


def build_all():
    rows = archive()
    files = {"journal/index.html": hub()}
    files.update({post_url(p)[1:] + "index.html": post(n, p) for n, p in enumerate(POSTS)})
    files.update({project_url(pr)[1:] + "index.html": project(pr) for pr in PROJECTS})
    files["journal/sources/index.html"] = sources_page()
    files["llms.txt"] = llms(rows)
    files["sitemap.xml"] = sitemap()
    return files


def main():
    if "--lint" in sys.argv:
        files = {n: open(os.path.join(OUT, n), encoding="utf-8").read() for n in target_file_names()}
    else:
        files = build_all()
    bad = lint(files)
    for b in bad:
        print("FAIL", b)
    print("대외 표기 검사: %d개 파일, 위반 %d건" % (len(files), len(bad)))
    if bad:
        return 1
    if "--lint" in sys.argv:
        return 0
    if CHECK:
        drifted = []
        for name, s in files.items():
            dst = os.path.join(OUT, name)
            cur = open(dst, encoding="utf-8").read() if os.path.exists(dst) else None
            if cur != s:
                drifted.append(name)
        if drifted:
            print("CHECK FAIL: 디스크 파일과 불일치 %d건:" % len(drifted), ", ".join(drifted))
            return 1
        print("CHECK OK: %d개 파일 모두 0-diff 일치" % len(files))
        return 0
    for name, s in files.items():
        if PREVIEW and name.endswith(".html"):
            s = relative(name, s)
        dst = os.path.join(OUT, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "w", encoding="utf-8").write(s)
        print("write", name)
    if PREVIEW and SITE_ROOT != OUT:
        need = {"s2u-symbol-white.png"}
        for name, s in files.items():
            if not name.endswith(".html"):
                continue
            base_dir = os.path.dirname(name)
            refs = set(re.findall(r'\b(?:href|src|data-src|poster)="([^"]+)"', s))
            for ss in re.findall(r'\bsrcset="([^"]+)"', s):
                for part in ss.split(","):
                    if part.strip():
                        refs.add(part.strip().split()[0])
            for ref in refs:
                if ref.startswith(("http://", "https://", "//", "mailto:", "data:", "#")):
                    continue
                clean = urllib.parse.unquote(ref.split("?", 1)[0].split("#", 1)[0])
                if not clean or clean.endswith(".html"):
                    continue
                rel_p = clean.lstrip("/") if clean.startswith("/") else os.path.normpath(os.path.join(base_dir, clean))
                src_p = os.path.join(SITE_ROOT, rel_p)
                if os.path.isfile(src_p):
                    need.add(rel_p)
        for f in sorted(need):
            src_p = os.path.join(SITE_ROOT, f)
            dst_p = os.path.join(OUT, f)
            if os.path.isfile(src_p):
                os.makedirs(os.path.dirname(dst_p) or OUT, exist_ok=True)
                shutil.copy2(src_p, dst_p)
    waiting = (
        sum(not m.get("approved", True) for m in MENTIONS)
        + sum(not c.get("approved", True) for items in CITATIONS.get("cases", {}).values() for c in items)
        + sum(not c.get("approved", True) for grp in CITATIONS.get("sources_page", {}).get("groups", []) for c in grp.get("items", []))
    )
    if waiting:
        print("승인 대기 중인 외부 링크 %d건%s" % (waiting, " (미리보기에만 표시)" if PREVIEW else " (싣지 않음)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
