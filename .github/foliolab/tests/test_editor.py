import json
from pathlib import Path
from unittest import TestCase
from curator.generate import validate, media_context, edit_numbers
from curator.net import trusted, HOSTS
from curator.selectors import urlkey, shortlist, choose, classify


def example(**updates):
    return dict(dict(
        url="https://www.youtube.com/watch?v=example0001",
        title="A case study for a better design portfolio",
        source="YouTube · Design Interviews", channel="youtube", published="2026-09-29",
        body="Designers discussed updating their portfolios based on a manager's feedback.\n"
             "01:23 Interview feedback\n05:14 Case study examples\n12:46 Selecting supporting documents"), **updates)


def draft(**updates):
    return dict(dict(useful=True,role="ux",category="作品集",evidence="updating their portfolios",
                     title="怎样回应面试官对案例材料的反馈？",
                     summary="节目在 01:23 讨论了面试反馈，嘉宾回忆了依据招聘经理意见修改作品集的经历。后面的案例展示环节还涉及怎样挑选能支持讲述的材料。",
                     action="为一个设计决定挑出两份材料，找同事看完后复述你的判断依据。"), **updates)


class EditorialTests(TestCase):
    def test_avoid_false_precision_in_age_and_exercise_examples(self):
        item = draft(title="40岁设计师的求职准备",summary="40岁以上和40岁设计师",
                     action="在3个项目中标出提升了30%或减少了15.5％的具体证据。")
        result = edit_numbers(example(body="designers in their 40s"),item)
        self.assertEqual(result["title"],"40多岁设计师的求职准备")
        self.assertEqual(result["summary"],"40岁以上和40多岁设计师")
        self.assertEqual(result["action"].count("填实测值"),2)
        self.assertIn("3个项目",result["action"])
        self.assertNotIn("30%",result["action"])
        self.assertEqual(edit_numbers(example(),item)["title"],item["title"])

    def test_match_source_and_note_topic(self):
        interview = example(title="AI 产品设计师面试题拆解")
        portfolio = example(title="How to build your design portfolio")
        item = draft(category="设计方法")
        self.assertEqual(classify(interview,item), "面试经验")
        self.assertEqual(classify(portfolio,item), "设计方法")
        item["title"] = "用三个项目整理品牌设计作品集"
        self.assertEqual(classify(portfolio,item), "作品集")
        self.assertEqual(classify(example(title="Case study on payment flows"),item), "设计方法")

    def test_cite_only_matching_chapter(self):
        item = draft(summary="这一集讨论了如何筛选案例的支撑材料。",evidence="Selecting supporting documents")
        self.assertIn("12:46", media_context(example(),item))
        self.assertNotIn("01:23", media_context(example(),item))
        self.assertNotIn("12:46", media_context(example(),dict(item,evidence="designers discussed")))
        self.assertEqual(media_context(example(channel="web"),item),item["summary"])
        self.assertEqual(media_context(example(),dict(item,summary="甲"*170)),"甲"*170)

    def test_prioritize_job_search_over_general_media(self):
        first = example(title="UX portfolio review",channel="podcast")
        other = example(title="Creating AI products",channel="podcast")
        self.assertEqual(choose([other,first],[],2),first)

    def test_claims_and_grounding(self):
        self.assertIsNone(validate(example(),draft(),[]))
        for item in (draft(evidence="invented detail"),draft(useful=False),
                     draft(title="不够长的标题"),draft(summary=draft()["summary"].replace("01:23","08:59")),
                     draft(action=draft()["action"]+"https://example.org"),
                     draft(summary=draft()["summary"]+"效率增长83%")):
            self.assertTrue(validate(example(),item,[]))
        self.assertTrue(validate(example(),draft(),[draft()]))

    def test_media_and_reprint_dedup(self):
        self.assertEqual(urlkey(example()["url"]),urlkey("https://youtu.be/example0001?t=30"))
        self.assertEqual(urlkey("https://podcasts.apple.com/us/podcast/id23?i=125"),
                         urlkey("https://podcasts.apple.com/tw/podcast/test/id23?i=125&l=zh"))
        ep=example(url="https://www.xiaoyuzhoufm.com/episode/123", channel="podcast",
                   title="205: A case study for a better design portfolio",body=example()["body"]+" from the editor")
        self.assertEqual(len(shortlist([example(),ep],[],"2026-12-15")),1)
        self.assertEqual(shortlist([example(),ep],[dict(url=example()["url"],title="旧标题")],"2026-12-15"),[])
        self.assertEqual(shortlist([example()],[dict(url="https://www.uisdc.com/a",alternate=example()["url"],title="旧标题")],"2026-12-15"),[])

    def test_origins(self):
        for url in ["https://localhost/", "https://www.youtube.com@example.org",
                    "http://github.com/a/b", "https://api.github.com.other.org", "https://127.0.0.1"]:
            self.assertFalse(trusted(url))
        self.assertEqual(set(json.loads((Path(__file__).parents[1]/"hosts.json").read_text())),HOSTS)

    def test_ten_slots_prioritise_media_and_balance_domains(self):
        queue=[example(channel="web",url="https://www.uisdc.com/a") for _ in range(7)]
        queue.extend([example(),example(url="https://mp.weixin.qq.com/s/test",channel="wechat"),
                      example(url="https://www.xiaoyuzhoufm.com/episode/abc",channel="podcast")])
        for sub in ("uxcel.com","blog.uxfol.io","www.nngroup.com","www.woshipm.com","www.smashingmagazine.com"):
            queue.append(example(url="https://"+sub+"/new",channel="web"))
        accepted=[]
        for idx in range(10):
            item=choose(queue,accepted,idx)
            self.assertIsNotNone(item)
            accepted.append(item)
        self.assertEqual([x["channel"] for x in accepted[:3]],["wechat","youtube","podcast"])
        self.assertGreaterEqual(len(set(x["url"] for x in accepted)),5)
