"""Public Chinese design articles. A link roundup is only a directory, never evidence."""
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import unescape
from html.parser import HTMLParser

from .net import fetch

LOG = logging.getLogger(__name__)
PM = "https://www.woshipm.com"
UI = "https://www.uisdc.com"
WEEKLY = "https://www.ftium4.com/"
WECHAT = "https://mp.weixin.qq.com/s/"
TOPIC = re.compile(r"作品集|招聘|求职|面试|面经|设计师|页面|体验|交互|可用性|无障碍|改版|界面|动效|品牌|视觉|创意|设计系统|产品设计|设计复盘|导航|组件|按钮|图标|[Uu][IXix]")
SKIP = re.compile(r"周刊|周报|周榜|资讯|行业动态|送书|课程推荐|限免|免费字体|资源下载|[0-9]个神器|开源工具|免费在线工具|必收|深度实测")
CAREER = re.compile(r"作品集|招聘|求职|面试|面经|设计复盘|案例复盘")
# Credited full-text cross-posts as a supplement when live WeChat pages require login.
# Re-read attribution on each run. Never assume an author or date from the URL.
REPRINTS = (
    "ucd/5405360", "pd/5477580", "ucd/5182448", "pd/4539006", "pd/5447896",
    "ucd/5339657", "ucd/4471051", "pd/5412735", "ucd/5135103", "pd/5679579",
    "pd/5229633", "pd/5253723", "user-research/5029530", "pd/5357841",
)


def _get(url):
    try:
        return fetch(url)
    except Exception as exc:
        LOG.warning("Chinese source unavailable: %s (%s)", url.split("/")[2], type(exc).__name__)
        return ""


def _match(pattern, page):
    match = re.search(pattern, page, re.S | re.I)
    return unescape(re.sub(r"<[^>]*>", "", match.group(1))).strip() if match else ""


def _date(value, day):
    try:
        when = date.fromisoformat(value.replace("/", "-")).isoformat()
        return when if when <= day else None
    except ValueError:
        return None


class _Body(HTMLParser):
    """Read only an article's text, dropping embedded recommendations and navigation."""
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.depth = 0
        self.exclude = 0
        self.parts = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        props = dict(attrs)
        names = (props.get("class") or "").split()
        if tag == "div":
            if not self.depth:
                if not (props.get("id") == "js_content" if self.kind == "wechat" else self.kind in names):
                    return
            self.depth += 1
            if not self.exclude and any(n in names for n in ("tuwen_link", "article--bottomActions", "article-author", "article--copyright")):
                self.exclude = self.depth
        if self.depth and tag in ("p", "li", "h2", "h3", "h4", "br", "section"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            if self.depth == self.exclude:
                self.exclude = 0
            self.depth -= 1
            self.done = not self.depth

    def handle_data(self, data):
        if self.depth and not self.exclude and self.cdata_elem is None:
            self.parts.append(data)

    def extract(self, page):
        self.feed(page)
        self.close()
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(x for x in lines if x and not re.search(
            r"https?://|^本文由|^题图来自|^本文首发|^欢迎关注|^作者[：:]|^公众号[：:]|未经.+转载", x
        ))


def _credit(page):
    # A single explicit original link and a named account/authorization, inside the article.
    tail = page.partition('class="article--content')[2].partition('class="article--bottomActions')[0]
    tail = re.sub(r"</(?:p|div)>|<br\s*/?>", "\n", tail, flags=re.I)
    tail = unescape(re.sub(r"<[^>]*>", "", tail))[-1100:]
    ids = set(re.findall(r"(?:原文链接|原文地址|文章来源|来源)\s*[:：]\s*https://mp\.weixin\.qq\.com/s/([A-Za-z0-9_-]{22})(?![\w-])", tail))
    if len(ids) != 1:
        return None
    author = _match(r"本文由\s*@\s*([^\n<>@]{2,42}?)\s*(?:授权|原创)发布", tail)
    account = _match(r"(?:微信)?公众号\s*[:：]\s*[「《]?([^()（）\n、。，,；;」》]{2,42})", tail)
    if not author or not (account or "原创发布" in tail):
        return None
    return WECHAT + ids.pop(), account or author


def _article(url, page, day):
    alternate = None
    channel = "web"
    if url.startswith(PM + "/"):
        title = _match(r"<title>(.*?)\s*\|\s*人人都是产品经理", page)
        source = _match(r'"author"\s*:\s*"([^"]+)"', page)
        source = "人人都是产品经理" + (" · " + source if source else "")
        published = _match(r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})', page)
        body = _Body("article--content").extract(page)
        credit = _credit(page)
        if credit:
            alternate = url
            url, source = credit
            channel, published = "wechat", ""
    elif url.startswith(UI + "/"):
        title = _match(r'<h1 class="post-title"[^>]*>(.*?)</h1>', page)
        author = _match(r'<span class="meta-item meta-author">.*?<a [^>]*>(.*?)</a>', page)
        source = "优设" + (" · " + author if author else "")
        published = _match(r'class="meta-item meta-time"[^>]*title="(\d{4}-\d{2}-\d{2})', page)
        if not published:
            published = _match(r'class="meta-item meta-time"[^>]*>(\d{4}/\d{2}/\d{2})', page)
        body = _Body("article").extract(page)
    elif url.startswith(WECHAT):
        title = _match(r'<h1[^>]*id="activity-name"[^>]*>(.*?)</h1>', page)
        source = _match(r'<a[^>]*id="js_name"[^>]*>(.*?)</a>', page)
        published = _match(r'id="publish_time"[^>]*>\s*(\d{4}-\d{2}-\d{2})', page)
        body = _Body("wechat").extract(page)
        channel = "wechat"
    else:
        return None
    if not title or len(source) < 2 or len(re.findall(r"[\u4e00-\u9fff]", body)) < 180:
        return None
    if SKIP.search(title) or not TOPIC.search(title + body[:500]):
        return None
    if len(body) > 3000:
        body = body[:2100] + "\n…\n" + body[-890:]
    row = dict(url=url, title=title, source=source[:60].strip(), published=_date(published, day), body=body, channel=channel)
    if alternate:
        row["alternate"] = alternate
    return row


