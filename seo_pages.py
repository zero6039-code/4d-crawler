"""seo_pages.py — 抓取成功后生成可被 Google 直接读取的静态页面。

产物（全部写入 docs/，由 Vercel 原样托管）：
  /<slug>/            英文公司页      /zh/<slug>/   中文公司页      /ms/<slug>/   马来文公司页
  /result/YYYY-MM-DD/ 每日汇总页（近 DAYS_BACK 天，英文）
  /sitemap.xml        全站 sitemap（含 hreflang 互指、按真实开奖日写 lastmod）
  /index.html         仅替换 <title>、description、静态结果快照三处（带标记，可重复执行）
只依赖标准库。数据来源：docs/data/latest.json、docs/data/archive/YYYY-MM.json
"""
import html
import json
import os
import re
import shutil
from datetime import datetime, timedelta

SITE = "https://my4d.vercel.app"
DOCS = "docs"
DAYS_BACK = 0           # 每日页保留天数；0 = 不生成每日页（日期类搜索词仅占 1%）
RECENT_DRAWS = 10
LANGS = ("en",)         # 需要中/马来文页时改为 ("en", "zh", "ms")
PREFIX = {"en": "", "zh": "/zh", "ms": "/ms"}
HREFLANG = {"en": "en-MY", "zh": "zh-MY", "ms": "ms-MY"}

# data key -> (url slug, English name, 中文名, Bahasa name)
COMPANIES = {
    "magnum":            ("magnum-4d",          "Magnum 4D",          "万能 Magnum 4D",     "Magnum 4D"),
    "toto":              ("sports-toto-4d",     "Sports Toto 4D",     "多多 Sports Toto 4D", "Sports Toto 4D"),
    "damacai":           ("damacai-4d",         "Damacai 4D",         "大马彩 Damacai 4D",   "Damacai 4D"),
    "singapore":         ("singapore-4d",       "Singapore 4D",       "新加坡 4D",           "Singapore 4D"),
    "sabah":             ("sabah-88-4d",        "Sabah 88 4D",        "沙巴 88 4D",          "Sabah 88 4D"),
    "sandakan":          ("sandakan-4d",        "Sandakan 4D",        "山打根 4D",           "Sandakan 4D"),
    "sarawak_cashsweep": ("sarawak-cashsweep-4d", "Sarawak Cash Sweep 4D", "砂拉越 Cash Sweep 4D", "Sarawak Cash Sweep 4D"),
    "grand_dragon":      ("grand-dragon-4d",    "Grand Dragon 4D",    "豪龙 Grand Dragon 4D", "Grand Dragon 4D"),
    "perdana4d":         ("perdana-4d",         "Perdana 4D",         "Perdana 4D",          "Perdana 4D"),
    "lucky_hari":        ("lucky-hari-4d",      "Lucky Hari Hari 4D", "Lucky Hari Hari 4D",  "Lucky Hari Hari 4D"),
}

