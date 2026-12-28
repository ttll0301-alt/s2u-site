#!/usr/bin/env python3
"""S2:U 웹블로그(/journal/) 정적 페이지 생성기.

입력  scripts/journal-posts.json      글·프로그램·코치·FAQ 원본
      scripts/journal-mentions.json   인스타그램 원문 링크(사진은 저장하지 않음)
      profile/index.html 등           홈 저널 목록(scripts/sync-journal.py 를 그대로 재사용)
출력  journal/index.html, journal/sessions/<slug>/index.html, llms.txt, sitemap.xml
index.html 과 profile/ 은 읽기만 한다.

  python3 scripts/build-blog.py             실제 반영용. approved:true 인 언급만 싣는다
  python3 scripts/build-blog.py --preview   _preview/ 용. 상대 경로 + 사진 복사 + 승인 전 언급까지 표시
  python3 scripts/build-blog.py --lint      생성된 파일만 다시 검사
대외 표기 규칙을 하나라도 어기면 아무 파일도 쓰지 않고 종료 코드 1로 끝난다.
"""
import html as H
import importlib.util
import json
import os
import re
import shutil
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
PREVIEW = "--preview" in sys.argv
# 미리보기는 _preview/ 안에서 돌고, 원본 사이트는 그 바로 위 폴더다.
SITE_ROOT = os.path.dirname(OUT) if os.path.basename(OUT) == "_preview" else OUT

DATA = json.load(open(os.path.join(HERE, "journal-posts.json"), encoding="utf-8"))
MENTIONS = json.load(open(os.path.join(HERE, "journal-mentions.json"), encoding="utf-8"))
SITE = DATA["site"]
BRAND = DATA["brand_sentence"]
POSTS = DATA["posts"]
IG = "https://www.instagram.com/s2useoul/"
PHOTO = "/profile/media/s/"
MASK = "글로벌 스포츠 브랜드"
ORG_ID = SITE + "/#organization"

e = lambda s: H.escape(str(s), quote=True)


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
        if m["post_id"] in seen or not (m["approved"] or PREVIEW):
            continue
        if slug is None or m["session_slug"] == slug:
            seen.add(m["post_id"])
            out.append(m)
    return out


def creators():
    src = open(os.path.join(SITE_ROOT, "profile", "index.html"), encoding="utf-8").read()
    box = re.search(r'class="handles".*?</div>', src, re.S)
    return re.findall(r"instagram\.com/([\w.]+)/", box.group(0)) if box else []


# ---------------------------------------------------------------- 스타일 (소개서·홈의 값 그대로)
CSS = """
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
@media (max-width:560px){.hair-grid,.hair-grid.four{grid-template-columns:minmax(0,1fr)}.top span{display:none}.gallery{grid-template-columns:repeat(2,minmax(0,1fr))}.gallery figure:first-child{grid-column:span 2}.gallery figure:first-child img{aspect-ratio:4/3;object-position:50% 45%}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""


# ---------------------------------------------------------------- 조각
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


def faq(items):
    return '<dl class="faq">%s</dl>' % "".join(
        "<div><dt>%s</dt><dd>%s</dd></div>" % (e(i["q"]), e(i["a"])) for i in items)


def voices(items):
    role = {"official": "S2:U", "partner": "파트너", "creator": "크리에이터", "participant": "참가자"}
    return "".join(
        '<a class="voice" href="%s" target="_blank" rel="noopener"><span class="handle">%s</span><span class="t">%s</span><p>%s</p><span class="go">INSTAGRAM →</span></a>'
        % (e(m["url"]), e(m["handle"]), role[m["role"]], e(m["summary_ko"])) for m in items)


def ld(obj):
    return '<script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def org():
    return {"@type": "Organization", "@id": ORG_ID, "name": "에스투유", "alternateName": ["S2:U", "S2U", "Sustain to You"],
            "url": SITE + "/", "logo": SITE + "/s2u-symbol-white.png", "email": "contact@sustaintoyou.com",
            "description": BRAND, "sameAs": [IG]}


def faq_ld(items, url):
    return {"@type": "FAQPage", "@id": url + "#faq", "mainEntity": [
        {"@type": "Question", "name": i["q"], "acceptedAnswer": {"@type": "Answer", "text": i["a"]}} for i in items]}


def crumbs(*pairs):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n + 1, "name": a, "item": SITE + b} for n, (a, b) in enumerate(pairs)]}


def page(title, desc, path, image, graph, body, kind="website", extra=""):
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
{ld({"@context": "https://schema.org", "@graph": graph})}
<style>{CSS}</style>
</head>
<body>
{body}
</body>
</html>
"""


