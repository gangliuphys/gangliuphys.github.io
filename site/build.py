"""Render the bilingual academic site into a restartable, allowlisted static artifact."""

import argparse
import json
import os
import posixpath
import re
import shutil
import tempfile
from html import escape
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit
from xml.etree.ElementTree import Element, SubElement, tostring

from content_model import NEWS_TARGETS, content_digest, photo_paths, public_assets, recent_news, validate


SOURCE = Path(__file__).resolve().parent
REPO = SOURCE.parent
ORIGIN = "https://gangliuphys.github.io"
DATA = json.loads((SOURCE / "content.json").read_text(encoding="utf-8"))
PROFILE = DATA["profile"]
PAGES = {
    "news": ("动态", "News"),
    "research": ("研究专题", "Research"),
    "publications": ("学术论文", "Publications"),
    "projects": ("科研项目", "Projects"),
    "biography": ("学术履历", "Biography"),
    "talks": ("学术报告", "Talks"),
    "gallery": ("相册", "Gallery"),
    "contact": ("联系", "Contact"),
}
CATEGORIES = {"paper": ("论文与预印本", "Publications & preprints"), "grant": ("基金项目", "Funding"),
              "talk": ("学术交流", "Academic events"), "album": ("学术相册", "Photo albums"), "general": ("综合动态", "General news")}
STATUSES = {"published": ("期刊论文", "Journal article"), "preprint": ("预印本", "Preprint")}
TALK_TYPES = {"invited": ("邀请报告", "Invited talk"), "oral": ("会议口头报告", "Conference oral presentation"),
              "poster": ("张贴报告", "Poster presentation"), "exchange": ("学术交流", "Academic exchange"),
              "attendance": ("参会", "Conference attendance")}
PROJECT_STATES = {"awarded": ("已获批", "Awarded"), "active": ("执行中", "Active"), "completed": ("已结题", "Completed")}
TARGETS = NEWS_TARGETS
INDEX = {key: {item["id"]: item for item in DATA[key]} for key in ("news", "topics", "papers", "projects", "talks", "albums", "biography")}


def tr(lang, zh, en):
    return zh if lang == "zh" else en


def words(mapping, key, lang):
    return tr(lang, *mapping[key])


def plain(value, lang):
    return value[lang] if isinstance(value, dict) else value


def loc(item, field, lang):
    return escape(plain(item[field], lang), quote=True)


def route(design, lang, page=""):
    return ("/" if design == "a" else "/b/") + lang + "/" + (page.strip("/") + "/" if page else "")


def href(url, label, css="", attrs=""):
    return f'<a href="{escape(url, quote=True)}" class="{css}" {attrs}>{label}</a>'


def write_html(output, path, markup):
    def relative(match):
        attribute, raw_url = match.groups()
        target = urlsplit(raw_url)
        filename = target.path + "index.html" if target.path.endswith("/") else target.path
        relative_url = posixpath.relpath(filename, start=path)
        return attribute + urlunsplit(("", "", relative_url, target.query, target.fragment))

    filename = output / path.lstrip("/") / "index.html"
    filename.parent.mkdir(parents=True, exist_ok=True)
    portable = re.sub(r'(\b(?:href|src|srcset|data-root|data-image-fallback)=")(/[^"]*)', relative, markup)
    filename.write_text(portable, encoding="utf-8")


def page_heading(title, content):
    return f'<section class="wrap reading"><h1>{title}</h1>{content}</section>'


def section(key, title, content):
    return f'<section class="section" id="{key}" aria-labelledby="{key}-heading"><div class="wrap"><h2 id="{key}-heading">{title}</h2>{content}</div></section>'


def more(design, lang, key, zh, en):
    return href(route(design, lang, key), tr(lang, zh, en) + " →", "more")


def date_label(date):
    return date.replace("-", ".")


def when(date):
    return f'<time datetime="{date}">{date_label(date)}</time>'


def news_links(design, lang, **criteria):
    matches = [item for item in DATA["news"] if all(item.get(key) == value for key, value in criteria.items())]
    return "".join(href(route(design, lang, "news") + "#" + item["id"],
                        tr(lang, "对应动态", "Related news") if len(matches) == 1 else loc(item, "title", lang))
                   for item in matches)


def paper_title(paper):
    return href(paper["url"], escape(paper["title"]), attrs='lang="en"')


