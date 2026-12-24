# 每日综合与财经早报（GitHub Pages 托管版）

纯静态零构建每日财经与综合早报，支持 **GitHub Pages 在线托管**、**按日期分享链接（`?date=YYYY-MM-DD`）** 与 **一键导出单文件离线快照（`.html`）**。

## 目录结构

```text
DailyFinanceNews/
├── index.html                        # 固定版面模板（含期数切换、复制分享链接、一键导出离线快照）
├── news_data.js                      # 当日最新数据文件
├── archive/
│   ├── manifest.js                   # 历史归档日期索引（降序）
│   ├── 2026-12-24.js                 # 每日归档数据
│   └── 2026-12-23.js
├── .nojekyll                         # 禁用 Jekyll 加速 GitHub Pages 静态发布
├── .github/workflows/deploy-pages.yml # GitHub Actions 自动部署配置
└── UPDATE_SPEC.md                    # 每日 08:35 自动联网更新规范
```

## 首次部署到 GitHub Pages（3 步）

1. 在 GitHub 新建一个公开仓库（例如 `DailyFinanceNews`，主分支 `main`）。
2. 在本目录打开终端推送代码：
   ```powershell
   git init -b main
   git add .
   git commit -m "init: daily finance briefing"
   git remote add origin https://github.com/<你的用户名>/DailyFinanceNews.git
   git push -u origin main
   ```
3. 打开仓库 **Settings → Pages → Build and deployment → Source**：
   - 选择 **GitHub Actions**（已内置 `.github/workflows/deploy-pages.yml`），约 30 秒后即可通过 `https://<你的用户名>.github.io/DailyFinanceNews/` 访问；
   - 或直接选择 **Deploy from a branch** → `main` / `/ (root)`（已内置 `.nojekyll`，同样开箱即用）。

## 日常更新与转发方式

- **每日推送更新**：每日早报更新完 `news_data.js`、`archive/YYYY-MM-DD.js` 与 `archive/manifest.js` 后，执行：
  ```powershell
  git add news_data.js archive/
  git commit -m "chore: daily briefing 2026-12-24"
  git push
  ```
- **转发当日在线链接**：打开网页右上角点击「复制当日链接」，生成类似 `https://<你的用户名>.github.io/DailyFinanceNews/?date=2026-12-24` 的固定链接，微信/飞书直接点开即可。
- **转发离线单文件快照**：点击右上角「导出当日快照 (.html)」，直接下载独立的 `YYYY-MM-DD-每日早报.html` 文件发给他人，无需联网、双击即看且完整保留搜索与详文弹窗交互。