def top(label):
    return ('<header class="wrap top"><a class="sym" href="/" aria-label="S2:U 홈으로"><img src="/s2u-symbol-white.png?v=2" alt="S2:U 심볼">'
            '<span>%s</span></a><nav aria-label="주요 메뉴"><a href="/journal/">JOURNAL</a><a href="%s" target="_blank" rel="noopener">INSTAGRAM</a></nav></header>' % (label, IG))


FOOT = '<footer class="wrap"><span>S2:U — SUSTAIN TO YOU</span><span>SEOUL, KR</span></footer>'


# ---------------------------------------------------------------- 허브
def hub(rows):
    feats = "".join(f"""
    <article class="feature">
      <div class="media">{img(p["cover"])}{"".join(img(i) for i in p["hub_images"])}</div>
      <div>
        <div class="meta">{tags(p)}<span class="date">{p["date"]}</span></div>
        <h3><a href="{post_url(p)}">{e(p["title"])}</a></h3>
        <p class="with">{e(p["with"])}</p>
        <p class="desc">{e(p["hub_desc"])}</p>
        <ul class="dash">{"".join("<li>%s</li>" % e(x) for x in p["points"])}</ul>
        <a class="more" href="{post_url(p)}" aria-label="{e(p["title"])} 읽기">READ →</a>
      </div>
    </article>""" for p in POSTS)

    def row(n, r):
        inner = ('<span class="work-i">%02d</span><span><span class="work-t">%s</span><span class="work-c">%s</span></span><span class="work-d">%s</span><span class="work-go">%s</span>'
                 % (n, e(r["t"]), e(" · ".join(x for x in (r["date"], r["cat"], r["place"]) if x)), e(r["d"]), "READ →" if r["slug"] else ""))
        return ('<li><a class="work" href="/journal/sessions/%s/">%s</a></li>' % (r["slug"], inner)) if r["slug"] else '<li class="work">%s</li>' % inner

    vs = mentions()
    cr = creators()
    body = f"""<div class="glow">{top("S2:U JOURNAL")}
<section class="hero wrap">
  <p class="eyebrow">SESSION RECORDS · SEOUL</p>
  <h1>S2:U <em>JOURNAL</em></h1>
  <div class="hero-row">
    <div class="flow" aria-label="Movement, Recovery, Community, You"><span class="m">MOVEMENT</span><i>→</i><span class="r">RECOVERY</span><i>→</i><span>COMMUNITY</span><i>→</i><span>YOU</span></div>
    <p class="lede"><b>{BRAND}</b> 이곳에는 S2:U가 브랜드, 커뮤니티와 함께 만든 세션을 기록합니다.</p>
  </div>
</section></div>
<main class="wrap">
  <section id="sessions">
    <div class="head"><div><p class="eyebrow">01 · SESSIONS</p><h2>LATEST STORIES</h2></div><p>산에서, 레이스를 앞둔 거리에서, 해가 진 박물관 마당에서. 움직임이 회복으로 넘어가는 순간을 적었습니다.</p></div>{feats}
  </section>
  <section id="archive">
    <div class="head"><div><p class="eyebrow">02 · ARCHIVE</p><h2>ALL SESSIONS</h2></div><p>지금까지 함께 움직인 브랜드와 공간의 기록입니다.</p></div>
    <ol class="works">{"".join(row(n + 1, r) for n, r in enumerate(rows))}</ol>
  </section>
  <section id="voices">
    <div class="net"><div><p class="eyebrow">03 · COMMUNITY VOICES</p><div class="big">{len(cr)}+</div><h2>CREATORS WE MOVE WITH</h2><p>러닝, 필라테스, 웰니스 크리에이터가 S2:U 세션에 함께합니다.</p></div>
    <div class="handles" aria-label="크리에이터 계정">{"".join('<a href="https://www.instagram.com/%s/" target="_blank" rel="noopener">@%s</a>' % (c, c) for c in cr)}</div></div>
    {'<div class="hair-grid four">' + voices(vs) + "</div>" if vs else ""}
  </section>
  <section id="programs">
    <div class="head"><div><p class="eyebrow">04 · PROGRAMS</p><h2>ONE SYSTEM, FOUR PROGRAMS</h2></div><p>기반, 근력, 체력, 회복. 네 개의 프로그램이 하나로 이어집니다.</p></div>
    <div class="pillars">{"".join('<div class="pillar"><span>%s</span><h3>%s</h3><p>%s</p></div>' % (p["code"], e(p["name"]), e(p["desc"])) for p in DATA["programs"])}</div>
    <h3 class="sub">FOR BRANDS</h3>
    <div class="hair-grid">{"".join('<div><span class="k">%s</span><span class="t">%s</span><p>%s</p></div>' % (e(b["en"]), e(b["ko"]), e(b["desc"])) for b in DATA["brands"])}</div>
    <h3 class="sub">COACH POOL</h3>
    <div class="hair-grid four">{"".join('<div><h4>%s</h4><span class="t">%s</span><p>%s</p></div>' % (e(c["name"]), e(c["title"]), e(c["desc"])) for c in DATA["coaches"])}<div><span class="k">MORE COACHES ON CALL</span></div></div>
  </section>
  <section id="faq">
    <div class="head"><div><p class="eyebrow">05 · FAQ</p><h2>GOOD TO KNOW</h2></div></div>
    {faq(DATA["hub_faq"])}
  </section>
  <section id="contact"><div class="contact"><h2>SUSTAIN<br>WITH <em>US</em></h2><dl><dt>EMAIL</dt><dd><a href="mailto:contact@sustaintoyou.com">contact@sustaintoyou.com</a></dd><dt>IG</dt><dd><a href="{IG}" target="_blank" rel="noopener">@s2useoul</a></dd></dl></div></section>
</main>
{FOOT}"""
    url = SITE + "/journal/"
    graph = [org(), {"@type": "Blog", "@id": url + "#blog", "url": url, "name": "S2:U JOURNAL", "inLanguage": "ko", "description": BRAND,
                     "publisher": {"@id": ORG_ID},
                     "blogPost": [{"@type": "BlogPosting", "@id": SITE + post_url(p) + "#post", "headline": p["title"], "url": SITE + post_url(p),
                                   "datePublished": p["published"], "author": {"@id": ORG_ID}, "image": SITE + PHOTO + p["cover"]["src"]} for p in POSTS]},
             faq_ld(DATA["hub_faq"], url), crumbs(("S2:U", "/"), ("JOURNAL", "/journal/"))]
    return page("S2:U 저널 | 에스투유 세션 기록과 프로그램", BRAND + " 브랜드·커뮤니티와 함께한 러닝, 하이킹, 회복 세션의 기록.",
                "/journal/", PHOTO + POSTS[0]["cover"]["src"], graph, body)