def modal_markup(lang):
    search = tr(lang, "站内搜索", "Site search")
    close = tr(lang, "关闭", "Close")
    return f"""
<dialog id="site-search" aria-labelledby="search-title">
  <div class="dialog-content">
    <div class="dialog-header"><h2 id="search-title">{search}</h2><button type="button" data-close>{close}</button></div>
    <label for="search-query">{tr(lang, '搜索论文、项目、动态及其他内容', 'Search papers, projects, news, and other content')}</label>
    <input id="search-query" type="search" autocomplete="off" autofocus>
    <p id="search-count" role="status"></p><ul id="search-results"></ul>
  </div>
</dialog>
<dialog id="lightbox" aria-labelledby="photo-caption">
  <div class="dialog-content">
    <div class="dialog-header"><p id="photo-count" role="status"></p><button type="button" data-close>{close}</button></div>
    <figure><img id="photo-full" alt=""><figcaption id="photo-caption"></figcaption></figure>
    <div class="lightbox-controls">
      <button type="button" data-step="-1">{tr(lang, '上一张', 'Previous photo')}</button>
      <button type="button" data-step="1">{tr(lang, '下一张', 'Next photo')}</button>
    </div>
  </div>
</dialog>"""


def layout(output, design, lang, key, body, title=None, description=None, physical_path=None):
    other_lang = tr(lang, "en", "zh")
    other_design = "b" if design == "a" else "a"
    tag = tr(lang, "zh-CN", "en")
    canonical = ORIGIN + route("a", lang, key)
    path = physical_path or route(design, lang, key)
    page_name = title or (words(PAGES, key, lang) if key in PAGES else "")
    site_name = tr(lang, "刘刚 Gang Liu｜浙江大学｜量子光学与混合量子系统", "Gang Liu | Quantum Optics and Hybrid Quantum Systems")
    title = f'{escape(page_name)} · {site_name}' if page_name else site_name
    description = escape(description or (f'{page_name} · ' if page_name else "") + plain(PROFILE["intro"], lang), quote=True)
    nav = "".join(
        href(route(design, lang, section_key), tr(lang, *labels),
             "current" if key.split("/")[0] == section_key else "",
             'aria-current="page"' if key == section_key else "")
        for section_key, labels in PAGES.items()
    )
    person = {"@context": "https://schema.org", "@type": "Person", "@id": ORIGIN + "/#gang-liu",
              "name": "Gang Liu", "alternateName": "刘刚", "url": ORIGIN + route("a", lang),
              "image": ORIGIN + PROFILE["portrait"], "jobTitle": "Postdoctoral Fellow",
              "affiliation": {"@type": "CollegeOrUniversity", "name": "Zhejiang University", "url": "https://www.zju.edu.cn/"},
              "sameAs": [PROFILE[name] for name in ("orcid", "scholar", "researchgate", "github")]}
    person_json = json.dumps(person, ensure_ascii=False).replace("<", "\\u003c")
    language_switch = href(route(design, other_lang, key), tr(lang, "EN", "中文"), "context-switch language-switch",
                           f'lang="{tr(lang, "en", "zh-CN")}" aria-label="{tr(lang, "English", "中文")}"')
    switch_label = tr(lang, "切换至布局", "Switch to layout") + " " + other_design.upper()
    design_switch = href(route(other_design, lang, key), other_design.upper(), "context-switch switch-design",
                         f'aria-label="{switch_label}" title="{switch_label}"')
    markup = f"""<!doctype html>
<html lang="{tag}" data-design="{design}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{canonical}">
<link rel="alternate" hreflang="zh-CN" href="{ORIGIN + route('a', 'zh', key)}">
<link rel="alternate" hreflang="en" href="{ORIGIN + route('a', 'en', key)}">
<link rel="alternate" hreflang="x-default" href="{ORIGIN + route('a', 'zh', key)}">
<meta property="og:type" content="{'profile' if not key else 'website'}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{ORIGIN + PROFILE['portrait']}">
<meta property="og:image:alt" content="{tr(lang, '刘刚肖像', 'Portrait of Gang Liu')}">
<meta property="og:locale" content="{tr(lang, 'zh_CN', 'en_US')}">
<meta name="twitter:card" content="summary">
<script type="application/ld+json">{person_json}</script>
<link rel="icon" href="/assets/img/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/site/style.css?v=mobile-images-1">
<script src="/assets/site/search-{lang}.js" defer></script>
<script src="/assets/site/site.js?v=mobile-images-1" defer></script>
</head>
<body data-root="/">
<a class="skip" href="#main">{tr(lang, '跳到正文', 'Skip to content')}</a>
<header class="site-header"><div class="wrap header-inner">
{href(route(design, lang), loc(PROFILE, 'name', lang), 'brand')}
<button type="button" class="menu-toggle" aria-expanded="false" aria-controls="main-navigation" hidden>{tr(lang, '菜单', 'Menu')}</button>
<nav id="main-navigation" aria-label="{tr(lang, '主导航', 'Main navigation')}">{nav}</nav>
<div class="switches"><button type="button" class="search-toggle" hidden>{tr(lang, '搜索', 'Search')}</button>{language_switch}{design_switch}</div>
</div></header>
<main id="main">{body}</main>
<footer class="site-footer"><div class="wrap footer-inner">
<span>© {DATA['updated'][:4]} {loc(PROFILE, 'name', lang)}</span>
<span>{tr(lang, '更新于', 'Updated')} {when(DATA['updated'])}</span>
</div></footer>
{modal_markup(lang)}
</body></html>
"""
    write_html(output, path, markup)


