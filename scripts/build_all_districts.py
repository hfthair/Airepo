#!/usr/bin/env python3
"""
Master data pipeline for the Metro Vancouver School Zones Map (5 Districts):
  - SD41 Burnaby (preserved verified data + unified Fraser 2026 Elem)
  - SD43 Coquitlam / Tri-Cities (preserved verified data + unified Fraser 2026 Elem)
  - SD39 Vancouver (Official 2026 VSB Shapefiles + BC Ministry + Fraser)
  - SD38 Richmond (Official 2026-27 Catchment Map Polygons + BC Ministry + Fraser)
  - SD36 Surrey / White Rock (Official 2026 Baragar GIS + BC Ministry + Fraser)

Outputs:
  data/manifest.json
  data/districts.geojson
  data/schools_index.json
  data/SD41.json, data/SD43.json, data/SD39.json, data/SD38.json, data/SD36.json
"""
import csv, glob, json, math, os, re, unicodedata
from collections import defaultdict
import shapefile
from pyproj import Transformer
from shapely.geometry import shape, Point, Polygon, MultiPolygon, mapping
from shapely.ops import unary_union

REPO = "/home/antigravity/hfthair/Airepo"
OUT = f"{REPO}/data"
RAW = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/cbaabb4c-0c60-4c21-b376-dbfd6cb28036/scratch/raw"
WORK = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/cbaabb4c-0c60-4c21-b376-dbfd6cb28036/scratch/work"
os.makedirs(OUT, exist_ok=True)

PALETTE = [
    "#2563EB", "#7C3AED", "#059669", "#D97706", "#DC2626",
    "#0891B2", "#4F46E5", "#16A34A", "#EA580C", "#9333EA",
    "#0284C7", "#BE123C", "#0D9488", "#B45309", "#4338CA",
    "#15803D", "#C2410C", "#6D28D9", "#0369A1", "#9F1239",
]

# ---------------------------------------------------------------------------
# Normalization & Geometry helpers
# ---------------------------------------------------------------------------
def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))

def norm_key(s):
    s = strip_accents(s).lower()
    s = s.replace("’", "'").replace("`", "'").replace("–", "-").replace("—", "-")
    # Handle Indigenous / renamed VSB names cleanly
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\b(ecole|elementaire|secondaire|school|community|elementary|secondary|junior|senior|middle|public|traditional)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def norm_strict(s):
    s = strip_accents(s).lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\b(ecole|elementaire|secondaire|school)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def slugify(s):
    s = strip_accents(s).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s

def round_coords(obj, prec=5):
    if isinstance(obj, float):
        return round(obj, prec)
    if isinstance(obj, list):
        return [round_coords(x, prec) for x in obj]
    return obj

def simplify_geom(geom, tol=0.00018, prec=5):
    g = geom.buffer(0)
    if tol > 0:
        g = g.simplify(tol, preserve_topology=True)
    if isinstance(g, MultiPolygon):
        parts = [p for p in g.geoms if p.area > 1e-7]
        if len(parts) == 1:
            g = parts[0]
        elif parts:
            g = MultiPolygon(parts)
    m = mapping(g)
    m["coordinates"] = round_coords(m["coordinates"], prec)
    return m

def pct_rank(val, all_vals):
    n = len(all_vals)
    if n <= 1: return 50
    below = sum(1 for v in all_vals if v < val)
    eq = sum(1 for v in all_vals if v == val)
    return max(1, min(99, round(100.0 * (below + 0.5 * eq) / n)))

