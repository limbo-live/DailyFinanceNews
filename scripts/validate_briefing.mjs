#!/usr/bin/env node
/**
 * DailyFinanceNews Automated Validator (Horizon-Aligned Scoring + Dynamic Caps).
 * Verifies JS syntax, schema parity, 3x5 marketGroups order, upcomingCalendar,
 * dynamic per-tier range (5..9, total 25..45, allow underfill below 9), Horizon profile &
 * 0-10 threshold (>= 5.0 / profile threshold), isHot alignment, weight mapping,
 * global cross-tier deduplication, timestamp hard rules, and privacy.
 *
 * Usage:
 *   node scripts/validate_briefing.mjs [YYYY-MM-DD] [--strict-scoring]
 */

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoDir = path.resolve(__dirname, "..");

const cliArgs = process.argv.slice(2);
const strictScoringFlag = cliArgs.includes("--strict-scoring");
const targetDate = cliArgs.find((a) => !a.startsWith("--")) || null;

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

// 1. Load and validate Horizon scoring config + profile files
const scoringConfigPath = path.join(repoDir, "scoring", "scoring_config.json");
let scoringCfg = null;
assert(fs.existsSync(scoringConfigPath), "Missing scoring/scoring_config.json");
if (fs.existsSync(scoringConfigPath)) {
  try {
    scoringCfg = JSON.parse(fs.readFileSync(scoringConfigPath, "utf8"));
  } catch (e) {
    errors.push(`Invalid JSON in scoring/scoring_config.json: ${e.message}`);
  }
}

const profileSettings = scoringCfg?.processing?.profile_settings || {};
const knownProfiles = new Set(Object.keys(profileSettings));
if (scoringCfg?.processing?.profiles_dir) {
  const profilesDir = path.join(repoDir, scoringCfg.processing.profiles_dir);
  for (const pid of knownProfiles) {
    for (const fname of ["profile.json", "match.md", "analysis.md"]) {
      const fpath = path.join(profilesDir, pid, fname);
      assert(fs.existsSync(fpath), `Missing profile file: ${scoringCfg.processing.profiles_dir}/${pid}/${fname}`);
    }
  }
}