def optimized_image(optimized, fallback, attrs):
    if optimized == fallback:
        return f'<img src="{escape(optimized, quote=True)}" {attrs}>'
    primary = escape(optimized, quote=True)
    backup = escape(fallback, quote=True)
    recovery = f'data-image-fallback="{backup}"'
    if optimized.lower().endswith(".webp") and not fallback.lower().endswith(".webp"):
        return (f'<picture><source type="image/webp" srcset="{primary}">'
                f'<img src="{backup}" {recovery} {attrs}></picture>')
    return f'<img src="{primary}" {recovery} {attrs}>'


def identity(lang, design):
    name = loc(PROFILE, "name", lang)
    english_name = '<span class="english-name" lang="en">Gang Liu</span>' if lang == "zh" else ""
    role = href(PROFILE["affiliation"], loc(PROFILE, "role", lang))
    campus = loc(PROFILE, "campus", lang)
    email = href("mailto:" + PROFILE["email"], PROFILE["email"])
    contact = f'<div class="hero-contact"><span>{campus}</span>{email}</div>'
    headline = loc(PROFILE, "headline", lang)
    portrait_path, width, height = (PROFILE["web_portrait"], 432, 576) if design == "a" else (PROFILE["avatar"], 128, 128)
    portrait = optimized_image(portrait_path, PROFILE["portrait"],
                               f'class="portrait" width="{width}" height="{height}" fetchpriority="high" '
                               f'alt="{tr(lang, "刘刚肖像", "Portrait of Gang Liu")}"')
    links = href(PROFILE["cv"][lang], tr(lang, "下载简历", "Download CV"), "button", "download")
    for key, title in (("orcid", "ORCID"), ("scholar", "Google Scholar"), ("researchgate", "ResearchGate"), ("github", "GitHub")):
        links += href(PROFILE[key], title)
    intro = f'<p class="intro">{loc(PROFILE, "intro", lang)}</p><div class="actions academic-links">{links}</div>'
    if design == "a":
        return f'<div class="hero-text"><p class="eyebrow">{role}</p><h1>{name}</h1>{english_name}{contact}<p class="headline">{headline}</p>{intro}</div><div class="portrait-frame">{portrait}</div>'
    return f'<div class="hero-text"><div class="identity">{portrait}<div><strong>{name}</strong>{english_name}<p>{role}</p>{contact}</div></div><h1>{headline}</h1>{intro}</div>'


def keyword_cloud(lang):
    groups = []
    for index, topic in enumerate(DATA["topics"]):
        tags = "".join(
            f'<a class="keyword weight-{min(rank, 2)}" href="#{topic["id"]}" data-topic="{topic["id"]}">{escape(word)}</a>'
            for rank, word in enumerate(topic["keywords"][lang])
        )
        groups.append(f'<div class="keyword-group group-{index}">{tags}</div>')
    return f'<div class="keyword-panel"><p class="eyebrow">{tr(lang, "研究关键词", "Research keywords")}</p><div class="keyword-cloud">{"".join(groups)}</div></div>'


