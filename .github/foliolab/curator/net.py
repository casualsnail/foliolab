"""Bounded public fetches. Never forward credentials to a discovered link."""
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
import gzip
import io
import re
import socket
import ipaddress

HOSTS = frozenset("""
www.woshipm.com www.uisdc.com www.ftium4.com mp.weixin.qq.com www.zcool.com.cn
www.youtube.com itunes.apple.com podcasts.apple.com www.xiaoyuzhoufm.com
blog.uxfol.io uxcel.com www.smashingmagazine.com smashingmagazine.com
www.creativebloq.com www.nngroup.com www.awwwards.com www.printmag.com www.uxpin.com
www.uxdesigninstitute.com uxdesign.cc uxplanet.org alistapart.com
api.github.com github.com www.bing.com www.nowcoder.com www.codebuddy.cn
www.workbuddy.cn job.xiaohongshu.com www.xiaohongshu.com www.douyin.com
jingxuan.douyin.com design.google newsroom.spotify.com www.pentagram.com
vucko.co www.careerstrategylab.com www.figma.com www.itsnicethat.com
""".split())
LIMIT = 5 * 1024 * 1024


def trusted(url):
    if not isinstance(url, str) or len(url) > 1600 or re.search(r'[\s\\<>\x00-\x1f]', url):
        return False
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.netloc in HOSTS
    except ValueError:
        return False


def check(url):
    if not trusted(url):
        raise ValueError("Unexpected origin")
    for info in socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("Not a public address")


class PublicRedirect(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    check(url)
    request = Request(url, headers={"User-Agent": "FolioLab/1.0 (+https://github.com/casualsnail/foliolab)",
                                    "Accept": "*/*", "Accept-Encoding": "gzip"})
    with build_opener(PublicRedirect()).open(request, timeout=9) as response:
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Oversized response")
        if response.headers.get("Content-Encoding") == "gzip":
            raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Oversized payload")
        return raw.decode("utf-8-sig", errors="replace")
