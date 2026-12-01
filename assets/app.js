(async function () {
  "use strict";

  // ===========================================================================
  // 1. District Registry & Async Per-District Data Loader
  // ===========================================================================
  const DISTRICT_INFO = {
    SD39: {
      name: "Vancouver (SD39)", cn: "温哥华", color: "#0f766e",
      center: [49.248, -123.122], zoom: 12.15, hasMiddle: false,
      locatorUrl: "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC39",
      geoNote: "VSB 2026 官方 GIS Shapefile 划片边界"
    },
    SD41: {
      name: "Burnaby (SD41)", cn: "本拿比", color: "#1e3a8a",
      center: [49.248, -122.978], zoom: 12.45, hasMiddle: false,
      locatorUrl: "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC41",
      geoNote: "Burnaby (SD41) 划片示意边界"
    },
    SD43: {
      name: "Coquitlam / Tri-Cities (SD43)", cn: "高贵林三联市", color: "#334155",
      center: [49.276, -122.815], zoom: 12.05, hasMiddle: true,
      locatorUrl: "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC43",
      geoNote: "Coquitlam / Tri-Cities (SD43) 划片示意边界"
    },
    SD38: {
      name: "Richmond (SD38)", cn: "列治文", color: "#b45309",
      center: [49.162, -123.118], zoom: 12.2, hasMiddle: false,
      locatorUrl: "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC38",
      geoNote: "SD38 2026–27 官方学区边界图 + 列治文干道网格重建"
    },
    SD36: {
      name: "Surrey / White Rock (SD36)", cn: "素里 / 白石", color: "#7c2d12",
      center: [49.115, -122.815], zoom: 11.45, hasMiddle: false,
      locatorUrl: "https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC36",
      geoNote: "Surrey Schools (SD36) 2026 官方 Baragar GIS 划片边界"
    }
  };
  const ALL_DISTRICTS = ["SD39", "SD41", "SD43", "SD38", "SD36"];

  const loadingToast = document.getElementById("loadingToast");
  const loadingToastText = document.getElementById("loadingToastText");
  let activeLoads = 0;
  function showLoading(msg) {
    activeLoads++;
    loadingToastText.textContent = msg || "正在加载学区边界...";
    loadingToast.classList.remove("hidden");
  }
  function hideLoading() {
    activeLoads = Math.max(0, activeLoads - 1);
    if (activeLoads === 0) loadingToast.classList.add("hidden");
  }

  // Load lightweight index & district outlines immediately
  showLoading("正在加载大温五区学校索引...");
  let manifest, distGeo, schools;
  try {
    [manifest, distGeo, schools] = await Promise.all([
      fetch("./data/manifest.json").then(r => r.json()),
      fetch("./data/districts.geojson").then(r => r.json()),
      fetch("./data/schools_index.json").then(r => r.json())
    ]);
  } catch (err) {
    loadingToastText.textContent = "数据加载失败，请刷新页面重试";
    console.error("Failed to load base data:", err);
    return;
  } finally {
    hideLoading();
  }

  const byId = Object.fromEntries(schools.map(s => [s.id, s]));

  // Per-district GeoJSON cache (loaded asynchronously on demand)
  const geoCache = {
    secondary: new Map(), // sd -> Feature[]
    middle: new Map(),
    elementary: new Map()
  };
  const loadedDistricts = new Set();
  const inFlightDistricts = new Map();

  async function ensureDistrictLoaded(sd) {
    if (loadedDistricts.has(sd)) return;
    if (inFlightDistricts.has(sd)) return inFlightDistricts.get(sd);

    const info = DISTRICT_INFO[sd];
    showLoading(`正在加载 ${info ? info.cn : sd} 学区边界...`);
    const p = fetch(`./data/${sd}.json`)
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(bundle => {
        geoCache.secondary.set(sd, bundle.secGeo?.features || []);
        geoCache.middle.set(sd, bundle.midGeo?.features || []);
        geoCache.elementary.set(sd, bundle.elemGeo?.features || []);
        loadedDistricts.add(sd);
      })
      .catch(err => {
        console.error(`Failed loading ${sd}:`, err);
      })
      .finally(() => {
        inFlightDistricts.delete(sd);
        hideLoading();
      });

    inFlightDistricts.set(sd, p);
    return p;
  }

  async function ensureAllDistrictsLoaded() {
    const missing = ALL_DISTRICTS.filter(sd => !loadedDistricts.has(sd));
    if (!missing.length) return;
    await Promise.all(missing.map(sd => ensureDistrictLoaded(sd)));
  }

  function getActiveFeatures(level, districtFilter) {
    const mapBySd = geoCache[level];
    if (!mapBySd) return [];
    const targetSds = districtFilter === "all" ? ALL_DISTRICTS : [districtFilter];
    const out = [];
    for (const sd of targetSds) {
      const arr = mapBySd.get(sd);
      if (arr) out.push(...arr);
    }
    return out;
  }

  // Popular neighbourhoods & hubs across all 5 Metro Vancouver districts
  const QUICK_PLACES = [
    // Vancouver (SD39)
    { name: "UBC / Wesbrook Village, Vancouver", sub: "Vancouver · University Hill Catchment", lat: 49.2545, lng: -123.2360 },
    { name: "West Point Grey / Dunbar, Vancouver", sub: "Vancouver West · Lord Byng Area", lat: 49.2615, lng: -123.1930 },
    { name: "Kitsilano (West 4th & Vine), Vancouver", sub: "Vancouver West · Kitsilano Secondary", lat: 49.2683, lng: -123.1580 },
    { name: "Kerrisdale (41st & West Blvd), Vancouver", sub: "Vancouver West · Point Grey / Magee", lat: 49.2345, lng: -123.1555 },
    { name: "Oakridge Park (41st & Cambie), Vancouver", sub: "Vancouver · Eric Hamber / Churchill", lat: 49.2266, lng: -123.1165 },
    { name: "Downtown / Yaletown, Vancouver", sub: "Vancouver · King George / Elsie Roy", lat: 49.2755, lng: -123.1225 },
    { name: "River District, South Vancouver", sub: "Vancouver South · Killarney Area", lat: 49.2065, lng: -123.0380 },
    { name: "Mount Pleasant / Main St, Vancouver", sub: "Vancouver Central · Sir Charles Tupper", lat: 49.2600, lng: -123.1010 },
    // Richmond (SD38)
    { name: "Richmond Centre / Brighouse", sub: "Richmond · Richmond Secondary (IB)", lat: 49.1655, lng: -123.1400 },
    { name: "Steveston Village, Richmond", sub: "Richmond SW · McMath Secondary (FI)", lat: 49.1260, lng: -123.1815 },
    { name: "Terra Nova, Richmond", sub: "Richmond NW · Burnett / Spul'u'kwuks", lat: 49.1705, lng: -123.1885 },
    { name: "Broadmoor / South Arm, Richmond", sub: "Richmond Central · McRoberts / Steveston-London", lat: 49.1415, lng: -123.1320 },
    { name: "West Cambie / Alexandra, Richmond", sub: "Richmond North · A.R. MacNeill", lat: 49.1795, lng: -123.1220 },
    { name: "Hamilton, East Richmond", sub: "East Richmond · Cambie Secondary", lat: 49.1760, lng: -122.9650 },
    // Surrey / White Rock (SD36)
    { name: "White Rock / Semiahmoo Town Centre", sub: "South Surrey · Semiahmoo Secondary (IB)", lat: 49.0290, lng: -122.8065 },
    { name: "Grandview Heights / Morgan Creek, Surrey", sub: "South Surrey · Grandview Heights Secondary", lat: 49.0485, lng: -122.7785 },
    { name: "Ocean Park / Crescent Beach, Surrey", sub: "South Surrey · Elgin Park Secondary", lat: 49.0430, lng: -122.8680 },
    { name: "Fraser Heights (台湾村), Surrey", sub: "North Surrey · Fraser Heights (SFU Science)", lat: 49.1990, lng: -122.7740 },
    { name: "Fleetwood Town Centre, Surrey", sub: "Surrey Central · Fleetwood Park Secondary", lat: 49.1560, lng: -122.7900 },
    { name: "Guildford Town Centre, Surrey", sub: "North Surrey · Johnston Heights (IB) / North Surrey", lat: 49.1895, lng: -122.8015 },
    { name: "Surrey Central / King George Hub", sub: "Surrey City Centre · SkyTrain & SFU", lat: 49.1890, lng: -122.8485 },
    { name: "Cloverdale / Clayton Heights, Surrey", sub: "East Surrey · Lord Tweedsmuir / Salish", lat: 49.1155, lng: -122.7350 },
    // Burnaby (SD41)
    { name: "Metrotown (4500 Kingsway, Burnaby)", sub: "Burnaby · SkyTrain & Major Hub", lat: 49.2276, lng: -123.0013 },
    { name: "Brentwood Town Centre, Burnaby", sub: "North Burnaby · SkyTrain High-Rise Hub", lat: 49.2666, lng: -123.0016 },
    { name: "Deer Lake / Buckingham Heights, Burnaby", sub: "Central Burnaby · Prestige Detached", lat: 49.2395, lng: -122.9690 },
    { name: "SFU / UniverCity, Burnaby Mountain", sub: "Burnaby Mountain · University Community", lat: 49.2781, lng: -122.9125 },
    { name: "Lougheed Town Centre, Burnaby", sub: "North East Burnaby · SkyTrain Hub", lat: 49.2485, lng: -122.8970 },
    // Coquitlam / Tri-Cities (SD43)
    { name: "Coquitlam Centre (1169 Pinetree Way)", sub: "Coquitlam · Lafarge Lake / SkyTrain", lat: 49.2810, lng: -122.7945 },
    { name: "Westwood Plateau, Coquitlam", sub: "Coquitlam · Golf & Mountain Homes", lat: 49.3010, lng: -122.7995 },
    { name: "Burke Mountain, Coquitlam", sub: "Coquitlam · New Family Homes", lat: 49.3020, lng: -122.7535 },
    { name: "Como Lake / Chineside, Coquitlam", sub: "Coquitlam · Dr. Charles Best Area", lat: 49.2620, lng: -122.8250 },
    { name: "Port Moody Centre / Suter Brook", sub: "Port Moody · SkyTrain & Inlet", lat: 49.2795, lng: -122.8390 },
    { name: "Central Port Coquitlam", sub: "Port Coquitlam · Riverside / PoCo", lat: 49.2625, lng: -122.7755 }
  ];

  // ===========================================================================
  // 2. Initialize Real Leaflet Map with Hardware-Accelerated Canvas & 60fps Zoom
  // ===========================================================================
  const DEFAULT_VIEW = { center: [49.195, -122.975], zoom: 10.9 };
  const canvasRenderer = L.canvas({ padding: 0.65 });

  const map = L.map("map", {
    center: DEFAULT_VIEW.center,
    zoom: DEFAULT_VIEW.zoom,
    minZoom: 9.8,
    maxZoom: 19,
    preferCanvas: true,
    renderer: canvasRenderer,
    zoomControl: false,
    scrollWheelZoom: false,
    zoomSnap: 0,
    zoomDelta: 0.85,
    inertia: true,
    inertiaDeceleration: 2800,
    inertiaMaxSpeed: 1800,
    zoomAnimation: true,
    fadeAnimation: true,
    markerZoomAnimation: true
  });

  const BASEMAPS = {
    googleStreets: L.tileLayer("https://mt{s}.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}", {
      subdomains: ["0", "1", "2", "3"],
      maxZoom: 20,
      keepBuffer: 4,
      updateWhenZooming: false,
      attribution: "Map data &copy; Google"
    }),
    googleHybrid: L.tileLayer("https://mt{s}.google.com/vt/lyrs=y&hl=en&x={x}&y={y}&z={z}", {
      subdomains: ["0", "1", "2", "3"],
      maxZoom: 20,
      keepBuffer: 4,
      updateWhenZooming: false,
      attribution: "Imagery &copy; Google"
    }),
    cartoLight: L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", {
      subdomains: "abcd",
      maxZoom: 20,
      keepBuffer: 4,
      updateWhenZooming: false,
      attribution: "&copy; OpenStreetMap &copy; CARTO"
    })
  };

  Object.values(BASEMAPS).forEach(l => l.setZIndex(2));
  let activeBasemap = BASEMAPS.googleStreets.addTo(map);

  // ===========================================================================
  // 2b. Native Google-Maps-Style 60fps Continuous Wheel & Trackpad Zoom
  // ===========================================================================
  let isInteracting = false;
  map.on("dragstart movestart zoomstart", () => { isInteracting = true; });
  map.on("dragend moveend zoomend", () => { isInteracting = false; });

  function attachSmoothWheelZoom(leafletMap) {
    const container = leafletMap.getContainer();
    let wheelZooming = false;
    let targetZoom = leafletMap.getZoom();
    let anchorPoint = null;
    let anchorLatLng = null;
    let rafId = null;
    let settleTimer = null;
    let lastTs = 0;

    function clampZoom(z) {
      return Math.max(leafletMap.getMinZoom(), Math.min(leafletMap.getMaxZoom(), z));
    }

    function commitWheelZoom() {
      if (!wheelZooming) return;
      clearTimeout(settleTimer);
      settleTimer = null;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      lastTs = 0;
      wheelZooming = false;
      isInteracting = false;

      const finalZoom = clampZoom(leafletMap.getZoom());
      const finalCenter = leafletMap.getCenter();
      leafletMap._move(finalCenter, finalZoom, { round: false });
      leafletMap.fire("zoom");
      leafletMap._moveEnd(true);
    }

    function checkSettle() {
      if (!wheelZooming) return;
      if (rafId) {
        settleTimer = setTimeout(checkSettle, 35);
      } else {
        commitWheelZoom();
      }
    }

    function step(ts) {
      if (!wheelZooming) { rafId = null; return; }
      const dt = Math.min(40, Math.max(4, lastTs ? (ts - lastTs) : 16.67));
      lastTs = ts;

      const curZoom = leafletMap.getZoom();
      const diff = targetZoom - curZoom;
      const alpha = 1 - Math.pow(1 - 0.30, dt / 16.67);
      const nextZoom = Math.abs(diff) < 0.0018 ? targetZoom : (curZoom + diff * alpha);

      const half = leafletMap.getSize().divideBy(2);
      const offset = anchorPoint.subtract(half);
      const nextCenter = leafletMap.unproject(
        leafletMap.project(anchorLatLng, nextZoom).subtract(offset),
        nextZoom
      );

      leafletMap._move(nextCenter, nextZoom, { pinch: true, round: false });

      if (Math.abs(targetZoom - nextZoom) >= 0.0018) {
        rafId = requestAnimationFrame(step);
      } else {
        rafId = null;
        lastTs = 0;
      }
    }

    container.addEventListener("wheel", (e) => {
      if (e.target && e.target.closest(".card, .modal-backdrop")) return;
      e.preventDefault();
      e.stopPropagation();

      let delta = e.deltaY;
      if (e.deltaMode === 1) delta *= 28;
      else if (e.deltaMode === 2) delta *= 120;
      if (delta === 0) return;

      const rawStep = e.ctrlKey
        ? Math.max(-0.35, Math.min(0.35, -delta * 0.012))
        : Math.max(-0.55, Math.min(0.55, -delta * 0.0032));

      const pt = leafletMap.mouseEventToContainerPoint(e);

      if (!wheelZooming) {
        leafletMap._stop();
        if (leafletMap._animatingZoom && leafletMap._onZoomTransitionEnd) {
          leafletMap._onZoomTransitionEnd();
        }
        wheelZooming = true;
        isInteracting = true;
        targetZoom = leafletMap.getZoom();
        anchorPoint = pt;
        anchorLatLng = leafletMap.containerPointToLatLng(pt);
        leafletMap._moveStart(true, false);
      } else if (anchorPoint.distanceTo(pt) > 3) {
        anchorPoint = pt;
        anchorLatLng = leafletMap.containerPointToLatLng(pt);
      }

      targetZoom = clampZoom(targetZoom + rawStep);
      if (!rafId) {
        lastTs = 0;
        rafId = requestAnimationFrame(step);
      }

      clearTimeout(settleTimer);
      settleTimer = setTimeout(checkSettle, 110);
    }, { passive: false });

    container.addEventListener("pointerdown", () => {
      if (wheelZooming) commitWheelZoom();
    }, { passive: true });

    return { abort: commitWheelZoom };
  }

  const smoothZoomCtrl = attachSmoothWheelZoom(map);

  // Subtle 5-district boundary outlines (Canvas-rendered)
  L.geoJSON(distGeo, {
    renderer: canvasRenderer,
    interactive: false,
    style: (feat) => {
      const info = DISTRICT_INFO[feat.properties.district];
      return {
        color: info ? info.color : "#334155",
        weight: 2.2,
        dashArray: "6 5",
        fillOpacity: 0,
        opacity: 0.58
      };
    }
  }).addTo(map);

  // ===========================================================================
  // 3. App State (with optional ?district=SD39 deep link support)
  // ===========================================================================
  const urlParams = new URLSearchParams(window.location.search);
  const initDistParam = (urlParams.get("district") || "").toUpperCase();
  const initialDistrict = DISTRICT_INFO[initDistParam] ? initDistParam : "all";

  const state = {
    level: "secondary",       // 'secondary' | 'middle' | 'elementary'
    metricMode: "bc",         // 'bc' (BC Ministry Official) | 'fraser' (Fraser Institute)
    district: initialDistrict,// 'all' | 'SD39' | 'SD41' | 'SD43' | 'SD38' | 'SD36'
    filters: new Set(),       // 'top' | 'apib' | 'fi' | 'mandarin'
    opacity: 0.30,
    showPins: true,
    pinMode: false,
    selectedId: null,
    hoveredId: null,
    compareIds: [],
    sidebarOpen: window.innerWidth > 900
  };

  let catchmentLayer = null;
  let markersLayer = L.layerGroup().addTo(map);
  let lookupPinMarker = null;
  const featureLayersById = new Map();
  const markerById = new Map();
  let lastMarkerTierKey = "";

  // ===========================================================================
  // 4. Helpers (Dual Ratings, Real BC Sparkline, Subject Bars, Geometry)
  // ===========================================================================
  function getFraserColor(score) {
    if (score == null) return "#64748b";
    if (score >= 7.0) return "#10b981";
    if (score >= 6.0) return "#2563eb";
    return "#f59e0b";
  }

  function getBcColor(pct) {
    if (pct == null) return "#64748b";
    if (pct >= 80) return "#10b981";
    if (pct >= 60) return "#2563eb";
    return "#f59e0b";
  }

  function getActiveMetric(s) {
    if (state.metricMode === "bc") {
      const pct = s.bc?.bcPct ?? null;
      return {
        val: pct,
        text: pct != null ? String(pct) : null,
        unit: "百分位",
        color: getBcColor(pct),
        tag: s.bc ? `BC ${s.bc.year}` : "暂缺"
      };
    }
    return {
      val: s.score,
      text: s.score != null ? s.score.toFixed(1) : null,
      unit: "/ 10",
      color: getFraserColor(s.score),
      tag: s.scoreYear || "Fraser"
    };
  }

  function buildRealSparkline(values, years, color) {
    if (!values || values.length < 2) return "";
    const w = 112, h = 34, pad = 5;
    const min = Math.max(0, Math.min(...values) - 8);
    const max = Math.min(100, Math.max(...values) + 8);
    const pts = values.map((v, i) => [
      pad + (i / (values.length - 1)) * (w - pad * 2),
      h - pad - ((v - min) / (max - min || 1)) * (h - pad * 2)
    ]);
    const path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    const dots = pts.map(p => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.5" fill="${color}"/>`).join("");
    const yrRange = years && years.length >= 2 ? `${years[0]} → ${years[years.length - 1]}` : "";
    return `<div style="text-align:right;flex-shrink:0;">
      <div style="font-size:10.5px;color:var(--text-muted);margin-bottom:2px;">真实走势 ${yrRange}</div>
      <svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible"><path d="${path}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>${dots}</svg>
    </div>`;
  }

  function renderBcSubjectBars(bc) {
    if (!bc || !bc.details) return "";
    const labels = bc.type === "grad"
      ? [
          ["num10", "Numeracy 10 (10年级数学省考)"],
          ["lit10", "Literacy 10 (10年级英文读写)"],
          ["lit12", "Literacy 12 (12年级英文读写)"]
        ]
      : [
          ["g4_lit", "Grade 4 Literacy (4年级英文读写)"],
          ["g4_num", "Grade 4 Numeracy (4年级数学)"],
          ["g7_lit", "Grade 7 Literacy (7年级英文读写)"],
          ["g7_num", "Grade 7 Numeracy (7年级数学)"]
        ];
    const rows = labels
      .filter(([k]) => bc.details[k])
      .map(([k, title]) => {
        const d = bc.details[k];
        const col = getBcColor(d.pct);
        const diff = d.mean - d.provMean;
        const diffStr = diff >= 0 ? `+${diff.toFixed(1)}` : diff.toFixed(1);
        return `<div class="bc-bar-row">
          <div class="bc-bar-head">
            <span class="bc-bar-name">${title}</span>
            <span class="bc-bar-val"><strong style="color:${col}">P${d.pct}</strong> · ${d.mean} (省均 ${d.provMean}, ${diffStr})</span>
          </div>
          <div class="bc-bar-track"><div class="bc-bar-fill" style="width:${d.pct}%;background:${col};"></div></div>
        </div>`;
      }).join("");
    return rows ? `<div class="bc-bars">${rows}</div>` : "";
  }

  function hexToRgba(hex, alpha) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }

  function pointInRing(lng, lat, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0], yi = ring[i][1];
      const xj = ring[j][0], yj = ring[j][1];
      const intersect = ((yi > lat) !== (yj > lat)) && (lng < (xj - xi) * (lat - yi) / (yj - yi) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function pointInGeometry(lng, lat, geom) {
    if (!geom) return false;
    if (geom.type === "Polygon") {
      if (!pointInRing(lng, lat, geom.coordinates[0])) return false;
      for (let i = 1; i < geom.coordinates.length; i++) {
        if (pointInRing(lng, lat, geom.coordinates[i])) return false;
      }
      return true;
    }
    if (geom.type === "MultiPolygon") {
      return geom.coordinates.some(poly => {
        if (!pointInRing(lng, lat, poly[0])) return false;
        for (let i = 1; i < poly.length; i++) {
          if (pointInRing(lng, lat, poly[i])) return false;
        }
        return true;
      });
    }
    return false;
  }

  function findDistrictAtPoint(lat, lng) {
    for (const feat of (distGeo.features || [])) {
      if (pointInGeometry(lng, lat, feat.geometry)) {
        return feat.properties.district;
      }
    }
    return null;
  }

  function findSchoolAtPoint(lat, lng, level, hintSd) {
    const order = hintSd ? [hintSd, ...ALL_DISTRICTS.filter(d => d !== hintSd)] : ALL_DISTRICTS;
    for (const sd of order) {
      const feats = geoCache[level].get(sd) || [];
      for (const feat of feats) {
        if (pointInGeometry(lng, lat, feat.geometry)) {
          return byId[feat.properties.id] || null;
        }
      }
    }
    return null;
  }

  function haversineKm(lat1, lng1, lat2, lng2) {
    const R = 6371;
    const dLat = (lat2 - lat1) * Math.PI / 180;
    const dLng = (lng2 - lng1) * Math.PI / 180;
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) * Math.sin(dLng / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function matchesFilters(s) {
    if (s.level !== state.level) return false;
    if (state.district !== "all" && s.district !== state.district) return false;
    if (state.filters.has("top")) {
      if (state.metricMode === "bc") {
        if (!(s.bc && s.bc.bcPct >= 80)) return false;
      } else {
        if (!(s.score != null && s.score >= 7.0)) return false;
      }
    }
    if (state.filters.has("apib") && !s.hasAPIB) return false;
    if (state.filters.has("fi") && !s.hasFI) return false;
    if (state.filters.has("mandarin") && !s.hasMandarin) return false;
    return true;
  }

  function updateLevelBadges() {
    const pool = state.district === "all" ? schools : schools.filter(s => s.district === state.district);
    document.getElementById("cntSec").textContent = pool.filter(s => s.level === "secondary").length;
    document.getElementById("cntMid").textContent = pool.filter(s => s.level === "middle").length;
    document.getElementById("cntElem").textContent = pool.filter(s => s.level === "elementary").length;
  }

  // ===========================================================================
  // 5. Map Layers Renderer (Catchment Polygons + Custom Rating Pins)
  // ===========================================================================
  function getPolygonStyle(s) {
    const matched = matchesFilters(s);
    const isSelected = state.selectedId === s.id;
    const isHovered = state.hoveredId === s.id;
    const isCompared = state.compareIds.includes(s.id);

    if (!matched && !isSelected) {
      return {
        color: s.color || "#64748b",
        weight: 0.7,
        opacity: 0.22,
        fillColor: s.color || "#64748b",
        fillOpacity: 0.03,
        dashArray: "3 4"
      };
    }

    const baseFill = state.opacity;
    return {
      color: isSelected ? "#0f172a" : (s.color || "#2563eb"),
      weight: isSelected ? 3.2 : (isHovered ? 2.5 : (isCompared ? 2.2 : 1.3)),
      opacity: isSelected ? 0.95 : (isHovered ? 0.9 : 0.72),
      fillColor: s.color || "#2563eb",
      fillOpacity: isSelected ? Math.min(baseFill + 0.18, 0.65) : (isHovered ? Math.min(baseFill + 0.12, 0.58) : baseFill),
      dashArray: null
    };
  }

  function refreshStyles() {
    featureLayersById.forEach((layer, id) => {
      const s = byId[id];
      if (s) layer.setStyle(getPolygonStyle(s));
    });
  }

  function getMarkerTier(z) {
    const isAllElem = state.level === "elementary" && state.district === "all";
    const compactElem = state.level === "elementary" && z < (isAllElem ? 13.6 : 13.0);
    const showNameLabels =
      (state.level === "secondary" && z >= (state.district === "all" ? 11.4 : 10.8)) ||
      (state.level === "middle" && z >= 12.1) ||
      (state.level === "elementary" && z >= 13.4);
    const fullNames = z >= 13.3;
    return {
      compactElem,
      showNameLabels,
      fullNames,
      key: `${state.metricMode}|${state.level}|${state.district}|${compactElem ? 1 : 0}|${showNameLabels ? 1 : 0}|${fullNames ? 1 : 0}`
    };
  }

  function renderMarkers(force = true) {
    const z = map.getZoom();
    const tier = getMarkerTier(z);
    if (!force && tier.key === lastMarkerTierKey) return;
    lastMarkerTierKey = tier.key;

    markersLayer.clearLayers();
    markerById.clear();
    if (!state.showPins) return;

    const { compactElem, showNameLabels, fullNames } = tier;

    function shortPinName(name) {
      if (fullNames) return name;
      return name
        .replace(/^(École|Ecole)\s+/i, "")
        .replace(/\s+(Community\s+)?(Secondary|Middle\s+School|Middle|Elementary|Community\s+School)$/i, "");
    }

    schools.forEach(s => {
      if (s.level !== state.level) return;
      if (!matchesFilters(s) && state.selectedId !== s.id) return;

      const isSelected = state.selectedId === s.id;
      const m = getActiveMetric(s);
      const bg = isSelected ? "#0f172a" : m.color;
      const scoreText = m.text != null ? m.text : (s.hasFI ? "FI" : "•");
      const pinName = isSelected ? s.name : shortPinName(s.name);

      const html = compactElem && !isSelected
        ? `<div class="school-pin">
             <div class="pin-pill compact" style="background:${bg}">${scoreText}</div>
           </div>`
        : `<div class="school-pin ${isSelected ? "selected" : ""}">
             <div class="pin-pill" style="background:${bg}">
               <span>${scoreText}</span>
             </div>
             <div class="pin-tip"></div>
             ${showNameLabels || isSelected ? `<div class="pin-label">${pinName}</div>` : ""}
           </div>`;

      const icon = L.divIcon({
        className: "school-pin-wrapper",
        html,
        iconSize: [0, 0],
        iconAnchor: [0, 0]
      });

      const zBoost = isSelected ? 800 : (m.val != null ? Math.round(state.metricMode === "bc" ? m.val : m.val * 10) : 10);
      const marker = L.marker([s.lat, s.lng], { icon, zIndexOffset: zBoost });

      marker.on("mouseover", () => {
        if (isInteracting) return;
        state.hoveredId = s.id;
        refreshStyles();
      });
      marker.on("mouseout", () => {
        if (isInteracting) return;
        if (state.hoveredId === s.id) state.hoveredId = null;
        refreshStyles();
      });
      marker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        if (state.pinMode) {
          lookupAddressAt(e.latlng.lat, e.latlng.lng, s.name);
        } else {
          selectSchool(s.id, true);
        }
      });

      marker.addTo(markersLayer);
      markerById.set(s.id, marker);
    });
  }

  function renderCatchments() {
    if (catchmentLayer) {
      map.removeLayer(catchmentLayer);
      catchmentLayer = null;
    }
    featureLayersById.clear();

    const feats = getActiveFeatures(state.level, state.district);
    const fc = { type: "FeatureCollection", features: feats };

    catchmentLayer = L.geoJSON(fc, {
      renderer: canvasRenderer,
      style: (feat) => {
        const s = byId[feat.properties.id];
        return s ? getPolygonStyle(s) : {};
      },
      onEachFeature: (feat, layer) => {
        const s = byId[feat.properties.id];
        if (!s) return;
        featureLayersById.set(s.id, layer);

        const m = getActiveMetric(s);
        const badgeLabel = m.text != null
          ? (state.metricMode === "bc" ? `BC P${m.text}` : m.text)
          : "Public";
        const scoreBadge = `<span style="background:${m.text != null ? m.color : "#e2e8f0"};color:${m.text != null ? "#fff" : "#475569"};padding:1px 6px;border-radius:6px;font-weight:700;font-family:monospace;font-size:11px;">${badgeLabel}</span>`;

        layer.bindTooltip(
          `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
             <strong style="font-size:12.5px;">${s.name}</strong>
             ${scoreBadge}
           </div>
           <div style="font-size:11px;color:#64748b;margin-top:2px;">${s.districtLabel} · Grades ${s.gradeSpan} · ${m.tag}</div>
           <div style="font-size:11px;color:#1a73e8;margin-top:3px;">点击查看 BC 教育部 &amp; Fraser 双口径详情</div>`,
          { sticky: true, direction: "top", offset: [0, -10], className: "zone-tooltip" }
        );

        layer.on("mouseover", () => {
          if (isInteracting) return;
          state.hoveredId = s.id;
          layer.setStyle(getPolygonStyle(s));
        });

        layer.on("mouseout", () => {
          if (isInteracting) return;
          if (state.hoveredId === s.id) state.hoveredId = null;
          layer.setStyle(getPolygonStyle(s));
        });

        layer.on("click", (e) => {
          L.DomEvent.stopPropagation(e);
          if (state.pinMode) {
            lookupAddressAt(e.latlng.lat, e.latlng.lng, "Selected Map Location");
          } else {
            selectSchool(s.id, true);
          }
        });
      }
    }).addTo(map);

    updateLevelBadges();
    renderMarkers(true);
    updateContextBanner();
    renderSchoolList();
  }

  map.on("zoomend", () => {
    renderMarkers(false);
  });

  map.on("click", (e) => {
    if (state.pinMode) {
      lookupAddressAt(e.latlng.lat, e.latlng.lng, "Selected Map Location");
    }
  });

  map.on("contextmenu", (e) => {
    lookupAddressAt(e.latlng.lat, e.latlng.lng, "Right-Clicked Map Location");
  });

  // ===========================================================================
  // 6. Sliding Detail Drawer (School Chinese Profile + 3-Tier Pin Lookup)
  // ===========================================================================
  const drawerEl = document.getElementById("detailDrawer");
  const drawerHeader = document.getElementById("drawerHeader");
  const drawerBody = document.getElementById("drawerBody");

  function openDrawer() {
    drawerEl.classList.remove("closed");
  }

  function closeDrawer() {
    drawerEl.classList.add("closed");
    state.selectedId = null;
    refreshStyles();
    renderMarkers(true);
    renderSchoolList();
  }

  async function selectSchool(id, shouldFocus = true) {
    const s = byId[id];
    if (!s) return;

    // Ensure the target school's district GeoJSON is loaded
    await ensureDistrictLoaded(s.district);

    // If user is currently scoped to a different district, switch to target district (or keep 'all')
    let needsRerender = false;
    if (state.district !== "all" && state.district !== s.district) {
      state.district = s.district;
      document.querySelectorAll(".pill").forEach(p => p.classList.toggle("active", p.dataset.district === s.district));
      needsRerender = true;
    }

    if (s.level !== state.level) {
      state.level = s.level;
      document.querySelectorAll(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.level === s.level));
      needsRerender = true;
    }

    state.selectedId = id;
    if (needsRerender || !featureLayersById.has(id)) {
      renderCatchments();
    } else {
      refreshStyles();
      renderMarkers(true);
      renderSchoolList();
    }

    if (shouldFocus) {
      const layer = featureLayersById.get(id);
      if (layer && layer.getBounds) {
        map.flyToBounds(layer.getBounds(), {
          paddingTopLeft: [window.innerWidth > 900 ? 390 : 30, 70],
          paddingBottomRight: [window.innerWidth > 900 ? 420 : 30, 70],
          maxZoom: s.level === "elementary" ? 14.5 : 13.5,
          duration: 0.65
        });
      } else {
        map.flyTo([s.lat, s.lng], 14, { duration: 0.65 });
      }
    }

    const bcColor = getBcColor(s.bc?.bcPct);
    const fraserColor = getFraserColor(s.score);
    const isCompared = state.compareIds.includes(s.id);
    const levelCn = s.level === "secondary" ? "Secondary 高中" : (s.level === "middle" ? "Middle 初中" : "Elementary 小学");
    const distInfo = DISTRICT_INFO[s.district] || {};

    drawerHeader.innerHTML = `
      <div class="drawer-kicker">
        <span class="district-pill" style="background:${hexToRgba(s.color || "#2563eb", 0.14)};color:${s.color || "#2563eb"}">${s.districtLabel}</span>
        <span class="level-pill">${levelCn} · Gr ${s.gradeSpan}</span>
      </div>
      <h2 class="drawer-title">${s.name}</h2>
      <div class="drawer-subtitle">${(s.areas || []).join(" · ")}</div>
    `;

    // Feeder pathway HTML
    let pathwayHtml = "";
    const isTwoTier = s.district !== "SD43";
    if (s.level === "secondary") {
      const mids = (s.feederMiddleIds || []).map(x => byId[x]).filter(Boolean);
      const elems = (s.feederElementaryIds || []).map(x => byId[x]).filter(Boolean);
      pathwayHtml = `
        <div>
          <h3 class="section-heading">
            <span>升学衔接 · Feeder Schools</span>
            <span style="font-size:11px;font-weight:500;color:var(--text-muted)">点击切换至对应学区</span>
          </h3>
          ${mids.length ? `
            <div style="font-size:11.5px;font-weight:600;color:var(--text-muted);margin-bottom:6px;">Middle Schools (Gr 6–8 · ${mids.length}所)</div>
            <div class="feeder-stack" style="margin-bottom:10px;">
              ${mids.map(m => renderFeederButton(m)).join("")}
            </div>
          ` : ""}
          ${elems.length ? `
            <div style="font-size:11.5px;font-weight:600;color:var(--text-muted);margin-bottom:6px;">Elementary Schools (${isTwoTier ? "K–7" : "K–5"} · ${elems.length}所)</div>
            <div class="feeder-stack">
              ${elems.slice(0, 10).map(e => renderFeederButton(e)).join("")}
            </div>
          ` : `<p class="muted-prose">点击上方切换 Elementary / Middle 图层查看细化划片。</p>`}
        </div>
      `;
    } else if (s.level === "middle") {
      const sec = s.feedsSecondaryId ? byId[s.feedsSecondaryId] : null;
      const elems = (s.feederElementaryIds || []).map(x => byId[x]).filter(Boolean);
      pathwayHtml = `
        <div>
          <h3 class="section-heading"><span>升学路径 · Feeder Pathway</span></h3>
          ${sec ? `
            <div style="font-size:11.5px;font-weight:600;color:var(--text-muted);margin-bottom:6px;">对口升入高中 (Secondary · Gr 9–12)</div>
            <div class="feeder-stack" style="margin-bottom:10px;">${renderFeederButton(sec)}</div>
          ` : ""}
          ${elems.length ? `
            <div style="font-size:11.5px;font-weight:600;color:var(--text-muted);margin-bottom:6px;">主要生源小学 (Elementary · K–5)</div>
            <div class="feeder-stack">${elems.slice(0, 6).map(e => renderFeederButton(e)).join("")}</div>
          ` : ""}
        </div>
      `;
    } else {
      const mid = s.feedsMiddleId ? byId[s.feedsMiddleId] : null;
      const sec = s.feedsSecondaryId ? byId[s.feedsSecondaryId] : null;
      pathwayHtml = `
        <div>
          <h3 class="section-heading"><span>升学路径 · Feeds Into</span></h3>
          <div class="feeder-stack">
            ${mid ? renderFeederButton(mid, "对口初中 · Middle") : ""}
            ${sec ? renderFeederButton(sec, "对口高中 · Secondary") : ""}
          </div>
          ${isTwoTier ? `<div class="muted-prose" style="margin-top:6px;">* ${s.districtLabel} 为两级制，小学 K–7 毕业后直接升入 Gr 8–12 高中。</div>` : ""}
        </div>
      `;
    }

    const bcCardHtml = s.bc ? `
      <div class="section-box" style="padding:12px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
          <div style="display:flex;align-items:center;gap:11px;min-width:0;">
            <div class="score-box" style="background:${bcColor}">
              <span class="num">${s.bc.bcPct}</span>
              <span class="den">百分位</span>
            </div>
            <div style="min-width:0;">
              <div style="font-weight:700;font-size:13px;">BC 教育部 ${s.bc.year} 官方统考</div>
              <div style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">
                超越全省 <strong>${s.bc.bcPct}%</strong> 公校${s.bc.districtGradRate ? ` · 学区毕业率 ${s.bc.districtGradRate}%` : ""}
              </div>
              ${s.enrollment || s.calendar ? `<div style="font-size:11px;color:var(--text-muted);margin-top:2px;">${s.enrollment ? `在校约 ${s.enrollment} · ` : ""}${s.calendar || `Grades ${s.gradeSpan}`}</div>` : ""}
            </div>
          </div>
          ${buildRealSparkline(s.bc.trend, s.bc.trendYears, bcColor)}
        </div>
        ${renderBcSubjectBars(s.bc)}
      </div>
    ` : `
      <div class="stat-card">
        <div style="display:flex;align-items:center;gap:12px;">
          <div class="score-box" style="background:#64748b"><span class="num">N/A</span><span class="den">BC</span></div>
          <div>
            <div style="font-weight:700;font-size:13px;">BC 教育部官方统考暂缺</div>
            <div style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">可能因当年参考人数 &lt;10 人按隐私规定屏蔽，或为新开/重建校</div>
          </div>
        </div>
      </div>
    `;

    const fraserLabel = s.score != null
      ? (s.level === "secondary"
          ? `Fraser 2019 末次官方分 (已停更 · ${s.scoreRank || ""})`
          : `Fraser ${s.scoreYear || "2026"} 官方分${s.scoreRank ? ` · 全省 ${s.scoreRank}` : ""}`)
      : (s.level === "middle"
          ? "Fraser 不对 BC 初中 (Gr 6–8) 单独排名"
          : (s.level === "secondary" ? "建校晚于 2019 年，无历史 Fraser 高中分" : "暂未收录 Fraser 评分（新校或参考人数不足）"));

    const fraserStripHtml = `
      <div class="fraser-ref-strip">
        <div>
          <div style="font-weight:700;color:var(--text-primary);">Fraser Institute 榜单参考</div>
          <div style="font-size:11px;color:var(--text-muted);margin-top:1px;">${fraserLabel}</div>
        </div>
        <span class="score-badge" style="background:${fraserColor};font-size:13px;padding:3px 9px;">
          ${s.score != null ? s.score.toFixed(1) + " / 10" : "N/A"}
        </span>
      </div>
    `;

    drawerBody.innerHTML = `
      ${state.metricMode === "bc" ? (bcCardHtml + fraserStripHtml) : (fraserStripHtml + bcCardHtml)}

      <div class="action-row">
        <button id="drawerCompareBtn" class="${isCompared ? "btn-primary" : "btn-outline"}" style="flex:1;">
          ${isCompared ? "✓ 已加入跨区对比" : "+ 加入跨区对比"}
        </button>
        <button id="drawerZoomBtn" class="btn-outline">🎯 放大定位</button>
      </div>

      <div>
        <h3 class="section-heading"><span>特色项目 · Official Programs</span></h3>
        <div class="tag-cloud">
          ${(s.tags || []).map(t => `<span class="program-tag">${t}</span>`).join("")}
        </div>
      </div>

      <div class="section-box">
        <h3 class="section-heading"><span>中文简介（已核对官网）</span></h3>
        <p class="prose">${s.introCn}</p>
      </div>

      ${pathwayHtml}

      <div class="section-box">
        <h3 class="section-heading"><span>官方核验入口与学校信息</span></h3>
        <p class="muted-prose">${s.housing}</p>
        ${s.crowding ? `<div class="info-kv"><span class="k">学校定位 / 状态</span><span class="v">${s.crowding}</span></div>` : ""}
        <div class="info-kv"><span class="k">Address</span><span class="v">${s.address || s.locality}</span></div>
        ${s.phone ? `<div class="info-kv"><span class="k">Phone</span><span class="v">${s.phone}</span></div>` : ""}
        <div class="info-kv"><span class="k">精确门牌查学区</span><span class="v"><a href="${s.locatorUrl}" target="_blank" rel="noopener">官网 School Locator (${s.district}) ↗</a></span></div>
        <div class="info-kv"><span class="k">特色项目政策</span><span class="v"><a href="${s.districtProgramsUrl}" target="_blank" rel="noopener">学区官网 Programs of Choice ↗</a></span></div>
        ${s.website ? `<div class="info-kv"><span class="k">School Website</span><span class="v"><a href="${s.website.startsWith("http") ? s.website : "https://" + s.website}" target="_blank" rel="noopener">访问学校官网 ↗</a></span></div>` : ""}
      </div>

      <div class="lookup-note">
        ℹ️ <strong>数据与边界说明</strong>：BC 教育部数据来自省府开放库（<code>catalogue.data.gov.bc.ca</code>，2024/25 高中省统考 &amp; 2025/26 FSA），Fraser 小学采用 2026 官方报告、高中为 2019 末次报告；当前区域边界来源：${distInfo.geoNote || s.districtLabel}。下 Offer 或报名前请务必使用上方 <strong>官网 School Locator</strong> 核验精确门牌。
      </div>
    `;

    document.getElementById("drawerCompareBtn").addEventListener("click", () => {
      toggleCompare(s.id);
      selectSchool(s.id, false);
    });
    document.getElementById("drawerZoomBtn").addEventListener("click", () => {
      map.flyTo([s.lat, s.lng], 15.2, { duration: 0.65 });
    });
    drawerBody.querySelectorAll(".feeder-btn").forEach(btn => {
      btn.addEventListener("click", () => selectSchool(btn.dataset.schoolId, true));
    });

    openDrawer();
  }

  function renderFeederButton(school, prefixLabel) {
    const m = getActiveMetric(school);
    const scorePill = m.text != null
      ? `<span class="score-badge" style="background:${m.color}">${state.metricMode === "bc" ? "P" + m.text : m.text}</span>`
      : `<span class="score-badge" style="background:#64748b">${school.hasFI ? "FI" : "Gr " + school.gradeSpan}</span>`;
    return `
      <button class="feeder-btn" data-school-id="${school.id}">
        <div style="min-width:0;">
          ${prefixLabel ? `<div style="font-size:10.5px;color:var(--text-muted);font-weight:700;margin-bottom:1px;">${prefixLabel}</div>` : ""}
          <div style="font-size:12.5px;font-weight:600;color:var(--text-primary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${school.name}</div>
          <div style="font-size:11px;color:var(--text-muted);margin-top:1px;">${school.hasFI ? "French Immersion · " : ""}Grades ${school.gradeSpan}</div>
        </div>
        ${scorePill}
      </button>
    `;
  }

  async function lookupAddressAt(lat, lng, label) {
    if (lookupPinMarker) {
      map.removeLayer(lookupPinMarker);
    }

    const redIcon = L.divIcon({
      className: "school-pin-wrapper",
      html: `<div style="transform:translate(-50%,-100%);display:flex;flex-direction:column;align-items:center;">
        <svg width="32" height="38" viewBox="0 0 32 38" style="filter:drop-shadow(0 3px 6px rgba(0,0,0,0.35));">
          <path d="M16 0C7.16 0 0 7.16 0 16c0 11.2 16 22 16 22s16-10.8 16-22C32 7.16 24.84 0 16 0z" fill="#ea4335"/>
          <circle cx="16" cy="15" r="5.5" fill="#ffffff"/>
        </svg>
      </div>`,
      iconSize: [0, 0],
      iconAnchor: [0, 0]
    });

    lookupPinMarker = L.marker([lat, lng], { icon: redIcon, zIndexOffset: 1000 }).addTo(map);
    map.flyTo([lat, lng], Math.max(map.getZoom(), 13.8), { duration: 0.6 });

    const hintSd = findDistrictAtPoint(lat, lng);
    if (hintSd) {
      await ensureDistrictLoaded(hintSd);
    } else {
      await ensureAllDistrictsLoaded();
    }

    const elem = findSchoolAtPoint(lat, lng, "elementary", hintSd);
    const mid = findSchoolAtPoint(lat, lng, "middle", hintSd);
    const sec = findSchoolAtPoint(lat, lng, "secondary", hintSd);
    const anySchool = sec || elem || mid;

    drawerHeader.innerHTML = `
      <div class="drawer-kicker">
        <span class="district-pill" style="background:#fee2e2;color:#b91c1c;">📍 Address Catchment Lookup</span>
        ${anySchool ? `<span class="level-pill">${anySchool.districtLabel}</span>` : ""}
      </div>
      <h2 class="drawer-title">${label}</h2>
      <div class="drawer-subtitle">${lat.toFixed(5)}°N, ${Math.abs(lng).toFixed(5)}°W</div>
    `;

    if (!anySchool) {
      drawerBody.innerHTML = `
        <div class="section-box">
          <p class="prose">该坐标不在当前已收录的大温五区（Vancouver SD39 / Burnaby SD41 / Coquitlam SD43 / Richmond SD38 / Surrey SD36）陆地划片范围内（可能位于北温、西温、新西敏、三角洲、兰里或水域）。请在这五个学区范围内点击查询。</p>
        </div>
      `;
      openDrawer();
      return;
    }

    const renderTier = (title, school, emptyNote) => {
      if (!school) {
        return `<div class="lookup-tier"><span class="lookup-tier-label">${title}</span><div class="muted-prose">${emptyNote}</div></div>`;
      }
      const dist = haversineKm(lat, lng, school.lat, school.lng).toFixed(2);
      const m = getActiveMetric(school);
      const badgeHtml = m.text != null
        ? `<span class="score-badge" style="background:${m.color}">${state.metricMode === "bc" ? "P" + m.text : m.text}</span>`
        : "";
      return `
        <div class="lookup-tier">
          <div class="lookup-tier-head">
            <span class="lookup-tier-label">${title} · Grades ${school.gradeSpan}</span>
            ${badgeHtml}
          </div>
          <div style="font-size:14px;font-weight:700;color:var(--text-primary);">${school.name}</div>
          <div style="font-size:11.5px;color:var(--text-muted);">直线约 ${dist} km · ${(school.tags || []).slice(0, 2).join(" / ")}</div>
          <div style="margin-top:4px;">
            <button class="btn-outline lookup-jump" data-school-id="${school.id}" style="width:100%;padding:6px 10px;font-size:12px;">
              切换图层并查看 ${school.name} 中文简介 →
            </button>
          </div>
        </div>
      `;
    };

    const isTwoTier = anySchool.district !== "SD43";
    const locatorHref = (DISTRICT_INFO[anySchool.district] && DISTRICT_INFO[anySchool.district].locatorUrl) || anySchool.locatorUrl;

    drawerBody.innerHTML = `
      ${renderTier("Elementary 小学", elem, "未匹配到小学划片")}
      ${renderTier("Middle 初中", mid, isTwoTier ? `${anySchool.districtLabel} 为两级制（K–7 小学 + Gr 8–12 高中），无独立初中。` : "未匹配到初中划片")}
      ${renderTier("Secondary 高中", sec, "未匹配到高中划片")}
      <div class="lookup-note">
        ⚠️ <strong>边界核验提醒</strong>：部分街道存在“马路对面跨学区”或当年微调，下 Offer 或报名前请点击核对精确门牌：
        <div style="margin-top:6px;">
          <a href="${locatorHref}" target="_blank" rel="noopener" style="font-weight:700;color:#1a73e8;text-decoration:none;">
            打开 ${anySchool.district} 官网精确门牌查询 (Official School Locator) ↗
          </a>
        </div>
      </div>
    `;

    drawerBody.querySelectorAll(".lookup-jump").forEach(btn => {
      btn.addEventListener("click", () => selectSchool(btn.dataset.schoolId, true));
    });
    openDrawer();
  }

  // ===========================================================================
  // 7. Left Directory List & Cross-District Comparison Matrix
  // ===========================================================================
  function renderSchoolList() {
    const listEl = document.getElementById("schoolList");
    const sortVal = document.getElementById("sortSelect").value;
    const titleMap = {
      secondary: "Secondary Schools (高中)",
      middle: "Middle Schools (初中)",
      elementary: "Elementary Schools (小学)"
    };
    document.getElementById("sidebarLevelTitle").textContent = titleMap[state.level];

    let items = schools.filter(matchesFilters);
    const valOf = (s) => getActiveMetric(s).val ?? -1;
    if (sortVal === "score") {
      items.sort((a, b) => (valOf(b) - valOf(a)) || a.name.localeCompare(b.name));
    } else if (sortVal === "name") {
      items.sort((a, b) => a.name.localeCompare(b.name));
    } else {
      items.sort((a, b) => a.district.localeCompare(b.district) || (valOf(b) - valOf(a)) || a.name.localeCompare(b.name));
    }

    document.getElementById("listCount").textContent = `(${items.length})`;

    if (items.length === 0) {
      listEl.innerHTML = `<div style="padding:20px 12px;text-align:center;font-size:12px;color:var(--text-muted);">当前筛选条件下没有匹配的学校，可以尝试取消部分标签或切换学区。</div>`;
      return;
    }

    listEl.innerHTML = items.map(s => {
      const active = state.selectedId === s.id;
      const m = getActiveMetric(s);
      const badge = m.text != null
        ? `<span class="score-badge" style="background:${m.color}">${state.metricMode === "bc" ? "P" + m.text : m.text}</span>`
        : `<span class="score-badge" style="background:#94a3b8">${s.hasFI ? "FI" : "Gr " + s.gradeSpan}</span>`;
      const subLine = state.metricMode === "bc" && s.bc
        ? `${s.districtLabel} · 读写 P${s.bc.litPct ?? "—"} / 数学 P${s.bc.numPct ?? "—"}`
        : `${s.districtLabel} · ${(s.areas || []).slice(0, 2).join(", ")}`;
      return `
        <div class="school-row ${active ? "active" : ""}" data-id="${s.id}">
          <div class="row-top">
            <div class="row-name-wrap">
              <span class="color-swatch" style="background:${s.color || "#2563eb"}"></span>
              <span class="row-name">${s.name}</span>
            </div>
            ${badge}
          </div>
          <div class="row-meta">${subLine}</div>
          <div class="row-tags">
            ${(s.tags || []).slice(0, 2).map(t => `<span class="tag-pill">${t}</span>`).join("")}
          </div>
        </div>
      `;
    }).join("");

    listEl.querySelectorAll(".school-row").forEach(row => {
      row.addEventListener("mouseenter", () => {
        state.hoveredId = row.dataset.id;
        refreshStyles();
      });
      row.addEventListener("mouseleave", () => {
        if (state.hoveredId === row.dataset.id) state.hoveredId = null;
        refreshStyles();
      });
      row.addEventListener("click", () => selectSchool(row.dataset.id, true));
    });
  }

  function toggleCompare(id) {
    const idx = state.compareIds.indexOf(id);
    if (idx >= 0) state.compareIds.splice(idx, 1);
    else {
      if (state.compareIds.length >= 3) state.compareIds.shift();
      state.compareIds.push(id);
    }
    renderCompareBar();
    refreshStyles();
  }

  function renderCompareBar() {
    const bar = document.getElementById("compareBar");
    const chips = document.getElementById("compareChips");
    document.getElementById("compareCount").textContent = state.compareIds.length;
    if (state.compareIds.length === 0) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    chips.innerHTML = state.compareIds.map(id => {
      const s = byId[id];
      return `<span class="cmp-chip">${s.name} (${s.district})<button data-rm="${id}" aria-label="Remove">×</button></span>`;
    }).join("");
    chips.querySelectorAll("button").forEach(b => {
      b.addEventListener("click", () => toggleCompare(b.dataset.rm));
    });
  }

  function openCompareModal() {
    const items = state.compareIds.map(id => byId[id]).filter(Boolean);
    if (!items.length) return;

    const rows = [
      { label: "District & Level", fn: s => `<strong>${s.districtLabel}</strong><div style="color:var(--text-muted);margin-top:2px;">${s.level.toUpperCase()} · Grades ${s.gradeSpan}${s.calendar ? ` · ${s.calendar}` : ""}</div>` },
      { label: "BC 教育部最新", fn: s => s.bc ? `<span class="score-badge" style="background:${getBcColor(s.bc.bcPct)}">全省 P${s.bc.bcPct}</span><div style="font-size:11px;color:var(--text-muted);margin-top:3px;">${s.bc.year} · 读写 P${s.bc.litPct ?? "—"} / 数学 P${s.bc.numPct ?? "—"}${s.bc.districtGradRate ? ` · 学区毕业率 ${s.bc.districtGradRate}%` : ""}</div>` : "官方统考暂缺" },
      { label: "Fraser 参考分", fn: s => s.score != null ? `<span class="score-badge" style="background:${getFraserColor(s.score)}">${s.score.toFixed(1)} / 10</span><div style="font-size:11px;color:var(--text-muted);margin-top:3px;">${s.scoreYear || "2026"}${s.scoreRank ? ` · ${s.scoreRank}` : ""}</div>` : (s.level === "middle" ? "Fraser 不排 BC 初中" : "暂未收录 Fraser 评分") },
      { label: "Official Programs", fn: s => `<div class="tag-cloud">${(s.tags || []).map(t => `<span class="program-tag">${t}</span>`).join("")}</div>` },
      { label: "Neighbourhoods", fn: s => (s.areas || []).join(", ") },
      { label: "Capacity / Notes", fn: s => s.crowding || "请以学区官网当学年公告为准" },
      { label: "Address", fn: s => s.address || s.locality },
      { label: "中文简介", fn: s => `<p class="prose">${s.introCn}</p>` }
    ];

    document.getElementById("compareTableWrap").innerHTML = `
      <table class="compare-table">
        <thead>
          <tr>
            <th class="dim-col">对比维度</th>
            ${items.map(s => `
              <th>
                <div style="display:flex;align-items:center;gap:6px;">
                  <span class="color-swatch" style="background:${s.color}"></span>
                  <span style="font-size:14px;font-weight:700;">${s.name}</span>
                </div>
              </th>
            `).join("")}
          </tr>
        </thead>
        <tbody>
          ${rows.map(r => `
            <tr>
              <td class="dim-col">${r.label}</td>
              ${items.map(s => `<td>${r.fn(s)}</td>`).join("")}
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
    document.getElementById("compareModal").classList.remove("hidden");
  }

  // ===========================================================================
  // 8. Search Autocomplete (All 378 Schools + 5-District Hubs + Live Geocode)
  // ===========================================================================
  const searchInput = document.getElementById("searchInput");
  const searchDropdown = document.getElementById("searchDropdown");
  const clearSearchBtn = document.getElementById("clearSearchBtn");
  let geocodeTimer = null;

  function renderDropdown(q, geoResults = []) {
    const term = q.trim().toLowerCase();
    clearSearchBtn.classList.toggle("hidden", term.length === 0);

    const schoolMatches = schools.filter(s =>
      !term ||
      s.name.toLowerCase().includes(term) ||
      s.district.toLowerCase().includes(term) ||
      s.districtLabel.toLowerCase().includes(term) ||
      (s.areas || []).some(a => a.toLowerCase().includes(term)) ||
      (s.tags || []).some(t => t.toLowerCase().includes(term))
    ).sort((a, b) => ((getActiveMetric(b).val ?? -1) - (getActiveMetric(a).val ?? -1))).slice(0, term ? 8 : 5);

    const placeMatches = QUICK_PLACES.filter(p =>
      !term || p.name.toLowerCase().includes(term) || p.sub.toLowerCase().includes(term)
    ).slice(0, term ? 5 : 6);

    let html = "";

    if (geoResults.length > 0) {
      html += `<div class="dd-section">🗺️ Street Address Results (实景街道地址)</div>`;
      html += geoResults.map(g => `
        <button class="dd-item dd-geo" data-lat="${g.lat}" data-lng="${g.lon}" data-name="${g.display_name.split(",").slice(0, 2).join(", ")}">
          <div style="min-width:0;">
            <div class="dd-main">${g.display_name.split(",").slice(0, 2).join(", ")}</div>
            <div class="dd-sub">${g.display_name.split(",").slice(2, 4).join(", ")}</div>
          </div>
          <span class="dd-tag">查学区</span>
        </button>
      `).join("");
    }

    if (placeMatches.length > 0) {
      html += `<div class="dd-section">📍 Metro Vancouver Neighbourhoods (热门社区一键查学区)</div>`;
      html += placeMatches.map(p => `
        <button class="dd-item dd-place" data-lat="${p.lat}" data-lng="${p.lng}" data-name="${p.name}">
          <div style="min-width:0;">
            <div class="dd-main">${p.name}</div>
            <div class="dd-sub">${p.sub}</div>
          </div>
          <span class="dd-tag">查学区</span>
        </button>
      `).join("");
    }

    if (schoolMatches.length > 0) {
      html += `<div class="dd-section">🏫 Schools (大温五区全部 ${schools.length} 所公校)</div>`;
      html += schoolMatches.map(s => {
        const m = getActiveMetric(s);
        const badge = m.text != null
          ? `<span class="score-badge" style="background:${m.color}">${state.metricMode === "bc" ? "P" + m.text : m.text}</span>`
          : `<span class="dd-tag">定位</span>`;
        return `
        <button class="dd-item dd-school" data-id="${s.id}">
          <div style="min-width:0;">
            <div class="dd-main">${s.name}</div>
            <div class="dd-sub">${s.districtLabel} · ${s.level.toUpperCase()} (Gr ${s.gradeSpan})</div>
          </div>
          ${badge}
        </button>
      `;
      }).join("");
    }

    if (!html) {
      html = `<div style="padding:12px;font-size:12px;color:var(--text-muted);">未找到匹配项。试试输入英文门牌号（如 7171 Minoru Blvd / 3939 W 16th Ave）或点击“点图查区”。</div>`;
    }

    searchDropdown.innerHTML = html;
    searchDropdown.classList.remove("hidden");

    searchDropdown.querySelectorAll(".dd-geo, .dd-place").forEach(btn => {
      btn.addEventListener("click", () => {
        searchInput.value = btn.dataset.name;
        searchDropdown.classList.add("hidden");
        lookupAddressAt(Number(btn.dataset.lat), Number(btn.dataset.lng), btn.dataset.name);
      });
    });

    searchDropdown.querySelectorAll(".dd-school").forEach(btn => {
      btn.addEventListener("click", () => {
        const s = byId[btn.dataset.id];
        searchInput.value = s.name;
        searchDropdown.classList.add("hidden");
        selectSchool(s.id, true);
      });
    });
  }

  searchInput.addEventListener("focus", () => renderDropdown(searchInput.value));
  searchInput.addEventListener("input", () => {
    const val = searchInput.value;
    renderDropdown(val);
    clearTimeout(geocodeTimer);
    if (val.trim().length >= 4) {
      geocodeTimer = setTimeout(async () => {
        try {
          const nomUrl = `https://nominatim.openstreetmap.org/search?format=json&limit=5&addressdetails=1&bounded=1&viewbox=-123.30,49.38,-122.60,48.99&q=${encodeURIComponent(val.trim() + ", BC, Canada")}`;
          const res = await fetch(nomUrl, { headers: { "Accept": "application/json" } });
          const data = await res.json();
          if (searchInput.value === val && document.activeElement === searchInput) {
            renderDropdown(val, Array.isArray(data) ? data : []);
          }
        } catch (e) {}
      }, 320);
    }
  });

  clearSearchBtn.addEventListener("click", () => {
    searchInput.value = "";
    clearSearchBtn.classList.add("hidden");
    searchDropdown.classList.add("hidden");
    if (lookupPinMarker) {
      map.removeLayer(lookupPinMarker);
      lookupPinMarker = null;
    }
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-card")) {
      searchDropdown.classList.add("hidden");
    }
  });

  // ===========================================================================
  // 9. Controls Wiring (Level Switcher, Dual Rating Switcher, 5 Districts, Filters)
  // ===========================================================================
  function updateLegend() {
    const leg = document.getElementById("legendBar");
    if (!leg) return;
    if (state.metricMode === "bc") {
      leg.innerHTML = `
        <span class="legend-title">BC 教育部百分位</span>
        <span class="legend-item"><i class="dot dot-green"></i>80+ 前20%</span>
        <span class="legend-item"><i class="dot dot-blue"></i>60–79 超省均</span>
        <span class="legend-item"><i class="dot dot-amber"></i>&lt;60</span>
        <span class="legend-item"><i class="dot dot-slate"></i>暂缺</span>
        <span class="legend-sep"></span>
        <span class="legend-note">高中=2024/25 省统考 · 小学/初中=2025/26 FSA · 可随时切换 Fraser 榜单</span>
      `;
    } else {
      leg.innerHTML = `
        <span class="legend-title">Fraser 榜单分</span>
        <span class="legend-item"><i class="dot dot-green"></i>7.0+</span>
        <span class="legend-item"><i class="dot dot-blue"></i>6.0–6.9</span>
        <span class="legend-item"><i class="dot dot-amber"></i>&lt;6.0</span>
        <span class="legend-item"><i class="dot dot-slate"></i>未排名/初中</span>
        <span class="legend-sep"></span>
        <span class="legend-note">小学=2026官方报告(1,032校) · 高中=2019末次报告(已停更，建议切回 BC 教育部最新) · 初中不排</span>
      `;
    }
  }

  function setMetricMode(mode) {
    state.metricMode = mode;
    document.querySelectorAll(".metric-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.metric === mode);
    });
    const topChip = document.getElementById("topFilterChip");
    if (topChip) {
      topChip.textContent = mode === "bc" ? "★ 前 20% 名校 (80+)" : "★ 7.0+ 高分";
    }
    updateLegend();
    renderCatchments();
    if (state.selectedId) {
      selectSchool(state.selectedId, false);
    }
  }

  function updateContextBanner() {
    const banner = document.getElementById("contextBanner");
    if (state.pinMode) {
      banner.innerHTML = `<span>📍 <strong>点图查区已开启</strong>：点击大温五区任意街道或住宅，即刻查看对口 Elementary + Middle + Secondary</span><button id="bannerExitPin">退出</button>`;
      banner.classList.remove("hidden");
      document.getElementById("bannerExitPin").addEventListener("click", () => setPinMode(false));
    } else if (state.level === "middle") {
      banner.innerHTML = state.metricMode === "bc"
        ? `<span>ℹ️ <strong>温哥华 / 本拿比 / 列治文 / 素里均为两级制（无独立初中）</strong>，当前显示 <strong>Coquitlam (SD43)</strong> 全部 14 所 Middle Schools 的 2025/26 BC 教育部 7 年级省考 (FSA) 百分位。</span>`
        : `<span>ℹ️ <strong>Fraser 不对 BC 初中单独排名</strong>（SD43 14 所初中均为 N/A），建议切回 <strong>「BC 教育部最新」</strong> 查看 2025/26 真实 7 年级省考数据！</span>`;
      banner.classList.remove("hidden");
    } else if (state.level === "secondary" && state.metricMode === "fraser") {
      banner.innerHTML = `<span>⚠️ <strong>注意</strong>：Fraser BC 高中榜在 <strong>2019 年后已停更</strong>（2018 后新建的 Grandview Heights / Salish 无历史分），建议切换 <strong>「BC 教育部最新」</strong> 查看 2024/25 真实省统考。</span>`;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }

  async function setDistrict(sd, fly = true) {
    state.district = sd;
    document.querySelectorAll(".pill").forEach(p => p.classList.toggle("active", p.dataset.district === sd));

    // If user clicks a 2-tier district while on Middle tab, switch smoothly to Secondary
    if (state.level === "middle" && sd !== "all" && sd !== "SD43") {
      state.level = "secondary";
      document.querySelectorAll(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.level === "secondary"));
    }

    if (sd === "all") {
      await ensureAllDistrictsLoaded();
    } else {
      await ensureDistrictLoaded(sd);
    }

    renderCatchments();
    if (fly) {
      if (sd === "all") {
        map.flyTo(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom, { duration: 0.65 });
      } else if (DISTRICT_INFO[sd]) {
        map.flyTo(DISTRICT_INFO[sd].center, DISTRICT_INFO[sd].zoom, { duration: 0.65 });
      }
    }
  }

  async function setLevel(level, adjustCamera = true) {
    state.level = level;
    state.selectedId = null;

    document.querySelectorAll(".seg-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.level === level);
    });

    if (level === "middle" && state.district !== "SD43") {
      state.district = "SD43";
      document.querySelectorAll(".pill").forEach(p => p.classList.toggle("active", p.dataset.district === "SD43"));
      await ensureDistrictLoaded("SD43");
    }

    renderCatchments();

    if (adjustCamera && level === "middle") {
      map.flyTo([49.272, -122.825], 12.15, { duration: 0.6 });
    }
  }

  function setPinMode(on) {
    state.pinMode = on;
    document.getElementById("pinModeBtn").classList.toggle("active", on);
    document.getElementById("map").classList.toggle("pin-cursor", on);
    updateContextBanner();
  }

  document.querySelectorAll(".seg-btn").forEach(btn => {
    btn.addEventListener("click", () => setLevel(btn.dataset.level, true));
  });

  document.querySelectorAll(".metric-btn").forEach(btn => {
    btn.addEventListener("click", () => setMetricMode(btn.dataset.metric));
  });

  document.querySelectorAll(".pill").forEach(btn => {
    btn.addEventListener("click", () => setDistrict(btn.dataset.district, true));
  });

  document.querySelectorAll(".chip").forEach(chip => {
    chip.addEventListener("click", () => {
      const f = chip.dataset.filter;
      if (state.filters.has(f)) {
        state.filters.delete(f);
        chip.classList.remove("active");
      } else {
        state.filters.add(f);
        chip.classList.add("active");
      }
      refreshStyles();
      renderMarkers(true);
      renderSchoolList();
    });
  });

  document.querySelectorAll(".bm-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.basemap;
      if (!BASEMAPS[key]) return;
      document.querySelectorAll(".bm-btn").forEach(b => b.classList.toggle("active", b === btn));
      map.removeLayer(activeBasemap);
      activeBasemap = BASEMAPS[key].addTo(map);
      activeBasemap.setZIndex(2);
    });
  });

  document.getElementById("opacityRange").addEventListener("input", (e) => {
    state.opacity = Number(e.target.value) / 100;
    refreshStyles();
  });

  document.getElementById("pinsToggle").addEventListener("change", (e) => {
    state.showPins = e.target.checked;
    renderMarkers(true);
  });

  document.getElementById("pinModeBtn").addEventListener("click", () => setPinMode(!state.pinMode));
  document.getElementById("toggleSidebarBtn").addEventListener("click", () => {
    state.sidebarOpen = !state.sidebarOpen;
    document.getElementById("leftSidebar").classList.toggle("hidden", !state.sidebarOpen);
  });
  document.getElementById("sortSelect").addEventListener("change", renderSchoolList);
  document.getElementById("closeDrawerBtn").addEventListener("click", closeDrawer);

  document.getElementById("zoomInBtn").addEventListener("click", () => {
    smoothZoomCtrl.abort();
    map.setZoom(Math.min(map.getMaxZoom(), map.getZoom() + 0.85), { animate: true });
  });
  document.getElementById("zoomOutBtn").addEventListener("click", () => {
    smoothZoomCtrl.abort();
    map.setZoom(Math.max(map.getMinZoom(), map.getZoom() - 0.85), { animate: true });
  });
  document.getElementById("resetViewBtn").addEventListener("click", () => {
    smoothZoomCtrl.abort();
    setDistrict("all", true);
  });

  document.getElementById("openCompareBtn").addEventListener("click", openCompareModal);
  document.getElementById("clearCompareBtn").addEventListener("click", () => {
    state.compareIds = [];
    renderCompareBar();
    refreshStyles();
    if (state.selectedId) selectSchool(state.selectedId, false);
  });
  document.getElementById("closeCompareModalBtn").addEventListener("click", () => {
    document.getElementById("compareModal").classList.add("hidden");
  });
  document.getElementById("compareModal").addEventListener("click", (e) => {
    if (e.target.id === "compareModal") e.currentTarget.classList.add("hidden");
  });

  // Initial layout & boot
  if (!state.sidebarOpen) {
    document.getElementById("leftSidebar").classList.add("hidden");
  }
  function syncViewportHeight() {
    const appEl = document.getElementById("app");
    const mapEl = document.getElementById("map");
    const h = window.innerHeight;
    const targetH = h >= 420 ? h : 760;
    appEl.style.height = targetH + "px";
    mapEl.style.height = targetH + "px";
    map.invalidateSize();
  }
  syncViewportHeight();
  window.addEventListener("resize", syncViewportHeight);

  // Sync initial district pill & load initial district(s) asynchronously
  document.querySelectorAll(".pill").forEach(p => p.classList.toggle("active", p.dataset.district === state.district));
  updateLevelBadges();
  renderSchoolList();
  await setDistrict(state.district, state.district !== "all");

  // Desktop PC Keyboard Shortcuts ('/' search, 'Esc' close panel/pin mode, '+/-' zoom)
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : "";
    const typing = tag === "input" || tag === "textarea" || tag === "select";
    if (e.key === "Escape") {
      if (!document.getElementById("compareModal").classList.contains("hidden")) {
        document.getElementById("compareModal").classList.add("hidden");
      } else if (state.pinMode) {
        setPinMode(false);
      } else if (!drawerEl.classList.contains("closed")) {
        closeDrawer();
      } else {
        searchDropdown.classList.add("hidden");
        searchInput.blur();
      }
      return;
    }
    if (typing) return;
    if (e.key === "/") {
      e.preventDefault();
      searchInput.focus();
      searchInput.select();
    } else if (e.key === "+" || e.key === "=") {
      smoothZoomCtrl.abort();
      map.setZoom(Math.min(map.getMaxZoom(), map.getZoom() + 0.85), { animate: true });
    } else if (e.key === "-") {
      smoothZoomCtrl.abort();
      map.setZoom(Math.max(map.getMinZoom(), map.getZoom() - 0.85), { animate: true });
    }
  });

  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(() => map.invalidateSize()).observe(document.getElementById("app"));
  }
  setTimeout(() => map.invalidateSize(), 180);
})();