# ---------------------------------------------------------------- 글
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
    meta = [("DATE", p["date"]), ("PLACE", p["place"]), ("WITH", p["with"]), ("PROGRAM", p["program"])]
    body = f"""<div class="glow">{top("S2:U JOURNAL")}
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
  {vblock}
  <div class="block"><p class="eyebrow">FAQ</p>{faq(p["faq"])}</div>
  <a class="case-next" href="{post_url(nx)}"><span><small>NEXT JOURNAL →</small><b>{e(nx["title"])}</b></span><i aria-hidden="true">→</i></a>
</div></article></main>
{FOOT}"""
    places = [{"@type": "Place", "name": l["name"], "address": {k: v for k, v in {
        "@type": "PostalAddress", "addressLocality": l.get("district"), "addressRegion": "서울특별시", "addressCountry": "KR"}.items() if v}} for l in p["locations"]]
    photos = [SITE + PHOTO + s for s in dict.fromkeys([p["cover"]["src"]] + [g["src"] for g in p["gallery"] + p.get("scent", []) + p.get("exhibition", [])])]
    graph = [org(),
             {"@type": "BlogPosting", "@id": url + "#post", "mainEntityOfPage": url, "url": url, "headline": p["title"], "description": p["summary"],
              "inLanguage": "ko", "datePublished": p["published"], "dateModified": p["modified"], "author": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID},
              "image": photos, "isPartOf": {"@id": SITE + "/journal/#blog"}, "about": {"@id": url + "#event"}},
             {"@type": "Event", "@id": url + "#event", "name": H.unescape(re.sub(r"<[^>]+>", "", p["display"])), "description": p["summary"],
              "startDate": p["start"], "endDate": p["start"], "eventStatus": "https://schema.org/EventScheduled",
              "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "location": places[0] if len(places) == 1 else places, "image": photos,
              "organizer": [{"@id": ORG_ID} if o == "S2:U" else {"@type": "Organization", "name": o} for o in p["organizers"]]},
             faq_ld(p["faq"], url), crumbs(("S2:U", "/"), ("JOURNAL", "/journal/"), (p["title"], path))]
    extra = '\n<meta property="article:published_time" content="%s">' % p["published"]
    return page(p["title"] + " | S2:U 저널", p["summary"], path, PHOTO + p["cover"]["src"], graph, body, "article", extra)


