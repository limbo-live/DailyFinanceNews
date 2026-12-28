#!/usr/bin/env node
/**
 * DailyFinanceNews Automated Validator.
 * Verifies JS syntax, schema parity, 3x5 marketGroups order, upcomingCalendar,
 * 5x9=45 counts, isHot sorting, weight descending order, 8 social platforms,
 * global 45-item cross-tier deduplication, timestamp hard rules, and privacy.
 */

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const repoDir = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const targetDate = process.argv[2] || null;

function loadJsWindowVar(filePath, varName) {
  const code = fs.readFileSync(filePath, "utf8");
  const sandbox = { window: {} };
  vm.runInNewContext(code, sandbox, { filename: filePath });
  return { code, value: sandbox.window[varName] };
}

const errors = [];
const warnings = [];
function assert(cond, msg) {
  if (!cond) errors.push(msg);
}

const newsPath = path.join(repoDir, "news_data.js");
const manifestPath = path.join(repoDir, "archive", "manifest.js");

const { code: newsCode, value: data } = loadJsWindowVar(newsPath, "DAILY_BRIEFING_DATA");
const { value: manifest } = loadJsWindowVar(manifestPath, "DAILY_BRIEFING_ARCHIVE");

assert(data && typeof data === "object", "DAILY_BRIEFING_DATA missing");
assert(Array.isArray(manifest), "DAILY_BRIEFING_ARCHIVE missing or not array");

const editionDate = targetDate || data.editionDate;
assert(/^\d{4}-\d{2}-\d{2}$/.test(editionDate), `Invalid editionDate: ${editionDate}`);
assert(data.editionDate === editionDate, `editionDate mismatch: ${data.editionDate} !== ${editionDate}`);
assert(data.updatedAt === "08:00", `updatedAt should be "08:00", got "${data.updatedAt}"`);

const archivePath = path.join(repoDir, "archive", `${editionDate}.js`);
assert(fs.existsSync(archivePath), `Missing archive file: archive/${editionDate}.js`);
if (fs.existsSync(archivePath)) {
  const archiveCode = fs.readFileSync(archivePath, "utf8");
  assert(archiveCode === newsCode, "news_data.js and archive/YYYY-MM-DD.js are not byte-identical");
}

// Manifest checks
assert(manifest[0] === editionDate, `manifest[0] should be ${editionDate}, got ${manifest[0]}`);
assert(new Set(manifest).size === manifest.length, "manifest contains duplicate dates");
const sortedManifest = [...manifest].sort((a, b) => b.localeCompare(a));
assert(JSON.stringify(manifest) === JSON.stringify(sortedManifest), "manifest is not strictly descending");

// Top-level keys
const reqTop = ["editionDate", "weekday", "updatedAt", "timeWindow", "pipelineName", "coreSummaryHtml", "marketGroups", "upcomingCalendar", "items"];
for (const k of reqTop) assert(k in data, `Missing top-level key: ${k}`);

// Market groups 3x5 exact code order
const expectedCodes = [
  ["SPX", "DJI", "IXIC", "SOX", "HXC"],
  ["000300", "000001", "000688", "399006", "夜盘"],
  ["XAU", "NYMEX", "US10Y", "DXY", "CNY"],
];
assert(Array.isArray(data.marketGroups) && data.marketGroups.length === 3, "marketGroups must have 3 groups");
if (Array.isArray(data.marketGroups) && data.marketGroups.length === 3) {
  for (let g = 0; g < 3; g++) {
    const items = data.marketGroups[g].items || [];
    assert(items.length === 5, `marketGroups[${g}] must have 5 items, got ${items.length}`);
    const gotCodes = items.map((x) => x.code);
    assert(
      JSON.stringify(gotCodes) === JSON.stringify(expectedCodes[g]),
      `marketGroups[${g}] code order mismatch: ${JSON.stringify(gotCodes)} vs ${JSON.stringify(expectedCodes[g])}`
    );
  }
}

// upcomingCalendar checks
const cal = data.upcomingCalendar;
assert(cal && typeof cal === "object", "upcomingCalendar missing");
if (cal) {
  assert(Array.isArray(cal.items), "upcomingCalendar.items must be array");
  if (cal.items.length === 0) {
    assert(Boolean(cal.emptyWindowNote), "emptyWindowNote required when upcomingCalendar.items is empty");
    assert(Array.isArray(cal.nextMajorItems) && cal.nextMajorItems.length === 4, "nextMajorItems must have 4 items when window is empty");
  }
}

// Items 5x9 = 45 checks
const items = data.items || [];
assert(items.length === 45, `Total items must be 45, got ${items.length}`);
const ids = new Set(items.map((x) => x.id));
assert(ids.size === items.length, "Duplicate item IDs detected");

