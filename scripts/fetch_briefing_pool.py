#!/usr/bin/env python3
"""
DailyFinanceNews 3-Layer Zero-Login Deterministic News Fetcher & Cluster Ranker (v2).

Zero third-party dependencies (Python 3.10+ stdlib only).
Fetches 43 free zero-login sources across Layer 1 (core anchors) + Layer 2 (free gap-fillers
including 36kr, Tencent Morning Brief, AIHOT, TLDR AI, BBC Top, Weibo direct heat),
preserves RSS/API summaries, original quantitative heat values, discussion URLs,
and supports on-demand --deep-top article excerpt extraction.
"""

from __future__ import annotations

import argparse
import email.utils
import gzip
import html
import json
import re
import ssl
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

BJT = timezone(timedelta(hours=8))
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Source registry: 43 zero-login free sources
SOURCES: list[dict[str, Any]] = [
    # --- Layer 1: Chinese Finance & A-shares ---
    {"id": "cls-telegraph", "name": "财联社电报", "layer": 1, "tier": 1, "bucket": "macro", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=cls-telegraph"},
    {"id": "cls-hot", "name": "财联社热门", "layer": 1, "tier": 2, "bucket": "macro", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=cls-hot"},
    {"id": "wallstreetcn-quick", "name": "华尔街见闻快讯", "layer": 1, "tier": 1, "bucket": "macro", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=wallstreetcn-quick"},
    {"id": "wallstreetcn-hot", "name": "华尔街见闻热门", "layer": 1, "tier": 2, "bucket": "macro", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=wallstreetcn-hot"},
    {"id": "jin10", "name": "金十数据", "layer": 1, "tier": 1, "bucket": "macro", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=jin10"},
    {"id": "eastmoney-ann", "name": "东方财富A股公告", "layer": 1, "tier": 1, "bucket": "stock", "kind": "eastmoney", "url": "https://np-anotice-stock.eastmoney.com/api/security/ann?sr=-1&page_size=40&page_index=1&ann_type=A&client_source=web&f_node=0&s_node=0"},
    # --- Layer 1: Chinese General & Social Hot Lists ---
    {"id": "zaobao", "name": "联合早报", "layer": 1, "tier": 2, "bucket": "news", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=zaobao"},
    {"id": "thepaper", "name": "澎湃新闻", "layer": 1, "tier": 2, "bucket": "news", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=thepaper"},
    {"id": "ifeng", "name": "凤凰网", "layer": 1, "tier": 3, "bucket": "news", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=ifeng"},
    {"id": "tencent-brief", "name": "腾讯新闻早报", "layer": 1, "tier": 2, "bucket": "news", "kind": "tencent", "url": "https://i.news.qq.com/web_backend/v2/getTagInfo?tagId=aEWqxLtdgmQ%3D"},
    {"id": "zhihu", "name": "知乎热榜", "layer": 1, "tier": 3, "bucket": "social", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=zhihu"},
    {"id": "weibo-direct", "name": "微博热搜", "layer": 1, "tier": 3, "bucket": "social", "kind": "weibo_direct", "url": "https://weibo.com/ajax/side/hotSearch"},
    {"id": "weibo", "name": "微博热搜(镜像)", "layer": 1, "tier": 3, "bucket": "social", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=weibo"},
    {"id": "douyin", "name": "抖音热榜", "layer": 1, "tier": 3, "bucket": "social", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=douyin"},
    {"id": "bilibili-hot-search", "name": "B站热搜", "layer": 1, "tier": 3, "bucket": "social", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=bilibili-hot-search"},
    {"id": "baidu", "name": "百度热搜", "layer": 1, "tier": 3, "bucket": "social", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=baidu"},
    # --- Layer 1: Chinese Tech & AI ---
    {"id": "readhub-daily", "name": "Readhub早报", "layer": 1, "tier": 2, "bucket": "industry", "kind": "readhub", "url": "https://readhub.cn/daily"},
    {"id": "readhub-hot", "name": "Readhub24h热榜", "layer": 1, "tier": 2, "bucket": "industry", "kind": "readhub", "url": "https://readhub.cn/hot"},
    {"id": "36kr-direct", "name": "36氪快讯", "layer": 1, "tier": 2, "bucket": "industry", "kind": "36kr", "url": "https://36kr.com/newsflashes"},
    {"id": "aihot", "name": "AIHOT中文精选", "layer": 1, "tier": 2, "bucket": "industry", "kind": "rss", "url": "https://aihot.news/feed.xml"},
    # --- Layer 1: International News & Tech RSS ---
    {"id": "bbc-top", "name": "BBC Top", "layer": 1, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://feeds.bbci.co.uk/news/rss.xml"},
    {"id": "bbc-world", "name": "BBC World", "layer": 1, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"id": "guardian-world", "name": "The Guardian", "layer": 1, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://www.theguardian.com/world/rss"},
    {"id": "aljazeera", "name": "Al Jazeera", "layer": 1, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    {"id": "gnews-reuters", "name": "Reuters(GNews)", "layer": 1, "tier": 1, "bucket": "news", "kind": "rss", "url": "https://news.google.com/rss/search?q=site:reuters.com+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"id": "techmeme", "name": "Techmeme", "layer": 1, "tier": 2, "bucket": "industry", "kind": "rss", "url": "https://www.techmeme.com/feed.xml"},
    {"id": "tldr-ai", "name": "TLDR AI", "layer": 1, "tier": 2, "bucket": "industry", "kind": "rss", "url": "https://tldr.tech/api/rss/ai"},
    # --- Layer 2: Zero-Login Free Gap-Fillers (Community / Hot Stocks / Central Banks / Energy / Wire) ---
    {"id": "xueqiu-hotstock", "name": "雪球热股", "layer": 2, "tier": 2, "bucket": "stock", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=xueqiu-hotstock"},
    {"id": "gelonghui", "name": "格隆汇", "layer": 2, "tier": 2, "bucket": "stock", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=gelonghui"},
    {"id": "bili-hotword", "name": "B站官方热搜", "layer": 2, "tier": 3, "bucket": "social", "kind": "bili_hotword", "url": "https://s.search.bilibili.com/main/hotword"},
    {"id": "v2ex-hot", "name": "V2EX热帖", "layer": 2, "tier": 3, "bucket": "social", "kind": "v2ex", "url": "https://www.v2ex.com/api/topics/hot.json"},
    {"id": "hackernews", "name": "Hacker News", "layer": 2, "tier": 3, "bucket": "industry", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=hackernews"},
    {"id": "github-trending", "name": "GitHub Trending", "layer": 2, "tier": 3, "bucket": "industry", "kind": "newsnow", "url": "https://newsnow.busiyi.world/api/s?id=github-trending-today"},
    {"id": "fed-press", "name": "Federal Reserve", "layer": 2, "tier": 1, "bucket": "macro", "kind": "rss", "url": "https://www.federalreserve.gov/feeds/press_all.xml"},
    {"id": "ecb-press", "name": "ECB", "layer": 2, "tier": 1, "bucket": "macro", "kind": "rss", "url": "https://www.ecb.europa.eu/rss/press.html"},
    {"id": "cnbc-top", "name": "CNBC Top", "layer": 2, "tier": 2, "bucket": "macro", "kind": "rss", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114"},
    {"id": "cnbc-finance", "name": "CNBC Finance", "layer": 2, "tier": 2, "bucket": "stock", "kind": "rss", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"},
    {"id": "oilprice", "name": "OilPrice", "layer": 2, "tier": 2, "bucket": "macro", "kind": "rss", "url": "https://oilprice.com/rss/main"},
    {"id": "france24", "name": "France 24", "layer": 2, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://www.france24.com/en/rss"},
    {"id": "bbc-chinese", "name": "BBC中文", "layer": 2, "tier": 2, "bucket": "news", "kind": "rss", "url": "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"},
    {"id": "gnews-ap", "name": "AP(GNews)", "layer": 2, "tier": 1, "bucket": "news", "kind": "rss", "url": "https://news.google.com/rss/search?q=site:apnews.com+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"id": "gnews-bloomberg", "name": "Bloomberg(GNews)", "layer": 2, "tier": 1, "bucket": "macro", "kind": "rss", "url": "https://news.google.com/rss/search?q=site:bloomberg.com+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"id": "gnews-ft", "name": "FT(GNews)", "layer": 2, "tier": 1, "bucket": "macro", "kind": "rss", "url": "https://news.google.com/rss/search?q=site:ft.com+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"id": "gnews-xhs", "name": "小红书热议(GNews)", "layer": 2, "tier": 3, "bucket": "social", "kind": "rss", "url": "https://news.google.com/rss/search?q=%E5%B0%8F%E7%BA%A2%E4%B9%A6+%E7%83%AD%E8%AE%AE+when:2d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"},
]

TIER_BASE = {1: 30.0, 2: 22.0, 3: 15.0}

# Routing keywords (word-bounded for short English tokens)
STOCK_HINTS = re.compile(
    r"(收购|并购|重组|回购|增持|减持|停牌|复牌|定增|中标|重大合同|退市|\*ST|财报|业绩预告|"
    r"预增|预亏|控股权|立案|处罚|分红|\bIPO\b|上市|港元|涨停|跌停|市值|盘前|盘后|"
    r"\b(?:Nvidia|Apple|Tesla|Microsoft|Meta|Amazon|Google|Alphabet|Broadcom|OpenAI|Anthropic|"
    r"TSMC|AMD|Intel|earnings|shares|stock|buyback|merger|dividend|guidance)\b)",
    re.I,
)
MACRO_HINTS = re.compile(
    r"(央行|美联储|\bFed\b|\bFOMC\b|\bECB\b|欧央行|日央行|利率|降息|加息|\bCPI\b|\bPPI\b|\bPMI\b|\bGDP\b|\bPCE\b|非农|通胀|"
    r"国债|美债|汇率|人民币|美元指数|外汇|财政部|发改委|商务部|证监会|国务院|关税|制裁|出口管制|"
    r"原油|黄金|白银|铜价|油价|\bOPEC\b|霍尔木兹|红海|A股|沪深|上证|标普|纳斯达克|道琼斯|"
    r"\b(?:treasury|yield|tariff|sanction|central bank|inflation|recession|crude|oil|gold)\b)",
    re.I,
)
INDUSTRY_HINTS = re.compile(
    r"(大模型|\bAI\b|人工智能|芯片|半导体|算力|\bGPU\b|机器人|具身智能|自动驾驶|智驾|新能源|光伏|储能|电池|"
    r"商业航天|低空经济|生物医药|创新药|医保|量子|云计算|数据中心|开源|智能体|\bAgent\b|鸿蒙|"
    r"\b(?:semiconductor|chip|robotics|autonomous|EV|battery|biotech|cloud|cyberattack|cyber)\b)",
    re.I,
)
MAJOR_EASTMONEY_ANN = re.compile(
    r"(收购|并购|重组|回购|增持|减持|合同|中标|停牌|复牌|退市|立案|处罚|控股权|业绩|预增|预亏|定增|募资|要约|投资建设|对外投资|终止)"
)
ENTERTAINMENT_PENALTY = re.compile(
    r"(恋情|绯闻|分手|离婚|官宣结婚|热剧|综艺|明星|网红|CP|粉丝|应援|造型|红毯|票房|演唱会|歌手|演员|剧透|辟谣出轨)"
)
PROMO_PENALTY = re.compile(
    r"(拉新|送Token|免费额度|好物榜|带货榜|年度榜单|助力领|打卡领|买一送一|满减|限时特惠|福利狂欢)"
)
SOCIAL_CIVIC_BOOST = re.compile(
    r"(职场|裁员|降薪|欠薪|加班|劳动法|消费|物价|油价|房价|医保|社保|退休|教育|高考|考研|安全|事故|爆炸|诈骗|隐私|维权|退费|外卖|快递|医院|学校|补贴|个税)"
)

STOP_TOKENS = {
    "the", "and", "for", "with", "that", "from", "this", "will", "are", "was", "were",
    "have", "has", "had", "after", "over", "into", "about", "amid", "says", "said",
    "new", "more", "than", "its", "their", "china", "chinese", "news", "report",
    "reuters", "bloomberg", "bbc", "guardian", "cnbc", "ap", "ft", "com", "cn",
    "今日", "最新", "回应", "曝光", "引发", "热议", "消息", "报道", "宣布", "发布",
    "公司", "市场", "全球", "中国", "美国", "财联社", "电", "日电", "月", "日",
}


def fetch_text(url: str, timeout: int = 8, extra_headers: dict[str, str] | None = None) -> str:
    ctx = ssl.create_default_context()
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/rss+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Encoding": "gzip",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read()
        encoding = (resp.headers.get("Content-Encoding") or "").lower()
        if "gzip" in encoding or raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
    return raw.decode("utf-8", errors="ignore")


def clean_plain_text(text: str, max_len: int = 240) -> str:
    if not text:
        return ""
    t = html.unescape(text)
    t = re.sub(r"<script[^>]*>.*?</script>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<style[^>]*>.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > max_len:
        t = t[: max_len - 1].rstrip() + "…"
    return t


def format_cn_heat(num: Any, suffix: str = "热度") -> str:
    try:
        n = int(float(num))
    except Exception:
        return str(num).strip() if num else ""
    if n <= 0:
        return ""
    if n >= 10000:
        return f"{n / 10000:.1f}万{suffix}"
    return f"{n}{suffix}"


def parse_dt_to_bjt(val: Any) -> tuple[datetime | None, bool]:
    """Return (datetime in BJT, has_exact_minute)."""
    if val is None or val == "":
        return None, False
    if isinstance(val, (int, float)):
        ts = float(val)
        if ts > 1e12:
            ts /= 1000.0
        if ts < 1e9 or ts > 4e9:
            return None, False
        return datetime.fromtimestamp(ts, tz=BJT), True
    s = str(val).strip()
    if not s:
        return None, False
    if s.isdigit():
        return parse_dt_to_bjt(int(s))
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(BJT), True
    except Exception:
        pass
    s_clean = re.sub(r":\d{3}$", "", s).replace("Z", "+00:00")
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(s_clean, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BJT)
            return dt.astimezone(BJT), ("%H:%M" in fmt)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s_clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BJT)
        return dt.astimezone(BJT), True
    except Exception:
        return None, False


def clean_title(text: str) -> str:
    t = clean_plain_text(text, max_len=300)
    t = re.sub(r"\s+-\s+(Reuters|Bloomberg|Financial Times|AP News|The Associated Press|CNBC|BBC.*)$", "", t)
    return t


def make_item(
    src: dict[str, Any],
    rank: int,
    title: str,
    url: str,
    dt: datetime | None = None,
    has_exact_minute: bool = False,
    summary: str = "",
    heat: str = "",
    discussion_url: str = "",
    bucket_override: str | None = None,
) -> dict[str, Any]:
    return {
        "source_id": src["id"],
        "source_name": src["name"],
        "layer": src["layer"],
        "tier": src["tier"],
        "default_bucket": bucket_override or src["bucket"],
        "rank": rank,
        "title": title,
        "url": url,
        "published_dt": dt,
        "has_exact_minute": has_exact_minute,
        "summary": clean_plain_text(summary, max_len=240),
        "heat": heat.strip() if heat else "",
        "discussion_url": discussion_url.strip() if discussion_url else "",
    }


def parse_rss(xml_text: str, src: dict[str, Any], max_items: int = 25) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    root = ET.fromstring(xml_text.strip())
    entries = root.findall(".//item")
    is_atom = False
    if not entries:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entries = root.findall(".//atom:entry", ns) or root.findall(".//entry")
        is_atom = True

    for idx, el in enumerate(entries[:max_items], start=1):
        if is_atom:
            title_el = el.find("{http://www.w3.org/2005/Atom}title") or el.find("title")
            link_el = el.find("{http://www.w3.org/2005/Atom}link") or el.find("link")
            date_el = (
                el.find("{http://www.w3.org/2005/Atom}updated")
                or el.find("{http://www.w3.org/2005/Atom}published")
                or el.find("updated")
                or el.find("published")
            )
            desc_el = (
                el.find("{http://www.w3.org/2005/Atom}summary")
                or el.find("{http://www.w3.org/2005/Atom}content")
                or el.find("summary")
            )
            title = clean_title(title_el.text if title_el is not None else "")
            url = link_el.attrib.get("href", "") if link_el is not None else ""
            raw_date = date_el.text if date_el is not None else ""
            raw_desc = desc_el.text if desc_el is not None else ""
        else:
            title_el = el.find("title")
            link_el = el.find("link")
            date_el = el.find("pubDate")
            if date_el is None:
                date_el = el.find("{http://purl.org/dc/elements/1.1/}date")
            desc_el = el.find("description")
            if desc_el is None or not (desc_el.text or "").strip():
                desc_el = el.find("{http://purl.org/rss/1.0/modules/content/}encoded")
            title = clean_title(title_el.text if title_el is not None else "")
            url = (link_el.text or "").strip() if link_el is not None else ""
            raw_date = date_el.text if date_el is not None else ""
            raw_desc = desc_el.text if desc_el is not None else ""
        if not title or len(title) < 4:
            continue
        # Avoid redundant Google News RSS descriptions that merely repeat the headline
        summary = clean_plain_text(raw_desc, max_len=240)
        if src["id"].startswith("gnews-") and summary and title[:30].lower() in summary.lower():
            summary = ""
        dt, has_min = parse_dt_to_bjt(raw_date)
        items.append(make_item(src, idx, title, url, dt, has_min, summary=summary))
    return items


def parse_newsnow(text: str, src: dict[str, Any], max_items: int = 30) -> list[dict[str, Any]]:
    data = json.loads(text)
    raw_items = data.get("items") or []
    items: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items[:max_items], start=1):
        title = clean_title(it.get("title") or "")
        extra = it.get("extra") if isinstance(it.get("extra"), dict) else {}
        extra_info = str(extra.get("info") or "").strip()
        extra_hover = str(extra.get("hover") or "").strip()
        heat = ""
        summary = ""
        discussion_url = ""

        if src["id"] == "xueqiu-hotstock" and extra_info:
            title = f"{title}（雪球热股 {extra_info}）"
            heat = extra_info
        elif extra_info:
            heat = extra_info

        if extra_hover and extra_hover != title:
            summary = extra_hover

        url = it.get("url") or it.get("mobileUrl") or ""
        if src["id"] == "hackernews" and it.get("id"):
            discussion_url = f"https://news.ycombinator.com/item?id={it['id']}"
        elif src["id"] in ("zhihu", "weibo", "bilibili-hot-search") and url:
            discussion_url = url

        if not title or len(title) < 2:
            continue
        dt, has_min = parse_dt_to_bjt(it.get("pubDate"))
        items.append(
            make_item(src, idx, title, url, dt, has_min, summary=summary, heat=heat, discussion_url=discussion_url)
        )
    return items


def parse_weibo_direct(text: str, src: dict[str, Any], max_items: int = 30) -> list[dict[str, Any]]:
    data = json.loads(text)
    rows = data.get("data", {}).get("realtime") or []
    items: list[dict[str, Any]] = []
    for row in rows:
        if row.get("is_ad"):
            continue
        word = clean_title(row.get("word") or row.get("note") or "")
        if not word:
            continue
        rank = len(items) + 1
        num = row.get("num") or row.get("raw_hot") or 0
        tag = str(row.get("label_name") or row.get("icon_desc") or "").strip()
        heat = format_cn_heat(num, suffix="")
        if tag and heat:
            heat = f"{heat}({tag})"
        elif tag:
            heat = tag
        q = urllib.parse.quote(f"#{word}#")
        url = f"https://s.weibo.com/weibo?q={q}&Refer=top"
        items.append(make_item(src, rank, word, url, heat=heat, discussion_url=url))
        if len(items) >= max_items:
            break
    return items


def parse_tencent(text: str, src: dict[str, Any], max_items: int = 20) -> list[dict[str, Any]]:
    data = json.loads(text)
    tabs = data.get("data", {}).get("tabs") or []
    articles = tabs[0].get("articleList", []) if tabs else []
    items: list[dict[str, Any]] = []
    for idx, art in enumerate(articles[:max_items], start=1):
        title = clean_title(art.get("title") or "")
        if not title:
            continue
        url = art.get("url") or (f"https://news.qq.com/rain/a/{art['id']}" if art.get("id") else "")
        dt, has_min = parse_dt_to_bjt(art.get("publish_time") or art.get("timestamp"))
        summary = art.get("abstract") or art.get("intro") or art.get("desc") or ""
        rc = art.get("readCount") or art.get("commentNum") or ""
        heat = format_cn_heat(rc, suffix="阅读") if rc else ""
        items.append(make_item(src, idx, title, url, dt, has_min, summary=summary, heat=heat))
    return items


def parse_36kr(text: str, src: dict[str, Any], max_items: int = 25) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Match newsflash blocks: title link + optional item-desc
    blocks = re.findall(
        r'<a[^>]+class="[^"]*item-title[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="[^"]*item-title|$)',
        text,
        re.S,
    )
    for href, raw_t, tail in blocks:
        title = clean_title(raw_t)
        if not title or len(title) < 4 or title in seen:
            continue
        seen.add(title)
        desc_m = re.search(r'class="[^"]*item-desc[^"]*"[^>]*>(.*?)</(?:div|p|span)>', tail, re.S)
        summary = clean_plain_text(desc_m.group(1), max_len=240) if desc_m else ""
        url = f"https://36kr.com{href}" if href.startswith("/") else href
        items.append(make_item(src, len(items) + 1, title, url, summary=summary))
        if len(items) >= max_items:
            break
    return items


def parse_eastmoney(text: str, src: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads(text)
    rows = data.get("data", {}).get("list") or []
    items: list[dict[str, Any]] = []
    major_rows = [r for r in rows if MAJOR_EASTMONEY_ANN.search(r.get("title_ch") or r.get("title") or "")]
    chosen = major_rows[:20] if len(major_rows) >= 8 else (major_rows + rows)[:20]
    seen_codes: set[str] = set()
    for idx, r in enumerate(chosen, start=1):
        art_code = r.get("art_code") or ""
        if art_code in seen_codes:
            continue
        seen_codes.add(art_code)
        title = clean_title(r.get("title_ch") or r.get("title") or "")
        codes = r.get("codes") or []
        stock_code = codes[0].get("stock_code", "") if codes else ""
        if stock_code and stock_code not in title:
            title = f"[{stock_code}] {title}"
        cols = r.get("columns") or []
        col_name = cols[0].get("column_name", "") if cols else ""
        dt, has_min = parse_dt_to_bjt(r.get("display_time") or r.get("eiTime") or r.get("notice_date"))
        url = f"https://data.eastmoney.com/notices/detail/{stock_code}/{art_code}.html" if stock_code and art_code else ""
        items.append(make_item(src, idx, title, url, dt, has_min, summary=col_name, bucket_override="stock"))
    return items


def parse_readhub(text: str, src: dict[str, Any], max_items: int = 25) -> list[dict[str, Any]]:
    matches = re.findall(r'<a[^>]+href="(/topic/[^"]+)"[^>]*>(.*?)</a>', text, re.S)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for href, raw_t in matches:
        t = clean_title(raw_t)
        if not t or len(t) < 6 or t in seen:
            continue
        seen.add(t)
        url = f"https://readhub.cn{href.split('?')[0]}"
        items.append(make_item(src, len(items) + 1, t, url, bucket_override="industry"))
        if len(items) >= max_items:
            break
    return items


def parse_bili_hotword(text: str, src: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads(text)
    items: list[dict[str, Any]] = []
    for idx, row in enumerate((data.get("list") or [])[:15], start=1):
        t = clean_title(row.get("show_name") or row.get("keyword") or "")
        if not t:
            continue
        q = urllib.parse.quote(t)
        url = f"https://search.bilibili.com/all?keyword={q}"
        heat = format_cn_heat(row.get("heat_score"), suffix="热度")
        items.append(make_item(src, idx, t, url, heat=heat, discussion_url=url, bucket_override="social"))
    return items


def parse_v2ex(text: str, src: dict[str, Any]) -> list[dict[str, Any]]:
    rows = json.loads(text)
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows[:15], start=1):
        t = clean_title(row.get("title") or "")
        if not t:
            continue
        dt, has_min = parse_dt_to_bjt(row.get("created"))
        url = row.get("url") or ""
        replies = row.get("replies")
        heat = f"{replies}回复" if replies else ""
        summary = row.get("content") or ""
        items.append(make_item(src, idx, t, url, dt, has_min, summary=summary, heat=heat, discussion_url=url))
    return items


def fetch_one_source(src: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], str | None]:
    try:
        extra_headers = None
        if src["kind"] == "tencent":
            extra_headers = {"Referer": "https://news.qq.com/"}
        elif src["kind"] == "weibo_direct":
            extra_headers = {"Referer": "https://weibo.com/"}
        body = fetch_text(src["url"], timeout=9, extra_headers=extra_headers)
        kind = src["kind"]
        if kind == "newsnow":
            items = parse_newsnow(body, src)
        elif kind == "rss":
            items = parse_rss(body, src)
        elif kind == "eastmoney":
            items = parse_eastmoney(body, src)
        elif kind == "readhub":
            items = parse_readhub(body, src)
        elif kind == "bili_hotword":
            items = parse_bili_hotword(body, src)
        elif kind == "v2ex":
            items = parse_v2ex(body, src)
        elif kind == "weibo_direct":
            items = parse_weibo_direct(body, src)
        elif kind == "tencent":
            items = parse_tencent(body, src)
        elif kind == "36kr":
            items = parse_36kr(body, src)
        else:
            items = []
        return src, items, None
    except Exception as exc:
        return src, [], f"{type(exc).__name__}: {str(exc)[:100]}"


def fetch_article_excerpt(url: str, max_len: int = 380) -> str:
    """On-demand lightweight article excerpt extraction (stdlib only, 5s timeout, graceful skip)."""
    if not url or not url.startswith("http"):
        return ""
    skip_hosts = ("news.google.com", "s.weibo.com", "search.bilibili.com", "www.baidu.com", "www.douyin.com", "xueqiu.com")
    if any(h in url for h in skip_hosts):
        return ""
    try:
        html_text = fetch_text(url, timeout=5)
        # Prefer meta description + leading <p> paragraphs
        meta_m = re.search(
            r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']{20,})["\']',
            html_text,
            re.I,
        )
        meta_desc = clean_plain_text(meta_m.group(1), max_len=200) if meta_m else ""
        paras = re.findall(r"<p[^>]*>(.*?)</p>", html_text, re.S | re.I)
        good_paras: list[str] = []
        for raw_p in paras:
            cp = clean_plain_text(raw_p, max_len=240)
            if len(cp) >= 35 and not re.search(r"(cookie|subscribe|sign in|版权所有|扫码下载|免责声明)", cp, re.I):
                good_paras.append(cp)
            if sum(len(x) for x in good_paras) >= max_len:
                break
        if good_paras:
            combined = " ".join(good_paras)
            return combined[: max_len - 1].rstrip() + "…" if len(combined) > max_len else combined
        return meta_desc
    except Exception:
        return ""


def extract_tokens(title: str) -> set[str]:
    low = title.lower()
    en_tokens = {w for w in re.findall(r"[a-z0-9][a-z0-9\.\-\+]{1,}", low) if w not in STOP_TOKENS}
    zh_runs = re.findall(r"[\u4e00-\u9fff]+", title)
    zh_bigrams: set[str] = set()
    for run in zh_runs:
        if len(run) == 1:
            continue
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in STOP_TOKENS:
                zh_bigrams.add(bg)
    return en_tokens | zh_bigrams


def is_similar(t1: str, tok1: set[str], t2: str, tok2: set[str]) -> bool:
    if not tok1 or not tok2:
        return False
    inter = tok1 & tok2
    min_len = min(len(tok1), len(tok2))
    if min_len >= 3 and len(inter) / min_len >= 0.48:
        return True
    if len(inter) >= 4 and len(inter) / (len(tok1 | tok2)) >= 0.34:
        return True
    if SequenceMatcher(None, t1.lower()[:80], t2.lower()[:80]).ratio() >= 0.62:
        return True
    return False


def choose_bucket(cluster: dict[str, Any]) -> str:
    title = cluster["title"]
    src_ids = {m["source_id"] for m in cluster["members"]}
    social_only_sources = {
        "zhihu", "weibo", "weibo-direct", "douyin",
        "bilibili-hot-search", "bili-hotword", "baidu", "v2ex-hot", "gnews-xhs",
    }
    if src_ids.issubset(social_only_sources):
        return "social"
    if "eastmoney-ann" in src_ids or "xueqiu-hotstock" in src_ids:
        return "stock"
    if "fed-press" in src_ids or "ecb-press" in src_ids or "oilprice" in src_ids:
        return "macro"

    votes: dict[str, float] = {"macro": 0.0, "industry": 0.0, "stock": 0.0, "news": 0.0, "social": 0.0}
    for m in cluster["members"]:
        votes[m["default_bucket"]] += (4 - m["tier"])

    if MACRO_HINTS.search(title):
        votes["macro"] += 3.2
    if STOCK_HINTS.search(title):
        votes["stock"] += 3.0
    if INDUSTRY_HINTS.search(title):
        votes["industry"] += 2.8
    if SOCIAL_CIVIC_BOOST.search(title) and (src_ids & social_only_sources):
        votes["social"] += 2.5

    return max(votes.items(), key=lambda kv: kv[1])[0]


def source_family(source_id: str) -> str:
    for prefix in ("cls-", "wallstreetcn-", "readhub-", "bbc-", "cnbc-", "bili", "weibo"):
        if source_id.startswith(prefix):
            return prefix.rstrip("-")
    return source_id


def score_cluster(cluster: dict[str, Any], bucket: str) -> float:
    members = cluster["members"]
    best_tier = min(m["tier"] for m in members)
    distinct_families = len({source_family(m["source_id"]) for m in members})
    best_rank = min(m["rank"] for m in members)
    has_l1 = any(m["layer"] == 1 for m in members)

    score = TIER_BASE.get(best_tier, 15.0)
    score += (distinct_families - 1) * 18.0
    score += max(0.0, 20.0 - (best_rank - 1) * 0.7) * 0.65
    if has_l1:
        score += 3.0

    title = cluster["title"]
    if bucket in ("macro", "stock", "industry") and (MACRO_HINTS.search(title) or STOCK_HINTS.search(title) or INDUSTRY_HINTS.search(title)):
        score += 4.0
    if bucket == "social":
        if SOCIAL_CIVIC_BOOST.search(title):
            score += 8.0
        if ENTERTAINMENT_PENALTY.search(title):
            score -= 14.0
        if PROMO_PENALTY.search(title):
            score -= 16.0
        if "gnews-xhs" in {m["source_id"] for m in members}:
            score += 5.0
    elif PROMO_PENALTY.search(title):
        score -= 10.0
    return round(score, 1)


def main() -> int:
    now_bjt = datetime.now(BJT)
    default_cutoff = now_bjt.strftime("%Y-%m-%d 08:00")

    parser = argparse.ArgumentParser(description="Fetch, filter, cluster, and rank daily briefing news pool (v2).")
    parser.add_argument("--cutoff", default=default_cutoff, help='BJT cutoff time "YYYY-MM-DD HH:MM" (default: today 08:00 BJT)')
    parser.add_argument("--window-hours", type=int, default=28, help="Lookback window in hours before cutoff (default: 28)")
    parser.add_argument("--strict-cutoff", action="store_true", help="Drop items whose explicit timestamp is strictly after cutoff")
    parser.add_argument("--top-per-bucket", type=int, default=22, help="Top N clustered candidates per bucket")
    parser.add_argument("--deep-top", type=int, default=10, help="Fetch article body excerpts for up to N top-scored clusters lacking rich summaries (0 to disable)")
    parser.add_argument("--out-json", default="", help="Optional path to write full structured JSON pool")
    parser.add_argument("--out-md", default="", help="Optional path to write concise Markdown digest")
    args = parser.parse_args()

    cutoff_dt = datetime.strptime(args.cutoff, "%Y-%m-%d %H:%M").replace(tzinfo=BJT)
    start_dt = cutoff_dt - timedelta(hours=args.window_hours)

    all_items: list[dict[str, Any]] = []
    health: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=16) as pool:
        futs = [pool.submit(fetch_one_source, s) for s in SOURCES]
        for fut in as_completed(futs):
            src, items, err = fut.result()
            health.append({
                "id": src["id"],
                "name": src["name"],
                "layer": src["layer"],
                "tier": src["tier"],
                "ok": err is None and len(items) > 0,
                "count": len(items),
                "error": err,
            })
            all_items.extend(items)

    health.sort(key=lambda x: (x["layer"], x["tier"], x["id"]))

    filtered: list[dict[str, Any]] = []
    dropped_future = 0
    dropped_stale = 0
    for it in all_items:
        dt = it["published_dt"]
        if dt is not None:
            if args.strict_cutoff and dt > cutoff_dt:
                dropped_future += 1
                continue
            if dt < start_dt:
                dropped_stale += 1
                continue
        it["tokens"] = extract_tokens(it["title"])
        filtered.append(it)

    filtered.sort(key=lambda x: (x["tier"], x["layer"], x["rank"]))

    clusters: list[dict[str, Any]] = []
    for it in filtered:
        matched = None
        for c in clusters:
            if is_similar(it["title"], it["tokens"], c["title"], c["tokens"]):
                matched = c
                break
        if matched is not None:
            matched["members"].append(it)
            matched["tokens"] |= it["tokens"]
            if it["tier"] < matched["best_tier"]:
                matched["best_tier"] = it["tier"]
                matched["title"] = it["title"]
        else:
            clusters.append({
                "title": it["title"],
                "tokens": set(it["tokens"]),
                "best_tier": it["tier"],
                "members": [it],
            })

    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in ("macro", "industry", "stock", "news", "social")}
    for c in clusters:
        bucket = choose_bucket(c)
        score = score_cluster(c, bucket)
        dated = [m for m in c["members"] if m["published_dt"] is not None]
        dated.sort(key=lambda m: (m["tier"], m["published_dt"]))
        best_dt = dated[0]["published_dt"] if dated else None
        has_exact_min = bool(dated and dated[0]["has_exact_minute"] and dated[0]["tier"] == 1)

        uniq_sources: list[str] = []
        urls: list[str] = []
        heats: list[str] = []
        discussion_urls: list[str] = []
        summaries: list[str] = []

        for m in c["members"]:
            if m["source_name"] not in uniq_sources:
                uniq_sources.append(m["source_name"])
            if m["url"] and m["url"] not in urls and len(urls) < 3:
                urls.append(m["url"])
            if m.get("heat"):
                h_tag = f"{m['source_name']}:{m['heat']}"
                if h_tag not in heats and len(heats) < 3:
                    heats.append(h_tag)
            if m.get("discussion_url") and m["discussion_url"] not in discussion_urls and len(discussion_urls) < 2:
                discussion_urls.append(m["discussion_url"])
            if m.get("summary"):
                summaries.append(m["summary"])

        # Pick longest informative summary
        best_summary = max(summaries, key=len) if summaries else ""
        distinct_families = len({source_family(m["source_id"]) for m in c["members"]})

        buckets[bucket].append({
            "title": c["title"],
            "bucket": bucket,
            "score": score,
            "best_tier": c["best_tier"],
            "source_count": distinct_families,
            "sources": uniq_sources,
            "best_rank": min(m["rank"] for m in c["members"]),
            "published_bjt": best_dt.strftime("%Y-%m-%d %H:%M BJT") if best_dt else None,
            "tier1_exact_time": has_exact_min,
            "heat": " / ".join(heats) if heats else "",
            "summary": best_summary,
            "excerpt": "",
            "urls": urls,
            "discussion_urls": discussion_urls,
            "alt_titles": [m["title"] for m in c["members"][1:4] if m["title"] != c["title"]],
        })

    for b in buckets:
        buckets[b].sort(key=lambda x: (-x["score"], -x["source_count"], x["best_rank"]))
        buckets[b] = buckets[b][: args.top_per_bucket]

    # On-demand deep excerpt extraction for top clusters lacking rich summaries
    deep_fetched = 0
    if args.deep_top > 0:
        deep_candidates: list[dict[str, Any]] = []
        for b in ("macro", "industry", "stock", "news", "social"):
            added = 0
            for item in buckets[b]:
                if len(item["summary"]) < 60 and item["urls"]:
                    deep_candidates.append(item)
                    added += 1
                if added >= max(2, args.deep_top // 5):
                    break
        deep_candidates = deep_candidates[: args.deep_top]

        def _fetch_for(it: dict[str, Any]) -> tuple[dict[str, Any], str]:
            for u in it["urls"]:
                ex = fetch_article_excerpt(u)
                if ex:
                    return it, ex
            return it, ""

        with ThreadPoolExecutor(max_workers=8) as dpool:
            for it, ex in dpool.map(_fetch_for, deep_candidates):
                if ex:
                    it["excerpt"] = ex
                    deep_fetched += 1

    ok_sources = [h for h in health if h["ok"]]
    failed_sources = [h for h in health if not h["ok"]]

    payload = {
        "generated_at_bjt": now_bjt.strftime("%Y-%m-%d %H:%M:%S BJT"),
        "cutoff_bjt": cutoff_dt.strftime("%Y-%m-%d %H:%M BJT"),
        "window_start_bjt": start_dt.strftime("%Y-%m-%d %H:%M BJT"),
        "strict_cutoff": args.strict_cutoff,
        "stats": {
            "sources_total": len(health),
            "sources_ok": len(ok_sources),
            "sources_failed": len(failed_sources),
            "raw_items": len(all_items),
            "after_time_filter": len(filtered),
            "dropped_future": dropped_future,
            "dropped_stale": dropped_stale,
            "global_clusters": len(clusters),
            "deep_excerpts_fetched": deep_fetched,
        },
        "failed_sources": failed_sources,
        "buckets": buckets,
    }

    if args.out_json:
        p = Path(args.out_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    scoring_cfg_path = Path(__file__).resolve().parent.parent / "scoring" / "scoring_config.json"
    scoring_note = "4+1 双轨制评分：每模块 5-9 条 | macro/industry/stock/news 采用 Horizon (>=5.0, science-news >=5.5)；social 采用独立跨平台热度体系 (0-100, >=55)"
    if scoring_cfg_path.exists():
        try:
            sc = json.loads(scoring_cfg_path.read_text(encoding="utf-8"))
            tiers_cfg = sc.get("digest", {}).get("tiers", {})
            min_total = sc.get("digest", {}).get("min_total_items", 25)
            max_total = sc.get("digest", {}).get("max_total_items", 45)
            parts = []
            for k, v in tiers_cfg.items():
                rng = f"{v.get('min_items', 5)}-{v.get('max_items', 9)}"
                if v.get("scoring_mode") == "cross_platform_heat":
                    parts.append(f"{k}:{rng}(Heat≥{v.get('min_weight', 55)})")
                else:
                    parts.append(f"{k}:{rng}(Horizon≥{v.get('threshold', 5.0)})")
            scoring_note = f"4+1 双轨评分配置 ({sc.get('schema_version', 'dual-track')}): 总计 {min_total}-{max_total} 条 | " + ", ".join(parts)
        except Exception:
            pass

    lines = [
        f"# DailyFinanceNews Deterministic Candidate Pool v2 ({cutoff_dt.strftime('%Y-%m-%d')} 08:00 BJT)",
        f"- {scoring_note}",
        "- Scoring contract: Read `scoring/README.md`, `scoring/scoring_config.json` & `scoring/profiles/<id>/{match.md,analysis.md}`. For `macro`/`industry`/`stock`/`news`: require `horizonProfile`, `horizonScore` (0-10, >= threshold), `horizonReason`, `isHot` matching `hot_threshold`, `news.weight = round(horizonScore*10)` (±5). For `social`: independent cross-platform heat (0-100, `weight >= 55`, no arithmetic step sequence, drop cross-day duplicates and pure promo/self-PR).",
        f"- Sources OK: **{len(ok_sources)}/{len(health)}** | Raw: {len(all_items)} | In-Window: {len(filtered)} (dropped future={dropped_future}, stale={dropped_stale}) | Global Unique Clusters: **{len(clusters)}** | Deep Excerpts: **{deep_fetched}**",
    ]
    if failed_sources:
        lines.append("- Failed sources (backfill via google_search if needed): " + ", ".join(f"{f['name']}({f['error']})" for f in failed_sources))

    for bname, label in [
        ("macro", "MACRO 宏观地缘"),
        ("industry", "INDUSTRY 行业趋势"),
        ("stock", "STOCK 个股消息"),
        ("news", "NEWS 全球新闻"),
        ("social", "SOCIAL 社会热点"),
    ]:
        lines.append(f"\n## {label} (Top {len(buckets[bname])})")
        for idx, item in enumerate(buckets[bname], start=1):
            t_str = f" | {item['published_bjt']}" if item["published_bjt"] else ""
            h_str = f" | 🔥 {item['heat']}" if item["heat"] else ""
            src_str = ", ".join(item["sources"][:4])
            url_str = f" | {item['urls'][0]}" if item["urls"] else ""
            lines.append(
                f"{idx:2d}. [S={item['score']:.1f} | T{item['best_tier']} | x{item['source_count']}] {item['title']} "
                f"({src_str}{t_str}{h_str}){url_str}"
            )
            detail = item["summary"] or item["excerpt"]
            if detail:
                tag = "摘要" if item["summary"] else "正文摘录"
                lines.append(f"    - {tag}: {detail}")
            if item["discussion_urls"] and (not item["urls"] or item["discussion_urls"][0] != item["urls"][0]):
                lines.append(f"    - 讨论链接: {item['discussion_urls'][0]}")

    md_text = "\n".join(lines) + "\n"
    if args.out_md:
        p = Path(args.out_md)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md_text, encoding="utf-8")
    else:
        sys.stdout.write(md_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
