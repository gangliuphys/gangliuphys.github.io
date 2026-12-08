"""Shared validation and asset rules for the public content source."""

import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit


REPO = Path(__file__).resolve().parents[1]
COLLECTIONS = ("news", "papers", "projects", "talks", "albums", "biography", "topics")
NEWS_TARGETS = {
    "paper": ("publications", "papers"), "grant": ("projects", "projects"),
    "talk": ("talks", "talks"), "album": ("gallery", "albums"),
}
NEWS_TYPES = (*NEWS_TARGETS, "general")
TALK_KINDS = ("invited", "oral", "poster", "exchange", "attendance")
PROJECT_ROLES = ("pi", "member")
PROJECT_STATUSES = ("awarded", "active", "completed")

ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
DOI = re.compile(r"10\.\d{4,9}/[-._;()/:a-zA-Z0-9+]+")
ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7})(?:v[1-9]\d*)?")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
ASSET = re.compile(r"/?(?:assets/(?:img|managed)/[\w.-]+(?:/[\w.-]+)*|assets/liu_gang_cv_(?:cn|en)\.pdf|liu_gang_cn\.pdf)")


def text(value):
    return isinstance(value, str) and bool(value.strip()) and not any(ord(char) < 32 and char not in "\n\t" for char in value)


def bilingual(value):
    return isinstance(value, dict) and value.keys() == {"zh", "en"} and all(text(value[lang]) for lang in ("zh", "en"))


def identity(value):
    source = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in source if char.isalnum())


def normalize_doi(value):
    value = unquote(value.strip())
    return re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", value, flags=re.I).lower()


def normalize_arxiv(value):
    value = re.sub(r"^(?:arxiv:\s*|https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)", "", value.strip(), flags=re.I)
    return re.sub(r"v[1-9]\d*$", "", value.removesuffix(".pdf"), flags=re.I).lower()


def content_digest(data):
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def date_key(value):
    return date.fromisoformat(value + "-01" if len(value) == 7 else value)


def recent_news(records):
    # Keep the editor's relative ordering for records in the same month when a day is unknown.
    def key(item):
        period = item["date"]
        return (period[:7],)
    ordered = sorted(records, key=key, reverse=True)
    for month in dict.fromkeys(item["date"][:7] for item in ordered):
        positions = [i for i, item in enumerate(ordered) if item["date"].startswith(month) and len(item["date"]) == 10]
        exact = sorted((ordered[i] for i in positions), key=lambda item: item["date"], reverse=True)
        for index, item in zip(positions, exact):
            ordered[index] = item
    return ordered


def asset_path(value):
    if not isinstance(value, str) or not ASSET.fullmatch(value):
        return None
    path = PurePosixPath(value.lstrip("/"))
    return path.as_posix() if not {".", ".."}.intersection(path.parts) and ".." not in value.split("/") else None


def valid_url(value, local=False):
    if not text(value) or re.search(r"[\s\x00-\x1f<>\"\\]", value):
        return False
    if local and asset_path(value):
        return True
    try:
        parsed = urlsplit(value)
        return (parsed.scheme in {"https", "http"} and bool(parsed.hostname) and parsed.username is None and parsed.password is None
                and not re.search(r"(?:^|&)(?:token|api_key|password|secret|signature|access_token)=", parsed.query, re.I))
    except ValueError:
        return False


def photo_paths(photo):
    if "number" in photo:
        return tuple(f'assets/img/gallery/{photo["number"]}{suffix}.jpg' for suffix in ("", "-sm"))
    return photo.get("image"), photo.get("thumbnail")


LEGACY_ASSETS = {
    "assets/img/favicon.svg", "assets/img/profile.png", "assets/img/profile-sm.png",
    "assets/img/profile-web.webp", "assets/img/profile-avatar.webp",
    "assets/liu_gang_cv_cn.pdf", "assets/liu_gang_cv_en.pdf", "liu_gang_cn.pdf",
    "assets/css/style.css", "assets/js/site.js",
    *(f"assets/img/papers/paper-{index:02}.png" for index in range(1, 8)),
    *(f"assets/img/gallery/{index}{suffix}.jpg" for index in range(1, 8) for suffix in ("", "-sm")),
}


def public_assets(data):
    profile = data["profile"]
    candidates = list(profile["cv"].values()) + [profile[key] for key in ("portrait", "web_portrait", "avatar")]
    candidates += [paper["figure"]["path"] for paper in data["papers"] if paper.get("figure")]
    candidates += [paper["pdf"] for paper in data["papers"] if asset_path(paper.get("pdf"))]
    candidates += [talk["materials"] for talk in data["talks"] if asset_path(talk.get("materials"))]
    candidates += [path for album in data["albums"] for photo in album["photos"] for path in photo_paths(photo)]
    return LEGACY_ASSETS.union(asset_path(path) for path in candidates)