def research_cards(design, lang):
    cards = []
    for topic in DATA["topics"]:
        key = topic["id"]
        target = route(design, lang, f"research/{key}")
        filter_url = route(design, lang, "publications") + "?" + urlencode({"topic": key})
        cards.append(f"""<article class="topic" id="{key}" tabindex="-1">
<h3>{href(target, loc(topic, 'title', lang))}</h3><p>{loc(topic, 'summary', lang)}</p>
{href(filter_url, tr(lang, '筛选相关论文', 'Filter related papers') + ' →', 'topic-filter')}
</article>""")
    return '<div class="topic-grid">' + "".join(cards) + "</div>"


def figure_markup(paper, lang):
    figure = paper.get("figure")
    if not figure:
        return ""
    return f"""<figure class="paper-figure">
<img src="{figure['path']}" width="{figure['width']}" height="{figure['height']}" loading="lazy" decoding="async" alt="{loc(figure, 'alt', lang)}">
<figcaption>{tr(lang, '来源', 'Source')} · {href(paper['url'], escape(paper['venue']))}</figcaption>
</figure>"""


def paper_rows(items, lang, figures=False):
    rows = []
    for paper in items:
        key = paper["id"]
        badge = words(STATUSES, paper["status"], lang)
        badge += tr(lang, " · 受邀专题综述", " · Invited topical review") if paper["type"] == "review" else ""
        links = ""
        for url, title in (
            (f'https://doi.org/{paper["doi"]}' if paper.get("doi") else None, "DOI"),
            (f'https://arxiv.org/abs/{paper["arxiv"]}' if paper.get("arxiv") else None, "arXiv"),
            (paper.get("pdf"), "PDF"),
            (f"/assets/site/bib/{key}.bib", "BibTeX"),
        ):
            if url:
                links += href(url, title, "paper-link", "download" if title == "BibTeX" else "")
        authors = re.sub(r'(\*|†)', r'<sup>\1</sup>', escape(paper["authors"])).replace("Gang Liu", "<strong>Gang Liu</strong>")
        highlight = f'<p class="highlight">{loc(paper, "highlight", lang)}</p>' if paper.get("highlight") else ""
        fig = figure_markup(paper, lang) if figures else ""
        if paper.get("figure") and not fig:
            links += href(paper["figure"]["path"], tr(lang, "论文图", "Paper figure"), "paper-link")
        identifiers = " ".join(value for value in (paper.get("doi"), paper.get("arxiv")) if value)
        rows.append(f"""<article class="paper{' has-figure' if fig else ''}" id="{key}"
data-status="{paper['status']}" data-topic="{' '.join(paper['topics'])}" data-year="{paper['year']}" data-search="{identifiers} 刘刚">
<div><p class="paper-status">{badge}</p><h3 lang="en">{paper_title(paper)}</h3>
<p lang="en">{authors}</p><p class="paper-meta" lang="en">{escape(paper['venue'])}</p>
{highlight}<div class="paper-links">{links}</div></div>{fig}</article>""")
    return '<div class="paper-list">' + "".join(rows) + "</div>"


def legend(lang):
    return '<p class="contributions">' + tr(lang, "* 同等贡献　† 通讯作者", "* Equal contribution · † Corresponding author") + "</p>"


def timeline(key, date, title, body):
    return f'<article class="timeline-row" id="{key}"><p class="date">{date}</p><div><h3>{title}</h3>{body}</div></article>'


def project_rows(items, lang):
    result = []
    for project in items:
        role = tr(lang, "主持", "Principal investigator") if project["role"] == "pi" else tr(lang, "参与", "Project member")
        number = " · " + escape(project["number"]) if project["number"] else ""
        status = " · " + words(PROJECT_STATES, project["status"], lang) if project.get("status") else ""
        funder = loc(project, "funder", lang)
        if project.get("source"):
            funder = href(project["source"], funder)
        result.append(timeline(project["id"], when(project["start"]) + " – " + when(project["end"]),
                               loc(project, "title", lang), f"<p>{funder}{number} · {role}{status}</p>"))
    return "".join(result)


def biography(lang):
    entries = []
    for item in DATA["biography"]:
        if item["id"] == "phd":
            entries.append('<h2 class="subheading" id="education">' + tr(lang, "教育背景", "Education") + "</h2>")
        period = when(item["start"]) + " – " + (when(item["end"]) if item["end"] else tr(lang, "至今", "Present"))
        unit = href(item["url"], loc(item, "university", lang)) + " · " + loc(item, "unit", lang)
        research = f'<p>{loc(item, "research", lang)}</p>' if item["research"] else ""
        entries.append(timeline(item["id"], period, loc(item, "title", lang), f"<p>{unit}</p>{research}"))
    return "".join(entries)