L10N = {
    "en": {"title": "{name} Result {date} (Draw {no}) | MY4D",
           "title_nodraw": "{name} Result {date} | MY4D",
           "desc": "{name} result for {date}: 1st {p1}, 2nd {p2}, 3rd {p3}. Special and consolation numbers, plus past draws.",
           "h1": "{name} Result", "latest": "Latest draw", "draw": "Draw no.", "date": "Date",
           "1st": "1st Prize", "2nd": "2nd Prize", "3rd": "3rd Prize",
           "special": "Special Prizes", "consolation": "Consolation Prizes",
           "recent": "Recent draws", "others": "Other results", "home": "Live results for all companies",
           "day_title": "4D Results {date} – All Companies | MY4D",
           "day_desc": "All Malaysia and Singapore 4D results for {date}: {names}.",
           "day_h1": "4D Results for {date}",
           "note": "For reference only; please refer to the official operator's announcement.",
           "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]},
    "zh": {"title": "{name} 开奖结果 {date}（第 {no} 期）| MY4D",
           "title_nodraw": "{name} 开奖结果 {date} | MY4D",
           "desc": "{name} {date} 开奖结果：头奖 {p1}，二奖 {p2}，三奖 {p3}。含特别奖、安慰奖与历史开奖记录。",
           "h1": "{name} 开奖结果", "latest": "最新一期", "draw": "期号", "date": "日期",
           "1st": "头奖", "2nd": "二奖", "3rd": "三奖",
           "special": "特别奖", "consolation": "安慰奖",
           "recent": "近期开奖", "others": "其他公司", "home": "查看全部公司实时开奖",
           "note": "仅供参考，请以官方公布为准。", "months": None},
    "ms": {"title": "Keputusan {name} {date} (Cabutan {no}) | MY4D",
           "title_nodraw": "Keputusan {name} {date} | MY4D",
           "desc": "Keputusan {name} bagi {date}: Pertama {p1}, Kedua {p2}, Ketiga {p3}. Hadiah istimewa, saguhati dan cabutan lepas.",
           "h1": "Keputusan {name}", "latest": "Cabutan terkini", "draw": "No. cabutan", "date": "Tarikh",
           "1st": "Hadiah Pertama", "2nd": "Hadiah Kedua", "3rd": "Hadiah Ketiga",
           "special": "Hadiah Istimewa", "consolation": "Hadiah Saguhati",
           "recent": "Cabutan terdahulu", "others": "Keputusan lain", "home": "Keputusan langsung semua syarikat",
           "note": "Untuk rujukan sahaja; sila rujuk pengumuman rasmi.", "months": None},
}

CSS = ("body{margin:0;font:16px/1.6 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;background:#f6f7f9;color:#1a1a1a}"
       "main{max-width:760px;margin:0 auto;padding:16px}"
       "h1{font-size:1.5rem;margin:.4em 0}h2{font-size:1.1rem;margin:1.4em 0 .5em}"
       "table{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden}"
       "th,td{padding:8px 10px;border-bottom:1px solid #e5e7eb;text-align:left}"
       ".n{font-variant-numeric:tabular-nums;letter-spacing:.08em;font-weight:600}"
       ".grid{display:flex;flex-wrap:wrap;gap:6px}.grid span{background:#fff;border-radius:6px;padding:4px 8px}"
       "nav a{display:inline-block;margin:2px 10px 2px 0}.note{color:#666;font-size:.85rem}"
       "@media(prefers-color-scheme:dark){body{background:#111;color:#eee}table,.grid span{background:#1c1c1e}"
       "th,td{border-color:#333}a{color:#7ab7ff}.note{color:#999}}")

SNAP_START, SNAP_END = "<!--SEO-SNAPSHOT-START-->", "<!--SEO-SNAPSHOT-END-->"


# ---------------- 数据读取 ----------------
def _load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def dmy_to_ymd(s):
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", s or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def is_ymd(s):
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or ""))


def load_archive(docs=DOCS, months=2):
    """返回 {ymd: {company_key: record}}，只取最近 months 个月文件。"""
    arch = os.path.join(docs, "data", "archive")
    if not os.path.isdir(arch):
        return {}
    names = sorted((n for n in os.listdir(arch) if re.fullmatch(r"\d{4}-\d{2}\.json", n)), reverse=True)
    out = {}
    for n in names[:months]:
        month = _load(os.path.join(arch, n), {})
        if isinstance(month, dict):
            out.update({k: v for k, v in month.items() if is_ymd(k) and isinstance(v, dict)})
    return out


def has_4d(rec):
    return isinstance(rec, dict) and rec.get("1st") and rec.get("2nd") and rec.get("3rd")


def is_prize_num(x, n=4):
    return isinstance(x, str) and re.fullmatch(r"\d{%d}" % n, x) is not None


# ---------------- 文本与格式 ----------------
def esc(x):
    return html.escape(str(x), quote=True)


def fmt_date(ymd, lang):
    y, m, d = ymd.split("-")
    if lang == "en":
        return f"{int(d)} {L10N['en']['months'][int(m) - 1]} {y}"
    return f"{d}-{m}-{y}"


def url_company(slug, lang):
    return f"{PREFIX[lang]}/{slug}/"


def abs_url(path):
    return SITE + path


def cname(key, lang):
    _, en, zh, ms = COMPANIES[key]
    return {"en": en, "zh": zh, "ms": ms}[lang]


