"""Look up public source pages. Search snippets are never used as editorial evidence."""
import json
import re
import logging
from html import unescape
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import quote, urlsplit, urlunsplit

from .net import fetch, trusted
from .global_design import _body

QUERIES = {
    "小红书": ("site:xiaohongshu.com 体验设计师 面试 作品集", ("www.xiaohongshu.com","job.xiaohongshu.com")),
    "抖音": ("site:jingxuan.douyin.com 设计师 面试 作品集 复盘", ("jingxuan.douyin.com","www.douyin.com")),
    "WorkBuddy": ("site:codebuddy.cn WorkBuddy 设计 作品集 求职 面试", ("www.codebuddy.cn","www.workbuddy.cn")),
    "牛客": ("site:nowcoder.com/discuss 设计师 交互 体验 面经 作品集", ("www.nowcoder.com",)),
    "Google Design": ("site:design.google/library product design case study UX", ("design.google",)),
    "Pentagram": ("site:pentagram.com/work brand design identity typography", ("www.pentagram.com",)),
    "Spotify": ("site:newsroom.spotify.com product design experience", ("newsroom.spotify.com",)),
}
# Supplemental public originals. Re-read on every selection and skip if already used.
START = {
 "https://www.nowcoder.com/discuss/472893567283789824": "牛客 · 个人面经",
 "https://www.workbuddy.cn/docs/workbuddy/Create-Task": "WorkBuddy",
 "https://job.xiaohongshu.com/campus/position/21089": "小红书校园招聘",
 "https://jingxuan.douyin.com/m/video/7717002195295554870": "抖音精选",
 "https://design.google/library/gemini-ai-visual-design": "Google Design",
 "https://www.pentagram.com/work/bfi-london-film-festival": "Pentagram",
 "https://vucko.co/work/etsy-motion-identity": "Vucko",
 "https://vucko.co/work/wrapped2026": "Vucko",
 "https://uxcel.com/blog/ux-portfolio-review-red-flags-green-flags": "Uxcel",
}


def _search(pair):
    source, (query, hosts) = pair
    try:
        xml = fetch("https://www.bing.com/search?format=rss&count=8&q=" + quote(query))
        if re.search(r"<!\s*(DOCTYPE|ENTITY)", xml, re.I):
            return []
        results = []
        for item in ET.fromstring(xml).findall(".//item"):
            url = item.findtext("link", "")
            if not trusted(url):
                continue
            u = urlsplit(url)
            if u.hostname not in hosts or len(u.path) < 10 or "search" in u.path:
                continue
            results.append((urlunsplit(u._replace(query="",fragment="")), source))
        return results[:3]
    except Exception:
        return []


def _page(pair):
    url, source = pair
    try:
        page = fetch(url)
        title = re.search(r"<title[^>]*>([^<]+)</title>",page,re.I)
        if not title:
            return None
        title = unescape(" ".join(title[1].split()))
        body = _body(page)
        if len(body) < 260 or re.search(r"安全验证|验证码|access denied|please enable javascript", title, re.I):
            return None
        if source.startswith("抖音") and not re.search(r"视频文稿|视频字幕",body):
            return None
        when = re.search(r'"(?:datePublished|publish_at)"\s*:\s*"(\d{4}-\d\d-\d\d)',page)
        published = date.fromisoformat(when[1]).isoformat() if when else None
        return dict(url=url, source=source, title=title, body=body[:3200], published=published, channel="web")
    except Exception:
        return None


def _github(day):
    topics = ['"design interview" UX','"portfolio review" design','"product design" interview',
              '"UX portfolio" case study','"design critique" designer']
    query = topics[date.fromisoformat(day).toordinal() % len(topics)]
    try:
        data = json.loads(fetch("https://api.github.com/search/repositories?per_page=5&q=" + quote(query+" stars:>1")))
    except Exception:
        return []
    found = []
    for item in data.get("items", [])[:4]:
        name = item.get("full_name","")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", name, re.ASCII) or item.get("fork"):
            continue
        try:
            import base64
            doc = json.loads(fetch("https://api.github.com/repos/"+name+"/readme"))
            body = base64.b64decode(doc["content"]).decode("utf-8",errors="replace")
            body = re.sub(r"(?s)~~~.*?~~~|\x60\x60\x60.*?\x60\x60\x60|https?://\S+", "", body)
            if len(body)<500 or re.search(r"npm install|pip install|curl -|sudo ",body,re.I):
                continue
            found.append(dict(url="https://github.com/"+name, source="GitHub · "+name.split("/")[0],
                              title=name+" "+(item.get("description") or ""), body=body[:3000],
                              published=None,channel="web"))
        except Exception:
            continue
    return found


def _index(spec):
    host, path, prefix, label, rotation = spec
    try:
        xml = fetch("https://" + host + "/" + path)
        urls = [u for u in re.findall(r'<loc>([^<>]+)</loc>', xml)
                if trusted(u) and u.startswith("https://" + host + prefix)]
        if not urls:
            return {}
        if host == 'design.google':
            urls.reverse()
        start = (rotation * 2) % len(urls)
        return {u:label for u in urls[:1]+(urls+urls)[start:start+2]}
    except Exception:
        return {}


def collect(day):
    n = date.fromisoformat(day).toordinal()
    with ThreadPoolExecutor(4) as pool:
        gh = pool.submit(_github,day)
        listed = {url: label for pairs in pool.map(_search, QUERIES.items()) for url,label in pairs}
        logging.info("Search returned %d direct links from %d public queries",len(listed),len(QUERIES))
        indices = [("design.google", "sitemap.xml", "/library/", "Google Design", n),
                   ("www.pentagram.com", "sitemap_work.xml", "/work/", "Pentagram", n)]
        for matched in pool.map(_index,indices):
            listed.update(matched)
        pages = [row for row in pool.map(_page, {**START,**listed}.items()) if row]
        return gh.result() + pages