def talk_rows(design, lang):
    result = []
    for item in DATA["talks"]:
        kind = words(TALK_TYPES, item["kind"], lang)
        official = (item.get("url_en") if lang == "en" else None) or item.get("url")
        links = href(official,
                     tr(lang, "学校新闻", "University report") if item["id"] == "wzu-2026" else
                     tr(lang, "会议议程", "Conference program") if item["kind"] == "poster" else
                     tr(lang, "机构或会议官网", "Institution or conference website")) if official else ""
        for field, page_key, label in (
            ("album", "gallery", tr(lang, "相册", "Photo album")),
            ("paper", "publications", tr(lang, "相关论文", "Related publication")),
        ):
            if item.get(field):
                links += href(route(design, lang, page_key) + "#" + item[field], label)
        links += news_links(design, lang, type="talk", record=item["id"])
        if item.get("materials"):
            links += href(item["materials"], tr(lang, "公开报告材料", "Public presentation materials"))
        note = ""
        if item.get("original_title"):
            note = f'<p>{tr(lang, "原站记录题名", "Title recorded on the original site")} · <span lang="en">{escape(item["original_title"])}</span></p>'
        if item.get("institution_link"):
            links += href(item["institution_link"], tr(lang, "兰州大学", "Lanzhou University"))
        if item.get("event_source"):
            links += href(item["event_source"], tr(lang, "峰会报道", "Summit report"))
        if item.get("event_period"):
            note += f'<p>{loc(item, "event_period", lang)}</p>'
        details = f'<p>{loc(item, "venue", lang)} · {kind}</p>{note}<div class="record-links">{links}</div>'
        title = loc(item, "title", lang)
        if isinstance(item["title"], str):
            title = f'<span lang="en">{title}</span>'
        result.append(timeline(item["id"], when(item["date"]), title, details))
    return "".join(result)


def news_rows(design, lang, items):
    result = []
    for item in items:
        target = {}
        record = route(design, lang, "news") + "#" + item["id"]
        details = loc(item, "body", lang) if item.get("body") else ""
        if item["type"] in TARGETS:
            relation, collection = TARGETS[item["type"]]
            target = INDEX[collection][item["record"]]
            record = route(design, lang, relation) + "#" + target["id"]
            source = (target.get("url_en") if lang == "en" else None) or target.get("url")
            details = href(source, loc(target, "title", lang)) if source else loc(target, "title", lang)
        if item["type"] == "paper":
            details = paper_title(target)
        album = item.get("album") or target.get("album")
        if album:
            details += " · " + href(route(design, lang, "gallery") + "#" + album, tr(lang, "活动相册", "Photo album"))
        if target.get("number"):
            details += " · " + escape(target["number"])
        if target and item.get("body"):
            details += " · " + loc(item, "body", lang)
        if item.get("source"):
            details += (" · " if details else "") + href(item["source"], tr(lang, "公开来源", "Public source"))
        result.append(f"""<article class="news-record" id="{item['id']}" data-category="{item['type']}" data-year="{item['date'][:4]}">
<p class="date">{when(item['date'])}</p><div><h3>{href(record, loc(item, 'title', lang))}</h3><p>{details}</p></div></article>""")
    return '<div class="news-list">' + "".join(result) + "</div>"