# ---------------- 页面片段 ----------------
def head(lang, title, desc, canonical, alternates=None, jsonld=None):
    alts = ""
    if alternates:
        for lg, path in alternates.items():
            alts += f'<link rel="alternate" hreflang="{HREFLANG[lg]}" href="{esc(abs_url(path))}">\n'
        alts += f'<link rel="alternate" hreflang="x-default" href="{esc(abs_url(alternates["en"]))}">\n'
    ld = ""
    for obj in jsonld or []:
        ld += '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>\n"
    return (f'<!DOCTYPE html>\n<html lang="{HREFLANG[lang]}">\n<head>\n<meta charset="UTF-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{esc(title)}</title>\n<meta name="description" content="{esc(desc)}">\n'
            f'<link rel="canonical" href="{esc(abs_url(canonical))}">\n{alts}'
            f'<meta property="og:type" content="website">\n<meta property="og:title" content="{esc(title)}">\n'
            f'<meta property="og:description" content="{esc(desc)}">\n<meta property="og:url" content="{esc(abs_url(canonical))}">\n'
            f'<meta property="og:image" content="{SITE}/my4d.png">\n<meta name="twitter:card" content="summary">\n'
            f'<link rel="icon" type="image/png" href="/my4d.png">\n<style>{CSS}</style>\n{ld}</head>\n')


def prize_rows(rec, t):
    rows = ""
    for k in ("1st", "2nd", "3rd"):
        rows += f'<tr><th>{esc(t[k])}</th><td class="n">{esc(rec.get(k, ""))}</td></tr>'
    return f"<table>{rows}</table>"


def number_grid(title, nums):
    nums = [n for n in (nums or []) if is_prize_num(n)]
    if not nums:
        return ""
    cells = "".join(f'<span class="n">{esc(n)}</span>' for n in nums)
    return f'<h2>{esc(title)}</h2><div class="grid">{cells}</div>'


def breadcrumb(items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": abs_url(p)}
                                for i, (n, p) in enumerate(items)]}


def company_history(key, archive, latest_rec, limit=RECENT_DRAWS):
    seen, rows = set(), []
    for ymd in sorted(archive, reverse=True):
        rec = archive[ymd].get(key)
        if has_4d(rec) and ymd not in seen:
            seen.add(ymd)
            rows.append((ymd, rec))
        if len(rows) >= limit:
            break
    return rows


def render_company(key, lang, latest, archive, avail):
    slug = COMPANIES[key][0]
    t, rec = L10N[lang], latest[key]
    ymd = dmy_to_ymd(rec.get("draw_date"))
    name = cname(key, lang)
    date = fmt_date(ymd, lang)
    no = rec.get("draw_no") or ""
    title = (t["title"] if no else t["title_nodraw"]).format(name=name, date=date, no=no)
    desc = t["desc"].format(name=name, date=date, p1=rec["1st"], p2=rec["2nd"], p3=rec["3rd"])
    canonical = url_company(slug, lang)
    alternates = {lg: url_company(slug, lg) for lg in LANGS} if len(LANGS) > 1 else None
    ld = [breadcrumb([("MY4D", "/"), (name, canonical)]),
          {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
           "url": abs_url(canonical), "inLanguage": HREFLANG[lang], "dateModified": ymd}]
    hist = company_history(key, archive, rec)
    hrows = "".join(
        f'<tr><td>{esc(fmt_date(d, lang))}</td><td class="n">{esc(r["1st"])}</td><td class="n">{esc(r["2nd"])}</td><td class="n">{esc(r["3rd"])}</td></tr>'
        for d, r in hist)
    hist_html = (f'<h2>{esc(t["recent"])}</h2><table><tr><th>{esc(t["date"])}</th><th>{esc(t["1st"])}</th>'
                 f'<th>{esc(t["2nd"])}</th><th>{esc(t["3rd"])}</th></tr>{hrows}</table>') if hrows else ""
    others = "".join(f'<a href="{esc(url_company(COMPANIES[k][0], lang))}">{esc(cname(k, lang))}</a>'
                     for k in avail if k != key)
    body = (f'<body><main><nav><a href="/">{esc(t["home"])}</a></nav>'
            f'<h1>{esc(t["h1"].format(name=name))}</h1>'
            f'<p>{esc(t["latest"])}: {esc(date)}' + (f' · {esc(t["draw"])} {esc(no)}' if no else "") + '</p>'
            f'{prize_rows(rec, t)}{number_grid(t["special"], rec.get("special"))}'
            f'{number_grid(t["consolation"], rec.get("consolation"))}{hist_html}'
            f'<h2>{esc(t["others"])}</h2><nav>{others}</nav>'
            f'<p class="note">{esc(t["note"])}</p></main></body>\n</html>\n')
    return head(lang, title, desc, canonical, alternates, ld) + body