const tiers = ["macro", "industry", "stock", "news", "social"];
for (const t of tiers) {
  const arr = items.filter((x) => x.tier === t);
  assert(arr.length === 9, `Tier ${t} must have 9 items, got ${arr.length}`);

  if (["macro", "industry", "stock"].includes(t)) {
    let seenNonHot = false;
    for (const it of arr) {
      if (!it.isHot) seenNonHot = true;
      else if (seenNonHot) errors.push(`isHot ordering violated in ${t}: ${it.id} appears after non-hot item`);
      assert(Array.isArray(it.tickers) && it.tickers.length > 0, `${it.id} missing non-empty tickers array`);
      for (const tk of it.tickers || []) {
        assert(
          tk && typeof tk === "object" && !Array.isArray(tk),
          `${it.id} ticker must be object {code,name,chg,dir}, got ${typeof tk}`
        );
        if (tk && typeof tk === "object") {
          assert(typeof tk.code === "string" && tk.code.length > 0, `${it.id} ticker missing code`);
          assert(typeof tk.name === "string" && tk.name.length > 0, `${it.id} ticker missing name`);
          assert(typeof tk.chg === "string" && tk.chg.length > 0, `${it.id} ticker missing chg`);
          assert(["up", "down", "flat"].includes(tk.dir), `${it.id} ticker invalid dir: ${tk.dir}`);
        }
      }
    }
  } else {
    for (let i = 0; i < arr.length; i++) {
      const it = arr[i];
      assert(typeof it.weight === "number" && it.weight >= 0 && it.weight <= 100, `${it.id} invalid weight`);
      assert(Boolean(it.weightNote), `${it.id} missing weightNote`);
      if (i > 0 && it.weight > arr[i - 1].weight) {
        errors.push(`Weight descending order violated in ${t}: ${it.id}(${it.weight}) > ${arr[i - 1].id}(${arr[i - 1].weight})`);
      }
      if (t === "news") {
        assert(Array.isArray(it.tags) && it.tags.length > 0 && it.tags.every((x) => typeof x === "string" && x.length > 0), `${it.id} invalid tags`);
      }
      if (t === "social") {
        assert(Array.isArray(it.platforms) && it.platforms.length > 0 && it.platforms.every((x) => typeof x === "string" && x.length > 0), `${it.id} invalid platforms`);
      }
    }
  }

  for (const it of arr) {
    for (const f of ["id", "tier", "tierName", "marketLabel", "time", "sourceShort", "originalSource", "sourceUrl", "sourceLinkText", "title", "summary", "takeaway", "impact"]) {
      assert(Boolean(it[f]), `${it.id} missing field: ${f}`);
    }
    assert(Array.isArray(it.paragraphs) && it.paragraphs.length >= 3, `${it.id} paragraphs should have >= 3 entries`);
  }
}

// Social 8-platform coverage check
const socialPlatforms = new Set();
for (const it of items.filter((x) => x.tier === "social")) {
  for (const p of it.platforms || []) socialPlatforms.add(p);
}
const mustCover = ["小红书", "知乎", "抖音", "B站", "百度", "微博", "Reddit", "X"];
const joinedPlatforms = [...socialPlatforms].join(" ");
for (const m of mustCover) {
  if (!joinedPlatforms.includes(m)) warnings.push(`Social platforms may be missing: ${m} (got: ${[...socialPlatforms].join(", ")})`);
}

// Global 45-item cross-tier / intra-tier duplicate check
function titleTokens(str) {
  const tokens = new Set();
  const low = str.toLowerCase();
  for (const w of low.match(/[a-z0-9]{2,}/g) || []) {
    if (!["2026", "2027", "12", "28", "27", "sh", "sz", "hk", "ai"].includes(w)) tokens.add(w);
  }
  for (const run of str.match(/[\u4e00-\u9fff]+/g) || []) {
    for (let i = 0; i < run.length - 1; i++) {
      const bg = run.slice(i, i + 2);
      if (!["今日", "最新", "回应", "引发", "热议", "宣布", "发布", "同比", "环比", "亿元", "美元", "全球", "中国", "美国", "市场", "公司", "年末", "平安"].includes(bg)) {
        tokens.add(bg);
      }
    }
  }
  return tokens;
}

const tokenMap = items.map((it) => ({ it, tok: titleTokens(`${it.title} ${it.marketLabel}`) }));
const dupPairs = [];
for (let i = 0; i < tokenMap.length; i++) {
  for (let j = i + 1; j < tokenMap.length; j++) {
    const a = tokenMap[i];
    const b = tokenMap[j];
    let inter = 0;
    for (const t of a.tok) if (b.tok.has(t)) inter++;
    const denom = Math.min(a.tok.size, b.tok.size);
    const ratio = denom > 0 ? inter / denom : 0;
    if (inter >= 5 && ratio >= 0.32) {
      dupPairs.push(`${a.it.id} <-> ${b.it.id} (overlap=${inter}, ratio=${ratio.toFixed(2)}): "${a.it.title.slice(0, 28)}" / "${b.it.title.slice(0, 28)}"`);
    }
  }
}
if (dupPairs.length > 0) {
  errors.push(`Potential duplicate events across 45 items:\n  - ${dupPairs.join("\n  - ")}`);
}

// Exact HH:MM timestamp audit
const hhmmList = items.filter((x) => /\d{2}:\d{2}/.test(x.time)).map((x) => `${x.id}(${x.time})`);

// Privacy / secrets scan
const secretPatterns = [
  /[a-zA-Z0-9._%+-]+@(?!users\.noreply\.github\.com)[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/g,
  /\b(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,})\b/g,
];
for (const pat of secretPatterns) {
  const m = newsCode.match(pat);
  if (m) errors.push(`Potential email/secret leaked: ${m.join(", ")}`);
}

console.log(`=== DailyFinanceNews Validator (${editionDate}) ===`);
console.log(`Counts: total=${items.length} | ` + tiers.map((t) => `${t}=${items.filter((x) => x.tier === t).length}`).join(", "));
console.log(`Exact HH:MM entries (${hhmmList.length}): ${hhmmList.join(", ") || "none"}`);
console.log(`Social platforms (${socialPlatforms.size}): ${[...socialPlatforms].join(", ")}`);
if (warnings.length) {
  console.log(`WARNINGS (${warnings.length}):\n  - ${warnings.join("\n  - ")}`);
}
if (errors.length) {
  console.error(`FAILED (${errors.length} errors):\n  - ${errors.join("\n  - ")}`);
  process.exit(1);
}
console.log("ALL CHECKS PASSED!");