# ---------------------------------------------------------------- llms.txt / sitemap.xml
def llms(rows):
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
    return "\n".join(L).rstrip() + "\n"


def sitemap():
    """기존 sitemap.xml 의 주소는 그대로 두고 /journal/ 주소만 새로 넣는다."""
    old = open(os.path.join(SITE_ROOT, "sitemap.xml"), encoding="utf-8").read()
    keep = [(l, m) for l, m in re.findall(r"<url><loc>(.*?)</loc><lastmod>(.*?)</lastmod></url>", old) if "/journal/" not in l]
    if not keep:
        sys.exit("sitemap.xml 형식을 읽지 못했습니다. 덮어쓰지 않고 멈춥니다.")
    last = max(p["modified"] for p in POSTS)
    urls = keep + [(SITE + "/journal/", last)] + [(SITE + post_url(p), p["modified"]) for p in POSTS]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n'
            % "".join("  <url><loc>%s</loc><lastmod>%s</lastmod></url>\n" % u for u in urls))


# ---------------------------------------------------------------- 대외 표기 검사
JARGON = r"AI 직답|Answer Capsule|JSON-?LD|정적 HTML|Tier\s*[AB]\b|llms\.txt|\b(?:GEO|AEO|SEO)\b|크롤러"
TITLES = {"임창현": "S2:U 퍼포먼스 디렉터", "정다움": "S2:U 대표 코치"}


