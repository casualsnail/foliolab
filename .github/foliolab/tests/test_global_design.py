from unittest import TestCase
from unittest.mock import patch

from curator import global_design as design


def feed(*entries):
    return ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>'
            + ''.join(entries) + '</channel></rss>')


def entry(url, when="Fri, 11 Dec 2026 18:00:00 +0000", text="", title="Design portfolio"):
    return (f'<item><title>{title}</title><link>{url}</link>'
            f'<pubDate>{when}</pubDate><content:encoded><![CDATA[{text}]]>'
            '</content:encoded></item>')


ARTICLE = ('<nav><p>Navigation should not be treated as content.</p></nav>'
           '<script><p>This is not an article.</p></script>'
           + ''.join(f'<p>Example {i}: we changed the <strong>menu</strong> after a second '
                     'round of usability tests with actual reviewers.</p>' for i in range(50)))


class GlobalDesignTest(TestCase):
    @patch.object(design, "fetch")
    def test_full_feed_dedup_dates_and_visible_body(self, fetch):
        url = "https://blog.uxfol.io/design-portfolio/"
        fetch.return_value = feed(
            entry(url + "?utm_source=feed", text=ARTICLE), entry(url, text=ARTICLE),
            entry(url + "upcoming", "2027-01-01", ARTICLE),
            entry(url + "short", text="<p>Read the rest on Medium</p>"),
            entry(url + "ad", text=ARTICLE, title="Black Friday Deals"))
        rows = design._read(("UXfolio", "https://blog.uxfol.io/feed/", ""), "2026-12-15", 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], url)
        self.assertEqual(rows[0]["published"], "2026-12-11")
        self.assertIn("the menu after", rows[0]["body"])
        self.assertNotIn("Navigation", rows[0]["body"])
        self.assertNotIn("This is not", rows[0]["body"])
        self.assertEqual(len(rows[0]["body"]), 3500)
        fetch.assert_called_once()

    @patch.object(design, "fetch")
    def test_only_follow_expected_article_domains_and_paths(self, fetch):
        index = "https://uxcel.com/blog/rss.xml"
        url = "https://uxcel.com/blog/evidence"
        xml = feed(*(entry(s) for s in [
            "http://uxcel.com/blog/post", "https://uxcel.com@other.org/blog/post",
            "https://uxcel.com/blog/../account", "https://uxcel.com/blog/%2e%2E/admin",
            "https://other.org/blog/post", "https://uxcel.com/account", url + "#examples"]))
        fetch.side_effect = {index: xml, url: ARTICLE}.__getitem__
        rows = design._read(("Uxcel", index, "/blog/"), "2026-12-15", 0)
        self.assertEqual([url], [r["url"] for r in rows])
        self.assertIsNone(design._published("unknown"))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [index, url])

    @patch.object(design, "fetch")
    def test_source_outages_do_not_cancel_others(self, fetch):
        def reply(url):
            if "uxfol.io/feed" in url:
                return feed(entry("https://blog.uxfol.io/portfolio/", text=ARTICLE))
            if "uxcel.com" in url:
                return "<!DOCTYPE data><rss/>"
            if "printmag" in url:
                return "<malformed>"
            raise TimeoutError()
        fetch.side_effect = reply
        with self.assertLogs(level="WARNING"):
            rows = design.collect("2026-12-15")
        self.assertEqual([r["source"] for r in rows], ["UXfolio"])

    @patch.object(design, "fetch")
    def test_sample_rotation_is_bounded_and_preserves_latest(self, fetch):
        base = "https://uxcel.com/blog/"
        index = base + "rss.xml"
        xml = feed(*(entry(base + str(i), f"2026-12-{i:02d}") for i in range(1, 10)))
        fetch.side_effect = lambda url: xml if url == index else ARTICLE
        a, b = [design._read(("Uxcel", index, "/blog/"), "2026-12-15", n) for n in (0, 1)]
        self.assertEqual(len(a), 3)
        self.assertEqual(a[0]["published"], "2026-12-09")
        self.assertEqual(a[0], b[0])
        self.assertNotEqual(a[1], b[1])
        self.assertEqual(fetch.call_count, 8)

    def test_article_pages_skip_site_navigation_and_blocked_pages(self):
        banner = "<p>This promotional text does not belong to the article.</p>" * 10
        for site, marker in [("UX Design Institute", '<main id="single-post">'),
                             ("Uxcel", '<div class="article-body w-richtext">'),
                             ("Nielsen Norman Group", '<div class="article-body">')]:
            page = "<html>" + banner + marker + ARTICLE + "</article></html>"
            self.assertTrue(design._body(page, site).startswith("Example 0"))
            self.assertFalse(design._body("<html>" + banner + "</html>", site))