const scaleCfg = scoringCfg?.scale || { min: 0, max: 10, weight_multiplier: 10, weight_tolerance: 5 };
const digestCfg = scoringCfg?.digest || {};
const minTotalItems = typeof digestCfg.min_total_items === "number" ? digestCfg.min_total_items : 25;
const maxTotalItems = typeof digestCfg.max_total_items === "number" ? digestCfg.max_total_items : 45;
const allowUnderfill = digestCfg.allow_underfill !== false;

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
const bigEquityMoves = [];
const moveThreshold = scoringCfg?.guardrails?.market_move_coverage_threshold_pct ?? 1.5;
if (Array.isArray(data.marketGroups) && data.marketGroups.length === 3) {
  for (let g = 0; g < 3; g++) {
    const grpItems = data.marketGroups[g].items || [];
    assert(grpItems.length === 5, `marketGroups[${g}] must have 5 items, got ${grpItems.length}`);
    const gotCodes = grpItems.map((x) => x.code);
    assert(
      JSON.stringify(gotCodes) === JSON.stringify(expectedCodes[g]),
      `marketGroups[${g}] code order mismatch: ${JSON.stringify(gotCodes)} vs ${JSON.stringify(expectedCodes[g])}`
    );
    if (g < 2) {
      for (const m of grpItems) {
        if (typeof m.change === "number" && Math.abs(m.change) >= moveThreshold) {
          bigEquityMoves.push(`${m.name}(${m.changeText})`);
        }
      }
    }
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

// Items dynamic range (5..9 per tier, 25..45 total) + Horizon scoring checks
const items = data.items || [];
assert(
  items.length >= minTotalItems && items.length <= maxTotalItems,
  `Total items must be within [${minTotalItems}, ${maxTotalItems}], got ${items.length}`
);
const ids = new Set(items.map((x) => x.id));
assert(ids.size === items.length, "Duplicate item IDs detected");

const autoStrictFromDate = "2026-12-30";
const hasAnyHorizonField = Boolean(data.scoringSystem) || items.some((x) => typeof x.horizonScore === "number" || Boolean(x.horizonProfile));
const enforceScoring = strictScoringFlag || hasAnyHorizonField || editionDate >= autoStrictFromDate;
if (!enforceScoring) {
  warnings.push("Legacy edition without horizonScore fields; pass --strict-scoring to require Horizon fields on new editions");
}

const tiers = ["macro", "industry", "stock", "news", "social"];
const tierSummary = [];

for (const t of tiers) {
  const arr = items.filter((x) => x.tier === t);
  const tCfg = digestCfg.tiers?.[t] || { max_items: 9, min_items: 5, threshold: 5.0, scoring_mode: t === "social" ? "cross_platform_heat" : "horizon" };
  const scoringMode = tCfg.scoring_mode || (t === "social" ? "cross_platform_heat" : "horizon");
  const maxItems = typeof tCfg.max_items === "number" ? tCfg.max_items : 9;
  const minItems = allowUnderfill ? (typeof tCfg.min_items === "number" ? tCfg.min_items : 5) : maxItems;

  assert(
    arr.length >= minItems && arr.length <= maxItems,
    `Tier ${t} item count must be within [${minItems}, ${maxItems}], got ${arr.length}`
  );

  const scoredVals = [];
  const weightVals = [];

  if (["macro", "industry", "stock"].includes(t)) {
    let seenNonHot = false;
    for (let i = 0; i < arr.length; i++) {
      const it = arr[i];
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

      if (enforceScoring && i > 0) {
        const prev = arr[i - 1];
        if (Boolean(prev.isHot) === Boolean(it.isHot) && typeof prev.horizonScore === "number" && typeof it.horizonScore === "number") {
          if (it.horizonScore > prev.horizonScore) {
            errors.push(`horizonScore descending order violated in ${t}: ${it.id}(${it.horizonScore}) > ${prev.id}(${prev.horizonScore})`);
          }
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

    // Warn on synthetic arithmetic weight sequences (e.g. 96, 94, 92, 90...)
    if (arr.length >= 5) {
      const diffs = [];
      for (let i = 1; i < arr.length; i++) diffs.push(arr[i - 1].weight - arr[i].weight);
      if (diffs[0] > 0 && diffs.every((d) => d === diffs[0])) {
        warnings.push(`Tier ${t} weights form an exact arithmetic sequence (step -${diffs[0]}): verify scores are independently assessed`);
      }
    }
  }

  for (const it of arr) {
    for (const f of ["id", "tier", "tierName", "marketLabel", "time", "sourceShort", "originalSource", "sourceUrl", "sourceLinkText", "title", "summary", "takeaway", "impact"]) {
      assert(Boolean(it[f]), `${it.id} missing field: ${f}`);
    }
    assert(Array.isArray(it.paragraphs) && it.paragraphs.length >= 3, `${it.id} paragraphs should have >= 3 entries`);

    if (enforceScoring && scoringMode === "horizon") {
      assert(typeof it.horizonProfile === "string" && knownProfiles.has(it.horizonProfile), `${it.id} invalid or missing horizonProfile: ${it.horizonProfile}`);
      if (Array.isArray(tCfg.candidate_profiles) && it.horizonProfile && !tCfg.candidate_profiles.includes(it.horizonProfile)) {
        warnings.push(`${it.id} uses profile "${it.horizonProfile}" outside tier ${t} candidates [${tCfg.candidate_profiles.join(", ")}]`);
      }

      assert(
        typeof it.horizonScore === "number" && Number.isFinite(it.horizonScore) && it.horizonScore >= scaleCfg.min && it.horizonScore <= scaleCfg.max,
        `${it.id} invalid or missing horizonScore (expected ${scaleCfg.min}-${scaleCfg.max}): ${it.horizonScore}`
      );
      assert(typeof it.horizonReason === "string" && it.horizonReason.trim().length > 0, `${it.id} missing horizonReason`);

      if (typeof it.horizonScore === "number") {
        scoredVals.push(it.horizonScore);
        const profThresh = profileSettings[it.horizonProfile]?.threshold ?? 5.0;
        const tierThresh = typeof tCfg.threshold === "number" ? tCfg.threshold : 5.0;
        const effectiveThresh = Math.max(profThresh, tierThresh);
        assert(
          it.horizonScore >= effectiveThresh,
          `${it.id} horizonScore ${it.horizonScore} is below threshold ${effectiveThresh} (tier=${t}, profile=${it.horizonProfile})`
        );

        if (typeof tCfg.hot_threshold === "number") {
          const shouldBeHot = it.horizonScore >= tCfg.hot_threshold;
          assert(
            Boolean(it.isHot) === shouldBeHot,
            `${it.id} isHot=${Boolean(it.isHot)} disagrees with horizonScore=${it.horizonScore} vs hot_threshold=${tCfg.hot_threshold}`
          );
        }

        if (tCfg.weight_from_score && typeof it.weight === "number") {
          const expectedWeight = Math.round(it.horizonScore * (scaleCfg.weight_multiplier || 10));
          const tol = scaleCfg.weight_tolerance ?? 5;
          assert(
            Math.abs(it.weight - expectedWeight) <= tol,
            `${it.id} weight=${it.weight} diverges from horizonScore*10 (${expectedWeight}) beyond ±${tol}`
          );
        }
      }
    } else if (enforceScoring && scoringMode === "cross_platform_heat") {
      const minW = typeof tCfg.min_weight === "number" ? tCfg.min_weight : (scoringCfg?.social_heat_scale?.min_weight_threshold ?? 55);
      if (typeof it.weight === "number") {
        weightVals.push(it.weight);
        assert(it.weight >= minW, `${it.id} heat weight ${it.weight} is below social min_weight ${minW}`);
      }
    }
  }

  let avgStr = "";
  if (scoredVals.length) avgStr = ` avg=${(scoredVals.reduce((s, v) => s + v, 0) / scoredVals.length).toFixed(2)}`;
  else if (weightVals.length) avgStr = ` avgW=${(weightVals.reduce((s, v) => s + v, 0) / weightVals.length).toFixed(1)}`;
  tierSummary.push(`${t}=${arr.length}/${maxItems}${avgStr}`);
}

// Social 8-platform coverage check (advisory warning under dynamic caps)
const socialPlatforms = new Set();
const socialItems = items.filter((x) => x.tier === "social");
for (const it of socialItems) {
  for (const p of it.platforms || []) socialPlatforms.add(p);
}
if (socialItems.length > 0) {
  const mustCover = ["小红书", "知乎", "抖音", "B站", "百度", "微博", "Reddit", "X"];
  const joinedPlatforms = [...socialPlatforms].join(" ");
  const missingPlatforms = mustCover.filter((m) => !joinedPlatforms.includes(m));
  if (missingPlatforms.length > 0) {
    warnings.push(`Social platforms not present in surviving items (${socialItems.length} items): ${missingPlatforms.join(", ")}`);
  }
}

if (bigEquityMoves.length > 0) {
  warnings.push(`Notable equity index moves (>=${moveThreshold}%): ${bigEquityMoves.join(", ")} — ensure driver coverage in macro/stock`);
}

// Global cross-tier / intra-tier duplicate check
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
  errors.push(`Potential duplicate events across ${items.length} items:\n  - ${dupPairs.join("\n  - ")}`);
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
console.log(`Scoring mode: ${enforceScoring ? "4+1 Dual-Track (Horizon + SocialHeat)" : "Legacy compatible"} | Config: ${scoringCfg?.schema_version || "none"}`);
console.log(`Counts: total=${items.length} (allowed ${minTotalItems}-${maxTotalItems}) | ${tierSummary.join(", ")}`);
console.log(`Exact HH:MM entries (${hhmmList.length}): ${hhmmList.join(", ") || "none"}`);
console.log(`Social platforms (${socialPlatforms.size}): ${[...socialPlatforms].join(", ") || "none"}`);
if (warnings.length) {
  console.log(`WARNINGS (${warnings.length}):\n  - ${warnings.join("\n  - ")}`);
}
if (errors.length) {
  console.error(`FAILED (${errors.length} errors):\n  - ${errors.join("\n  - ")}`);
  if (enforceScoring) {
    console.error("Hint: Follow scoring/scoring_config.json (5-9 items/tier; macro/industry/stock/news use Horizon >=5.0, science-news >=5.5; social uses independent cross-platform heat weight >=55).");
  }
  process.exit(1);
}
console.log("ALL CHECKS PASSED!");
