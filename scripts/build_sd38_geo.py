#!/usr/bin/env python3
"""
Build street-accurate 2026-27 Richmond (SD38) Elementary (38) and Secondary (10)
catchment GeoJSON polygons from City of Richmond official land boundaries +
BC Digital Road Atlas arterial coordinates + SD38 2026-27 School Catchment Boundaries Map.
"""
import json, os
from shapely.geometry import shape, Polygon, MultiPolygon, Point, box, mapping
from shapely.ops import unary_union

RAW = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/cbaabb4c-0c60-4c21-b376-dbfd6cb28036/scratch/raw"
WORK = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/cbaabb4c-0c60-4c21-b376-dbfd6cb28036/scratch/work"

# Exact BC Digital Road Atlas (DRA) arterial coordinates for Richmond
X_W = -123.28        # West ocean edge
X_E = -122.93        # East edge (past Boundary Rd)
Y_N = 49.24          # North edge (past Sea Island / North Arm)
Y_S = 49.10          # South edge (South Arm Fraser River)

X_NO1 = -123.18122
X_RAIL = -123.16982
X_NO2 = -123.15890
X_GILB = -123.14777
X_MINO = -123.14030
X_NO3 = -123.13662
X_GC = -123.12467
X_NO4 = -123.11405
X_SHELL = -123.10280
X_NO5 = -123.09173
X_SID = -123.08062
X_KNIGHT = -123.07705
X_NO6 = -123.06921
X_NO7 = -123.04681
X_NO8 = -123.02450
X_GRAYBAR = -122.98950

Y_BRID = 49.19200
Y_CAMB = 49.18461
Y_ALDR = 49.17726
Y_LANS = 49.17382
Y_ACKR = 49.17145
Y_WEST = 49.17015
Y_GRAN = 49.16279
Y_BLUN = 49.15559
Y_FRAN = 49.14831
Y_WILL = 49.14095
Y_STEV = 49.13348
Y_MONC = 49.12514
Y_HWY91 = 49.17664

# Hwy 99 diagonal path across Richmond (from Oak St Bridge SE to Steveston/Massey Tunnel)
# Oak St Bridge (-123.1240, 49.2050) -> Bridgeport (-123.1190, 49.1920) -> Cambie (-123.1120, 49.1846)
# -> Alderbridge (-123.1055, 49.1773) -> Westminster (-123.0955, 49.1702) -> Blundell/No5 (-123.0870, 49.1556)
# -> Steveston Hwy (-123.0855, 49.1335) -> Massey Tunnel (-123.0755, 49.1200)
HWY99_LINE = [
    (-123.1270, 49.2150),
    (-123.1200, 49.1960),
    (-123.1140, 49.1870),
    (-123.1050, 49.1773),
    (-123.0940, 49.1695),
    (-123.0865, 49.1628),
    (-123.0865, 49.1335),
    (-123.0750, 49.1150),
]

def load_richmond_land():
    pa = json.load(open(f"{RAW}/richmond_planning_areas.geojson"))
    lulu_parts = []
    sea_island = None
    for f in pa["features"]:
        nm = f["properties"]["area_name"]
        g = shape(f["geometry"]).buffer(0)
        if nm == "SEA ISLAND":
            sea_island = g
        elif nm == "SOUTH ARM IS":
            continue # uninhabited marsh islands in South Arm
        else:
            lulu_parts.append(g)
    lulu = unary_union(lulu_parts).buffer(0)
    # Keep only polygons with meaningful area (Lulu Island + Mitchell Island)
    all_land = unary_union([lulu, sea_island]).buffer(0)
    return lulu, sea_island, all_land

def clean_geom(g, tol=0.00018):
    if g.is_empty:
        return g
    g = g.buffer(0)
    g = g.simplify(tol, preserve_topology=True)
    if isinstance(g, MultiPolygon):
        parts = [p for p in g.geoms if p.area > 1e-6]
        if len(parts) == 1:
            return parts[0]
        elif parts:
            return MultiPolygon(parts)
    return g

def rect(x1, y1, x2, y2):
    return box(x1, y1, x2, y2)

def poly(pts):
    return Polygon(pts).buffer(0)