# ---------------------------------------------------------------------------
# 1. Load BC Ministry Open Data (Grad 2024/25, FSA 2025/26, Completion 2024/25)
# ---------------------------------------------------------------------------
def load_bc_ministry():
    # Completion rates 2024/2025
    comp = {}
    with open(f"{RAW}/completion.csv", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            if (row["YEAR_6_OF_COHORT"] == "2024/2025"
                and row["DATA_LEVEL"] == "District Level"
                and row["SUB_POPULATION"] == "All Students"
                and row["FACILITY_TYPE"] == "All Facility Types"
                and row["COMPLETION_RATE_MODEL"] == "6 Year Completion"
                and row["PUBLIC_OR_INDEPENDENT"] == "Public School"):
                dn = row["DISTRICT_NUMBER"].lstrip("0")
                if dn in ("36", "38", "39", "41", "43"):
                    comp[f"SD{dn}"] = round(float(row["ESTIMATED_COMPLETION_RATE"]), 1)

    # Grad Assessments (2021/2022 .. 2024/2025)
    grad_years = ["2021/2022", "2022/2023", "2023/2024", "2024/2025"]
    grad_prov = {}
    grad_data = defaultdict(dict) # (yr, ass) -> {(sd, snum, sname): {mean, profPct, writers}}
    with open(f"{RAW}/grad.csv", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            if row["SUB_POPULATION"] != "All Students" or row["ASSESSMENT_LANGUAGE"] != "English":
                continue
            yr, ass = row["SCHOOL_YEAR"], row["GRADUATION_ASSESSMENT"]
            if yr not in grad_years or ass not in ("Numeracy Assessment 10", "Literacy Assessment 10", "Literacy Assessment 12"):
                continue
            try:
                w = int(row["NUMBER_WRITERS"])
                sc = float(row["SCORE"])
            except:
                continue
            if w <= 0: continue
            mean = round(sc / w, 2)
            if row["DATA_LEVEL"] == "Province Level" and row["PUBLIC_OR_INDEPENDENT"] == "Public School":
                grad_prov[(yr, ass)] = mean
            elif row["DATA_LEVEL"] == "School Level" and row["PUBLIC_OR_INDEPENDENT"] == "Public School":
                try:
                    prof_pct = round(100.0 * (int(row["NUMBER_PROFICIENT"]) + int(row["NUMBER_EXTENDING"])) / w, 1)
                except:
                    prof_pct = None
                dn = str(int(row["DISTRICT_NUMBER"]))
                key = (f"SD{dn}", row["SCHOOL_NUMBER"].strip().zfill(8), row["SCHOOL_NAME"].strip())
                grad_data[(yr, ass)][key] = {"mean": mean, "profPct": prof_pct, "writers": w}

    # Precompute provincial distributions for grad
    grad_vals = {k: [v["mean"] for v in d.values()] for k, d in grad_data.items()}

    # Build per-school grad objects for SD36/38/39/41/43
    grad_schools = {} # (sd, snum) and (sd, norm_name) -> bc dict
    all_grad_keys = set()
    for (yr, ass), d in grad_data.items():
        for k in d:
            if k[0] in ("SD36", "SD38", "SD39", "SD41", "SD43"):
                all_grad_keys.add(k)
    # Group by (sd, snum) -> latest name
    by_snum = {}
    for sd, snum, sname in sorted(all_grad_keys):
        by_snum[(sd, snum)] = sname

    ass_map = [("num10", "Numeracy Assessment 10"), ("lit10", "Literacy Assessment 10"), ("lit12", "Literacy Assessment 12")]
    for (sd, snum), sname in by_snum.items():
        # Find matching key across years (by snum)
        def get_rec(yr, ass):
            for k, v in grad_data[(yr, ass)].items():
                if k[0] == sd and k[1] == snum:
                    return v
            return None

        # Compute trend over 4 years
        trend, trend_yrs = [], []
        latest_details = {}
        latest_yr_label = None
        for yr in grad_years:
            yr_short = yr[:5] + yr[7:]
            dets = {}
            for ak, an in ass_map:
                r = get_rec(yr, an)
                if r:
                    dets[ak] = {
                        "mean": r["mean"],
                        "provMean": grad_prov.get((yr, an)),
                        "pct": pct_rank(r["mean"], grad_vals[(yr, an)]),
                        "profPct": r["profPct"],
                        "writers": r["writers"],
                    }
            if dets:
                num_p = dets["num10"]["pct"] if "num10" in dets else None
                lit_ps = [dets[k]["pct"] for k in ("lit10", "lit12") if k in dets]
                lit_p = round(sum(lit_ps) / len(lit_ps)) if lit_ps else None
                parts = [p for p in (num_p, lit_p) if p is not None]
                bc_p = round(sum(parts) / len(parts)) if parts else None
                if bc_p is not None:
                    trend.append(bc_p)
                    trend_yrs.append(yr_short)
                    latest_details = dets
                    latest_yr_label = yr_short
        if not trend:
            continue
        num_p = latest_details["num10"]["pct"] if "num10" in latest_details else None
        lit_ps = [latest_details[k]["pct"] for k in ("lit10", "lit12") if k in latest_details]
        lit_p = round(sum(lit_ps) / len(lit_ps)) if lit_ps else None
        bc_obj = {
            "code": [sd, sname.lower()],
            "year": latest_yr_label,
            "type": "grad",
            "bcPct": trend[-1],
            "numPct": num_p,
            "litPct": lit_p,
            "details": latest_details,
            "trend": trend,
            "trendYears": trend_yrs,
            "districtGradRate": comp.get(sd),
        }
        grad_schools[(sd, snum)] = bc_obj
        grad_schools[(sd, norm_strict(sname))] = bc_obj
        grad_schools[(sd, norm_key(sname))] = bc_obj

    # FSA (2021/2022 .. 2025/2026)
    fsa_years = ["2021/2022", "2022/2023", "2023/2024", "2024/2025", "2025/2026"]
    fsa_prov = {}
    fsa_data = defaultdict(dict)
    with open(f"{RAW}/fsa.csv", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            if row["SUB_POPULATION"] != "All Students": continue
            yr, gr, sk = row["SCHOOL_YEAR"], row["GRADE"].lstrip("0"), row["FSA_SKILL_CODE"]
            if yr not in fsa_years or gr not in ("4", "7") or sk not in ("Literacy", "Numeracy"):
                continue
            try:
                avg = round(float(row["AVG_SCORE"]), 1)
                w = int(row["NUMBER_WRITERS"])
            except:
                continue
            if w <= 0: continue
            if row["DATA_LEVEL"] == "Province Level" and row["PUBLIC_OR_INDEPENDENT"] == "Public School":
                fsa_prov[(yr, gr, sk)] = avg
            elif row["DATA_LEVEL"] == "School Level" and row["PUBLIC_OR_INDEPENDENT"] == "Public School":
                try:
                    ont_pct = round(100.0 * (int(row["NUMBER_ONTRACK"]) + int(row["NUMBER_EXTENDING"])) / w, 1)
                except:
                    ont_pct = None
                dn = str(int(row["DISTRICT_NUMBER"]))
                key = (f"SD{dn}", row["SCHOOL_NUMBER"].strip().zfill(8), row["SCHOOL_NAME"].strip())
                fsa_data[(yr, gr, sk)][key] = {"mean": avg, "writers": w, "onTrackPct": ont_pct}

    fsa_vals = {k: [v["mean"] for v in d.values()] for k, d in fsa_data.items()}
    all_fsa_keys = set()
    for _, d in fsa_data.items():
        for k in d:
            if k[0] in ("SD36", "SD38", "SD39", "SD41", "SD43"):
                all_fsa_keys.add(k)
    fsa_by_snum = {}
    for sd, snum, sname in sorted(all_fsa_keys):
        fsa_by_snum[(sd, snum)] = sname

    fsa_schools = {}
    fsa_slots = [("g4_lit", "4", "Literacy"), ("g4_num", "4", "Numeracy"), ("g7_lit", "7", "Literacy"), ("g7_num", "7", "Numeracy")]
    for (sd, snum), sname in fsa_by_snum.items():
        def get_frec(yr, gr, sk):
            for k, v in fsa_data[(yr, gr, sk)].items():
                if k[0] == sd and k[1] == snum:
                    return v
            return None
        trend, trend_yrs = [], []
        latest_details = {}
        latest_yr_label = None
        for yr in fsa_years:
            yr_short = yr[:5] + yr[7:]
            dets = {}
            for dk, gr, sk in fsa_slots:
                r = get_frec(yr, gr, sk)
                if r:
                    dets[dk] = {
                        "mean": r["mean"],
                        "provMean": fsa_prov.get((yr, gr, sk)),
                        "pct": pct_rank(r["mean"], fsa_vals[(yr, gr, sk)]),
                        "onTrackPct": r["onTrackPct"],
                        "writers": r["writers"],
                    }
            if dets:
                lits = [dets[k]["pct"] for k in ("g4_lit", "g7_lit") if k in dets]
                nums = [dets[k]["pct"] for k in ("g4_num", "g7_num") if k in dets]
                lit_p = round(sum(lits) / len(lits)) if lits else None
                num_p = round(sum(nums) / len(nums)) if nums else None
                parts = [p for p in (lit_p, num_p) if p is not None]
                bc_p = round(sum(parts) / len(parts)) if parts else None
                if bc_p is not None:
                    trend.append(bc_p)
                    trend_yrs.append(yr_short)
                    latest_details = dets
                    latest_yr_label = yr_short
        if not trend:
            continue
        lits = [latest_details[k]["pct"] for k in ("g4_lit", "g7_lit") if k in latest_details]
        nums = [latest_details[k]["pct"] for k in ("g4_num", "g7_num") if k in latest_details]
        bc_obj = {
            "code": [sd, sname.lower()],
            "year": latest_yr_label,
            "type": "fsa",
            "bcPct": trend[-1],
            "litPct": round(sum(lits) / len(lits)) if lits else None,
            "numPct": round(sum(nums) / len(nums)) if nums else None,
            "details": latest_details,
            "trend": trend,
            "trendYears": trend_yrs,
        }
        fsa_schools[(sd, snum)] = bc_obj
        fsa_schools[(sd, norm_strict(sname))] = bc_obj
        fsa_schools[(sd, norm_key(sname))] = bc_obj

    return grad_schools, fsa_schools, comp

# ---------------------------------------------------------------------------
# 2. Load Fraser Institute Scores (2026 Elementary + 2018-19 Secondary)
# ---------------------------------------------------------------------------
def load_fraser():
    fp = json.load(open(f"{WORK}/fraser_parsed.json"))
    CITY_TO_SD = {
        "Vancouver": "SD39",
        "Richmond": "SD38",
        "Surrey": "SD36",
        "White Rock": "SD36",
        "Burnaby": "SD41",
        "Coquitlam": "SD43",
        "Port Coquitlam": "SD43",
        "Port Moody": "SD43",
        "Anmore": "SD43",
    }
    fe = {}
    for x in fp["elem"]:
        sd = CITY_TO_SD.get(x["city"])
        if not sd: continue
        fe[(sd, norm_strict(x["name"]))] = x
        fe[(sd, norm_key(x["name"]))] = x
    fs = {}
    for x in fp["sec"]:
        sd = CITY_TO_SD.get(x["city"])
        if not sd: continue
        fs[(sd, norm_strict(x["name"]))] = x
        fs[(sd, norm_key(x["name"]))] = x
    return fe, fs

def lookup_by_name(d, sd, name, aliases=None, snum=None):
    if snum and (sd, snum) in d:
        return d[(sd, snum)]
    cands = [name] + (aliases or [])
    for c in cands:
        if (sd, norm_strict(c)) in d:
            return d[(sd, norm_strict(c))]
    for c in cands:
        nk = norm_key(c)
        if nk and (sd, nk) in d:
            return d[(sd, nk)]
    # Substring fallback for distinctive names (>= 5 chars)
    nk = norm_key(name)
    if len(nk) >= 5:
        matches = []
        for (ksd, kname), val in d.items():
            if ksd == sd and isinstance(kname, str) and not kname.isdigit() and len(kname) >= 5:
                if nk == kname or (len(nk) >= 7 and (nk in kname or kname in nk)):
                    matches.append((abs(len(kname) - len(nk)), val))
        if matches:
            matches.sort(key=lambda x: x[0])
            return matches[0][1]
    return None

# ---------------------------------------------------------------------------
# 3. Curated Official Metadata & Fact-Checked Chinese Guides
# ---------------------------------------------------------------------------

# SD39 Vancouver Secondary verified profiles (all 18 official VSB high schools)
SD39_SEC_PROFILES = {
    "University Hill Secondary": {
        "areas": ["UBC Campus", "Wesbrook Village", "University Endowment Lands", "Pacific Spirit"],
        "tags": ["AP Courses", "UBC Campus Neighbour", "Top Academic"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "UBC 校园核心高人气学术强校",
        "housing": "覆盖 UBC 校园、Wesbrook Village 与 UEL，新建高层公寓与联排密集，学术氛围浓厚，紧邻太平洋精神森林公园。",
        "introCn": "坐落于 UBC 大学校园核心的顶尖公立高中（Gr 8–12，全新现代化校舍），常年稳居大温公校学术第一梯队。开设丰富 AP 课程与理科拓展课程，与 UBC 共享学术文化氛围，数理与读写省考表现全温哥华领先。"
    },
    "Lord Byng Secondary": {
        "areas": ["West Point Grey", "Dunbar", "Jericho", "Alma"],
        "tags": ["Byng Arts Mini School", "AP Courses", "Top Academic"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温西最热门艺术与学术双强公校",
        "housing": "覆盖 West Point Grey 与北 Dunbar，成熟豪宅独立屋区为主，步行可达 Jericho 海滩与 West 10th 商业街。",
        "introCn": "温西最具代表性的老牌名校（Gr 8–12），以全温哥华著名的 Byng Arts Mini School（视觉艺术、管弦乐、合唱、戏剧、媒体艺术）及高学术水准闻名，开设多门 AP 课程，2018–19 Fraser 温哥华公校第一名，近年 BC 省考依然稳居全省前列。"
    },
    "Point Grey Secondary": {
        "areas": ["Kerrisdale", "Southlands", "Dunbar South"],
        "tags": ["Point Grey Mini School", "AP Courses", "Athletics & Arts"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Kerrisdale 核心名校（老牌西区社区）",
        "housing": "覆盖 Kerrisdale 商圈与 Southlands 马术社区，静谧独立屋与低层公寓并存，41st Ave 商业生活极便利。",
        "introCn": "位于 Kerrisdale 核心的历史名校（Gr 8–12），拥有竞争激烈的 Point Grey Mini School 资优班以及微积分、计算机、心理学等 AP 课程，音乐、戏剧与冰球/田径等体育传统深厚。"
    },
    "Magee Secondary": {
        "areas": ["Kerrisdale", "Maple Grove", "South Granville", "Oakridge West"],
        "tags": ["SPARTS Mini School", "AP Courses", "Choir & Theatre"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温西热门学术与体艺弹性名校",
        "housing": "覆盖 Kerrisdale 东侧、Maple Grove 与 Oakridge 西部，兼有优雅独立屋社区与 49th/Granville 便捷公交干线。",
        "introCn": "温西老牌学术强校（Gr 8–12），特色项目为全温闻名的 SPARTS Mini School（专为高水平竞技体育与专业艺术特长生提供弹性课表），同时开设 AP 课程与高水准合唱团/戏剧表演项目。"
    },
    "Prince of Wales Secondary": {
        "areas": ["Arbutus Ridge", "Quilchena", "Shaughnessy West", "MacKenzie Heights"],
        "tags": ["PW Mini School", "TREK Outdoor Ed", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Arbutus/Shaughnessy 核心低密度名校",
        "housing": "覆盖 Arbutus Ridge、Quilchena 与西 Shaughnessy，传统高档独立屋社区，Arbutus Greenway 绿道穿行。",
        "introCn": "位于 Arbutus Ridge 的温西传统强校（Gr 8–12），设有高选拔度 PW Mini School 资优项目以及大温独具特色的 TREK 十年级户外领导力与生态探索课程，同时开设多门 AP 课程。"
    },
    "Sir Winston Churchill Secondary": {
        "areas": ["Marpole", "Oakridge South", "South Cambie", "Marine Gateway"],
        "tags": ["IB Diploma", "French Immersion", "Ideal Mini School"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "温西唯一 IB + 法语沉浸双认证大校",
        "housing": "覆盖 Marpole、South Cambie 与 Marine Gateway 天车枢纽，独立屋、Cambie 走廊联排与天车高层公寓选择齐全。",
        "introCn": "温哥华规模最大、课程最全的明星公校之一（Gr 8–12），是 VSB 仅有的两所 IB Diploma 高中之一，同时也是温哥华三所高中 French Immersion 承接校之一（可修读 Bilingual IB 双语文凭），并设有 Ideal Mini School。"
    },
    "Eric Hamber Secondary": {
        "areas": ["Oakridge", "South Cambie", "Shaughnessy East", "False Creek South", "Fairview"],
        "tags": ["Challenge Studio Mini", "Mandarin Bilingual", "AP Courses", "New Seismic Building"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": True,
        "crowding": "Oakridge 焕新大校（2024 新校舍启用）",
        "housing": "覆盖 Oakridge Park、Cambie 走廊、Shaughnessy 东侧及南福溪，紧邻 Canada Line 天车与全新 Oakridge 商业中心。",
        "introCn": "2024 年启用全新现代化抗震教学楼的温西核心大校（Gr 8–12），设有 Hamber Challenge Studio Mini School、时装设计特色课程与丰富 AP 课程，同时是 VSB 两所承接 Mandarin Bilingual（中文双语）项目的中学之一。"
    },
    "Kitsilano Secondary": {
        "areas": ["Kitsilano", "Fairview West", "Arbutus North"],
        "tags": ["French Immersion", "AP Courses", "Modern Campus"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "Kitsilano 滨海高人气法语承接高中",
        "housing": "覆盖 Kitsilano 与西 Fairview，邻近海滩、West 4th 商业街与 Broadway 地铁延伸线，兼具特色老宅与现代公寓。",
        "introCn": "翻新后的现代化海滨社区大校（Gr 8–12），是温哥华仅有的三所高中 French Immersion（法语沉浸）承接校之一，提供 AP 课程与丰富的艺术、商科及体能发展项目。"
    },
    "King George Secondary": {
        "areas": ["West End", "Downtown Vancouver", "Coal Harbour", "Yaletown"],
        "tags": ["Catalyst Mini School", "Urban Campus", "Downtown Core"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温哥华市中心小而精社区高中",
        "housing": "覆盖温哥华 Downtown、West End、Coal Harbour 与 Yaletown，全高密度都市公寓与海滨步道生活圈。",
        "introCn": "坐落于 West End 与 Robson 街附近的市中心精品规模高中（Gr 8–12），以小校师生紧密互动著称，设有 Catalyst Mini School 资优拓展项目，适合居住在市中心与 Coal Harbour 的家庭。"
    },
    "Killarney Secondary": {
        "areas": ["Killarney", "Champlain Heights", "Fraserview", "River District"],
        "tags": ["Computer Science Mini School", "AP Courses", "Music & Fine Arts"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温东南规模最大、STEM 与音乐强校",
        "housing": "覆盖 Killarney、Champlain Heights 与新兴的 River District 河滨社区，兼有独立屋、联排与滨河新公寓。",
        "introCn": "温哥华东南部旗舰综合大校（Gr 8–12），以全 VSB 独一无二的 Computer Science Mini School（AI/机器学习/网络安全/机器人）及顶尖管弦乐音乐项目著称，开设丰富 AP 课程，是温东公校高分代表。"
    },
    "David Thompson Secondary": {
        "areas": ["Victoria-Fraserview", "Sunset East", "Killarney West"],
        "tags": ["Odyssey Mini School", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温东南大校，Odyssey 加速班受关注",
        "housing": "覆盖 Victoria-Fraserview 与东 Sunset，华人生活商铺餐饮便利，独立屋与后巷屋选择众多。",
        "introCn": "位于温东南的传统大型公立高中（Gr 8–12），核心亮点为 Odyssey Mini School（8–9 年级数理加速并衔接高年级 AP 课程），近年 BC 省毕业统考成绩在温东公校中稳步居前。"
    },
    "Vancouver Technical Secondary": {
        "areas": ["Renfrew-Collingwood", "Hastings-Sunrise South", "Grandview East"],
        "tags": ["French Immersion", "Flex Humanities Mini", "Summit Mini", "AP Courses"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "温东综合大校，双 Mini + 法语沉浸",
        "housing": "覆盖 Renfrew-Collingwood 与东 Broadway 走廊，交通四通八达，步行可达 Renfrew/Rupert 天车站。",
        "introCn": "拥有百年历史的温东核心综合大校（Gr 8–12），是温东唯一的高中 French Immersion（法语沉浸）承接校，同时设有 Flex Humanities 与 Summit 两大 Mini School 及丰富 AP 与工程技职课程。"
    },
    "Windermere Community Secondary": {
        "areas": ["Renfrew-Collingwood", "Joyce-Collingwood", "Boundary Corridor"],
        "tags": ["Leadership Mini School", "Mandarin Bilingual", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": True,
        "crowding": "Joyce-Collingwood 枢纽社区大校",
        "housing": "覆盖 Joyce-Collingwood 天车商圈与东侧 Boundary 沿线，高层公寓密集且生活机能成熟。",
        "introCn": "紧邻 Joyce-Collingwood 枢纽的温东社区高中（Gr 8–12），承接 Norquay 小学升上来的 Early Mandarin Bilingual（中文双语）项目，并设有 Windermere Leadership 资优领导力项目与 AP 课程。"
    },
    "Gladstone Secondary": {
        "areas": ["Kensington-Cedar Cottage", "Renfrew South", "Trout Lake East"],
        "tags": ["Accelerated Mini School", "Robotics", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温东机器人竞赛与加速 Mini 特色校",
        "housing": "覆盖 Kensington-Cedar Cottage 与 Nanaimo/29th Ave 天车站沿线，以独立屋、双拼与新建低层住宅为主。",
        "introCn": "位于温东中部的特色公立高中（Gr 8–12），设有 Gladstone Mini School 加速学术班（压缩 8–10 年级核心课程以拓展高年级 AP 选课），其校队在 VEX 国际机器人大赛中屡获殊荣。"
    },
    "Sir Charles Tupper Secondary": {
        "areas": ["Riley Park", "Mount Pleasant", "Main Street", "Fraser Corridor"],
        "tags": ["Tupper Mini School", "AP Courses", "Main St Community"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Main St / Riley Park 活力社区高中",
        "housing": "覆盖 Mount Pleasant、Riley Park 与 Main St 文创商业带，年轻家庭集聚，城市屋与翻新独立屋热门。",
        "introCn": "位于温哥华中东部的社区高中（Gr 8–12），拥有 Tupper Mini School 资优学术班及 AP 课程，注重多元社区文化、体育与视觉艺术发展。"
    },
    "John Oliver Secondary": {
        "areas": ["Sunset", "South Main", "Fraser St South", "Kensington South"],
        "tags": ["Digital Immersion Mini School", "STEM & Tech", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温南 Fraser 走廊科技特色高中",
        "housing": "覆盖 Sunset 与南 Main/Fraser 商业区，生活便利、独立屋及复式住宅性价比高。",
        "introCn": "位于温南 41st & Fraser 附近的综合公立高中（Gr 8–12），核心特色为 Digital Immersion Mini School（将数学、科学与数字科技深度融合），同时提供 AP 与职业技职课程。"
    },
    "Templeton Secondary": {
        "areas": ["Hastings-Sunrise", "Grandview-Woodland North", "PNE"],
        "tags": ["Templeton Mini School", "Film & Media Arts", "STEM"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Hastings-Sunrise 社区特色电影与 Mini 高中",
        "housing": "覆盖 Hastings-Sunrise 与北 Grandview，依山望海、社区安静，保留大量温哥华特色独立屋。",
        "introCn": "位于温哥华东北部的传统公立高中（Gr 8–12），设有 Templeton Mini School 资优项目，并拥有大温公校少见的专业电影制作与媒体艺术项目以及丰富的 STEM 选修课。"
    },
    "Britannia Community Secondary": {
        "areas": ["Commercial Drive", "Strathcona", "Grandview-Woodland", "Chinatown"],
        "tags": ["IB Diploma", "Venture Mini School", "Hockey Academy"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "温东唯一 IB 文凭社区中心一体化高中",
        "housing": "覆盖 Commercial Drive、Strathcona 与唐人街周边，历史街区氛围浓厚，社区图书馆与滑冰泳池就在校内。",
        "introCn": "与 Britannia 社区中心、图书馆及冰场融为一体的特色公立高中（Gr 8–12），是 VSB 除 Churchill 之外另一所提供完整 IB Diploma（国际文凭）的公校，同时设有 Venture Mini School 与冰球学院。"
    },
}

# SD38 Richmond Secondary verified profiles (all 10 official SD38 high schools)
SD38_SEC_PROFILES = {
    "Richmond Secondary": {
        "areas": ["City Centre", "Brighouse", "Minoru", "Sea Island / Burkeville"],
        "tags": ["IB Diploma (Sole SD38 IB)", "AP Exams", "City Centre Core"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "列治文唯一 IB 文凭名校，市中心热门大校",
        "housing": "覆盖列治文市中心 Brighouse、Minoru 公园周边及 Sea Island，Canada Line 天车与 Richmond Centre 步行可达。",
        "introCn": "列治文历史最悠久、学术声誉最高的旗舰高中（Gr 8–12），也是 SD38 **唯一**开设 IB Diploma（国际文凭，Gr 11–12）的公立高中。毗邻 Minoru 体育中心与图书馆，同时支持 AP 考试与丰富商科/音乐社团。"
    },
    "Robert A. McMath Secondary": {
        "areas": ["Steveston", "Steveston Village", "Westwind", "London Landing"],
        "tags": ["French Immersion", "AP Courses", "Top Academic"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "Steveston 渔人码头顶级双语学术强校",
        "housing": "覆盖 Steveston 渔人码头、Westwind 与南岸步道区，环境优美安全，优质独立屋与水岸联排深受家庭青睐。",
        "introCn": "位于 Steveston 社区的列治文顶级公校（Gr 8–12），是 SD38 仅有的两所高中 French Immersion（法语沉浸）承接校之一，提供 AP 课程与极高水准的学术及体育表现，省考与 Fraser 长期名列列治文前茅。"
    },
    "Hugh McRoberts Secondary": {
        "areas": ["Broadmoor", "South Arm", "McRoberts Corridor"],
        "tags": ["French Immersion", "AP Courses", "Top Academic"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "列治文核心法语沉浸与高分学术强校",
        "housing": "覆盖 Broadmoor 与 South Arm 公园核心区（No.3 Rd 至 No.4 Rd），成熟宁静独立屋社区，生活交通便利。",
        "introCn": "列治文另一所高中 French Immersion（法语沉浸）承接校（Gr 8–12），以出色的高年级读写与数理表现闻名（2018–19 Fraser 全列治文公校第一名 8.1 分），同时提供 AP 课程及活跃的音乐、表演艺术与体育社团。"
    },
    "Steveston-London Secondary": {
        "areas": ["Blundell", "Broadmoor West", "Woodwards West", "Steveston North"],
        "tags": ["AP Courses", "Music & Athletics", "Modern Merged Campus"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "列治文西南超人气现代综合大校",
        "housing": "覆盖 Blundell、Broadmoor 西侧与 Steveston North，大地块成熟独立屋与安静街区为主，家庭自住率极高。",
        "introCn": "由老牌 Steveston 与 London 两所高中合并而成的现代化综合大校（Gr 8–12），开设多门 AP 课程、商科、科技与著名音乐乐团项目，学风严谨、社区稳定，长期稳居列治文热门高中前列。"
    },
    "R C Palmer Secondary": {
        "areas": ["Broadmoor North", "Garden City", "Brighouse South"],
        "tags": ["Incentive Program (Gifted)", "AP Courses", "Top Academic"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "拥有知名 Incentive 资优班的列治文名校",
        "housing": "覆盖 Broadmoor 北部与 Garden City 公园周边，地处市中心南侧黄金位置，独立屋与联排兼具且交通便捷。",
        "introCn": "列治文著名的学术强校（Gr 8–12），核心招牌为全区选拔制的 Palmer Incentive Program（8–10 年级数理与人文资优加速项目），并衔接多门高年级 AP 课程，省考与大学升学表现亮眼。"
    },
    "J.N. Burnett Secondary": {
        "areas": ["Thompson", "Terra Nova", "Riverdale", "Granville West"],
        "tags": ["AP Courses", "Thompson Community Centre", "Terra Nova"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Terra Nova / Thompson 西北人气公校",
        "housing": "覆盖列治文西北 Terra Nova、Riverdale 与 Thompson，紧邻 West Dyke 河堤公园与高档独立屋社区。",
        "introCn": "坐落于 Thompson 社区中心旁、服务 Terra Nova 与列治文西北部的优质综合高中（Gr 8–12），开设多门 AP 课程、丰富职业探索与社团活动，生源稳定、近年省毕业统考表现出色。"
    },
    "A.R. MacNeill Secondary": {
        "areas": ["West Cambie", "City Centre North", "Alexandra Gardens", "McLennan North"],
        "tags": ["AP Courses", "Modern Campus", "Fast-Growing Area"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "市中心北/West Cambie 快速成长现代高中",
        "housing": "覆盖 West Cambie、Alexandra 美食街、McLennan North 与 Lansdowne 周边，新建联排与高密度公寓集中。",
        "introCn": "建校较新、硬件现代的综合公立高中（Gr 8–12），2026 年起承接新建的 City Centre Elementary 生源。开设 AP 课程、领导力及丰富艺术科技选修，是列治文增长最快的社区高中之一。"
    },
    "Matthew McNair Secondary": {
        "areas": ["Shellmont", "Ironwood", "Woodwards East", "East Richmond South"],
        "tags": ["McNair Mini School", "AP Courses", "Semester System"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "拥有 5 年制 Mini School 的东南区综合校",
        "housing": "覆盖 Shellmont、Ironwood 商圈与东南部社区，紧邻 99 号高速与 South Arm，独立屋与联排性价比突出。",
        "introCn": "位于列治文东南部的综合公立高中（Gr 8–12，学期制），特色为 5 年一贯制 McNair Mini School 资优拓展项目，同时提供 AP 课程与丰富的体育和职业技能课程。"
    },
    "Hugh Boyd Secondary": {
        "areas": ["Seafair", "Quilchena", "Steveston North-West"],
        "tags": ["AP Courses", "Athletics & Football", "West Richmond"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Seafair 西海岸社区精干规模高中",
        "housing": "覆盖 Seafair 与 Quilchena 沿海宁静独立屋区，紧邻 West Richmond 社区中心与西堤步道。",
        "introCn": "服务列治文西岸 Seafair 与 Quilchena 社区的精品规模高中（Gr 8–12，注：原 IB MYP 项目已于 2025 年停办，现为综合常规课程 + AP 考试通道），以紧密师生关系、高球/橄榄球及多元社区活动著称。"
    },
    "Cambie Secondary": {
        "areas": ["East Cambie", "Bridgeport", "Hamilton", "Mitchell Island"],
        "tags": ["AP Courses", "Community Centre Integrated", "East Richmond"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "东列治文与 Hamilton 唯一承接综合高中",
        "housing": "覆盖 East Cambie、Bridgeport 与 Hamilton，高速通勤大温各区极快，独立屋与新兴联排性价比高。",
        "introCn": "与 Cambie 社区中心和公共图书馆共址的列治文东区综合高中（Gr 8–12），服务 East Cambie 至 Hamilton 全片区，提供 AP 课程、商科、科技与多元文体项目，历年升学与社区凝聚力良好。"
    },
}

# SD36 Surrey / White Rock Secondary verified profiles (all 21 official SD36 high schools)
SD36_SEC_PROFILES = {
    "Semiahmoo Secondary": {
        "areas": ["White Rock", "Sunnyside Park", "South Surrey Central"],
        "tags": ["IB Diploma", "Renowned Jazz & Music", "AP Courses"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "南素里/白石最热门 IB 文凭旗舰名校",
        "housing": "覆盖白石镇（White Rock）大部与南素里 Sunnyside Park，紧邻海滨栈道与 Semiahmoo 商圈，海景房与高档独立屋云集。",
        "introCn": "素里（SD36）学术声誉最高的公立高中之一（Gr 8–12），开设全素里最具代表性的 IB Diploma（国际文凭）项目，同时以全加闻名的爵士乐团与音乐艺术教育著称，2018–19 Fraser 素里公校第一（7.2 分），近年 BC 省考持续领跑。"
    },
    "Fraser Heights Secondary": {
        "areas": ["Fraser Heights", "Guildford North"],
        "tags": ["SFU Science Academy", "AP Courses", "Top Academic"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "台湾村核心学术与 STEM 王牌高中",
        "housing": "覆盖素里北端著名的 Fraser Heights（台湾村）高档独立屋社区，紧邻 1 号高速与金耳桥，绿化极佳、社区纯粹。",
        "introCn": "素里北端最受华裔家庭青睐的顶级公校（Gr 8–12），特色为与西蒙菲莎大学（SFU）合办的 Science Academy（11–12 年级大学学分理科学院），并开设丰富 AP 课程，数理省考表现常年位居素里第一梯队。"
    },
    "Elgin Park Secondary": {
        "areas": ["Elgin Chantrell", "Ocean Park", "Crescent Beach", "Crescent Park"],
        "tags": ["AP Courses", "Top Academic", "Ocean Park & Crescent Beach"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "南素里豪宅区高分公校，学风严谨",
        "housing": "覆盖 Elgin Chantrell、Ocean Park 与 Crescent Beach 海滨豪宅带，大地块林荫独立屋社区，安全静谧。",
        "introCn": "坐落于南素里高尚社区的顶级综合高中（Gr 8–12），开设多门 AP 课程与丰富的戏剧、艺术及体育校队，生源结构稳定，在 BC 教育部最新省毕业统考及过往 Fraser 排名中均名列素里前三。"
    },
    "Grandview Heights Secondary": {
        "areas": ["Grandview Heights", "Morgan Creek", "Rosemary Heights", "Pacific Douglas"],
        "tags": ["AP Courses", "Brand-New Modern Campus (2021)", "Fast-Growing"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "南素里最新热门大校（2021 年新建启用）",
        "housing": "覆盖 Grandview Heights、Morgan Creek 高尔夫社区与 Rosemary Heights，崭新独立屋与大型联排社区集中，商业配套完善。",
        "introCn": "2021 年全新落成的现代化大型公立高中（Gr 8–12，因 2021 建校故无 2019 Fraser 历史分，请看 BC 教育部最新省考数据）。硬件设施全素里一流，开设 AP 课程与前沿科技/体育项目，省考表现已跃居南素里第一梯队。"
    },
    "Earl Marriott Secondary": {
        "areas": ["King George Corridor", "South Surrey East", "White Rock East", "Pacific Douglas"],
        "tags": ["French Immersion", "AP Courses", "Theatre & Performing Arts"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "南素里唯一法语沉浸承接大校",
        "housing": "覆盖南素里 King George 走廊与东白石，兼有高档独立屋、联排与新兴商圈公寓，靠近 99 号高速与美加边境。",
        "introCn": "南素里规模最大的双语综合高中（Gr 8–12），是南素里/白石片区**唯一**的高中 French Immersion（法语沉浸）承接校，同时开设 AP 课程，并以全素里一流的戏剧表演艺术与体育传统闻名。"
    },
    "Fleetwood Park Secondary": {
        "areas": ["Fleetwood", "Tynehead", "Berkshire Park"],
        "tags": ["AP Courses", "Top Academic", "Future SkyTrain Corridor"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Fleetwood 核心高分大校（近未来天车线）",
        "housing": "覆盖素里中部最受家庭欢迎的 Fleetwood 社区，公园绿地多、未来 Surrey-Langley 天车沿线，独立屋与联排均衡。",
        "introCn": "素里中北部学术表现最突出的老牌强校之一（Gr 8–12），开设多门 AP 课程、强大辩论与音乐艺术项目，2018–19 Fraser 与近年 BC 省考均稳居素里前列，兼具高学区质量与生活便利度。"
    },
    "Johnston Heights Secondary": {
        "areas": ["Guildford", "Johnston Heights", "Port Mann"],
        "tags": ["IB MYP & IB Diploma", "AP Courses", "Guildford Core"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Guildford 核心 IB 全链条特色高中",
        "housing": "覆盖 Guildford 商圈东侧与 Johnston Heights，近 Guildford Town Centre 与 1 号高速，联排与独立屋交通便利。",
        "introCn": "素里除 Semiahmoo 之外另一所提供完整 **IB（国际文凭，含 MYP 与 Diploma）** 课程的公立高中（Gr 8–12），紧邻 Guildford 商业枢纽，多元文化活跃且学术拓展通道清晰。"
    },
    "Salish Secondary": {
        "areas": ["Clayton", "East Clayton", "Cloverdale North"],
        "tags": ["French Immersion", "Modern Campus (2018)", "AP Courses"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "Clayton 新兴家庭区现代双语大校",
        "housing": "覆盖素里东北快速发展的 Clayton 与北 Cloverdale，全新联排、独立屋社区为主，年轻家庭高度集中。",
        "introCn": "2018 年启用的现代化大型双语高中（Gr 8–12，无 2019 Fraser 完整毕业届评分，请看 BC 教育部最新数据），是素里四所高中 French Immersion 承接校之一，硬件先进，音乐、体育与 AP 课程齐备。"
    },
    "Lord Tweedsmuir Secondary": {
        "areas": ["Cloverdale", "West Cloverdale", "Cloverdale Town Centre"],
        "tags": ["AP Courses", "Historic Cloverdale Campus", "Athletics"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Cloverdale 历史核心高人气社区高中",
        "housing": "覆盖 Cloverdale 历史镇中心与周边成熟独立屋区，社区氛围友善安静，靠近 10 号高速与 Kwantlen 大学。",
        "introCn": "拥有悠久历史的 Cloverdale 核心综合高中（Gr 8–12），提供 AP 课程、职业技职与素里闻名的体育校队项目，社区归属感强，整体学业表现稳健。"
    },
    "Sullivan Heights Secondary": {
        "areas": ["Sullivan Station", "Panorama North", "Boundary Park"],
        "tags": ["Bell Performing Arts Centre", "AP Courses", "Fine Arts"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Bell 表演艺术中心直连人气高中",
        "housing": "覆盖 Sullivan Station 与 Boundary Park，素里最受欢迎的现代联排与新独立屋家庭区之一，配套完善。",
        "introCn": "与素里最大的专业剧院 **Bell Performing Arts Centre** 直接相连的现代化高中（Gr 8–12），表演艺术、音乐与舞蹈资源全区独一无二，同时开设 AP 课程与丰富的科技选修。"
    },
    "Panorama Ridge Secondary": {
        "areas": ["Panorama Ridge", "West Newton", "Colebrook"],
        "tags": ["French Immersion", "AP Courses", "Modern Campus"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "西素里法语沉浸承接大校",
        "housing": "覆盖 Panorama Ridge 半山豪宅区与西 Newton，兼有大地块独立屋与大型联排小区。",
        "introCn": "素里四所高中 French Immersion（法语沉浸）承接校之一（Gr 8–12），硬件较新，开设 AP 课程与丰富的艺术及体育项目，服务 Panorama Ridge 及周边大片家庭社区。"
    },
    "Clayton Heights Secondary": {
        "areas": ["Clayton Heights", "West Clayton", "Fleetwood East"],
        "tags": ["AP Courses", "Growing Community", "Future SkyTrain Access"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Clayton 西区快速成长社区高中",
        "housing": "覆盖 Clayton Heights 与东 Fleetwood，联排与带合法套间独立屋丰富，邻近 Fraser Hwy 未来天车走廊。",
        "introCn": "服务 Clayton Heights 社区的综合公立高中（Gr 8–12），提供 AP 课程、数字媒体、科技与多元化社团项目，伴随东素里年轻家庭涌入持续发展。"
    },
    "Enver Creek Secondary": {
        "areas": ["Fleetwood South", "Bear Creek East", "Green Timbers South"],
        "tags": ["AP Courses", "Robotics & Tech", "Fleetwood South"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "南 Fleetwood 综合大校",
        "housing": "覆盖南 Fleetwood 与 Bear Creek 公园东侧，成熟独立屋与安静街区为主，紧邻大型森林公园。",
        "introCn": "位于南 Fleetwood 的大型综合公立高中（Gr 8–12），提供 AP 课程、工程技职、机器人与体育项目，周边绿化与家庭社区氛围良好。"
    },
    "North Surrey Secondary": {
        "areas": ["Guildford", "Green Timbers North", "Fraser Heights West"],
        "tags": ["AP Courses", "Guildford Core", "Comprehensive Campus"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Guildford 核心大型综合老牌高中",
        "housing": "覆盖 Guildford 商业中心核心区与 Green Timbers 森林公园北侧，交通与购物极其便利。",
        "introCn": "紧邻 Guildford Town Centre 的老牌综合大校（Gr 8–12），拥有完善 AP 课程、职业技职通道、商科与多元体育校队，是北素里生源最稳健的综合高中之一。"
    },
    "Kwantlen Park Secondary": {
        "areas": ["Whalley", "Surrey City Centre", "Bridgeview"],
        "tags": ["French Immersion", "Inter-A / Choice Access", "City Centre Hub"],
        "hasAPIB": True, "hasFI": True, "hasMandarin": False,
        "crowding": "素里市中心天车枢纽法语承接高中",
        "housing": "覆盖 Surrey City Centre、SFU 素里分校与 Expo Line 天车沿线，新建高层公寓开发最活跃区域。",
        "introCn": "位于素里市中心核心的综合高中（Gr 8–12），是北素里**唯一**的高中 French Immersion（法语沉浸）承接校，毗邻 SFU 素里校区与中央图书馆，提供 AP 及丰富的多元文化课程。"
    },
    "Queen Elizabeth Secondary": {
        "areas": ["Whalley South", "King George Hub", "Cedar Hills"],
        "tags": ["Inter-A Program (8-12)", "AP Courses", "King George SkyTrain"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "素里最大老牌大校，特色 Inter-A 项目",
        "housing": "覆盖 King George 天车枢纽与 Cedar Hills，城市更新迅速，高层公寓与传统独立屋并存。",
        "introCn": "素里历史最悠久、规模最大的高中之一（Gr 8–12），独家承办素里特色 **Inter-A 跨学科自主探索项目**（8–12 年级），并设有完善的 AP、表演艺术与体育项目。"
    },
    "Tamanawis Secondary": {
        "areas": ["Newton", "Chimney Hill", "East Newton"],
        "tags": ["AP Courses", "Athletics & Basketball", "Newton East"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "Newton 东区大型综合与篮球强校",
        "housing": "覆盖东 Newton 与 Chimney Hill，独立屋与联排社区密集，生活购物与南亚餐饮文化极其丰富。",
        "introCn": "位于 Newton 东侧的大型综合高中（Gr 8–12），开设 AP 课程、丰富商科与职业技职教育，校队在 BC 省高中篮球等竞技体育赛事中表现亮眼。"
    },
    "Guildford Park Secondary": {
        "areas": ["Guildford West", "Whalley East", "Holly"],
        "tags": ["AP Courses", "Diverse Community", "Guildford West"],
        "hasAPIB": False, "hasFI": False, "hasMandarin": False,
        "crowding": "西 Guildford 多元社区综合高中",
        "housing": "覆盖 Guildford 西侧与 104 Ave 商业走廊，公寓、联排与独立屋价格亲民，公交直达天车站。",
        "introCn": "服务西 Guildford 社区的综合公立高中（Gr 8–12），提供扎实的核心学术、ELL 语言支持、艺术与职业技能课程，社区多元包容。"
    },
    "Frank Hurt Secondary": {
        "areas": ["Newton North", "Bear Creek", "Strawberry Hill North"],
        "tags": ["Comprehensive Programs", "Trades & Careers", "Newton"],
        "hasAPIB": False, "hasFI": False, "hasMandarin": False,
        "crowding": "Newton 核心大型综合社区高中",
        "housing": "覆盖北 Newton 与 Bear Creek 周边，生活机能便利，住宅性价比高。",
        "introCn": "服务 Newton 社区的老牌综合公立高中（Gr 8–12），注重实用职业技职、艺术、体育与包容性学习支持，为多元背景学生提供全面升学与就业衔接。"
    },
    "L. A. Matheson Secondary": {
        "areas": ["Cedar Hills", "Royal Heights", "North Delta Border"],
        "tags": ["AP Courses", "Mustang Pride", "West Whalley"],
        "hasAPIB": True, "hasFI": False, "hasMandarin": False,
        "crowding": "西 Whalley / Royal Heights 社区综合校",
        "housing": "覆盖 Cedar Hills 与 Royal Heights，紧邻北三角洲与 Alex Fraser 大桥，通勤方便。",
        "introCn": "位于素里西侧的综合公立高中（Gr 8–12），提供 AP 课程、领导力、艺术与丰富职业技术课程，注重社区参与与学生全面发展。"
    },
    "Princess Margaret Secondary": {
        "areas": ["Newton South", "Strawberry Hill", "West Newton"],
        "tags": ["Trades & Career Pathways", "Comprehensive Programs", "West Newton"],
        "hasAPIB": False, "hasFI": False, "hasMandarin": False,
        "crowding": "Strawberry Hill 社区综合高中",
        "housing": "覆盖 Strawberry Hill 与西 Newton 商业带，紧邻 Kwantlen 大学素里校区，生活便利。",
        "introCn": "服务 Strawberry Hill 与西 Newton 的综合公立高中（Gr 8–12），提供全面的学术课程、ELL 支持、商科及职业学徒项目。"
    },
}

# Verified specialty elementary flags (Mandarin, Montessori, Traditional, Fine Arts, Outdoor)
SD39_ELEM_SPECIALS = {
    "Norquay": {"hasMandarin": True, "tags": ["Early Mandarin Bilingual (K–7)"]},
    "Trudeau": {"hasMandarin": True, "tags": ["Mandarin Bilingual (Gr 4–7)"]},
    "Maple Grove": {"tags": ["Montessori"]},
    "Tyee": {"tags": ["Montessori"]},
    "Renfrew": {"tags": ["Montessori"]},
    "Nootka": {"tags": ["Fine Arts"]},
    "Norma Rose Point": {"tags": ["UBC Campus (K–8)", "Modern Campus"]},
    "University Hill": {"tags": ["UBC Campus", "Top Academic"]},
    "cəw̓as Ch’elxwá7elch Skwuláw̓txw Seaside": {"tags": ["New 2026 Downtown Campus", "Olympic Village / Coal Harbour"]},
    "šxʷwəq̓ʷəθət Crosstown": {"tags": ["Downtown / Yaletown Modern Campus"]},
}

SD38_ELEM_SPECIALS = {
    "Manoah Steves Elementary": {"tags": ["Montessori"]},
    "James McKinney Elementary": {"tags": ["Montessori"]},
    "Garden City Elementary": {"tags": ["Montessori"]},
    "City Centre Elementary": {"tags": ["New 2026 Campus", "City Centre"]},
    "Spul'u'kwuks Elementary": {"tags": ["Terra Nova", "Top Academic"]},
    "Tomekichi Homma Elementary": {"tags": ["Steveston", "Early French Immersion"]},
    "Henry Anderson Elementary": {"tags": ["Early French Immersion", "City Centre"]},
    "Alfred B Dixon Elementary": {"tags": ["Early French Immersion", "Seafair"]},
    "James Gilmore Elementary": {"tags": ["Early French Immersion", "Seafair"]},
    "William Bridge Elementary": {"tags": ["Early French Immersion", "Broadmoor"]},
    "James Whiteside Elementary": {"tags": ["Early & Late French Immersion", "South Arm"]},
    "John G Diefenbaker Elementary": {"tags": ["Late French Immersion", "Steveston"]},
    "Mitchell Elementary": {"tags": ["Early French Immersion", "East Cambie"]},
}

SD36_ELEM_SPECIALS = {
    "East Kensington Elementary": {"tags": ["EKOLogy Outdoor Learning"]},
    "White Rock Elementary": {"tags": ["Intensive Fine Arts", "White Rock"]},
    "David Brankin Elementary": {"tags": ["Intensive Fine Arts"]},
    "Bayridge Elementary": {"tags": ["South Surrey Top Academic"]},
    "Laronde Elementary": {"tags": ["Single-Track French Immersion", "South Surrey"]},
    "Chantrell Creek Elementary": {"tags": ["South Surrey Top Academic"]},
    "Rosemary Heights Elementary": {"tags": ["Morgan Creek", "Modern Campus"]},
    "Edgewood Elementary": {"tags": ["Grandview Heights", "Modern Campus"]},
    "Berkshire Park Elementary": {"tags": ["Challenge / Gifted", "Fleetwood"]},
    "Bothwell Elementary": {"tags": ["Fraser Heights"]},
    "Dogwood Elementary": {"tags": ["Fraser Heights"]},
    "Erma Stephenson Elementary": {"tags": ["Fraser Heights"]},
    "Pacific Heights Elementary": {"tags": ["Early French Immersion", "Grandview Heights"]},
    "Peace Arch Elementary": {"tags": ["Early French Immersion", "White Rock"]},
    "Jessie Lee Elementary": {"tags": ["Early & Late French Immersion", "South Surrey"]},
    "Semiahmoo Trail Elementary": {"tags": ["South Surrey"]},
    "Crescent Park Elementary": {"tags": ["Crescent Beach / Ocean Park"]},
    "Ray Shepherd Elementary": {"tags": ["Ocean Park"]},
    "Ocean Cliff Elementary": {"tags": ["Ocean Park"]},
    "Morgan Elementary": {"tags": ["Morgan Creek"]},
    "Sunnyside Elementary": {"tags": ["South Surrey"]},
    "Ta'talu Elementary": {"tags": ["New 2024 Campus", "Grandview Heights"]},
    "Snokomish Elementary": {"tags": ["New 2025 Campus", "Sullivan"]},
}

# SD39 VSB shapefile short name -> official full name aliases for matching WFS, Ministry, Fraser
SD39_ALIASES = {
    "Byng Secondary": ["Lord Byng Secondary"],
    "Windermere Secondary": ["Windermere Community Secondary"],
    "Britannia Secondary": ["Britannia Community Secondary"],
    "Brock": ["General Brock Elementary"],
    "Bruce": ["Graham D Bruce Elementary", "Graham Bruce Elementary"],
    "Carleton": ["Sir Guy Carleton Elementary"],
    "Carr": ["Emily Carr Elementary"],
    "Cavell": ["Edith Cavell Elementary"],
    "Cook": ["Captain James Cook Elementary"],
    "Cunningham": ["G T Cunningham Elementary", "George T Cunningham Elementary", "G T Cunningham"],
    "Dickens": ["Charles Dickens Elementary"],
    "Douglas": ["Sir James Douglas Elementary"],
    "Fleming": ["Sir Sandford Fleming Elementary"],
    "Franklin": ["Sir John Franklin Community", "Sir John Franklin Elementary"],
    "Fraser": ["Simon Fraser Elementary"],
    "Gordon": ["General Gordon Elementary"],
    "Grenfell": ["Sir Wilfred Grenfell Community", "Sir Wilfred Grenfell Elementary"],
    "Henderson": ["John Henderson Elementary"],
    "Hudson": ["Henry Hudson Elementary"],
    "Jamieson": ["Dr Annie B Jamieson Elementary", "Annie B Jamieson Elementary"],
    "Kingsford Smith": ["Sir Charles Kingsford-Smith", "Sir Charles Kingsford Smith Elementary"],
    "Kitchener": ["Lord Kitchener Elementary"],
    "Laurier": ["Sir Wilfrid Laurier Elementary"],
    "Livingstone": ["David Livingstone Elementary"],
    "Lord": ["Dr A R Lord Elementary", "A R Lord Elementary"],
    "MacCorkindale": ["Dr H N MacCorkindale Elementary", "H N MacCorkindale Elementary"],
    "Mackenzie": ["Sir Alexander Mackenzie Elementary"],
    "Maquinna": ["Chief Maquinna Elementary"],
    "McBride": ["Sir Richard McBride Elementary"],
    "McKechnie": ["Dr R E McKechnie Elementary", "R E McKechnie Elementary"],
    "Moberly": ["Walter Moberly Elementary"],
    "Nelson": ["Lord Nelson Elementary"],
    "Nightingale": ["Florence Nightingale Elementary"],
    "Nootka": ["Nootka Community Elementary"],
    "Norquay": ["John Norquay Elementary"],
    "Oppenheimer": ["David Oppenheimer Elementary"],
    "Osler": ["Sir William Osler Elementary"],
    "Roberts": ["Lord Roberts Elementary"],
    "Secord": ["Laura Secord Elementary"],
    "Selkirk": ["Lord Selkirk Elementary"],
    "Sexsmith": ["J W Sexsmith Community Elementary", "J W Sexsmith Elementary"],
    "Seymour": ["Admiral Seymour Elementary"],
    "Strathcona": ["Lord Strathcona Community Elementary", "Lord Strathcona Elementary"],
    "Trafalgar": ["Trafalgar Elementary"],
    "Trudeau": ["Pierre Elliott Trudeau Elementary"],
    "Van Horne": ["Sir Wm Van Horne Elementary", "Sir William Van Horne Elementary", "Sir Wm Van Horne"],
    "Weir": ["Dr George M Weir Elementary", "George M Weir Elementary"],
    "Wolfe": ["General Wolfe Elementary"],
    "cəw̓as Ch’elxwá7elch Skwuláw̓txw Seaside": ["Seaside Elementary", "Coal Harbour Elementary"],
    "wək̓ʷan̓əs tə syaqʷəm": ["wək̓ʷan̓əs tə syaqʷəm Elementary", "Sir Matthew Begbie Elementary", "wekwanes te syaqwem Elemtary School"],
    "¿uuqinak’uuh Grandview": ["Grandview Elementary", "uuqinak uuh Grandview"],
    "šxʷwəq̓ʷəθət Crosstown": ["Crosstown Elementary", "Crosstown"],
    "šxʷəxʷaʔəs Thunderbird": ["Thunderbird Elementary"],
}

def make_elem_intro(name, dist_label, locality, sec_name, has_early_fi, has_late_fi, has_mandarin, extra_tags, bc_obj, fraser_score):
    parts = [f"{locality}（{dist_label}）公立小学（K–7）"]
    if sec_name:
        parts.append(f"对口升入 {sec_name}")
    progs = []
    if has_early_fi and has_late_fi:
        progs.append("Early & Late French Immersion（早/晚期法语沉浸）")
    elif has_early_fi:
        progs.append("Early French Immersion（早期法语沉浸）")
    elif has_late_fi:
        progs.append("Late French Immersion（晚期法语沉浸）")
    if has_mandarin:
        progs.append("Mandarin Bilingual（中文双语）")
    for t in extra_tags:
        if "French" not in t and "Mandarin" not in t:
            progs.append(t)
    if progs:
        parts.append("特色项目：" + "、".join(progs))
    if bc_obj and bc_obj.get("bcPct") is not None:
        parts.append(f"BC 教育部 {bc_obj['year']} 省考（FSA）全省百分位 P{bc_obj['bcPct']}")
    if fraser_score is not None:
        parts.append(f"Fraser 2026 小学评分 {fraser_score:.1f}/10")
    return "，".join(parts) + "。"

def build_sd39(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec):
    transformer = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    def reproject_geom(g_dict):
        def tx(coords):
            if isinstance(coords[0], (int, float)):
                x, y = transformer.transform(coords[0], coords[1])
                return [x, y]
            return [tx(c) for c in coords]
        return shape({"type": g_dict["type"], "coordinates": tx(g_dict["coordinates"])}).buffer(0)

    wfs_39 = wfs_by_dn["39"]
    def find_wfs(name, aliases, want_sec):
        cands = [name] + (aliases or [])
        for c in cands:
            nc = norm_strict(c)
            for w in wfs_39:
                is_sec = "secondary" in w["OCCUPANT_NAME"].lower()
                if is_sec != want_sec: continue
                if norm_strict(w["OCCUPANT_NAME"]) == nc:
                    return w
        for c in cands:
            nk = norm_key(c)
            if not nk: continue
            for w in wfs_39:
                is_sec = "secondary" in w["OCCUPANT_NAME"].lower()
                if is_sec != want_sec: continue
                if norm_key(w["OCCUPANT_NAME"]) == nk:
                    return w
        return None

    sf_sec = shapefile.Reader(glob.glob(f"{RAW}/sd39_sec/**/*.shp", recursive=True)[0])
    sf_elem = shapefile.Reader(glob.glob(f"{RAW}/sd39_elem/**/*.shp", recursive=True)[0])

    sec_polys = {}
    schools = []
    sec_geo_feats = []
    elem_geo_feats = []

    # 1. Secondary (18)
    for idx, sr in enumerate(sf_sec.iterShapeRecords()):
        raw_name = sr.record["SchoolName"].strip()
        aliases = SD39_ALIASES.get(raw_name, [])
        w = find_wfs(raw_name, aliases, want_sec=True)
        full_name = w["OCCUPANT_NAME"] if w else (aliases[0] if aliases else raw_name)
        # Canonical profile lookup
        prof = SD39_SEC_PROFILES.get(full_name) or SD39_SEC_PROFILES.get(raw_name) or {}
        geom = reproject_geom(sr.shape.__geo_interface__)
        sid = f"sd39-secondary-{slugify(full_name)}"
        sec_polys[sid] = (full_name, geom)

        c = geom.representative_point()
        lat = w["LATITUDE"] if w else round(c.y, 6)
        lng = w["LONGITUDE"] if w else round(c.x, 6)
        addr = w["PHYSICAL_ADDRESS"] if w else "Vancouver, BC"
        bc_obj = lookup_by_name(grad_schools, "SD39", full_name, aliases=[raw_name] + aliases)
        fr = lookup_by_name(fraser_sec, "SD39", full_name, aliases=[raw_name] + aliases)

        early_fi = (w and w.get("EARLY_FRENCH_IMMERSION_OFFERED") == "YES") or False
        late_fi = (w and w.get("LATE_FRENCH_IMMERSION_OFFERED") == "YES") or False
        has_fi = prof.get("hasFI", early_fi or late_fi)
        has_apib = prof.get("hasAPIB", True)
        has_mandarin = prof.get("hasMandarin", False)

        schools.append({
            "id": sid,
            "name": full_name,
            "district": "SD39",
            "districtLabel": "Vancouver (SD39)",
            "level": "secondary",
            "gradeSpan": "8–12",
            "locality": "Vancouver",
            "address": addr,
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC39",
            "districtProgramsUrl": "https://www.vsb.bc.ca/secondary-programs",
            "lat": lat, "lng": lng,
            "earlyFI": early_fi, "lateFI": late_fi, "hasFI": has_fi,
            "hasAPIB": has_apib, "hasMandarin": has_mandarin, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Linear / Semester",
            "areas": prof.get("areas", ["Vancouver"]),
            "tags": prof.get("tags", ["VSB Secondary"]),
            "crowding": prof.get("crowding", "Vancouver (SD39) 公立高中"),
            "housing": prof.get("housing", "覆盖温哥华对应划片街区，配套成熟。"),
            "introCn": prof.get("introCn", f"{full_name} 是温哥华公立教育局（VSB / SD39）下属公立中学（Gr 8–12）。"),
            "color": PALETTE[idx % len(PALETTE)],
            "feedsSecondaryId": None, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        sec_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00015)})

    sec_by_id = {s["id"]: s for s in schools}

    # 2. Elementary (73)
    for idx, sr in enumerate(sf_elem.iterShapeRecords()):
        raw_name = sr.record["SchoolName"].strip()
        aliases = SD39_ALIASES.get(raw_name, [])
        w = find_wfs(raw_name, aliases, want_sec=False)
        full_name = w["OCCUPANT_NAME"] if w else (aliases[0] if aliases else f"{raw_name} Elementary")
        geom = reproject_geom(sr.shape.__geo_interface__)
        sid = f"sd39-elementary-{slugify(raw_name)}"

        c = geom.representative_point()
        lat = w["LATITUDE"] if w else round(c.y, 6)
        lng = w["LONGITUDE"] if w else round(c.x, 6)
        addr = w["PHYSICAL_ADDRESS"] if w else "Vancouver, BC"

        # Spatial feeder link: largest overlap with a secondary catchment
        best_sec_id, best_area = None, 0.0
        for sc_id, (_, sc_g) in sec_polys.items():
            ov = geom.intersection(sc_g).area
            if ov > best_area:
                best_area = ov
                best_sec_id = sc_id
        if best_sec_id:
            sec_by_id[best_sec_id]["feederElementaryIds"].append(sid)
        sec_name = sec_by_id[best_sec_id]["name"] if best_sec_id else None

        bc_obj = lookup_by_name(fsa_schools, "SD39", full_name, aliases=[raw_name] + aliases)
        fr = lookup_by_name(fraser_elem, "SD39", full_name, aliases=[raw_name] + aliases)

        early_fi = (w and w.get("EARLY_FRENCH_IMMERSION_OFFERED") == "YES") or False
        late_fi = (w and w.get("LATE_FRENCH_IMMERSION_OFFERED") == "YES") or False
        spec = SD39_ELEM_SPECIALS.get(raw_name, {})
        has_mandarin = spec.get("hasMandarin", False)
        extra_tags = list(spec.get("tags", []))
        if early_fi: extra_tags.append("Early French Immersion")
        if late_fi: extra_tags.append("Late French Immersion")
        if not extra_tags: extra_tags = ["Neighbourhood Elementary (K–7)"]

        schools.append({
            "id": sid,
            "name": full_name,
            "district": "SD39",
            "districtLabel": "Vancouver (SD39)",
            "level": "elementary",
            "gradeSpan": "K–8" if "Norma Rose Point" in full_name else "K–7",
            "locality": "Vancouver",
            "address": addr,
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC39",
            "districtProgramsUrl": "https://www.vsb.bc.ca/elementary-programs",
            "lat": lat, "lng": lng,
            "earlyFI": early_fi, "lateFI": late_fi, "hasFI": early_fi or late_fi,
            "hasAPIB": False, "hasMandarin": has_mandarin, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Linear",
            "areas": sec_by_id[best_sec_id]["areas"][:2] if best_sec_id else ["Vancouver"],
            "tags": extra_tags,
            "crowding": f"对口 {sec_name}" if sec_name else "温哥华社区小学",
            "housing": sec_by_id[best_sec_id]["housing"] if best_sec_id else "温哥华成熟社区小学划片。",
            "introCn": make_elem_intro(full_name, "Vancouver SD39", "Vancouver", sec_name, early_fi, late_fi, has_mandarin, extra_tags, bc_obj, fr["score"] if fr else None),
            "color": PALETTE[(idx + 3) % len(PALETTE)],
            "feedsSecondaryId": best_sec_id, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        elem_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00012)})

    return {
        "district": "SD39",
        "schools": schools,
        "secGeo": {"type": "FeatureCollection", "features": sec_geo_feats},
        "midGeo": {"type": "FeatureCollection", "features": []},
        "elemGeo": {"type": "FeatureCollection", "features": elem_geo_feats},
    }

def build_sd38(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec):
    wfs_38 = {w["OCCUPANT_NAME"]: w for w in wfs_by_dn["38"]}
    wfs_38["Thompson Elementary"] = wfs_38["James Thompson Elementary"]

    sec_fc = json.load(open(f"{WORK}/sd38_sec_geo.geojson"))
    elem_fc = json.load(open(f"{WORK}/sd38_elem_geo.geojson"))

    schools = []
    sec_geo_feats = []
    elem_geo_feats = []
    sec_id_by_name = {}
    feeder_to_sec = {}

    for idx, feat in enumerate(sec_fc["features"]):
        nm = feat["properties"]["name"]
        feeders = feat["properties"]["feeders"]
        w = wfs_38.get(nm)
        sid = f"sd38-secondary-{slugify(nm)}"
        sec_id_by_name[nm] = sid
        for f_nm in feeders:
            feeder_to_sec[f_nm] = sid

        geom = shape(feat["geometry"])
        prof = SD38_SEC_PROFILES[nm]
        aliases = []
        if "McMath" in nm: aliases = ["Robert Alexander McMath", "McMath Secondary", "R A McMath"]
        elif "Cambie" in nm: aliases = ["H J Cambie Secondary", "Cambie"]
        elif "MacNeill" in nm: aliases = ["A R MacNeill Secondary", "MacNeill"]
        elif "Burnett" in nm: aliases = ["J N Burnett Secondary", "Burnett"]
        elif "Palmer" in nm: aliases = ["R C Palmer", "Palmer Secondary"]
        elif "McRoberts" in nm: aliases = ["Hugh McRoberts", "McRoberts"]
        elif "McNair" in nm: aliases = ["Matthew McNair", "McNair"]
        elif "Boyd" in nm: aliases = ["Hugh Boyd", "Boyd"]

        bc_obj = lookup_by_name(grad_schools, "SD38", nm, aliases=aliases)
        fr = lookup_by_name(fraser_sec, "SD38", nm, aliases=aliases)

        schools.append({
            "id": sid,
            "name": nm,
            "district": "SD38",
            "districtLabel": "Richmond (SD38)",
            "level": "secondary",
            "gradeSpan": "8–12",
            "locality": "Richmond",
            "address": w["PHYSICAL_ADDRESS"] if w else "Richmond, BC",
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC38",
            "districtProgramsUrl": "https://sd38.bc.ca/programs/secondary-programs/",
            "lat": w["LATITUDE"] if w else round(geom.representative_point().y, 6),
            "lng": w["LONGITUDE"] if w else round(geom.representative_point().x, 6),
            "earlyFI": prof["hasFI"], "lateFI": False, "hasFI": prof["hasFI"],
            "hasAPIB": prof["hasAPIB"], "hasMandarin": False, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Semester (学期制)",
            "areas": prof["areas"],
            "tags": prof["tags"],
            "crowding": prof["crowding"],
            "housing": prof["housing"],
            "introCn": prof["introCn"],
            "color": PALETTE[idx % len(PALETTE)],
            "feedsSecondaryId": None, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        sec_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00012)})

    sec_by_id = {s["id"]: s for s in schools}

    for idx, feat in enumerate(elem_fc["features"]):
        nm = feat["properties"]["name"]
        w = wfs_38.get(nm)
        full_name = w["OCCUPANT_NAME"] if w else nm
        sid = f"sd38-elementary-{slugify(full_name)}"
        sec_id = feeder_to_sec.get(nm)
        if sec_id:
            sec_by_id[sec_id]["feederElementaryIds"].append(sid)
        sec_name = sec_by_id[sec_id]["name"] if sec_id else None

        geom = shape(feat["geometry"])
        lat = w["LATITUDE"] if w else (49.1795 if "City Centre" in nm else round(geom.representative_point().y, 6))
        lng = w["LONGITUDE"] if w else (-123.1288 if "City Centre" in nm else round(geom.representative_point().x, 6))
        addr = w["PHYSICAL_ADDRESS"] if w else ("8671 Odlin Crescent, Richmond, BC" if "City Centre" in nm else "Richmond, BC")

        aliases = [nm]
        # Short names used by Fraser (e.g. "DeBeck", "Talmey", "Errington", "Currie", "McKinney")
        parts = full_name.replace("Elementary", "").strip().split()
        if len(parts) >= 2:
            aliases.append(parts[-1])
            aliases.append(" ".join(parts[-2:]))
        if "De Beck" in full_name: aliases += ["Howard DeBeck", "DeBeck"]
        if "Spul" in full_name: aliases += ["Spul'u'kwuks", "Spul u kwuks"]

        bc_obj = lookup_by_name(fsa_schools, "SD38", full_name, aliases=aliases)
        fr = lookup_by_name(fraser_elem, "SD38", full_name, aliases=aliases)

        early_fi = (w and w.get("EARLY_FRENCH_IMMERSION_OFFERED") == "YES") or False
        late_fi = (w and w.get("LATE_FRENCH_IMMERSION_OFFERED") == "YES") or False
        spec = SD38_ELEM_SPECIALS.get(full_name) or SD38_ELEM_SPECIALS.get(nm) or {}
        extra_tags = list(spec.get("tags", []))
        if early_fi and not any("French" in t for t in extra_tags): extra_tags.append("Early French Immersion")
        if late_fi and not any("Late" in t for t in extra_tags): extra_tags.append("Late French Immersion")
        if not extra_tags: extra_tags = ["Neighbourhood Elementary (K–7)"]

        intro = make_elem_intro(full_name, "Richmond SD38", "Richmond", sec_name, early_fi, late_fi, False, extra_tags, bc_obj, fr["score"] if fr else None)
        if "City Centre" in full_name:
            intro = "2026 年 9 月全新启用的列治文市中心小学（位于 Odlin Crescent），缓解市中心高密度住宅入学压力，对口升入 A.R. MacNeill Secondary。因新校刚开学，暂尚无历史省考与 Fraser 评分。"

        schools.append({
            "id": sid,
            "name": full_name,
            "district": "SD38",
            "districtLabel": "Richmond (SD38)",
            "level": "elementary",
            "gradeSpan": "K–7",
            "locality": "Richmond",
            "address": addr,
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC38",
            "districtProgramsUrl": "https://sd38.bc.ca/programs/elementary-programs/",
            "lat": lat, "lng": lng,
            "earlyFI": early_fi, "lateFI": late_fi, "hasFI": early_fi or late_fi,
            "hasAPIB": False, "hasMandarin": False, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Linear",
            "areas": sec_by_id[sec_id]["areas"][:2] if sec_id else ["Richmond"],
            "tags": extra_tags,
            "crowding": f"对口 {sec_name}" if sec_name else "列治文社区小学",
            "housing": sec_by_id[sec_id]["housing"] if sec_id else "列治文成熟社区小学划片。",
            "introCn": intro,
            "color": PALETTE[(idx + 5) % len(PALETTE)],
            "feedsSecondaryId": sec_id, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        elem_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00010)})

    return {
        "district": "SD38",
        "schools": schools,
        "secGeo": {"type": "FeatureCollection", "features": sec_geo_feats},
        "midGeo": {"type": "FeatureCollection", "features": []},
        "elemGeo": {"type": "FeatureCollection", "features": elem_geo_feats},
    }

def build_sd36(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec):
    def unobs(arr):
        if not isinstance(arr, list) or len(arr) != 2 or not isinstance(arr[0], str): return arr
        def dec(s): return float("".join(chr(int(s[i:i+4])) for i in range(0, len(s), 5)))
        return [dec(arr[0]), dec(arr[1])]
    def decode_coords(c):
        if isinstance(c, list) and len(c) == 2 and isinstance(c[0], str): return unobs(c)
        return [decode_coords(x) for x in c] if isinstance(c, list) else c
    def parse_baragar(path):
        txt = open(path, encoding="utf-8", errors="ignore").read().strip()
        m = re.search(r"=\s*(\[[\s\S]*\])\s*;?\s*$", txt)
        arr = json.loads(m.group(1).replace("'", '"'))
        fc = arr[0]
        for f in fc["features"]:
            f["geometry"]["coordinates"] = decode_coords(f["geometry"]["coordinates"])
        return fc

    sec_sbc = parse_baragar(f"{RAW}/sd36_sec_sbc.json")
    sec_sc = parse_baragar(f"{RAW}/sd36_sec_sc.json")
    elem_sbc = parse_baragar(f"{RAW}/sd36_elem_sbc.json")
    elem_sc = parse_baragar(f"{RAW}/sd36_elem_sc.json")

    sec_pts = {f["properties"]["Name"]: f["geometry"]["coordinates"] for f in sec_sc["features"]}
    elem_pts = {f["properties"]["Name"]: f["geometry"]["coordinates"] for f in elem_sc["features"]}

    wfs_36 = wfs_by_dn["36"]
    def find_wfs_36(name):
        ns = norm_strict(name)
        for w in wfs_36:
            if norm_strict(w["OCCUPANT_NAME"]) == ns: return w
        nk = norm_key(name)
        for w in wfs_36:
            if norm_key(w["OCCUPANT_NAME"]) == nk: return w
        return None

    schools = []
    sec_geo_feats = []
    elem_geo_feats = []
    sec_polys = {}

    for idx, feat in enumerate(sec_sbc["features"]):
        nm = feat["properties"]["Name"].strip()
        snum = str(feat["properties"].get("Number", "")).strip().zfill(8)
        w = find_wfs_36(nm)
        full_name = w["OCCUPANT_NAME"] if w else nm
        sid = f"sd36-secondary-{slugify(nm)}"
        geom = shape(feat["geometry"]).buffer(0)
        sec_polys[sid] = (full_name, geom)

        pt = sec_pts.get(nm)
        lat = w["LATITUDE"] if w else (pt[1] if pt else round(geom.representative_point().y, 6))
        lng = w["LONGITUDE"] if w else (pt[0] if pt else round(geom.representative_point().x, 6))
        loc = (w.get("LOCALITY") or "Surrey") if w else "Surrey"
        addr = (w.get("PHYSICAL_ADDRESS") or f"{loc}, BC") if w else "Surrey, BC"

        prof = SD36_SEC_PROFILES.get(nm) or SD36_SEC_PROFILES.get(full_name) or {}
        bc_obj = lookup_by_name(grad_schools, "SD36", full_name, aliases=[nm], snum=snum)
        fr = lookup_by_name(fraser_sec, "SD36", full_name, aliases=[nm, nm.replace(" Secondary", "")])

        has_fi = prof.get("hasFI", (w and (w.get("EARLY_FRENCH_IMMERSION_OFFERED") == "YES" or w.get("LATE_FRENCH_IMMERSION_OFFERED") == "YES")) or False)
        has_apib = prof.get("hasAPIB", True)

        schools.append({
            "id": sid,
            "name": full_name,
            "district": "SD36",
            "districtLabel": "Surrey / White Rock (SD36)",
            "level": "secondary",
            "gradeSpan": "8–12",
            "locality": loc,
            "address": addr,
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC36",
            "districtProgramsUrl": "https://www.surreyschools.ca/specialty-choice-programs",
            "lat": lat, "lng": lng,
            "earlyFI": has_fi, "lateFI": False, "hasFI": has_fi,
            "hasAPIB": has_apib, "hasMandarin": False, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Semester (学期制)",
            "areas": prof.get("areas", [loc]),
            "tags": prof.get("tags", ["SD36 Secondary"]),
            "crowding": prof.get("crowding", "Surrey (SD36) 公立高中"),
            "housing": prof.get("housing", "覆盖素里/白石对应划片社区。"),
            "introCn": prof.get("introCn", f"{full_name} 是素里公立教育局（SD36）下属公立高中（Gr 8–12）。"),
            "color": PALETTE[idx % len(PALETTE)],
            "feedsSecondaryId": None, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        sec_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00022)})

    sec_by_id = {s["id"]: s for s in schools}

    for idx, feat in enumerate(elem_sbc["features"]):
        nm = feat["properties"]["Name"].strip()
        snum = str(feat["properties"].get("Number", "")).strip().zfill(8)
        w = find_wfs_36(nm)
        full_name = w["OCCUPANT_NAME"] if w else nm
        sid = f"sd36-elementary-{slugify(nm)}"
        geom = shape(feat["geometry"]).buffer(0)

        pt = elem_pts.get(nm)
        lat = w["LATITUDE"] if w else (pt[1] if pt else round(geom.representative_point().y, 6))
        lng = w["LONGITUDE"] if w else (pt[0] if pt else round(geom.representative_point().x, 6))
        loc = (w.get("LOCALITY") or "Surrey") if w else "Surrey"
        addr = (w.get("PHYSICAL_ADDRESS") or f"{loc}, BC") if w else "Surrey, BC"

        # Spatial feeder link: largest overlap with a secondary catchment
        best_sec_id, best_area = None, 0.0
        for sc_id, (_, sc_g) in sec_polys.items():
            ov = geom.intersection(sc_g).area
            if ov > best_area:
                best_area = ov
                best_sec_id = sc_id
        if best_sec_id:
            sec_by_id[best_sec_id]["feederElementaryIds"].append(sid)
        sec_name = sec_by_id[best_sec_id]["name"] if best_sec_id else None

        bc_obj = lookup_by_name(fsa_schools, "SD36", full_name, aliases=[nm], snum=snum)
        fr = lookup_by_name(fraser_elem, "SD36", full_name, aliases=[nm, nm.replace(" Elementary", "")])

        early_fi = (w and w.get("EARLY_FRENCH_IMMERSION_OFFERED") == "YES") or False
        late_fi = (w and w.get("LATE_FRENCH_IMMERSION_OFFERED") == "YES") or False
        spec = SD36_ELEM_SPECIALS.get(nm) or SD36_ELEM_SPECIALS.get(full_name) or {}
        extra_tags = list(spec.get("tags", []))
        if early_fi and not any("French" in t for t in extra_tags): extra_tags.append("Early French Immersion")
        if late_fi and not any("Late" in t for t in extra_tags): extra_tags.append("Late French Immersion")
        if not extra_tags: extra_tags = ["Neighbourhood Elementary (K–7)"]

        schools.append({
            "id": sid,
            "name": full_name,
            "district": "SD36",
            "districtLabel": "Surrey / White Rock (SD36)",
            "level": "elementary",
            "gradeSpan": "K–7",
            "locality": loc,
            "address": addr,
            "phone": (w.get("CONTACT_PHONE") or "") if w else "",
            "website": (w.get("WEBSITE_URL") or "") if w else "",
            "locatorUrl": "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC36",
            "districtProgramsUrl": "https://www.surreyschools.ca/specialty-choice-programs",
            "lat": lat, "lng": lng,
            "earlyFI": early_fi, "lateFI": late_fi, "hasFI": early_fi or late_fi,
            "hasAPIB": False, "hasMandarin": False, "atCapacity": False,
            "score": fr["score"] if fr else None,
            "scoreRank": fr["rank"] if fr else None,
            "scoreYear": fr["year"] if fr else None,
            "bc": bc_obj,
            "enrollment": "",
            "calendar": "Linear",
            "areas": sec_by_id[best_sec_id]["areas"][:2] if best_sec_id else [loc],
            "tags": extra_tags,
            "crowding": f"对口 {sec_name}" if sec_name else "素里/白石社区小学",
            "housing": sec_by_id[best_sec_id]["housing"] if best_sec_id else "素里/白石成熟社区小学划片。",
            "introCn": make_elem_intro(full_name, "Surrey SD36", loc, sec_name, early_fi, late_fi, False, extra_tags, bc_obj, fr["score"] if fr else None),
            "color": PALETTE[(idx + 7) % len(PALETTE)],
            "feedsSecondaryId": best_sec_id, "feedsMiddleId": None,
            "feederElementaryIds": [], "feederMiddleIds": [],
        })
        elem_geo_feats.append({"type": "Feature", "properties": {"id": sid}, "geometry": simplify_geom(geom, tol=0.00018)})

    return {
        "district": "SD36",
        "schools": schools,
        "secGeo": {"type": "FeatureCollection", "features": sec_geo_feats},
        "midGeo": {"type": "FeatureCollection", "features": []},
        "elemGeo": {"type": "FeatureCollection", "features": elem_geo_feats},
    }

def build_sd41_sd43(fraser_elem):
    orig = json.load(open(f"{WORK}/orig_sd41_sd43.json"))
    sec_by_id = {f["properties"]["id"]: f for f in orig["secGeo"]["features"]}
    mid_by_id = {f["properties"]["id"]: f for f in orig["midGeo"]["features"]}
    elem_by_id = {f["properties"]["id"]: f for f in orig["elemGeo"]["features"]}

    out = {}
    for sd in ("SD41", "SD43"):
        slist = []
        s_feats, m_feats, e_feats = [], [], []
        for s in orig["schools"]:
            if s["district"] != sd: continue
            s = dict(s)
            # Upgrade Elementary Fraser score uniformly to official 2026 Report Card where available
            if s["level"] == "elementary":
                fr = lookup_by_name(fraser_elem, sd, s["name"], aliases=[s["name"].replace(" Elementary", "")])
                if fr:
                    s["score"] = fr["score"]
                    s["scoreRank"] = fr["rank"]
                    s["scoreYear"] = fr["year"]
            slist.append(s)
            sid = s["id"]
            if sid in sec_by_id: s_feats.append(sec_by_id[sid])
            if sid in mid_by_id: m_feats.append(mid_by_id[sid])
            if sid in elem_by_id: e_feats.append(elem_by_id[sid])
        out[sd] = {
            "district": sd,
            "schools": slist,
            "secGeo": {"type": "FeatureCollection", "features": s_feats},
            "midGeo": {"type": "FeatureCollection", "features": m_feats},
            "elemGeo": {"type": "FeatureCollection", "features": e_feats},
        }
    return out["SD41"], out["SD43"], orig["distGeo"]

def main():
    print("Loading BC Ministry open data...")
    grad_schools, fsa_schools, comp = load_bc_ministry()
    print("Loading Fraser 2026 Elem + 2019 Sec...")
    fraser_elem, fraser_sec = load_fraser()

    wfs = json.load(open(f"{RAW}/bc_schools_k12.geojson"))
    wfs_by_dn = defaultdict(list)
    for f in wfs["features"]:
        p = f["properties"]
        if p["FACILITY_TYPE"] == "Standard School":
            wfs_by_dn[p["DISTRICT_NUMBER"]].append(p)

    sd41, sd43, orig_dist_geo = build_sd41_sd43(fraser_elem)
    sd39 = build_sd39(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec)
    sd38 = build_sd38(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec)
    sd36 = build_sd36(wfs_by_dn, grad_schools, fsa_schools, fraser_elem, fraser_sec)

    bundles = {"SD41": sd41, "SD43": sd43, "SD39": sd39, "SD38": sd38, "SD36": sd36}

    # Build clean district outline GeoJSON (union of each district's secondary catchments so coastlines & land borders are razor-sharp!)
    dist_meta = {
        "SD39": {"name": "Vancouver (SD39)", "short": "Vancouver", "cn": "温哥华", "color": "#0F766E", "center": [49.248, -123.122], "zoom": 12.1, "hasMiddle": False, "gradRate": comp.get("SD39")},
        "SD41": {"name": "Burnaby (SD41)", "short": "Burnaby", "cn": "本拿比", "color": "#1E3A8A", "center": [49.248, -122.978], "zoom": 12.4, "hasMiddle": False, "gradRate": comp.get("SD41")},
        "SD43": {"name": "Coquitlam / Tri-Cities (SD43)", "short": "Coquitlam", "cn": "高贵林三联市", "color": "#334155", "center": [49.276, -122.815], "zoom": 12.0, "hasMiddle": True, "gradRate": comp.get("SD43")},
        "SD38": {"name": "Richmond (SD38)", "short": "Richmond", "cn": "列治文", "color": "#B45309", "center": [49.163, -123.118], "zoom": 12.1, "hasMiddle": False, "gradRate": comp.get("SD38")},
        "SD36": {"name": "Surrey / White Rock (SD36)", "short": "Surrey", "cn": "素里 / 白石", "color": "#7C2D12", "center": [49.115, -122.815], "zoom": 11.4, "hasMiddle": False, "gradRate": comp.get("SD36")},
    }

    dist_geo_feats = []
    # Preserve original SD41 & SD43 outlines
    orig_dist_by_sd = {f["properties"]["district"]: f for f in orig_dist_geo["features"]}
    for sd in ("SD39", "SD41", "SD43", "SD38", "SD36"):
        if sd in orig_dist_by_sd:
            dist_geo_feats.append(orig_dist_by_sd[sd])
        else:
            b = bundles[sd]
            union_g = unary_union([shape(f["geometry"]).buffer(0.0001) for f in b["secGeo"]["features"]]).buffer(-0.0001)
            dist_geo_feats.append({
                "type": "Feature",
                "properties": {"district": sd, "name": dist_meta[sd]["name"]},
                "geometry": simplify_geom(union_g, tol=0.00035, prec=4),
            })
    with open(f"{OUT}/districts.geojson", "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": dist_geo_feats}, f, ensure_ascii=False, separators=(",", ":"))

    # Write per-district JSONs & build compact cross-district schools_index.json + manifest.json
    all_schools = []
    manifest_districts = []
    print("\n=== COVERAGE REPORT ===")
    for sd in ("SD39", "SD41", "SD43", "SD38", "SD36"):
        b = bundles[sd]
        slist = b["schools"]
        secs = [s for s in slist if s["level"] == "secondary"]
        mids = [s for s in slist if s["level"] == "middle"]
        elems = [s for s in slist if s["level"] == "elementary"]
        sec_bc = sum(1 for s in secs if s.get("bc"))
        sec_fr = sum(1 for s in secs if s.get("score") is not None)
        el_bc = sum(1 for s in elems if s.get("bc"))
        el_fr = sum(1 for s in elems if s.get("score") is not None)
        path = f"{OUT}/{sd}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(b, f, ensure_ascii=False, separators=(",", ":"))
        kb = os.path.getsize(path) / 1024
        print(f"  {sd} ({dist_meta[sd]['short']:9s}): total={len(slist):3d} (Sec {len(secs):2d}, Mid {len(mids):2d}, Elem {len(elems):3d}) | BC: Sec {sec_bc}/{len(secs)}, Elem {el_bc}/{len(elems)} | Fraser: Sec {sec_fr}/{len(secs)}, Elem {el_fr}/{len(elems)} | {kb:.0f} KB")
        # Print any unmatched secondary schools
        for s in secs:
            if not s.get("bc"): print(f"    [NO BC SEC] {sd} {s['name']}")
            if s.get("score") is None: print(f"    [NO FRASER SEC] {sd} {s['name']}")

        manifest_districts.append({
            "id": sd,
            **dist_meta[sd],
            "counts": {"total": len(slist), "secondary": len(secs), "middle": len(mids), "elementary": len(elems)},
            "file": f"data/{sd}.json",
        })
        all_schools.extend(slist)

    with open(f"{OUT}/schools_index.json", "w", encoding="utf-8") as f:
        json.dump(all_schools, f, ensure_ascii=False, separators=(",", ":"))
    with open(f"{OUT}/manifest.json", "w", encoding="utf-8") as f:
        json.dump({
            "title": "Metro Vancouver School Zones Map · 大温五区学区交互地图",
            "totalSchools": len(all_schools),
            "districts": manifest_districts,
            "ratings": {
                "bc": "BC 教育部开放数据（高中 2024/25 省毕业统考 + 6 年毕业率；初小 2025/26 FSA 省统考）",
                "fraser": "Fraser Institute 榜单（小学 2026 最新报告 / 1,032 校；高中 2018–19 末次报告 / 252 校，2019 后停更；初中无排名）",
            },
        }, f, ensure_ascii=False, indent=2)

    print(f"\nGRAND TOTAL: {len(all_schools)} schools across 5 districts!")
    print(f"schools_index.json: {os.path.getsize(f'{OUT}/schools_index.json')/1024:.0f} KB")
    print(f"districts.geojson: {os.path.getsize(f'{OUT}/districts.geojson')/1024:.0f} KB")

if __name__ == "__main__":
    main()
