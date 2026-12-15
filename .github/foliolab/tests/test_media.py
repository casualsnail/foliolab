import json
import unittest
from unittest.mock import patch

from curator import media


SHOW = "1666261850"
GUID = "6b18bb4e8b841ef58e5bd7be"
NOTES = (
    "设计师与招聘经理回顾作品集评审中的三个问题。"
    "<br>00:30 应聘者怎样交代原始需求、设计边界和技术限制？"
    "<br>09:12 举例说明用户研究结果如何影响产品决策，哪些反馈暂时没有采纳。"
    "<br>15:05 讲述团队分工、反馈渠道，以及如何验证改版效果。"
)
EPISODE = {
    "kind": "podcast-episode", "collectionId": int(SHOW), "trackId": 123,
    "collectionName": "设计工作室", "trackName": "EP 12｜面试中的作品集",
    "releaseDate": "2026-12-11T07:02:01Z", "description": NOTES,
    "trackViewUrl": f"https://podcasts.apple.com/cn/podcast/show/id{SHOW}?i=123&uo=4",
}


def atom(channel):
    return f"""<feed xmlns="http://www.w3.org/2005/Atom"
        xmlns:yt="http://www.youtube.com/xml/schemas/2015"
        xmlns:media="http://search.yahoo.com/mrss/">
        <title>Studio</title><entry><title>面试中的作品集</title>
        <yt:videoId>123456789_a</yt:videoId><yt:channelId>{channel}</yt:channelId>
        <published>2026-12-12T08:00:00Z</published>
        <media:group><media:description><![CDATA[{NOTES}
        https://example.org/?token=ignore]]></media:description></media:group></entry></feed>"""


class MediaTests(unittest.TestCase):
    def test_read_both_formats_and_dedupe_across_media(self):
        def fixture(url):
            if "youtube.com" in url:
                return atom(media.CHANNELS[0])
            return json.dumps({"results": [
                EPISODE, dict(EPISODE, trackName="EP 13｜工作室的设计验收",
                              feedUrl="https://feed.xyzfm.space/show", episodeGuid=GUID,
                              description=NOTES + "节目特别讨论如何进行界面走查。"),
                dict(EPISODE, trackName="仅有一句预告", description="一期面试复盘"),
                dict(EPISODE, trackName="未发布内容", releaseDate="2026-12-17",
                     description=NOTES + "待发布的内容与以上不同。"),
            ]})

        with patch.object(media, "fetch", side_effect=fixture):
            rows = media.collect("2026-12-15")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["url"], "https://www.youtube.com/watch?v=123456789_a")
        self.assertEqual(rows[0]["published"], "2026-12-12")
        self.assertIn("09:12", rows[0]["body"])
        self.assertNotIn("example.org", rows[0]["body"])
        self.assertEqual(rows[1]["url"], "https://www.xiaoyuzhoufm.com/episode/" + GUID)
        self.assertEqual(rows[1]["source"], "设计工作室 · EP 13")

    def test_no_empty_or_advertising_evidence(self):
        for body in ["", "本期将讨论如何求职", "设计资讯 " * 60 + "use code XYZ", "足球联赛 " * 60]:
            self.assertIsNone(media._candidate("podcast", "https://example.org/", "Show", "节目", body, None))

    def test_episode_permalink_is_scoped_to_show(self):
        self.assertEqual(media._episode_url(EPISODE, SHOW), EPISODE["trackViewUrl"].split("&")[0])
        for url in ["https://example.org/cn/podcast/id1666261850?i=123",
                    "https://podcasts.apple.com/cn/podcast/id1666261850",
                    "https://podcasts.apple.com/cn/podcast/id1666261850?i=456"]:
            self.assertIsNone(media._episode_url(dict(EPISODE, trackViewUrl=url), SHOW))

    def test_broken_feed_is_isolated(self):
        def fixture(url):
            if "youtube.com" in url:
                return "<!DOCTYPE x><feed/>"
            return json.dumps({"results": [dict(EPISODE, releaseDate=None)]})

        with patch.object(media, "fetch", side_effect=fixture), self.assertLogs(level="WARNING"):
            rows = media.collect("2026-12-15")
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["published"])
