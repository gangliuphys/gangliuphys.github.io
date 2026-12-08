"""Verify or back up the public artifact. Never writes to GitHub."""

import argparse
import hashlib
import json
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "site"))
from content_model import LEGACY_ASSETS, content_digest, public_assets, validate

ORIGIN = "https://gangliuphys.github.io"
LEGACY = "a9fc22f0286fdfc1844d431a0e93041d1ba5dfa6"
ROUTES = ("", "news", "research", "publications", "projects", "biography", "talks", "gallery", "contact")


class Page(HTMLParser):
    def __init__(self, location):
        super().__init__(convert_charrefs=True)
        self.location = location
        self.ids = set()
        self.urls = []
        self.metadata = {}
        self.duplicates = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for attr in ("href", "src", "data-image-fallback"):
            if attrs.get(attr):
                self.urls.append(attrs[attr])
        self.urls.extend(candidate.split()[0] for candidate in (attrs.get("srcset") or "").split(",") if candidate.strip())
        if attrs.get("id"):
            if attrs["id"] in self.ids:
                self.duplicates.append(attrs["id"])
            self.ids.add(attrs["id"])
        if tag == "link" and attrs.get("rel") in ("alternate", "canonical"):
            self.metadata[attrs.get("hreflang", attrs["rel"])] = attrs.get("href")
        if tag == "html":
            self.metadata["lang"] = attrs.get("lang")
        if tag == "meta":
            self.metadata[attrs.get("name") or attrs.get("property")] = attrs.get("content")


def file_manifest(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


def inspect_artifact(root, data, revision):
    issues = []
    expected = set(public_assets(data)) | {".nojekyll", "robots.txt", "sitemap.xml", "version.json", "index.html"}
    expected.update("assets/site/" + filename for filename in ("site.js", "style.css", "search-zh.js", "search-en.js"))
    expected.update(f'assets/site/bib/{paper["id"]}.bib' for paper in data["papers"])
    pages = {"index.html": "/zh/"}
    routes = ROUTES + tuple("research/" + topic["id"] for topic in data["topics"])
    for design in ("", "b/"):
        for lang in ("zh", "en"):
            for route in routes:
                suffix = route + "/" if route else ""
                pages[f"{design}{lang}/{suffix}index.html"] = f"/{lang}/{suffix}"
    expected.update(pages)
    for path in root.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            issues.append(f"发布产物包含链接或越界目录 · {path}")
    current = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    for path in sorted(current - expected):
        issues.append(f"未在公开允许列表 · {path}")
    for path in sorted(expected - current):
        issues.append(f"缺少发布文件 · {path}")
    if issues:
        return issues, 0, 0
    try:
        version = json.loads((root / "version.json").read_text(encoding="utf-8"))
        if version["content_sha256"] != revision:
            issues.append("产物与当前内容数据不一致，请重新生成")
    except (OSError, ValueError, KeyError):
        issues.append("版本标识无法读取")
    parsed = {}
    for filename, canonical in pages.items():
        html = Page(filename)
        html.feed((root / filename).read_text(encoding="utf-8"))
        parsed[filename] = html
        first, _, suffix = canonical.removeprefix("/").partition("/")
        required = {
            "lang": "zh-CN" if first == "zh" else "en",
            "canonical": ORIGIN + canonical,
            "zh-CN": f"{ORIGIN}/zh/{suffix}",
            "en": f"{ORIGIN}/en/{suffix}",
            "x-default": f"{ORIGIN}/zh/{suffix}",
            "og:url": ORIGIN + canonical,
        }
        for key, value in required.items():
            if html.metadata.get(key) != value:
                issues.append(f"{filename} · {key} 不正确")
        if html.duplicates or "noindex" in (html.metadata.get("robots") or "").lower() or not html.metadata.get("description"):
            issues.append(f"{filename} · 重复锚点、索引或描述检查未通过")
    checked = set()
    for filename, html in parsed.items():
        for value in html.urls:
            target = urlsplit(value)
            if target.scheme or target.netloc:
                continue
            path = unquote(target.path)
            resolved = ((root / path.lstrip("/")) if path.startswith("/") else (root / filename).parent / path).resolve() if path else root / filename
            if resolved.is_dir():
                resolved /= "index.html"
            if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
                issues.append(f"{filename} · 链接/资源不存在 {value}")
            elif target.fragment:
                key = resolved.relative_to(root).as_posix()
                if key in parsed and target.fragment not in parsed[key].ids:
                    issues.append(f"{filename} · 锚点不存在 {value}")
                checked.add((key, target.fragment))
    legacy = {"top", "news", "research", "publications", "pubsModal", "pubsAll", "projects", "education", "experience", "gallery"}
    if not legacy <= parsed["index.html"].ids:
        issues.append("根地址缺少旧站锚点")
    sitemap = {node.text for node in ElementTree.parse(root / "sitemap.xml").findall(".//{*}loc")}
    if sitemap != {ORIGIN + url for url in pages.values()}:
        issues.append("站点地图应仅包含 A 版各语言 canonical")
    robots = (root / "robots.txt").read_text(encoding="utf-8")
    if f"Sitemap: {ORIGIN}/sitemap.xml" not in robots or "Disallow: /" in robots:
        issues.append("robots.txt 配置不正确")
    for relative in public_assets(data):
        if (root / relative).read_bytes() != (REPO / relative).read_bytes():
            issues.append(f"公开资产与审核来源不一致 · {relative}")
    return issues, len(pages), len(checked)


def check(root):
    raw = (REPO / "site/content.json").read_bytes()
    data = json.loads(raw)
    errors = validate(data)
    if errors:
        raise ValueError("\n".join(errors))
    errors, pages, anchors = inspect_artifact(root.resolve(), data, content_digest(data))
    if errors:
        raise ValueError("\n".join(errors))
    return f"检查通过 · {pages} 个 HTML 页面 · {anchors} 个链接锚点 · {len(file_manifest(root))} 个公开文件"


def legacy_snapshot(output):
    if output.exists():
        raise ValueError("旧站备份目录已存在，请使用一个新目录")
    root_names = {".nojekyll", "robots.txt", "sitemap.xml", "index.html"}
    listing = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", LEGACY], cwd=REPO, text=True, encoding="utf-8")
    approved = sorted((root_names | LEGACY_ASSETS) & set(listing.splitlines()))
    if not root_names <= set(approved):
        raise ValueError("旧基线缺少根站点文件")
    for name in approved:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "show", f"{LEGACY}:{name}"], cwd=REPO))
    return f"旧站 {LEGACY[:7]} · {len(approved)} 个公开文件"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "legacy-backup"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "check":
            print(check(args.output or REPO / "dist"))
        else:
            if not args.output:
                parser.error("备份需要指定新的 --output 目录")
            print(legacy_snapshot(args.output.resolve()))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
