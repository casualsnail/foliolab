# FolioLab

为体验、UI/UX、品牌与创意设计师准备的求职工作台。

[打开网站](https://casualsnail.github.io/foliolab/) · [每日经验](https://casualsnail.github.io/foliolab/#library) · [面试练习](https://casualsnail.github.io/foliolab/#interview)

## 功能

- 导入 PDF 或图片，按岗位检查项目证据，增补逐页说明，保存版本，导出改稿报告。
- 通过模拟题、追问和答题提示练习。字节跳动、腾讯和小红书专题依据公开资料独立编排，题目均为模拟练习。
- 按日期、方向和来源筛选设计经验，查看中文摘要、练习和原始出处。每天目标为 10 条不重复的公开资料，原始发布日期与收录日期单独展示。
- 直接浏览 [微信公众号文章](https://casualsnail.github.io/foliolab/#library/wechat)、[YouTube 视频](https://casualsnail.github.io/foliolab/#library/youtube) 和 [播客单集](https://casualsnail.github.io/foliolab/#library/podcast)。

## 每日更新

[GitHub Actions](https://github.com/casualsnail/foliolab/actions/workflows/foliolab-daily.yml) 按北京时间每天 09:00 启动，10:37 再检查一次。工作流可能排队。已经有完整批次时跳过采集，必要时补发网站。

工作流从公开网页、站点订阅、视频章节和播客说明中选材，在 GitHub 托管运行器上用 Qwen3-4B-Instruct-2507 生成中文摘要和练习。内容按首次收录计新，可能包含较早的案例。访问受限或缺少实质内容时跳过，来源分布会有变化。自动摘要可能有误，关键结论请核对原作，个人面经仅代表当事人经历。

工作流检查历史链接、标题、摘要、原文片段和时间点。每批须有 10 条，至少覆盖 5 个域名，单个域名最多 3 条。数量不足或检查失败时保留原库。手动运行默认仅预演，取消预演才会尝试发布当天缺失的批次。发布后会读取公网数据验证。

[工作流配置](.github/workflows/foliolab-daily.yml) · [采集与校验代码](.github/foliolab) · [网页发布检查](https://github.com/casualsnail/foliolab/actions/workflows/foliolab-pages.yml)

## 数据与隐私

作品集与回答仅在当前浏览器处理、保存。请先脱敏，留存原文件，定期导出笔记。自动检查基于可提取的文字和人工标注，不含 OCR 或审美打分。

这是本网站的静态发布仓库。站点读取 daily.json 和过往月份的归档文件。运行时依赖的开源许可声明已随页面内嵌。外部内容归原作者所有。
