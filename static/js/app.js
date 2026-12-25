/* Campusfind — Vishwakarma Institute of Technology, Pune (Bibwewadi) */
(() => {
  "use strict";

  const CAMPUS_CENTER = { lat: 18.4638, lng: 73.8680 };
  const METERS_PER_DEG_LAT = 110680;
  const METERS_PER_DEG_LNG = 111320 * Math.cos((CAMPUS_CENTER.lat * Math.PI) / 180);
  const BASE_PX_PER_M = 4.2;

  const CATEGORY_COLORS = {
    Classroom: "#2563EB",
    Lab: "#7C3AED",
    Department: "#0284C7",
    "Admin & Services": "#0F766E",
    Library: "#0D9488",
    "Food & Dining": "#EA580C",
    Auditorium: "#9333EA",
    "Sports & Utility": "#16A34A",
    Restroom: "#475569",
    "Entrance & Gate": "#1E293B",
    Parking: "#64748B",
  };

  const state = {
    bootstrap: null,
    buildings: [],
    locations: [],
    buildingsById: new Map(),
    locationsById: new Map(),
    outdoorNodes: [],
    outdoorEdges: [],
    notices: [],
    noticeIdx: 0,
    activeView: "explore",
    activeRail: "directions",
    activeCategory: "All",
    selectedBuildingId: null,
    selectedLocationId: null,
    activeRoute: null,
    highlightedStepNodeIds: new Set(),

    // Map transform, filters & layers
    mapLayer: "osm", // osm | satellite | vector
    mapBuildingFilter: "",
    mapFloorFilter: "0",
    showWalkways: true,
    showLabels: true,
    mapZoom: 1,
    mapPanX: 0,
    mapPanY: 0,

    // Live GPS state
    liveGpsCoords: null,
    liveGpsSnapNodeId: null,

    // Leaflet state
    leafletLoaded: false,
    leafletMap: null,
    leafletLayers: { tile: null, overlayGroup: null },

    // Indoor view state
    indoorBuildingId: "bldg-1",
    indoorFloor: 0,
    indoorFloorData: null,
    indoorSelectedRoomId: null,
    indoorZoom: 1,
    indoorPanX: 0,
    indoorPanY: 0,

    // Dashboard state
    profileId: localStorage.getItem("campusfind_profile") || "default",
    dashboardData: null,
    recentRoutes: JSON.parse(localStorage.getItem("campusfind_recent_routes") || "[]"),

    // Admin state
    adminAuth: false,
    adminUser: null,
    adminOverview: null,
    activeAdminTab: "analytics",
  };

  // ---------------- DOM HELPERS ----------------
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let toastTimer = null;
  function showToast(msg, duration = 3200) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), duration);
  }

  async function apiFetch(url, options = {}) {
    const config = {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    };
    const res = await fetch(url, config);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function statusClass(status) {
    if (status === "Open") return "open";
    if (status === "Closed") return "closed";
    return "warn";
  }

  function googleMapsUrl(lat, lng) {
    return `https://www.google.com/maps/dir/?api=1&destination=${Number(lat).toFixed(6)},${Number(lng).toFixed(6)}`;
  }

  function formatCoords(loc) {
    if (!loc || loc.has_coordinates === false || (Math.abs(loc.lat) < 0.001 && Math.abs(loc.lng) < 0.001)) {
      return "Coordinates pending";
    }
    return `${Number(loc.lat).toFixed(6)}, ${Number(loc.lng).toFixed(6)}`;
  }

  // ---------------- COORDINATE PROJECTION ----------------
  function projectLatLng(lat, lng) {
    const mx = (lng - CAMPUS_CENTER.lng) * METERS_PER_DEG_LNG;
    const my = (lat - CAMPUS_CENTER.lat) * METERS_PER_DEG_LAT;
    return {
      x: 550 + mx * BASE_PX_PER_M,
      y: 385 - my * BASE_PX_PER_M,
    };
  }

  // ---------------- BOOTSTRAP ----------------
  async function loadBootstrap() {
    const data = await apiFetch("/api/bootstrap");
    state.bootstrap = data;
    state.buildings = data.buildings;
    state.locations = data.locations;
    state.buildingsById = new Map(data.buildings.map((b) => [b.id, b]));
    state.locationsById = new Map(data.locations.map((l) => [l.id, l]));
    state.outdoorNodes = data.outdoor_nodes;
    state.outdoorEdges = data.outdoor_edges;
    state.notices = data.notices;
    state.adminAuth = Boolean(data.admin?.authenticated);
    state.adminUser = data.admin?.authenticated ? data.admin : null;

    updateAdminNavBadge();
    populateLocationSelects();
    renderNoticeBanner();
    renderPopularSpots();
    renderDirectoryFilters(data.categories);
    renderDirectoryList();
    renderBuildingsRail();
    renderVectorMap();
    if (state.leafletMap) syncLeafletOverlay();
  }

  function updateAdminNavBadge() {
    const badge = $("#adminNavBadge");
    if (state.adminAuth) badge.classList.remove("hidden");
    else badge.classList.add("hidden");
  }

  function populateLocationSelects() {
    const fromSel = $("#routeFromSelect");
    const toSel = $("#routeToSelect");
    const schedSel = $("#schedLocationSelect");
    const savedSel = $("#savedPlaceSelect");
    const newLocBldg = $("#newLocBuilding");
    const newNoticeLoc = $("#newNoticeLocation");
    const dirBldg = $("#dirBuildingFilter");
    const mapBldg = $("#mapBuildingFilter");

    const prevFrom = fromSel.value || "loc-main-gate";
    const prevTo = toSel.value || "loc-nvidia-lab";

    // Group locations by building for easy scanning
    const grouped = new Map();
    for (const loc of state.locations) {
      const groupName = loc.building_name || "Outdoor Campus";
      if (!grouped.has(groupName)) grouped.set(groupName, []);
      grouped.get(groupName).push(loc);
    }

    const buildOptionsHtml = (includeEmptyLabel = null, disableUnroutable = false) => {
      let html = includeEmptyLabel ? `<option value="">${escapeHtml(includeEmptyLabel)}</option>` : "";
      for (const [grp, locs] of grouped.entries()) {
        html += `<optgroup label="${escapeHtml(grp)}">`;
        for (const l of locs) {
          const codePart = l.room_code ? `[${l.room_code}] ` : "";
          const flPart = l.building_id ? ` · ${l.floor_label}` : "";
          const unavail = disableUnroutable && (l.status === "Closed" || l.has_coordinates === false);
          const tag = l.status === "Closed" ? " [Closed]" : l.has_coordinates === false ? " [No Coords]" : "";
          html += `<option value="${escapeHtml(l.id)}"${unavail ? " disabled" : ""}>${escapeHtml(codePart + l.name + flPart + tag)}</option>`;
        }
        html += "</optgroup>";
      }
      return html;
    };

    const routeOptsHtml = buildOptionsHtml(null, true);
    const allOptsHtml = buildOptionsHtml(null, false);
    const liveGpsOption = state.liveGpsCoords
      ? `<option value="__live_gps__">📍 My Live GPS (${state.liveGpsCoords.lat.toFixed(5)}, ${state.liveGpsCoords.lng.toFixed(5)})</option>`
      : "";
    fromSel.innerHTML = liveGpsOption + routeOptsHtml;
    toSel.innerHTML = routeOptsHtml;
    schedSel.innerHTML = allOptsHtml;
    savedSel.innerHTML = allOptsHtml;
    newNoticeLoc.innerHTML = buildOptionsHtml("None (General Campus Notice)", false);

    if (prevFrom === "__live_gps__" && state.liveGpsCoords) fromSel.value = "__live_gps__";
    else if (state.locationsById.has(prevFrom)) fromSel.value = prevFrom;
    if (state.locationsById.has(prevTo)) toSel.value = prevTo;

    // Buildings selects
    const bldgOpts = state.buildings
      .map((b) => `<option value="${escapeHtml(b.id)}">${escapeHtml(b.short_name)} (${escapeHtml(b.code)})</option>`)
      .join("");
    dirBldg.innerHTML = `<option value="">All Buildings</option>${bldgOpts}`;
    if (mapBldg) {
      const prevMapBldg = state.mapBuildingFilter || "";
      mapBldg.innerHTML = `<option value="">All Buildings</option><option value="__outdoor__">Outdoor / Campus-Wide</option>${bldgOpts}`;
      mapBldg.value = prevMapBldg;
    }
    newLocBldg.innerHTML = `<option value="">Outdoor Campus Landmark</option>${bldgOpts}`;
  }

  // ---------------- VIEW & RAIL SWITCHING ----------------
  function switchView(viewName) {
    state.activeView = viewName;
    $$(".nav-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    $$(".view-pane").forEach((pane) => {
      pane.classList.toggle("active", pane.id === `view-${viewName}`);
    });

    if (viewName === "indoor") {
      renderIndoorBuildingStrip();
      loadIndoorFloorplan(state.indoorBuildingId, state.indoorFloor);
    } else if (viewName === "dashboard") {
      loadDashboard();
    } else if (viewName === "admin") {
      renderAdminScreen();
    } else if (viewName === "explore" && state.leafletMap) {
      setTimeout(() => state.leafletMap.invalidateSize(), 60);
    }
  }

  function switchRail(railName) {
    state.activeRail = railName;
    $$(".rail-tab").forEach((btn) => btn.classList.toggle("active", btn.dataset.rail === railName));
    $$(".rail-panel").forEach((p) => p.classList.toggle("active", p.id === `rail-${railName}`));
  }

  // ---------------- NOTICE TICKER ----------------
  function renderNoticeBanner() {
    const bar = $("#noticeBar");
    if (!state.notices.length) {
      bar.classList.add("hidden");
      return;
    }
    bar.classList.remove("hidden");
    const n = state.notices[state.noticeIdx % state.notices.length];
    $("#noticeTickerText").innerHTML = `<strong>${escapeHtml(n.category)}:</strong> ${escapeHtml(n.title)} — ${escapeHtml(n.body)}`;
    $("#noticeLocateBtn").classList.toggle("hidden", !n.location_id);
  }

  // ---------------- GLOBAL SEARCH OMNIBOX ----------------
  let searchDebounce = null;
  async function handleGlobalSearchInput() {
    const input = $("#globalSearchInput");
    const q = input.value.trim();
    $("#clearGlobalSearchBtn").classList.toggle("hidden", !q);
    const dropdown = $("#globalSearchDropdown");

    if (!q) {
      dropdown.classList.add("hidden");
      dropdown.innerHTML = "";
      return;
    }

    try {
      const data = await apiFetch(`/api/search?q=${encodeURIComponent(q)}`);
      renderGlobalSearchDropdown(q, data);
    } catch (e) {
      console.error(e);
    }
  }

  function renderGlobalSearchDropdown(q, data) {
    const dropdown = $("#globalSearchDropdown");
    const buildings = data.buildings || [];
    const results = data.results || [];

    if (!buildings.length && !results.length) {
      dropdown.innerHTML = `<div style="padding:14px;font-size:0.84rem;color:#64748B;">No campus buildings or rooms matched "<strong>${escapeHtml(q)}</strong>". Try room codes like <code>1321A</code>, <code>1002</code>, <code>Canteen</code>, or <code>Library</code>.</div>`;
      dropdown.classList.remove("hidden");
      return;
    }

    let html = "";
    if (buildings.length) {
      html += `<div class="omni-section-label">Buildings</div>`;
      for (const b of buildings.slice(0, 4)) {
        html += `
          <div class="omni-item" data-omni-bldg="${escapeHtml(b.id)}">
            <div class="omni-item-main">
              <div class="omni-item-title">
                <span class="code-badge">${escapeHtml(b.code)}</span>
                <span>${escapeHtml(b.name)}</span>
                <span class="status-pill ${statusClass(b.status)}">${escapeHtml(b.status)}</span>
              </div>
              <div class="omni-item-sub">${b.floors} floors · ${escapeHtml(b.departments.join(", "))}</div>
            </div>
            <div class="omni-item-actions">
              <button type="button" class="btn-chip primary-soft" data-open-floorplan="${escapeHtml(b.id)}">Floorplan</button>
            </div>
          </div>`;
      }
    }

    if (results.length) {
      html += `<div class="omni-section-label">Rooms, Labs &amp; Facilities (${results.length})</div>`;
      for (const loc of results.slice(0, 10)) {
        const where = loc.building_id ? `${loc.building_name} · ${loc.floor_label}` : "Outdoor Campus";
        html += `
          <div class="omni-item" data-omni-loc="${escapeHtml(loc.id)}">
            <div class="omni-item-main">
              <div class="omni-item-title">
                ${loc.room_code ? `<span class="code-badge">${escapeHtml(loc.room_code)}</span>` : ""}
                <span>${escapeHtml(loc.name)}</span>
                <span class="status-pill ${statusClass(loc.status)}">${escapeHtml(loc.status)}</span>
              </div>
              <div class="omni-item-sub">${escapeHtml(loc.category)} · ${escapeHtml(where)}</div>
            </div>
            <div class="omni-item-actions">
              <button type="button" class="btn-chip" data-locate-loc="${escapeHtml(loc.id)}">Locate</button>
              <button type="button" class="btn-chip primary-soft" data-route-to="${escapeHtml(loc.id)}">Route</button>
            </div>
          </div>`;
      }
    }

    dropdown.innerHTML = html;
    dropdown.classList.remove("hidden");
  }

  function logSearchSelection(query, locationId, category = "All") {
    apiFetch("/api/search/log", {
      method: "POST",
      body: JSON.stringify({ query, selected_location_id: locationId, category }),
    }).catch(() => {});
  }

  // ---------------- ROUTE COMPUTATION ----------------
  async function computeAndDisplayRoute(fromLocId, toLocId, fromNodeId = null) {
    const destLoc = state.locationsById.get(toLocId);
    if (destLoc && destLoc.status === "Closed") {
      showToast(`${destLoc.name} is currently Closed.`, 4000);
      return;
    }
    if (destLoc && destLoc.has_coordinates === false) {
      showToast(`${destLoc.name} does not have GPS coordinates mapped yet.`, 4000);
      return;
    }
    const accessibleOnly = $("#accessibleRouteToggle").checked;
    const isLiveGps = fromLocId === "__live_gps__" && state.liveGpsCoords;
    try {
      const data = await apiFetch("/api/route", {
        method: "POST",
        body: JSON.stringify({
          from_location_id: isLiveGps || fromNodeId ? null : fromLocId,
          from_node_id: isLiveGps ? state.liveGpsSnapNodeId : fromNodeId,
          from_lat: isLiveGps ? state.liveGpsCoords.lat : null,
          from_lng: isLiveGps ? state.liveGpsCoords.lng : null,
          to_location_id: toLocId,
          accessible_only: accessibleOnly,
        }),
      });
      if (destLoc) {
        state.selectedLocationId = destLoc.id;
        state.selectedBuildingId = destLoc.building_id || null;
        if (state.mapFloorFilter !== "all" && destLoc.building_id) {
          state.mapFloorFilter = String(destLoc.floor);
          const flSel = $("#mapFloorFilter");
          if (flSel) flSel.value = state.mapFloorFilter;
        }
      }
      applyActiveRoute(data.route);
      if (fromLocId && !isLiveGps && toLocId) {
        recordRecentRoute(fromLocId, toLocId, data.route.summary.total_distance_m, accessibleOnly);
      }
    } catch (err) {
      showToast(err.message, 4500);
    }
  }

  async function findNearestCategory(category) {
    const fromLocId = $("#routeFromSelect").value || "loc-main-gate";
    const accessibleOnly = $("#accessibleRouteToggle").checked;
    try {
      const data = await apiFetch("/api/route/nearest", {
        method: "POST",
        body: JSON.stringify({
          category,
          from_location_id: fromLocId,
          accessible_only: accessibleOnly,
        }),
      });
      const destId = data.route.to?.location_id;
      if (destId) $("#routeToSelect").value = destId;
      switchView("explore");
      switchRail("directions");
      applyActiveRoute(data.route);
      showToast(`Closest ${category}: ${data.route.to.label} (${data.route.summary.total_distance_m} m)`);
    } catch (err) {
      showToast(err.message, 4200);
    }
  }

  function recordRecentRoute(fromId, toId, distM, accessible) {
    const fromLoc = state.locationsById.get(fromId);
    const toLoc = state.locationsById.get(toId);
    if (!fromLoc || !toLoc) return;
    const item = {
      fromId,
      toId,
      fromName: fromLoc.name,
      toName: toLoc.name,
      distanceM: distM,
      accessible,
      ts: Date.now(),
    };
    state.recentRoutes = [
      item,
      ...state.recentRoutes.filter((r) => !(r.fromId === fromId && r.toId === toId)),
    ].slice(0, 6);
    localStorage.setItem("campusfind_recent_routes", JSON.stringify(state.recentRoutes));
  }

  function applyActiveRoute(route) {
    state.activeRoute = route;
    state.highlightedStepNodeIds = new Set();

    if (route.from?.location_id && state.locationsById.has(route.from.location_id)) {
      $("#routeFromSelect").value = route.from.location_id;
    } else if (route.from?.label === "My Live GPS Location" && state.liveGpsCoords) {
      $("#routeFromSelect").value = "__live_gps__";
    }
    if (route.to?.location_id && state.locationsById.has(route.to.location_id)) {
      $("#routeToSelect").value = route.to.location_id;
    }

    $("#quickSpotsCard").classList.add("hidden");
    $("#routeOutputCard").classList.remove("hidden");
    $("#clearRouteBtn").classList.remove("hidden");

    const sum = route.summary;
    const modeBadges = [];
    if (sum.accessible_only) modeBadges.push("Step-Free");
    if (sum.uses_elevator) modeBadges.push("Lift");
    if (sum.uses_stairs) modeBadges.push("Stairs");

    const destLoc = route.to?.location;
    const destWhere = destLoc
      ? `${destLoc.building_id ? `${destLoc.building_name} · ${destLoc.floor_label}` : "Outdoor Campus"}${destLoc.has_coordinates ? ` · ${formatCoords(destLoc)}` : ""}`
      : "";
    const gmapsBtnHtml =
      destLoc && destLoc.has_coordinates
        ? `<a href="${googleMapsUrl(destLoc.lat, destLoc.lng)}" target="_blank" rel="noopener noreferrer" class="gmaps-btn" style="margin-top:6px;">🗺 Open in Google Maps</a>`
        : "";
    const floorBannerHtml = sum.floor_instruction
      ? `<div class="floor-guide-banner">🧭 ${escapeHtml(sum.floor_instruction)}</div>`
      : "";

    $("#routeSummaryBox").innerHTML = `
      <div class="route-summary-metrics">
        <span class="route-time">${sum.estimated_minutes} min walk · ${sum.total_distance_m} m</span>
        <span class="route-meta">${escapeHtml(route.from.label)} → ${escapeHtml(route.to.label)}</span>
        ${destWhere ? `<span class="route-meta" style="font-family:var(--font-mono);font-size:0.71rem;">${escapeHtml(destWhere)}</span>` : ""}
        ${gmapsBtnHtml}
      </div>
      <div>
        <span class="code-badge">${escapeHtml(modeBadges.join(" · ") || "Ground Walk")}</span>
      </div>
    `;

    const warnBox = $("#routeWarningsBox");
    if (sum.warnings && sum.warnings.length) {
      warnBox.innerHTML = floorBannerHtml + sum.warnings.map((w) => `<div>⚠ ${escapeHtml(w)}</div>`).join("");
      warnBox.classList.remove("hidden");
    } else if (floorBannerHtml) {
      warnBox.innerHTML = floorBannerHtml;
      warnBox.classList.remove("hidden");
      warnBox.style.background = "transparent";
      warnBox.style.border = "none";
      warnBox.style.padding = "0";
    } else {
      warnBox.classList.add("hidden");
    }
    if (sum.warnings && sum.warnings.length) {
      warnBox.style.background = "";
      warnBox.style.border = "";
      warnBox.style.padding = "";
    }

    const indoorSegs = route.indoor_segments || [];
    const promptBox = $("#routeIndoorPrompt");
    const miniBar = $("#indoorRouteMiniBar");
    if (indoorSegs.length) {
      const firstSeg = indoorSegs[0];
      const lastSeg = indoorSegs[indoorSegs.length - 1];
      const label =
        indoorSegs.length === 1
          ? `${lastSeg.building_name} (${lastSeg.floor_label})`
          : `${firstSeg.building_name} ${firstSeg.floor_label} → ${lastSeg.building_name} ${lastSeg.floor_label}`;
      promptBox.innerHTML = `
        <span><strong>Indoor Segment:</strong> ${escapeHtml(label)}</span>
        <button type="button" class="btn-chip primary-soft" id="openIndoorRouteBtn">Open Floorplan</button>
      `;
      promptBox.classList.remove("hidden");
      $("#openIndoorRouteBtn").addEventListener("click", () => {
        openBuildingFloorplan(lastSeg.building_id, lastSeg.floor, route.to?.location_id);
      });

      miniBar.innerHTML = `
        <div>
          <strong style="font-size:0.82rem;">Indoor Path Available</strong>
          <div style="font-size:0.75rem;color:#475569;">${escapeHtml(label)}</div>
        </div>
        <button type="button" class="btn-primary" style="padding:6px 12px;font-size:0.78rem;" id="miniOpenIndoorBtn">View Indoor Path</button>
      `;
      miniBar.classList.remove("hidden");
      $("#miniOpenIndoorBtn").addEventListener("click", () => {
        openBuildingFloorplan(lastSeg.building_id, lastSeg.floor, route.to?.location_id);
      });
    } else {
      promptBox.classList.add("hidden");
      miniBar.classList.add("hidden");
    }

    $("#routeStepsList").innerHTML = route.steps
      .map(
        (s, idx) => `
      <li class="step-item phase-${escapeHtml(s.phase)}" data-step-idx="${idx}">
        <span class="step-badge">${s.index}</span>
        <div class="step-body">
          <div class="step-title">${escapeHtml(s.title)}</div>
          <div class="step-detail">${escapeHtml(s.detail)}</div>
        </div>
        ${s.distance_m > 0 ? `<span class="step-dist">${s.distance_m}m</span>` : ""}
      </li>`
      )
      .join("");

    renderVectorMap();
    if (state.leafletMap) syncLeafletOverlay();
    if (state.activeView === "indoor") {
      loadIndoorFloorplan(state.indoorBuildingId, state.indoorFloor);
    }
  }

  function clearActiveRoute() {
    state.activeRoute = null;
    state.highlightedStepNodeIds = new Set();
    $("#routeOutputCard").classList.add("hidden");
    $("#quickSpotsCard").classList.remove("hidden");
    $("#clearRouteBtn").classList.add("hidden");
    $("#indoorRouteMiniBar").classList.add("hidden");
    renderVectorMap();
    if (state.leafletMap) syncLeafletOverlay();
    if (state.activeView === "indoor") {
      loadIndoorFloorplan(state.indoorBuildingId, state.indoorFloor);
    }
  }

  // ---------------- POPULAR SPOTS & DIRECTORY ----------------
  function renderPopularSpots() {
    const ids = [
      "loc-main-gate",
      "loc-out-library",
      "loc-out-main-canteen",
      "loc-out-auditorium",
      "loc-out-boat-club",
      "loc-student-section",
      "loc-tnp",
      "loc-b1-f3-hci",
    ];
    const grid = $("#popularSpotsGrid");
    grid.innerHTML = ids
      .map((id) => state.locationsById.get(id))
      .filter(Boolean)
      .map(
        (loc) =>
          `<button type="button" class="btn-chip" data-quick-dest="${escapeHtml(loc.id)}">${escapeHtml(
            loc.room_code ? `${loc.room_code} · ${loc.name}` : loc.name
          )}</button>`
      )
      .join("");
  }

  function renderDirectoryFilters(categories) {
    const cats = ["All", ...categories];
    $("#dirCategoryChips").innerHTML = cats
      .map(
        (c) =>
          `<button type="button" class="cat-chip ${c === state.activeCategory ? "active" : ""}" data-cat="${escapeHtml(
            c
          )}">${escapeHtml(c)}</button>`
      )
      .join("");
  }

  async function renderDirectoryList() {
    const q = $("#dirSearchInput").value.trim();
    const bldg = $("#dirBuildingFilter").value;
    const floorVal = $("#dirFloorFilter") ? $("#dirFloorFilter").value : "";
    const acc = $("#dirAccessibleFilter").checked ? "1" : "0";
    const params = new URLSearchParams({
      q,
      category: state.activeCategory,
      building_id: bldg,
      accessible: acc,
    });
    if (floorVal !== "") params.set("floor", floorVal);
    const data = await apiFetch(`/api/search?${params.toString()}`);
    $("#dirResultsCount").textContent = `${data.count} location${data.count === 1 ? "" : "s"} found`;
    const list = $("#dirResultsList");
    if (!data.results.length) {
      list.innerHTML = `<div class="card muted-text">No matching campus locations for this filter.</div>`;
      return;
    }

    list.innerHTML = data.results
      .map((loc) => {
        const where = loc.building_id ? `${loc.building_name} · ${loc.floor_label}` : "Outdoor Campus";
        const isClosed = loc.status === "Closed";
        const noCoords = loc.has_coordinates === false;
        const disabled = isClosed || noCoords;
        return `
        <div class="dir-item${disabled ? " is-disabled" : ""}" data-dir-loc="${escapeHtml(loc.id)}">
          <div class="dir-item-top">
            <div>
              <div class="dir-item-title">
                ${loc.room_code ? `<span class="code-badge">${escapeHtml(loc.room_code)}</span>` : ""}
                ${escapeHtml(loc.name)}
              </div>
              <div class="dir-item-sub">${escapeHtml(loc.category)} · ${escapeHtml(where)}</div>
              <div class="dir-item-sub" style="font-family:var(--font-mono);font-size:0.7rem;">${
                isClosed ? "Closed — no map pin" : noCoords ? "No map pin (coordinates pending)" : formatCoords(loc)
              }</div>
            </div>
            <span class="status-pill ${statusClass(loc.status)}">${escapeHtml(loc.status)}</span>
          </div>
          <div class="dir-item-actions">
            <button type="button" class="btn-chip" data-locate-loc="${escapeHtml(loc.id)}"${disabled ? " disabled" : ""}>Locate</button>
            <button type="button" class="btn-chip primary-soft" data-route-to="${escapeHtml(loc.id)}"${disabled ? " disabled" : ""}>Directions</button>
            ${
              !disabled
                ? `<a href="${googleMapsUrl(loc.lat, loc.lng)}" target="_blank" rel="noopener noreferrer" class="gmaps-btn">GMaps</a>`
                : ""
            }
            ${
              loc.building_id
                ? `<button type="button" class="btn-chip" data-open-floorplan="${escapeHtml(loc.building_id)}" data-floor="${loc.floor}" data-room="${escapeHtml(loc.id)}">Floorplan</button>`
                : ""
            }
          </div>
        </div>`;
      })
      .join("");
  }

  function renderBuildingsRail() {
    const list = $("#buildingsRailList");
    list.innerHTML = state.buildings
      .map((b) => {
        const roomCount = state.locations.filter((l) => l.building_id === b.id).length;
        return `
        <div class="bldg-card-item" data-select-bldg="${escapeHtml(b.id)}">
          <div class="dir-item-top">
            <div>
              <div class="dir-item-title">
                <span class="code-badge" style="border-color:${escapeHtml(b.color)};color:${escapeHtml(b.color)};">${escapeHtml(b.code)}</span>
                ${escapeHtml(b.short_name)}
              </div>
              <div class="dir-item-sub">${b.floors} floor${b.floors > 1 ? "s" : ""} · ${roomCount} mapped places · ${escapeHtml(b.open_hours)}</div>
            </div>
            <span class="status-pill ${statusClass(b.status)}">${escapeHtml(b.status)}</span>
          </div>
          <div class="dir-item-sub" style="margin-top:6px;">${escapeHtml(b.departments.join(" · "))}</div>
          <div class="dir-item-actions">
            <button type="button" class="btn-chip" data-focus-bldg="${escapeHtml(b.id)}">Show on Map</button>
            <button type="button" class="btn-chip primary-soft" data-open-floorplan="${escapeHtml(b.id)}">Indoor Map</button>
          </div>
        </div>`;
      })
      .join("");
  }

  // ---------------- BUILT-IN INTERACTIVE VECTOR CAMPUS MAP ----------------
  function applyVectorTransform() {
    const vp = $("#mapViewport");
    vp.setAttribute(
      "transform",
      `translate(${state.mapPanX}, ${state.mapPanY}) translate(550, 385) scale(${state.mapZoom}) translate(-550, -385)`
    );
    const metersFor60Px = Math.round(60 / (BASE_PX_PER_M * state.mapZoom));
    $("#mapScaleLabel").textContent = `~${Math.max(5, metersFor60Px)} m`;
  }

  function renderVectorMap() {
    const baseLayer = $("#campusBaseLayer");
    const walkLayer = $("#campusWalkwaysLayer");
    const bldgLayer = $("#campusBuildingsLayer");
    const landmarkLayer = $("#campusLandmarksLayer");
    const routeLayer = $("#campusRouteLayer");
    const labelLayer = $("#campusLabelsLayer");

    // 1. Campus Grounds, Road & Aesthetic Zones (VIT Pune Bibwewadi 18.4638, 73.8680)
    const roadX = projectLatLng(18.4638, 73.86736).x;
    const nw = projectLatLng(18.46452, 73.86740);
    const se = projectLatLng(18.46292, 73.86876);
    const campusW = se.x - nw.x;
    const campusH = se.y - nw.y;

    const quadCenter = projectLatLng(18.464163, 73.867955);
    const groundBldg = state.buildingsById.get("boat-club");
    const groundPt = groundBldg ? projectLatLng(groundBldg.lat, groundBldg.lng) : quadCenter;

    baseLayer.innerHTML = `
      <rect x="-400" y="-400" width="1900" height="1560" fill="#E8F0F7" />
      <!-- VIT College Road along West Campus Gate -->
      <rect x="${roadX - 38}" y="-400" width="36" height="1560" fill="#CBD5E1" />
      <line x1="${roadX - 20}" y1="-400" x2="${roadX - 20}" y2="1160" stroke="#F8FAFC" stroke-width="2" stroke-dasharray="14 10" />
      <text x="${roadX - 22}" y="385" text-anchor="middle" transform="rotate(-90 ${roadX - 22} 385)" font-size="11" font-weight="700" fill="#334155" letter-spacing="1.5">VIT COLLEGE ROAD · UPPER INDIRANAGAR, BIBWEWADI</text>

      <!-- Campus Boundary Perimeter -->
      <rect x="${nw.x - 16}" y="${nw.y - 14}" width="${campusW + 32}" height="${campusH + 28}" rx="20" fill="#F8FAFC" stroke="#94A3B8" stroke-width="2.5" />
      <rect x="${nw.x - 8}" y="${nw.y - 6}" width="${campusW + 16}" height="${campusH + 12}" rx="16" fill="#F1F5F9" />

      <!-- Boat Club Lawn -->
      <ellipse cx="${groundPt.x}" cy="${groundPt.y}" rx="68" ry="38" fill="url(#lawnPattern)" stroke="#86EFAC" stroke-width="1.5" />
      <!-- Compass Rose -->
      <g transform="translate(1030, 120)">
        <circle cx="0" cy="0" r="20" fill="rgba(255,255,255,0.9)" stroke="#CBD5E1" />
        <polygon points="0,-14 4,0 0,-3 -4,0" fill="#DC2626" />
        <polygon points="0,14 4,0 0,3 -4,0" fill="#64748B" />
        <text x="0" y="-17" text-anchor="middle" font-size="8" font-weight="800" fill="#0F172A">N</text>
      </g>
    `;

    // 2. Walkways & Blocked Edges
    const nodeMap = new Map(state.outdoorNodes.map((n) => [n.id, n]));
    if (state.showWalkways) {
      walkLayer.innerHTML = state.outdoorEdges
        .map((e) => {
          const u = nodeMap.get(e.from_node_id);
          const v = nodeMap.get(e.to_node_id);
          if (!u || !v || u.lat == null || v.lat == null) return "";
          const p1 = projectLatLng(u.lat, u.lng);
          const p2 = projectLatLng(v.lat, v.lng);
          const mx = (p1.x + p2.x) / 2;
          const my = (p1.y + p2.y) / 2;
          if (e.is_blocked) {
            return `
              <line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="#DC2626" stroke-width="4" stroke-dasharray="6 4" stroke-linecap="round" />
              <g transform="translate(${mx},${my})">
                <circle r="8" fill="#DC2626" stroke="#FFFFFF" stroke-width="1.5" />
                <text y="3.5" text-anchor="middle" font-size="10" font-weight="800" fill="#FFFFFF">✕</text>
              </g>`;
          }
          return `
            <line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="#CBD5E1" stroke-width="7" stroke-linecap="round" />
            <line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="#FFFFFF" stroke-width="3.5" stroke-dasharray="5 4" stroke-linecap="round" />`;
        })
        .join("");
    } else {
      walkLayer.innerHTML = "";
    }

    // 3. Building Footprints
    bldgLayer.innerHTML = state.buildings
      .map((b) => {
        const pts = (b.footprint || []).map(([la, ln]) => projectLatLng(la, ln));
        if (!pts.length) return "";
        const polyStr = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
        const isSelected = state.selectedBuildingId === b.id;
        const fillOpacity = b.status === "Closed" ? 0.35 : 0.88;
        const strokeColor = isSelected ? "#0F172A" : "#FFFFFF";
        const strokeW = isSelected ? 3.5 : 2;
        return `
          <g class="bldg-polygon" data-map-bldg="${escapeHtml(b.id)}">
            <polygon points="${polyStr}" fill="${escapeHtml(b.color)}" fill-opacity="${fillOpacity}" stroke="${strokeColor}" stroke-width="${strokeW}" filter="url(#bldgShadow)" rx="6" />
          </g>`;
      })
      .join("");

    // 4. Outdoor Landmarks & Category Highlights
    const outdoorLocs = state.locations.filter(
      (l) => !l.building_id && l.status !== "Closed" && l.has_coordinates !== false
    );
    const matchingLocs =
      state.activeCategory !== "All"
        ? state.locations.filter(
            (l) => l.category === state.activeCategory && l.status !== "Closed" && l.has_coordinates !== false
          )
        : [];

    let landmarksHtml = outdoorLocs
      .map((loc) => {
        const p = projectLatLng(loc.lat, loc.lng);
        const isSel = state.selectedLocationId === loc.id;
        const color = CATEGORY_COLORS[loc.category] || "#1D4ED8";
        return `
        <g style="cursor:pointer" data-map-loc="${escapeHtml(loc.id)}">
          ${isSel ? `<circle cx="${p.x}" cy="${p.y}" r="18" fill="${color}" opacity="0.25" class="pulse-ring"/>` : ""}
          <circle cx="${p.x}" cy="${p.y}" r="9" fill="${color}" stroke="#FFFFFF" stroke-width="2.5" />
          <text x="${p.x}" y="${p.y - 14}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0F172A" stroke="#FFFFFF" stroke-width="3" paint-order="stroke">${escapeHtml(loc.name)}</text>
        </g>`;
      })
      .join("");

    // Highlight buildings containing selected category
    for (const loc of matchingLocs) {
      if (loc.building_id) {
        const p = projectLatLng(loc.lat, loc.lng);
        landmarksHtml += `<circle cx="${p.x}" cy="${p.y}" r="14" fill="none" stroke="#F59E0B" stroke-width="2.5" class="pulse-ring" pointer-events="none"/>`;
      }
    }
    landmarkLayer.innerHTML = landmarksHtml;

    // 5. Active Route Polyline & Markers
    if (state.activeRoute && state.activeRoute.outdoor_path?.length) {
      const rPts = state.activeRoute.outdoor_path.map((pt) => ({
        ...pt,
        ...projectLatLng(pt.lat, pt.lng),
      }));
      const pathD = rPts
        .map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
        .join(" ");
      const startPt = rPts[0];
      const endPt = rPts[rPts.length - 1];

      let highlightOverlay = "";
      if (state.highlightedStepNodeIds.size) {
        const segPts = rPts.filter((p) => state.highlightedStepNodeIds.has(p.node_id));
        if (segPts.length >= 2) {
          const segD = segPts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
          highlightOverlay = `<path d="${segD}" fill="none" stroke="#F59E0B" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" opacity="0.85" />`;
        }
      }

      routeLayer.innerHTML = `
        <path d="${pathD}" fill="none" stroke="#1E3A8A" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" opacity="0.22" />
        <path d="${pathD}" fill="none" stroke="#2563EB" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" class="route-path-animated" filter="url(#routeGlow)" />
        ${highlightOverlay}
        <g transform="translate(${startPt.x}, ${startPt.y})">
          <circle r="11" fill="#059669" stroke="#FFFFFF" stroke-width="2.5" />
          <text y="3.5" text-anchor="middle" font-size="10" font-weight="800" fill="#FFFFFF">A</text>
        </g>
        <g transform="translate(${endPt.x}, ${endPt.y})">
          <circle r="16" fill="#2563EB" opacity="0.25" class="pulse-ring" />
          <circle r="11" fill="#DC2626" stroke="#FFFFFF" stroke-width="2.5" />
          <text y="3.5" text-anchor="middle" font-size="10" font-weight="800" fill="#FFFFFF">B</text>
        </g>
      `;
    } else if (state.activeRoute && state.activeRoute.to?.location) {
      // Purely indoor route: pulse the building
      const loc = state.activeRoute.to.location;
      const p = projectLatLng(loc.lat, loc.lng);
      routeLayer.innerHTML = `
        <g transform="translate(${p.x}, ${p.y})">
          <circle r="22" fill="#2563EB" opacity="0.22" class="pulse-ring" />
          <circle r="11" fill="#2563EB" stroke="#FFFFFF" stroke-width="2.5" />
          <text y="3.5" text-anchor="middle" font-size="9" font-weight="800" fill="#FFFFFF">IN</text>
        </g>`;
    } else {
      routeLayer.innerHTML = "";
    }

    // 6. Building Labels
    if (state.showLabels) {
      labelLayer.innerHTML = state.buildings
        .map((b) => {
          const c = projectLatLng(b.lat, b.lng);
          const statusDot = b.status === "Open" ? "#10B981" : b.status === "Closed" ? "#EF4444" : "#F59E0B";
          return `
          <g pointer-events="none">
            <rect x="${c.x - 42}" y="${c.y - 17}" width="84" height="32" rx="8" fill="rgba(15, 23, 42, 0.78)" />
            <circle cx="${c.x - 31}" cy="${c.y - 5}" r="3.5" fill="${statusDot}" />
            <text x="${c.x + 3}" y="${c.y - 2}" text-anchor="middle" font-size="10.5" font-weight="800" fill="#FFFFFF">${escapeHtml(b.short_name)}</text>
            <text x="${c.x}" y="${c.y + 10}" text-anchor="middle" font-size="9" font-weight="600" fill="#CBD5E1">${escapeHtml(b.code)} · ${b.floors}F</text>
          </g>`;
        })
        .join("");
    } else {
      labelLayer.innerHTML = "";
    }

    applyVectorTransform();
  }

  // ---------------- LEAFLET OFFICIAL VIT PUNE STREET / SATELLITE MAP ----------------
  function getFilteredMapLocations() {
    const bFilter = state.mapBuildingFilter || "";
    const fFilter = state.mapFloorFilter || "0";
    const routeToId = state.activeRoute?.to?.location_id;
    const routeFromId = state.activeRoute?.from?.location_id;

    return state.locations.filter((loc) => {
      if (loc.status === "Closed" || loc.has_coordinates === false) return false;
      if (loc.id === routeToId || loc.id === routeFromId || loc.id === state.selectedLocationId) return true;

      if (bFilter === "__outdoor__") {
        if (loc.building_id) return false;
      } else if (bFilter) {
        if (loc.building_id !== bFilter) return false;
      }

      if (fFilter !== "all") {
        if (fFilter === "0") {
          if (loc.building_id && loc.floor !== 0) return false;
        } else {
          if (!loc.building_id || String(loc.floor) !== String(fFilter)) return false;
        }
      }
      return true;
    });
  }

  function loadLeafletLibrary() {
    if (window.L) {
      state.leafletLoaded = true;
      return Promise.resolve(window.L);
    }
    return new Promise((resolve, reject) => {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css";
      document.head.appendChild(link);

      const script = document.createElement("script");
      script.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
      const timeout = setTimeout(() => reject(new Error("Map tiles timed out")), 6500);
      script.onload = () => {
        clearTimeout(timeout);
        state.leafletLoaded = true;
        resolve(window.L);
      };
      script.onerror = () => {
        clearTimeout(timeout);
        reject(new Error("Could not load Leaflet map tiles"));
      };
      document.head.appendChild(script);
    });
  }

  async function setMapLayer(layer) {
    if (layer === "vector") {
      state.mapLayer = "vector";
      $("#vectorMapContainer").classList.remove("hidden");
      $("#leafletMapContainer").classList.add("hidden");
      $$(".layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.mapLayer === "vector"));
      return;
    }

    try {
      const L = await loadLeafletLibrary();
      state.mapLayer = layer;
      $("#vectorMapContainer").classList.add("hidden");
      $("#leafletMapContainer").classList.remove("hidden");
      $$(".layer-btn").forEach((b) => b.classList.toggle("active", b.dataset.mapLayer === layer));

      if (!state.leafletMap) {
        state.leafletMap = L.map("leafletMapContainer", {
          center: [CAMPUS_CENTER.lat, CAMPUS_CENTER.lng],
          zoom: 18,
          minZoom: 15,
          maxZoom: 21,
          zoomControl: false,
        });
        state.leafletLayers.overlayGroup = L.layerGroup().addTo(state.leafletMap);
      }

      if (state.leafletLayers.tile) {
        state.leafletMap.removeLayer(state.leafletLayers.tile);
      }
      const tileUrl =
        layer === "satellite"
          ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
          : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
      const tileOpts =
        layer === "satellite"
          ? { maxZoom: 21, maxNativeZoom: 19, attribution: "Esri World Imagery" }
          : { maxZoom: 21, maxNativeZoom: 19, attribution: "&copy; OpenStreetMap contributors" };
      state.leafletLayers.tile = L.tileLayer(tileUrl, tileOpts).addTo(state.leafletMap);
      syncLeafletOverlay();
      setTimeout(() => state.leafletMap.invalidateSize(), 60);
    } catch (err) {
      showToast("Online map tiles unavailable — using built-in Campus Vector Map.");
      setMapLayer("vector");
    }
  }

  function syncLeafletOverlay() {
    if (!state.leafletMap || !window.L) return;
    const L = window.L;
    const grp = state.leafletLayers.overlayGroup;
    grp.clearLayers();

    // Official VIT Pune Bibwewadi Campus Perimeter Boundary
    L.polygon(
      [
        [18.46452, 73.86738],
        [18.46452, 73.86878],
        [18.46292, 73.86878],
        [18.46292, 73.86738],
      ],
      {
        color: "#1D4ED8",
        weight: 2,
        dashArray: "6 6",
        fillColor: "#1D4ED8",
        fillOpacity: 0.04,
        interactive: false,
      }
    ).addTo(grp);

    // Building Footprints
    for (const b of state.buildings) {
      if (!b.footprint?.length) continue;
      const isSelected = state.selectedBuildingId === b.id;
      const poly = L.polygon(b.footprint, {
        color: isSelected ? "#0F172A" : "#FFFFFF",
        weight: isSelected ? 3 : 2,
        fillColor: b.color,
        fillOpacity: b.status === "Closed" ? 0.3 : 0.45,
      });
      if (state.showLabels) {
        poly.bindTooltip(`${b.short_name} (${b.code})`, {
          permanent: true,
          direction: "center",
          className: "leaflet-bldg-label",
        });
      } else {
        poly.bindTooltip(`${b.short_name} (${b.code})`, { direction: "center" });
      }
      poly.on("click", () => inspectBuilding(b.id));
      poly.addTo(grp);
    }

    // Walkways (when toggled on)
    if (state.showWalkways) {
      const nodeMap = new Map(state.outdoorNodes.map((n) => [n.id, n]));
      for (const e of state.outdoorEdges) {
        const u = nodeMap.get(e.from_node_id);
        const v = nodeMap.get(e.to_node_id);
        if (!u || !v || u.lat == null || v.lat == null) continue;
        L.polyline(
          [
            [u.lat, u.lng],
            [v.lat, v.lng],
          ],
          {
            color: e.is_blocked ? "#DC2626" : "#475569",
            weight: e.is_blocked ? 4 : 2.5,
            dashArray: e.is_blocked ? "6 6" : "4 5",
            opacity: 0.72,
          }
        ).addTo(grp);
      }
    }

    // Filtered Searchable Clickable Location Markers (fan co-located markers slightly so every pin is clickable)
    const filteredLocs = getFilteredMapLocations();
    const coordGroups = new Map();
    for (const loc of filteredLocs) {
      const key = `${Number(loc.lat).toFixed(6)},${Number(loc.lng).toFixed(6)}`;
      if (!coordGroups.has(key)) coordGroups.set(key, []);
      coordGroups.get(key).push(loc);
    }

    for (const group of coordGroups.values()) {
      const n = group.length;
      group.forEach((loc, idx) => {
        let dispLat = loc.lat;
        let dispLng = loc.lng;
        if (n > 1) {
          const angle = (2 * Math.PI * idx) / n;
          const rDeg = 0.000022;
          dispLat = loc.lat + rDeg * Math.sin(angle);
          dispLng = loc.lng + rDeg * Math.cos(angle);
        }

        const isSel = state.selectedLocationId === loc.id || state.activeRoute?.to?.location_id === loc.id;
        const color = CATEGORY_COLORS[loc.category] || "#1D4ED8";
        const marker = L.circleMarker([dispLat, dispLng], {
          radius: isSel ? 9 : 6.5,
          color: isSel ? "#0F172A" : "#FFFFFF",
          weight: isSel ? 3 : 2,
          fillColor: isSel ? "#DC2626" : color,
          fillOpacity: 0.95,
        });

        const where = loc.building_id ? `${loc.building_name} · ${loc.floor_label}` : "Outdoor Campus";
        marker.bindTooltip(
          `<strong>${escapeHtml(loc.name)}</strong><br><small>${escapeHtml(where)}</small>`,
          { direction: "top" }
        );

        const popupHtml = `
          <div style="min-width:210px;">
            ${loc.room_code ? `<span class="code-badge">${escapeHtml(loc.room_code)}</span> ` : ""}
            <strong style="font-size:0.9rem;">${escapeHtml(loc.name)}</strong>
            <div style="font-size:0.78rem;color:#2563EB;font-weight:600;margin:3px 0;">${escapeHtml(where)}</div>
            <div style="font-size:0.74rem;color:#475569;font-family:var(--font-mono);margin-bottom:8px;">📍 ${formatCoords(loc)}</div>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              <button type="button" class="btn-chip primary-soft" data-route-to="${escapeHtml(loc.id)}">Directions</button>
              <a href="${googleMapsUrl(loc.lat, loc.lng)}" target="_blank" rel="noopener noreferrer" class="gmaps-btn">Google Maps</a>
              ${
                loc.building_id
                  ? `<button type="button" class="btn-chip" data-open-floorplan="${escapeHtml(loc.building_id)}" data-floor="${loc.floor}" data-room="${escapeHtml(loc.id)}">Floorplan</button>`
                  : ""
              }
            </div>
          </div>`;
        marker.bindPopup(popupHtml);
        marker.on("click", () => inspectLocation(loc.id));
        marker.addTo(grp);
      });
    }

    // Live GPS marker
    if (state.liveGpsCoords) {
      L.circleMarker([state.liveGpsCoords.lat, state.liveGpsCoords.lng], {
        radius: 8,
        color: "#FFFFFF",
        weight: 3,
        fillColor: "#0EA5E9",
        fillOpacity: 1,
      })
        .bindTooltip("You are here (Live GPS)", { direction: "top" })
        .addTo(grp);
    }

    // Active Route Polyline & A/B Pins
    if (state.activeRoute?.outdoor_path?.length) {
      const latlngs = state.activeRoute.outdoor_path.map((p) => [p.lat, p.lng]);
      L.polyline(latlngs, { color: "#1E3A8A", weight: 9, opacity: 0.25 }).addTo(grp);
      const routeLine = L.polyline(latlngs, { color: "#2563EB", weight: 5, opacity: 0.96 }).addTo(grp);
      L.circleMarker(latlngs[0], { radius: 8, color: "#fff", weight: 2.5, fillColor: "#059669", fillOpacity: 1 })
        .bindTooltip(`Start: ${escapeHtml(state.activeRoute.from.label)}`)
        .addTo(grp);
      L.circleMarker(latlngs[latlngs.length - 1], { radius: 9, color: "#fff", weight: 2.5, fillColor: "#DC2626", fillOpacity: 1 })
        .bindTooltip(`Destination: ${escapeHtml(state.activeRoute.to.label)}`)
        .addTo(grp);

      if (latlngs.length >= 2) {
        try {
          state.leafletMap.fitBounds(routeLine.getBounds().pad(0.28), { maxZoom: 19 });
        } catch (_) {}
      }
    }
  }

  // ---------------- INSPECTOR CARD ----------------
  function inspectBuilding(buildingId) {
    const b = state.buildingsById.get(buildingId);
    if (!b) return;
    state.selectedBuildingId = buildingId;
    state.selectedLocationId = null;
    renderVectorMap();
    if (state.leafletMap) {
      syncLeafletOverlay();
      state.leafletMap.panTo([b.lat, b.lng]);
    }

    const rooms = state.locations.filter((l) => l.building_id === buildingId);
    const defaultTarget = rooms.find((r) => r.status !== "Closed" && r.has_coordinates !== false)?.id || "";

    const card = $("#mapInspectorCard");
    card.innerHTML = `
      <div class="card-header-row">
        <div>
          <span class="code-badge" style="color:${escapeHtml(b.color)};">${escapeHtml(b.code)}</span>
          <span class="status-pill ${statusClass(b.status)}">${escapeHtml(b.status)}</span>
        </div>
        <button type="button" class="icon-btn" id="closeInspectorBtn">✕</button>
      </div>
      <h3 style="margin:6px 0 4px;">${escapeHtml(b.name)}</h3>
      <p class="muted-text" style="margin-bottom:8px;">${escapeHtml(b.description)}</p>
      <div style="font-size:0.78rem;color:#334155;margin-bottom:10px;">
        <div><strong>Hours:</strong> ${escapeHtml(b.open_hours)}</div>
        <div><strong>Floors:</strong> ${b.floors} · <strong>Elevator:</strong> ${b.has_elevator ? "Yes (Step-Free)" : "No"}</div>
        <div><strong>Departments:</strong> ${escapeHtml(b.departments.join(", "))}</div>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;">
        <button type="button" class="btn-primary" id="inspOpenFloorplanBtn">Open Indoor Floorplan</button>
        ${defaultTarget ? `<button type="button" class="btn-chip primary-soft" id="inspRouteBuildingBtn">Navigate Here</button>` : ""}
      </div>
      <div style="font-size:0.76rem;font-weight:700;color:#64748B;margin-bottom:6px;">KEY ROOMS (${rooms.length})</div>
      <div style="display:flex;flex-direction:column;gap:5px;max-height:140px;overflow-y:auto;">
        ${rooms
          .map(
            (r) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:0.78rem;padding:5px 8px;background:#F8FAFC;border-radius:7px;border:1px solid #E2E8F0;">
            <span><strong>${escapeHtml(r.room_code || "")}</strong> ${escapeHtml(r.name)} <small style="color:#64748B;">(${escapeHtml(r.floor_label)})</small></span>
            <button type="button" class="btn-link" data-route-to="${escapeHtml(r.id)}">Go</button>
          </div>`
          )
          .join("")}
      </div>
    `;
    card.classList.remove("hidden");
    $("#closeInspectorBtn").addEventListener("click", () => card.classList.add("hidden"));
    $("#inspOpenFloorplanBtn").addEventListener("click", () => openBuildingFloorplan(b.id, 0));
    if (defaultTarget) {
      $("#inspRouteBuildingBtn").addEventListener("click", () => {
        $("#routeToSelect").value = defaultTarget;
        switchRail("directions");
        computeAndDisplayRoute($("#routeFromSelect").value, defaultTarget);
      });
    }
  }

  function inspectLocation(locationId) {
    const loc = state.locationsById.get(locationId);
    if (!loc) return;
    state.selectedLocationId = locationId;
    state.selectedBuildingId = loc.building_id || null;
    if (loc.has_coordinates !== false && loc.status !== "Closed" && state.mapFloorFilter !== "all") {
      if (loc.building_id && String(loc.floor) !== state.mapFloorFilter) {
        state.mapFloorFilter = String(loc.floor);
        const flSel = $("#mapFloorFilter");
        if (flSel) flSel.value = state.mapFloorFilter;
      }
    }
    renderVectorMap();
    if (state.leafletMap) {
      syncLeafletOverlay();
      if (loc.has_coordinates !== false) {
        state.leafletMap.setView([loc.lat, loc.lng], Math.max(state.leafletMap.getZoom(), 19));
      }
    }

    const where = loc.building_id ? `${loc.building_name} · ${loc.floor_label}` : "Outdoor Campus";
    const isClosed = loc.status === "Closed";
    const noCoords = loc.has_coordinates === false;
    const disabled = isClosed || noCoords;
    const card = $("#mapInspectorCard");
    card.innerHTML = `
      <div class="card-header-row">
        <div>
          ${loc.room_code ? `<span class="code-badge">${escapeHtml(loc.room_code)}</span>` : ""}
          <span class="status-pill ${statusClass(loc.status)}">${escapeHtml(loc.status)}</span>
        </div>
        <button type="button" class="icon-btn" id="closeInspectorBtn">✕</button>
      </div>
      <h3 style="margin:6px 0 4px;">${escapeHtml(loc.name)}</h3>
      <div style="font-size:0.78rem;color:#2563EB;font-weight:600;margin-bottom:6px;">${escapeHtml(loc.category)} · ${escapeHtml(where)}</div>
      <p class="muted-text" style="margin-bottom:8px;">${escapeHtml(loc.description || "Campus facility at VIT Pune.")}</p>
      <div style="font-size:0.77rem;color:#334155;margin-bottom:10px;">
        <div><strong>Building:</strong> ${escapeHtml(loc.building_name)}</div>
        <div><strong>Floor:</strong> ${escapeHtml(loc.building_id ? loc.floor_label : "Ground / Outdoor")}</div>
        <div><strong>Coordinates:</strong> <code style="font-family:var(--font-mono);">${escapeHtml(formatCoords(loc))}</code></div>
        <div><strong>Department:</strong> ${escapeHtml(loc.department || "General")}</div>
        <div><strong>Hours:</strong> ${escapeHtml(loc.open_hours)}</div>
        <div><strong>Access:</strong> ${loc.is_accessible ? "Step-Free Accessible" : "Stairs Required"}${loc.capacity ? ` · Capacity ${loc.capacity}` : ""}</div>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button type="button" class="btn-primary" id="inspRouteToLocBtn"${disabled ? " disabled" : ""}>Directions Here</button>
        <button type="button" class="btn-chip" id="inspSetStartBtn"${disabled ? " disabled" : ""}>Set as Start</button>
        ${
          !disabled
            ? `<a href="${googleMapsUrl(loc.lat, loc.lng)}" target="_blank" rel="noopener noreferrer" class="gmaps-btn">Open in Google Maps</a>`
            : ""
        }
        <button type="button" class="btn-chip" id="inspSaveLocBtn">☆ Save</button>
        ${loc.building_id ? `<button type="button" class="btn-chip primary-soft" id="inspIndoorLocBtn">Indoor Floorplan</button>` : ""}
      </div>
    `;
    card.classList.remove("hidden");
    $("#closeInspectorBtn").addEventListener("click", () => card.classList.add("hidden"));
    $("#inspRouteToLocBtn").addEventListener("click", () => {
      $("#routeToSelect").value = loc.id;
      switchRail("directions");
      computeAndDisplayRoute($("#routeFromSelect").value, loc.id);
    });
    $("#inspSetStartBtn").addEventListener("click", () => {
      $("#routeFromSelect").value = loc.id;
      switchRail("directions");
      showToast(`Start set to ${loc.name}`);
    });
    $("#inspSaveLocBtn").addEventListener("click", () => savePlaceQuick(loc.id));
    if (loc.building_id) {
      $("#inspIndoorLocBtn").addEventListener("click", () => openBuildingFloorplan(loc.building_id, loc.floor, loc.id));
    }
  }

  async function savePlaceQuick(locationId) {
    try {
      await apiFetch("/api/saved-places", {
        method: "POST",
        body: JSON.stringify({ profile_id: state.profileId, location_id: locationId }),
      });
      showToast("Saved to your Dashboard!");
    } catch (err) {
      showToast(err.message);
    }
  }

  // ---------------- INDOOR FLOORPLAN NAVIGATION VIEW ----------------
  function openBuildingFloorplan(buildingId, floor = 0, roomId = null) {
    state.indoorBuildingId = buildingId;
    state.indoorFloor = Number(floor) || 0;
    state.indoorSelectedRoomId = roomId;
    switchView("indoor");
  }

  function renderIndoorBuildingStrip() {
    $("#indoorBuildingStrip").innerHTML = state.buildings
      .map(
        (b) => `
      <button type="button" class="bldg-strip-btn ${b.id === state.indoorBuildingId ? "active" : ""}" data-indoor-bldg="${escapeHtml(b.id)}">
        <span class="bldg-code-dot" style="background:${escapeHtml(b.color)};"></span>
        <span>${escapeHtml(b.short_name)}</span>
        <span class="code-badge">${escapeHtml(b.code)}</span>
      </button>`
      )
      .join("");
  }

  async function loadIndoorFloorplan(buildingId, floor = 0) {
    state.indoorBuildingId = buildingId;
    state.indoorFloor = floor;
    const data = await apiFetch(`/api/buildings/${encodeURIComponent(buildingId)}/floorplan?floor=${floor}`);
    state.indoorFloorData = data;
    renderIndoorBuildingStrip();
    renderIndoorView(data);
  }

  function applyFloorplanTransform() {
    $("#fpViewport").setAttribute(
      "transform",
      `translate(${state.indoorPanX}, ${state.indoorPanY}) translate(500, 310) scale(${state.indoorZoom}) translate(-500, -310)`
    );
  }

  function renderIndoorView(data) {
    const b = data.building;
    const floor = data.floor;

    // Identify which floors of this building are part of activeRoute
    const routeFloors = new Set(
      (state.activeRoute?.indoor_segments || [])
        .filter((seg) => seg.building_id === b.id)
        .map((seg) => seg.floor)
    );

    $("#floorSwitcher").innerHTML = Array.from({ length: b.floors }, (_, f) => {
      const label = f === 0 ? "Ground (G)" : `Floor ${f}`;
      const onRoute = routeFloors.has(f);
      return `<button type="button" class="floor-btn ${f === floor ? "active" : ""}" data-fp-floor="${f}">
        ${label} ${onRoute ? `<span class="floor-route-dot" title="Active route passes through this floor"></span>` : ""}
      </button>`;
    }).join("");

    // Elevator/stairs status check
    const elevBlocked = (data.vertical_edges || []).some((e) => e.edge_type === "elevator" && e.is_blocked);
    $("#floorMetaBadges").innerHTML = `
      <span class="status-pill ${statusClass(b.status)}">${escapeHtml(b.status)}</span>
      <span class="code-badge">${b.has_elevator ? (elevBlocked ? "Elevator Closed" : "Elevator Operational") : "Ground / Stairs Only"}</span>
    `;

    // Active Indoor Route Banner
    const routeBanner = $("#indoorRouteFloorBanner");
    const matchingSegs = (state.activeRoute?.indoor_segments || []).filter((s) => s.building_id === b.id);
    if (matchingSegs.length) {
      routeBanner.innerHTML = `
        <div><strong>Active Route Inside ${escapeHtml(b.short_name)}:</strong> Jump to route floor:</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${matchingSegs
            .map(
              (seg) =>
                `<button type="button" class="btn-chip ${seg.floor === floor ? "primary-soft" : ""}" data-fp-floor="${seg.floor}">${escapeHtml(seg.floor_label)}</button>`
            )
            .join("")}
        </div>`;
      routeBanner.classList.remove("hidden");
    } else {
      routeBanner.classList.add("hidden");
    }

    // Render Building Info Card & Room List
    $("#indoorBuildingInfoCard").innerHTML = `
      <div class="card-header-row">
        <h3>${escapeHtml(b.short_name)}</h3>
        <span class="code-badge">${escapeHtml(b.code)}</span>
      </div>
      <p class="muted-text" style="margin-bottom:6px;">${escapeHtml(b.description)}</p>
      <div style="font-size:0.76rem;color:#475569;"><strong>Hours:</strong> ${escapeHtml(b.open_hours)}</div>
    `;

    renderIndoorRoomsList();
    renderFloorplanSvg(data);

    if (state.indoorSelectedRoomId) {
      const match = data.rooms.find((r) => r.id === state.indoorSelectedRoomId);
      if (match) showIndoorSelectedRoom(match);
      else $("#indoorSelectedRoomCard").classList.add("hidden");
    } else {
      $("#indoorSelectedRoomCard").classList.add("hidden");
    }
  }

  function renderIndoorRoomsList() {
    if (!state.indoorFloorData) return;
    const filterQ = $("#indoorRoomFilter").value.trim().toLowerCase();
    const rooms = state.indoorFloorData.rooms.filter(
      (r) =>
        !filterQ ||
        r.name.toLowerCase().includes(filterQ) ||
        (r.room_code || "").toLowerCase().includes(filterQ) ||
        (r.aliases || "").toLowerCase().includes(filterQ)
    );
    const list = $("#indoorRoomsList");
    if (!rooms.length) {
      list.innerHTML = `<div class="muted-text">No rooms match filter on this floor.</div>`;
      return;
    }
    list.innerHTML = rooms
      .map(
        (r) => `
      <div class="dir-item" data-fp-select-room="${escapeHtml(r.id)}" style="${r.id === state.indoorSelectedRoomId ? "border-color:#1D4ED8;background:#EFF6FF;" : ""}">
        <div class="dir-item-top">
          <div>
            <div class="dir-item-title">${r.room_code ? `<span class="code-badge">${escapeHtml(r.room_code)}</span> ` : ""}${escapeHtml(r.name)}</div>
            <div class="dir-item-sub">${escapeHtml(r.category)} · ${escapeHtml(r.department || "General")}</div>
          </div>
          <span class="status-pill ${statusClass(r.status)}">${escapeHtml(r.status)}</span>
        </div>
      </div>`
      )
      .join("");
  }

  function showIndoorSelectedRoom(room) {
    state.indoorSelectedRoomId = room.id;
    const isClosed = room.status === "Closed";
    const noCoords = room.has_coordinates === false;
    const disabled = isClosed || noCoords;
    const card = $("#indoorSelectedRoomCard");
    card.innerHTML = `
      <div class="card-header-row">
        <h3>${escapeHtml(room.name)}</h3>
        ${room.room_code ? `<span class="code-badge">${escapeHtml(room.room_code)}</span>` : ""}
      </div>
      <p class="muted-text" style="margin-bottom:8px;">${escapeHtml(room.description || "")}</p>
      <div style="font-size:0.78rem;color:#334155;margin-bottom:10px;">
        <div><strong>Building &amp; Floor:</strong> ${escapeHtml(room.building_name)} · ${escapeHtml(room.floor_label)}</div>
        <div><strong>Coordinates:</strong> <code style="font-family:var(--font-mono);">${escapeHtml(formatCoords(room))}</code></div>
        <div><strong>Category:</strong> ${escapeHtml(room.category)}</div>
        <div><strong>Hours:</strong> ${escapeHtml(room.open_hours)}</div>
        <div><strong>Accessibility:</strong> ${room.is_accessible ? "Step-Free" : "Stairs"}${room.capacity ? ` · Seats ${room.capacity}` : ""}</div>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button type="button" class="btn-primary" id="fpRouteToRoomBtn"${disabled ? " disabled" : ""}>Navigate Here</button>
        <button type="button" class="btn-chip" id="fpSetStartRoomBtn"${disabled ? " disabled" : ""}>Set as Start</button>
        ${
          !disabled
            ? `<a href="${googleMapsUrl(room.lat, room.lng)}" target="_blank" rel="noopener noreferrer" class="gmaps-btn">Open in Google Maps</a>`
            : ""
        }
        <button type="button" class="btn-chip" id="fpSaveRoomBtn">☆ Save</button>
      </div>
    `;
    card.classList.remove("hidden");
    $("#fpRouteToRoomBtn").addEventListener("click", () => {
      $("#routeToSelect").value = room.id;
      computeAndDisplayRoute($("#routeFromSelect").value, room.id);
      showToast(`Route updated to ${room.name}`);
    });
    $("#fpSetStartRoomBtn").addEventListener("click", () => {
      $("#routeFromSelect").value = room.id;
      showToast(`Start set to ${room.name}`);
    });
    $("#fpSaveRoomBtn").addEventListener("click", () => savePlaceQuick(room.id));
    renderFloorplanSvg(state.indoorFloorData);
  }

  function renderFloorplanSvg(data) {
    const baseLayer = $("#fpBaseLayer");
    const roomsLayer = $("#fpRoomsLayer");
    const nodesLayer = $("#fpNodesLayer");
    const routeLayer = $("#fpRouteLayer");

    const b = data.building;
    const hasSideEnt = data.nodes.some((n) => n.node_type === "entrance" && n.indoor_x > 800);
    const hasMainEnt = data.nodes.some((n) => n.node_type === "entrance" && n.indoor_y > 450);

    // 1. Architectural Floor Shell & Corridor Spine
    baseLayer.innerHTML = `
      <rect x="0" y="0" width="1000" height="620" fill="url(#floorGrid)" />
      <rect x="45" y="45" width="910" height="530" rx="16" fill="#F8FAFC" stroke="#334155" stroke-width="4" />
      <!-- Central Corridor Hallway -->
      <rect x="60" y="255" width="880" height="110" rx="8" fill="#E2E8F0" stroke="#CBD5E1" stroke-width="1.5" />
      <line x1="85" y1="310" x2="915" y2="310" stroke="#94A3B8" stroke-width="1.5" stroke-dasharray="8 6" />
      <text x="500" y="303" text-anchor="middle" font-size="11" font-weight="700" fill="#64748B" letter-spacing="2">${escapeHtml(b.short_name.toUpperCase())} — ${escapeHtml(data.floor_label.toUpperCase())} CORRIDOR</text>

      ${
        hasMainEnt
          ? `
        <rect x="435" y="365" width="130" height="190" fill="#E2E8F0" />
        <rect x="445" y="558" width="110" height="22" rx="4" fill="#059669" />
        <text x="500" y="573" text-anchor="middle" font-size="10.5" font-weight="800" fill="#FFFFFF">MAIN ENTRANCE &amp; RAMP</text>`
          : ""
      }
      ${
        hasSideEnt
          ? `
        <rect x="942" y="275" width="22" height="70" rx="4" fill="#0284C7" />
        <text x="953" y="268" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0284C7">SIDE ENTRY</text>`
          : ""
      }
    `;

    // 2. Rooms
    roomsLayer.innerHTML = data.rooms
      .map((r) => {
        const x = r.indoor_x ?? 100;
        const y = r.indoor_y ?? 75;
        const w = r.indoor_w ?? 200;
        const h = r.indoor_h ?? 150;
        const color = CATEGORY_COLORS[r.category] || "#2563EB";
        const isSelected = r.id === state.indoorSelectedRoomId;
        const isDest = state.activeRoute?.to?.location_id === r.id;
        const fill = r.status === "Closed" ? "#FEE2E2" : isSelected || isDest ? "#DBEAFE" : "#FFFFFF";
        const stroke = isDest ? "#DC2626" : isSelected ? "#1D4ED8" : color;

        return `
        <g class="fp-room-group" data-fp-room="${escapeHtml(r.id)}">
          <rect class="fp-room-rect" x="${x}" y="${y}" width="${w}" height="${h}" rx="10" fill="${fill}" stroke="${stroke}" stroke-width="${isSelected || isDest ? 3 : 2}" />
          <rect x="${x}" y="${y}" width="${w}" height="8" rx="4" fill="${color}" />
          ${
            r.room_code
              ? `<text x="${x + 12}" y="${y + 28}" font-family="JetBrains Mono, monospace" font-size="12" font-weight="700" fill="${color}">${escapeHtml(r.room_code)}</text>`
              : ""
          }
          <text x="${x + w / 2}" y="${y + h / 2 + 4}" text-anchor="middle" font-size="13" font-weight="700" fill="#0F172A">${escapeHtml(r.name.length > 26 ? r.name.slice(0, 24) + "…" : r.name)}</text>
          <text x="${x + w / 2}" y="${y + h / 2 + 22}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#64748B">${escapeHtml(r.category)}${r.capacity ? ` · ${r.capacity} seats` : ""}</text>
        </g>`;
      })
      .join("");

    // 3. Stairs, Elevators & Doors
    const stairsBlocked = (data.vertical_edges || []).some((e) => e.edge_type === "stairs" && e.is_blocked);
    const elevBlocked = (data.vertical_edges || []).some((e) => e.edge_type === "elevator" && e.is_blocked);

    nodesLayer.innerHTML = data.nodes
      .map((n) => {
        if (n.indoor_x == null || n.indoor_y == null) return "";
        if (n.node_type === "stairs") {
          const fill = stairsBlocked ? "#DC2626" : "#B45309";
          return `
          <g transform="translate(${n.indoor_x}, ${n.indoor_y})">
            <rect x="-32" y="-22" width="64" height="44" rx="8" fill="#FEF3C7" stroke="${fill}" stroke-width="2" />
            <text y="-2" text-anchor="middle" font-size="10" font-weight="800" fill="${fill}">STAIRS</text>
            <text y="12" text-anchor="middle" font-size="9" font-weight="600" fill="#78350F">${stairsBlocked ? "CLOSED" : "F0–F" + (b.floors - 1)}</text>
          </g>`;
        }
        if (n.node_type === "elevator") {
          const fill = elevBlocked ? "#DC2626" : "#059669";
          return `
          <g transform="translate(${n.indoor_x}, ${n.indoor_y})">
            <rect x="-34" y="-22" width="68" height="44" rx="8" fill="#D1FAE5" stroke="${fill}" stroke-width="2" />
            <text y="-2" text-anchor="middle" font-size="10" font-weight="800" fill="${fill}">ELEVATOR</text>
            <text y="12" text-anchor="middle" font-size="9" font-weight="600" fill="#065F46">${elevBlocked ? "CLOSED" : "Step-Free"}</text>
          </g>`;
        }
        if (n.node_type === "room_door") {
          return `<circle cx="${n.indoor_x}" cy="${n.indoor_y}" r="4.5" fill="#1D4ED8" stroke="#FFFFFF" stroke-width="1.5" />`;
        }
        return "";
      })
      .join("");

    // 4. Indoor Route Path for this Building & Floor
    const seg = (state.activeRoute?.indoor_segments || []).find(
      (s) => s.building_id === b.id && s.floor === data.floor
    );
    if (seg && seg.points.length >= 2) {
      const d = seg.points.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");
      const firstPt = seg.points[0];
      const lastPt = seg.points[seg.points.length - 1];
      routeLayer.innerHTML = `
        <path d="${d}" fill="none" stroke="#1E40AF" stroke-width="10" stroke-linecap="round" stroke-linejoin="round" opacity="0.2" />
        <path d="${d}" fill="none" stroke="#2563EB" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" class="route-path-animated" />
        <circle cx="${firstPt.x}" cy="${firstPt.y}" r="9" fill="#059669" stroke="#FFFFFF" stroke-width="2.5" />
        <circle cx="${lastPt.x}" cy="${lastPt.y}" r="14" fill="#DC2626" opacity="0.25" class="pulse-ring" />
        <circle cx="${lastPt.x}" cy="${lastPt.y}" r="9" fill="#DC2626" stroke="#FFFFFF" stroke-width="2.5" />
      `;
    } else {
      routeLayer.innerHTML = "";
    }

    applyFloorplanTransform();
  }

  // ---------------- STUDENT / INDIVIDUAL DASHBOARD ----------------
  async function loadDashboard() {
    $("#profileSelect").value = state.profileId;
    const data = await apiFetch(`/api/dashboard?profile_id=${encodeURIComponent(state.profileId)}`);
    state.dashboardData = data;
    renderDashboard(data);
  }

  function renderDashboard(data) {
    const st = data.stats;
    $("#dashboardStatsRow").innerHTML = `
      <div class="stat-card">
        <div class="stat-label">Campus Buildings</div>
        <div class="stat-value">${st.buildings}</div>
        <div class="stat-sub">${st.accessible_buildings} step-free accessible</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Mapped Rooms &amp; Labs</div>
        <div class="stat-value">${st.locations}</div>
        <div class="stat-sub">Across all VIT Pune floors</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Saved Quick Spots</div>
        <div class="stat-value">${data.saved_places.length}</div>
        <div class="stat-sub">Profile: ${escapeHtml(data.profile_id)}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Active Campus Notices</div>
        <div class="stat-value">${st.active_notices}</div>
        <div class="stat-sub">${st.blocked_paths ? `${st.blocked_paths} path closure active` : "All walkways open"}</div>
      </div>
    `;

    // Schedule
    const schedList = $("#scheduleList");
    if (!data.schedule.length) {
      schedList.innerHTML = `<div class="muted-text">No classes added yet for this profile. Click "+ Add Class" to build your timetable.</div>`;
    } else {
      schedList.innerHTML = data.schedule
        .map((s) => {
          const loc = s.location;
          const where = loc
            ? `${loc.room_code ? `[${loc.room_code}] ` : ""}${loc.building_name} · ${loc.floor_label}`
            : s.location_id;
          return `
          <div class="sched-item">
            <div>
              <div class="sched-time">${escapeHtml(s.day_of_week)} · ${escapeHtml(s.time_slot)}</div>
              <div class="sched-course">${escapeHtml(s.course_name)}</div>
              <div class="sched-loc">${escapeHtml(where)}</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;">
              <button type="button" class="btn-chip primary-soft" data-dash-nav="${escapeHtml(s.location_id)}">Navigate</button>
              <button type="button" class="icon-btn" data-del-sched="${s.id}" title="Remove class">✕</button>
            </div>
          </div>`;
        })
        .join("");
    }

    // Saved places
    const savedList = $("#savedPlacesList");
    if (!data.saved_places.length) {
      savedList.innerHTML = `<div class="muted-text">No saved places yet. Pick a room or building above to save it.</div>`;
    } else {
      savedList.innerHTML = data.saved_places
        .map((sp) => {
          const loc = sp.location;
          return `
          <div class="saved-item">
            <div>
              <div class="sched-course">${escapeHtml(sp.custom_label || loc?.name || sp.location_id)}</div>
              <div class="sched-loc">${escapeHtml(loc ? `${loc.building_name} · ${loc.floor_label}` : "")}</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;">
              <button type="button" class="btn-chip" data-locate-loc="${escapeHtml(sp.location_id)}">Map</button>
              <button type="button" class="btn-chip primary-soft" data-dash-nav="${escapeHtml(sp.location_id)}">Go</button>
              <button type="button" class="icon-btn" data-del-saved="${sp.id}" title="Remove saved spot">✕</button>
            </div>
          </div>`;
        })
        .join("");
    }

    // Notices
    $("#dashboardNoticesList").innerHTML = data.notices.length
      ? data.notices
          .map(
            (n) => `
          <div class="notice-card">
            <div>
              <div style="display:flex;gap:6px;align-items:center;margin-bottom:3px;">
                <span class="code-badge">${escapeHtml(n.category)}</span>
                <strong style="font-size:0.86rem;">${escapeHtml(n.title)}</strong>
              </div>
              <div class="muted-text">${escapeHtml(n.body)}</div>
            </div>
            ${
              n.location_id
                ? `<button type="button" class="btn-chip primary-soft" data-dash-nav="${escapeHtml(n.location_id)}">Navigate</button>`
                : ""
            }
          </div>`
          )
          .join("")
      : `<div class="muted-text">No active notices right now.</div>`;

    // Recent Routes
    const recentEl = $("#recentRoutesList");
    recentEl.innerHTML = state.recentRoutes.length
      ? state.recentRoutes
          .map(
            (r) => `
          <div class="saved-item">
            <div>
              <div class="sched-course">${escapeHtml(r.fromName)} → ${escapeHtml(r.toName)}</div>
              <div class="sched-loc">${r.distanceM} m ${r.accessible ? "· Step-Free" : ""}</div>
            </div>
            <button type="button" class="btn-chip primary-soft" data-replay-from="${escapeHtml(r.fromId)}" data-replay-to="${escapeHtml(r.toId)}">Replay</button>
          </div>`
          )
          .join("")
      : `<div class="muted-text">Your recently computed campus routes will appear here.</div>`;
  }

  // ---------------- ADMIN CONSOLE ----------------
  async function renderAdminScreen() {
    if (!state.adminAuth) {
      $("#adminLoginView").classList.remove("hidden");
      $("#adminWorkspaceView").classList.add("hidden");
      return;
    }
    $("#adminLoginView").classList.add("hidden");
    $("#adminWorkspaceView").classList.remove("hidden");
    if (state.adminUser?.name) {
      $("#adminWelcomeTitle").textContent = `${state.adminUser.name} — VIT Pune Control Center`;
    }
    await loadAdminOverview();
  }

  async function loadAdminOverview() {
    try {
      const data = await apiFetch("/api/admin/overview");
      state.adminOverview = data;
      renderAdminAnalytics(data);
      renderAdminBuildingsTable();
      renderAdminLocationsTable();
      renderAdminEdgesTable();
      renderAdminNoticesList(data.notices);
    } catch (err) {
      if (err.status === 401) {
        state.adminAuth = false;
        updateAdminNavBadge();
        renderAdminScreen();
      } else {
        showToast(err.message);
      }
    }
  }

  function renderAdminAnalytics(data) {
    const k = data.kpis;
    const accPct = k.total_routes ? Math.round((k.accessible_routes / k.total_routes) * 100) : 0;
    $("#adminKpisGrid").innerHTML = `
      <div class="stat-card"><div class="stat-label">Buildings</div><div class="stat-value">${k.buildings}</div></div>
      <div class="stat-card"><div class="stat-label">Locations &amp; Rooms</div><div class="stat-value">${k.locations}</div></div>
      <div class="stat-card"><div class="stat-label">Total Searches</div><div class="stat-value">${k.total_searches}</div></div>
      <div class="stat-card"><div class="stat-label">Routes Computed</div><div class="stat-value">${k.total_routes}</div><div class="stat-sub">${accPct}% step-free</div></div>
      <div class="stat-card"><div class="stat-label">Blocked Paths</div><div class="stat-value" style="color:${k.blocked_edges ? "#DC2626" : "#059669"};">${k.blocked_edges}</div></div>
      <div class="stat-card"><div class="stat-label">Active Notices</div><div class="stat-value">${k.active_notices}</div></div>
    `;

    const renderBar = (el, rows, labelKey) => {
      if (!rows.length) {
        el.innerHTML = `<div class="muted-text">No telemetry data yet.</div>`;
        return;
      }
      const max = Math.max(...rows.map((r) => r.count), 1);
      el.innerHTML = rows
        .map(
          (r) => `
        <div class="bar-row">
          <span class="bar-label" title="${escapeHtml(r[labelKey])}">${escapeHtml(r[labelKey])}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((r.count / max) * 100)}%;"></div></div>
          <span class="bar-count">${r.count}</span>
        </div>`
        )
        .join("");
    };

    renderBar($("#adminTopSearchesChart"), data.top_searches, "query");
    renderBar($("#adminTopDestinationsChart"), data.top_destinations, "name");

    $("#adminRecentSearchesTable").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Query</th><th>Matched</th><th>Category</th></tr></thead>
        <tbody>
          ${data.recent_searches
            .map(
              (s) => `<tr><td><strong>${escapeHtml(s.query)}</strong></td><td>${escapeHtml(s.selected_name || "—")}</td><td>${escapeHtml(s.category)}</td></tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    $("#adminRecentRoutesTable").innerHTML = `
      <table class="data-table">
        <thead><tr><th>From</th><th>To</th><th>Dist</th><th>Mode</th></tr></thead>
        <tbody>
          ${data.recent_routes
            .map(
              (r) => `<tr><td>${escapeHtml(r.from_name)}</td><td>${escapeHtml(r.to_name)}</td><td>${r.total_distance_m}m</td><td>${r.accessible_only ? "Step-Free" : "Standard"}</td></tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderAdminBuildingsTable() {
    $("#adminBuildingsTable").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Code</th><th>Building</th><th>Status</th><th>Open Hours</th><th>Elevator</th><th>Action</th></tr></thead>
        <tbody>
          ${state.buildings
            .map(
              (b) => `
            <tr data-admin-bldg-row="${escapeHtml(b.id)}">
              <td><span class="code-badge">${escapeHtml(b.code)}</span></td>
              <td><strong>${escapeHtml(b.short_name)}</strong></td>
              <td>
                <select class="select-input compact admin-bldg-status">
                  ${["Open", "Restricted", "Maintenance", "Closed"]
                    .map((st) => `<option ${b.status === st ? "selected" : ""}>${st}</option>`)
                    .join("")}
                </select>
              </td>
              <td><input type="text" class="text-input compact admin-bldg-hours" value="${escapeHtml(b.open_hours)}" /></td>
              <td><input type="checkbox" class="admin-bldg-elev" ${b.has_elevator ? "checked" : ""} /></td>
              <td><button type="button" class="btn-chip primary-soft admin-save-bldg-btn">Save</button></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderAdminLocationsTable() {
    const q = ($("#adminLocSearch").value || "").trim().toLowerCase();
    const filtered = state.locations.filter(
      (l) =>
        !q ||
        l.name.toLowerCase().includes(q) ||
        (l.room_code || "").toLowerCase().includes(q) ||
        (l.building_name || "").toLowerCase().includes(q)
    );
    $("#adminLocCount").textContent = String(filtered.length);
    $("#adminLocationsTable").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Code</th><th>Name</th><th>Building / Floor</th><th>Hours</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>
          ${filtered
            .map(
              (l) => `
            <tr data-admin-loc-row="${escapeHtml(l.id)}">
              <td><span class="code-badge">${escapeHtml(l.room_code || "—")}</span></td>
              <td><strong>${escapeHtml(l.name)}</strong><br><small style="color:#64748B;">${escapeHtml(l.category)}</small></td>
              <td>${escapeHtml(l.building_name)} · ${escapeHtml(l.floor_label)}</td>
              <td><input type="text" class="text-input compact admin-loc-hours" value="${escapeHtml(l.open_hours)}" style="min-width:130px;" /></td>
              <td>
                <select class="select-input compact admin-loc-status">
                  ${["Open", "Maintenance", "Closed"]
                    .map((st) => `<option ${l.status === st ? "selected" : ""}>${st}</option>`)
                    .join("")}
                </select>
              </td>
              <td style="white-space:nowrap;">
                <button type="button" class="btn-chip primary-soft admin-save-loc-btn">Update</button>
                <button type="button" class="btn-chip danger-outline admin-del-loc-btn">Delete</button>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderAdminEdgesTable() {
    if (!state.adminOverview) return;
    const typeFilter = $("#adminEdgeTypeFilter").value;
    const edges = state.adminOverview.edges.filter((e) => typeFilter === "all" || e.edge_type === typeFilter);
    $("#adminEdgesTable").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Type</th><th>Path Segment</th><th>Distance</th><th>Status</th><th>Closure Note</th><th>Action</th></tr></thead>
        <tbody>
          ${edges
            .map(
              (e) => `
            <tr data-edge-row="${e.id}">
              <td><span class="code-badge">${escapeHtml(e.edge_type)}</span></td>
              <td>${escapeHtml(e.from_label)} ↔ ${escapeHtml(e.to_label)}</td>
              <td>${e.distance_m}m</td>
              <td><span class="status-pill ${e.is_blocked ? "closed" : "open"}">${e.is_blocked ? "Blocked" : "Open"}</span></td>
              <td><input type="text" class="text-input compact admin-edge-note" value="${escapeHtml(e.note || "")}" placeholder="Reason..." /></td>
              <td>
                <button type="button" class="btn-chip ${e.is_blocked ? "primary-soft" : "danger-outline"} admin-toggle-edge-btn">
                  ${e.is_blocked ? "Reopen" : "Block"}
                </button>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderAdminNoticesList(notices) {
    $("#adminNoticesList").innerHTML = notices.length
      ? notices
          .map(
            (n) => `
        <div class="notice-card" data-admin-notice="${n.id}">
          <div>
            <div style="display:flex;gap:6px;align-items:center;margin-bottom:3px;">
              <span class="code-badge">${escapeHtml(n.category)}</span>
              <span class="status-pill ${n.active ? "open" : "closed"}">${n.active ? "Active" : "Paused"}</span>
              <strong style="font-size:0.86rem;">${escapeHtml(n.title)}</strong>
            </div>
            <div class="muted-text">${escapeHtml(n.body)}</div>
          </div>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn-chip admin-toggle-notice-btn" data-active="${n.active ? "1" : "0"}">${n.active ? "Pause" : "Activate"}</button>
            <button type="button" class="btn-chip danger-outline admin-del-notice-btn">Delete</button>
          </div>
        </div>`
          )
          .join("")
      : `<div class="muted-text">No notices created yet.</div>`;
  }

  // ---------------- EVENT WIRING ----------------
  function bindEvents() {
    // Top Navigation & Brand
    $("#brandHome").addEventListener("click", () => switchView("explore"));
    $$(".nav-pill").forEach((btn) =>
      btn.addEventListener("click", () => switchView(btn.dataset.view))
    );
    $$(".rail-tab").forEach((btn) =>
      btn.addEventListener("click", () => switchRail(btn.dataset.rail))
    );

    // Notice Ticker
    $("#noticeNextBtn").addEventListener("click", () => {
      state.noticeIdx = (state.noticeIdx + 1) % Math.max(1, state.notices.length);
      renderNoticeBanner();
    });
    $("#noticeDismissBtn").addEventListener("click", () => $("#noticeBar").classList.add("hidden"));
    $("#noticeLocateBtn").addEventListener("click", () => {
      const n = state.notices[state.noticeIdx % state.notices.length];
      if (n?.location_id) {
        switchView("explore");
        inspectLocation(n.location_id);
      }
    });

    // Global Search Shortcut & Dropdown
    const omniInput = $("#globalSearchInput");
    omniInput.addEventListener("input", () => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(handleGlobalSearchInput, 140);
    });
    omniInput.addEventListener("focus", () => {
      if (omniInput.value.trim()) handleGlobalSearchInput();
    });
    $("#clearGlobalSearchBtn").addEventListener("click", () => {
      omniInput.value = "";
      $("#clearGlobalSearchBtn").classList.add("hidden");
      $("#globalSearchDropdown").classList.add("hidden");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        e.preventDefault();
        omniInput.focus();
      } else if (e.key === "Escape") {
        $("#globalSearchDropdown").classList.add("hidden");
      }
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest("#omniboxWrap")) {
        $("#globalSearchDropdown").classList.add("hidden");
      }

      // Global delegated click handlers for Locate / Route / Open Floorplan
      const routeToBtn = e.target.closest("[data-route-to]");
      if (routeToBtn) {
        e.stopPropagation();
        const locId = routeToBtn.dataset.routeTo;
        const q = omniInput.value.trim();
        if (q) logSearchSelection(q, locId);
        $("#globalSearchDropdown").classList.add("hidden");
        $("#routeToSelect").value = locId;
        switchView("explore");
        switchRail("directions");
        computeAndDisplayRoute($("#routeFromSelect").value, locId);
        return;
      }

      const locateBtn = e.target.closest("[data-locate-loc]");
      if (locateBtn) {
        e.stopPropagation();
        const locId = locateBtn.dataset.locateLoc;
        const q = omniInput.value.trim();
        if (q) logSearchSelection(q, locId);
        $("#globalSearchDropdown").classList.add("hidden");
        switchView("explore");
        inspectLocation(locId);
        return;
      }

      const fpBtn = e.target.closest("[data-open-floorplan]");
      if (fpBtn) {
        e.stopPropagation();
        $("#globalSearchDropdown").classList.add("hidden");
        openBuildingFloorplan(fpBtn.dataset.openFloorplan, fpBtn.dataset.floor || 0, fpBtn.dataset.room || null);
        return;
      }

      const omniLoc = e.target.closest("[data-omni-loc]");
      if (omniLoc) {
        const locId = omniLoc.dataset.omniLoc;
        logSearchSelection(omniInput.value.trim(), locId);
        $("#globalSearchDropdown").classList.add("hidden");
        const loc = state.locationsById.get(locId);
        if (loc?.building_id) openBuildingFloorplan(loc.building_id, loc.floor, loc.id);
        else {
          switchView("explore");
          inspectLocation(locId);
        }
        return;
      }

      const omniBldg = e.target.closest("[data-omni-bldg]");
      if (omniBldg) {
        $("#globalSearchDropdown").classList.add("hidden");
        switchView("explore");
        inspectBuilding(omniBldg.dataset.omniBldg);
      }
    });

    // Route Planner Actions
    $("#computeRouteBtn").addEventListener("click", () => {
      computeAndDisplayRoute($("#routeFromSelect").value, $("#routeToSelect").value);
    });
    $("#accessibleRouteToggle").addEventListener("change", () => {
      if (state.activeRoute) {
        computeAndDisplayRoute($("#routeFromSelect").value, $("#routeToSelect").value);
      }
    });
    $("#swapEndpointsBtn").addEventListener("click", () => {
      const a = $("#routeFromSelect").value;
      const b = $("#routeToSelect").value;
      $("#routeFromSelect").value = b;
      $("#routeToSelect").value = a;
      if (state.activeRoute) computeAndDisplayRoute(b, a);
    });
    $("#clearRouteBtn").addEventListener("click", clearActiveRoute);

    $("#useGpsBtn").addEventListener("click", () => {
      if (!navigator.geolocation) {
        showToast("Browser GPS unavailable — starting from Main Gate.");
        $("#routeFromSelect").value = "loc-main-gate";
        return;
      }
      showToast("Locating live GPS position...");
      navigator.geolocation.getCurrentPosition(
        async (pos) => {
          try {
            const gLat = pos.coords.latitude;
            const gLng = pos.coords.longitude;
            const snap = await apiFetch("/api/locate", {
              method: "POST",
              body: JSON.stringify({ lat: gLat, lng: gLng }),
            });
            state.liveGpsCoords = { lat: gLat, lng: gLng };
            state.liveGpsSnapNodeId = snap.nearest_node?.id || "out-gate-main";
            populateLocationSelects();
            $("#routeFromSelect").value = "__live_gps__";
            if (state.leafletMap) {
              syncLeafletOverlay();
              if (snap.on_campus) state.leafletMap.panTo([gLat, gLng]);
            }
            if (snap.on_campus && snap.nearest_node) {
              showToast(`Live GPS snapped near ${snap.nearest_node.label} (${snap.distance_m}m away)`);
            } else {
              showToast(`Live GPS captured (${Math.round((snap.distance_m || 0) / 1000)} km from campus) — route will enter via Main Gate.`);
            }
            if ($("#routeToSelect").value) {
              computeAndDisplayRoute("__live_gps__", $("#routeToSelect").value);
            }
          } catch (err) {
            showToast(err.message);
          }
        },
        () => {
          $("#routeFromSelect").value = "loc-main-gate";
          showToast("Location permission denied — set start to Main Gate.");
        },
        { enableHighAccuracy: true, timeout: 7000 }
      );
    });

    // Quick Nearest Buttons (Explore + Dashboard)
    $$(".quick-nearest-btn, .dash-nearest-btn").forEach((btn) =>
      btn.addEventListener("click", () => findNearestCategory(btn.dataset.category))
    );

    $("#popularSpotsGrid").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-quick-dest]");
      if (!btn) return;
      $("#routeToSelect").value = btn.dataset.quickDest;
      computeAndDisplayRoute($("#routeFromSelect").value, btn.dataset.quickDest);
    });

    // Step click highlight
    $("#routeStepsList").addEventListener("click", (e) => {
      const item = e.target.closest("[data-step-idx]");
      if (!item || !state.activeRoute) return;
      const step = state.activeRoute.steps[Number(item.dataset.stepIdx)];
      if (!step) return;
      state.highlightedStepNodeIds = new Set(step.node_ids || []);
      renderVectorMap();
      if (step.building_id) {
        showToast(`Step ${step.index}: ${step.title} (open Indoor Floorplan to inspect floor ${step.floor})`);
      }
    });

    // Directory Rail Filters
    $("#dirSearchInput").addEventListener("input", () => renderDirectoryList());
    $("#dirBuildingFilter").addEventListener("change", () => renderDirectoryList());
    if ($("#dirFloorFilter")) {
      $("#dirFloorFilter").addEventListener("change", () => renderDirectoryList());
    }
    $("#dirAccessibleFilter").addEventListener("change", () => renderDirectoryList());

    // Map Building / Floor Filters
    if ($("#mapBuildingFilter")) {
      $("#mapBuildingFilter").addEventListener("change", (e) => {
        state.mapBuildingFilter = e.target.value;
        if (state.leafletMap) {
          syncLeafletOverlay();
          if (state.mapBuildingFilter && state.mapBuildingFilter !== "__outdoor__") {
            const b = state.buildingsById.get(state.mapBuildingFilter);
            if (b) state.leafletMap.setView([b.lat, b.lng], 19);
          } else {
            state.leafletMap.setView([CAMPUS_CENTER.lat, CAMPUS_CENTER.lng], 18);
          }
        }
      });
    }
    if ($("#mapFloorFilter")) {
      $("#mapFloorFilter").addEventListener("change", (e) => {
        state.mapFloorFilter = e.target.value;
        if (state.leafletMap) syncLeafletOverlay();
      });
    }
    $("#dirCategoryChips").addEventListener("click", (e) => {
      const chip = e.target.closest("[data-cat]");
      if (!chip) return;
      state.activeCategory = chip.dataset.cat;
      $$(".cat-chip").forEach((c) => c.classList.toggle("active", c.dataset.cat === state.activeCategory));
      renderDirectoryList();
      renderVectorMap();
    });

    $("#buildingsRailList").addEventListener("click", (e) => {
      const focusBtn = e.target.closest("[data-focus-bldg]");
      if (focusBtn) {
        e.stopPropagation();
        inspectBuilding(focusBtn.dataset.focusBldg);
        return;
      }
      const card = e.target.closest("[data-select-bldg]");
      if (card) inspectBuilding(card.dataset.selectBldg);
    });

    // Vector Map Interactions
    $("#campusSvg").addEventListener("click", (e) => {
      const bldgEl = e.target.closest("[data-map-bldg]");
      if (bldgEl) {
        inspectBuilding(bldgEl.dataset.mapBldg);
        return;
      }
      const locEl = e.target.closest("[data-map-loc]");
      if (locEl) {
        inspectLocation(locEl.dataset.mapLoc);
      }
    });

    $$(".layer-btn").forEach((btn) =>
      btn.addEventListener("click", () => setMapLayer(btn.dataset.mapLayer))
    );
    $("#toggleWalkwaysBtn").addEventListener("click", (e) => {
      state.showWalkways = !state.showWalkways;
      e.target.classList.toggle("active", state.showWalkways);
      renderVectorMap();
      if (state.leafletMap) syncLeafletOverlay();
    });
    $("#toggleLabelsBtn").addEventListener("click", (e) => {
      state.showLabels = !state.showLabels;
      e.target.classList.toggle("active", state.showLabels);
      renderVectorMap();
      if (state.leafletMap) syncLeafletOverlay();
    });
    $("#mapZoomInBtn").addEventListener("click", () => {
      if (state.leafletMap && state.mapLayer !== "vector") state.leafletMap.zoomIn();
      else {
        state.mapZoom = Math.min(3.5, +(state.mapZoom * 1.25).toFixed(2));
        applyVectorTransform();
      }
    });
    $("#mapZoomOutBtn").addEventListener("click", () => {
      if (state.leafletMap && state.mapLayer !== "vector") state.leafletMap.zoomOut();
      else {
        state.mapZoom = Math.max(0.7, +(state.mapZoom / 1.25).toFixed(2));
        applyVectorTransform();
      }
    });
    $("#fitCampusBtn").addEventListener("click", () => {
      if (state.leafletMap && state.mapLayer !== "vector") {
        state.leafletMap.setView([CAMPUS_CENTER.lat, CAMPUS_CENTER.lng], 18);
      } else {
        state.mapZoom = 1;
        state.mapPanX = 0;
        state.mapPanY = 0;
        applyVectorTransform();
      }
    });

    // Pan & Wheel Zoom on Vector Map
    const vecWrap = $("#vectorMapContainer");
    let mapDragging = false;
    let mapDragStart = { x: 0, y: 0 };
    vecWrap.addEventListener("mousedown", (e) => {
      if (e.target.closest("[data-map-bldg], [data-map-loc]")) return;
      mapDragging = true;
      mapDragStart = { x: e.clientX - state.mapPanX, y: e.clientY - state.mapPanY };
    });
    window.addEventListener("mousemove", (e) => {
      if (!mapDragging) return;
      state.mapPanX = e.clientX - mapDragStart.x;
      state.mapPanY = e.clientY - mapDragStart.y;
      applyVectorTransform();
    });
    window.addEventListener("mouseup", () => {
      mapDragging = false;
    });
    vecWrap.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.12 : 0.89;
        state.mapZoom = Math.max(0.7, Math.min(3.5, +(state.mapZoom * factor).toFixed(2)));
        applyVectorTransform();
      },
      { passive: false }
    );

    // Indoor Floorplan Controls
    $("#indoorBuildingStrip").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-indoor-bldg]");
      if (!btn) return;
      state.indoorSelectedRoomId = null;
      loadIndoorFloorplan(btn.dataset.indoorBldg, 0);
    });
    document.addEventListener("click", (e) => {
      const flBtn = e.target.closest("[data-fp-floor]");
      if (flBtn && state.activeView === "indoor") {
        loadIndoorFloorplan(state.indoorBuildingId, Number(flBtn.dataset.fpFloor));
      }
    });
    $("#indoorRoomFilter").addEventListener("input", renderIndoorRoomsList);
    $("#indoorRoomsList").addEventListener("click", (e) => {
      const card = e.target.closest("[data-fp-select-room]");
      if (!card || !state.indoorFloorData) return;
      const room = state.indoorFloorData.rooms.find((r) => r.id === card.dataset.fpSelectRoom);
      if (room) showIndoorSelectedRoom(room);
    });
    $("#floorplanSvg").addEventListener("click", (e) => {
      const roomEl = e.target.closest("[data-fp-room]");
      if (!roomEl || !state.indoorFloorData) return;
      const room = state.indoorFloorData.rooms.find((r) => r.id === roomEl.dataset.fpRoom);
      if (room) showIndoorSelectedRoom(room);
    });
    $("#fpZoomInBtn").addEventListener("click", () => {
      state.indoorZoom = Math.min(2.6, +(state.indoorZoom * 1.2).toFixed(2));
      applyFloorplanTransform();
    });
    $("#fpZoomOutBtn").addEventListener("click", () => {
      state.indoorZoom = Math.max(0.75, +(state.indoorZoom / 1.2).toFixed(2));
      applyFloorplanTransform();
    });
    $("#fpResetBtn").addEventListener("click", () => {
      state.indoorZoom = 1;
      state.indoorPanX = 0;
      state.indoorPanY = 0;
      applyFloorplanTransform();
    });

    const fpWrap = $("#floorplanCanvasWrap");
    let fpDragging = false;
    let fpDragStart = { x: 0, y: 0 };
    fpWrap.addEventListener("mousedown", (e) => {
      if (e.target.closest("[data-fp-room]")) return;
      fpDragging = true;
      fpDragStart = { x: e.clientX - state.indoorPanX, y: e.clientY - state.indoorPanY };
    });
    window.addEventListener("mousemove", (e) => {
      if (!fpDragging) return;
      state.indoorPanX = e.clientX - fpDragStart.x;
      state.indoorPanY = e.clientY - fpDragStart.y;
      applyFloorplanTransform();
    });
    window.addEventListener("mouseup", () => {
      fpDragging = false;
    });
    fpWrap.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.12 : 0.89;
        state.indoorZoom = Math.max(0.75, Math.min(2.6, +(state.indoorZoom * factor).toFixed(2)));
        applyFloorplanTransform();
      },
      { passive: false }
    );

    // Dashboard Interactions
    $("#profileSelect").addEventListener("change", (e) => {
      state.profileId = e.target.value;
      localStorage.setItem("campusfind_profile", state.profileId);
      loadDashboard();
    });
    $("#toggleAddClassBtn").addEventListener("click", () => {
      $("#addClassForm").classList.toggle("hidden");
    });
    $("#addClassForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/schedule", {
          method: "POST",
          body: JSON.stringify({
            profile_id: state.profileId,
            day_of_week: "Today",
            time_slot: $("#schedTimeInput").value.trim(),
            course_name: $("#schedCourseInput").value.trim(),
            location_id: $("#schedLocationSelect").value,
          }),
        });
        $("#schedTimeInput").value = "";
        $("#schedCourseInput").value = "";
        $("#addClassForm").classList.add("hidden");
        showToast("Class added to schedule");
        loadDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#addSavedPlaceForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/saved-places", {
          method: "POST",
          body: JSON.stringify({
            profile_id: state.profileId,
            location_id: $("#savedPlaceSelect").value,
            custom_label: $("#savedPlaceLabelInput").value.trim(),
          }),
        });
        $("#savedPlaceLabelInput").value = "";
        showToast("Saved spot added");
        loadDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#view-dashboard").addEventListener("click", async (e) => {
      const navBtn = e.target.closest("[data-dash-nav]");
      if (navBtn) {
        const dest = navBtn.dataset.dashNav;
        $("#routeToSelect").value = dest;
        switchView("explore");
        switchRail("directions");
        computeAndDisplayRoute($("#routeFromSelect").value, dest);
        return;
      }
      const utilLocBtn = e.target.closest("[data-loc]");
      if (utilLocBtn) {
        const dest = utilLocBtn.dataset.loc;
        $("#routeToSelect").value = dest;
        switchView("explore");
        switchRail("directions");
        computeAndDisplayRoute($("#routeFromSelect").value, dest);
        return;
      }
      const delSched = e.target.closest("[data-del-sched]");
      if (delSched) {
        await apiFetch(`/api/schedule/${delSched.dataset.delSched}`, { method: "DELETE" });
        loadDashboard();
        return;
      }
      const delSaved = e.target.closest("[data-del-saved]");
      if (delSaved) {
        await apiFetch(`/api/saved-places/${delSaved.dataset.delSaved}`, { method: "DELETE" });
        loadDashboard();
        return;
      }
      const replay = e.target.closest("[data-replay-from]");
      if (replay) {
        switchView("explore");
        switchRail("directions");
        computeAndDisplayRoute(replay.dataset.replayFrom, replay.dataset.replayTo);
      }
    });

    // Admin Interactions
    $("#adminLoginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = $("#adminLoginError");
      errEl.classList.add("hidden");
      try {
        const res = await apiFetch("/api/admin/login", {
          method: "POST",
          body: JSON.stringify({
            email: $("#adminEmailInput").value.trim(),
            password: $("#adminPasswordInput").value,
          }),
        });
        state.adminAuth = true;
        state.adminUser = res.admin;
        updateAdminNavBadge();
        showToast("Signed in to Admin Console");
        renderAdminScreen();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    });

    $("#adminLogoutBtn").addEventListener("click", async () => {
      await apiFetch("/api/admin/logout", { method: "POST" });
      state.adminAuth = false;
      state.adminUser = null;
      updateAdminNavBadge();
      renderAdminScreen();
      showToast("Signed out");
    });

    $("#adminRefreshBtn").addEventListener("click", async () => {
      await loadBootstrap();
      await loadAdminOverview();
      showToast("Admin data refreshed");
    });

    $("#adminResetDemoBtn").addEventListener("click", async () => {
      if (!confirm("Restore default VIT Pune Campusfind demo buildings, rooms, notices, and telemetry?")) return;
      await apiFetch("/api/admin/reset-demo", { method: "POST" });
      await loadBootstrap();
      await loadAdminOverview();
      showToast("Default demo dataset restored");
    });

    $$(".admin-subtab").forEach((btn) =>
      btn.addEventListener("click", () => {
        state.activeAdminTab = btn.dataset.adminTab;
        $$(".admin-subtab").forEach((b) => b.classList.toggle("active", b.dataset.adminTab === state.activeAdminTab));
        $$(".admin-tab-pane").forEach((p) => p.classList.toggle("active", p.id === `admin-tab-${state.activeAdminTab}`));
      })
    );

    $("#adminLocSearch").addEventListener("input", renderAdminLocationsTable);
    $("#adminEdgeTypeFilter").addEventListener("change", renderAdminEdgesTable);

    $("#newLocBuilding").addEventListener("change", (e) => {
      const b = state.buildingsById.get(e.target.value);
      const flInput = $("#newLocFloor");
      if (!b) {
        flInput.value = 0;
        flInput.max = 0;
      } else {
        flInput.max = Math.max(0, b.floors - 1);
        if (Number(flInput.value) > b.floors - 1) flInput.value = 0;
      }
    });

    $("#adminCreateLocationForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/admin/locations", {
          method: "POST",
          body: JSON.stringify({
            name: $("#newLocName").value.trim(),
            room_code: $("#newLocCode").value.trim(),
            building_id: $("#newLocBuilding").value || null,
            floor: Number($("#newLocFloor").value || 0),
            category: $("#newLocCategory").value,
            department: $("#newLocDept").value.trim(),
            aliases: $("#newLocAliases").value.trim(),
            description: $("#newLocDesc").value.trim(),
            is_accessible: $("#newLocAccessible").checked,
          }),
        });
        e.target.reset();
        $("#newLocAccessible").checked = true;
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Location created and connected to campus graph");
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#adminCreateNoticeForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/admin/notices", {
          method: "POST",
          body: JSON.stringify({
            title: $("#newNoticeTitle").value.trim(),
            category: $("#newNoticeCategory").value,
            location_id: $("#newNoticeLocation").value || null,
            body: $("#newNoticeBody").value.trim(),
          }),
        });
        e.target.reset();
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Campus notice published");
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#adminWorkspaceView").addEventListener("click", async (e) => {
      const saveBldgBtn = e.target.closest(".admin-save-bldg-btn");
      if (saveBldgBtn) {
        const row = saveBldgBtn.closest("[data-admin-bldg-row]");
        await apiFetch(`/api/admin/buildings/${encodeURIComponent(row.dataset.adminBldgRow)}`, {
          method: "PATCH",
          body: JSON.stringify({
            status: row.querySelector(".admin-bldg-status").value,
            open_hours: row.querySelector(".admin-bldg-hours").value,
            has_elevator: row.querySelector(".admin-bldg-elev").checked,
          }),
        });
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Building updated");
        return;
      }

      const saveLocBtn = e.target.closest(".admin-save-loc-btn");
      if (saveLocBtn) {
        const row = saveLocBtn.closest("[data-admin-loc-row]");
        await apiFetch(`/api/admin/locations/${encodeURIComponent(row.dataset.adminLocRow)}`, {
          method: "PATCH",
          body: JSON.stringify({
            status: row.querySelector(".admin-loc-status").value,
            open_hours: row.querySelector(".admin-loc-hours").value,
          }),
        });
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Location status & hours updated");
        return;
      }

      const delLocBtn = e.target.closest(".admin-del-loc-btn");
      if (delLocBtn) {
        const row = delLocBtn.closest("[data-admin-loc-row]");
        if (!confirm("Delete this location from Campusfind?")) return;
        await apiFetch(`/api/admin/locations/${encodeURIComponent(row.dataset.adminLocRow)}`, {
          method: "DELETE",
        });
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Location deleted");
        return;
      }

      const toggleEdgeBtn = e.target.closest(".admin-toggle-edge-btn");
      if (toggleEdgeBtn) {
        const row = toggleEdgeBtn.closest("[data-edge-row]");
        await apiFetch(`/api/admin/edges/${row.dataset.edgeRow}/toggle`, {
          method: "POST",
          body: JSON.stringify({ note: row.querySelector(".admin-edge-note").value }),
        });
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Path status updated on live map");
        return;
      }

      const toggleNoticeBtn = e.target.closest(".admin-toggle-notice-btn");
      if (toggleNoticeBtn) {
        const card = toggleNoticeBtn.closest("[data-admin-notice]");
        const currentlyActive = toggleNoticeBtn.dataset.active === "1";
        await apiFetch(`/api/admin/notices/${card.dataset.adminNotice}`, {
          method: "PATCH",
          body: JSON.stringify({ active: !currentlyActive }),
        });
        await loadBootstrap();
        await loadAdminOverview();
        return;
      }

      const delNoticeBtn = e.target.closest(".admin-del-notice-btn");
      if (delNoticeBtn) {
        const card = delNoticeBtn.closest("[data-admin-notice]");
        await apiFetch(`/api/admin/notices/${card.dataset.adminNotice}`, { method: "DELETE" });
        await loadBootstrap();
        await loadAdminOverview();
        showToast("Notice deleted");
      }
    });
  }

  // ---------------- INITIALIZATION ----------------
  async function init() {
    bindEvents();
    try {
      await loadBootstrap();
      await setMapLayer(state.mapLayer);
    } catch (err) {
      showToast("Failed to load campus data: " + err.message, 5000);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