def render_day(ymd, day, avail_keys):
    t = L10N["en"]
    date = fmt_date(ymd, "en")
    keys = [k for k in avail_keys if has_4d(day.get(k))]
    names = ", ".join(f"{cname(k, 'en')} {day[k]['1st']}" for k in keys[:6])
    title = t["day_title"].format(date=date)
    desc = t["day_desc"].format(date=date, names=names)[:160]
    canonical = f"/result/{ymd}/"
    ld = [breadcrumb([("MY4D", "/"), (date, canonical)]),
          {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
           "url": abs_url(canonical), "inLanguage": "en-MY", "dateModified": ymd}]
    blocks = ""
    for k in keys:
        rec = day[k]
        blocks += (f'<h2><a href="{esc(url_company(COMPANIES[k][0], "en"))}">{esc(cname(k, "en"))}</a>'
                   + (f' · {esc(t["draw"])} {esc(rec["draw_no"])}' if rec.get("draw_no") else "") + '</h2>'
                   + prize_rows(rec, t) + number_grid(t["special"], rec.get("special")) + number_grid(t["consolation"], rec.get("consolation")))
    return (head("en", title, desc, canonical, None, ld)
            + f'<body><main><nav><a href="/">{esc(t["home"])}</a></nav><h1>{esc(t["day_h1"].format(date=date))}</h1>'
              f'{blocks}<p class="note">{esc(t["note"])}</p></main></body>\n</html>\n')


# ---------------- 首页：标题 / 描述 / 静态快照 ----------------
def home_snapshot(latest, avail):
    items = ""
    for k in avail:
        rec = latest[k]
        items += (f'<li><a href="{esc(url_company(COMPANIES[k][0], "en"))}">{esc(cname(k, "en"))}</a> '
                  f'({esc(rec["draw_date"])}): <span class="n">{esc(rec["1st"])}</span> / '
                  f'<span class="n">{esc(rec["2nd"])}</span> / <span class="n">{esc(rec["3rd"])}</span></li>')
    return (f'{SNAP_START}<section id="seo-snapshot" style="max-width:760px;margin:24px auto;padding:0 16px">'
            f'<h2 style="font-size:1.05rem">Latest 4D results (1st / 2nd / 3rd)</h2><ul style="padding-left:18px">{items}</ul></section>{SNAP_END}')


def patch_home(path, latest, avail):
    try:
        with open(path, encoding="utf-8") as f:
            s = f.read()
    except OSError:
        return False
    newest = max((dmy_to_ymd(latest[k]["draw_date"]) for k in avail), default=None)
    if not newest:
        return False
    date = fmt_date(newest, "en")
    title = f"4D Result Today {date} – Magnum, Toto, Damacai | MY4D"
    desc = (f"Live 4D results for {date}: Magnum, Sports Toto, Damacai, Sabah, Sarawak, Grand Dragon and Singapore. "
            f"Free history lookup.")[:160]
    # i18n.js 会用 data-i18n 覆盖 <title>，所以去掉该属性，让静态标题生效
    s = re.sub(r"<title[^>]*>.*?</title>", lambda m: f"<title>{esc(title)}</title>", s, count=1, flags=re.S)
    s = re.sub(r'(<meta name="description" content=")[^"]*(")', lambda m: m[1] + esc(desc) + m[2], s, count=1)
    s = re.sub(r'(<meta property="og:title" content=")[^"]*(")', lambda m: m[1] + esc(title) + m[2], s, count=1)
    snap = home_snapshot(latest, avail)
    if SNAP_START in s:
        s = re.sub(re.escape(SNAP_START) + r".*?" + re.escape(SNAP_END), lambda m: snap, s, flags=re.S)
    else:
        s = s.replace("<!-- 引入外部 JavaScript -->", snap + "\n    <!-- 引入外部 JavaScript -->", 1)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(s)
    os.replace(tmp, path)
    return True