def _links(html, host):
    # Constrain every discovered path before use. No arbitrary hosts, query strings or redirects here.
    path = r"ucd/\d+\.html" if host == PM else r"[A-Za-z0-9_-]+"
    pattern = r'<h2 class="(?:item-title|post-title)"[^>]*>\s*<a [^>]*?href="(' + re.escape(host) + "/" + path + r')"[^>]*>(.*?)</a>'
    candidates = {url: title for url, title in re.findall(pattern, html, re.S)
                  if TOPIC.search(title) and not SKIP.search(title)}
    return sorted(candidates, key=lambda url: not CAREER.search(candidates[url]))


def _weekly(n):
    issues = list(dict.fromkeys(re.findall(r'href="/(ux-weekly-\d+\.html)"', _get(WEEKLY))))
    if not issues:
        return []
    links = []
    for issue in dict.fromkeys([issues[0], issues[n % len(issues)]]):
        for section in re.split(r'<h3\b', _get(WEEKLY + issue))[1:]:
            if TOPIC.search(section[:360]):
                links.extend(WECHAT + slug for slug in re.findall(
                    r'href="https://mp\.weixin\.qq\.com/s/([A-Za-z0-9_-]{22})(?:\?|")', section
                ))
    return list(dict.fromkeys(links))[:2]


def _pick(urls, n):
    if not urls:
        return []
    offset = (n * 3) % len(urls)
    return list(dict.fromkeys(urls[:2] + (urls + urls)[offset:offset+3]))


def _collect_host(host, n, day):
    if host == PM:
        articles = _pick(_links(_get(PM + "/category/ucd"), PM), n)
        # Rotate through older UX articles to discover additional credited originals.
        page = 2 + n % 48
        older = _links(_get(f"{PM}/category/ucd/page/{page}"), PM)
        if older:
            start = (n // 48 * 2) % len(older)
            articles.extend((older + older)[start:start+2])
        articles.extend(PM + "/" + REPRINTS[(n+i) % len(REPRINTS)] + ".html" for i in range(2))
    elif host == UI:
        category = ("tag/%e4%bd%9c%e5%93%81%e9%9b%86", "category/interaction", "category/uiicon", "category/graphic")[n % 4]
        articles = _links(_get(UI + "/archives"), UI)[:2]
        page = 1 + n // 4 % 8
        suffix = "" if page == 1 else f"/page/{page}"
        articles.extend(_pick(_links(_get(UI + "/" + category + suffix), UI), n // 32))
    else:
        articles = _weekly(n)
    results = []
    for url in dict.fromkeys(articles):
        try:
            row = _article(url, _get(url), day)
            if row:
                results.append(row)
        except (ValueError, AssertionError, UnicodeError):
            LOG.warning("Skipped malformed article at %s", host)
    return results


def collect(day: str) -> list[dict]:
    """Fetch independent hosts in parallel, keeping requests to any one host sequential."""
    n = date.fromisoformat(day).toordinal()
    with ThreadPoolExecutor(max_workers=3) as pool:
        batches = pool.map(lambda host: _collect_host(host, n, day), (WEEKLY, PM, UI))
        return list({row["url"]: row for batch in batches for row in batch}.values())