def album_cards(design, lang, full):
    groups = []
    for album in DATA["albums"]:
        key = album["id"]
        target = route(design, lang, "gallery") + "#" + key
        title = loc(album, "title", lang)
        refs = ""
        if full:
            if album.get("talk"):
                refs += href(route(design, lang, "talks") + "#" + album["talk"], tr(lang, "对应报告", "Related talk"))
                refs += news_links(design, lang, type="talk", record=album["talk"])
            refs += news_links(design, lang, type="album", record=key)
            refs += "".join(href(route(design, lang, "news") + "#" + item["id"], loc(item, "title", lang)) for item in DATA["news"]
                            if item.get("album") == key and (item["type"], item["record"]) not in {("album", key), ("talk", album.get("talk"))})
        photos = []
        for photo in album["photos"] if full else album["photos"][:1]:
            caption = loc(photo, "caption", lang)
            alt = (loc(photo, "alt", lang) if photo.get("alt") else f'{title} · {caption}' if title != caption
                   else f'{title} · {tr(lang, "照片", "Photo")} {album["photos"].index(photo) + 1}')
            original, thumbnail = ("/" + path.lstrip("/") for path in photo_paths(photo))
            thumb = optimized_image(thumbnail, original,
                                    f'alt="{alt}" width="{photo.get("width", 700)}" height="{photo["height"]}" loading="lazy" decoding="async"')
            link = href(original if full else target, thumb,
                        "photo-link", f'data-album="{key}"' if full else "")
            photos.append(f'<figure>{link}<figcaption>{when(photo.get("date") or album["date"])} · {caption}</figcaption></figure>')
        group_title = title if full else href(target, title)
        groups.append(f'<section class="album" id="{key}"><h{"2" if full else "3"}>{group_title}</h{"2" if full else "3"}>'
                      f'<div class="album-photos">{"".join(photos)}</div><div class="record-links">{refs}</div></section>')
    return f'<div class="album-list{" full" if full else ""}">{"".join(groups)}</div>'


def filters(lang, fields):
    keys = {
        "q": tr(lang, "关键词", "Keywords"),
        "topic": tr(lang, "专题", "Topic"),
        "status": tr(lang, "发表状态", "Status"),
        "category": tr(lang, "类别", "Category"),
        "year": tr(lang, "年份", "Year"),
    }
    controls = []
    for key, options in fields.items():
        options_html = "".join(f'<option value="{value}">{label}</option>' for value, label in options)
        control = (f'<select name="{key}"><option value="">{tr(lang, "不限", "Any")}</option>{options_html}</select>'
                   if key != "q" else '<input type="search" name="q">')
        controls.append(f'<label>{keys[key]}{control}</label>')
    return f"""<form class="filters" role="search" hidden>{''.join(controls)}
<button type="submit">{tr(lang, '筛选', 'Apply filters')}</button><button type="reset">{tr(lang, '清除', 'Clear')}</button></form>
<p class="result-count" aria-live="polite" data-label="{tr(lang, '条结果', 'results')}"
data-empty="{tr(lang, '没有符合筛选条件的条目。', 'No matching records.')}"></p>"""


def years(records):
    return [(year, year) for year in sorted(set(records), reverse=True)]


def contact(lang):
    description = tr(lang, "欢迎就混合量子系统、磁振子量子态制备与临界量子计量交流或讨论合作。",
                     "I welcome research discussions and collaboration on hybrid quantum systems, magnon state preparation, and critical quantum metrology.")
    return f'<p>{description}</p><div class="actions">{href("mailto:" + PROFILE["email"], PROFILE["email"], "button")}</div>'


def resources(lang):
    return f'<p>{href(PROFILE["github"], tr(lang, "GitHub 个人主页", "GitHub profile") + " ↗")}</p>'


def homepage(design, lang):
    identity_block, cloud = identity(lang, design), keyword_cloud(lang)
    right = cloud if design == "b" else ""
    band = f'<div class="wrap keyword-band">{cloud}</div>' if design == "a" else ""
    hero = f'<section class="hero" id="top"><div class="wrap hero-inner">{identity_block}{right}</div>{band}</section>'
    features = [paper for paper in DATA["papers"] if paper["featured"]]
    print_links = {
        "news": more(design, lang, "news", "全部动态", "All news"),
        "research": more(design, lang, "research", "全部专题", "All research topics"),
        "publications": more(design, lang, "publications", "全部论文", "All publications"),
        "projects": more(design, lang, "projects", "全部科研项目", "All projects"),
        "biography": more(design, lang, "biography", "完整学术履历", "Full biography"),
        "talks": more(design, lang, "talks", "全部报告", "All talks"),
        "gallery": more(design, lang, "gallery", "完整相册", "Full gallery"),
    }
    sections = [
        ("news", tr(lang, "近期动态", "Recent updates"), news_rows(design, lang, [item for item in recent_news(DATA["news"]) if not item.get("archived")][:6])),
        ("research", words(PAGES, "research", lang), research_cards(design, lang)),
        ("publications", tr(lang, "精选论文", "Selected papers"), '<span id="pubsModal"></span><span id="pubsAll"></span>' + legend(lang) + paper_rows(features, lang, figures=True)),
        ("projects", words(PAGES, "projects", lang), project_rows([p for p in DATA["projects"] if p["role"] == "pi"], lang)),
        ("biography", words(PAGES, "biography", lang), biography(lang)),
        ("talks", words(PAGES, "talks", lang), talk_rows(design, lang)),
        ("gallery", tr(lang, "学术相册", "Academic gallery"), album_cards(design, lang, False)),
        ("resources", tr(lang, "科研资源", "Research resources"), resources(lang)),
        ("contact", tr(lang, "学术交流与联系方式", "Collaboration & contact"), contact(lang)),
    ]
    return hero + "".join(section(key, title, body + print_links.get(key, "")) for key, title, body in sections)


