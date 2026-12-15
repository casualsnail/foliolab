"""Read fixed public YouTube Atom feeds and Apple Podcasts episode metadata."""

import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qs, urlsplit

from .net import fetch


CHANNELS = (
    "UC1GOMuB05rqFSmt1VVI9f3A",  # Sneak Peek
    "UCxM6G42vmI752f60od3Gypw",  # Sarah Doody
    "UC2oCugzU6W8-h95W7eBTUEg",  # NNgroup
    "UC-b3c7kxa5vU-bnmaROgvog",  # The Futur
    "UCQsVmhSa4X-G3lHlUtejzLA",  # Figma
    "UCZJkZy008cQjqkJeKpJu8tA",  # Mizko
    "UCN7dywl5wDxTu1RM3eJ_h9Q",  # Flux Academy
)
# Apple IDs, grouped by storefront. No URLs from descriptions are fetched.
PODCASTS = {
    "cn": ("1666261850", "1099551615", "1053786200", "1762270341", "1675733901"),
    "tw": ("1696246880", "1791279799"),
    "us": ("1676567125", "1870344400"),
}
CHAPTER = re.compile(r"(?<!\d)(?:\d{1,2}:)?\d{1,2}:[0-5]\d(?!\d)")
EPISODE = re.compile(r"^(?:(?:vol|ep|no)\.?\s*|№\s*|#|第)?\d{1,4}(?:期|集)?(?=[.:：· |｜、\u4e00-\u9fff])", re.I)
TOPIC = re.compile(
    r"求职|求職|招聘|面试|面試|作品集|设计|設計|用户|使用者|交互|介面|品牌|原型|创意|創意|视觉|視覺|"
    r"\b(?:ui|ux|design\w*|prototype\w*|prototyping|brand\w*|portfolio\w*|interview\w*|"
    r"usability|accessib\w*|interaction\w*|user research|user experience|case stud\w*)\b", re.I)


def _text(raw):
    """Keep actual show notes and chapters, drop markup, promotions and URLs."""
    value = re.sub(r"<[^>]+>", "\n", html.unescape(raw or ""))
    lines = []
    for line in value.splitlines():
        line = " ".join(line.split())
        if not line or re.match(r"^(?:[🔓🧠🤝🫶✂🙏]|subscribe|follow me|sponsor|广告|加入社群|_{4,}|#\w+ )", line, re.I):
            continue
        if re.search(r"https?://|www\.", line, re.I) and len(line) < 150 and not CHAPTER.search(line):
            continue
        line = re.sub(r"(?:https?://|www\.)\S+|\S+@\S+", "", line, flags=re.I)
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines)[:3000]


def _candidate(channel, url, source, title, body, published):
    body = _text(body)
    title = " ".join((title or "").split())
    source = " ".join((source or "").split())[:60].strip()
    # Reject teasers without enough material for a grounded summary.
    if not title or not source or len(body) < 110 or (len(body) < 230 and len(CHAPTER.findall(body)) < 3):
        return None
    if not TOPIC.search(title + " " + body[:700]):
        return None
    if re.search(r"discount code|use code |coupon|sponsored by|web hosting|限时优惠|优惠码|#ad\b", title + " " + body, re.I):
        return None
    try:
        published = date.fromisoformat((published or "")[:10]).isoformat()
    except ValueError:
        published = None
    return dict(channel=channel, url=url, title=title, source=source, body=body, published=published)


def _videos(channel_id):
    raw = fetch("https://www.youtube.com/feeds/videos.xml?channel_id=" + channel_id)
    if re.search(r"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("Unexpected XML declaration")
    root = ET.fromstring(raw)
    source = root.findtext("{*}title")
    if not source:
        return
    for entry in root.findall("{*}entry"):
        video = entry.findtext("{*}videoId", "")
        if entry.findtext("{*}channelId") != channel_id or not re.fullmatch(r"[\w-]{11}", video, re.ASCII):
            continue
        title = entry.findtext("{*}title", "")
        if re.search(r"#(?:shorts|reels|ux|uxdesign|productdesign)\b", title, re.I):
            continue
        yield _candidate(
            "youtube", "https://www.youtube.com/watch?v=" + video, "YouTube · " + source,
            title, entry.findtext("{*}group/{*}description"), entry.findtext("{*}published"),
        )


def _episode_url(episode, show):
    # The official Xiaoyuzhou feed uses its 24-character episode ID as GUID.
    guid = episode.get("episodeGuid", "")
    if (episode.get("feedUrl") or "").startswith("https://feed.xyzfm.space/") and re.fullmatch(r"[a-f0-9]{24}", guid or ""):
        return "https://www.xiaoyuzhoufm.com/episode/" + guid
    original = urlsplit(episode.get("trackViewUrl") or "")
    track = str(episode.get("trackId", ""))
    if (original.netloc == "podcasts.apple.com" and original.scheme == "https"
            and re.fullmatch(r"/[a-z]{2}/podcast/(?:[\w.%-]+/)?id" + show, original.path)
            and re.fullmatch(r"[0-9]+", track)
            and parse_qs(original.query).get("i") == [track]):
        url = "https://podcasts.apple.com" + original.path + "?i=" + track
        if len(url) <= 480:
            return url
    return None


def _episodes(region):
    shows = PODCASTS[region]
    url = ("https://itunes.apple.com/lookup?id=" + ",".join(shows)
           + "&entity=podcastEpisode&limit=20&country=" + region)
    for episode in json.loads(fetch(url))["results"]:
        show = str(episode.get("collectionId", ""))
        if episode.get("kind") != "podcast-episode" or show not in shows:
            continue
        direct = _episode_url(episode, show)
        if not direct:
            continue
        title = episode.get("trackName") or ""
        name = re.split(r" \| |—", episode.get("collectionName") or "")[0]
        if not name:
            continue
        number = EPISODE.match(title)
        label = number.group() if number else title[:22]
        source = name[:max(1, 57 - len(label))] + " · " + label
        yield _candidate("podcast", direct, source, title, episode.get("description"), episode.get("releaseDate"))


def _read(feed):
    reader, key = feed
    result = []
    try:
        for row in reader(key):
            if row:
                result.append(row)
    except Exception as exc:
        # A failed source must not prevent the independent feeds from loading.
        logging.warning("Media feed %s failed (%s)", key, type(exc).__name__)
    return result


def collect(day: str) -> list[dict]:
    date.fromisoformat(day)
    feeds = [(_videos, key) for key in CHANNELS] + [(_episodes, key) for key in PODCASTS]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [row for group in pool.map(_read, feeds) for row in group
                if not row["published"] or row["published"] <= day]
    rows.sort(key=lambda row: row["published"] or "", reverse=True)
    seen = set()
    result = []
    for row in rows:
        # The same conversation often appears in a numbered podcast and an
        # unnumbered YouTube upload. Strip the episode number before comparing.
        title = re.sub(r"[\W_]", "", EPISODE.sub("", row["title"]).casefold())
        keys = (row["url"], title, row["body"].casefold())
        if seen.isdisjoint(keys):
            result.append(row)
            seen.update(keys)
    return result