def validate(data, root=REPO):
    errors = []

    def require(check, label, message):
        if not check:
            errors.append(f"{label} · {message}")

    def timestamp(value, label, precision=("month", "day"), optional=False):
        if not value and optional:
            return
        try:
            valid = (
                isinstance(value, str)
                and bool(re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", value))
                and ("month" if len(value) == 7 else "day") in precision
                and date_key(value)
            )
        except ValueError:
            valid = False
        require(bool(valid), label, "日期须为有效的 YYYY-MM 或 YYYY-MM-DD")

    def enum(record, key, values, loc, optional=False):
        value = record.get(key)
        require((optional and value in (None, "")) or value in values, f"{loc}.{key}", "请选择有效值")

    def locales(record, keys, loc, optional=False):
        for key in keys:
            value = record.get(key)
            require((optional and not value) or bilingual(value), f"{loc}.{key}", "需要中英文内容")

    def links(record, keys, loc, required=(), local=()):
        for key in keys:
            value = record.get(key)
            require((not value and key not in required) or valid_url(value, key in local),
                    f"{loc}.{key}", "需要有效的 HTTP(S) 链接或已批准的本地资源")

    def asset(value, loc, suffixes):
        path = asset_path(value)
        require(path is not None and Path(path).suffix.lower() in suffixes
                and (root / path).resolve().is_relative_to(root.resolve()) and (root / path).is_file(),
                loc, "需要项目内存在的公开资源文件")

    if not isinstance(data, dict):
        return ["数据根节点须为对象"]
    profile = data.get("profile")
    if not isinstance(profile, dict):
        errors.append("profile 缺少对象")
        profile = {}
    locales(profile, ("name", "role", "headline", "intro", "campus"), "profile")
    require(bool(text(profile.get("email")) and EMAIL.fullmatch(profile["email"])), "profile.email", "邮箱格式不正确")
    platforms = ("orcid", "scholar", "github", "researchgate", "affiliation")
    links(profile, platforms, "profile", required=platforms)
    for field in ("portrait", "web_portrait", "avatar"):
        asset(profile.get(field), f"profile.{field}", {".png", ".jpg", ".webp"})
    cv = profile.get("cv")
    for lang in ("zh", "en"):
        asset(cv.get(lang) if isinstance(cv, dict) else None, f"profile.cv.{lang}", {".pdf"})
    timestamp(data.get("updated"), "updated", ("day",))

    indexed = {}
    for group in COLLECTIONS:
        records = data.get(group)
        if not isinstance(records, list) or not all(isinstance(record, dict) for record in records):
            errors.append(f"{group} 须为对象列表")
            records = []
        indexed[group] = {}
        for i, record in enumerate(records, 1):
            slug = record.get("id")
            if not isinstance(slug, str) or len(slug) > 80 or not ID.fullmatch(slug):
                errors.append(f"{group}[{i}] · ID 需为小写字母、数字和连字符")
            elif slug in indexed[group]:
                errors.append(f"{group} · 重复 ID {slug}")
            else:
                indexed[group][slug] = record

    def refs(values, group, label, optional=False):
        if optional and not values:
            return
        if not isinstance(values, list):
            values = [values]
        for value in values:
            require(isinstance(value, str) and value in indexed[group], label, f"找不到关联条目 {value}")
        require(len({str(value) for value in values}) == len(values), label, "关联 ID 重复")

    def unique(seen, value, loc, name):
        if value:
            require(value not in seen, loc, f"重复{name}，已有 {seen.get(value, '')}")
            seen[value] = loc

    doi_seen, arxiv_seen, papers_seen, news_seen, photo_seen = {}, {}, {}, {}, {}
    for group, records in indexed.items():
        for slug, row in records.items():
            loc = f"{group}/{slug}"
            if group == "papers":
                for key in ("title", "authors", "venue"):
                    require(text(row.get(key)), f"{loc}.{key}", "为必填文本")
                year = row.get("year")
                require(type(year) is int and 1900 <= year <= 2099, loc, "论文年份无效")
                enum(row, "status", ("published", "preprint"), loc)
                enum(row, "type", ("article", "review"), loc)
                require(type(row.get("featured")) is bool, loc, "精选标志应为布尔值")
                require(all(key in row for key in ("doi", "arxiv")), loc, "DOI 与 arXiv 字段须存在，可为空")
                for key, pattern, normalizer, seen in (("doi", DOI, normalize_doi, doi_seen), ("arxiv", ARXIV, normalize_arxiv, arxiv_seen)):
                    value = row.get(key)
                    if value:
                        require(isinstance(value, str) and bool(pattern.fullmatch(value)), f"{loc}.{key}", "标识符格式不正确")
                        if isinstance(value, str):
                            unique(seen, normalizer(value), loc, key)
                relevant = "doi" if row.get("status") == "published" else "arxiv"
                require(text(row.get(relevant)), loc, f"论文状态要求有效的 {relevant}")
                require(isinstance(row.get("topics"), list), loc, "topics 须为专题 ID 列表")
                refs(row.get("topics"), "topics", loc, optional=True)
                if text(row.get("title")):
                    unique(papers_seen, identity(row["title"]), loc, "论文题名")
                aliases = row.get("previous_titles", [])
                require(isinstance(aliases, list) and all(text(alias) for alias in aliases), loc, "历史题名须为有效文本列表")
                if isinstance(aliases, list):
                    for alias in aliases:
                        if text(alias) and papers_seen.get(identity(alias)) != loc:
                            unique(papers_seen, identity(alias), loc, "历史题名")
                locales(row, ("highlight",), loc, optional=True)
                links(row, ("url", "pdf", "source"), loc, required=("url",), local=("pdf",))
                if asset_path(row.get("pdf")):
                    asset(row["pdf"], loc, {".pdf"})
                if row.get("figure"):
                    figure = row["figure"]
                    require(isinstance(figure, dict), loc, "论文图片字段须为对象")
                    if isinstance(figure, dict):
                        asset(figure.get("path"), loc, {".jpg", ".png", ".webp"})
                        locales(figure, ("alt",), loc)
                        require(all(type(figure.get(key)) is int and figure[key] > 0 for key in ("width", "height")), loc, "论文图片宽高无效")
            else:
                if group != "talks" or not text(row.get("title")):
                    locales(row, ("title",), loc)
                if group in {"news", "talks", "albums"}:
                    timestamp(row.get("date"), loc)
                if group in {"projects", "biography"}:
                    timestamp(row.get("start"), loc, ("month",))
                    timestamp(row.get("end"), loc, ("month",), optional=group == "biography")
                    if text(row.get("start")) and text(row.get("end")):
                        require(row["start"] <= row["end"], loc, "结束日期早于开始日期")
            if group == "news":
                enum(row, "type", NEWS_TYPES, loc)
                kind = row.get("type")
                if isinstance(kind, str) and kind in NEWS_TARGETS:
                    refs(row.get("record"), NEWS_TARGETS[kind][1], loc)
                locales(row, ("body",), loc, optional=True)
                links(row, ("source",), loc)
                if bilingual(row.get("title")):
                    for lang in ("zh", "en"):
                        unique(news_seen, (lang, str(row.get("date"))[:7], identity(row["title"][lang])), loc, "新闻")
                refs(row.get("album"), "albums", loc, optional=True)
                require(type(row.get("archived", False)) is bool, loc, "归档字段应为布尔值")
            elif group == "projects":
                locales(row, ("funder",), loc)
                enum(row, "role", PROJECT_ROLES, loc)
                enum(row, "status", PROJECT_STATUSES, loc, optional=True)
                require("number" in row and (row["number"] is None or text(row["number"])), loc, "编号可留空")
                links(row, ("source",), loc)
            elif group == "talks":
                locales(row, ("venue",), loc)
                locales(row, ("event_period",), loc, optional=True)
                enum(row, "kind", TALK_KINDS, loc)
                links(row, ("url", "url_en", "event_source", "institution_link", "materials"), loc, local=("materials",))
                if asset_path(row.get("materials")):
                    asset(row["materials"], loc, {".pdf"})
                refs(row.get("paper"), "papers", loc, optional=True)
                refs(row.get("album"), "albums", loc, optional=True)
            elif group == "biography":
                locales(row, ("university", "unit"), loc)
                locales(row, ("research",), loc, optional=True)
                links(row, ("url",), loc, required=("url",))
            elif group == "topics":
                locales(row, ("body", "summary"), loc)
                words = row.get("keywords")
                require(isinstance(words, dict) and all(isinstance(words.get(lang), list) and all(text(word) for word in words[lang]) for lang in ("zh", "en"))
                        and len(words["zh"]) == len(words["en"]), loc, "研究关键词中英文须逐项配对")
                require(isinstance(row.get("projects"), list), loc, "projects 须为项目 ID 列表")
                refs(row.get("projects"), "projects", loc, optional=True)
            elif group == "albums":
                refs(row.get("talk"), "talks", loc, optional=True)
                photos = row.get("photos")
                require(isinstance(photos, list) and bool(photos) and all(isinstance(photo, dict) for photo in photos), loc, "相册至少需要一张照片")
                for photo in photos if isinstance(photos, list) and all(isinstance(item, dict) for item in photos) else ():
                    locales(photo, ("caption",), loc)
                    old_photo = "number" in photo
                    locales(photo, ("alt",), loc, optional=old_photo)
                    timestamp(photo.get("date"), loc, optional=True)
                    if old_photo:
                        require(type(photo["number"]) is int and 1 <= photo["number"] <= 7, loc, "旧相册照片编号无效")
                    else:
                        require(type(photo.get("width")) is int and photo["width"] > 0, loc, "缩略图宽度无效")
                        require(bool(re.fullmatch(r"[a-f0-9]{64}", str(photo.get("digest", "")))), loc, "导入照片缺少校验值")
                    require(type(photo.get("height")) is int and photo["height"] > 0, loc, "缩略图高度无效")
                    full, thumbnail = photo_paths(photo)
                    asset(full, loc, {".jpg", ".webp", ".png"})
                    asset(thumbnail, loc, {".jpg", ".webp", ".png"})
                    unique(photo_seen, str(full), loc, "照片")
    return errors