def lint(files):
    bad = []
    for name, s in files.items():
        hit = lambda msg: bad.append("%s: %s" % (name, msg))
        # 2 공식 계정
        if re.search(r"findurflow", s, re.I):
            hit("공식 계정이 아닌 SNS 링크")
        if name.endswith((".html", "llms.txt")) and "s2useoul" not in s:
            hit("@s2useoul 링크 없음")
        # 3 코치 직함: 이름이 나올 때마다 바로 뒤 40자 안에 정해진 직함
        flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))
        for who, title in TITLES.items():
            for m in re.finditer(who, flat):
                if title not in flat[m.end():m.end() + 40]:
                    hit("%s 직함이 '%s'가 아님" % (who, title))
        # 4 브랜드 문장
        if name in ("journal/index.html", "llms.txt"):
            first = re.search(r'<p class="lede">(.*?)</p>', s, re.S).group(1) if name.endswith(".html") else s[:400]
            if BRAND not in first:
                hit("첫 문단에 브랜드 문장 없음")
        if not name.endswith(".html"):
            continue
        # 5 화면에 보이는 내부 용어
        vis = re.sub(r"<(script|style|head)\b.*?</\1>", " ", s, flags=re.S)
        for m in re.finditer(JARGON, re.sub(r"<[^>]+>", " ", vis)):
            hit("화면에 내부 용어 '%s'" % m.group(0))
        # 6 alt, 둥근 카드
        for t in re.findall(r"<img\b[^>]*>", s):
            if not re.search(r'alt="[^"]{4,}"', t):
                hit("alt 없음: " + t[:80])
        for r in re.findall(r"border-radius:([^;}]+)", s):
            if r.strip() not in ("2px", "999px"):
                hit("허용되지 않은 border-radius " + r)
        # 구조화 데이터 문법
        for j in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
            json.loads(j)
    # 7 외부 게시물: 크레딧·요약·원문 링크 필수, 이미지 저장 금지, 중복 금지
    ids = [m["post_id"] for m in MENTIONS]
    for i in {x for x in ids if ids.count(x) > 1}:
        bad.append("journal-mentions.json: 중복 post_id " + i)
    slugs = {p["slug"] for p in POSTS} | {""}
    for m in MENTIONS:
        if not (m["handle"].startswith("@") and m["url"].startswith("https://www.instagram.com/") and m["post_id"] in m["url"] and m["summary_ko"]):
            bad.append("journal-mentions.json: %s 필수 값 오류" % m["post_id"])
        if m["tier"] != ("A" if m["role"] == "official" else "B") or m["session_slug"] not in slugs or {"image", "media", "video"} & set(m):
            bad.append("journal-mentions.json: %s 등급·세션·미디어 규칙 위반" % m["post_id"])
    return bad


# ---------------------------------------------------------------- 출력
def relative(name, s):
    """미리보기를 파일로 바로 열 수 있게 사이트 내부 주소를 상대 경로로 바꾼다."""
    up = "../" * name.count("/")

    def fix(m):
        path = m.group(2)
        if path == "/":
            return '%s="%s/"' % (m.group(1), SITE)
        return '%s="%s%s"' % (m.group(1), up, path[1:] + ("index.html" if path.endswith("/") else ""))
    return re.sub(r'\b(href|src)="(/[^"/][^"]*|/)"', fix, s)


def main():
    if "--lint" in sys.argv:
        names = ["journal/index.html", "llms.txt", "sitemap.xml"] + [post_url(p)[1:] + "index.html" for p in POSTS]
        files = {n: open(os.path.join(OUT, n), encoding="utf-8").read() for n in names}
    else:
        rows = archive()
        files = {"journal/index.html": hub(rows)}
        files.update({post_url(p)[1:] + "index.html": post(n, p) for n, p in enumerate(POSTS)})
        files["llms.txt"], files["sitemap.xml"] = llms(rows), sitemap()
    bad = lint(files)
    for b in bad:
        print("FAIL", b)
    print("대외 표기 검사: %d개 파일, 위반 %d건" % (len(files), len(bad)))
    if bad:
        return 1
    if "--lint" in sys.argv:
        return 0
    for name, s in files.items():
        if PREVIEW and name.endswith(".html"):
            s = relative(name, s)
        dst = os.path.join(OUT, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "w", encoding="utf-8").write(s)
        print("write", name)
    if PREVIEW and SITE_ROOT != OUT:
        need = {PHOTO[1:] + x for s in files.values() for x in re.findall(r'src="%s([^"?]+)' % PHOTO, s)} | {"s2u-symbol-white.png"}
        for f in need:
            os.makedirs(os.path.dirname(os.path.join(OUT, f)) or OUT, exist_ok=True)
            shutil.copy2(os.path.join(SITE_ROOT, f), os.path.join(OUT, f))
    waiting = sum(not m["approved"] for m in MENTIONS)
    if waiting:
        print("승인 대기 중인 인스타그램 링크 %d건%s" % (waiting, " (미리보기에만 표시)" if PREVIEW else " (싣지 않음)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