def archive_pages(design, lang):
    papers = DATA["papers"]
    news = recent_news(DATA["news"])
    topic_options = [(t["id"], loc(t, "title", lang)) for t in DATA["topics"]]
    make = lambda key, content: page_heading(words(PAGES, key, lang), content)
    return {
        "news": make("news", filters(lang, {"q": [], "category": [(k, tr(lang, *v)) for k, v in CATEGORIES.items()],
                                           "year": years(item["date"][:4] for item in news)})
                     + news_rows(design, lang, news)),
        "research": make("research", research_cards(design, lang)),
        "publications": make("publications", filters(lang, {"q": [], "topic": topic_options,
                                                           "status": [(k, tr(lang, *v)) for k, v in STATUSES.items()],
                                                           "year": years(p["year"] for p in papers)})
                             + legend(lang) + paper_rows(papers, lang)),
        "projects": make("projects", filters(lang, {"q": []})
                         + "".join(f'<h2>{title}</h2><div class="project-list">{project_rows([p for p in DATA["projects"] if p["role"] == role], lang)}</div>'
                                   for role, title in (("pi", tr(lang, "主持项目", "Principal investigator")),
                                                       ("member", tr(lang, "参与项目", "Project member"))))),
        "biography": make("biography", '<h2>' + tr(lang, "工作经历", "Academic appointments") + '</h2>' + biography(lang)
                          + href(PROFILE["cv"][lang], tr(lang, "下载完整简历", "Download full CV"), "more", "download")),
        "talks": make("talks", talk_rows(design, lang)),
        "gallery": make("gallery", album_cards(design, lang, True)),
        "contact": make("contact", contact(lang)),
    }


def topic_detail(topic, design, lang):
    related = [paper for paper in DATA["papers"] if topic["id"] in paper["topics"]]
    representative = next((paper for paper in related if paper.get("figure")), None)
    image = figure_markup(representative, lang) if representative else ""
    filter_url = route(design, lang, "publications") + "?" + urlencode({"topic": topic["id"]})
    project_links = "".join("<li>" + href(route(design, lang, "projects") + "#" + key,
                                         loc(INDEX["projects"][key], "title", lang)) + "</li>" for key in topic["projects"])
    return page_heading(loc(topic, "title", lang),
                        f'<p class="headline">{loc(topic, "summary", lang)}</p><p class="intro">{loc(topic, "body", lang)}</p>'
                        + image + '<h2>' + tr(lang, "相关论文", "Related publications") + "</h2>" + legend(lang)
                        + paper_rows(related, lang)
                        + href(filter_url, tr(lang, "在论文页按专题筛选", "Filter this topic in publications") + " →", "more")
                        + "<h2>" + tr(lang, "相关科研项目", "Related projects") + f"</h2><ul>{project_links}</ul>")


def search_records(lang):
    groups = [
        ("news", "news", "title", ("body",)),
        ("research", "topics", "title", ("summary", "keywords")),
        ("publications", "papers", "title", ("authors", "venue", "doi", "arxiv", "highlight", "previous_titles")),
        ("projects", "projects", "title", ("funder", "number")),
        ("biography", "biography", "title", ("university", "unit", "research")),
        ("talks", "talks", "title", ("venue", "original_title")),
        ("gallery", "albums", "title", ()),
    ]
    results = []
    for page_key, group, display, fields in groups:
        for item in DATA[group]:
            parts = [item.get(key) for key in fields] + [item[display]]
            if group == "news" and item["type"] in TARGETS:
                _, collection = TARGETS[item["type"]]
                parts.append(INDEX[collection][item["record"]]["title"])
            results.append({
                "page": page_key,
                "anchor": item["id"],
                "label": words(PAGES, page_key, lang),
                "title": plain(item[display], lang),
                "text": " ".join(json.dumps(part, ensure_ascii=False) for part in parts if part),
            })
    return results


