"""Read original design articles, including full articles syndicated in RSS."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import logging
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from .net import fetch

# Only the four excerpt feeds get follow-up article requests. All other sources
# have to provide substantive text directly, never just a "continue reading" link.
FEEDS = (
    ("UXfolio", "https://blog.uxfol.io/feed/", ""),
    ("Uxcel", "https://uxcel.com/blog/rss.xml", "/blog/"),
    ("UX Design Institute", "https://www.uxdesigninstitute.com/blog/feed/", "/blog/"),
    ("Nielsen Norman Group", "https://www.nngroup.com/feed/rss/", "/articles/"),
    ("Awwwards", "https://www.awwwards.com/blog/feed/", "/"),
    ("Smashing Magazine", "https://www.smashingmagazine.com/feed/", ""),
    ("Creative Bloq", "https://www.creativebloq.com/feeds.xml", ""),
    ("PRINT", "https://www.printmag.com/feed/", ""),
    ("UXPin", "https://www.uxpin.com/studio/feed/", ""),
    ("A List Apart", "https://alistapart.com/main/feed/", ""),
    ("UX Collective", "https://uxdesign.cc/feed/tagged/portfolio", ""),
    ("UX Planet", "https://uxplanet.org/feed/tagged/ux-portfolio", ""),
)
DC = "{http://purl.org/dc/elements/1.1/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
FLAGS = "{https://www.futureplc.com/rss/content-flags}"
EXCLUDE = re.compile(
    r"\b(?:black friday|cyber monday|sponsored|coupon|discount|deals?|giveaway|"
    r"book club|webinar|conference|sales? ending|pre-release|casino|gambling)\b", re.I)
DESIGN = re.compile(
    r"\b(?:UX|UI|user experience|accessibil\w*|interaction|usability|prototyp\w*|"
    r"portfolio\w*|graphic design|design(?:ing|ers?| system)?|research|typograph\w*|"
    r"brand\w*|rebrand\w*|identity|logo\w*|motion|case stud\w+|interview\w*|hiring|"
    r"career\w*|Figma|onboarding|wirefram\w*|interfaces?)\b", re.I)
CAREER = re.compile(r"\b(?:portfolio\w*|interview\w*|hiring|career\w*|case stud\w+|recruit\w*)\b", re.I)


class _Prose(HTMLParser):
    """Capture paragraph text, leaving out page furniture and executable content."""
    skip = {"script", "style", "noscript", "nav", "header", "footer", "form", "aside", "svg", "pre"}
    blocks = {"p", "li", "blockquote", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.in_block = False
        self.text = []
        self.lines = []

    def flush(self):
        line = " ".join("".join(self.text).split())
        if len(line) >= 24 and not re.search(
                r"subscribe to|sign up for|continue reading|join our newsletter|read more at|"
                r"affiliate links|^related articles|was originally published", line, re.I):
            self.lines.append(line)
        self.text.clear()

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.hidden += 1
        if not self.hidden and tag in self.blocks:
            self.flush()
            self.in_block = True

    def handle_endtag(self, tag):
        if tag in self.skip:
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag in self.blocks:
            self.flush()
            self.in_block = False

    def handle_data(self, data):
        if self.in_block and not self.hidden:
            self.text.append(data)


def _body(html, source=""):
    # Isolate the article before parsing paragraphs. Otherwise menu copy and
    # recommendation carousels can be mistaken for even a very short story.
    if source in ("Nielsen Norman Group", "Uxcel", "UX Design Institute"):
        marker = (r'<main\b[^>]*id="single-post"[^>]*>' if source == "UX Design Institute"
                  else r'<div\b[^>]*class="[^"]*\barticle-body\b[^"]*"[^>]*>')
        start = re.search(marker, html, re.I)
        if start:
            html = html[start.end():].split("</article>", 1)[0]
        elif re.search(r'<(?:html|body)\b', html, re.I):
            return ""
    parser = _Prose()
    parser.feed(html)
    parser.close()
    parser.flush()
    return "\n".join(dict.fromkeys(parser.lines))[:3500]


def _published(raw):
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10]).isoformat()
    except ValueError:
        try:
            return parsedate_to_datetime(raw).date().isoformat()
        except (TypeError, ValueError, OverflowError):
            return None


def _link(raw, feed, prefix):
    link = urlsplit(raw.strip())
    expected = urlsplit(feed).hostname
    allowed = {expected}
    if expected == "www.smashingmagazine.com":
        allowed.add("smashingmagazine.com")
    if (link.scheme != "https" or link.netloc not in allowed
            or not link.path.startswith(prefix) or not link.path.strip("/")
            or ".." in link.path or re.search(r"[\\\s\x00-\x1f]|%(?:2e|2f|5c)", link.path, re.I)):
        return None
    return link._replace(query="", fragment="").geturl()


def _read(feed, day, rotation):
    source, index, prefix = feed
    xml = fetch(index)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml, re.I):
        return []
    candidates = {}
    for item in ET.fromstring(xml).findall(".//item")[:120]:
        try:
            url = _link(item.findtext("link") or "", index, prefix)
        except ValueError:
            continue
        title = " ".join(unescape(item.findtext("title") or "").split())
        published = _published(item.findtext("pubDate") or item.findtext(DC + "date"))
        if not url or not title or EXCLUDE.search(title) or (published and published > day):
            continue
        if any(item.findtext(FLAGS + key) == "true" for key in ("isSponsored", "isPaid")):
            continue
        fragment = item.findtext(CONTENT) or item.findtext(DC + "content") or item.findtext("description") or ""
        if source in ("Creative Bloq", "PRINT", "Smashing Magazine", "UXPin", "A List Apart"):
            if not DESIGN.search(title + " " + url.replace("-", " ")):
                continue
        candidates[url] = (title, published, fragment)

    # Keep the newest result plus rotating slots so repeated daily runs can
    # discover articles further back, including portfolio reviews beyond page one.
    queue = sorted(candidates, key=lambda url: candidates[url][1] or "", reverse=True)
    limit = 3 if prefix else 10
    if len(queue) > limit:
        tail = queue[1:]
        start = rotation * (limit - 1) % len(tail)
        queue = queue[:1] + (tail[start:] + tail[:start])[:limit - 1]
    result = []
    for url in queue:
        title, published, fragment = candidates[url]
        try:
            body = _body(fetch(url) if prefix else fragment, source)
        except Exception as exc:
            logging.warning("%s article unavailable (%s)", source, type(exc).__name__)
            continue
        if len(body) < 350:
            continue
        result.append(dict(url=url, title=title, source=source, published=published,
                           channel="web", body=body))
    return result


def collect(day: str) -> list[dict]:
    rotation = date.fromisoformat(day).toordinal()
    feeds = FEEDS + (("UXfolio", f"https://blog.uxfol.io/feed/?paged={2 + rotation % 8}", ""),)

    def read(feed):
        try:
            return _read(feed, day, rotation)
        except Exception as exc:
            logging.warning("%s feed unavailable (%s)", feed[0], type(exc).__name__)
            return []

    with ThreadPoolExecutor(max_workers=4) as pool:
        articles = {row["url"]: row for rows in pool.map(read, feeds) for row in rows}
    return sorted(articles.values(), key=lambda x: (
        (x["published"] or "")[:7], bool(CAREER.search(x["title"])), x["published"] or ""
    ), reverse=True)
