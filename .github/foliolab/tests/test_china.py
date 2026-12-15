import unittest
from unittest.mock import patch

from curator import china


DAY = "2026-12-16"
SOURCE = china.PM + "/ucd/1212.html"
WX = china.WECHAT + "abcdefghijklmnopqrstuvwxyz"[:22]
PARAGRAPH = "<p>设计师对比两个流程，发现用户在切换账号时会丢失草稿。迭代后再次验证了恢复路径。</p>" * 9


def article(credit):
    return (
        '<title>交互设计复盘 | 人人都是产品经理</title>'
        '<script>{"author":"编辑", "datePublished":"2026-10-31T01:02:03"}</script>'
        '<div class="article--content grap"><div>' + PARAGRAPH + credit +
        '</div><div class="article--bottomActions">评论区</div></div>'
    )


class ChineseSources(unittest.TestCase):
    def test_verified_mirror_has_no_borrowed_date(self):
        credit = (
            '<p>作者：小林；公众号：交互研究室</p><p>原文链接：' + WX +
            '</p><p>本文由 @交互研究室 授权发布于人人都是产品经理。</p>'
        )
        row = china._article(SOURCE, article(credit), DAY)
        self.assertEqual(row["channel"], "wechat")
        self.assertEqual(row["source"], "交互研究室")
        self.assertEqual(row["alternate"], SOURCE)
        self.assertEqual(row["url"], WX)
        self.assertIsNone(row["published"])
        self.assertNotIn("评论区", row["body"])
        self.assertNotIn("https://", row["body"])

    def test_uncertain_attribution_keeps_web_url(self):
        for credit in ("", '<p>推荐阅读：' + WX + '</p>', '<p>原文链接：' + WX + '</p>'):
            row = china._article(SOURCE, article(credit), DAY)
            self.assertEqual(row["channel"], "web")
            self.assertEqual(row["published"], "2026-10-31")
            self.assertEqual(row["url"], SOURCE)

    def test_wechat_requires_real_text_and_author(self):
        self.assertIsNone(china._article(WX, "<h1>环境异常，请验证</h1>", DAY))
        header = '<h1 id="activity-name">交互设计</h1><a id="js_name">产品实验室</a>'
        self.assertIsNone(china._article(WX, header + '<div id="js_content">短预告</div>', DAY))
        row = china._article(WX, header + '<div id="js_content">' + PARAGRAPH + '</div>', DAY)
        self.assertEqual(row["source"], "产品实验室")
        self.assertEqual(row["url"], WX)

    def test_uisdc_ignores_embedded_upsells(self):
        html = (
            '<h1 class="post-title">产品设计思考</h1>'
            '<span class="meta-item meta-time" title="2026-12-11 07:12:02">5天前</span>'
            '<div class="article"><div class="tuwen_link">无关文章</div>'
            '<script>不收录脚本</script>' + PARAGRAPH + '</div>'
        )
        row = china._article(china.UI + "/a", html, DAY)
        self.assertEqual(row["published"], "2026-12-11")
        self.assertNotIn("无关文章", row["body"])
        self.assertNotIn("不收录脚本", row["body"])

    @patch("curator.china.fetch")
    def test_bounded_collection_survives_unavailable_sites(self, fetch):
        def reply(url):
            if url == china.PM + "/category/ucd":
                return ''.join(
                    '<h2 class="post-title"><a href="' + link + '">作品集</a></h2>'
                    for link in (SOURCE, SOURCE, "https://invalid.example/path", SOURCE + "?token=123")
                )
            if url == SOURCE:
                return article("")
            raise TimeoutError()

        fetch.side_effect = reply
        with self.assertLogs("curator.china", level="WARNING"):
            rows = china.collect(DAY)
        self.assertEqual([x["url"] for x in rows], [SOURCE])
        self.assertNotIn("invalid.example", str(fetch.call_args_list))
        self.assertNotIn("token=", str(fetch.call_args_list))
        self.assertLess(len(fetch.call_args_list), 25)
