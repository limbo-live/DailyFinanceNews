# DailyFinanceNews Horizon 评分体系与云端自动化规则

本目录定义每日综合与财经早报的 Horizon 风格评分与筛选规范（参考 [Thysrael/Horizon 中文文档](https://github.com/Thysrael/Horizon/blob/main/docs/i18n/README.zh.md)），由云端与本地自动化任务共用。

## 核心规则摘要

1. **五步流程**：Profile 路由（`match.md`）→ 0–10 独立打分（`analysis.md`）→ 最低分阈值过滤 → 跨板块/跨日去重 → 区间截断（`5–9` 条）。
2. **区间配额（允许不凑满 9 条）**：
   - 每个模块 **最少 5 条、最多 9 条**（全篇总计 **25–45 条**）。
   - 未达最低分阈值的条目直接淘汰，不强行凑满 9 条。
   - 若某模块初筛后达标条目不足 5 条，须通过补充联网检索优质信源补齐至至少 5 条达标条目。
3. **最低分阈值与重点线**：
   - 默认最低分阈值：`>= 5.0`（`science-news` 科研/临床前条目为 `>= 5.5`）。
   - 财经三模块 `isHot` 严格按分数判定：`macro >= 6.5`、`industry >= 6.5`、`stock >= 6.0`，且置顶、组内按 `horizonScore` 降序。
   - `news` 与 `social` 的 `weight`（0–100）须独立映射为 `Math.round(horizonScore * 10)`（允许 ±5），禁止使用等差数列排名编号。
4. **低实质类别统一 5.0 分封顶**：
   - 营销/拉新（送额度/福利）、平台自有榜单/好物榜、无订单/业绩支撑的常规新品通稿、明星绯闻八卦、纯娱乐/影视剧争议**统一封顶 5.0 分**（对应 `weight <= 50`）。
   - 常规热度打 `<= 4.5` 分淘汰；仅当非常热门、跨多平台破圈时允许以 `5.0` 分踩线入选并展示在板块尾部。
5. **显著行情异动归因**：
   - 行情栏出现单日涨跌幅 `>= 1.5%` 的核心权益指数时，须在 `macro`/`stock` 覆盖扎实归因条目。
6. **数据必填字段与自动校验**：
   - 顶层含 `scoringSystem`；每条含 `horizonProfile`、`horizonScore`、`horizonReason`。
   - 每次写入 `news_data.js`、`archive/YYYY-MM-DD.js` 与 `archive/manifest.js` 后，必须运行 `node scripts/validate_briefing.mjs` 通过全部校验再发布。