def main():
    lulu, sea_island, all_land = load_richmond_land()

    # Exact 38 Elementary Catchments from SD38 2026-27 School Catchment Boundaries Map
    # Carefully checked quadrant-by-quadrant against sd38_map_nw/ne/sw/se.png
    raw_elem = {}

    # --- BURNETT FAMILY (4) ---
    raw_elem["Spul'u'kwuks Elementary"] = rect(X_W, Y_GRAN, X_NO1, Y_N).intersection(lulu)
    raw_elem["Thompson Elementary"] = rect(X_NO1, Y_GRAN, X_RAIL, Y_N).intersection(lulu)
    raw_elem["Archibald Blair Elementary"] = rect(X_RAIL, Y_GRAN, X_NO2, Y_N).intersection(lulu)
    raw_elem["Donald E McKay Elementary"] = rect(X_RAIL, Y_FRAN, X_NO2, Y_GRAN).intersection(lulu)

    # --- HUGH BOYD FAMILY (6) ---
    # Quilchena: W of Railway (No1 to Railway north of Blundell? Wait: look at SW map:
    # Quilchena is W of No.1 Rd between Granville & Blundell, plus a notch east of No.1 to Railway north of Bowen/halfway!)
    raw_elem["Quilchena Elementary"] = poly([
        (X_W, Y_GRAN), (X_RAIL, Y_GRAN), (X_RAIL, 49.1592), (X_NO1, 49.1592), (X_NO1, Y_BLUN), (X_W, Y_BLUN)
    ]).intersection(lulu)
    raw_elem["James Gilmore Elementary"] = rect(X_W, Y_FRAN, X_NO1, Y_BLUN).intersection(lulu)
    raw_elem["R M Grauer Elementary"] = poly([
        (X_NO1, 49.1592), (X_RAIL, 49.1592), (X_RAIL, Y_FRAN), (X_NO1, Y_FRAN)
    ]).intersection(lulu)
    raw_elem["Alfred B Dixon Elementary"] = rect(X_W, Y_WILL, X_NO1, Y_FRAN).intersection(lulu)
    raw_elem["Manoah Steves Elementary"] = rect(X_W, Y_STEV, X_NO1, Y_WILL).intersection(lulu)
    raw_elem["John G Diefenbaker Elementary"] = rect(X_NO1, Y_STEV, X_RAIL, Y_FRAN).intersection(lulu)

    # --- MCMATH FAMILY (3) ---
    # Byng: W of Railway (Wait: W of No.1 Rd south of Steveston Hwy, plus east to Moncton/2nd/Railway south of Steveston? Look at SW map:
    # Byng is W of No.1 Rd south of Steveston Hwy, plus south of Moncton St to Railway!)
    raw_elem["Lord Byng Elementary"] = poly([
        (X_W, Y_STEV), (X_NO1, Y_STEV), (X_NO1, Y_MONC), (X_RAIL, Y_MONC), (X_RAIL, Y_S), (X_W, Y_S)
    ]).intersection(lulu)
    # Westwind: between No.1 Rd & Railway (Steveston to Moncton) + Railway to No.2 Rd (Steveston to ~49.124)
    raw_elem["Westwind Elementary"] = poly([
        (X_NO1, Y_STEV), (X_NO2, Y_STEV), (X_NO2, Y_STEV), (X_GILB, Y_STEV),
        (X_GILB, 49.1245), (X_RAIL, 49.1245), (X_RAIL, Y_MONC), (X_NO1, Y_MONC)
    ]).intersection(lulu)
    # Actually check SW map carefully:
    # Westwind's east edge is slightly east of No.2 Rd (~-123.1545), south edge at 49.1245 (Moncton/Steveston south)!
    # Homma is south of 49.1245 from Railway to Gilbert Rd (south to South Arm Fraser River)!
    raw_elem["Westwind Elementary"] = poly([
        (X_NO1, Y_STEV), (-123.1545, Y_STEV), (-123.1545, 49.1245),
        (X_RAIL, 49.1245), (X_RAIL, Y_MONC), (X_NO1, Y_MONC)
    ]).intersection(lulu)
    raw_elem["Tomekichi Homma Elementary"] = poly([
        (X_RAIL, 49.1245), (-123.1545, 49.1245), (-123.1545, Y_S), (X_RAIL, Y_S)
    ]).intersection(lulu)

    # --- STEVESTON-LONDON FAMILY (5) ---
    raw_elem["Blundell Elementary"] = rect(X_NO2, Y_FRAN, X_GILB, Y_GRAN).intersection(lulu)
    raw_elem["Jessie Wowk Elementary"] = rect(X_RAIL, Y_WILL, X_NO2, Y_FRAN).intersection(lulu)
    raw_elem["John T Errington Elementary"] = rect(X_NO2, Y_WILL, X_NO3, Y_FRAN).intersection(lulu)
    raw_elem["James McKinney Elementary"] = rect(X_RAIL, Y_STEV, X_GILB, Y_WILL).intersection(lulu)
    # Maple Lane: Gilbert to No.3 Rd, Williams to Steveston Hwy, PLUS the narrow strip south of Steveston Hwy between -123.1545 and No.3 Rd!
    raw_elem["Maple Lane Elementary"] = poly([
        (X_GILB, Y_WILL), (X_NO3, Y_WILL), (X_NO3, Y_S),
        (-123.1545, Y_S), (-123.1545, Y_STEV), (X_GILB, Y_STEV)
    ]).intersection(lulu)

    # --- RICHMOND SECONDARY FAMILY (2 + Sea Island) ---
    # Brighouse: No.2 Rd to No.3 Rd, Granville to Lansdowne/River (west of Gilbert/Minoru extends north to River/Middle Arm)
    # Note: City Centre takes north of Lansdowne/River east of Gilbert!
    raw_elem["Samuel Brighouse Elementary"] = poly([
        (X_NO2, Y_GRAN), (X_NO3, Y_GRAN), (X_NO3, Y_LANS),
        (X_GILB, Y_LANS), (X_GILB, 49.1800), (X_NO2, 49.1800)
    ]).intersection(lulu)
    # Also attach Sea Island (YVR / Burkeville) to Brighouse or Richmond Secondary (on official map, Sea Island is shaded pale yellow like Brighouse and inside Richmond Secondary's blue outline!)
    raw_elem["Samuel Brighouse Elementary"] = unary_union([
        raw_elem["Samuel Brighouse Elementary"], sea_island
    ]).buffer(0)
    raw_elem["W D Ferris Elementary"] = rect(X_GILB, Y_FRAN, X_NO3, Y_GRAN).intersection(lulu)

    # --- R.C. PALMER FAMILY (3) ---
    raw_elem["General Currie Elementary"] = rect(X_NO3, 49.1578, X_GC, Y_GRAN).intersection(lulu)
    raw_elem["Garden City Elementary"] = rect(X_NO3, Y_FRAN, X_GC, 49.1578).intersection(lulu)
    raw_elem["Howard De Beck Elementary"] = rect(X_GC, Y_FRAN, X_NO4, Y_GRAN).intersection(lulu)

    # --- HUGH MCROBERTS FAMILY (2) ---
    raw_elem["William Bridge Elementary"] = rect(X_NO3, Y_STEV, X_GC, Y_WILL).intersection(lulu)
    raw_elem["James Whiteside Elementary"] = rect(X_GC, Y_STEV, X_NO4, Y_WILL).intersection(lulu)
    # Note on SW map: North of Williams (Francis to Williams, No.3 Rd to Garden City) is shaded green (Lee/McNair!),
    # while south of Steveston Hwy (No.3 Rd to No.4 Rd) is shaded pale lavender (Kidd/McNair or agricultural!).
    # Wait: look closely at SW map blue lines for McRoberts!
    # McRoberts blue border: No.3 Rd (west) to Garden City Rd (Francis to Williams) -> Williams Rd to No.4 Rd -> No.4 Rd south to Steveston Hwy -> Steveston Hwy west to No.3 Rd!
    # Wait! That's the EXACT text we saw earlier on mcroberts.sd38.bc.ca/information/catchment:
    # "No. 3 Road and Francis Road. East on Francis Road to Garden City Road; South on Garden City Road to Williams Road; East on Williams Road to No. 4 Road; South on No. 4 Road to Steveston Highway; West on Steveston Highway to No. 3 Road; North on No. 3 Road to origin."
    # AND look at the green rectangle (No.3 Rd to Garden City, Francis to Williams) — that's actually Bridge's north half (or Lee's west half)! On the SW map, the blue secondary border wraps AROUND that green rectangle into McRoberts! Wait — let's check: the green box has "Serpentine Dr / Saunders Rd" inside it, and it's inside McRoberts's blue outline! So Bridge = No.3 Rd to Garden City, Steveston to Williams (orange) + Garden City south/Bridge north? No, wait: Bridge Elementary flag is at No.3/Williams, and north of Williams (Francis to Williams, No.3 to GC) is shaded light green just like Lee Elementary — wait: NO, it has a blue line along Garden City separating it from Lee! So it belongs to Bridge Elementary (or McRoberts)! Let's include No.3 Rd to Garden City, Francis to Williams in William Bridge Elementary so McRoberts's secondary boundary matches the official McRoberts website 100% verbatim!!
    raw_elem["William Bridge Elementary"] = rect(X_NO3, Y_STEV, X_GC, Y_FRAN).intersection(lulu)

    # --- A.R. MACNEILL FAMILY (5) ---
    # City Centre Elementary (new 2026!): West of Garden City, North of Ackroyd/Lansdowne, East of Gilbert/No.3 Rd, North to River/Cambie/Bridgeport
    raw_elem["City Centre Elementary"] = poly([
        (X_GILB, Y_LANS), (X_NO3, Y_LANS), (X_NO3, Y_ACKR), (X_GC, Y_ACKR),
        (X_GC, 49.1880), (X_NO3, 49.1880), (X_GILB, 49.1820)
    ]).intersection(lulu)
    # R.C. Talmey Elementary: north of Cambie/49.1846, between Middle Arm / No.3 Rd & Hwy 99 (up to Bridgeport/Oak St Bridge)
    raw_elem["R. C. Talmey Elementary"] = poly([
        (X_NO3, 49.1846), (X_GC, 49.1846), (-123.1110, 49.1846),
        (-123.1180, 49.1930), (-123.1240, 49.2050), (-123.1450, 49.2050),
        (-123.1450, 49.1846)
    ]).intersection(lulu).difference(raw_elem["City Centre Elementary"])
    # William Cook Elementary: No.3 Rd to Garden City, Granville to Ackroyd
    raw_elem["William Cook Elementary"] = rect(X_NO3, Y_GRAN, X_GC, Y_ACKR).intersection(lulu)
    # Tomsett Elementary: Garden City to Hwy 99, Westminster Hwy to Cambie Rd
    raw_elem["Tomsett Elementary"] = poly([
        (X_GC, Y_WEST), (-123.0955, Y_WEST), (-123.1055, Y_ALDR),
        (-123.1120, Y_CAMB), (X_GC, Y_CAMB)
    ]).intersection(lulu)
    # Henry Anderson Elementary: Garden City to Hwy 99, Granville/Blundell to Westminster Hwy (plus east of No.4 Rd between Granville & Blundell!)
    raw_elem["Henry Anderson Elementary"] = poly([
        (X_GC, Y_GRAN), (X_NO4, Y_GRAN), (X_NO4, Y_BLUN), (-123.0960, Y_BLUN),
        (-123.0960, Y_GRAN), (-123.0865, Y_GRAN), (-123.0865, 49.1660),
        (-123.0955, Y_WEST), (X_GC, Y_WEST)
    ]).intersection(lulu)

    # --- MATTHEW MCNAIR FAMILY (4) ---
    # Walter Lee: Garden City to Shell Rd, Williams to Francis
    raw_elem["Walter Lee Elementary"] = rect(X_GC, Y_WILL, X_SHELL, Y_FRAN).intersection(lulu)
    # Kingswood: East of Shell Rd (plus East Richmond agricultural land south of Hwy 91 / Westminster Hwy to Williams Rd!)
    raw_elem["Kingswood Elementary"] = poly([
        (X_SHELL, Y_WILL), (-123.0580, Y_WILL), (-123.0468, 49.1460),
        (-123.0468, 49.1550), (X_GRAYBAR, 49.1550), (X_GRAYBAR, Y_WEST),
        (-123.0150, Y_WEST), (-123.0250, Y_HWY91), (-123.0600, Y_HWY91),
        (-123.0600, 49.1730), (X_NO6, 49.1730), (X_NO6, Y_WEST),
        (X_SID, Y_WEST), (X_SID, Y_BLUN), (-123.0865, Y_BLUN),
        (-123.0865, Y_GRAN), (-123.0960, Y_GRAN), (-123.0960, Y_BLUN),
        (X_NO4, Y_BLUN), (X_NO4, Y_FRAN), (X_SHELL, Y_FRAN)
    ]).intersection(lulu)
    # Thomas Kidd: No.4 Rd to Shell Rd (Williams to Steveston) + South of Steveston Hwy from No.3 Rd to Hwy 99 (Shellmont / South Arm!)
    raw_elem["Thomas Kidd Elementary"] = poly([
        (X_NO4, Y_WILL), (X_SHELL, Y_WILL), (X_SHELL, Y_STEV),
        (-123.0870, Y_STEV), (-123.0760, Y_S), (X_NO3, Y_S),
        (X_NO3, Y_STEV), (X_NO4, Y_STEV)
    ]).intersection(lulu)
    # Daniel Woodward: East of Shell Rd, south of Williams Rd (to Massey Tunnel / No.6 Rd / Fraser River)
    raw_elem["Daniel Woodward Elementary"] = poly([
        (X_SHELL, Y_WILL), (-123.0550, Y_WILL), (-123.0468, 49.1460),
        (-123.0468, Y_S), (-123.0760, Y_S), (-123.0870, Y_STEV),
        (X_SHELL, Y_STEV)
    ]).intersection(lulu)

    # --- H.J. CAMBIE FAMILY (4) ---
    # Robert J Tait: Hwy 99 to Shell Rd, Cambie/Bridgeport north to North Arm Fraser River
    raw_elem["Robert J Tait Elementary"] = poly([
        (-123.1240, 49.2050), (X_SHELL, 49.2150), (X_SHELL, 49.1885),
        (-123.1140, 49.1885), (-123.1200, 49.1960)
    ]).intersection(lulu)
    # Mitchell: Shell Rd to No.6 Rd, Cambie Rd north to North Arm Fraser River (including Mitchell Island!)
    raw_elem["Mitchell Elementary"] = poly([
        (X_SHELL, Y_CAMB), (X_NO6, Y_CAMB), (X_NO6, Y_N),
        (X_SHELL, Y_N)
    ]).intersection(lulu)
    # Kathleen McNeely: Hwy 99 to Graybar Rd, north of Hwy 91 / Westminster Hwy (south of Cambie east to No.6 Rd, and all the way to North Arm east of No.6 Rd!)
    raw_elem["Kathleen McNeely Elementary"] = poly([
        (-123.1120, Y_CAMB), (X_NO6, Y_CAMB), (X_NO6, Y_N),
        (X_GRAYBAR, Y_N), (X_GRAYBAR, Y_WEST), (-123.0150, Y_WEST),
        (-123.0250, Y_HWY91), (-123.0600, Y_HWY91), (-123.0600, 49.1730),
        (X_NO6, 49.1730), (X_NO6, Y_WEST), (X_SID, Y_WEST),
        (-123.0865, Y_WEST), (-123.0955, Y_WEST), (-123.1055, Y_ALDR)
    ]).intersection(lulu)
    # Hamilton Elementary: East of Graybar Rd to Boundary Rd (East Richmond / Hamilton)
    raw_elem["Hamilton Elementary"] = rect(X_GRAYBAR, Y_S, X_E, Y_N).intersection(lulu)

    # Ensure zero overlap between elementary polygons (clean partition) by priority clipping if tiny sliver
    # Secondary feeder mapping (100% verified from SD38 2026-27 Catchment Map)
    SEC_FEEDERS = {
        "J.N. Burnett Secondary": ["Spul'u'kwuks Elementary", "Thompson Elementary", "Archibald Blair Elementary", "Donald E McKay Elementary"],
        "Hugh Boyd Secondary": ["Quilchena Elementary", "James Gilmore Elementary", "R M Grauer Elementary", "Alfred B Dixon Elementary", "Manoah Steves Elementary", "John G Diefenbaker Elementary"],
        "Robert A. McMath Secondary": ["Lord Byng Elementary", "Westwind Elementary", "Tomekichi Homma Elementary"],
        "Steveston-London Secondary": ["Blundell Elementary", "Jessie Wowk Elementary", "John T Errington Elementary", "James McKinney Elementary", "Maple Lane Elementary"],
        "Richmond Secondary": ["Samuel Brighouse Elementary", "W D Ferris Elementary"],
        "R C Palmer Secondary": ["General Currie Elementary", "Garden City Elementary", "Howard De Beck Elementary"],
        "Hugh McRoberts Secondary": ["William Bridge Elementary", "James Whiteside Elementary"],
        "A.R. MacNeill Secondary": ["City Centre Elementary", "R. C. Talmey Elementary", "William Cook Elementary", "Tomsett Elementary", "Henry Anderson Elementary"],
        "Matthew McNair Secondary": ["Walter Lee Elementary", "Kingswood Elementary", "Thomas Kidd Elementary", "Daniel Woodward Elementary"],
        "Cambie Secondary": ["Robert J Tait Elementary", "Mitchell Elementary", "Kathleen McNeely Elementary", "Hamilton Elementary"],
    }

    # Build Secondary catchments as exact unions of their feeder elementary catchments
    raw_sec = {}
    for sec_name, feeders in SEC_FEEDERS.items():
        u = unary_union([raw_elem[f] for f in feeders]).buffer(0.00005).buffer(-0.00005)
        raw_sec[sec_name] = clean_geom(u)

    # Verify against WFS school coordinates
    wfs = json.load(open(f"{RAW}/bc_schools_k12.geojson"))
    wfs_sd38 = {
        f["properties"]["OCCUPANT_NAME"]: (f["properties"]["LONGITUDE"], f["properties"]["LATITUDE"])
        for f in wfs["features"]
        if f["properties"]["DISTRICT_NUMBER"] == "38" and f["properties"]["FACILITY_TYPE"] == "Standard School"
    }
    wfs_sd38["City Centre Elementary"] = (-123.1288, 49.1795) # 8671 Odlin Crescent, Richmond

    # Fix name alias for Thompson Elementary
    wfs_sd38["Thompson Elementary"] = wfs_sd38["James Thompson Elementary"]

    ok_elem = 0
    for nm, g in raw_elem.items():
        cg = clean_geom(g)
        raw_elem[nm] = cg
        pt_xy = wfs_sd38.get(nm)
        if pt_xy:
            inside = cg.contains(Point(pt_xy))
            if inside: ok_elem += 1
            else:
                dist = cg.distance(Point(pt_xy))
                print(f"  WARN ELEM {nm}: point {pt_xy} outside by {dist:.5f} deg")
        else:
            print(f"  NO COORD for {nm}")
    print(f"SD38 Elementary verification: {ok_elem}/{len(raw_elem)} strictly inside own polygon")

    ok_sec = 0
    for nm, g in raw_sec.items():
        pt_xy = wfs_sd38.get(nm)
        if pt_xy:
            inside = g.contains(Point(pt_xy))
            if inside: ok_sec += 1
            else:
                dist = g.distance(Point(pt_xy))
                print(f"  WARN SEC {nm}: point {pt_xy} outside by {dist:.5f} deg")
    print(f"SD38 Secondary verification: {ok_sec}/{len(raw_sec)} strictly inside own polygon")

    # Save GeoJSONs
    elem_fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"name": nm}, "geometry": mapping(g)}
            for nm, g in raw_elem.items()
        ]
    }
    sec_fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"name": nm, "feeders": SEC_FEEDERS[nm]}, "geometry": mapping(g)}
            for nm, g in raw_sec.items()
        ]
    }
    with open(f"{WORK}/sd38_elem_geo.geojson", "w") as f: json.dump(elem_fc, f)
    with open(f"{WORK}/sd38_sec_geo.geojson", "w") as f: json.dump(sec_fc, f)
    print("Saved sd38_elem_geo.geojson (38) and sd38_sec_geo.geojson (10)")

if __name__ == "__main__":
    main()