# ---------------- sitemap ----------------
def build_sitemap(entries):
    """entries: [(path, lastmod_ymd, priority, {lang: path} | None)]"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for path, lastmod, pri, alts in entries:
        out.append(f"  <url><loc>{esc(abs_url(path))}</loc><lastmod>{lastmod}</lastmod><priority>{pri}</priority>")
        if alts:
            for lg, p in alts.items():
                out.append(f'    <xhtml:link rel="alternate" hreflang="{HREFLANG[lg]}" href="{esc(abs_url(p))}"/>')
            out.append(f'    <xhtml:link rel="alternate" hreflang="x-default" href="{esc(abs_url(alts["en"]))}"/>')
        out.append("  </url>")
    out.append("</urlset>\n")
    return "\n".join(out)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# ---------------- 入口 ----------------
def build_all(docs=DOCS):
    latest = _load(os.path.join(docs, "data", "latest.json"))
    if not isinstance(latest, dict):
        print("⚠️ SEO: latest.json 不可用，跳过")
        return False
    avail = [k for k in COMPANIES if has_4d(latest.get(k)) and dmy_to_ymd(latest[k].get("draw_date"))]
    if not avail:
        print("⚠️ SEO: 没有可用的 4D 数据，跳过")
        return False
    archive = load_archive(docs)
    entries = []

    for key in avail:
        slug = COMPANIES[key][0]
        ymd = dmy_to_ymd(latest[key]["draw_date"])
        for lang in LANGS:
            rel = url_company(slug, lang).strip("/")
            _write(os.path.join(docs, rel, "index.html"), render_company(key, lang, latest, archive, avail))
        alts = {lg: url_company(slug, lg) for lg in LANGS} if len(LANGS) > 1 else None
        for lang in LANGS:
            entries.append((url_company(slug, lang), ymd, "0.8" if lang == "en" else "0.6", alts))

    cutoff = None
    if DAYS_BACK > 0 and archive:
        newest = max(archive)
        cutoff = (datetime.strptime(newest, "%Y-%m-%d") - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d")
    day_dirs = set()
    for ymd in sorted(archive, reverse=True) if DAYS_BACK > 0 else []:
        if cutoff and ymd < cutoff:
            continue
        if not any(has_4d(archive[ymd].get(k)) for k in avail):
            continue
        _write(os.path.join(docs, "result", ymd, "index.html"), render_day(ymd, archive[ymd], avail))
        day_dirs.add(ymd)
        entries.append((f"/result/{ymd}/", ymd, "0.5", None))

    # 关闭某语言后，清理它遗留的公司页（只删本脚本生成的目录）
    for lg, pre in PREFIX.items():
        if pre and lg not in LANGS:
            for slug, *_ in COMPANIES.values():
                shutil.rmtree(os.path.join(docs, pre.strip("/"), slug), ignore_errors=True)
            try:
                os.rmdir(os.path.join(docs, pre.strip("/")))
            except OSError:
                pass

    # 清理已过期的每日页，避免目录无限增长
    rdir = os.path.join(docs, "result")
    if os.path.isdir(rdir):
        for name in os.listdir(rdir):
            if is_ymd(name) and name not in day_dirs:
                shutil.rmtree(os.path.join(rdir, name), ignore_errors=True)
        try:
            os.rmdir(rdir)
        except OSError:
            pass

    home_ymd = max(dmy_to_ymd(latest[k]["draw_date"]) for k in avail)
    entries.insert(0, ("/", home_ymd, "1.0", None))
    _write(os.path.join(docs, "sitemap.xml"), build_sitemap(entries))
    patch_home(os.path.join(docs, "index.html"), latest, avail)
    print(f"🔎 SEO: 公司页 {len(avail) * len(LANGS)}、日页 {len(day_dirs)}、sitemap {len(entries)} 条")
    return True


if __name__ == "__main__":
    build_all()
