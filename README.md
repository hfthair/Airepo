# Burnaby (SD41) & Coquitlam (SD43) School Zones Map

大温地区 **Burnaby (SD41)** 与 **Coquitlam / Tri-Cities (SD43)** 公立学校学区交互地图（单文件自包含静态网页）。

## 功能特点

- **118 所公立学校覆盖**：88 所小学（Elementary）、14 所初中（Middle）、16 所高中（Secondary），支持学区图层切换。
- **双语校情与官方核验**：英文校名与地名、已核对官网的中文简介，以及官方 School Locator 直达链接。
- **双评分口径切换**（`BC 教育部最新` / `Fraser 榜单`）：
  - **BC 教育部最新**（默认，全省公校百分位 P1–P99）：数据来源于 BC 教育部开放数据（`catalogue.data.gov.bc.ca`），高中采用 `2024/25` 省毕业统考（Numeracy 10 / Literacy 10 / Literacy 12，16/16 校）+ 6 年毕业率，初中（14/14）与小学（87/88）采用 `2025/26` Grade 4/7 FSA 省统考，包含 4–5 年历史趋势。
  - **Fraser 榜单**（0–10 分制）：小学 2024 报告（65 所核实公校），高中 2018–19 末次报告（16 校，2019 后停更），初中无排名（N/A）。
- **流畅地图体验**：60fps 平滑缩放，支持在线 Google Maps / Satellite / Clean 底图（最高 Zoom 19）及内嵌离线底图兜底，适配 PC 全屏与手机端浏览。

## 仓库文件

- `index.html`：单文件自包含网页应用
- `.nojekyll`：禁用 GitHub Pages 的 Jekyll 构建以直接发布静态页面

## 部署方式

本仓库为纯静态站点，根目录即为发布目录（`/`），可直接通过 **GitHub Pages** 或 **Cloudflare Pages** 托管。
