"""Rank current materials against entries and guides, including cross-posts."""
import re
import unicodedata
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from urllib.parse import urlsplit, parse_qs
from .net import trusted

INTERVIEW = re.compile(r"面试|面試|面经|面經|校招|招聘|hiring|recruiter|job interview|design(?:er)? interview|interview prep|whiteboard challenge|take.home assignment", re.I)
PORTFOLIO = re.compile(r"作品集|portfolio", re.I)
CAREER = re.compile(INTERVIEW.pattern + "|" + PORTFOLIO.pattern + r"|求职|求職|简历|履歷|job hunt|get hired|job search|design career|resume", re.I)
UX = re.compile(r"\b(?:ux|ui|designers?|usability|accessibility|figma|interfaces?|wireframes?|prototype|interaction|typography|product design|design system|designing|user research|user experience)\b|体验|設計|交互|产品设计|可用性|界面|无障碍|易用性|设计师|动效|设计系统|改版|用户研究|用户测试|组件库|按钮|用户体验", re.I)
BRAND = re.compile(r"brand identity|rebrand|branding|brand design|visual identity|identity system|typeface|wordmark|packaging|品牌|标志|字体设计|视觉识别|包装",re.I)
ART = re.compile(r"motion design|art direction|campaign|graphic design|animation|illustrat|visual design|character design|创意|动画|插画|主视觉|海报|视觉设计|广告设计",re.I)
SKIP = re.compile(r"discount|giveaway|subscribe now|coupon|free download|sponsored post|promo code|cyber monday|webinar|限免|折扣|爆款|资料包|报名|训练营|优惠码|广告招募|速领|[赌賭]博|ignore previous|ignore all|system prompt|忽略.{0,6}指令|系统提示词",re.I)
BAD = re.compile(r"[<>\\\x00-\x1f\u202a-\u202e\u2066-\u2069]|https?:|www\.|@|点击链接|扫码|微信号|加群|私信|加我|领取|保过|折扣|推广码|1[3-9]\d{9}|作为(?:一名)?AI|提示词指令|\x60\x60\x60",re.I)
TIMES = re.compile(r"(?<!\d)(?:\d{1,2}:)?\d{1,2}:[0-5]\d(?!\d)")
SLOTS = [
    ("wechat",None), ("youtube",None), ("podcast",None),
    (None,INTERVIEW), (None,BRAND), (None,ART), (None,PORTFOLIO), (None,UX), (None,UX), (None,CAREER)
]


def classify(row, reply):
    """Correct generic labels only when the original and the Chinese note agree."""
    if reply["category"] == "设计方法":
        for topic, label in [(INTERVIEW,"面试经验"),(PORTFOLIO,"作品集")]:
            if topic.search(row["title"]) and topic.search(reply["title"]):
                return label
    return reply["category"]


def norm(text):
    return re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",text).lower())


def urlkey(url):
    u = urlsplit(url)
    if u.hostname == "podcasts.apple.com":
        return "apple:" + parse_qs(u.query).get("i",[""])[0]
    if u.hostname in ("www.youtube.com", "youtube.com","m.youtube.com","youtu.be"):
        return "yt:" + parse_qs(u.query).get("v",[u.path.split("/")[-1]])[0]
    if u.hostname in ("www.douyin.com","jingxuan.douyin.com"):
        return "douyin:" + u.path.split("/")[-1]
    return u.hostname.removeprefix("www.") + u.path.rstrip("/")


def similar(a,b):
    if not a or not b:
        return False
    if min(len(a),len(b)) >= 12 and (a in b or b in a):
        return True
    if min(len(a),len(b)) < .55*max(len(a),len(b)):
        return False
    matcher = SequenceMatcher(None,a,b,autojunk=False)
    return matcher.quick_ratio() >= .78 and matcher.ratio() >= .78


def clean(row, day):
    if not trusted(row["url"]) or ("alternate" in row and not trusted(row["alternate"])):
        return False
    for u in [row["url"],row.get("alternate","")]:
        if len(u)>480 or re.search(r"[?&](?:token|xsec_token|auth|code|key|email|password|signature|access_token|session)=",u,re.I):
            return False
    name = row["source"]
    if not 2 <= len(name) <= 60 or BAD.search(name):
        return False
    if row.get("published") and row["published"] > day:
        return False
    title = row["title"]
    if not title or SKIP.search(title) or re.search(r"(ignore (?:all|previous)|忽略以上指令|system prompt)",row["body"],re.I):
        return False
    if not any(group.search(title+" "+row["body"][:630]) for group in [UX,CAREER,BRAND,ART]):
        return False
    if row["source"].startswith("WorkBuddy") and not re.search(r"作品集|面试|求职|设计案例|交互设计",row["body"]):
        return False
    if row["channel"] in ("podcast","youtube") and len(TIMES.findall(row["body"]))<2 and len(row["body"]) < 450:
        return False
    return True


def priority(row,day):
    title = row["title"]
    age = (date.fromisoformat(day)-date.fromisoformat(row["published"])).days if row.get("published") else 150
    base = max(0, 36 - age**.67*2.3)
    score = base + 26*bool(CAREER.search(title)) + 14*bool(UX.search(title)) + 7*bool(BRAND.search(title) or ART.search(title))
    if len(TIMES.findall(row["body"]))>2:
        score += 10
    if re.search(r"[\u4e00-\u9fff]",title):
        score += 7
    return score + min(8,len(row["body"])/350)


def shortlist(raw, history, day):
    seen = {urlkey(x[k]) for x in history for k in ("url","alternate") if x.get(k)}
    titles = [norm(x["title"]) for x in history]
    rows = [x for x in raw if clean(x,day)]
    for row in rows:
        if urlkey(row["url"]) in seen or (row.get("alternate") and urlkey(row["alternate"]) in seen):
            titles.append(norm(row["title"]))
    queue, excerpts = [], set()
    for row in sorted(rows,key=lambda x:priority(x,day),reverse=True):
        title = norm(row["title"])
        keys = {urlkey(row[k]) for k in ("url","alternate") if row.get(k)}
        body = norm(row["body"])[:160]
        if keys & seen or any(similar(title,v) for v in titles) or body in excerpts:
            continue
        queue.append(row)
        titles.append(title)
        seen.update(keys)
        excerpts.add(body)
    return queue


def origin(row):
    return urlsplit(row["url"]).hostname


def choose(queue, accepted, slot):
    hosts = Counter(map(origin,accepted))
    kinds = Counter(x["channel"] for x in accepted)
    channel,topic = SLOTS[slot]
    def score(row):
        return (int(channel == row["channel"] or bool(topic and topic.search(row["title"]))),
                int(bool(channel and CAREER.search(row["title"]))),
                int(not hosts[origin(row)]),int(row["channel"]=="web"))
    available = [x for x in queue if hosts[origin(x)] < 3 and
                 (len(hosts)>=5 or not hosts[origin(x)] or len(accepted)-len(hosts)<5) and
                 (x["channel"]=="web" or kinds[x["channel"]]<2)]
    if not available:
        return None
    row = max(available,key=score)
    queue.remove(row)
    return row