def bibtex(paper):
    author_list = [name.strip().rstrip("*†") for name in paper["authors"].split(",") if name.strip() not in ("*", "†")]
    fields = {"title": "{" + paper["title"] + "}", "author": " and ".join(author_list), "year": paper["year"], "url": paper["url"]}
    if paper["status"] == "published":
        match = re.fullmatch(r"(.+?) (\d+)(?:\((\d+)\))?, (\d+) \(\d{4}\)", paper["venue"])
        if match:
            fields.update(journal=match[1], volume=match[2], pages=match[4])
            if match[3]:
                fields["number"] = match[3]
        for source, field in (("journal", "journal"), ("volume", "volume"), ("issue", "number"), ("pages", "pages")):
            if paper.get(source):
                fields[field] = paper[source]
        fields["doi"] = paper["doi"]
    if paper.get("arxiv"):
        fields.update(eprint=paper["arxiv"], archivePrefix="arXiv")
    body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields.items())
    kind = "article" if paper["status"] == "published" else "misc"
    return f"@{kind}{{{paper['id']},\n{body}\n}}\n"


def copy_public_assets(output):
    for relative in sorted(public_assets(DATA)):
        origin = REPO / relative
        if not origin.resolve().is_relative_to(REPO) or origin.is_symlink():
            raise ValueError(f"公开资源路径越界 · {relative}")
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, target)
    frontend = output / "assets/site"
    (frontend / "bib").mkdir(parents=True)
    for name in ("site.js", "style.css"):
        shutil.copyfile(SOURCE / name, frontend / name)
    for lang in ("zh", "en"):
        script = "window.academicSearch = " + json.dumps(search_records(lang), ensure_ascii=False, separators=(",", ":")) + ";\n"
        (frontend / f"search-{lang}.js").write_text(script, encoding="utf-8")
    for paper in DATA["papers"]:
        (frontend / "bib" / (paper["id"] + ".bib")).write_text(bibtex(paper), encoding="utf-8")


def build(output):
    errors = validate(DATA)
    if errors:
        raise SystemExit("\n".join(errors))
    copy_public_assets(output)
    layout(output, "a", "zh", "", homepage("a", "zh"), physical_path="/")
    sitemap = Element("urlset", {"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})
    for design in ("a", "b"):
        for lang in ("zh", "en"):
            pages = {"": homepage(design, lang), **archive_pages(design, lang)}
            for topic in DATA["topics"]:
                pages[f'research/{topic["id"]}'] = topic_detail(topic, design, lang)
            for key, body in pages.items():
                topic = INDEX["topics"].get(key.split("/")[-1])
                layout(output, design, lang, key, body, title=plain(topic["title"], lang) if topic else None,
                       description=plain(topic["summary"], lang) if topic else None)
                if design == "a":
                    url = SubElement(sitemap, "url")
                    SubElement(url, "loc").text = ORIGIN + route(design, lang, key)
                    SubElement(url, "lastmod").text = DATA["updated"]
    (output / "sitemap.xml").write_bytes(tostring(sitemap, encoding="utf-8", xml_declaration=True))
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n", encoding="utf-8")
    version = {"version": "2.2", "content_sha256": content_digest(DATA),
               "updated": DATA["updated"]}
    (output / "version.json").write_text(json.dumps(version, indent=2) + "\n", encoding="utf-8")
    (output / ".nojekyll").touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO / "dist")
    args = parser.parse_args()
    output = args.output.resolve()
    if output == REPO or output in REPO.parents or args.output.is_symlink():
        parser.error("Use a dedicated output directory")
    marker = output / ".nojekyll"
    if output.exists() and (not marker.is_file() or not (output / "assets/site").is_dir()):
        parser.error("Existing output is not a generated V2 site")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".site-build-", dir=output.parent) as temp:
        staged = Path(temp) / "artifact"
        staged.mkdir()
        build(staged)
        backup = Path(temp) / "previous"
        if output.exists():
            os.replace(output, backup)
        try:
            os.replace(staged, output)
        except OSError:
            if backup.exists():
                os.replace(backup, output)
            raise
    print(f"Built {output}")


if __name__ == "__main__":
    main()
