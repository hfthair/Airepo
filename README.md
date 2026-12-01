# Metro Vancouver School Zones Map · 大温五区学区交互地图

大温哥华五大核心公立学区交互式划片地图（在线访问：https://hfthair.github.io/Airepo/），采用**按学区拆分 JSON 异步按需加载**架构，支持顶部一键切换区域与跨区横向对比。

## 覆盖范围（共 378 所公立学校）

| 学区 | 区域 | 学制 | 高中 | 初中 | 小学 | 合计 | 划片边界来源 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| **SD39** | Vancouver 温哥华 | 两级制 (K–7 / 8–12) | 18 | — | 73 | **91** | VSB 2026 官方 GIS Shapefile |
| **SD41** | Burnaby 本拿比 | 两级制 (K–7 / 8–12) | 8 | — | 41 | **49** | 官方校址 + SD41 行政边界 |
| **SD43** | Coquitlam / Tri-Cities 高贵林三联市 | 三级制 (K–5 / 6–8 / 9–12) | 8 | 14 | 47 | **69** | 官方校址 + SD43 行政边界 |
| **SD38** | Richmond 列治文 | 两级制 (K–7 / 8–12) | 10 | — | 38 | **48** | SD38 2026–27 官方边界图 + 干道网格 |
| **SD36** | Surrey / White Rock 素里/白石 | 两级制 (K–7 / 8–12) | 21 | — | 100 | **121** | Surrey Schools 2026 官方 Baragar GIS |
| **总计** | **大温五区** | — | **65** | **14** | **299** | **378** | — |

## 双评分口径随时切换

地图顶部 `Secondary / Middle / Elementary` 下方提供 **评分口径：`[BC 教育部最新]` | `[Fraser 榜单]`** 一键切换：

- **BC 教育部最新**（默认，全省公校百分位 `P1–P99`）：直接基于 BC 省教育部开放数据（`catalogue.data.gov.bc.ca`）计算：
  - 高中（65/65 校）：`2024/25` 省毕业统考（Numeracy 10 / Literacy 10 / Literacy 12）+ 学区 6 年毕业率 + 4 年真实走势；
  - 初中（14/14 校）与小学（292/299 校）：`2025/26` Grade 4/7 FSA 省统考 + 5 年真实走势。
- **Fraser 榜单**（`0–10` 分制）：
  - 小学：Fraser Institute **2026 最新报告**（全省 1,032 校，覆盖五区 277 所核实公校）；
  - 高中：Fraser Institute **2018–19 末次报告**（全省 252 校，2019 年后已停更；2018 后新建的 Grandview Heights / Salish 无历史分）；
  - 初中：Fraser 不对 BC 初中单独排名（`N/A`）。

## 主要功能

- **按学区异步加载与缓存**：首次打开快速加载全大温学校索引与边界，切换任意单个学区（`Vancouver` / `Burnaby` / `Coquitlam` / `Richmond` / `Surrey` / `All 五区`）秒级响应并平滑飞抵；支持 URL 参数直达（如 `?district=SD39`）。
- **跨区搜索与横向对比**：支持在 378 所公校中任意搜索、筛选（前 20% 名校 / AP & IB / French Immersion / Mandarin 双语），并可将不同学区的最多 3 所学校加入对比矩阵。
- **点图查区 & 实景地址定位**：开启「点图查区」或搜索街道门牌号，即刻匹配对口小学 / 初中 / 高中并提供各学区官方 School Locator 直达链接。
- **60fps 流畅缩放 & 多底图**：硬件加速 Canvas 渲染，支持 Google Maps / Satellite 卫星 / Clean 简洁底图（Zoom 19），适配桌面全屏与手机端。

## 仓库结构

- `index.html`：应用主入口
- `assets/`：`style.css`、`leaflet.min.js`、`app.js`
- `data/`：`manifest.json`、`districts.geojson`、`schools_index.json` 以及按学区拆分的 `SD39.json`、`SD41.json`、`SD43.json`、`SD38.json`、`SD36.json`
- `scripts/`：`build_sd38_geo.py`、`build_all_districts.py`（数据构建与核验脚本）
