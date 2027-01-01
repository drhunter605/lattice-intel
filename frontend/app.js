/* LATTICE console — client-side state and rendering */
(() => {
  'use strict';

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const FILTER_DEFAULTS = {
    leads: { q: '', time: 'all', source: 'all', category: 'all', minScore: 0, sort: 'score-desc', open: false },
    events: { q: '', time: 'all', source: 'all', category: 'all', minScore: 0, sort: 'time-desc', open: false },
    targets: { q: '', time: 'all', source: 'all', category: 'all', minScore: 0, sort: 'default', open: false },
  };

  const state = {
    mode: 'live',
    view: 'cop',
    data: null,
    selectedId: null,
    selectedAreaId: null,
    detailMode: 'alert',
    pinnedEventId: null,
    regions: [],
    primaryRegionId: null,
    loading: true,
    collectRunning: false,
    collectProgress: '',
    alertFeedback: {},
    brief: null,
    briefMode: null,
    briefLoading: false,
    briefError: null,
    tradecraft: null,
    tradecraftMode: null,
    tradecraftLoading: false,
    tradecraftError: null,
    tcEntityId: null,
    tcClaimId: null,
    hub: null,
    hubMode: null,
    hubLoading: false,
    hubError: null,
    hubBusy: false,
    part4: null,
    part4Mode: null,
    part4Loading: false,
    part4Error: null,
    part5: null,
    part5Mode: null,
    part5Loading: false,
    part5Error: null,
    part6: null,
    part6Mode: null,
    part6Loading: false,
    part6Error: null,
    part7: null,
    part7Mode: null,
    part7Loading: false,
    part7Error: null,
    part8: null,
    part8Mode: null,
    part8Loading: false,
    part8Error: null,
    part9: null,
    part9Mode: null,
    part9Loading: false,
    part9Error: null,
    layers: { alerts: true, aoi: true, places: true },
    sourcesOn: {},
    anomalyFilter: 'all',
    filters: {
      leads: { ...FILTER_DEFAULTS.leads },
      events: { ...FILTER_DEFAULTS.events },
      targets: { ...FILTER_DEFAULTS.targets },
    },
    signalLimit: 5,
    nearby: null,
    exposureCache: {},
    layerPanelOpen: false,
    toastTimer: null,
  };

  let map = null;
  let mapGroups = null;
  let initialFitDone = false;

  const ICON_PIN = '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.6a4.3 4.3 0 0 0-4.3 4.3c0 3.2 4.3 8.4 4.3 8.4s4.3-5.2 4.3-8.4A4.3 4.3 0 0 0 8 1.6Zm0 6a1.7 1.7 0 1 1 0-3.4 1.7 1.7 0 0 1 0 3.4Z"/></svg>';
  const ICON_EXT = '<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6.2 3.2h6.6v6.6M12.6 3.4 5.4 10.6M10.8 9.2v3.6H3.2V5.2h3.6" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const ICON_CLOCK = '<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="5.6" stroke="currentColor" stroke-width="1.2"/><path d="M8 4.7V8l2.2 1.4" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/></svg>';
  const ICON_RADAR = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="7.5" stroke="currentColor" stroke-width="1.2" stroke-dasharray="2 3"/><circle cx="12" cy="12" r="2" fill="currentColor"/><path d="M12 2.8v4M12 17.2v4M2.8 12h4M17.2 12h4" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/></svg>';

  // ---------- utilities ----------
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  }

  function safeUrl(value) {
    try {
      const url = new URL(String(value || ''), window.location.origin);
      if (url.protocol === 'http:' || url.protocol === 'https:') return esc(url.href);
    } catch (_) { /* fall through */ }
    return '#';
  }

  function pad2(value) { return String(value).padStart(2, '0'); }
  function parseDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? new Date() : date;
  }
  function fmtClock(iso) {
    const d = parseDate(iso);
    return `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())} UTC`;
  }
  function fmtDayTime(iso) {
    const d = parseDate(iso);
    return `${pad2(d.getUTCDate())} ${MONTHS[d.getUTCMonth()]} · ${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())} UTC`;
  }
  function fmtWindow(startIso, endIso) {
    const a = parseDate(startIso), b = parseDate(endIso);
    const sameDay = a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCMonth() === b.getUTCMonth() && a.getUTCDate() === b.getUTCDate();
    if (sameDay) {
      return `${pad2(a.getUTCDate())} ${MONTHS[a.getUTCMonth()]} · ${pad2(a.getUTCHours())}:${pad2(a.getUTCMinutes())}–${pad2(b.getUTCHours())}:${pad2(b.getUTCMinutes())} UTC`;
    }
    return `${pad2(a.getUTCDate())} ${MONTHS[a.getUTCMonth()]} ${pad2(a.getUTCHours())}:${pad2(a.getUTCMinutes())} → ${pad2(b.getUTCDate())} ${MONTHS[b.getUTCMonth()]} ${pad2(b.getUTCHours())}:${pad2(b.getUTCMinutes())} UTC`;
  }
  function humanizeAge(seconds) {
    seconds = Math.max(0, Math.floor(Number(seconds) || 0));
    if (seconds < 60) return 'just now';
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m old`;
    const hours = Math.floor(minutes / 60), mins = minutes % 60;
    if (hours < 24) return mins ? `${hours}h ${pad2(mins)}m old` : `${hours}h old`;
    const days = Math.floor(hours / 24), rem = hours % 24;
    return rem ? `${days}d ${rem}h old` : `${days}d old`;
  }
  function shortAge(seconds) {
    seconds = Math.max(0, Math.floor(Number(seconds) || 0));
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h`;
    return `${Math.floor(hours / 24)}d`;
  }
  function fmtCoord(lat, lon) {
    if (lat == null || lon == null) return '';
    return `${Math.abs(lat).toFixed(2)}°${lat >= 0 ? 'N' : 'S'} ${Math.abs(lon).toFixed(2)}°${lon >= 0 ? 'E' : 'W'}`;
  }
  function distanceKm(lat1, lon1, lat2, lon2) {
    const toRad = (value) => (value * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a = Math.sin(dLat / 2) ** 2
      + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }
  function catColor(category) {
    return state.data?.category_meta?.[category]?.color || '#a7b4b0';
  }
  function catLabel(category) {
    return state.data?.category_meta?.[category]?.label || category || 'Signal';
  }
  function catShape(category) {
    return {
      thermal: 'diamond',
      seismic: 'triangle',
      news: 'square',
      outage: 'cross',
      maritime: 'hexagon',
      air: 'plane',
      other: 'circle',
    }[category] || 'circle';
  }
  function shortSourceName(name) {
    const n = String(name || '');
    if (n.startsWith('NASA FIRMS')) return 'FIRMS';
    if (n.startsWith('GDELT')) return 'GDELT';
    if (n.includes('IODA')) return 'IODA';
    if (n.startsWith('USGS')) return 'USGS';
    if (n.includes('Cloudflare')) return 'CF Radar';
    if (n.startsWith('adsb.fi')) return 'adsb.fi';
    if (n.startsWith('adsb.lol')) return 'adsb.lol';
    if (n.startsWith('OpenSky')) return 'OpenSky';
    if (n.startsWith('CelesTrak')) return 'CelesTrak';
    if (n.startsWith('Copernicus')) return 'Copernicus';
    if (n.startsWith('ACLED')) return 'ACLED/UCDP';
    return n.slice(0, 12);
  }
  function categoryLetter(category) {
    return { thermal: 'T', seismic: 'S', news: 'W', outage: 'O', maritime: 'M', air: 'A' }[category] || '•';
  }
  function tierChip(tier) {
    return tier === 'multi-source'
      ? '<span class="tier-chip multi-source"><i></i>Multi-source</span>'
      : '<span class="tier-chip unconfirmed">Unconfirmed</span>';
  }
  function allAlerts() {
    return state.data ? [...state.data.alerts, ...state.data.signals] : [];
  }
  function getSelected() {
    return allAlerts().find((alert) => alert.id === state.selectedId) || null;
  }
  function clearSelection() {
    state.selectedId = null;
    state.selectedAreaId = null;
    state.nearby = null;
    state.pinnedEventId = null;
    state.detailMode = 'alert';
  }
  function regionAreas() {
    return (state.regions || []).filter((region) =>
      region && region.enabled !== false && region.kind !== 'global_watch'
      && Array.isArray(region.polygon) && region.polygon.length >= 3
    );
  }
  function fallbackArea() {
    const pir = state.data && state.data.pir;
    if (!pir || !Array.isArray(pir.polygon) || !pir.polygon.length) return null;
    return {
      id: state.primaryRegionId || 'hormuz',
      pir_id: pir.id,
      name: pir.name,
      aoi_name: pir.aoi_name || pir.name,
      kind: 'hot_zone',
      polygon: pir.polygon,
      bbox: pir.bbox,
      center: pir.center,
      places: pir.places || [],
      question: pir.question,
      intent: pir.intent,
      local_gaps: pir.local_gaps || [],
    };
  }
  function getArea(areaId) {
    const match = regionAreas().find((region) => region.id === areaId);
    if (match) return match;
    if (areaId === 'global_watch') {
      const globalWatch = (state.regions || []).find((region) => region && region.id === 'global_watch' && region.kind === 'global_watch');
      if (globalWatch) return globalWatch;
    }
    const fallback = fallbackArea();
    return fallback && fallback.id === areaId ? fallback : null;
  }
  function primaryArea() {
    return getArea(state.primaryRegionId)
      || regionAreas().find((region) => region.kind === 'hot_zone')
      || regionAreas()[0]
      || fallbackArea();
  }
  function pointInPolygon(lat, lon, polygon) {
    let inside = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const yi = Number(polygon[i][0]), xi = Number(polygon[i][1]);
      const yj = Number(polygon[j][0]), xj = Number(polygon[j][1]);
      const crosses = ((yi > lat) !== (yj > lat))
        && (lon < ((xj - xi) * (lat - yi)) / ((yj - yi) || 1e-12) + xi);
      if (crosses) inside = !inside;
    }
    return inside;
  }
  function pointInAreaBox(lat, lon, area) {
    const b = area && area.bbox;
    if (!b) return false;
    return lat >= Number(b.south) && lat <= Number(b.north)
      && lon >= Number(b.west) && lon <= Number(b.east);
  }
  function areaForPoint(lat, lon) {
    if (lat == null || lon == null) return null;
    const y = Number(lat), x = Number(lon);
    if (!Number.isFinite(y) || !Number.isFinite(x) || y < -90 || y > 90 || x < -180 || x > 180) return null;
    const areas = regionAreas();
    return areas.find((area) => pointInPolygon(y, x, area.polygon))
      || areas.find((area) => pointInAreaBox(y, x, area))
      || null;
  }
  function areaForAlert(alert) {
    if (!alert) return null;
    const explicit = getArea(alert.region_id || alert.area_id);
    if (explicit) return explicit;
    if (alert.lat == null || alert.lon == null) return primaryArea();
    return areaForPoint(alert.lat, alert.lon) || getArea('global_watch');
  }
  function pointMatchesArea(lat, lon, area) {
    if (!area) return true;
    const found = areaForPoint(lat, lon);
    if (area.kind === 'global_watch') return !found;
    return Boolean(found && found.id === area.id);
  }
  function areaLabel(area) {
    if (!area) return '';
    return area.kind === 'calibration'
      ? (area.name || area.aoi_name || '')
      : (area.aoi_name || area.name || '');
  }
  function nearestPlace(lat, lon, area) {
    if (lat == null || lon == null || !area) return null;
    let best = null, bestKm = Infinity;
    (area.places || []).forEach((place) => {
      const km = distanceKm(Number(lat), Number(lon), Number(place.lat), Number(place.lon));
      if (Number.isFinite(km) && km < bestKm) { bestKm = km; best = { name: place.name, km }; }
    });
    return best;
  }
  function currentArea() {
    return getArea(state.selectedAreaId) || primaryArea();
  }
  function areaIncidents(area) {
    if (!area) return [];
    return visibleAlerts().filter((alert) => {
      const found = areaForAlert(alert);
      return found && found.id === area.id;
    });
  }
  function areaRawCount(area) {
    if (!area || !state.data) return 0;
    return visibleEvents().filter((event) =>
      event.location_precision === 'point' && event.lat != null && event.lon != null
      && pointMatchesArea(event.lat, event.lon, area)
    ).length;
  }

  // ---------- data source filters ----------
  function sourceOn(sourceId) {
    return state.sourcesOn[sourceId] !== false;
  }
  function alertSourceIds(alert) {
    const ids = new Set();
    (alert.events || []).forEach((event) => { if (event.source) ids.add(event.source); });
    (alert.sources || []).forEach((id) => { if (id) ids.add(id); });
    return Array.from(ids);
  }
  function alertVisibleBySource(alert) {
    const ids = alertSourceIds(alert);
    if (!ids.length) return true;
    return ids.some((id) => sourceOn(id));
  }
  function visibleEvents() {
    return ((state.data && state.data.events) || []).filter((event) => sourceOn(event.source));
  }
  function visibleAlerts() {
    return allAlerts().filter(alertVisibleBySource);
  }
  function sourceStatusInfo(source, counts) {
    if (source.status !== 'wired') return { cls: 'reference', label: 'Reference' };
    const run = source.latest_run;
    const health = source.health || {};
    const count = counts[source.id] || 0;
    if (!run) return { cls: 'empty', label: 'Not run' };
    if (run.status === 'ok') {
      if (health.stale) return { cls: 'warn', label: 'Stale' };
      return { cls: 'ok', label: count > 0 ? 'Live' : 'Live · no events in 24 h' };
    }
    if (run.status === 'empty') {
      return { cls: 'warn', label: health.stale ? 'Stale · empty' : 'Empty' };
    }
    return { cls: 'error', label: run.status === 'skipped' ? 'Skipped' : 'Error' };
  }

  function sourceRunFailed(run) {
    return Boolean(run && run.status && run.status !== 'ok' && run.status !== 'empty');
  }

  function sourceRunMessage(source) {
    const run = source.latest_run || {};
    const health = source.health || {};
    if (sourceRunFailed(run)) {
      return health.failure_reason || 'No failure reason recorded.';
    }
    return run.message || '';
  }

  function sourceHealthHtml(source) {
    const health = source.health || {};
    const run = source.latest_run || {};
    const successStatus = run.status === 'ok' || run.status === 'empty';
    const lastSuccessAt = health.last_success_at || (successStatus ? run.finished_at : null);
    const lastSuccess = lastSuccessAt ? fmtDayTime(lastSuccessAt) : 'never';
    const dataAge = health.data_age_seconds != null ? humanizeAge(health.data_age_seconds) : 'unknown';
    const parts = [
      `<div class="source-health-meta"><span>Last success ${esc(lastSuccess)}</span><span>Data age ${esc(dataAge)}</span></div>`,
    ];
    if (health.stale) {
      parts.push(`<div class="source-health-warn">Stale warning: ${esc(health.stale_reason || 'No recent successful poll.')}</div>`);
    }
    const failed = sourceRunFailed(run);
    const reason = sourceRunMessage(source);
    if (failed && reason) {
      const tag = run.status === 'skipped' ? 'Skipped' : 'Failure';
      parts.push(`<div class="source-health-error" title="${esc(reason)}"><b>${tag}</b> ${esc(reason)}</div>`);
    }
    return `<div class="source-health">${parts.join('')}</div>`;
  }

  // ---------- data access ----------
  async function fetchJSON(url, options = {}) {
    const response = await fetch(url, { headers: { Accept: 'application/json' }, ...options });
    if (!response.ok) {
      let detail = '';
      try { const body = await response.json(); detail = body.detail || JSON.stringify(body); } catch (_) { detail = response.statusText; }
      throw new Error(`${response.status} ${detail}`.trim());
    }
    return response.json();
  }

  // ---------- map ----------
  function initMap() {
    if (!window.L) return;
    const mapEl = $('#map');
    if (!mapEl) return;
    map = L.map(mapEl, {
      center: [26.25, 56.5],
      zoom: 7,
      minZoom: 3,
      maxZoom: 12,
      zoomControl: false,
      attributionControl: false,
      zoomSnap: 0.25,
    });
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 18,
      attribution: 'Tiles &copy; Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community',
    }).addTo(map);
    mapGroups = {
      raw: L.layerGroup().addTo(map),
      links: L.layerGroup().addTo(map),
      alerts: L.layerGroup().addTo(map),
      probe: L.layerGroup().addTo(map),
      aoi: L.layerGroup(),
      places: L.layerGroup(),
    };
    map.on('click', (event) => {
      if (state.layerPanelOpen) setLayerPanel(false);
      closeMoreMenu();
      const target = event && event.originalEvent && event.originalEvent.target;
      if (target && target.closest && target.closest('.area-shape, .leaflet-interactive')) return;
      if (!event || !event.latlng) return;
      state.pinnedEventId = null;
      probeNearby(event.latlng.lat, event.latlng.lng);
    });
  }

  function renderStaticReference() {
    if (!map || !mapGroups) return;
    mapGroups.aoi.clearLayers();
    mapGroups.places.clearLayers();
    const primary = primaryArea();
    const areas = regionAreas();
    const drawAreas = areas.length ? areas : (primary ? [primary] : []);
    drawAreas.forEach((area) => {
      const selected = area.id === state.selectedAreaId;
      const isPrimary = primary && area.id === primary.id;
      const isDynamic = area.kind === 'dynamic';
      const polygon = L.polygon(area.polygon, {
        color: selected ? '#ff9c85' : (isDynamic ? '#f3c969' : '#d4dfda'),
        weight: selected ? 2 : (isDynamic ? 1.4 : 1),
        opacity: selected ? 0.95 : (isDynamic ? 0.72 : (isPrimary ? 0.5 : 0.3)),
        dashArray: isDynamic ? '7 4' : '3 6',
        fillColor: selected ? '#ff6b4b' : (isDynamic ? '#f3c969' : '#d6f36a'),
        fillOpacity: selected ? 0.075 : (isDynamic ? 0.05 : 0.024),
        interactive: true,
        className: 'area-shape',
      });
      polygon.on('click', (event) => {
        if (event && event.originalEvent) L.DomEvent.stopPropagation(event.originalEvent);
        const latlng = event && event.latlng;
        if (latlng) probeNearby(latlng.lat, latlng.lng);
      });
      polygon.addTo(mapGroups.aoi);
      const center = area.center && area.center.lat != null && area.center.lon != null
        ? { lat: Number(area.center.lat), lon: Number(area.center.lon) }
        : (() => { const c = polygon.getBounds().getCenter(); return { lat: c.lat, lon: c.lng }; })();
      const label = isDynamic
        ? `AUTO REGION · ${areaLabel(area)}`
        : (isPrimary && area.pir_id
          ? `${area.pir_id} AOI · OPEN AREA REPORT`
          : `${areaLabel(area)} · OPEN AREA REPORT`);
      const labelMarker = L.marker([center.lat, center.lon], {
        icon: L.divIcon({
          className: 'aoi-icon',
          html: `<div class="aoi-label ${selected ? 'is-selected' : ''}">${esc(label)}</div>`,
          iconSize: [0, 0],
        }),
        interactive: true,
        keyboard: false,
        title: `${areaLabel(area)} — open area report`,
        zIndexOffset: 400,
      });
      labelMarker.on('click', (event) => {
        if (event && event.originalEvent) L.DomEvent.stopPropagation(event.originalEvent);
        selectArea(area.id);
      });
      labelMarker.addTo(mapGroups.aoi);
    });
    const active = currentArea();
    ((active && active.places) || []).forEach((place) => {
      L.marker([place.lat, place.lon], {
        icon: L.divIcon({ className: 'place-icon', html: `<div class="place-label">${esc(place.name)}</div>`, iconSize: [0, 0] }),
        interactive: false,
      }).addTo(mapGroups.places);
    });
    syncReferenceLayers();
  }

  function syncReferenceLayers() {
    if (!map || !mapGroups) return;
    if (state.layers.aoi) { if (!map.hasLayer(mapGroups.aoi)) map.addLayer(mapGroups.aoi); }
    else if (map.hasLayer(mapGroups.aoi)) map.removeLayer(mapGroups.aoi);
    if (state.layers.places) { if (!map.hasLayer(mapGroups.places)) map.addLayer(mapGroups.places); }
    else if (map.hasLayer(mapGroups.places)) map.removeLayer(mapGroups.places);
  }

  function fitArea(areaId) {
    if (!map) return;
    const area = getArea(areaId) || primaryArea();
    if (!area || !Array.isArray(area.polygon) || !area.polygon.length) return;
    const bounds = L.latLngBounds(area.polygon.map(([lat, lon]) => L.latLng(Number(lat), Number(lon))));
    if (!bounds.isValid()) return;
    const width = window.innerWidth;
    const rail = $('#right-rail');
    const railOpen = Boolean(rail && rail.classList.contains('is-open'));
    let options;
    if (width <= 1180) {
      const container = map.getContainer();
      const mapHeight = container.clientHeight || 540;
      const mapTop = width <= 900 ? 0 : Math.max(0, container.getBoundingClientRect().top);
      const sheetHeight = railOpen ? rail.getBoundingClientRect().height : 0;
      const visibleHeight = Math.max(180, window.innerHeight - sheetHeight - mapTop);
      const bottomPad = Math.max(24, Math.round(mapHeight - visibleHeight) + 24);
      options = {
        paddingTopLeft: [area.kind === 'calibration' ? 70 : 32, 82],
        paddingBottomRight: [area.kind === 'calibration' ? 78 : 34, bottomPad],
        maxZoom: 8,
      };
    } else {
      options = { paddingTopLeft: [46, 92], paddingBottomRight: [46, 130], maxZoom: 8 };
    }
    map.fitBounds(bounds, options);
  }

  function showAreaOnMap(areaId) {
    if (!map) return;
    if (window.innerWidth <= 900) {
      const shell = $('#map-shell');
      if (shell) {
        const top = shell.getBoundingClientRect().top + window.scrollY;
        const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        window.scrollTo({ top: Math.max(0, Math.round(top)), behavior: reduce ? 'auto' : 'smooth' });
      }
    }
    requestAnimationFrame(() => {
      if (!map) return;
      map.invalidateSize();
      fitArea(areaId || (currentArea() && currentArea().id));
    });
  }

  function fitAoi() {
    const area = currentArea();
    if (area) fitArea(area.id);
  }

  function updateMapHeading() {
    const title = $('#map-title');
    const eyebrow = $('#map-eyebrow');
    const area = currentArea();
    if (!title || !area) return;
    title.textContent = areaLabel(area);
    if (eyebrow) {
      eyebrow.textContent = area.pir_id
        ? `${area.pir_id} / GEOINT VIEW`
        : (area.kind === 'dynamic'
          ? 'AUTOMATIC REGION / GEOINT VIEW'
          : `${area.kind === 'calibration' ? 'CALIBRATION' : 'AREA'} / GEOINT VIEW`);
    }
  }

  function renderMapLayers() {
    if (!map || !mapGroups || !state.data) return;
    const selected = getSelected();
    const evidenceIds = new Set(selected ? selected.event_ids : []);

    mapGroups.raw.clearLayers();
    mapGroups.links.clearLayers();
    mapGroups.alerts.clearLayers();
    mapGroups.probe.clearLayers();

    // Raw telemetry points only. AOI-scoped feeds are not plotted.
    visibleEvents().forEach((event) => {
      if (event.location_precision !== 'point' || event.lat == null || event.lon == null) return;
      const isEvidence = evidenceIds.has(event.id);
      const isPinned = state.pinnedEventId === event.id;
      const shape = catShape(event.category);
      const color = catColor(event.category);
      const markerClass = ['evt-marker', isEvidence ? 'is-evidence' : '', isPinned ? 'is-pinned' : ''].join(' ').trim();
      const marker = L.marker([event.lat, event.lon], {
        icon: L.divIcon({
          className: 'evt-icon',
          html: `<div class="evt-icon-inner"><div class="${markerClass}" data-shape="${shape}" style="--cat:${color}"></div></div>`,
          iconSize: [20, 20],
          iconAnchor: [10, 10],
        }),
        keyboard: true,
        title: `${catLabel(event.category)} · ${event.title}`,
        zIndexOffset: isPinned ? 600 : (isEvidence ? 300 : 0),
      });
      marker.on('click', (e) => {
        if (e && e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent);
        selectAlertForEvent(event.id);
        state.pinnedEventId = event.id;
        renderMapLayers();
      });
      if (isPinned) {
        marker.bindTooltip(
          `<div class="pin-label" style="--cat:${color}"><span class="pin-head"><i class="legend-dot" data-shape="${shape}" style="--cat:${color}"></i><b>${esc(catLabel(event.category))}</b> · ${esc(shortSourceName(event.source_name))}</span><em>${esc(event.title)}</em><span class="pin-meta">${esc(humanizeAge(event.freshness_seconds))} · tap map to close</span></div>`,
          { permanent: true, direction: 'auto', offset: [0, -12], opacity: 1, className: 'lattice-tooltip lattice-pin-tooltip', interactive: false }
        );
      } else {
        marker.bindTooltip(
          `<b>${esc(shortSourceName(event.source_name))}</b> · ${esc(catLabel(event.category))}<br>${esc(event.title)}<br>${humanizeAge(event.freshness_seconds)}`,
          { className: 'lattice-tooltip', direction: 'top', offset: [0, -10], opacity: 1 }
        );
      }
      marker.addTo(mapGroups.raw);
    });

    // Corroborated alert markers; raw points stay separate.
    if (state.layers.alerts !== false) {
      visibleAlerts().forEach((alert) => {
        if (alert.tier !== 'multi-source') return;
        if (alert.lat == null || alert.lon == null) return;
        const isSelected = selected && selected.id === alert.id;
        const marker = L.marker([alert.lat, alert.lon], {
          icon: L.divIcon({
            className: 'alert-icon',
            html: `<div class="alert-marker ${isSelected ? 'is-selected' : ''}"><span class="pulse"></span><span class="pulse p2"></span><div class="core">${alert.score}<small>/100</small></div></div>`,
            iconSize: [64, 64],
            iconAnchor: [32, 32],
          }),
          keyboard: true,
          title: alert.title,
          zIndexOffset: 500,
        });
        marker.on('click', (e) => { if (e && e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent); selectAlert(alert.id, true); });
        marker.bindTooltip(
          `<b>${esc(alert.tier === 'multi-source' ? 'MULTI-SOURCE' : 'UNCONFIRMED')}</b> · ${alert.score}/100<br>${esc(alert.title)}<br>${esc(alert.location_name)}`,
          { className: 'lattice-tooltip', direction: 'top', offset: [0, -34], opacity: 1 }
        );
        marker.addTo(mapGroups.alerts);
      });
    }

    // Search circle for a clicked map point.
    if (state.nearby) {
      const { lat, lon, radius } = state.nearby;
      L.circle([lat, lon], {
        radius: radius * 1000,
        color: '#d6f36a',
        weight: 1.2,
        opacity: 0.85,
        dashArray: '4 6',
        fillColor: '#d6f36a',
        fillOpacity: 0.05,
        interactive: false,
      }).addTo(mapGroups.probe);
      L.marker([lat, lon], {
        icon: L.divIcon({ className: 'probe-icon', html: '<div class="probe-cross"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
        interactive: false,
      }).addTo(mapGroups.probe);
    }

    // Evidence links for the selected alert.
    if (selected && selected.lat != null && selected.lon != null) {
      selected.events.forEach((event) => {
        if (!sourceOn(event.source)) return;
        if (event.location_precision !== 'point' || event.lat == null || event.lon == null) return;
        L.polyline([[selected.lat, selected.lon], [event.lat, event.lon]], {
          color: catColor(event.category),
          weight: 1.1,
          opacity: 0.56,
          dashArray: '2 6',
          interactive: false,
        }).addTo(mapGroups.links);
      });
    }
    syncReferenceLayers();
  }

  function selectAlertForEvent(eventId) {
    const alert = allAlerts().find((item) => (item.event_ids || []).includes(eventId));
    if (alert) { selectAlert(alert.id, true); return; }
    const event = (state.data && state.data.events || []).find((item) => item.id === eventId);
    if (event && event.lat != null && event.lon != null) probeNearby(event.lat, event.lon);
  }

  function markSelectedCard(alertId) {
    $$('.alert-card').forEach((card) => {
      const on = Boolean(alertId) && card.dataset.alertId === alertId;
      card.classList.toggle('is-selected', on);
      card.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function selectArea(areaId) {
    const area = getArea(areaId);
    if (!area) return;
    state.selectedAreaId = area.id;
    state.selectedId = null;
    state.nearby = null;
    state.pinnedEventId = null;
    state.detailMode = 'area';
    markSelectedCard(null);
    renderDetail();
    renderStaticReference();
    renderMapLayers();
    renderWatchTargets();
    renderTriageTimeline();
    updateMapHeading();
    openDetailRail();
    showAreaOnMap(area.id);
  }

  function selectAlert(alertId, openRail) {
    const alert = allAlerts().find((item) => item.id === alertId);
    if (!alert) return;
    state.selectedId = alertId;
    state.nearby = null;
    state.pinnedEventId = null;
    state.detailMode = 'alert';
    const area = areaForAlert(alert);
    if (area) state.selectedAreaId = area.id;
    markSelectedCard(alertId);
    renderDetail();
    renderStaticReference();
    renderMapLayers();
    renderWatchTargets();
    renderTriageTimeline();
    renderMapFocus(alert, area);
    updateMapHeading();
    if (openRail) openDetailRail();
  }

  function scrollMapIntoView() {
    if (window.innerWidth > 900) return;
    const shell = $('#map-shell');
    if (!shell) return;
    const top = shell.getBoundingClientRect().top + window.scrollY;
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: Math.max(0, Math.round(top)), behavior: reduce ? 'auto' : 'smooth' });
  }

  function renderMapFocus(alert, area) {
    if (!map) return;
    if (alert.lat == null || alert.lon == null) {
      if (area) showAreaOnMap(area.id);
      return;
    }
    scrollMapIntoView();
    requestAnimationFrame(() => {
      if (!map) return;
      map.invalidateSize();
      const points = [[Number(alert.lat), Number(alert.lon)]];
      (alert.events || []).forEach((event) => {
        if (event.location_precision === 'point' && event.lat != null && event.lon != null) {
          points.push([Number(event.lat), Number(event.lon)]);
        }
      });
      const bounds = L.latLngBounds(points);
      if (!bounds.isValid()) return;
      map.fitBounds(bounds, { paddingTopLeft: [64, 84], paddingBottomRight: [64, 84], maxZoom: 9, animate: true });
    });
  }

  function nearbyAlerts() {
    const probe = state.nearby;
    if (!probe) return [];
    return visibleAlerts()
      .filter((alert) => alert.lat != null && alert.lon != null)
      .map((alert) => ({
        alert,
        km: distanceKm(probe.lat, probe.lon, Number(alert.lat), Number(alert.lon)),
      }))
      .filter((item) => item.km <= probe.radius)
      .sort((a, b) => a.km - b.km);
  }

  function probeNearby(lat, lon, radiusKm) {
    if (lat == null || lon == null) return;
    const radius = radiusKm || (state.nearby && state.nearby.radius) || 150;
    state.nearby = { lat: Number(lat), lon: Number(lon), radius };
    state.selectedId = null;
    state.detailMode = 'nearby';
    markSelectedCard(null);
    renderMapLayers();
    renderDetail();
    openDetailRail();
  }

  function openDetailRail() {
    const rail = $('#right-rail');
    if (rail) rail.classList.add('is-open');
    document.body.classList.add('detail-sheet-open');
  }
  function closeDetailRail() {
    const rail = $('#right-rail');
    if (rail) rail.classList.remove('is-open');
    document.body.classList.remove('detail-sheet-open');
  }

  // ---------- layer panel ----------
  function layerRowHtml(key, name, count, color, sub, reference = false) {
    const checked = state.layers[key] !== false ? 'checked' : '';
    return `<label class="layer-row ${reference ? 'reference' : ''}"><input type="checkbox" data-layer="${esc(key)}" ${checked}><span class="checkbox-ui"></span><span class="layer-symbol ${reference ? 'reference' : ''}" style="--layer-color:${color}"></span><span class="layer-row-body"><span class="layer-row-name">${esc(name)}</span><span class="layer-row-sub">${esc(sub)}</span></span>${count !== '' ? `<span class="layer-count">${esc(count)}</span>` : ''}</label>`;
  }

  function renderLayerPanel() {
    if (!state.data) return;
    const data = state.data;
    const nonspatial = data.metrics.nonspatial_events;
    const liveLabel = 'Live telemetry';
    $('#layer-panel').innerHTML = `
      <div class="layer-head"><span>Map layers</span><button class="layer-close" type="button" data-action="close-layers" aria-label="Close layers">×</button></div>
      <div class="layer-group">
        <div class="layer-group-title"><span style="width:5px;height:5px;border-radius:50%;background:var(--coral)"></span>${liveLabel}<span class="layer-group-tag">EVENTS</span></div>
        ${layerRowHtml('alerts', 'Corroborated alerts', data.alerts.length, '#ff6b4b', 'Tier: multi-source')}
        <p class="layer-note">Data source toggles are in the left panel. ${nonspatial} AOI-scoped signal${nonspatial === 1 ? '' : 's'} not plotted — no point geometry.</p>
      </div>
      <div class="layer-group">
        <div class="layer-group-title"><span style="width:7px;height:7px;border:1px dashed #b6c2bd;border-radius:2px"></span>Static reference<span class="layer-group-tag">HYGIENE</span></div>
        ${layerRowHtml('aoi', 'Area boundaries', '', '#aebcb7', 'Click for area report', true)}
        ${layerRowHtml('places', 'Reference places', '', '#aebcb7', 'Gazetteer labels', true)}
        <p class="layer-note">Reference geometry never updates. It stays visually separate from telemetry.</p>
      </div>`;
  }

  function updateLayerButton() {
    const keys = ['alerts', 'aoi', 'places'];
    const active = keys.filter((key) => state.layers[key] !== false).length;
    const counter = $('#layers-count');
    if (counter) { counter.textContent = `${active}/${keys.length}`; counter.title = `${active} of ${keys.length} map layers on`; }
  }

  function setLayerPanel(open) {
    state.layerPanelOpen = Boolean(open);
    const panel = $('#layer-panel');
    const button = $('#layers-btn');
    if (!panel || !button) return;
    panel.hidden = !state.layerPanelOpen;
    button.setAttribute('aria-expanded', state.layerPanelOpen ? 'true' : 'false');
    if (state.layerPanelOpen) renderLayerPanel();
  }

  // ---------- left rail and map overlays ----------
  function renderNotice() {
    if (!state.data) return;
    const data = state.data;
    const strip = $('#notice-strip');
    const runs = data.runs || [];
    const okRuns = runs.filter((run) => run.status === 'ok');
    const latestRun = runs.reduce((latest, run) => (!latest || run.finished_at > latest.finished_at ? run : latest), null);
    let cls = 'is-warn', label = 'LIVE / NOT COLLECTED';
    let message = 'No live collection has run yet. Use Run collection to poll the wired feeds.';
    let right = 'Public proxy feeds only';
    if (runs.length && !okRuns.length) {
      label = 'LIVE / NO DATA';
      message = 'The latest live run returned no usable data. Read the data gaps.';
      right = `${fmtDayTime(latestRun.finished_at)}`;
    } else if (okRuns.length) {
      cls = 'is-live'; label = 'LIVE PUBLIC FEEDS';
      message = `Latest collection ${fmtDayTime(latestRun.finished_at)}. Raw feeds are stored; alerts rebuild only from the latest lookback.`;
      right = `${okRuns.length} of ${runs.length} wired feeds returned usable data`;
    }
    strip.className = `notice-strip ${cls}`;
    $('#notice-text').innerHTML = `<b>${esc(label)}</b>${esc(message)}`;
    $('#notice-right').textContent = right;
  }

  function renderPir() {
    const pir = state.data.pir;
    const question = esc(pir.question).replace(
      'disruptive maritime security event',
      '<em>disruptive maritime security event</em>'
    );
    $('#pir-card').innerHTML = `
      <div class="eyebrow-row"><span class="eyebrow accent">${esc(pir.id)} / ${esc(pir.name)}</span><span class="eyebrow">${esc(pir.lookback_hours)} h lookback</span></div>
      <h1>${question}</h1>
      <div class="rule-strip">
        <div class="rule-item"><span class="rule-value">2+</span><span class="rule-label">feeds</span></div>
        <div class="rule-item"><span class="rule-value">${esc(pir.radius_km)} km</span><span class="rule-label">radius</span></div>
        <div class="rule-item"><span class="rule-value">${esc(pir.window_hours)} h</span><span class="rule-label">window</span></div>
      </div>`;
    updateMapHeading();
  }

  function sourceTagsHtml(alert) {
    const seen = new Map();
    (alert.events || []).forEach((event) => {
      if (!seen.has(event.source)) seen.set(event.source, { name: event.source_name, category: event.category });
    });
    (alert.sources || []).forEach((sourceId, index) => {
      const label = Array.isArray(alert.source_names) && alert.source_names[index]
        ? alert.source_names[index] : sourceId;
      if (!seen.has(sourceId)) seen.set(sourceId, { name: label, category: alert.primary_category });
    });
    return Array.from(seen.values()).map((info) =>
      `<span class="src-tag" title="${esc(info.name)}"><i style="--cat:${catColor(info.category)}"></i>${esc(shortSourceName(info.name))}</span>`
    ).join('');
  }

  function verdictPillHtml(verdict) {
    if (!verdict) return '';
    const labels = { useful: 'Useful', false_positive: 'Noise', gap: 'Gap' };
    const cls = verdict === 'useful' ? 'is-useful' : (verdict === 'false_positive' ? 'is-noise' : 'is-gap');
    return `<span class="verdict-pill ${cls}">${esc(labels[verdict] || verdict)}</span>`;
  }

  function alertCardHtml(alert, compact = false) {
    const selected = alert.id === state.selectedId;
    const fb = state.alertFeedback && state.alertFeedback[alert.id];
    const classes = ['alert-card', `tier-${alert.tier}`, selected ? 'is-selected' : ''].join(' ').trim();
    const why = compact ? '' : `<span class="alert-why">${esc(alert.summary)}</span>`;
    return `
      <button class="${classes}" type="button" data-alert-id="${esc(alert.id)}" aria-pressed="${selected ? 'true' : 'false'}">
        <span class="alert-top"><span class="tier-chip ${alert.tier === 'multi-source' ? 'multi-source' : 'unconfirmed'}">${alert.tier === 'multi-source' ? '<i></i>Multi-source' : 'Unconfirmed'}</span>${verdictPillHtml(fb && fb.verdict)}<span class="alert-score">${esc(alert.score)}<small>/100</small></span></span>
        <span class="alert-title">${esc(alert.title)}</span>
        <span class="alert-loc">${ICON_PIN}${esc(alert.location_name)}</span>
        <span class="alert-sources">${sourceTagsHtml(alert)}</span>
        ${why}
      </button>`;
  }

  function emptyFeedHtml(title, body) {
    return `<div class="feed-empty"><strong>${esc(title)}</strong><p>${esc(body)}</p></div>`;
  }

  function renderSources() {
    const host = $('#source-list');
    const refHost = $('#source-ref');
    if (!host || !state.data) return;
    const data = state.data;
    const counts = {};
    data.events.forEach((event) => { counts[event.source] = (counts[event.source] || 0) + 1; });
    const wired = (data.sources || []).filter((source) => source.status === 'wired');
    const reference = (data.sources || []).filter((source) => source.status !== 'wired');
    host.innerHTML = wired.map((source) => {
      const status = sourceStatusInfo(source, counts);
      const count = counts[source.id] || 0;
      const checked = sourceOn(source.id);
      const noteText = sourceRunMessage(source);
      const note = noteText ? ` title="${esc(noteText)}"` : ` title="${esc(source.role || source.name)}"`;
      return `<div class="source-item ${checked ? '' : 'is-off'}">
        <label class="layer-row source-row ${checked ? '' : 'is-off'}"${note}>
          <input type="checkbox" data-source="${esc(source.id)}" ${checked ? 'checked' : ''}>
          <span class="checkbox-ui"></span>
          <span class="source-status-dot is-${status.cls}"></span>
          <span class="layer-row-body"><span class="layer-row-name">${esc(source.name)}</span><span class="layer-row-sub">${esc(status.label)}</span></span>
          <span class="layer-count">${count}</span>
        </label>
        ${sourceHealthHtml(source)}
      </div>`;
    }).join('');
    const on = wired.filter((source) => sourceOn(source.id)).length;
    const counter = $('#source-count');
    if (counter) counter.textContent = `${on}/${wired.length} on`;
    if (refHost) {
      refHost.innerHTML = reference.length
        ? `<details class="source-ref-details"><summary>${reference.length} reference source${reference.length === 1 ? '' : 's'} · not polled</summary><ul>${reference.map((source) => `<li>${esc(source.name)}</li>`).join('')}</ul></details>`
        : '';
    }
  }

  // ---------- search and filters ----------
  const FILTER_TIME_OPTIONS = [
    ['all', 'Any time'],
    ['1h', 'Last 1 h'],
    ['6h', 'Last 6 h'],
    ['24h', 'Last 24 h'],
    ['7d', 'Last 7 days'],
  ];
  const FILTER_TIME_MS = { '1h': 3600000, '6h': 21600000, '24h': 86400000, '7d': 604800000 };
  const FILTER_SCORE_OPTIONS = [[0, 'Any score'], [25, '25+'], [50, '50+'], [60, '60+'], [70, '70+']];
  const FILTER_SORTS = {
    leads: [['score-desc', 'Score: high to low'], ['score-asc', 'Score: low to high'], ['time-desc', 'Newest first'], ['time-asc', 'Oldest first'], ['title-asc', 'Title A–Z']],
    events: [['time-desc', 'Newest first'], ['time-asc', 'Oldest first'], ['source-asc', 'Source A–Z'], ['title-asc', 'Title A–Z']],
    targets: [['default', 'Default order'], ['score-desc', 'Score: high to low'], ['score-asc', 'Score: low to high'], ['time-desc', 'Latest activity'], ['name-asc', 'Name A–Z']],
  };
  const FILTER_PLACEHOLDERS = { leads: 'Search leads…', events: 'Search events…', targets: 'Search targets…' };

  function validTimeMs(value) {
    if (value == null || value === '') return null;
    const ms = new Date(value).getTime();
    return Number.isFinite(ms) ? ms : null;
  }

  function joinSearchText(...values) {
    const out = [];
    const walk = (value) => {
      if (value == null || value === '') return;
      if (Array.isArray(value)) { value.forEach(walk); return; }
      if (typeof value === 'object') { Object.values(value).forEach(walk); return; }
      out.push(String(value));
    };
    values.forEach(walk);
    return out.join(' ');
  }

  function textMatch(query, text) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return true;
    const hay = String(text || '').toLowerCase();
    return q.split(/\s+/).every((term) => hay.includes(term));
  }

  function timeMatch(value, range) {
    if (!range || range === 'all') return true;
    const span = FILTER_TIME_MS[range];
    if (!span) return true;
    const ms = validTimeMs(value);
    return ms != null && ms >= Date.now() - span;
  }

  function optionMatch(selected, values) {
    if (!selected || selected === 'all') return true;
    const list = values instanceof Set ? values : (Array.isArray(values) ? values : [values]);
    return Array.from(list).includes(selected);
  }

  function scoreMatch(score, minimum) {
    const min = Number(minimum) || 0;
    return min <= 0 || (Number(score) || 0) >= min;
  }

  function maxIsoTime(...values) {
    let best = null;
    let bestMs = -Infinity;
    values.flat(Infinity).forEach((value) => {
      const ms = validTimeMs(value);
      if (ms != null && ms > bestMs) { bestMs = ms; best = value; }
    });
    return best;
  }

  function sourceNameMap() {
    const names = new Map();
    (state.data?.sources || []).forEach((source) => { if (source.id) names.set(source.id, source.name || source.id); });
    (state.data?.events || []).forEach((event) => {
      if (event.source && !names.has(event.source)) names.set(event.source, event.source_name || event.source);
    });
    allAlerts().forEach((alert) => (alert.sources || []).forEach((id, index) => {
      if (id && alert.source_names && alert.source_names[index] && !names.has(id)) names.set(id, alert.source_names[index]);
    }));
    return names;
  }

  function targetFacets(area) {
    const events = targetEvents(area);
    const incidents = areaIncidents(area);
    const sources = new Set();
    const categories = new Set((area.categories || []).filter(Boolean));
    incidents.forEach((alert) => {
      alertSourceIds(alert).forEach((id) => sources.add(id));
      (alert.categories || []).forEach((cat) => { if (cat) categories.add(cat); });
      if (alert.primary_category) categories.add(alert.primary_category);
    });
    events.forEach((event) => {
      if (event.source) sources.add(event.source);
      if (event.category) categories.add(event.category);
    });
    const rawScore = area.score;
    const score = rawScore != null && rawScore !== '' && Number.isFinite(Number(rawScore))
      ? Number(rawScore)
      : incidents.reduce((best, alert) => Math.max(best, Number(alert.score) || 0), 0);
    const time = maxIsoTime(
      incidents.flatMap((alert) => [alert.window_end, alert.window_start]),
      events.map((event) => event.observed_at)
    );
    return { events, incidents, sources, categories, score, time };
  }

  function watchTargetData() {
    const names = sourceNameMap();
    return watchTargets().map((area, index) => {
      const facets = targetFacets(area);
      const search = joinSearchText(
        areaLabel(area), area.name, area.aoi_name, area.intent, area.question,
        area.kind === 'dynamic' ? 'automatic region' : 'hot zone',
        area.metrics?.hazard_labels || [],
        (area.places || []).map((place) => place.name),
        Array.from(facets.sources).map((id) => names.get(id) || id),
        Array.from(facets.categories).map((cat) => `${cat} ${catLabel(cat)}`)
      );
      return { area, index, facets, search };
    });
  }

  function filterOptionsFor(kind) {
    const names = sourceNameMap();
    const sources = new Set();
    const categories = new Set();
    if (kind === 'leads') {
      visibleAlerts().forEach((alert) => {
        alertSourceIds(alert).forEach((id) => sources.add(id));
        (alert.categories || []).forEach((cat) => { if (cat) categories.add(cat); });
        if (alert.primary_category) categories.add(alert.primary_category);
      });
    } else if (kind === 'events') {
      visibleEvents().forEach((event) => {
        if (!event.observed_at) return;
        if (event.source) sources.add(event.source);
        if (event.category) categories.add(event.category);
      });
    } else {
      watchTargets().forEach((area) => {
        const facets = targetFacets(area);
        facets.sources.forEach((id) => sources.add(id));
        facets.categories.forEach((cat) => categories.add(cat));
      });
    }
    return {
      sources: Array.from(sources).filter(Boolean).map((id) => ({ id, label: names.get(id) || id }))
        .sort((a, b) => a.label.localeCompare(b.label)),
      categories: Array.from(categories).filter(Boolean).map((id) => ({ id, label: catLabel(id) }))
        .sort((a, b) => a.label.localeCompare(b.label)),
    };
  }

  function activePanelFilterCount(kind) {
    const f = state.filters[kind];
    const d = FILTER_DEFAULTS[kind];
    let count = 0;
    if (f.time !== d.time) count += 1;
    if (f.source !== d.source) count += 1;
    if (f.category !== d.category) count += 1;
    if (kind !== 'events' && Number(f.minScore || 0) !== Number(d.minScore || 0)) count += 1;
    return count;
  }

  function scopeFiltersActive(kind) {
    return Boolean(String(state.filters[kind].q || '').trim()) || activePanelFilterCount(kind) > 0;
  }

  function filterResetDisabled(kind) {
    const f = state.filters[kind];
    const d = FILTER_DEFAULTS[kind];
    return !scopeFiltersActive(kind) && f.sort === d.sort;
  }

  function filterControlsHtml(kind, options) {
    const f = state.filters[kind];
    const panelId = `${kind}-filter-panel`;
    const activeCount = activePanelFilterCount(kind);
    const selectOptions = (items, selected) => items.map(([value, label]) =>
      `<option value="${esc(value)}"${String(selected) === String(value) ? ' selected' : ''}>${esc(label)}</option>`
    ).join('');
    const sourceOptions = [['all', 'All sources'], ...options.sources.map((item) => [item.id, item.label])];
    const categoryOptions = [['all', 'All categories'], ...options.categories.map((item) => [item.id, item.label])];
    const scoreField = kind === 'events' ? '' : `<label class="filter-field"><span>Min score</span><select data-filter-scope="${kind}" data-filter-field="minScore">${selectOptions(FILTER_SCORE_OPTIONS, f.minScore)}</select></label>`;
    return `<div class="filter-bar">
      <div class="filter-search-wrap${f.q ? ' has-value' : ''}">
        <svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="7" cy="7" r="4.2" stroke="currentColor" stroke-width="1.3"/><path d="m10.2 10.2 3 3" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>
        <input class="filter-search" type="search" data-filter-scope="${kind}" data-filter-field="q" value="${esc(f.q)}" placeholder="${esc(FILTER_PLACEHOLDERS[kind])}" aria-label="${esc(FILTER_PLACEHOLDERS[kind].replace('…', ''))}">
      </div>
      <button class="filter-toggle${activeCount ? ' has-filters' : ''}" type="button" data-filter-toggle="${kind}" aria-expanded="${f.open ? 'true' : 'false'}" aria-controls="${panelId}" title="Toggle filters">Filters<span class="filter-count"${activeCount ? '' : ' hidden'}>${activeCount}</span></button>
    </div>
    <div class="filter-panel" id="${panelId}"${f.open ? '' : ' hidden'}>
      <div class="filter-grid">
        <label class="filter-field"><span>Time range</span><select data-filter-scope="${kind}" data-filter-field="time">${selectOptions(FILTER_TIME_OPTIONS, f.time)}</select></label>
        <label class="filter-field"><span>Source</span><select data-filter-scope="${kind}" data-filter-field="source">${selectOptions(sourceOptions, f.source)}</select></label>
        <label class="filter-field"><span>Category</span><select data-filter-scope="${kind}" data-filter-field="category">${selectOptions(categoryOptions, f.category)}</select></label>
        ${scoreField}
        <label class="filter-field filter-field-sort"><span>Sort order</span><select data-filter-scope="${kind}" data-filter-field="sort">${selectOptions(FILTER_SORTS[kind], f.sort)}</select></label>
      </div>
      <div class="filter-panel-foot"><button class="filter-reset" type="button" data-filter-reset="${kind}"${filterResetDisabled(kind) ? ' disabled' : ''}>Reset filters</button></div>
    </div>`;
  }

  function syncFilterControls(kind) {
    if (!state.data) return;
    const host = $(`#${kind}-filter-controls`);
    if (!host) return;
    const options = filterOptionsFor(kind);
    const f = state.filters[kind];
    if (f.source !== 'all' && !options.sources.some((item) => item.id === f.source)) f.source = 'all';
    if (f.category !== 'all' && !options.categories.some((item) => item.id === f.category)) f.category = 'all';
    const sig = JSON.stringify(options);
    if (host.dataset.filterSig === sig) return;
    host.innerHTML = filterControlsHtml(kind, options);
    host.dataset.filterSig = sig;
  }

  function refreshFilterControls(kind) {
    const count = activePanelFilterCount(kind);
    const toggle = $(`[data-filter-toggle="${kind}"]`);
    if (toggle) {
      toggle.classList.toggle('has-filters', count > 0);
      const badge = $('.filter-count', toggle);
      if (badge) { badge.textContent = String(count); badge.hidden = count === 0; }
    }
    const reset = $(`[data-filter-reset="${kind}"]`);
    if (reset) reset.disabled = filterResetDisabled(kind);
    const search = $(`input[data-filter-scope="${kind}"][data-filter-field="q"]`);
    if (search) search.closest('.filter-search-wrap')?.classList.toggle('has-value', Boolean(search.value.trim()));
  }

  function leadTime(alert) {
    return maxIsoTime(alert.window_end, alert.window_start, alert.created_at);
  }

  function leadSearchText(alert) {
    return joinSearchText(
      alert.title, alert.summary, alert.location_name, alert.id, alert.tier,
      alert.primary_category, alert.categories, alert.sources, alert.source_names,
      alert.rationale, alert.region_id
    );
  }

  function eventSearchText(event) {
    return joinSearchText(
      event.title, event.summary, event.location_name, event.source, event.source_name,
      event.category, catLabel(event.category), event.id
    );
  }

  function sortLeadRows(rows, sort) {
    const list = rows.slice();
    const time = (alert) => validTimeMs(leadTime(alert)) || 0;
    if (sort === 'score-asc') return list.sort((a, b) => ((Number(a.score) || 0) - (Number(b.score) || 0)) || (time(b) - time(a)));
    if (sort === 'time-desc') return list.sort((a, b) => (time(b) - time(a)) || ((Number(b.score) || 0) - (Number(a.score) || 0)));
    if (sort === 'time-asc') return list.sort((a, b) => (time(a) - time(b)) || ((Number(b.score) || 0) - (Number(a.score) || 0)));
    if (sort === 'title-asc') return list.sort((a, b) => String(a.title || '').localeCompare(String(b.title || '')));
    return list.sort((a, b) => ((Number(b.score) || 0) - (Number(a.score) || 0)) || (time(b) - time(a)));
  }

  function sortEventRows(rows, sort) {
    const list = rows.slice();
    const time = (event) => validTimeMs(event.observed_at) || 0;
    if (sort === 'time-asc') return list.sort((a, b) => time(a) - time(b));
    if (sort === 'source-asc') return list.sort((a, b) => `${a.source_name || a.source || ''}`.localeCompare(`${b.source_name || b.source || ''}`) || time(b) - time(a));
    if (sort === 'title-asc') return list.sort((a, b) => String(a.title || '').localeCompare(String(b.title || '')));
    return list.sort((a, b) => time(b) - time(a));
  }

  function sortTargetRows(rows, sort) {
    const list = rows.slice();
    if (sort === 'score-desc') return list.sort((a, b) => (b.facets.score - a.facets.score) || (a.index - b.index));
    if (sort === 'score-asc') return list.sort((a, b) => (a.facets.score - b.facets.score) || (a.index - b.index));
    if (sort === 'time-desc') return list.sort((a, b) => ((validTimeMs(b.facets.time) || 0) - (validTimeMs(a.facets.time) || 0)) || (a.index - b.index));
    if (sort === 'name-asc') return list.sort((a, b) => areaLabel(a.area).localeCompare(areaLabel(b.area)) || (a.index - b.index));
    return list.sort((a, b) => a.index - b.index);
  }

  function renderFilterScope(kind) {
    if (kind === 'leads') renderFeeds();
    else if (kind === 'events') renderLiveSignalFeed();
    else if (kind === 'targets') renderWatchTargets();
  }

  function resetFilterScope(kind) {
    const open = state.filters[kind].open;
    state.filters[kind] = { ...FILTER_DEFAULTS[kind], open };
    if (kind === 'events') state.signalLimit = 5;
    const host = $(`#${kind}-filter-controls`);
    if (host) host.dataset.filterSig = '';
    renderFilterScope(kind);
  }

  function renderFeeds() {
    syncFilterControls('leads');
    const data = state.data;
    const f = state.filters.leads;
    const all = visibleAlerts();
    const multi = all.filter((alert) => alert.tier === 'multi-source');
    const signals = all.filter((alert) => alert.tier !== 'multi-source');
    const filter = state.anomalyFilter;
    const tierShown = filter === 'multi' ? multi : filter === 'unconfirmed' ? signals : [...multi, ...signals];
    const shown = sortLeadRows(tierShown.filter((alert) =>
      textMatch(f.q, leadSearchText(alert))
      && timeMatch(leadTime(alert), f.time)
      && optionMatch(f.source, alertSourceIds(alert))
      && optionMatch(f.category, [...(alert.categories || []), alert.primary_category])
      && scoreMatch(alert.score, f.minScore)
    ), f.sort);
    const active = scopeFiltersActive('leads');
    $('#anomaly-count').textContent = active ? `${shown.length}/${all.length}` : String(shown.length);
    $$('#anomaly-filters .filter-chip').forEach((chip) => {
      const chipActive = chip.dataset.anomalyFilter === filter;
      chip.classList.toggle('is-active', chipActive);
      chip.setAttribute('aria-pressed', chipActive ? 'true' : 'false');
    });
    if (!shown.length) {
      let body;
      if (active) body = 'No leads match the current search or filters. Change or reset them.';
      else if (all.length) body = 'No anomaly matches this tier filter. Pick another filter or turn on more data sources.';
      else body = data.mode === 'live'
        ? 'No cluster of two or more independent feeds met the rule in the last 24 h. Check the data sources for gaps.'
        : 'No cluster of two or more independent feeds met the rule in the last 24 h.';
      $('#anomaly-list').innerHTML = emptyFeedHtml(active ? 'No matching leads' : 'No anomalies in view', body);
      return;
    }
    $('#anomaly-list').innerHTML = shown.map((alert) => alertCardHtml(alert, true)).join('');
  }

  // ---------- watch targets, live feed, status, map chips, evidence matrix ----------
  const MAP_SOURCE_GROUPS = [
    { key: 'firms', label: 'FIRMS', color: '#ff6b4b', match: /firms/i },
    { key: 'adsb', label: 'ADS-B', color: '#62d4f2', match: /adsb|opensky/i },
    { key: 'nexrad', label: 'NEXRAD', color: '#f3c969', match: /nexrad/i },
    { key: 'ioda', label: 'IODA', color: '#b59cff', match: /ioda/i },
    { key: 'usgs', label: 'SEISMIC', color: '#6fe3b6', match: /usgs|emsc/i },
  ];
  const TRIAGE_ROWS = [
    { key: 'thermal', label: 'Thermal (FIRMS)', color: '#ff6b4b' },
    { key: 'aviation', label: 'Aviation (ADS-B / FAA)', color: '#62d4f2' },
    { key: 'maritime', label: 'Maritime (PortWatch)', color: '#7fb6ff' },
    { key: 'seismic', label: 'Seismic (USGS / EMSC)', color: '#d6f36a' },
    { key: 'rf', label: 'RF / Radar (NEXRAD)', color: '#f3c969' },
  ];
  const OPTIONAL_TRIAGE_ROWS = [
    { key: 'internet', label: 'Internet (IODA)', color: '#b59cff' },
    { key: 'weather', label: 'Weather / Lightning', color: '#6fe3b6' },
    { key: 'other', label: 'News / Context', color: '#a7b4b0' },
  ];

  function watchTargets() {
    return regionAreas().filter((area) => area.kind === 'hot_zone' || area.kind === 'dynamic');
  }

  function targetEvents(area) {
    return visibleEvents().filter((event) => event.location_precision === 'point'
      && event.lat != null && event.lon != null
      && pointMatchesArea(event.lat, event.lon, area));
  }

  function sparklineSvg(values, active) {
    const w = 64, h = 24, pad = 3;
    const max = Math.max(1, ...values);
    const flat = values.every((value) => !value);
    const points = values.map((value, index) => {
      const x = pad + (index * (w - pad * 2)) / Math.max(1, values.length - 1);
      const y = flat ? h / 2 : h - pad - (value / max) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');
    const color = active ? '#5fe0c8' : '#8a9a97';
    return `<svg viewBox="0 0 ${w} ${h}" role="img" aria-hidden="true"><polyline points="${points}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" opacity="${flat ? 0.4 : 0.95}"/></svg>`;
  }

  function renderWatchTargets() {
    const host = $('#watch-targets-list');
    const count = $('#watch-targets-count');
    if (!host) return;
    syncFilterControls('targets');
    const f = state.filters.targets;
    const allRows = watchTargetData();
    const rows = sortTargetRows(allRows.filter(({ facets, search }) =>
      textMatch(f.q, search)
      && timeMatch(facets.time, f.time)
      && optionMatch(f.source, facets.sources)
      && optionMatch(f.category, facets.categories)
      && scoreMatch(facets.score, f.minScore)
    ), f.sort);
    const activeFilters = scopeFiltersActive('targets');
    if (count) count.textContent = activeFilters ? `${rows.length}/${allRows.length}` : String(allRows.length);
    if (!rows.length) {
      host.innerHTML = activeFilters
        ? emptyFeedHtml('No matching targets', 'No targets match the current search or filters. Change or reset them.')
        : emptyFeedHtml('No watch targets', 'Hot zones and automatic regions will appear here.');
      return;
    }
    const now = Date.now();
    host.innerHTML = rows.map(({ area, facets }) => {
      const active = state.selectedAreaId === area.id;
      const leads = facets.incidents.length;
      const bins = new Array(10).fill(0);
      facets.events.forEach((event) => {
        const t = parseDate(event.observed_at).getTime();
        if (t >= now - 86400000 && t <= now) {
          const idx = Math.min(9, Math.max(0, Math.floor(((t - (now - 86400000)) / 86400000) * 10)));
          bins[idx] += 1;
        }
      });
      const meta = `${leads} lead${leads === 1 ? '' : 's'}${area.kind === 'dynamic' ? ' · auto region' : ''}${facets.score ? ` · score ${facets.score}` : ''}`;
      return `<button class="watch-card${active ? ' is-active' : ''}" type="button" data-area-id="${esc(area.id)}" aria-pressed="${active ? 'true' : 'false'}" title="${esc(meta)}">
        <span class="watch-main"><span class="watch-name">${esc(areaLabel(area))}</span><span class="watch-meta">${esc(meta)}</span></span>
        <span class="watch-spark">${sparklineSvg(bins, active)}</span>
      </button>`;
    }).join('');
  }

  function renderLiveSignalFeed() {
    const host = $('#live-signal-list');
    const count = $('#live-signal-count');
    if (!host || !state.data) return;
    syncFilterControls('events');
    const f = state.filters.events;
    const all = visibleEvents().filter((event) => event.observed_at);
    const filtered = all.filter((event) =>
      textMatch(f.q, eventSearchText(event))
      && timeMatch(event.observed_at, f.time)
      && optionMatch(f.source, event.source)
      && optionMatch(f.category, event.category)
    );
    const events = sortEventRows(filtered, f.sort);
    const active = scopeFiltersActive('events');
    if (count) count.textContent = active ? `${events.length}/${all.length}` : String(events.length);
    if (!events.length) {
      host.innerHTML = active
        ? emptyFeedHtml('No matching events', 'No events match the current search or filters. Change or reset them.')
        : emptyFeedHtml('No live events', 'No raw signal matches the enabled feeds.');
      return;
    }
    const shown = events.slice(0, state.signalLimit);
    const remaining = events.length - shown.length;
    const more = remaining > 0
      ? `<button class="filter-more" type="button" data-signal-more>Show ${Math.min(10, remaining)} more<span>${remaining} left</span></button>`
      : '';
    const cards = shown.map((event) => {
      const time = parseDate(event.observed_at).toISOString().slice(11, 19);
      const source = shortSourceName(event.source_name || event.source).toUpperCase();
      const place = event.location_name && event.location_name !== 'Unnamed location'
        ? event.location_name : catLabel(event.category);
      return `<button class="signal-card" type="button" data-event-id="${esc(event.id)}" title="${esc(event.title)}">
        <span class="signal-top"><span class="signal-time">${esc(time)}</span><span class="signal-sep">|</span><span class="signal-source" style="--cat:${catColor(event.category)}">${esc(source)}</span></span>
        <span class="signal-title">${esc(event.title)}</span>
        <span class="signal-loc">${esc(place)}</span>
      </button>`;
    }).join('');
    host.innerHTML = cards + more;
  }

  function renderHeaderStatus() {
    if (!state.data) return;
    const wired = (state.data.sources || []).filter((source) => source.status === 'wired');
    const activeProxies = wired.filter((source) => sourceOn(source.id) && source.latest_run && source.latest_run.status === 'ok').length;
    const proxyEl = $('#proxy-count');
    if (proxyEl) proxyEl.textContent = String(activeProxies);
    const watchEl = $('#watch-count');
    if (watchEl) watchEl.textContent = String(watchTargets().length);
  }

  function mapSourceGroupIds(group) {
    return (state.data?.sources || [])
      .filter((source) => source.status === 'wired' && group.match.test(`${source.id} ${source.name}`))
      .map((source) => source.id);
  }

  function renderMapSourceChips() {
    const host = $('#map-source-chips');
    if (!host || !state.data) return;
    const chips = MAP_SOURCE_GROUPS.map((group) => {
      const ids = mapSourceGroupIds(group);
      if (!ids.length) return '';
      const active = ids.some((id) => sourceOn(id));
      return `<button class="map-chip${active ? '' : ' is-off'}" type="button" data-source-group="${esc(group.key)}" style="--chip-color:${group.color}" aria-pressed="${active ? 'true' : 'false'}" title="Toggle ${esc(group.label)} source${ids.length === 1 ? '' : 's'}">${esc(group.label)}</button>`;
    }).filter(Boolean);
    chips.push('<span class="map-chip is-static" title="Static exposure reference appears on hot zones, automatic regions and area reports">EXPOSURE</span>');
    host.innerHTML = chips.join('');
  }

  function triageEventKey(event) {
    const text = `${event.source_name || ''} ${event.source || ''}`.toLowerCase();
    const category = String(event.category || '');
    if (/firms/.test(text) || category === 'thermal') return 'thermal';
    if (/adsb|opensky|faa/.test(text) || category === 'air') return 'aviation';
    if (/portwatch|ndbc|coops|\bais\b|maritime|vessel/.test(text) || category === 'maritime') return 'maritime';
    if (/usgs|emsc|quake|seismic/.test(text) || category === 'seismic') return 'seismic';
    if (/nexrad|radar/.test(text)) return 'rf';
    if (/ioda/.test(text) || category === 'outage') return 'internet';
    if (/meteo|weather|lightning|copernicus/.test(text) || category === 'weather' || category === 'lightning') return 'weather';
    return 'other';
  }

  function renderTriageTimeline() {
    const host = $('#triage-matrix');
    const note = $('#triage-note');
    if (!host) return;
    if (!state.data) { host.innerHTML = ''; return; }
    const all = visibleEvents().filter((event) => event.observed_at);
    const keysPresent = new Set(all.map((event) => triageEventKey(event)));
    const rows = [...TRIAGE_ROWS, ...OPTIONAL_TRIAGE_ROWS.filter((row) => keysPresent.has(row.key))];
    const times = all.map((event) => parseDate(event.observed_at).getTime()).filter((value) => Number.isFinite(value));
    const latest = times.length ? Math.max(...times) : Date.now();
    let endMs = Date.now();
    if (times.length && latest < endMs - 86400000) endMs = latest + 3600000;
    const startMs = endMs - 86400000;
    const selected = getSelected();
    let winStart = null, winEnd = null;
    if (selected && selected.window_start && selected.window_end) {
      const a = parseDate(selected.window_start).getTime();
      const b = parseDate(selected.window_end).getTime();
      if (Number.isFinite(a) && Number.isFinite(b)) {
        const pad = Math.max(0, b - a) < 60000 ? 30 * 60000 : 0;
        const s = Math.max(startMs, a - pad), e = Math.min(endMs, b + pad);
        if (e > s) { winStart = s; winEnd = e; }
      }
    }
    const ticks = all.filter((event) => {
      const t = parseDate(event.observed_at).getTime();
      return t >= startMs && t <= endMs;
    });
    if (note) {
      note.textContent = selected && winStart != null
        ? `Correlated window · ${fmtWindow(selected.window_start, selected.window_end)}`
        : `${ticks.length} live event${ticks.length === 1 ? '' : 's'} · last 24 h window`;
    }
    const axisTimes = [0, 0.25, 0.5, 0.75, 1].map((fraction) => new Date(startMs + fraction * 86400000).toISOString().slice(11, 16));
    const winStyle = winStart != null
      ? `left:${(((winStart - startMs) / 86400000) * 100).toFixed(2)}%;width:${Math.max(2, ((winEnd - winStart) / 86400000) * 100).toFixed(2)}%`
      : '';
    const rowHtml = rows.map((row) => {
      const rowEvents = ticks.filter((event) => triageEventKey(event) === row.key);
      const marks = rowEvents.map((event) => {
        const t = parseDate(event.observed_at).getTime();
        const pct = Math.min(100, Math.max(0, ((t - startMs) / 86400000) * 100));
        const title = `${parseDate(event.observed_at).toISOString().slice(11, 19)} UTC · ${event.source_name || event.source} · ${event.title}`;
        return `<button class="triage-tick" type="button" data-event-id="${esc(event.id)}" style="left:${pct.toFixed(2)}%;--tick:${row.color}" title="${esc(title)}" aria-label="${esc(title)}"></button>`;
      }).join('');
      return `<div class="triage-row"><div class="triage-row-label"><span class="triage-dot" style="--c:${row.color}"></span>${esc(row.label)}</div><div class="triage-track">${winStyle ? `<span class="triage-window-seg" style="${winStyle}"></span>` : ''}${marks}</div></div>`;
    }).join('');
    host.innerHTML = `<div class="triage-rows">${rowHtml}</div>
      <div class="triage-axis-row"><span></span><div class="triage-axis">${axisTimes.map((label, index) => `<span>${esc(label)}${index === axisTimes.length - 1 ? ' UTC' : ''}</span>`).join('')}</div></div>`;
  }

  function setSourcesEnabled(ids, enabled) {
    if (!ids.length) return;
    ids.forEach((id) => { state.sourcesOn[id] = enabled; });
    const selected = getSelected();
    if (selected && !alertVisibleBySource(selected)) state.selectedId = null;
    renderSources();
    renderFeeds();
    renderLegend();
    renderMapLayers();
    renderDetail();
    renderWatchTargets();
    renderLiveSignalFeed();
    renderMapSourceChips();
    renderHeaderStatus();
    renderTriageTimeline();
  }

  function fmtPopulation(value) {
    const n = Number(value || 0);
    if (!Number.isFinite(n)) return '0';
    if (n >= 1000000) return `${(n / 1000000).toFixed(n >= 10000000 ? 1 : 2)}M`;
    if (n >= 1000) return `${Math.round(n / 1000)}k`;
    return String(Math.round(n));
  }

  function fmtKm(value) {
    const n = Number(value);
    return Number.isFinite(n) ? `${n.toFixed(1)} km` : '';
  }

  function exposureItemText(kind, item) {
    const name = item.name || 'Unnamed';
    const km = fmtKm(item.distance_km);
    if (kind === 'airports') {
      return `${name}${item.iata_code ? ` (${item.iata_code})` : ''} · ${km}`;
    }
    if (kind === 'power_plants') {
      const details = [];
      if (item.capacity_mw != null) details.push(`${Number(item.capacity_mw).toLocaleString()} MW`);
      if (item.fuel) details.push(item.fuel);
      return `${name}${details.length ? ` (${details.join(' · ')})` : ''} · ${km}`;
    }
    if (kind === 'hospitals') {
      return `${name}${item.country ? `, ${item.country}` : ''} · ${km}`;
    }
    return `${name} · ${km}`;
  }

  function exposureItemsHtml(layer, kind, radius) {
    const items = layer && Array.isArray(layer.items) ? layer.items : [];
    const total = Number((layer && layer.total) || 0);
    if (!items.length) {
      return `<span class="exposure-none">None within ${esc(radius)} km in static list (unknown, not zero).</span>`;
    }
    const list = items.map((item) => `<span class="exposure-item">${esc(exposureItemText(kind, item))}</span>`).join('');
    const more = total > items.length ? `<span class="exposure-more">Showing nearest ${items.length} of ${total}</span>` : '';
    return `${list}${more}`;
  }

  function exposurePopulationText(population, radius) {
    const pop = population || {};
    const count = Number(pop.places_count || 0);
    if (!count) return `None within ${esc(radius)} km in static city list (unknown, not zero).`;
    const places = Array.isArray(pop.places) ? pop.places : [];
    const names = places.map((item) => `${item.name} (${fmtKm(item.distance_km)})`).join(', ');
    return `~${esc(fmtPopulation(pop.estimate))} from ${esc(count)} populated place(s)${names ? `; largest: ${esc(names)}` : ''}`;
  }

  function exposureSummaryLine(exposure) {
    if (!exposure || exposure.kind !== 'static_reference') return '';
    const radius = Number(exposure.radius_km || 50);
    const count = (layer) => Number((layer && layer.total) || 0);
    return `Static ${radius} km: ${count(exposure.ports)} port(s) · ${count(exposure.airports)} airport(s) · ${count(exposure.power_plants)} power plant(s) · ${count(exposure.hospitals)} hospital(s) · pop ~${fmtPopulation((exposure.population || {}).estimate || 0)}`;
  }

  function exposureSectionHtml(exposure) {
    if (!exposure || exposure.kind !== 'static_reference') return '';
    const radius = Number(exposure.radius_km || 50);
    const rows = [
      ['ports', 'Ports'],
      ['airports', 'Airports'],
      ['power_plants', 'Power plants'],
      ['hospitals', 'Hospitals'],
    ].map(([kind, label]) => `<div class="exposure-row"><span class="eyebrow">${esc(label)} within ${esc(radius)} km</span><div class="exposure-values">${exposureItemsHtml(exposure[kind], kind, radius)}</div></div>`).join('');
    const caveats = (exposure.caveats || []).map((caveat) => `<li>${esc(caveat)}</li>`).join('');
    return `<section class="detail-section exposure-section">
      <h3>Area exposure <span class="micro">STATIC REFERENCE</span></h3>
      <p class="area-map-note">Reference date ${esc(exposure.reference_date || '')} · straight-line distance within ${esc(radius)} km. This is not live status or a damage assessment.</p>
      <div class="exposure-grid">${rows}<div class="exposure-row"><span class="eyebrow">Population within ${esc(radius)} km</span><div class="exposure-values"><span class="exposure-item">${exposurePopulationText(exposure.population, radius)}</span></div></div></div>
      ${caveats ? `<ul class="detail-gaps">${caveats}</ul>` : ''}
      ${exposure.source_note ? `<p class="exposure-source">${esc(exposure.source_note)}</p>` : ''}
    </section>`;
  }

  function nearbyExposureShell(body) {
    return `<section class="detail-section exposure-nearby">
      <h3>Nearby high-exposure assets <span class="micro">STATIC REFERENCE</span></h3>
      ${body}
    </section>`;
  }

  function nearbyExposureHtml(exposure) {
    if (!exposure || exposure.kind !== 'static_reference') return '';
    const radius = Number(exposure.radius_km || 50);
    const items = [];
    ['ports', 'airports', 'power_plants', 'hospitals'].forEach((kind) => {
      ((exposure[kind] && exposure[kind].items) || []).forEach((item) => {
        items.push({ ...item, _kind: kind });
      });
    });
    const kindOrder = { ports: 0, airports: 1, power_plants: 2, hospitals: 3 };
    items.sort((a, b) => (kindOrder[a._kind] - kindOrder[b._kind]) || (Number(a.distance_km) - Number(b.distance_km)));
    const list = items.length
      ? `<div class="nearby-asset-list">${items.slice(0, 5).map((item) => `<div class="nearby-asset" title="${esc(item._kind.replace(/_/g, ' '))}"><span class="nearby-asset-name">${esc(item.name || 'Unnamed')}</span><span class="nearby-asset-km">${esc(fmtKm(item.distance_km))}</span></div>`).join('')}</div>`
      : `<p class="area-map-note">No listed assets within ${esc(radius)} km (unknown, not zero).</p>`;
    return nearbyExposureShell(`${list}<p class="area-map-note">Within ${esc(radius)} km straight-line · reference date ${esc(exposure.reference_date || '')} · not live status.</p>`);
  }

  function leadExposureKey(alert) {
    return `${Number(alert.lat).toFixed(2)},${Number(alert.lon).toFixed(2)}`;
  }

  function hydrateLeadExposure(alert) {
    const slot = $('#lead-exposure-slot');
    if (!slot || alert.lat == null || alert.lon == null) return;
    const key = leadExposureKey(alert);
    const cached = state.exposureCache[key];
    if (cached) { slot.innerHTML = nearbyExposureHtml(cached); return; }
    fetchJSON(`/api/exposure?lat=${encodeURIComponent(alert.lat)}&lon=${encodeURIComponent(alert.lon)}`)
      .then((data) => {
        state.exposureCache[key] = data;
        const current = $('#lead-exposure-slot');
        if (current && state.selectedId === alert.id) current.innerHTML = nearbyExposureHtml(data);
      })
      .catch(() => {
        const current = $('#lead-exposure-slot');
        if (current && state.selectedId === alert.id) {
          current.innerHTML = nearbyExposureShell('<p class="area-map-note">Static reference is unavailable for this point.</p>');
        }
      });
  }

  function renderDynamicRegions() {
    const block = $('#dynamic-region-block');
    const host = $('#dynamic-region-list');
    const count = $('#dynamic-region-count');
    if (!block || !host) return;
    const regions = regionAreas().filter((area) => area.kind === 'dynamic');
    block.hidden = regions.length === 0;
    if (count) count.textContent = String(regions.length);
    host.innerHTML = regions.map((area) => {
      const multi = (area.categories || []).length >= 2;
      const metrics = area.metrics || {};
      const hazards = Array.isArray(metrics.hazard_labels) ? metrics.hazard_labels : [];
      const contextCount = Number(metrics.context_events || 0);
      const detail = `${metrics.thermal_hotspots || 0} hotspot(s) · ${metrics.seismic_events || 0} quake(s)`
        + (contextCount ? ` · ${contextCount} context` : '')
        + (hazards.length ? ` · Natural hazard: ${hazards.join(', ')}` : '');
      const exposureLine = exposureSummaryLine(area.exposure);
      return `<button class="alert-card dynamic-region-card" type="button" data-area-id="${esc(area.id)}" aria-pressed="${area.id === state.selectedAreaId}">
        <span class="alert-top"><span class="tier-chip ${multi ? 'multi-source' : 'unconfirmed'}">${multi ? '<i></i>Auto · multi-domain' : 'Auto · single domain'}</span><span class="nearby-dist">${esc(area.score ?? 0)}/100</span></span>
        <span class="alert-title">${esc(areaLabel(area))}</span>
        <span class="alert-loc">${ICON_PIN}${esc(detail)}</span>
        ${exposureLine ? `<span class="alert-loc exposure-line">${esc(exposureLine)}</span>` : ''}
      </button>`;
    }).join('');
  }

  function renderWatchlist() {
    const block = $('#watchlist-block');
    const host = $('#watchlist-list');
    const count = $('#watchlist-count');
    if (!block || !host || !state.data) return;
    const watch = state.data.watchlist || {};
    const sample = Array.isArray(watch.sample) ? watch.sample : [];
    const total = Number(watch.count || 0);
    block.hidden = total === 0;
    if (count) count.textContent = String(total);
    host.innerHTML = sample.map((entry) => `<div class="layer-row source-row" title="${esc(entry.summary || '')}">
        <span class="layer-row-body"><span class="layer-row-name">${esc(entry.name)}</span><span class="layer-row-sub">${esc([entry.entity_type, entry.program].filter(Boolean).join(' · ') || 'OFAC SDN')}</span></span>
      </div>`).join('');
  }

  function renderLegend() {
    const data = state.data;
    const pointCats = [...new Set(visibleEvents().filter((event) => event.location_precision === 'point').map((event) => event.category))];
    const order = ['thermal', 'seismic', 'news', 'outage', 'maritime', 'air', 'other'];
    const ordered = order.filter((category) => pointCats.includes(category));
    const items = [];
    if (data.alerts.some(alertVisibleBySource)) items.push('<span class="legend-item"><i class="legend-ring"></i>Corroborated alert</span>');
    ordered.forEach((category) => {
      items.push(`<span class="legend-item"><i class="legend-dot" data-shape="${catShape(category)}" style="--cat:${catColor(category)}"></i>${esc(catLabel(category))}</span>`);
    });
    if (!items.length) items.push('<span class="legend-item" style="color:var(--faint)">No point telemetry in view</span>');
    $('#legend-items').innerHTML = items.join('');
    const n = data.metrics.nonspatial_events;
    $('#map-nonspatial').textContent = n > 0
      ? `${n} AOI-scoped signal${n === 1 ? '' : 's'} without point geometry — not plotted`
      : 'All signals in view have point geometry';
  }

  // ---------- detail rail ----------
  function sourcePillsHtml(alert) {
    const seen = new Map();
    (alert.events || []).forEach((event) => {
      if (!seen.has(event.source)) seen.set(event.source, { name: event.source_name, category: event.category });
    });
    return Array.from(seen.values()).map((info) =>
      `<span class="source-pill"><i style="--cat:${catColor(info.category)}"></i>${esc(info.name)}</span>`
    ).join('');
  }

  function breakdownHtml(alert) {
    const b = alert.score_breakdown || {};
    const chips = [`Base ${b.base ?? 0}`];
    if (b.convergence) chips.push(`Convergence +${b.convergence}`);
    if (b.proximity) chips.push(`Proximity +${b.proximity}`);
    if (b.recency) chips.push(`Recency +${b.recency}`);
    chips.push(`Score ${alert.score}`);
    return `<div class="breakdown-row">${chips.map((chip, index) =>
      `<span class="breakdown-chip ${index === chips.length - 1 ? 'total' : ''}">${esc(chip)}</span>`
    ).join('')}</div>`;
  }

  function evidenceHtml(alert) {
    const allEvents = alert.events || [];
    const shown = allEvents.slice(0, 10);
    const more = allEvents.length > shown.length
      ? `<p class="evidence-more">Showing the latest ${shown.length} of ${allEvents.length} evidence item(s).</p>`
      : '';
    const items = shown.map((event) => {
      const color = catColor(event.category);
      const place = event.location_precision === 'point' && event.lat != null && event.lon != null
        ? fmtCoord(event.lat, event.lon)
        : 'AOI-scoped · no point geometry';
      const link = event.url
        ? `<a href="${safeUrl(event.url)}" target="_blank" rel="noopener noreferrer">Open source ${ICON_EXT}</a>`
        : '';
      return `
        <li class="evidence-item">
          <span class="ev-rail"><i class="ev-dot" style="--cat:${color}"></i></span>
          <div class="ev-body">
            <div class="ev-top"><span class="ev-source" style="--cat:${color}">${esc(event.source_name)}</span><span class="ev-age">${esc(humanizeAge(event.freshness_seconds))}</span></div>
            <div class="ev-title">${esc(event.title)}</div>
            <p class="ev-summary">${esc(event.summary)}</p>
            <div class="ev-foot"><span>${esc(fmtDayTime(event.observed_at))}</span><span>${esc(place)}</span>${link}</div>
          </div>
        </li>`;
    }).join('');
    return `<ol class="evidence-list">${items}</ol>${more}`;
  }

  function linkGraphSvg(alert) {
    const all = alert.events || [];
    const events = all.slice(0, 7);
    if (!events.length) return '';
    const W = 340, H = 236, cx = 170, cy = 116, rx = 112, ry = 70;
    const n = events.length;
    const lines = [];
    const nodes = [];
    events.forEach((event, index) => {
      const angle = -Math.PI / 2 + (index * 2 * Math.PI) / Math.max(n, 1);
      const x = n === 1 ? cx : cx + Math.cos(angle) * rx;
      const y = n === 1 ? cy - ry : cy + Math.sin(angle) * ry;
      const color = catColor(event.category);
      const ctrlX = (cx + x) / 2 + (index % 2 === 0 ? 1 : -1) * 12;
      const ctrlY = (cy + y) / 2 - 6;
      lines.push(`<path class="edge" d="M ${cx} ${cy} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}" stroke="${color}"/>`);
      const label = `${shortSourceName(event.source_name)} · ${shortAge(event.freshness_seconds)}`;
      nodes.push(`<g><circle class="node-halo" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="13" stroke="${color}"/><text class="node-letter" x="${x.toFixed(1)}" y="${(y + 3.2).toFixed(1)}" text-anchor="middle" fill="${color}">${esc(categoryLetter(event.category))}</text><text class="node-label" x="${x.toFixed(1)}" y="${(y + 26).toFixed(1)}">${esc(label)}</text></g>`);
    });
    const centerColor = alert.tier === 'multi-source' ? '#ff6b4b' : '#f3c969';
    return `<svg class="link-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Link graph: alert ${esc(alert.id)} connected to ${all.length} source events">
      <circle class="grid-ring" cx="${cx}" cy="${cy}" r="44"/>
      <circle class="grid-ring" cx="${cx}" cy="${cy}" r="98"/>
      ${lines.join('')}
      <circle cx="${cx}" cy="${cy}" r="29" fill="rgba(9,14,15,.72)" stroke="rgba(214,235,222,.06)"/>
      <circle class="center-outer" cx="${cx}" cy="${cy}" r="23" stroke="${centerColor}"/>
      <text class="center-score" x="${cx}" y="${cy + 2}">${esc(alert.score)}</text>
      <text class="center-label" x="${cx}" y="${cy + 14}">OF 100</text>
      ${nodes.join('')}
    </svg>`;
  }

  function areaIncidentListHtml(incidents) {
    if (!incidents.length) {
      return '<div class="area-empty"><strong>No incidents in this area</strong><p>Nothing matches this area in the current dataset. The map still fits the area boundary.</p></div>';
    }
    return `<div class="card-stack compact">${incidents.map((alert) => alertCardHtml(alert, true)).join('')}</div>`;
  }

  function areaSectionHtml(area) {
    const incidents = areaIncidents(area);
    return `
      <section class="detail-section area-section">
        <div class="area-section-head">
          <h3>Incidents in this area <span class="section-count">${incidents.length}</span></h3>
          <button class="area-report-link" type="button" data-action="open-area" data-area-id="${esc(area.id)}">Area report</button>
        </div>
        ${areaIncidentListHtml(incidents)}
      </section>`;
  }

  function renderAreaReport(area) {
    const host = $('#detail-content');
    if (!host) return;
    const incidents = areaIncidents(area);
    const multi = incidents.filter((alert) => alert.tier === 'multi-source').length;
    const unconfirmed = incidents.length - multi;
    const rawCount = areaRawCount(area);
    const metrics = area.metrics || {};
    const hazardLabels = Array.isArray(metrics.hazard_labels) ? metrics.hazard_labels : [];
    const gaps = (area.local_gaps && area.local_gaps.length ? area.local_gaps : ((state.data && state.data.data_gaps) || [])).slice(0, 3);
    const kindLabel = area.kind === 'calibration' ? 'Calibration pack' : area.kind === 'hot_zone' ? 'Hot zone' : area.kind === 'dynamic' ? 'Automatic region' : area.kind === 'global_watch' ? 'Global watch' : 'Area';
    const hasGeometry = Array.isArray(area.polygon) && area.polygon.length >= 3;
    const placeNames = (area.places || []).map((place) => place.name).filter(Boolean);
    host.innerHTML = `
      <div class="detail-scroll">
        <div class="detail-top">
          <div class="detail-crumb"><span class="eyebrow">Area report</span><span class="detail-id">${esc(area.pir_id || area.id)}</span></div>
          <button class="icon-btn detail-close" type="button" data-action="close-detail" aria-label="Close detail">×</button>
        </div>
        <div class="detail-hero">
          <div class="detail-hero-main">
            <span class="eyebrow area-kind">${esc(kindLabel)}</span>
            <h2 class="detail-title">${esc(areaLabel(area))}</h2>
          </div>
          <div class="area-count" title="${incidents.length} incident${incidents.length === 1 ? '' : 's'} in this area"><span>${incidents.length}</span><small>incidents</small></div>
        </div>
        <p class="detail-summary">${esc(area.question || area.intent || '')}</p>
        ${placeNames.length ? `<p class="area-places"><span class="eyebrow">Reference places</span>${esc(placeNames.join(' · '))}</p>` : ''}
        ${hazardLabels.length ? `<p class="area-places"><span class="eyebrow">Natural hazard context</span>${esc(hazardLabels.join(' · '))} — context only, not a strike attribution.</p>` : ''}
        <div class="area-facts">
          <span><b>${multi}</b> multi-source</span>
          <span><b>${unconfirmed}</b> unconfirmed</span>
          <span><b>${rawCount}</b> raw points</span>
          ${area.kind === 'dynamic' ? `<span><b>${Number(metrics.context_events || 0)}</b> nearby context</span>` : ''}
        </div>
        ${hasGeometry ? `<button class="area-map-btn" type="button" data-action="fit-area" data-area-id="${esc(area.id)}">Fit area on map</button>` : ''}
        <p class="area-map-note">${hasGeometry ? 'The map shows all incidents and raw points in this area.' : 'Unmatched points outside the enabled packs stay in the global watch view.'}</p>
        ${area.exposure ? exposureSectionHtml(area.exposure) : ''}
        <section class="detail-section">
          <h3>All incidents in this area <span class="section-count">${incidents.length}</span></h3>
          ${areaIncidentListHtml(incidents)}
        </section>
        <section class="detail-section">
          <h3>Area gaps</h3>
          <ul class="detail-gaps">${gaps.map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul>
          <p class="caveat-line">${hasGeometry ? (area.kind === 'dynamic' ? 'Automatic region boundary is generated from clustered global FIRMS and USGS/EMSC events. It drops off when the cluster falls below threshold; click any incident to open its report.' : 'Static area boundary is reference geometry, not telemetry. Click any incident to open its report and keep the map on this area.') : 'Global watch shows unmatched signals outside the enabled packs. It is not a geographic boundary. Click any incident to open its report.'}</p>
        </section>
      </div>`;
  }

  function emptyDetailHtml() {
    const data = state.data;
    let body = 'Click an anomaly in the list to locate it on the map. Click the map to see anomalies close by.';
    if (data && data.mode === 'live') {
      body = (data.runs || []).length
        ? 'No point-anchored alert is stored for the live dataset. Raw signals and collection gaps remain visible.'
        : 'No live collection has run yet. Poll the wired public feeds to populate this view.';
    }
    if (data && state.data && allAlerts().some(alertVisibleBySource)) {
      body = 'Pick a discovery lead from the live signal feed, anomaly list or map to open its report.';
    }
    const action = data && data.mode === 'live'
      ? `<button class="btn-ghost" type="button" data-action="collect">${state.collectRunning ? 'Collecting…' : 'Collect live'}</button>`
      : '';
    return `<div class="detail-empty"><div class="detail-empty-icon">${ICON_RADAR}</div><h3>No discovery lead selected</h3><p>${esc(body)}</p>${action}</div>`;
  }

  function renderNearbyPanel() {
    const host = $('#detail-content');
    const probe = state.nearby;
    if (!host || !probe) return;
    const items = nearbyAlerts();
    const radii = [50, 150, 400];
    const list = items.length
      ? `<div class="card-stack compact nearby-list">${items.map((item) => {
          const alert = item.alert;
          const km = item.km < 1 ? '<1' : String(Math.round(item.km));
          const multi = alert.tier === 'multi-source';
          return `<button class="alert-card nearby-card ${multi ? 'tier-multi' : ''}" type="button" data-alert-id="${esc(alert.id)}" aria-pressed="false">
            <span class="alert-top"><span class="tier-chip ${multi ? 'multi-source' : 'unconfirmed'}">${multi ? '<i></i>Corroborated' : 'Unconfirmed'}</span><span class="nearby-dist">${km} km</span></span>
            <span class="alert-title">${esc(alert.title)}</span>
            <span class="alert-loc">${ICON_PIN}${esc(alert.location_name)}</span>
            <span class="alert-sources">${sourceTagsHtml(alert)}</span>
          </button>`;
        }).join('')}</div>`
      : '<div class="area-empty"><strong>No anomalies this close</strong><p>No visible anomaly lies inside this circle. Pick a larger radius or turn on more data sources.</p></div>';
    host.innerHTML = `
      <div class="detail-scroll">
        <div class="detail-top">
          <div class="detail-crumb"><span class="eyebrow">Map point</span><span class="detail-id">${esc(fmtCoord(probe.lat, probe.lon))}</span></div>
          <button class="icon-btn detail-close" type="button" data-action="close-detail" aria-label="Close detail">×</button>
        </div>
        <div class="detail-hero">
          <div class="detail-hero-main">
            <span class="eyebrow area-kind">Nearby anomalies</span>
            <h2 class="detail-title">${items.length} within ${esc(probe.radius)} km</h2>
          </div>
        </div>
        <p class="detail-summary">Click an anomaly to open its report and center the map on it. Only data sources that are toggled on are included.</p>
        <div class="nearby-radius" role="group" aria-label="Search radius">
          ${radii.map((r) => `<button class="filter-chip ${r === probe.radius ? 'is-active' : ''}" type="button" data-nearby-radius="${r}">${r} km</button>`).join('')}
        </div>
        ${list}
      </div>`;
  }

  function renderDetail() {
    const host = $('#detail-content');
    if (!host) return;
    if (state.detailMode === 'nearby' && state.nearby) { renderNearbyPanel(); return; }
    if (state.detailMode === 'area') {
      const area = getArea(state.selectedAreaId);
      if (area) { renderAreaReport(area); return; }
    }
    const alert = getSelected();
    if (!alert) { host.innerHTML = emptyDetailHtml(); return; }
    const data = state.data;
    const area = state.selectedId ? areaForAlert(alert) : currentArea();
    const isMulti = alert.tier === 'multi-source';
    const windowText = fmtWindow(alert.window_start, alert.window_end);
    const place = nearestPlace(alert.lat, alert.lon, area);
    const coordText = fmtCoord(alert.lat, alert.lon);
    const placeText = place ? `${place.name}${place.km > 1 ? ` · ${Math.round(place.km)} km` : ''}` : '';
    const gaps = (data.data_gaps || []).slice(0, 3);
    const caveat = isMulti
      ? 'Collection cue only. Correlation does not establish intent, authorship, or that a strike occurred.'
      : 'Unconfirmed raw signal. Do not brief as a confirmed event.';
    const moreCount = Math.max(0, (alert.events || []).length - 7);
    const rationale = alert.rationale || [];
    const shownRationale = rationale.slice(0, 4);
    const extraRationale = rationale.slice(4);
    host.innerHTML = `
      <div class="detail-scroll">
        <div class="detail-top">
          <div class="detail-crumb"><span class="eyebrow">Discovery lead</span><span class="detail-id">#${esc(alert.id)}</span></div>
          <button class="icon-btn detail-close" type="button" data-action="close-detail" aria-label="Close detail">×</button>
        </div>
        <div class="detail-hero">
          <div class="detail-hero-main">
            ${tierChip(alert.tier)}
            <h2 class="detail-title">${esc(alert.title)}</h2>
            <div class="lead-confidence${isMulti ? ' is-high' : ''}"><span class="lead-confidence-dot"></span>${isMulti ? 'High confidence' : 'Unconfirmed'} · ${esc(alert.score)}% score</div>
          </div>
          <div class="score-dial ${isMulti ? 'is-multi' : ''}" style="--score:${esc(alert.score)}" title="Corroboration score ${esc(alert.score)} of 100"><span>${esc(alert.score)}</span><small>/100</small></div>
        </div>
        <div class="detail-meta">
          <span>${ICON_PIN}${esc(alert.location_name)}</span>
          <span>${ICON_CLOCK}${esc(windowText)}</span>
        </div>
        <div class="detail-where">
          <span class="eyebrow">Location context</span>
          <div class="where-row"><b>${esc(alert.location_name || 'Unnamed location')}</b>${coordText ? `<span>${esc(coordText)}</span>` : ''}</div>
          ${placeText ? `<div class="where-row"><span>Nearest reference place</span><b>${esc(placeText)}</b></div>` : ''}
          ${area ? `<div class="where-row"><span>Area</span><button class="area-inline-link" type="button" data-action="open-area" data-area-id="${esc(area.id)}">${esc(areaLabel(area))}</button></div>` : ''}
        </div>
        <p class="detail-summary">${esc(alert.summary)}</p>
        <div class="detail-sources">${sourcePillsHtml(alert)}</div>

        <section class="detail-section">
          <h3>Hypothesis assessment <span class="micro">CUE LOGIC</span></h3>
          <p class="assessment-note">Rule-based cue fit, not an ACH matrix or a finding of intent.</p>
          <ul class="rationale-list">${shownRationale.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>
          ${extraRationale.length ? `<details class="rationale-more"><summary>Show ${extraRationale.length} more cue check${extraRationale.length === 1 ? '' : 's'}</summary><ul class="rationale-list">${extraRationale.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></details>` : ''}
          ${breakdownHtml(alert)}
        </section>

        ${area && area.exposure
          ? nearbyExposureHtml(area.exposure)
          : (alert.lat != null && alert.lon != null
            ? `<div id="lead-exposure-slot">${nearbyExposureHtml(state.exposureCache[leadExposureKey(alert)]) || nearbyExposureShell('<p class="area-map-note">Loading static reference…</p>')}</div>`
            : '')}

        <section class="detail-section">
          <h3>Evidence chain <span class="section-count">${(alert.events || []).length}</span></h3>
          ${evidenceHtml(alert)}
        </section>

        <section class="detail-section">
          <h3>Link analysis <span class="micro">ALERT → SOURCES</span></h3>
          <div class="link-graph">
            ${linkGraphSvg(alert)}
            <div class="link-graph-caption">Alert node ties to ${(alert.events || []).length} normalized event${(alert.events || []).length === 1 ? '' : 's'}${moreCount ? ` (first 7 shown)` : ''}. Repeated items from one feed stay one source for tiering.</div>
          </div>
        </section>

        ${area ? areaSectionHtml(area) : ''}

        <section class="detail-section">
          <h3>Collection gaps</h3>
          <ul class="detail-gaps">${gaps.map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul>
          <p class="caveat-line">${esc(caveat)}</p>
        </section>

        <section class="detail-section">
          <h3>Analyst triage ${verdictPillHtml(state.alertFeedback && state.alertFeedback[alert.id] && state.alertFeedback[alert.id].verdict)}</h3>
          <p class="assessment-note">Grade this lead to separate signal from noise over time.</p>
          <div class="triage-verdict-row" role="group" aria-label="Grade this lead">
            <button class="triage-btn is-useful${(state.alertFeedback?.[alert.id]?.verdict === 'useful') ? ' is-active' : ''}" type="button" data-action="rate-alert" data-verdict="useful" data-alert-id="${esc(alert.id)}">Useful</button>
            <button class="triage-btn is-noise${(state.alertFeedback?.[alert.id]?.verdict === 'false_positive') ? ' is-active' : ''}" type="button" data-action="rate-alert" data-verdict="false_positive" data-alert-id="${esc(alert.id)}">False alarm</button>
            <button class="triage-btn is-gap${(state.alertFeedback?.[alert.id]?.verdict === 'gap') ? ' is-active' : ''}" type="button" data-action="rate-alert" data-verdict="gap" data-alert-id="${esc(alert.id)}">Data gap</button>
          </div>
        </section>

        <div class="lead-actions">
          ${area ? `<button class="lead-action is-primary" type="button" data-action="open-area" data-area-id="${esc(area.id)}">Open area report</button>` : ''}
          <button class="lead-action" type="button" data-action="fit-lead">Fit lead on map</button>
          <button class="lead-action" type="button" data-action="copy-summary">Copy lead summary</button>
          <button class="lead-action" type="button" data-action="open-brief">Open daily brief</button>
        </div>
      </div>`;
    hydrateLeadExposure(alert);
  }

  // ---------- tradecraft (Part 2) ----------
  const TC_TYPE_COLORS = {
    Person: '#62d4f2', Company: '#f3c969', Vessel: '#6fe3b6', Facility: '#ff8f6b',
    Domain: '#b59cff', Satellite: '#8fd1ff', Wallet: '#d6f36a',
  };
  const TC_STATUS = {
    triggered: ['alert', 'TRIGGERED'],
    partial: ['warn', 'NOT MET'],
    unconfirmed: ['warn', 'UNCONFIRMED'],
    queued_inputs_missing: ['warn', 'CUE QUEUED'],
    reference_only_inputs_missing: ['muted', 'MISSING INPUTS'],
    quiet: ['ok', 'QUIET'],
    storm: ['alert', 'STORM · SUPPRESS'],
    stale: ['warn', 'STALE'],
    unknown: ['muted', 'UNKNOWN'],
    'no-data': ['muted', 'NO DATA'],
    clear: ['muted', 'CLEAR'],
  };

  function tcTypeColor(type) { return TC_TYPE_COLORS[type] || '#a7b4b0'; }
  function tcStatusMeta(status) {
    return TC_STATUS[status] || ['muted', String(status || 'unknown').replace(/_/g, ' ').toUpperCase()];
  }
  function tcTruncate(value, max) {
    const text = String(value ?? '');
    return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
  }
  function tcShortName(name) {
    const cleaned = String(name || '')
      .replace(/\s*\(synthetic\)/i, '')
      .replace(/^Synthetic\s+/i, '')
      .replace(/\s*\(not OFAC\)/i, '')
      .replace(/\s+Ltd\.?/i, '')
      .replace(/\s+Holdings\b/i, '')
      .replace(/\.example$/i, '');
    return tcTruncate(cleaned, 17);
  }
  function tcClaimCode(id) {
    const match = /^clm-demo-(\d+)$/.exec(String(id || ''));
    return match ? `E${Number(match[1])}` : String(id || '').slice(-6).toUpperCase();
  }

  function tcGraphSvg(tc, selectedEntity) {
    const entities = tc.entities || [];
    if (!entities.length) return '';
    const links = tc.links || [];
    const slots = {
      Person: [62, 70], Company: [208, 70], Domain: [366, 70],
      Vessel: [120, 174], Facility: [330, 174], Satellite: [366, 174], Wallet: [62, 174],
    };
    const used = new Set();
    const pos = {};
    let extra = 0;
    entities.forEach((entity) => {
      const slot = slots[entity.entity_type];
      if (slot && !used.has(entity.entity_type)) {
        pos[entity.entity_id] = slot;
        used.add(entity.entity_type);
      } else {
        pos[entity.entity_id] = [62 + (extra % 3) * 150, 252 + Math.floor(extra / 3) * 62];
        extra += 1;
      }
    });
    const height = extra ? 252 + Math.ceil(extra / 3) * 62 : 232;
    const connected = new Set();
    if (selectedEntity) {
      connected.add(selectedEntity);
      links.forEach((link) => {
        if (link.src_id === selectedEntity) connected.add(link.dst_id);
        if (link.dst_id === selectedEntity) connected.add(link.src_id);
      });
    }
    const edges = links.map((link) => {
      const a = pos[link.src_id], b = pos[link.dst_id];
      if (!a || !b) return '';
      const dx = b[0] - a[0], dy = b[1] - a[1];
      const len = Math.hypot(dx, dy) || 1;
      const ux = dx / len, uy = dy / len;
      const x1 = a[0] + ux * 46, y1 = a[1] + uy * 27, x2 = b[0] - ux * 48, y2 = b[1] - uy * 28;
      const dim = selectedEntity && !(link.src_id === selectedEntity || link.dst_id === selectedEntity);
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      return `<g class="tc-edge${dim ? ' is-dim' : ''}"><line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" marker-end="url(#tc-arrow)"/><text x="${mx.toFixed(1)}" y="${(my - 4).toFixed(1)}" text-anchor="middle" class="tc-edge-label">${esc(String(link.relation).replace(/_/g, ' '))}</text></g>`;
    }).join('');
    const nodes = entities.map((entity) => {
      const p = pos[entity.entity_id];
      const color = tcTypeColor(entity.entity_type);
      const selected = selectedEntity === entity.entity_id;
      const dim = selectedEntity && !connected.has(entity.entity_id);
      return `<g class="tc-node${selected ? ' is-selected' : ''}${dim ? ' is-dim' : ''}" data-tc-entity="${esc(entity.entity_id)}" transform="translate(${p[0]},${p[1]})" tabindex="0" role="button" aria-label="${esc(entity.entity_type)} ${esc(entity.name)}">
        <rect x="-54" y="-22" width="108" height="44" rx="9" stroke="${color}" stroke-opacity=".55"/>
        <circle cx="-41" cy="-10" r="3" fill="${color}"/>
        <text x="-34" y="-7" class="tc-node-type" fill="${color}">${esc(String(entity.entity_type).toUpperCase())}</text>
        <text x="0" y="12" text-anchor="middle" class="tc-node-name">${esc(tcShortName(entity.name))}</text>
      </g>`;
    }).join('');
    return `<svg class="tc-graph" viewBox="0 0 440 ${height}" role="img" aria-label="Entity link graph">
      <defs><marker id="tc-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 8 4 0 8z" fill="#71847d"/></marker></defs>
      ${edges}${nodes}
    </svg>`;
  }

  function tcGateHtml(gate) {
    const pass = Boolean(gate && gate.passes);
    const groups = gate?.independent_groups ?? 0;
    const total = gate?.claims ?? 0;
    const duplicates = gate?.duplicate_claims ?? 0;
    return `<div class="tc-gate ${pass ? 'is-pass' : 'is-hold'}">
      <span class="tc-gate-badge">${pass ? 'GATE PASSED' : 'GATE HELD'}</span>
      <div class="tc-gate-text"><strong>${esc(groups)} independent group${groups === 1 ? '' : 's'}</strong><span>${esc(total)} claims${duplicates ? ` · ${esc(duplicates)} duplicate item deduped` : ''} · requires ${esc(gate?.required ?? 2)}+ groups</span></div>
    </div>`;
  }

  function tcEntityCardHtml(tc, selected) {
    const rows = (tc.entities || []).map((entity) => {
      const ids = Object.entries(entity.identifiers || {}).map(([key, value]) => `${key} ${value}`).join(' · ');
      const count = (tc.claims || []).filter((claim) => claim.entity_id === entity.entity_id).length;
      return `<button type="button" class="tc-entity-row${selected === entity.entity_id ? ' is-selected' : ''}" data-tc-entity="${esc(entity.entity_id)}" title="${esc((entity.source_list || []).join(' · '))}">
        <span class="tc-type-dot" style="background:${tcTypeColor(entity.entity_type)}"></span>
        <span class="tc-entity-info"><strong>${esc(entity.name)}</strong><span>${esc(entity.entity_type)}${ids ? ` · ${esc(ids)}` : ''}</span></span>
        <span class="tc-claim-count">${count}</span>
      </button>`;
    }).join('');
    const selectedEntity = (tc.entities || []).find((entity) => entity.entity_id === selected);
    return `
      <div class="tc-card-head"><div><span class="eyebrow">ENTITY NETWORK / FOLLOW THE MONEY</span><h2>Who is connected?</h2></div>${selectedEntity ? '<button type="button" class="tc-reset" data-tc-reset>Show all</button>' : ''}</div>
      <div class="tc-graph-wrap">${tcGraphSvg(tc, selectedEntity ? selected : null)}</div>
      <div class="tc-graph-caption">${selectedEntity ? `Filtered to <strong>${esc(selectedEntity.name)}</strong>. Click the node again to clear.` : 'Click a node to filter claims and the snapshot. Edges use the Part 2 relation vocabulary.'}</div>
      <div class="tc-entity-list">${rows}</div>
      <div class="tc-key">
        <div><b>Admiralty</b><span>A–F source reliability · 1–6 information credibility.</span></div>
        <div><b>Gate</b><span>2+ independent groups. A syndicated copy keeps the original group id and counts once.</span></div>
        <div><b>ACH</b><span>Fewest inconsistent claims ranks first. ACH supports judgement; it does not prove a hypothesis.</span></div>
      </div>`;
  }

  function tcAchHtml(tc, claims) {
    const caseDoc = tc.case;
    if (!caseDoc) return '<p class="tc-note">No ACH case is loaded.</p>';
    const resultsById = Object.fromEntries((caseDoc.ach?.results || []).map((result) => [result.id, result]));
    const hypotheses = (caseDoc.hypotheses || []).slice().sort((a, b) => (resultsById[a.id]?.rank ?? 99) - (resultsById[b.id]?.rank ?? 99));
    const headerCells = hypotheses.map((hyp) => `<th><span class="tc-hyp-rank">#${esc(resultsById[hyp.id]?.rank ?? '–')}</span><span class="tc-hyp-label">${esc(hyp.label || hyp.id)}</span></th>`).join('');
    const rows = claims.map((claim) => {
      const selected = claim.claim_id === state.tcClaimId;
      const cells = hypotheses.map((hyp) => {
        const value = (claim.ach_scores && claim.ach_scores[hyp.id]) || 'n/a';
        const glyph = value === 'consistent' ? '+' : value === 'inconsistent' ? '−' : '·';
        const title = `${hyp.id}: ${value === 'consistent' ? 'Consistent' : value === 'inconsistent' ? 'Inconsistent' : 'N/A'}`;
        return `<td class="tc-ach-cell is-${esc(value.replace('/', ''))}" title="${esc(title)}" aria-label="${esc(title)}">${glyph}</td>`;
      }).join('');
      return `<tr class="${selected ? 'is-selected' : ''}">
        <td class="tc-claim-cell"><button type="button" class="tc-claim-btn${selected ? ' is-selected' : ''}" data-tc-claim="${esc(claim.claim_id)}" title="${esc(claim.statement)}">
          <span class="tc-claim-top"><b>${esc(tcClaimCode(claim.claim_id))}</b><span class="tc-admiralty" title="${esc(claim.source_label || '')} — ${esc(claim.admiralty_source_label || '')}">${esc(claim.admiralty_source)}${esc(claim.admiralty_cred)}</span><span class="tc-group-tag">${esc(claim.independent_group_id)}</span></span>
          <span class="tc-claim-text">${esc(tcTruncate(claim.statement, 88))}</span>
        </button></td>
        ${cells}
      </tr>`;
    }).join('');
    const ranked = (caseDoc.ach?.results || []).slice().sort((a, b) => a.rank - b.rank);
    const rankCards = ranked.map((result) => `<div class="tc-rank-card${result.rank === 1 ? ' is-lead' : ''}">
      <div class="tc-rank-top"><span class="tc-rank-no">#${esc(result.rank)}</span><strong>${esc(result.label)}</strong><span class="tc-rank-counts">${esc(result.consistent_count)}C · ${esc(result.inconsistent_count)}I · ${esc(result.na_count)}N/A</span></div>
      <p>${esc(result.text)}</p>
    </div>`).join('');
    return `
      <div class="tc-case-head"><h2>${esc(caseDoc.title)}</h2><p>${esc(caseDoc.question)}</p></div>
      ${tcGateHtml(tc.gate)}
      <div class="tc-ach-legend"><span><i class="is-consistent">+</i>Consistent</span><span><i class="is-inconsistent">−</i>Inconsistent</span><span><i class="is-na">·</i>N/A</span><span class="tc-ach-count">${claims.length} claim${claims.length === 1 ? '' : 's'}${state.tcEntityId ? ' · filtered' : ''}</span></div>
      <div class="tc-matrix-wrap">
        <table class="tc-matrix">
          <thead><tr><th class="tc-claim-head">Evidence / Admiralty</th>${headerCells}</tr></thead>
          <tbody>${rows || `<tr><td colspan="${hypotheses.length + 1}" class="tc-matrix-empty">No claims for this entity.</td></tr>`}</tbody>
        </table>
      </div>
      <div class="tc-rank-head"><span class="eyebrow">ACH ranking</span><span class="micro">FEWEST INCONSISTENCIES FIRST; TIES TO MORE CONSISTENT</span></div>
      <div class="tc-rank-grid">${rankCards}</div>
      <p class="tc-note">${esc(tc.ach_method || '')}</p>`;
  }

  function tcTriggersHtml(tc) {
    return (tc.triggers || []).map((trigger) => {
      const meta = tcStatusMeta(trigger.status);
      const reasons = trigger.id === 'shadow-fleet' && (trigger.reasons || []).length
        ? `<ul class="tc-reasons">${trigger.reasons.map((reason) => `<li>${esc(reason)}</li>`).join('')}</ul>` : '';
      const missing = (trigger.missing || []).length && trigger.status !== 'triggered'
        ? `<div class="tc-missing"><b>Missing</b> ${trigger.missing.map((item) => esc(item)).join(' · ')}</div>` : '';
      return `<article class="tc-trigger${trigger.triggered ? ' is-triggered' : ''}">
        <div class="tc-trigger-head"><h3>${esc(trigger.name)}</h3><span class="tc-status-pill is-${meta[0]}">${esc(meta[1])}</span></div>
        <p>${esc(trigger.message)}</p>${reasons}${missing}
      </article>`;
    }).join('');
  }

  function tcKpHtml(sw) {
    const kp = sw.kp;
    const pct = kp == null ? 0 : Math.max(0, Math.min(100, (Number(kp) / 9) * 100));
    const thresholdPct = Math.max(0, Math.min(100, (Number(sw.threshold || 5) / 9) * 100));
    const statusMeta = sw.status === 'storm' ? ['is-storm', 'STORM · FILTER ACTIVE']
      : sw.status === 'quiet' ? ['is-quiet', 'QUIET · FILTER INACTIVE']
      : sw.status === 'stale' ? ['is-stale', 'STALE'] : ['is-unknown', 'UNKNOWN'];
    return `
      <div class="tc-card-head"><div><span class="eyebrow">SPACE WEATHER / EW FILTER</span><h2>Kp filter</h2></div><span class="tc-kp-status ${statusMeta[0]}">${statusMeta[1]}</span></div>
      <div class="tc-kp-readout"><span class="tc-kp-value">${kp == null ? '—' : esc(Number(kp).toFixed(1))}</span><div><span class="tc-kp-unit">Kp index</span><span class="tc-kp-sub">${sw.synthetic ? 'synthetic demo value' : 'live SWPC value'}</span></div><span class="tc-kp-thresh">storm ≥ ${esc(sw.threshold)}</span></div>
      <div class="tc-kp-bar" aria-hidden="true"><span class="tc-kp-fill" style="width:${pct.toFixed(1)}%"></span><span class="tc-kp-mark" style="left:${thresholdPct.toFixed(1)}%"></span></div>
      <div class="tc-kp-scale"><span>0</span><span>Kp scale 0–9</span><span>9</span></div>
      <p class="tc-kp-message">${esc(sw.message)}</p>
      <div class="tc-kp-note"><b>Rule</b><span>When Kp is ${esc(sw.threshold)} or higher, GNSS and RIPE-style outage cues are suppressed, not flagged as jamming. Quiet Kp never confirms an attack.</span></div>
      <div class="tc-kp-foot"><span>${sw.observed_at ? `observed ${esc(fmtDayTime(sw.observed_at))} · ${esc(humanizeAge(sw.freshness_seconds))}` : 'no observation stored'}</span><a href="https://www.swpc.noaa.gov/products/planetary-k-index" target="_blank" rel="noopener noreferrer">NOAA SWPC ↗</a></div>`;
  }

  function tcLiveSnapshotsHtml(tc) {
    const snaps = tc.snapshots || [];
    if (!snaps.length) return '';
    const items = snaps.slice(0, 6).map((snap) => `<article class="tc-live-snap">
      <div class="tc-snap-meta-head"><span class="tc-verified${snap.hash_verified ? ' is-ok' : ' is-bad'}">${snap.hash_verified ? 'HASH VERIFIED' : 'HASH MISMATCH'}</span><a href="${safeUrl(snap.url)}" target="_blank" rel="noopener noreferrer">${esc(snap.url)} ↗</a></div>
      <dl class="tc-meta-grid">
        <div><dt>captured_at</dt><dd>${esc(fmtDayTime(snap.captured_at))} <span>· ${esc(humanizeAge(snap.freshness_seconds))}</span></dd></div>
        <div><dt>hash (SHA-256)</dt><dd class="tc-hash">${esc(snap.snapshot_hash)}</dd></div>
        <div><dt>official status</dt><dd>${esc(snap.official_status)}</dd></div>
        <div><dt>capture</dt><dd>${snap.http_status == null ? 'supplied text' : `HTTP ${esc(snap.http_status)}`} · ${esc(snap.content_type)} · ${esc(snap.bytes)} bytes</dd></div>
        <div><dt>forgeability</dt><dd>${esc(snap.forgeability)}</dd></div>
        <div><dt>freshness</dt><dd>${esc(humanizeAge(snap.freshness_seconds))} since capture</dd></div>
      </dl>
      <blockquote class="tc-snap-excerpt">${esc(snap.excerpt)}</blockquote>
    </article>`).join('');
    return `<article class="tc-card tc-live-snap-card"><div class="tc-card-head"><div><span class="eyebrow">LIVE EVIDENCE SNAPSHOTS</span><h2>Captured snapshots</h2></div><span class="micro">${snaps.length} STORED · HASH VERIFIED</span></div>${items}</article>`;
  }

  function tcSnapshotHtml(tc, claims) {
    const claim = claims.find((item) => item.claim_id === state.tcClaimId) || null;
    if (!claim) {
      return '<div class="tc-card-head"><div><span class="eyebrow">EVIDENCE SNAPSHOT</span><h2>Snapshot integrity</h2></div></div><p class="tc-note">Select a claim to inspect its snapshot.</p>';
    }
    const snap = (tc.snapshots || []).find((item) => item.snapshot_hash === claim.snapshot_hash) || null;
    const hypotheses = tc.case?.hypotheses || [];
    const consistency = hypotheses.map((hyp) => {
      const value = (claim.ach_scores && claim.ach_scores[hyp.id]) || 'n/a';
      const short = value === 'consistent' ? 'consistent' : value === 'inconsistent' ? 'inconsistent' : 'N/A';
      return `<span class="tc-cons is-${esc(value.replace('/', ''))}">${esc(hyp.id)} ${esc(short)}</span>`;
    }).join('');
    const left = `<div class="tc-snap-claim">
      <div class="tc-snap-claim-top"><span class="tc-claim-code">${esc(tcClaimCode(claim.claim_id))}</span><span class="tc-admiralty" title="${esc(claim.admiralty_source_label || '')} / ${esc(claim.admiralty_cred_label || '')}">${esc(claim.admiralty_source)}${esc(claim.admiralty_cred)} · ${esc(claim.admiralty_source_label)} / ${esc(claim.admiralty_cred_label)}</span></div>
      <p class="tc-snap-statement">${esc(claim.statement)}</p>
      <div class="tc-snap-tags"><span class="tc-group-tag">${esc(claim.independent_group_id)}</span>${(claim.tags || []).map((tag) => `<span class="tc-tag">${esc(tag)}</span>`).join('')}</div>
      <div class="tc-snap-source">${esc(claim.entity_name)} · ${esc(claim.source_label || 'claim')}</div>
    </div>`;
    const head = '<div class="tc-card-head"><div><span class="eyebrow">EVIDENCE SNAPSHOT / SELECTED CLAIM</span><h2>Snapshot integrity</h2></div><span class="micro">CAPTURED_AT · HASH · ASSESSMENTS</span></div>';
    if (!snap) {
      return `${head}<div class="tc-snap-grid">${left}<div class="tc-snap-empty">No stored snapshot is linked to this claim.</div></div>`;
    }
    const captureText = snap.http_status == null ? 'supplied text' : `HTTP ${esc(snap.http_status)}`;
    const right = `<div class="tc-snap-meta">
      <div class="tc-snap-meta-head"><span class="tc-verified${snap.hash_verified ? ' is-ok' : ' is-bad'}">${snap.hash_verified ? 'HASH VERIFIED' : 'HASH MISMATCH'}</span><a href="${safeUrl(snap.url)}" target="_blank" rel="noopener noreferrer">${esc(snap.url)} ↗</a></div>
      <dl class="tc-meta-grid">
        <div><dt>captured_at</dt><dd>${esc(fmtDayTime(snap.captured_at))} <span>· ${esc(humanizeAge(snap.freshness_seconds))}</span></dd></div>
        <div><dt>hash (SHA-256)</dt><dd class="tc-hash">${esc(snap.snapshot_hash)}</dd></div>
        <div><dt>official status</dt><dd>${esc(snap.official_status)}</dd></div>
        <div><dt>independence</dt><dd><code>${esc(claim.independent_group_id)}</code> — 1 of ${esc(tc.gate.independent_groups)} independent groups</dd></div>
        <div><dt>freshness</dt><dd>${esc(humanizeAge(snap.freshness_seconds))} since capture</dd></div>
        <div><dt>consistency (ACH)</dt><dd class="tc-cons-list">${consistency}</dd></div>
        <div><dt>forgeability</dt><dd>${esc(snap.forgeability)}</dd></div>
        <div><dt>capture</dt><dd>${captureText} · ${esc(snap.content_type)} · ${esc(snap.bytes)} bytes</dd></div>
      </dl>
      <blockquote class="tc-snap-excerpt">${esc(snap.excerpt)}</blockquote>
    </div>`;
    return `${head}<div class="tc-snap-grid">${left}${right}</div>`;
  }

  function tcSourcesHtml(tc) {
    const sources = tc.sources || [];
    const wired = sources.filter((source) => source.status === 'wired').length;
    const rows = sources.map((source) => `<tr>
      <td><span class="tc-module">${esc(source.module)}</span></td>
      <td><strong>${esc(source.name)}</strong><span>${esc(source.access)}</span></td>
      <td><span class="status-pill ${source.status === 'wired' ? 'ok' : 'reference'}">${esc(source.status)}</span></td>
      <td class="note-cell">${esc(source.note)}<span class="tc-license">${esc(source.license)}</span></td>
    </tr>`).join('');
    return `<details class="tc-sources">
      <summary><div><span class="eyebrow">MULTI-INT SOURCE REGISTER</span><h2>Wired now, mapped for later</h2></div><span class="tc-source-count">${wired} wired · ${sources.length - wired} reference-only</span></summary>
      <div class="source-table-wrap"><table class="source-table tc-source-table"><thead><tr><th>Module</th><th>Source &amp; access</th><th>Status</th><th>Handling rule &amp; licence</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="tc-note">Reference-only rows are not polled and create no events. Keyless access is not a licence for every use; check each provider's terms.</p>
    </details>`;
  }

  function renderTradecraft() {
    const host = $('#tradecraft-inner');
    if (!host) return;
    const tc = state.tradecraft;
    const current = tc && tc.mode === state.mode;
    if (state.tradecraftLoading || (!current && !state.tradecraftError)) {
      host.innerHTML = '<div class="tc-loading">Loading tradecraft records…</div>';
      return;
    }
    if (!current) {
      host.innerHTML = `<div class="tc-error-card"><span class="eyebrow">TRADECRAFT UNAVAILABLE</span><h1>Could not load the tradecraft layer.</h1><p>${esc(state.tradecraftError || 'Unknown error')}</p><button type="button" class="tc-btn" data-tc-retry>Retry</button></div>`;
      return;
    }
    let claims = tc.claims || [];
    if (state.tcEntityId && !(tc.entities || []).some((entity) => entity.entity_id === state.tcEntityId)) state.tcEntityId = null;
    if (state.tcEntityId) claims = claims.filter((claim) => claim.entity_id === state.tcEntityId);
    if (!claims.some((claim) => claim.claim_id === state.tcClaimId)) state.tcClaimId = claims.length ? claims[0].claim_id : null;
    const hasCase = Boolean(tc.case && (tc.entities || []).length && (tc.claims || []).length);
    const triggeredCount = (tc.triggers || []).filter((trigger) => trigger.triggered).length;
    const wiredCount = (tc.sources || []).filter((source) => source.status === 'wired').length;
    const hero = `<header class="tc-hero">
      <div class="tc-hero-main">
        <span class="eyebrow accent">MULTI-INT TRADECRAFT / PART 2 · ${tc.synthetic ? 'SYNTHETIC DEMO EXERCISE' : 'LIVE PUBLIC FEEDS'}</span>
        <h1>Follow the money. <em>Test the story.</em></h1>
        <p>${tc.synthetic ? 'A synthetic shadow-fleet case exercises the entity graph, Admiralty ratings, ACH matrix, independence gate, snapshot hashes, and SWPC Kp filter. Every record is illustrative — not real intelligence.' : 'No live tradecraft case is stored yet. NOAA SWPC Kp still feeds the space-weather filter. Keyed maritime, finance, and imagery sources remain reference-only in v0.2.'}</p>
      </div>
      <div class="tc-hero-stats">
        <div class="tc-stat"><strong>${esc(tc.gate.independent_groups)}</strong><span>independent groups</span></div>
        <div class="tc-stat"><strong>${esc(tc.gate.claims)}</strong><span>claims</span></div>
        <div class="tc-stat"><strong>${triggeredCount}</strong><span>trigger${triggeredCount === 1 ? '' : 's'} met</span></div>
        <div class="tc-stat"><strong>${wiredCount}</strong><span>Part 2 source wired</span></div>
      </div>
    </header>`;
    let grid = '';
    if (hasCase) {
      grid = `<div class="tc-grid">
        <article class="tc-card tc-entity-card">${tcEntityCardHtml(tc, state.tcEntityId)}</article>
        <article class="tc-card tc-ach-card">${tcAchHtml(tc, claims)}</article>
        <article class="tc-card tc-triggers-card"><div class="tc-card-head"><div><span class="eyebrow">FUSION TRIGGERS / PART 1 + PART 2</span><h2>What fires, and what is missing?</h2></div></div><div class="tc-trigger-list">${tcTriggersHtml(tc)}</div></article>
        <article class="tc-card tc-kp-card">${tcKpHtml(tc.space_weather)}</article>
        <article class="tc-card tc-snapshot-card">${tcSnapshotHtml(tc, claims)}</article>
        <article class="tc-card tc-gaps-card"><span class="eyebrow">DATA GAPS &amp; LIMITS</span><h2>What this case is not</h2><ul class="tc-gap-list">${(tc.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul><div class="tc-rule-lines"><span>Hash verified ≠ true. It shows the captured bytes are unchanged.</span><span>A screening match is not a legal designation until checked against the official list.</span><span>Reference-only inputs create no events and fill no gaps.</span></div></article>
        <div class="tc-sources-wrap">${tcSourcesHtml(tc)}</div>
      </div>`;
    } else {
      grid = `<div class="tc-grid">
        <article class="tc-card tc-empty-card"><span class="eyebrow">LIVE TRADECRAFT / NO CLAIM GRAPH</span><h2>${(tc.snapshots || []).length ? 'Snapshots are stored, but no live claim graph exists.' : 'No live tradecraft case is stored.'}</h2><p>The live layer shows only what keyless public feeds return. Run a live collection to store NOAA SWPC Kp and capture snapshots through the API. No synthetic records are mixed in.</p><ul class="tc-gap-list">${(tc.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul></article>
        ${tcLiveSnapshotsHtml(tc)}
        <article class="tc-card tc-kp-card">${tcKpHtml(tc.space_weather)}</article>
        <article class="tc-card tc-triggers-card"><div class="tc-card-head"><div><span class="eyebrow">FUSION TRIGGERS / PART 1 + PART 2</span><h2>What fires, and what is missing?</h2></div></div><div class="tc-trigger-list">${tcTriggersHtml(tc)}</div></article>
        <div class="tc-sources-wrap">${tcSourcesHtml(tc)}</div>
      </div>`;
    }
    host.innerHTML = `${hero}${grid}`;
  }

  async function loadTradecraft(force = false) {
    const mode = state.mode;
    if (!force && state.tradecraft && state.tradecraftMode === mode) {
      if (state.view === 'tradecraft') renderTradecraft();
      return;
    }
    state.tradecraftLoading = true;
    state.tradecraftError = null;
    state.tradecraftMode = mode;
    if (state.view === 'tradecraft') renderTradecraft();
    try {
      const doc = await fetchJSON(`/api/tradecraft?mode=${mode}`);
      if (state.mode !== mode) return;
      state.tradecraft = doc;
      state.tradecraftMode = mode;
      state.tcEntityId = null;
      state.tcClaimId = null;
    } catch (error) {
      if (state.mode !== mode) return;
      state.tradecraftError = error.message || 'Request failed';
      state.tradecraft = null;
    } finally {
      if (state.mode === mode) {
        state.tradecraftLoading = false;
        if (state.view === 'tradecraft') renderTradecraft();
      }
    }
  }

  // ---------- Part 3 hub ----------
  function hubChip(text, tone = 'idle') {
    return `<span class="hub-chip is-${esc(tone)}">${esc(text)}</span>`;
  }

  function hubTone(status) {
    if (['triggered', 'fired', 'ok', 'wired', 'complete', 'answered', 'high_priority_review'].includes(status)) return 'acid';
    if (['downgraded', 'dropout_only', 'partial', 'stub', 'Hooks', 'hooks', 'reference'].includes(status)) return 'amber';
    if (['no-data', 'clear', 'open'].includes(status)) return 'idle';
    return 'idle';
  }

  function hubHash(value) {
    const text = String(value || '');
    return text.length > 24 ? `${text.slice(0, 12)}…${text.slice(-8)}` : (text || '—');
  }

  function hubTime(value) {
    return value ? esc(fmtDayTime(value)) : '—';
  }

  function hubValue(value) {
    if (value === null || value === undefined) return '—';
    if (Array.isArray(value)) return value.map((item) => hubValue(item)).join(', ');
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  function hubHeroHtml(hub) {
    const s = hub.summary;
    const stats = [
      [s.register_total, 'Register sources'],
      [s.register_wired, 'Wired (SHA-256)'],
      [s.hard_gaps, 'Hard-gap adapters'],
      [s.vertical_items, 'Vertical items'],
      [`${s.triggers_fired}/${s.triggers_total}`, 'Triggers fired'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 3 HUB / ${hub.synthetic ? 'SYNTHETIC DEMO' : 'LIVE — EMPTY WHERE NOT WIRED'}</span>
        <h1>Missing verticals. <em>Visible gaps.</em></h1>
        <p>Part 3 adds the remaining domains, legal proxies for hard gaps, Splink entity resolution, an AIS anti-spoofing gate, ICS 206-01 provenance, and ops plumbing. Paid and classified feeds stay behind stubs: a stub returns no records, and missing data stays an unknown.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function hubGapsHtml(hub) {
    const gaps = hub.gaps || [];
    if (!gaps.length) return '';
    return `<article class="hub-gapbar"><span class="eyebrow">READ THIS FIRST</span><ul>${gaps.slice(0, 5).map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul></article>`;
  }

  function hubTriggersHtml(hub) {
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">CROSS-DOMAIN TRIGGERS / PART 1–3</span><h2>What fires, and why?</h2></div><span class="micro">${esc(hub.summary.triggers_fired)} OF ${esc(hub.summary.triggers_total)} ACTIVE</span></div>
      <div class="hub-trigger-grid">${hub.triggers.map((trigger) => {
        const tone = trigger.triggered ? 'fired' : hubTone(trigger.status);
        const extra = trigger.domain === 'deception'
          ? `<div class="hub-notproof"><b>Not proof</b><span>${esc(trigger.kpler_note || '')}</span></div><div class="hub-mini-row">Interference: gpsjam ${trigger.interference?.gpsjam_active ? 'active' : 'not active'} · SWPC Kp ${esc(trigger.interference?.kp_status || 'unknown')} · denied ${esc(trigger.denied_count ?? '—')} / injected ${esc(trigger.injected_count ?? '—')}</div>`
          : '';
        const missing = (trigger.missing || []).length ? `<div class="hub-missing"><b>Missing</b> ${trigger.missing.map((item) => esc(item)).join(' · ')}</div>` : '';
        const evidence = (trigger.evidence || []).length ? `<div class="hub-evidence"><b>Evidence</b> ${trigger.evidence.slice(0, 8).map((item) => `<span>${esc(item)}</span>`).join('')}</div>` : '';
        return `<article class="hub-trigger is-${esc(tone)}">
          <div class="hub-trigger-top"><div><span class="hub-domain">${esc(trigger.domain.replace(/_/g, ' '))}</span><h3>${esc(trigger.name)}</h3></div>${hubChip(trigger.status, tone)}</div>
          <p>${esc(trigger.message)}</p>
          <ul class="hub-reasons">${(trigger.reasons || []).map((reason) => `<li>${esc(reason)}</li>`).join('')}</ul>
          ${missing}${evidence}${extra}
        </article>`;
      }).join('')}</div>
    </article>`;
  }

  function hubProvenanceHtml(hub) {
    const prov = hub.provenance;
    const claims = hub.claims || [];
    const rows = claims.map((claim, index) => {
      const row = claim.provenance || {};
      const ai = claim.ai_model_limits || {};
      const aiHtml = Object.keys(ai).length
        ? `<div class="hub-ailimits"><b>AI / CV MODEL LIMITS</b>${Object.entries(ai).map(([key, value]) => `<span><em>${esc(key.replace(/_/g, ' '))}</em> ${esc(hubValue(value))}</span>`).join('')}</div>`
        : '';
      const fields = [
        ['Source descriptor', claim.src_descriptor],
        ['Summary', claim.summary_statement],
        ['Permanent store', claim.permanent_url_or_store],
        ['Retained until', `${claim.retained_until ? fmtDayTime(claim.retained_until) : '—'}${row.retention_days_left != null ? ` · ${row.retention_days_left} d left` : ''}`],
        ['Archive hash', claim.archive_hash],
        ['Bias note', claim.bias_note],
        ['Snapshot hash', claim.snapshot_hash || '—'],
      ];
      return `<details class="hub-prov" ${index === 0 ? 'open' : ''}>
        <summary>
          <span class="hub-prov-id">${esc(claim.claim_id)}</span>
          <span class="hub-prov-title"><strong>${esc(claim.statement)}</strong><em>${esc(claim.entity_name || claim.entity_id)} · ${esc(claim.source_label || '')}</em></span>
          ${hubChip(row.complete ? 'Complete' : 'Incomplete', row.complete ? 'acid' : 'warn')}
        </summary>
        <div class="hub-prov-body">
          <dl class="hub-kv">${fields.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd${label.includes('hash') ? ' class="hub-mono hub-break"' : ''}>${esc(value || '—')}</dd></div>`).join('')}</dl>
          ${aiHtml}
          <div class="hub-tagrow">${(claim.tags || []).map((tag) => `<span>${esc(tag)}</span>`).join('')}</div>
        </div>
      </details>`;
    }).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">ICS 206-01 PROVENANCE</span><h2>Every claim, every limit</h2></div>${hubChip(`${prov.claims_complete}/${prov.claims_total} COMPLETE`, prov.all_complete ? 'acid' : 'warn')}</div>
      <p class="hub-note">Retention must be ≥ ${esc(prov.min_retention_days)} days for bottom-line findings. AI/CV limits are required when a classifier tags a claim. ${prov.bottom_line_retention_ok ? 'Bottom-line retention passes.' : 'Bottom-line retention is not met.'}</p>
      ${rows || '<div class="hub-empty-inline">No claims stored in this dataset. Provenance checks run when claims exist.</div>'}
    </article>`;
  }

  function hubErHtml(hub) {
    const er = hub.entity_resolution || {};
    const model = er.model || {};
    const clusters = er.clusters || [];
    const clusterHtml = clusters.map((cluster) => `<article class="hub-cluster">
      <div class="hub-cluster-head"><span class="hub-mono">${esc(cluster.cluster_id)}</span><div>${cluster.hop_flag ? hubChip('HOP FLAGGED', 'amber') : ''}${hubChip(`${Math.round(cluster.max_match_prob * 100)}% MATCH`, cluster.max_match_prob >= 0.85 ? 'acid' : 'amber')}</div></div>
      <div class="hub-cluster-anchor">Reversible link → ${esc(cluster.entity_id || 'unresolved alias set')}</div>
      ${cluster.members.map((member) => `<div class="hub-member"><div><strong>${esc(member.name || member.profile_id)}</strong><span>${esc(member.source || '')}${member.dba ? ` · DBA ${esc(member.dba)}` : ''}${member.hop_count ? ` · hop ${esc(member.hop_count)}` : ''}</span></div><div class="hub-member-right"><b>${esc(Math.round((member.match_prob || 0) * 100))}%</b><span>${Object.entries(member.identifiers || {}).map(([key, value]) => `${esc(key)} ${esc(value)}`).join(' · ') || 'name only'}</span></div></div>`).join('')}
    </article>`).join('');
    const matches = (er.matches || []).slice(0, 6).map((match) => `<div class="hub-match"><span>${esc(match.profile_a.replace('profile:', ''))} ↔ ${esc(match.profile_b.replace('profile:', ''))}</span><b>${esc(match.match_prob)}</b><em>${esc((match.fields || []).join(' · '))}</em></div>`).join('');
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">ENTITY RESOLUTION / SPLINK + DUCKDB</span><h2>Reversible clusters</h2></div><button type="button" class="hub-btn" data-hub-run-er ${state.hubBusy ? 'disabled' : ''}>${state.hubBusy ? 'Running…' : 'Re-run ER'}</button></div>
      <p class="hub-note">${esc(model.note || '')} Model: <span class="hub-mono">${esc(er.matches?.[0]?.model_version || model.default_model_version || '—')}</span>. Link ≥ ${esc(model.link_threshold ?? '—')} · cluster ≥ ${esc(model.match_threshold ?? '—')} · EM default ${model.em_enabled_by_default ? 'on' : 'off'} (needs ≥ ${esc(model.em_min_profiles ?? '—')} profiles).</p>
      <div class="hub-mini-stats"><div><strong>${esc(er.profile_count ?? 0)}</strong><span>profiles</span></div><div><strong>${esc(er.match_count ?? 0)}</strong><span>candidate matches</span></div><div><strong>${esc(er.cluster_count ?? 0)}</strong><span>clusters</span></div></div>
      ${clusterHtml || '<div class="hub-empty-inline">No ER profiles stored in this dataset. Live mode stays empty until entities exist or <span class="hub-mono">POST /api/entity-resolution/run?mode=live</span> is run. No aliases are invented.</div>'}
      ${matches ? `<div class="hub-matches"><span class="eyebrow">TOP MATCH PROBABILITIES</span>${matches}</div>` : ''}
      <p class="hub-foot">Original entity rows are never merged. Cluster IDs are deterministic hashes of member IDs so a link can be reversed.</p>
    </article>`;
  }

  function hubAisHtml(hub) {
    const ais = hub.ais || {};
    const gate = hub.deception || {};
    const anomalies = ais.anomalies || [];
    const points = (ais.tracks || []).flatMap((track) => track.points || []);
    const tone = gate.triggered ? 'fired' : hubTone(gate.status);
    const gpsjam = ais.gpsjam?.value || null;
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">AIS ANTI-SPOOFING GATE</span><h2>Denied is not injected</h2></div>${hubChip(gate.status || 'unknown', tone)}</div>
      <p class="hub-note">${esc(gate.message || '')}</p>
      <div class="hub-mini-stats"><div><strong>${esc(gate.denied_count ?? 0)}</strong><span>denied / dropout</span></div><div><strong>${esc(gate.injected_count ?? 0)}</strong><span>injected motion</span></div><div><strong>${esc(points.length)}</strong><span>track points</span></div></div>
      <div class="hub-gate-grid">
        <div class="hub-gate-box"><span class="eyebrow">INTERFERENCE CROSS-CHECK</span><p>gpsjam: <b>${gpsjam ? (gpsjam.active ? 'active' : 'not active') : 'no state stored'}</b> · SWPC Kp: <b>${esc(gate.interference?.kp_status || 'unknown')}</b>${gate.interference?.kp_storm ? ' (storm)' : ''}</p><p class="hub-foot">${esc((gate.reasons || []).slice(0, 2).join(' · '))}</p></div>
        <div class="hub-gate-box"><span class="eyebrow">WHY IT IS A LEAD, NOT PROOF</span><p>Injected AIS motion outside active interference, plus unmatched SAR and a sanctions hit, triggers high-priority human review only.</p><p class="hub-foot">Unmatched SAR: ${gate.sar_unmatched ? 'present' : 'missing'} · sanctions hit: ${gate.sanctions_hit ? 'present' : 'missing'}${(gate.missing || []).length ? ` · missing: ${esc(gate.missing.join(', '))}` : ''}</p></div>
      </div>
      <div class="hub-anomalies">${anomalies.length ? anomalies.map((item) => `<div class="hub-anomaly is-${esc(item.category)}"><span class="hub-anomaly-kind">${esc(item.kind.replace(/_/g, ' '))}</span><span class="hub-anomaly-cat">${esc(item.category)}</span><p>${esc(item.detail)}</p><span class="hub-mono">${esc(item.distance_km ?? '—')} km · ${item.implied_speed_kn != null ? `${esc(item.implied_speed_kn)} kn` : 'n/a'} · ${esc(fmtDayTime(item.to_time))}</span></div>`).join('') : '<div class="hub-empty-inline">No AIS anomalies stored. No live AIS track is polled in v0.3.</div>'}</div>
      ${points.length ? `<details class="hub-details"><summary>Track points (${points.length})</summary><div class="hub-scroll"><table class="hub-table"><thead><tr><th>#</th><th>Observed</th><th>Lat</th><th>Lon</th><th>Speed kn</th></tr></thead><tbody>${points.map((p) => `<tr><td>${esc(p.point_seq)}</td><td>${hubTime(p.observed_at)}</td><td>${esc(p.lat)}</td><td>${esc(p.lon)}</td><td>${esc(p.speed_kn ?? '—')}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
      <div class="hub-notproof"><b>Kpler sample</b><span>${esc(gate.kpler_note || '')}</span></div>
    </article>`;
  }

  function hubQueueHtml(hub) {
    const queue = hub.analyst_queue || {};
    const items = queue.items || [];
    const feedbackButtons = (item) => (queue.feedback_values || ['useful', 'false_positive', 'gap']).map((value) => `<button type="button" class="hub-fb${item.feedback === value ? ' is-selected' : ''}" data-hub-feedback="${esc(value)}" data-hub-item="${esc(item.item_id)}" ${state.hubBusy ? 'disabled' : ''}>${esc(value.replace(/_/g, ' '))}</button>`).join('');
    const body = items.map((item) => `<article class="hub-queue-item is-${esc(item.status)}">
      <div class="hub-queue-head"><div><span class="eyebrow">${esc(item.pir_id || 'PIR-01')} · HUMAN ACH QUEUE</span><h3>${esc(item.title)}</h3></div>${hubChip(item.status, hubTone(item.status))}</div>
      <p class="hub-question">${esc(item.question)}</p>
      <div class="hub-tagrow">${(item.related_claims || []).map((id) => `<span>${esc(id)}</span>`).join('')}</div>
      <details class="hub-details"><summary>Evidence (${(item.evidence || []).length} claims)</summary>${(item.evidence || []).map((ev) => `<div class="hub-ev"><strong>${esc(ev.claim_id)} · ${esc(ev.source_label || '')}</strong><span>${esc(ev.statement || '')}</span><em>group ${esc(ev.independent_group_id || '—')} · ${esc((ev.tags || []).join(', '))}</em></div>`).join('')}</details>
      <label class="hub-note-label" for="hub-note-${esc(item.item_id)}">Analyst note (optional)</label>
      <input class="hub-note-input" id="hub-note-${esc(item.item_id)}" type="text" maxlength="1000" placeholder="PIR feedback note…" value="${esc(item.feedback_note || '')}" ${state.hubBusy ? 'disabled' : ''}>
      <div class="hub-fb-row">${feedbackButtons(item)} ${item.feedback ? `<span class="hub-fb-saved">Saved: ${esc(item.feedback.replace(/_/g, ' '))}${item.answered_at ? ` · ${hubTime(item.answered_at)}` : ''}</span>` : ''}</div>
    </article>`).join('');
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">ANALYST LOOP / PIR FEEDBACK</span><h2>Ambiguity goes to a human</h2></div>${hubChip(`${queue.open ?? 0} OPEN`, (queue.open ?? 0) ? 'amber' : 'idle')}</div>
      <p class="hub-note">${esc(queue.rule || '')}</p>
      ${body || '<div class="hub-empty-inline">No queue items. Live mode routes ambiguous multi-source conflicts here once claims exist. The app never auto-asserts intent.</div>'}
    </article>`;
  }

  function hubVerticalHtml(hub) {
    const vertical = hub.vertical_items || {};
    const groups = vertical.groups || [];
    const groupHtml = groups.map((group, index) => `<details class="hub-vgroup" ${index < 2 ? 'open' : ''}>
      <summary><span><strong>${esc(group.source_name)}</strong><em>${esc(group.source)} · ${esc(group.register_status)}</em></span>${hubChip(`${group.count} ITEM${group.count === 1 ? '' : 'S'}`, 'idle')}</summary>
      ${group.items.map((item) => `<article class="hub-vitem">
        <div class="hub-vitem-head"><h3>${esc(item.title)}</h3><span class="hub-mono">${esc(item.item_type)} · ${esc(fmtDayTime(item.published_at || item.observed_at))}</span></div>
        <p>${esc(item.summary)}</p>
        <div class="hub-vbody">${Object.entries(item.body || {}).filter(([key]) => !['synthetic', 'demo'].includes(key)).map(([key, value]) => `<span><em>${esc(key.replace(/_/g, ' '))}</em> ${esc(hubValue(value))}</span>`).join('')}</div>
      </article>`).join('')}
    </details>`).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">MISSING OPEN-SOURCE VERTICALS</span><h2>${hub.synthetic ? 'Synthetic samples, labelled' : 'No live vertical records'}</h2></div><span class="micro">${esc(vertical.total ?? 0)} ITEMS · ${esc(vertical.source_count ?? 0)} SOURCES</span></div>
      <p class="hub-note">${esc(vertical.label_note || '')}</p>
      ${groupHtml || '<div class="hub-empty-inline">No vertical items in live mode. SOCMINT, legal, MEDINT, economic/grid/hydro/trade, and forensic adapters are stubs or reference-only in v0.3. Nothing is mocked as live telemetry.</div>'}
    </article>`;
  }

  function hubHardGapsHtml(hub) {
    const adapters = hub.hard_gaps || [];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">HARD GAPS → LEGAL PROXIES</span><h2>Stubs return no records</h2></div>${hubChip(`${adapters.length} ADAPTERS`, 'amber')}</div>
      <p class="hub-note">Paid, restricted, or unavailable collection is marked below. Open proxies are the only allowed substitutes; paid CAI hooks stay empty.</p>
      <div class="hub-adapter-list">${adapters.map((adapter) => `<article class="hub-adapter">
        <div class="hub-adapter-head"><div><h3>${esc(adapter.name)}</h3><span class="hub-mono">${esc(adapter.adapter_id)} · ${esc(adapter.availability)}</span></div>${hubChip('STUB · 0 RECORDS', 'amber')}</div>
        <p>${esc(adapter.reason)}</p>
        ${(adapter.open_proxies || []).length ? `<div class="hub-proxy-row">${adapter.open_proxies.map((proxy) => `<span class="hub-proxy"><b>${esc(proxy.name)}</b>${esc(proxy.status)}</span>`).join('')}</div>` : ''}
        ${Object.keys(adapter.schema_hooks || {}).length ? `<div class="hub-hooks">${Object.entries(adapter.schema_hooks).map(([key, value]) => `<span><b>${esc(key.replace(/_/g, ' '))}</b> empty · ${esc(value.note || '')}</span>`).join('')}</div>` : ''}
        ${adapter.isolation ? `<p class="hub-foot">${esc(adapter.isolation)}</p>` : ''}
        <div class="hub-schema">Schema: ${esc((adapter.schema_fields || []).join(' · '))}</div>
      </article>`).join('')}</div>
    </article>`;
  }

  function hubStubsHtml(hub) {
    const stubs = hub.connector_stubs || [];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">SOCMINT / CAPTURE CONNECTOR STUBS</span><h2>TOS-compliant by default</h2></div><span class="micro">${esc(stubs.length)} STUBS · NONE POLLED</span></div>
      <p class="hub-note">Reddit Data API is skipped for new builds. Platform stubs are disabled; ArchiveBox is an optional external capture slot. No request is made from this app.</p>
      <div class="hub-stub-list">${stubs.map((stub) => `<div class="hub-stub"><div><strong>${esc(stub.name)}</strong><span>${esc(stub.kind.replace(/_/g, ' '))}${(stub.required_env || []).length ? ` · env: ${esc(stub.required_env.join(', '))}` : ''}</span></div>${hubChip(stub.result?.status || 'stub', 'amber')}</div>`).join('')}</div>
      <details class="hub-details"><summary>Stub messages</summary>${stubs.map((stub) => `<p class="hub-stub-msg"><b>${esc(stub.name)}</b> ${esc(stub.result?.message || '')}</p>`).join('')}</details>
      <div class="hub-private"><b>Private layer</b><span>${esc(hub.private_layer?.rule || '')}</span></div>
    </article>`;
  }

  function hubOpsHtml(hub) {
    const ops = hub.ops || {};
    const timestamps = ops.timestamps || [];
    const quarantine = ops.quarantine || [];
    const cache = ops.cache || {};
    const storage = ops.storage || {};
    const opsec = ops.query_opsec || {};
    const tsRows = timestamps.map((row) => `<tr><td>${esc(row.source)}</td><td>${hubChip(row.status, row.status === 'ok' ? 'acid' : 'amber')}</td><td>${row.raw_observed_at ? esc(fmtDayTime(row.raw_observed_at)) : '—'}</td><td>${row.fetched_at ? esc(fmtDayTime(row.fetched_at)) : '—'}</td><td>${row.lag_seconds != null ? `${esc(row.lag_seconds)} s` : '—'}</td></tr>`).join('');
    const qHtml = quarantine.length ? quarantine.map((item) => `<div class="hub-quarantine"><b>${esc(item.source)}</b>${hubChip(item.kind, 'amber')}<span>${esc(item.detail)}</span></div>`).join('') : '<div class="hub-empty-inline">No quarantined events (schema drift or HTTP 429).</div>';
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">OPS, DRIFT &amp; STORAGE</span><h2>Quiet failure is visible</h2></div>${hubChip(`${quarantine.length} QUARANTINED`, quarantine.length ? 'amber' : 'idle')}</div>
      <div class="hub-ops-grid">
        <div class="hub-ops-box"><span class="eyebrow">RAW OBSERVED vs FETCHED</span><p class="hub-foot">Schema versions are checked on ingest. Quarantine records schema drift and 429 rate limits instead of dropping them silently.</p><div class="hub-scroll"><table class="hub-table"><thead><tr><th>Source</th><th>Status</th><th>Raw observed</th><th>Fetched</th><th>Lag</th></tr></thead><tbody>${tsRows || '<tr><td colspan="5">No ingest timestamps stored in this dataset.</td></tr>'}</tbody></table></div></div>
        <div class="hub-ops-box"><span class="eyebrow">QUARANTINE QUEUE</span>${qHtml}</div>
        <div class="hub-ops-box"><span class="eyebrow">CACHE &amp; LOW-QUOTA APIS</span><p>Rows <b>${esc(cache.rows ?? 0)}</b> · fresh <b>${esc(cache.fresh ?? 0)}</b> · bytes <b>${esc(cache.bytes ?? 0)}</b> · sensitive <b>${esc(cache.sensitive ?? 0)}</b></p><p class="hub-foot">${esc(cache.dedupe_note || '')} Default TTL ${esc(cache.default_ttl_seconds ?? '—')} s. CourtListener and NVD need this cache before any call.</p></div>
        <div class="hub-ops-box"><span class="eyebrow">STORAGE &amp; RETENTION CAPS</span><p>Snapshots <b>${esc(storage.snapshots_count ?? 0)}</b> · bytes <b>${esc(storage.snapshots_bytes ?? 0)}</b> · retention <b>${esc(storage.snapshot_retention_days ?? '—')} d</b> · prunable <b>${esc(storage.snapshots_prunable ?? 0)}</b></p><p class="hub-foot">${esc(storage.separation || '')}</p></div>
        <div class="hub-ops-box"><span class="eyebrow">QUERY OPSEC</span><p>${hubChip(opsec.allowed ? 'OPT-IN PROXY SET' : 'SENSITIVE LOOKUP BLOCKED', opsec.allowed ? 'acid' : 'amber')}</p><p class="hub-foot">${esc(opsec.message || '')}</p><p class="hub-foot">${esc(opsec.cache_key || '')}. ${esc(opsec.export_rule || '')}</p></div>
      </div>
    </article>`;
  }

  function hubTimelineHtml(hub) {
    const timeline = hub.timeline || [];
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">REGULATORY PRE-SIGNAL TIMELINE</span><h2>Appended to the entity</h2></div><span class="micro">${esc(timeline.length)} ENTRIES</span></div>
      ${timeline.length ? `<div class="hub-timeline">${timeline.map((entry) => `<div class="hub-tl-item"><span class="hub-tl-date">${esc(entry.event_date)}</span><div><strong>${esc(entry.title)}</strong><em>${esc(entry.entity_id)} · ${esc(entry.source)}</em></div></div>`).join('')}</div>` : '<div class="hub-empty-inline">No entity timeline entries. CourtListener, eCFR, and LegiScan records append here when they touch a tracked LEI/CIK entity.</div>'}
      <p class="hub-foot">A docket, rule, or bill is a pre-signal, not an outcome. Timeline entries are idempotent and stay separate from claims.</p>
    </article>`;
  }

  function hubRegisterHtml(hub) {
    const register = hub.register || {};
    const sources = register.sources || [];
    const statusChips = Object.entries(register.by_status || {}).map(([status, count]) => hubChip(`${count} ${status}`, hubTone(status))).join(' ');
    const modules = Object.entries(register.by_module || {}).map(([module, counts]) => `<div class="hub-mod"><strong>${esc(module)}</strong><span>${Object.entries(counts).map(([status, count]) => `${esc(count)} ${esc(status)}`).join(' · ')}</span></div>`).join('');
    const rows = sources.map((source) => `<tr><td>${esc(source.module)}</td><td><strong>${esc(source.name)}</strong></td><td>${hubChip(source.status, hubTone(source.status))}</td><td>${esc(source.access)}</td><td>${esc(source.license)}</td><td>${esc(source.note)}</td></tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">PART 3 SOURCE REGISTER</span><h2>${esc(register.total ?? 0)} sources, ${esc(register.by_status?.wired ?? 0)} wired</h2></div><div class="hub-chip-row">${statusChips}</div></div>
      <p class="hub-note">${esc(register.wired_note || '')}</p>
      <div class="hub-mod-grid">${modules}</div>
      <details class="hub-details"><summary>Full register table (${sources.length})</summary><div class="hub-scroll"><table class="hub-table"><thead><tr><th>Module</th><th>Source</th><th>Status</th><th>Access</th><th>License</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div></details>
    </article>`;
  }

  function part4HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.register_total, 'Register sources'],
      [s.oss_platforms, 'OSS platforms'],
      [s.override_providers, 'Override slots'],
      [s.skipped_sources, 'Skipped'],
      [s.scope_boundary_stubs, 'Scope stubs'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 4 / FINAL FREE ADDITIONS &amp; 2026 OVERRIDES / ${p.synthetic ? 'DEMO SPINE' : 'LIVE SPINE'}</span>
        <h1>Reuse the platform. <em>Keep the spine.</em></h1>
        <p>Part 4 adds free threat-intel, leak, energy, corporate, research, network, and EO slots on the Part 3 spine. It reuses MISP, OpenCTI, OpenAleph, GEM, and Climate TRACE before any custom rebuild. Every external slot is a stub: no request, no records, and no mocked telemetry.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part4SpineHtml(p) {
    const spine = p.spine || {};
    const items = spine.items || [];
    const rows = items.map((item) => `<div class="p4-spine-item">
      <div class="p4-item-head"><div><span class="hub-domain">${esc(item.owner || '')} · ${esc(String(item.id || '').replace(/_/g, ' '))}</span><h3>${esc(item.component)}</h3></div>${hubChip('REUSED', 'acid')}</div>
      <div class="p4-evidence">${esc(item.evidence || '—')}</div>
      <div class="p4-detail">${esc(item.detail || '')}</div>
      <p>${esc(item.rule || '')}</p>
      <div class="p4-contrib">${(item.contributors || []).map((name) => `<span>${esc(name)}</span>`).join('')}</div>
    </div>`).join('');
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">SHARED SPINE / REUSED FROM PART 3</span><h2>One spine, no second copy</h2></div>${hubChip(`${spine.reused_count ?? 0} REUSED`, 'acid')}</div>
      <p class="hub-note">${esc(spine.note || '')}</p>
      <div class="p4-spine-list">${rows}</div>
    </article>`;
  }

  function part4PlatformsHtml(p) {
    const platforms = p.oss_platforms || [];
    const rows = platforms.map((platform) => `<article class="p4-platform">
      <div class="p4-item-head"><div><h3>${esc(platform.name)}</h3><span class="hub-mono">${esc(platform.version)} · ${esc(platform.license)}</span></div>${hubChip('STUB · 0 RECORDS', 'amber')}</div>
      <p><b>Native path.</b> ${esc(platform.native_integration)}</p>
      <p class="p4-rule"><b>Reuse rule.</b> ${esc(platform.reuse_rule)}</p>
      <div class="p4-map">${(platform.schema_mapping || []).map((mapping) => `<span><em>${esc(mapping.from)}</em> → ${esc(mapping.to)} <b>${esc(mapping.owner)}</b></span>`).join('')}</div>
      <div class="hub-tagrow">${(platform.spine_targets || []).map((target) => `<span>${esc(target)}</span>`).join('')}</div>
      <div class="hub-schema">Schema: ${esc((platform.schema_fields || []).join(' · '))}${(platform.required_env || []).length ? ` · env: ${esc(platform.required_env.join(', '))}` : ''}</div>
      <p class="hub-foot">${esc(platform.note || '')}</p>
    </article>`).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">OSS PLATFORMS / REUSE BEFORE REBUILD</span><h2>${esc(platforms.length)} platforms, zero custom clones</h2></div>${hubChip(`${platforms.length} STUBS · 0 RECORDS`, 'amber')}</div>
      <p class="hub-note">The native integration path is recorded for each platform. No platform connection is made in v0.4. Do not rebuild the core IOC graph, leak index, energy inventory, or emissions estimator.</p>
      <div class="p4-platform-list">${rows}</div>
    </article>`;
  }

  function part4OverridesHtml(p) {
    const overrides = p.overrides || {};
    const groups = [overrides.adsb, overrides.patents].filter(Boolean);
    const groupHtml = groups.map((group) => `<article class="p4-override-group">
      <div class="p4-item-head"><div><span class="eyebrow">2026 OVERRIDE · ${esc(String(group.action || '').toUpperCase())}</span><h3>${esc(group.title)}</h3></div>${hubChip(`${(group.providers || []).length} SLOTS`, 'amber')}</div>
      <p class="p4-rule">${esc(group.removed_reason)}</p>
      <div class="p4-provider-list">${(group.providers || []).map((provider) => `<div class="p4-provider">
        <div class="p4-provider-head"><div><strong>${esc(provider.name)}</strong><span class="hub-mono">${esc(provider.id)} · ${esc(provider.license)}</span></div>${hubChip(provider.status, hubTone(provider.status))}</div>
        <p>${esc(provider.access)}</p><em>${esc(provider.note)}</em>
      </div>`).join('')}</div>
    </article>`).join('');
    const skipped = (overrides.skipped || []).map((item) => `<div class="p4-skip"><div><strong>${esc(item.name)}</strong><span>${esc(item.reason)}</span></div><em>Use: ${esc(item.replaced_by)}</em></div>`).join('');
    const checks = (overrides.applied_checks || []).map((check) => `<div class="p4-check">${hubChip(check.present && check.updated_note ? 'APPLIED' : 'MISSING', check.present && check.updated_note ? 'acid' : 'amber')}<span>${esc(check.register)} · <b>${esc(check.id)}</b> (${esc(check.status)})</span></div>`).join('');
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">2026 OVERRIDES / APPLIED OVER PARTS 1–3</span><h2>Swap the source, keep the rule</h2></div>${hubChip(`${overrides.skipped_count ?? 0} SKIPPED`, 'idle')}</div>
      ${groupHtml}
      <div class="p4-skipped"><span class="eyebrow">SKIPPED SOURCES</span>${skipped}</div>
      <details class="hub-details"><summary>Register changes applied (${(overrides.applied_checks || []).length})</summary>${checks}</details>
    </article>`;
  }

  function part4ScopeHtml(p) {
    const rows = p.scope_boundary || [];
    const body = rows.map((row) => `<article class="p4-scope-item">
      <div class="p4-item-head"><div><h3>${esc(row.name)}</h3><span class="hub-mono">${esc(row.adapter_id)} · ${esc(row.policy)}</span></div>${hubChip('OUT OF SCOPE · STUB', 'amber')}</div>
      <p><b>Examples.</b> ${esc(row.examples)}</p>
      <p class="p4-rule">${esc(row.reason)}</p>
      <div class="hub-schema">Schema hook: ${esc((row.schema_fields || []).join(' · '))} · mock allowed: ${esc(row.mock_allowed)}</div>
    </article>`).join('');
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">SCOPE BOUNDARY / STUB ONLY</span><h2>Do not mock the missing</h2></div>${hubChip(`${rows.length} STUBS`, 'amber')}</div>
      <p class="hub-note">Paid commercial feeds, proprietary internal telemetry, and automated strategic intent are out of scope. Each slot is a stub that returns zero records. No substitute telemetry is invented.</p>
      <div class="p4-scope-list">${body}</div>
    </article>`;
  }

  function part4RegisterHtml(p) {
    const register = p.register || {};
    const sources = register.sources || [];
    const statusChips = Object.entries(register.by_status || {}).map(([status, count]) => hubChip(`${count} ${status}`, hubTone(status))).join(' ');
    const modules = Object.entries(register.by_module || {}).map(([module, counts]) => `<div class="hub-mod"><strong>${esc(module)}</strong><span>${Object.entries(counts).map(([status, count]) => `${esc(count)} ${esc(status)}`).join(' · ')}</span></div>`).join('');
    const rows = sources.map((source) => `<tr><td>${esc(source.module)}</td><td><strong>${esc(source.name)}</strong></td><td>${hubChip(source.status, hubTone(source.status))}</td><td>${esc(source.spine || '—')}</td><td>${esc(source.access)}</td><td>${esc(source.license)}</td><td>${esc(source.note)}</td></tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">PART 4 SOURCE REGISTER</span><h2>${esc(register.total ?? 0)} sources, ${esc(register.by_status?.wired ?? 0)} new wired</h2></div><div class="hub-chip-row">${statusChips}</div></div>
      <p class="hub-note">${esc(register.wired_note || '')}</p>
      <div class="hub-mod-grid">${modules}</div>
      <details class="hub-details"><summary>Full register table (${sources.length})</summary><div class="hub-scroll"><table class="hub-table"><thead><tr><th>Module</th><th>Source</th><th>Status</th><th>Spine target</th><th>Access</th><th>License</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div></details>
    </article>`;
  }

  function renderPart4() {
    const host = $('#part4-inner');
    if (!host) return;
    const p = state.part4 && state.part4.mode === state.mode ? state.part4 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 4 / ADDITIONS &amp; 2026 OVERRIDES</span><h2>${state.part4Error ? 'Part 4 request failed.' : 'Loading Part 4…'}</h2><p>${esc(state.part4Error || 'Reading OSS platform slots, free-source stubs, 2026 overrides, scope boundary, and shared-spine reuse.')}</p>${state.part4Error ? `<button type="button" class="hub-btn" data-part4-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part4HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part4SpineHtml(p)}
      ${part4PlatformsHtml(p)}
      ${part4OverridesHtml(p)}
      ${part4ScopeHtml(p)}
      ${part4RegisterHtml(p)}
    </div>`;
  }

  async function loadPart4(force = false) {
    const mode = state.mode;
    if (!force && state.part4 && state.part4Mode === mode) {
      if (state.view === 'part4') renderPart4();
      return;
    }
    state.part4Loading = true;
    state.part4Error = null;
    state.part4Mode = mode;
    if (state.view === 'part4') renderPart4();
    try {
      const doc = await fetchJSON(`/api/part4?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part4 = doc;
      state.part4Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part4Error = error.message || 'Request failed';
      state.part4 = null;
    } finally {
      if (state.mode === mode) {
        state.part4Loading = false;
        if (state.view === 'part4') renderPart4();
      }
    }
  }

  function p5Tone(status) {
    if (status === 'promoted') return 'acid';
    if (status === 'mundane_cause' || status === 'scope_rejected') return 'amber';
    return 'idle';
  }

  function part5HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.source_total, 'Free-source slots'],
      [s.join_patterns, 'Join patterns'],
      [s.promoted, 'Promoted leads'],
      [s.mundane_suppressed, 'Mundane held'],
      [s.excluded_from_automation, 'Excluded from polling'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 5 / FREE MOSAIC TRIANGULATION / ${p.synthetic ? 'SYNTHETIC DEMO' : 'LIVE — EMPTY WHERE NOT STUBBED'}</span>
        <h1>Join the planes. <em>Filter the noise.</em></h1>
        <p>Part 5 joins bureaucracy, physics, movement, and ownership on the shared spine. It defines 23 free-source slots, 5 cross-plane join patterns, and mandatory guardrails: two independent planes, mundane-cause checks, and entity scope only. Every source is a stub or a manual slot; EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap stay out of automated polling.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part5PatternsHtml(p) {
    const patterns = p.join_patterns || [];
    const rows = patterns.map((pattern) => `<article class="p5-pattern">
      <div class="p4-item-head"><div><span class="hub-domain">JOIN PATTERN · ${esc(String(pattern.id || '').replace(/_/g, ' '))}</span><h3>${esc(pattern.name)}</h3></div>${hubChip(`${pattern.promoted_count ?? 0}/${pattern.case_count ?? 0} PROMOTED`, pattern.promoted_count ? 'acid' : 'idle')}</div>
      <div class="p5-keyrow">${(pattern.join_keys || []).map((key) => `<span class="p5-key">${esc(key)}</span>`).join('')}</div>
      <p>${esc(pattern.rule)}</p>
      <div class="p4-contrib">${(pattern.sources || []).map((source) => `<span>${esc(source)}</span>`).join('')}</div>
      <div class="p5-pattern-foot"><span>cases <b>${esc(pattern.case_count ?? 0)}</b></span><span>promoted <b>${esc(pattern.promoted_count ?? 0)}</b></span><span>mundane held <b>${esc(pattern.suppressed_count ?? 0)}</b></span><span>needs planes <b>${esc(pattern.needs_more_planes_count ?? 0)}</b></span></div>
    </article>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">CROSS-PLANE MOSAIC JOIN KEYS / FIVE PATTERNS</span><h2>What joins to what?</h2></div>${hubChip(`${patterns.length} PATTERNS`, 'idle')}</div>
      <p class="hub-note">Join keys are listed per pattern. Live mode has no plane records, so nothing is joined.</p>
      <div class="p5-patterns">${rows}</div>
    </article>`;
  }

  function part5GuardrailsHtml(p) {
    const g = p.guardrails || {};
    const gate = g.orthogonal_gate || {};
    const mundane = g.mundane_cause_filter || {};
    const scope = g.entity_scope || {};
    const cost = g.local_cost || {};
    const flags = Object.entries(mundane.vnp46_quality_flags || {}).map(([flag, label]) => `<span><b>${esc(flag)}</b> ${esc(label)}</span>`).join('');
    const kp = mundane.kp_state || {};
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">MANDATORY GUARDRAILS / DISCONFIRMATION FIRST</span><h2>Promote only after the mundane is ruled out</h2></div>${hubChip(`${gate.promoted ?? 0} PROMOTED · ${mundane.suppressed_in_demo ?? 0} HELD`, 'amber')}</div>
      <p class="hub-note">The mundane-cause filter runs before escalation. Entity scope is checked first; private-individual tracking dossiers are never accepted.</p>
      <div class="p5-guard-grid">
        <div class="p5-guard-box"><span class="eyebrow">ORTHOGONAL GATE</span><p>${esc(gate.rule || '')}</p><p class="hub-foot">Minimum planes: <b>${esc(gate.min_planes ?? 2)}</b> · promoted: <b>${esc(gate.promoted ?? 0)}</b> · held for more planes: <b>${esc(gate.held_for_more_planes ?? 0)}</b></p></div>
        <div class="p5-guard-box"><span class="eyebrow">MUNDANE CAUSE FILTER</span><p>${esc(mundane.rule || '')}</p><div class="p5-flags">${flags}</div><p class="hub-foot">Kp threshold &lt; ${esc(mundane.kp_threshold ?? '—')} · current Kp ${esc(kp.value ?? '—')} (${esc(kp.status || 'unknown')}${kp.synthetic ? ', synthetic demo' : ''}) · NOTAM suppress: ${esc((mundane.notam_suppress_statuses || []).join(', '))} · also: ${esc((mundane.other_checks || []).join(', '))}</p></div>
        <div class="p5-guard-box"><span class="eyebrow">ENTITY SCOPE ONLY</span><p>${esc(scope.rule || '')}</p><p class="hub-foot">Allowed: ${esc((scope.allowed_types || []).join(', '))} · rejected: ${esc((scope.forbidden_types || []).join(', '))} · accepted ${esc(scope.accepted ?? 0)} / rejected ${esc(scope.rejected ?? 0)}</p></div>
        <div class="p5-guard-box"><span class="eyebrow">LOCAL COST</span><p>Data cost: <b>$${esc(cost.data_cost_usd ?? 0)}</b></p><p class="hub-foot">${esc(cost.note || '')}</p></div>
      </div>
    </article>`;
  }

  function part5ChangesHtml(p) {
    const changes = p.changes_2026 || [];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">2026 CHANGES &amp; OVERRIDES</span><h2>What moved this year</h2></div><span class="micro">${esc(changes.length)} NOTES</span></div>
      <div class="p5-changes">${changes.map((change) => `<div class="p5-change"><strong>${esc(change.title)}</strong><span>${esc(change.detail)}</span></div>`).join('')}</div>
    </article>`;
  }

  function part5CasesHtml(p) {
    const cases = p.candidates || [];
    const body = cases.map((c) => {
      const pattern = (p.join_patterns || []).find((row) => row.id === c.pattern);
      const patternName = pattern ? pattern.name : String(c.pattern || '').replace(/_/g, ' ');
      const planes = (c.planes || []).map((plane) => `<div class="p5-plane">
        <span class="p5-plane-tag is-${esc(plane.plane)}">${esc(plane.plane)}</span>
        <div><strong>${esc(plane.source_name || plane.source)}</strong><span>${esc(plane.detail)}</span><em>group ${esc(plane.independent_group_id || '—')}${plane.echo_of ? ` · ECHO OF ${esc(plane.echo_of)}` : ''}</em></div>
      </div>`).join('');
      const targets = (c.targets || []).map((target) => `<span class="p5-target"><b>${esc(target.type)}</b> ${esc(target.name)}${target.identifier ? ` · <em>${esc(target.identifier)}</em>` : ''}</span>`).join('');
      const checks = ((c.mundane || {}).checks || []).map((check) => `<span class="p5-checkline is-${check.pass === true ? 'ok' : check.pass === false ? 'fail' : 'na'}">${esc(check.check.replace(/_/g, ' '))} · ${esc(check.detail)}</span>`).join('');
      const heldReasons = (c.status_reasons || []).map((reason) => `<span>${esc(reason)}</span>`).join('');
      const suppress = c.status === 'mundane_cause'
        ? `<div class="p5-suppressed"><b>SUPPRESSED · MUNDANE CAUSE</b>${(c.suppression_reasons || []).map((reason) => `<span>${esc(reason)}</span>`).join('')}</div>`
        : '';
      const held = !c.promoted && c.status !== 'mundane_cause' && (c.status_reasons || []).length
        ? `<div class="p5-reasons"><b>WHY HELD</b>${heldReasons}</div>`
        : '';
      return `<details class="p5-case is-${esc(c.status)}" ${c.promoted ? 'open' : ''}>
        <summary><div><span class="hub-domain">${esc(patternName)} · ${esc(c.case_id)}</span><h3>${esc(c.title)}</h3></div>${hubChip(String(c.status || '').replace(/_/g, ' '), p5Tone(c.status))}</summary>
        <div class="p5-case-body">
          <p>${esc(c.summary)}</p>
          <div class="p5-targetrow">${targets}</div>
          <div class="p5-keyrow">${(c.join_keys || []).map((key) => `<span class="p5-key">${esc(key)}</span>`).join('')}</div>
          <div class="p5-plane-list">${planes}</div>
          <div class="p5-checks">
            <div><span class="eyebrow">ORTHOGONAL GATE</span><p>${esc((c.gate || {}).message || '')}</p><em>echo records ignored: ${esc((c.gate || {}).echo_records_ignored ?? 0)} · independent groups: ${esc((c.gate || {}).group_count ?? 0)}</em></div>
            <div><span class="eyebrow">MUNDANE-CAUSE CHECKS</span>${checks}</div>
          </div>
          ${suppress}${held}
          ${c.bis_rule_note ? `<div class="p5-note"><b>RULE WATCH</b><span>${esc(c.bis_rule_note)}</span></div>` : ''}
          <p class="hub-foot">${esc(c.provenance_note || '')} Review route: ${esc(String(c.review_route || '').replace(/_/g, ' '))}. Intent asserted: ${esc(c.intent_asserted)}.</p>
        </div>
      </details>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">CANDIDATE MOSAIC LEADS / LIVE RECORDS ONLY</span><h2>${cases.length ? `${cases.length} candidates, ${p.summary.promoted} promoted` : 'No cross-plane candidates'}</h2></div>${hubChip(`${p.summary.promoted ?? 0} PROMOTED`, p.summary.promoted ? 'acid' : 'idle')}</div>
      <p class="hub-note">${cases.length ? 'Promoted cases are review leads only, not proof of intent or wrongdoing. Held cases stay with human review. Expand a row for planes, join keys, and filter checks.' : 'Live Part 5 has no plane records. Every source is a stub or manual slot, so no join can run and no candidate is invented.'}</p>
      <div class="p5-cases">${body || '<div class="hub-empty-inline">No cross-plane records in live mode. All 21 free-source stubs, the FCC manual web form slot, and the BIS rule watch return zero records.</div>'}</div>
    </article>`;
  }

  function part5ExcludedHtml(p) {
    const rows = p.excluded_automation || [];
    const body = rows.map((row) => `<article class="p5-excluded">
      <div class="p4-item-head"><div><h3>${esc(row.name)}</h3><span class="hub-mono">${esc(row.source_id)} · ${esc(row.automation)}</span></div>${hubChip('NOT POLLED · 0 RECORDS', 'amber')}</div>
      <p>${esc(row.access)}</p>
      <p class="p4-rule">${esc(row.note)}</p>
      <p class="hub-foot">${esc((row.result || {}).message || '')}</p>
    </article>`).join('');
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">OUT OF AUTOMATED POLLING</span><h2>Paid or manual-only</h2></div>${hubChip(`${rows.length} EXCLUDED`, 'amber')}</div>
      <p class="hub-note">EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap stay out of automated polling. Stub only; no scrape, paid lookup, or mock.</p>
      <div class="p5-excluded-list">${body}</div>
    </article>`;
  }

  function part5SpineHtml(p) {
    const spine = p.spine || {};
    const items = spine.items || [];
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">SHARED SPINE / REUSED FROM PARTS 2-4</span><h2>No second engine</h2></div>${hubChip(`${spine.reused_count ?? 0} REUSED`, 'acid')}</div>
      <p class="hub-note">${esc(spine.note || '')}</p>
      <div class="p5-spine">${items.map((item) => `<div class="p5-spine-row"><div><span class="hub-domain">${esc(item.owner)} · ${esc(String(item.id || '').replace(/_/g, ' '))}</span><strong>${esc(item.component)}</strong></div><em>${esc(item.evidence || '—')}</em><p>${esc(item.rule || '')}</p></div>`).join('')}</div>
    </article>`;
  }

  function part5RegisterHtml(p) {
    const register = p.register || {};
    const sources = register.sources || [];
    const statusChips = Object.entries(register.by_status || {}).map(([status, count]) => hubChip(`${count} ${status}`, hubTone(status))).join(' ');
    const modules = Object.entries(register.by_module || {}).map(([module, counts]) => `<div class="hub-mod"><strong>${esc(module)}</strong><span>${Object.entries(counts).map(([status, count]) => `${esc(count)} ${esc(status)}`).join(' · ')}</span></div>`).join('');
    const rows = sources.map((source) => `<tr><td>${esc(source.module)}</td><td><strong>${esc(source.name)}</strong></td><td>${hubChip(source.status, hubTone(source.status))}</td><td>${esc(source.plane || '—')}</td><td>${esc(source.automation || '—')}</td><td>${esc(source.access)}</td><td>${esc(source.license)}</td><td>${esc(source.note)}</td></tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">PART 5 SOURCE REGISTER</span><h2>${esc(register.total ?? 0)} slots, ${esc(p.summary.automated_polling_now ?? 0)} polled</h2></div><div class="hub-chip-row">${statusChips}</div></div>
      <p class="hub-note">${esc(register.wired_note || '')}</p>
      <div class="hub-mod-grid">${modules}</div>
      <details class="hub-details"><summary>Full register table (${sources.length})</summary><div class="hub-scroll"><table class="hub-table"><thead><tr><th>Module</th><th>Source</th><th>Status</th><th>Plane</th><th>Automation</th><th>Access</th><th>License</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div></details>
    </article>`;
  }

  function renderPart5() {
    const host = $('#part5-inner');
    if (!host) return;
    const p = state.part5 && state.part5.mode === state.mode ? state.part5 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 5 / FREE MOSAIC TRIANGULATION</span><h2>${state.part5Error ? 'Part 5 request failed.' : 'Loading Part 5…'}</h2><p>${esc(state.part5Error || 'Reading join patterns, candidate guardrails, source stubs, exclusions, and shared-spine reuse.')}</p>${state.part5Error ? `<button type="button" class="hub-btn" data-part5-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part5HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part5PatternsHtml(p)}
      ${part5GuardrailsHtml(p)}
      ${part5ChangesHtml(p)}
      ${part5CasesHtml(p)}
      ${part5ExcludedHtml(p)}
      ${part5SpineHtml(p)}
      ${part5RegisterHtml(p)}
    </div>`;
  }

  async function loadPart5(force = false) {
    const mode = state.mode;
    if (!force && state.part5 && state.part5Mode === mode) {
      if (state.view === 'part5') renderPart5();
      return;
    }
    state.part5Loading = true;
    state.part5Error = null;
    state.part5Mode = mode;
    if (state.view === 'part5') renderPart5();
    try {
      const doc = await fetchJSON(`/api/part5?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part5 = doc;
      state.part5Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part5Error = error.message || 'Request failed';
      state.part5 = null;
    } finally {
      if (state.mode === mode) {
        state.part5Loading = false;
        if (state.view === 'part5') renderPart5();
      }
    }
  }

  function p6Tone(status) {
    if (['ok', 'not_modified'].includes(status)) return 'acid';
    if (['circuit_open', 'rate_limited_local', 'blocked_missing_config'].includes(status)) return 'amber';
    return 'idle';
  }

  function p6When(value) {
    if (!value) return '—';
    return fmtDayTime(value);
  }

  function part6HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.providers, 'Provider policies'],
      [s.active_rest_providers, 'REST at 30 min'],
      [s.bulk_delta_providers, 'Bulk / delta'],
      [s.missing_rate_limit_configs, 'Missing configs'],
      [s.circuit_open_now, 'Circuits open'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 6 / RATE LIMITING &amp; 30-MINUTE CADENCE / ${p.mode === 'demo' ? 'DEMO VIEW' : 'LIVE LOCAL STATE'}</span>
        <h1>Thirty minutes. <em>Never faster.</em></h1>
        <p>Every active REST poll runs through one guarded HTTP client at a 30-minute baseline. The guard adds a tuple-keyed TTL + ETag cache, a persistent per-provider token bucket, Retry-After and exponential backoff, and a 30-minute circuit breaker. Bulk and delta feeds run daily or weekly. Missing rate-limit config fails closed before any network call.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part6GuardrailsHtml(p) {
    const rows = p.guardrails || [];
    const body = rows.map((row, index) => `<article class="p6-guard">
      <div class="p4-item-head"><div><span class="hub-domain">GUARD ${pad2(index + 1)}</span><h3>${esc(row.title)}</h3></div>${hubChip('ENFORCED', 'acid')}</div>
      <p>${esc(row.rule)}</p>
      <div class="p5-keyrow">${(row.fields || []).map((field) => `<span class="p5-key">${esc(field)}</span>`).join('')}</div>
    </article>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">CORE OUTBOUND GUARDS / APPLY TO EVERY ADAPTER</span><h2>Seven controls before a request leaves</h2></div>${hubChip(`${rows.length} GUARDS`, 'acid')}</div>
      <p class="hub-note">All outbound calls share one <code>HttpClient.fetch_with_guard(provider, url, params, ttl_s)</code>. Connector files contain no raw HTTP get or fetch calls.</p>
      <div class="p6-guards">${body}</div>
    </article>`;
  }

  function part6CadenceHtml(p) {
    const c = p.cadence || {};
    const s = p.summary || {};
    const rows = [
      ['REST baseline', `${esc(c.baseline_seconds ?? 1800)} s (${esc(c.baseline_label || '30 minutes')})`],
      ['Scheduler floor', `${esc(c.scheduler_floor_seconds ?? 1800)} s`],
      ['Scheduler default', `${esc(c.scheduler_default_seconds ?? 0)} s`],
      ['Scheduler effective', `${esc(c.scheduler_effective_seconds ?? 0)} s`],
      ['Bulk / delta daily', `${esc(c.bulk_daily_seconds ?? 86400)} s`],
      ['Retry base', `${esc(s.retry_base_seconds ?? 2)} s`],
      ['Max retries', esc(s.max_retries ?? 5)],
      ['Circuit cooldown', `${esc(s.circuit_cooldown_seconds ?? 1800)} s`],
    ];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">CADENCE &amp; RETRY BASELINE</span><h2>30 minutes, not 5</h2></div>${hubChip('FAIL CLOSED', p.summary?.fail_closed ? 'acid' : 'amber')}</div>
      <p class="hub-note">${esc(c.rest_rule || '')} ${esc(c.bulk_rule || '')}</p>
      <div class="p6-kv">${rows.map(([label, value]) => `<div><span>${esc(label)}</span><b>${value}</b></div>`).join('')}</div>
    </article>`;
  }

  function part6RulesHtml(p) {
    const rules = p.provider_rules || {};
    const active = rules.active_rest || [];
    const bulk = rules.bulk_delta || [];
    const line = (row) => `<div class="p6-rule"><div><strong>${esc(row.name)}</strong><span>${esc(row.provider)}</span></div><b>${esc(row.interval_seconds)} s</b></div>`;
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">MODIFIED PROVIDER RULES / PARTS 1-5</span><h2>What runs at 30 minutes</h2></div>${hubChip(`${active.length} REST · ${bulk.length} BULK`, 'idle')}</div>
      <div class="p6-rule-cols">
        <div><span class="eyebrow">ACTIVE REST / 30 MIN</span>${active.map(line).join('')}</div>
        <div><span class="eyebrow">BULK / DELTA / DAILY</span>${bulk.map(line).join('')}</div>
      </div>
    </article>`;
  }

  function part6ProvidersHtml(p) {
    const providers = p.providers || [];
    const rows = providers.map((row) => {
      const health = row.health || {};
      const usage = row.usage || {};
      const status = health.status || 'not run';
      return `<tr>
        <td><strong>${esc(row.name)}</strong><span class="p6-sub">${esc(row.provider)} · ${esc(row.rule_group)}</span></td>
        <td>${hubChip(row.mode === 'bulk_delta' ? 'BULK / DELTA' : 'REST', row.mode === 'bulk_delta' ? 'amber' : 'acid')}</td>
        <td>${esc(row.cadence_label)}<span class="p6-sub">${esc(row.interval_seconds)} s</span></td>
        <td>${esc(row.requests_per_window)} / ${esc(row.window_seconds)} s</td>
        <td>${esc(row.default_ttl_seconds)} s</td>
        <td>${hubChip(status, p6Tone(status))}<span class="p6-sub">${esc(usage.req_count ?? 0)} req in window</span></td>
        <td>${esc(row.cache_entries ?? 0)} cached</td>
        <td>${row.valid ? 'valid' : 'INVALID'}</td>
      </tr>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">PROVIDER RATE-LIMIT REGISTRY</span><h2>${esc(providers.length)} policies, ${esc(p.summary?.rate_limit_configs_valid ?? 0)} valid</h2></div>${hubChip(`${p.summary?.missing_rate_limit_configs ?? 0} MISSING`, p.summary?.missing_rate_limit_configs ? 'amber' : 'acid')}</div>
      <p class="hub-note">Each row is a fail-closed contract. Missing or invalid rate-limit fields refuse the poll before any network call. <strong>Requests per window</strong> caps bursts, including retries; cadence caps how often the same endpoint and parameters can be polled.</p>
      <div class="hub-scroll"><table class="hub-table p6-table"><thead><tr><th>Provider</th><th>Mode</th><th>Cadence</th><th>Bucket</th><th>TTL</th><th>Health</th><th>Cache</th><th>Config</th></tr></thead><tbody>${rows}</tbody></table></div>
    </article>`;
  }

  function part6UsageHtml(p) {
    const rows = p.usage_log || [];
    const body = rows.map((row) => `<tr><td><strong>${esc(row.provider)}</strong></td><td>${esc(p6When(row.window_start))}</td><td>${esc(row.req_count)}</td><td>${esc(p6When(row.last_429_at))}</td><td>${esc(p6When(row.circuit_open_until))}</td></tr>`).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">PERSISTED TOKEN BUCKET / api_usage_log</span><h2>Counters survive restarts</h2></div>${hubChip(`${rows.length} WINDOWS`, 'idle')}</div>
      <p class="hub-note">Columns: provider, window_start, req_count, last_429_at, circuit_open_until. Fixed-window counters live in SQLite.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table"><thead><tr><th>Provider</th><th>Window start</th><th>Requests</th><th>Last 429</th><th>Circuit open until</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No usage rows yet. A poll consumes one token per network attempt, including retries.</div>'}
    </article>`;
  }

  function part6HealthHtml(p) {
    const rows = p.health || [];
    const body = rows.map((row) => `<tr><td><strong>${esc(row.provider)}</strong></td><td>${hubChip(row.status, p6Tone(row.status))}</td><td>${esc(row.last_status_code ?? '—')}</td><td>${esc(row.consecutive_failures ?? 0)}</td><td>${esc(row.retries ?? 0)}</td><td>${esc(p6When(row.last_network_at))}</td></tr>`).join('');
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">PROVIDER HEALTH / ingest_health</span><h2>Circuit state</h2></div>${hubChip(`${rows.length} ROWS`, 'idle')}</div>
      <p class="hub-note">A failed retry loop opens that provider's circuit for 30 minutes. Other providers keep running.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table"><thead><tr><th>Provider</th><th>Status</th><th>Code</th><th>Fails</th><th>Retries</th><th>Last network</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No provider health rows yet. Health is logged on network attempts and circuit changes.</div>'}
    </article>`;
  }

  function part6CacheHtml(p) {
    const cache = p.cache || {};
    const byProvider = Object.entries(cache.by_provider || {});
    const schema = p.schema || {};
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">LOCAL CACHE / TUPLE KEY + TTL + ETAG</span><h2>${esc(cache.entries ?? 0)} cached responses</h2></div>${hubChip(`${cache.fresh ?? 0} FRESH`, cache.entries ? 'acid' : 'idle')}</div>
      <p class="hub-note">Keyed by (provider, endpoint, params_hash). Re-checks send If-None-Match and If-Modified-Since; HTTP 304 reuses stored bytes.</p>
      <div class="p6-kv">
        <div><span>Entries</span><b>${esc(cache.entries ?? 0)}</b></div>
        <div><span>Fresh / stale</span><b>${esc(cache.fresh ?? 0)} / ${esc(cache.stale ?? 0)}</b></div>
        <div><span>Stored bytes</span><b>${esc(cache.bytes ?? 0)}</b></div>
        <div><span>Providers cached</span><b>${esc(byProvider.length)}</b></div>
      </div>
    </article>
    <article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">GUARD SCHEMA / REQUIRED TABLES</span><h2>Fail closed by construction</h2></div>${hubChip('SQLITE', 'idle')}</div>
      <p class="hub-note">api_usage_log has exactly the required columns. ingest_health records status and circuit cooldown. http_guard_cache and http_guard_state persist responses and last attempts.</p>
      <div class="p6-schema">${Object.entries(schema).map(([table, columns]) => `<div><strong>${esc(table)}</strong><span>${esc((columns || []).join(', '))}</span></div>`).join('')}</div>
    </article>`;
  }

  function renderPart6() {
    const host = $('#part6-inner');
    if (!host) return;
    const p = state.part6 && state.part6.mode === state.mode ? state.part6 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 6 / RATE LIMITING &amp; 30-MINUTE CADENCE</span><h2>${state.part6Error ? 'Part 6 request failed.' : 'Loading Part 6…'}</h2><p>${esc(state.part6Error || 'Reading provider policies, token buckets, cache state, and circuit health.')}</p>${state.part6Error ? `<button type="button" class="hub-btn" data-part6-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part6HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part6GuardrailsHtml(p)}
      ${part6CadenceHtml(p)}
      ${part6RulesHtml(p)}
      ${part6ProvidersHtml(p)}
      ${part6UsageHtml(p)}
      ${part6HealthHtml(p)}
      ${part6CacheHtml(p)}
    </div>`;
  }

  async function loadPart6(force = false) {
    const mode = state.mode;
    if (!force && state.part6 && state.part6Mode === mode) {
      if (state.view === 'part6') renderPart6();
      return;
    }
    state.part6Loading = true;
    state.part6Error = null;
    state.part6Mode = mode;
    if (state.view === 'part6') renderPart6();
    try {
      const doc = await fetchJSON(`/api/part6?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part6 = doc;
      state.part6Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part6Error = error.message || 'Request failed';
      state.part6 = null;
    } finally {
      if (state.mode === mode) {
        state.part6Loading = false;
        if (state.view === 'part6') renderPart6();
      }
    }
  }

  function p7Tone(status) {
    if (['promoted', 'pass', 'ok', 'wired', 'reused', 'rolling'].includes(status)) return 'acid';
    if (['suppressed', 'fail', 'static', 'stub'].includes(status)) return 'amber';
    return 'idle';
  }

  function p7When(value) {
    if (!value) return '—';
    return fmtDayTime(value);
  }

  function p7DomainLabel(p, id) {
    const meta = (p && p.domains) || {};
    return (meta[id] && meta[id].label) || id;
  }

  function part7HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.promoted_alerts ?? 0, 'Promoted alerts'],
      [s.suppressed_alerts ?? 0, 'Suppressed noise'],
      [s.anomalies_flagged ?? 0, 'Anomalies flagged'],
      [s.baseline_ready ?? 0, 'Baselines ready'],
      [s.wired_sources ?? 0, 'Wired sources'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 7 / CROSS-DOMAIN PHYSICAL PROXY FUSION / ${p.mode === 'demo' ? 'DEMO VIEW' : 'LIVE LOCAL STATE'}</span>
        <h1>Two domains, <em>or it stays noise.</em></h1>
        <p>Free public proxy feeds at a 30-minute guarded cadence. Every reading enters <code>proxy_observations</code> for a rolling 30-day baseline. A metric triggers only above ${esc(s.sigma_threshold ?? 2.5)} sigma (static thresholds before 14 days). Single-source noise stays suppressed; a mobile dashboard alert needs 2 or more independent domains within 50 km and 60 minutes. Strictly $0 public data: no paid API, raw waveform, restricted telecom or subsea feed.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part7AlertCardHtml(p, alert) {
    const check = alert.disconfirmation_check || {};
    const checks = check.checks || [];
    const contributors = alert.contributors || [];
    const checkRows = checks.map((row) => {
      const tone = row.pass === false ? 'is-fail' : row.pass === true ? 'is-pass' : 'is-na';
      const label = row.pass === false ? 'FAIL' : row.pass === true ? 'PASS' : 'N/A';
      return `<li class="p7-check ${tone}"><b>${label}</b><span><strong>${esc(row.label)}</strong> ${esc(row.detail)}</span></li>`;
    }).join('');
    const contributorRows = contributors.map((c) => {
      const bits = [p7DomainLabel(p, c.domain), c.metric, c.value != null ? `${c.value}${c.unit ? ` ${c.unit}` : ''}` : '', c.distance_km != null ? `${c.distance_km} km` : '', c.time_gap_minutes != null ? `${c.time_gap_minutes} min` : '', c.z_score != null ? `z ${c.z_score}` : ''].filter(Boolean);
      return `<div><strong>${esc(c.source)}</strong><span>${esc(bits.join(' · '))}${c.synthetic ? ' · synthetic' : ''}</span></div>`;
    }).join('');
    return `<article class="p7-alert">
      <div class="p7-alert-head">
        <div><span class="eyebrow">MOBILE DASHBOARD ALERT / ${esc((alert.domains || []).length)} INDEPENDENT DOMAINS</span><h3>${esc(alert.summary)}</h3></div>
        <div class="p7-score"><strong>${esc(alert.confidence_score)}</strong><span>confidence</span></div>
      </div>
      <div class="p7-tuple">
        <div><span>timestamp</span><b>${esc(p7When(alert.timestamp))}</b></div>
        <div><span>lat / lon</span><b>${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))}</b></div>
        <div><span>confidence_score</span><b>${esc(alert.confidence_score)}</b></div>
        <div><span>disconfirmation_check</span><b>${esc(check.overall || '')}</b></div>
      </div>
      <div class="p7-sources"><span class="p7-label">proxy_sources</span>${(alert.proxy_sources || []).map((source) => `<span class="p5-key">${esc(source)}</span>`).join('')}</div>
      <div class="p7-domainrow">${(alert.domains || []).map((domain) => hubChip(p7DomainLabel(p, domain), 'idle')).join('')}</div>
      <div class="p7-contributors">${contributorRows}</div>
      <details class="hub-details"><summary>Disconfirmation check (${checks.length})</summary><ul class="p7-checks">${checkRows}</ul></details>
    </article>`;
  }

  function part7AlertsHtml(p) {
    const alerts = p.alerts || [];
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">MOBILE DASHBOARD ALERTS / PROMOTED ≥ 2 DOMAINS</span><h2>${esc(alerts.length)} promoted cue(s)</h2></div>${hubChip(`${esc(p.summary?.promoted_alerts ?? 0)} PROMOTED`, alerts.length ? 'acid' : 'idle')}</div>
      <p class="hub-note">Output tuple: <code>(timestamp, lat/lon, proxy_sources, confidence_score, disconfirmation_check)</code>. A promoted cue is a collection lead, not confirmation of an explosion, jamming or attack.</p>
      ${alerts.length ? `<div class="p7-alert-list">${alerts.map((alert) => part7AlertCardHtml(p, alert)).join('')}</div>` : '<div class="hub-empty-inline">No promoted alert meets the 2-domain rule yet. Single-source anomalies stay in suppressed noise below.</div>'}
    </article>`;
  }

  function part7SuppressedHtml(p) {
    const rows = p.suppressed || [];
    const body = rows.map((alert) => {
      const check = alert.disconfirmation_check || {};
      return `<div class="p7-suppressed-item">
        <div><strong>${esc((alert.domains || []).map((d) => p7DomainLabel(p, d)).join(' + ') || 'unknown domain')}</strong><span>${esc(p7When(alert.timestamp))} · ${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))} · score ${esc(alert.confidence_score)}</span></div>
        ${hubChip('SUPPRESSED', 'amber')}
        <p>${esc((check.suppressed_reasons || []).join(' '))}</p>
      </div>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">SUPPRESSED SINGLE-SOURCE NOISE / NOT ON MOBILE DASHBOARD</span><h2>${esc(rows.length)} held candidate(s)</h2></div>${hubChip(`${esc(rows.length)} SUPPRESSED`, rows.length ? 'amber' : 'idle')}</div>
      <p class="hub-note">Candidates fail when fewer than 2 independent domains or 2 sources align, or when a global storm, weather front or missing context disconfirms the reading.</p>
      ${rows.length ? `<div class="p7-suppressed">${body}</div>` : '<div class="hub-empty-inline">No suppressed candidates in the lookback window.</div>'}
    </article>`;
  }

  function part7ModulesHtml(p) {
    const modules = p.modules || [];
    const cards = modules.map((m) => `<article class="p6-guard p7-module">
      <div class="p4-item-head"><div><span class="hub-domain">MODULE ${pad2(m.number || 0)}</span><h3>${esc(m.name)}</h3><span class="p7-module-short">${esc(m.short || '')}</span></div>${hubChip((m.domains || []).join(' · '), 'idle')}</div>
      <p>${esc(m.question || '')}</p>
      <p>${esc(m.rule || '')}</p>
      <div class="p7-module-foot"><span>${esc(m.output || '')}</span><div class="p5-keyrow">${(m.sources || []).map((s) => `<span class="p5-key">${esc(s)}</span>`).join('')}</div></div>
    </article>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE PROXY MODULES / TWO PHYSICAL + ONE FUSION LANE</span><h2>RF, acoustic/blast, and cross-domain fusion</h2></div>${hubChip('$0 PUBLIC FEEDS', 'acid')}</div>
      <p class="hub-note">Every live poll uses the Part 6 <code>fetch_with_guard()</code> at 1,800 seconds with TTL + ETag cache. No paid API, raw high-frequency waveform, restricted telecom or subsea data is ingested.</p>
      <div class="p7-modules">${cards}</div>
    </article>`;
  }

  function part7BaselinesHtml(p) {
    const rows = p.baselines || [];
    const t = p.thresholds || {};
    const body = rows.map((row) => `<tr>
      <td><strong>${esc(row.label || row.metric)}</strong><span class="p6-sub">${esc(row.metric)} · ${esc(p7DomainLabel(p, row.domain))}</span></td>
      <td>${esc(row.source)}</td>
      <td>${esc(row.distinct_days ?? 0)} d<span class="p6-sub">${esc(row.sample_count ?? 0)} prior</span></td>
      <td>${hubChip(row.mode, p7Tone(row.mode))}<span class="p6-sub">${row.ready ? 'rolling' : 'static fallback'}</span></td>
      <td>${row.mean != null ? esc(row.mean) : '—'}<span class="p6-sub">σ ${row.std != null ? esc(row.std) : '—'}</span></td>
      <td>${row.latest_z_score != null ? esc(row.latest_z_score) : '—'}<span class="p6-sub">${row.latest_is_anomaly ? 'FLAGGED' : 'in range'}</span></td>
      <td>${hubChip(row.latest_is_anomaly ? 'ANOMALY' : 'NORMAL', row.latest_is_anomaly ? 'amber' : 'idle')}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">ROLLING 30-DAY BASELINES / proxy_observations</span><h2>${esc(rows.length)} sensor baseline(s)</h2></div>${hubChip(`> ${esc(t.sigma ?? 2.5)}σ`, 'acid')}</div>
      <p class="hub-note">Trigger when the metric deviates by more than ${esc(t.sigma ?? 2.5)}σ from its rolling prior baseline. Until ${esc(t.min_baseline_days ?? 14)} distinct days accrue, the static threshold is used and the reading is marked static.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Metric</th><th>Source</th><th>History</th><th>Mode</th><th>Mean / σ</th><th>Latest z</th><th>State</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No sensor baseline rows yet. Live readings appear after a guarded poll.</div>'}
      <p class="hub-foot">Static thresholds: ${Object.entries(t.static_thresholds || {}).map(([key, value]) => `<code>${esc(key)}</code> ${esc(value)}`).join(' · ')}</p>
    </article>`;
  }

  function part7ThresholdsHtml(p) {
    const t = p.thresholds || {};
    const fields = p.alert_output_fields || [];
    const schema = p.schema || {};
    const rows = [
      ['Rolling baseline', `${esc(t.rolling_baseline_days ?? 30)} days`],
      ['Minimum history', `${esc(t.min_baseline_days ?? 14)} distinct days`],
      ['Sigma trigger', `> ${esc(t.sigma ?? 2.5)}σ`],
      ['Radius', `${esc(t.radius_km ?? 50)} km`],
      ['Time window', `${esc(t.window_minutes ?? 60)} min`],
      ['Independent domains', `≥ ${esc(t.min_independent_domains ?? 2)}`],
      ['Corroborating sources', `≥ ${esc(t.min_corroborating_sources ?? 2)}`],
      ['Guard cadence', `${esc(p.summary?.poll_interval_seconds ?? 1800)} s`],
    ];
    return `<article class="hub-card hub-span-5">
      <div class="hub-card-head"><div><span class="eyebrow">ALERT LOGIC &amp; OUTPUT TUPLE</span><h2>Baseline, corroboration, output</h2></div>${hubChip('FAIL CLOSED', 'acid')}</div>
      <div class="p6-kv">${rows.map(([label, value]) => `<div><span>${esc(label)}</span><b>${value}</b></div>`).join('')}</div>
      <div class="p7-fieldrow">${fields.map((f) => `<span class="p5-key">${esc(f)}</span>`).join('')}</div>
      <div class="p6-schema">${Object.entries(schema).map(([table, cols]) => `<div><strong>${esc(table)}</strong><span>${esc((cols || []).join(', '))}</span></div>`).join('')}</div>
    </article>`;
  }

  function part7GuardrailsHtml(p) {
    const rows = p.guardrails || [];
    const body = rows.map((row, index) => `<article class="p6-guard"><div class="p4-item-head"><div><span class="hub-domain">RULE ${pad2(index + 1)}</span><h3>${esc(row.title)}</h3></div>${hubChip('ENFORCED', 'acid')}</div><p>${esc(row.rule)}</p></article>`).join('');
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">PART 7 GUARDRAILS / EVERY CANDIDATE</span><h2>${esc(rows.length)} rules before promotion</h2></div>${hubChip('$0 · NO WAVEFORMS', 'acid')}</div>
      <div class="p7-guards">${body}</div>
    </article>`;
  }

  function part7SourcesHtml(p) {
    const rows = p.sources || [];
    const body = rows.map((row) => `<tr>
      <td><strong>${esc(row.name)}</strong><span class="p6-sub">${esc(row.id)} · ${esc(row.module)}</span></td>
      <td>${esc(p7DomainLabel(p, row.domain))}</td>
      <td>${hubChip(row.status, p7Tone(row.status))}<span class="p6-sub">$${esc(row.cost_usd ?? 0)} · ${row.waveform_free ? 'no waveform' : 'waveform'}</span></td>
      <td>${esc(row.access)}</td>
      <td>${esc(row.license)}</td>
      <td>${esc(row.note)}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE PROXY SOURCE REGISTER / $0 ONLY</span><h2>${esc(rows.length)} sources, ${esc(p.summary?.wired_sources ?? 0)} wired, ${esc(p.summary?.stub_sources ?? 0)} stub</h2></div>${hubChip('NO PAID / NO RAW WAVEFORM', 'acid')}</div>
      <p class="hub-note">Every live source is free or keyless and polled through the guard. Stubs send no request. Reused sources read existing Part 1/3 rows.</p>
      <div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Source</th><th>Domain</th><th>Status / cost</th><th>Access</th><th>Licence</th><th>Rule</th></tr></thead><tbody>${body}</tbody></table></div>
    </article>`;
  }

  function part7ObservationsHtml(p) {
    const rows = (p.observations || []).slice(0, 40);
    const body = rows.map((row) => `<tr>
      <td>${esc(p7When(row.observed_at))}${row.synthetic ? '<span class="p6-sub">synthetic</span>' : ''}</td>
      <td><strong>${esc(row.metric)}</strong><span class="p6-sub">${esc(row.source)} · ${esc(p7DomainLabel(p, row.domain))}</span></td>
      <td>${esc(row.value)} ${esc(row.unit || '')}</td>
      <td>${esc(p7DomainLabel(p, row.domain))}<span class="p6-sub">${esc(row.role)}</span></td>
      <td>${row.z_score != null ? `z ${esc(row.z_score)}` : '—'}<span class="p6-sub">${esc(row.baseline_mode || '')}${row.baseline_days ? ` · ${esc(row.baseline_days)} d` : ''}</span></td>
      <td>${hubChip(row.is_anomaly ? 'FLAGGED' : 'in range', row.is_anomaly ? 'amber' : 'idle')}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-7">
      <div class="hub-card-head"><div><span class="eyebrow">RECENT PROXY READINGS / proxy_observations</span><h2>Latest ${esc(rows.length)} of ${esc(p.summary?.observations_total ?? 0)}</h2></div>${hubChip(`${esc(p.summary?.anomalies_flagged ?? 0)} FLAGGED`, p.summary?.anomalies_flagged ? 'amber' : 'idle')}</div>
      <p class="hub-note">Every reading is logged with source, metric, value, location, observed_at, role and raw JSON. Context rows (Kp/Dst) feed disconfirmation, not alerts. Signal rows supply cross-domain alignment.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Observed</th><th>Metric / source</th><th>Value</th><th>Domain / role</th><th>Baseline</th><th>State</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No proxy observations yet. Live readings are logged by the guarded connectors on each 30-minute cycle.</div>'}
    </article>`;
  }

  function renderPart7() {
    const host = $('#part7-inner');
    if (!host) return;
    const p = state.part7 && state.part7.mode === state.mode ? state.part7 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 7 / CROSS-DOMAIN PHYSICAL PROXY FUSION</span><h2>${state.part7Error ? 'Part 7 request failed.' : 'Loading Part 7…'}</h2><p>${esc(state.part7Error || 'Reading proxy observations, rolling baselines, disconfirmation checks and promoted alerts.')}</p>${state.part7Error ? `<button type="button" class="hub-btn" data-part7-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part7HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part7AlertsHtml(p)}
      ${part7SuppressedHtml(p)}
      ${part7ModulesHtml(p)}
      ${part7BaselinesHtml(p)}
      ${part7ThresholdsHtml(p)}
      ${part7ObservationsHtml(p)}
      ${part7GuardrailsHtml(p)}
      ${part7SourcesHtml(p)}
    </div>`;
  }

  async function loadPart7(force = false) {
    const mode = state.mode;
    if (!force && state.part7 && state.part7Mode === mode) {
      if (state.view === 'part7') renderPart7();
      return;
    }
    state.part7Loading = true;
    state.part7Error = null;
    state.part7Mode = mode;
    if (state.view === 'part7') renderPart7();
    try {
      const doc = await fetchJSON(`/api/part7?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part7 = doc;
      state.part7Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part7Error = error.message || 'Request failed';
      state.part7 = null;
    } finally {
      if (state.mode === mode) {
        state.part7Loading = false;
        if (state.view === 'part7') renderPart7();
      }
    }
  }

  function p8Tone(status) {
    if (['promoted', 'pass', 'ok', 'wired', 'reused', 'clear', 'radar'].includes(status)) return 'acid';
    if (['suppressed', 'fail', 'active', 'unknown', 'stub'].includes(status)) return 'amber';
    return 'idle';
  }

  function p8DomainLabel(p, id) {
    const meta = (p && p.domains) || {};
    return (meta[id] && meta[id].label) || id;
  }

  function p8When(value) {
    if (!value) return '—';
    return fmtDayTime(value);
  }

  function part8HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.promoted_alerts ?? 0, 'Promoted alerts'],
      [s.suppressed_alerts ?? 0, 'Suppressed'],
      [s.flagged_scans ?? 0, 'Flagged scans'],
      [s.stations ?? 4, 'Radar stations'],
      [s.wired_sources ?? 0, 'Wired sources'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 8 / WEATHER RADAR PARTICULATE &amp; CHAFF PROXY / ${p.mode === 'demo' ? 'DEMO VIEW' : 'LIVE LOCAL STATE'}</span>
        <h1>Low CC. <em>No weather. Two domains.</em></h1>
        <p>NEXRAD Level II from the $0 AWS Open Data archive bucket and active alerts from api.weather.gov, polled at a 30-minute guarded cadence. Flag high reflectivity with CC &lt; ${esc(s.cc_threshold ?? 0.8)} and no active precipitation alert. Missing or stale NWS context fails closed. A mobile dashboard alert needs 2 or more independent domains within ${esc(s.radius_km ?? 50)} km and ${esc(s.window_minutes ?? 60)} minutes. No paid API key, no raw waveform, no restricted data.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part8AlertCardHtml(p, alert) {
    const check = alert.disconfirmation_check || {};
    const checks = check.checks || [];
    const contributors = alert.contributors || [];
    const checkRows = checks.map((row) => {
      const tone = row.pass === false ? 'is-fail' : row.pass === true ? 'is-pass' : 'is-na';
      const label = row.pass === false ? 'FAIL' : row.pass === true ? 'PASS' : 'N/A';
      return `<li class="p7-check ${tone}"><b>${label}</b><span><strong>${esc(row.label)}</strong> ${esc(row.detail)}</span></li>`;
    }).join('');
    const contributorRows = contributors.map((c) => {
      const bits = [p8DomainLabel(p, c.domain), c.metric, c.value != null ? `${c.value}${c.unit ? ` ${c.unit}` : ''}` : '', c.cc_value != null ? `CC ${c.cc_value}` : '', c.distance_km != null ? `${c.distance_km} km` : '', c.time_gap_minutes != null ? `${c.time_gap_minutes} min` : '', c.spatial_alignment === 'aoi_time_only' ? 'AOI time only' : ''].filter(Boolean);
      return `<div><strong>${esc(c.source)}</strong><span>${esc(bits.join(' · '))}${c.synthetic ? ' · synthetic' : ''}</span></div>`;
    }).join('');
    return `<article class="p7-alert">
      <div class="p7-alert-head">
        <div><span class="eyebrow">MOBILE DASHBOARD ALERT / ${esc((alert.domains || []).length)} INDEPENDENT DOMAINS</span><h3>${esc(alert.summary)}</h3></div>
        <div class="p7-score"><strong>${esc(alert.confidence_score)}</strong><span>confidence</span></div>
      </div>
      <div class="p7-tuple p8-tuple">
        <div><span>timestamp</span><b>${esc(p8When(alert.timestamp))}</b></div>
        <div><span>station_id</span><b>${esc(alert.station_id)}</b></div>
        <div><span>lat / lon</span><b>${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))}</b></div>
        <div><span>cc_value</span><b>${esc(alert.cc_value)}</b></div>
        <div><span>reflectivity_dbz</span><b>${esc(alert.reflectivity_dbz)} dBZ</b></div>
        <div><span>confidence_score</span><b>${esc(alert.confidence_score)}</b></div>
      </div>
      <div class="p7-sources"><span class="p7-label">corroborated_sources</span>${(alert.corroborated_sources || []).map((source) => `<span class="p5-key">${esc(source)}</span>`).join('')}</div>
      <div class="p7-domainrow">${(alert.domains || []).map((domain) => hubChip(p8DomainLabel(p, domain), 'idle')).join('')}</div>
      <div class="p7-contributors">${contributorRows}</div>
      <details class="hub-details"><summary>Disconfirmation check (${checks.length})</summary><ul class="p7-checks">${checkRows}</ul></details>
    </article>`;
  }

  function part8AlertsHtml(p) {
    const alerts = p.alerts || [];
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">MOBILE DASHBOARD ALERTS / PROMOTED ≥ 2 DOMAINS</span><h2>${esc(alerts.length)} promoted cue(s)</h2></div>${hubChip(`${esc(p.summary?.promoted_alerts ?? 0)} PROMOTED`, alerts.length ? 'acid' : 'idle')}</div>
      <p class="hub-note">Output tuple: <code>(timestamp, station_id, lat/lon, cc_value, reflectivity_dbz, corroborated_sources)</code>. A low-CC return is a collection cue, not confirmation of chaff, smoke, fire, or an attack.</p>
      ${alerts.length ? `<div class="p7-alert-list">${alerts.map((alert) => part8AlertCardHtml(p, alert)).join('')}</div>` : '<div class="hub-empty-inline">No promoted alert meets the 2-domain rule yet. Single-source or weather-suppressed returns stay below.</div>'}
    </article>`;
  }

  function part8SuppressedHtml(p) {
    const rows = p.suppressed || [];
    const body = rows.map((alert) => {
      const check = alert.disconfirmation_check || {};
      return `<div class="p7-suppressed-item">
        <div><strong>${esc(alert.station_id)} · CC ${esc(alert.cc_value ?? '—')} · ${esc(alert.reflectivity_dbz ?? '—')} dBZ</strong><span>${esc(p8When(alert.timestamp))} · ${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))} · score ${esc(alert.confidence_score)}</span></div>
        ${hubChip('SUPPRESSED', 'amber')}
        <p>${esc((check.suppressed_reasons || []).join(' '))}</p>
      </div>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">SUPPRESSED RETURNS / NOT ON MOBILE DASHBOARD</span><h2>${esc(rows.length)} held candidate(s)</h2></div>${hubChip(`${esc(rows.length)} SUPPRESSED`, rows.length ? 'amber' : 'idle')}</div>
      <p class="hub-note">A candidate is held when NWS weather context is active or missing, or when fewer than 2 independent domains and 2 sources align within 50 km and 60 minutes.</p>
      ${rows.length ? `<div class="p7-suppressed">${body}</div>` : '<div class="hub-empty-inline">No suppressed candidates in the lookback window.</div>'}
    </article>`;
  }

  function part8StationsHtml(p) {
    const rows = p.stations || [];
    const body = rows.map((row) => {
      const weather = row.weather_status || 'unknown';
      return `<tr>
        <td><strong>${esc(row.id)}</strong><span class="p6-sub">${esc(row.name)} · ${esc(row.purpose || '')}</span></td>
        <td>${esc(p8When(row.last_scan_at))}${row.synthetic ? '<span class="p6-sub">synthetic</span>' : ''}</td>
        <td>${row.cc_value != null ? esc(row.cc_value) : '—'}</td>
        <td>${row.reflectivity_dbz != null ? `${esc(row.reflectivity_dbz)} dBZ` : '—'}</td>
        <td>${esc(row.flagged_gates ?? 0)}</td>
        <td>${hubChip(weather, p8Tone(weather))}<span class="p6-sub">${esc(row.weather_at ? p8When(row.weather_at) : 'no context')}</span></td>
      </tr>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">TARGET RADAR STATIONS / CONUS AIRFIELDS, PORTS, TEST RANGES</span><h2>${esc(rows.length)} NEXRAD stations at 30-minute cadence</h2></div>${hubChip('UNSIGNED S3 · $0', 'acid')}</div>
      <p class="hub-note">Archive bucket <code>unidata-nexrad-level2</code> is polled with unsigned HTTPS S3 REST (the <code>--no-sign-request</code> equivalent). The real-time chunks bucket is the documented slot. The deprecated <code>noaa-nexrad-level2</code> bucket is not used. NEXRAD covers CONUS only; there is no NEXRAD coverage in the Strait of Hormuz.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Station</th><th>Last scan</th><th>CC</th><th>Reflectivity</th><th>Flagged gates</th><th>NWS weather gate</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No target stations configured.</div>'}
    </article>`;
  }

  function part8ModulesHtml(p) {
    const modules = p.modules || [];
    const cards = modules.map((m) => `<article class="p6-guard p7-module">
      <div class="p4-item-head"><div><span class="hub-domain">MODULE ${pad2(m.number || 0)}</span><h3>${esc(m.name)}</h3><span class="p7-module-short">${esc(m.short || '')}</span></div>${hubChip((m.domains || []).join(' · '), 'idle')}</div>
      <p>${esc(m.question || '')}</p>
      <p>${esc(m.rule || '')}</p>
      <div class="p7-module-foot"><span>${esc(m.output || '')}</span><div class="p5-keyrow">${(m.sources || []).map((s) => `<span class="p5-key">${esc(s)}</span>`).join('')}</div></div>
    </article>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE RADAR PROXY / DUAL-POL FILTER + FUSION LANE</span><h2>Weather gate, then cross-domain fusion</h2></div>${hubChip('$0 PUBLIC RADAR', 'acid')}</div>
      <p class="hub-note">Every live poll uses the Part 6 <code>fetch_with_guard()</code> at 1,800 seconds with TTL + ETag cache. Only the first 8 bzip2 blocks and up to 360 radials are parsed per scan to keep Oracle Cloud Always Free CPU and storage small.</p>
      <div class="p7-modules p8-modules">${cards}</div>
    </article>`;
  }

  function part8ThresholdsHtml(p) {
    const t = p.thresholds || {};
    const fields = p.alert_output_fields || [];
    const schema = p.schema || {};
    const rows = [
      ['CC threshold', `< ${esc(t.cc_threshold ?? 0.8)}`],
      ['Minimum reflectivity', `≥ ${esc(t.min_reflectivity_dbz ?? 20)} dBZ`],
      ['NWS context age', `≤ ${esc(t.weather_max_age_minutes ?? 90)} min (fail closed)`],
      ['Radius', `${esc(t.radius_km ?? 50)} km`],
      ['Time window', `${esc(t.window_minutes ?? 60)} min`],
      ['Independent domains', `≥ ${esc(t.min_independent_domains ?? 2)}`],
      ['Corroborating sources', `≥ ${esc(t.min_corroborating_sources ?? 2)}`],
      ['Guard cadence', `${esc(t.poll_interval_seconds ?? 1800)} s`],
    ];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">DUAL-POL LOGIC &amp; OUTPUT TUPLE</span><h2>Filter, weather gate, alignment</h2></div>${hubChip('FAIL CLOSED', 'acid')}</div>
      <div class="p6-kv">${rows.map(([label, value]) => `<div><span>${esc(label)}</span><b>${value}</b></div>`).join('')}</div>
      <div class="p7-fieldrow">${fields.map((f) => `<span class="p5-key">${esc(f)}</span>`).join('')}</div>
      <div class="p6-schema">${Object.entries(schema).map(([table, cols]) => `<div><strong>${esc(table)}</strong><span>${esc((cols || []).join(', '))}</span></div>`).join('')}</div>
    </article>`;
  }

  function part8ObservationsHtml(p) {
    const rows = (p.observations || []).slice(0, 40);
    const body = rows.map((row) => {
      const kind = row.kind || 'radar';
      let signal = '';
      let state = '';
      if (kind === 'radar') {
        signal = `CC ${esc(row.cc_value ?? '—')} · ${esc(row.reflectivity_dbz ?? '—')} dBZ · ${esc(row.flagged_gates ?? 0)} flagged gate(s)`;
        state = hubChip(row.flagged_gates > 0 ? 'LOW CC' : 'NO FLAG', row.flagged_gates > 0 ? 'amber' : 'idle');
      } else if (kind === 'nws_weather') {
        const names = (row.weather_events || []).map((event) => event.event).filter(Boolean);
        signal = names.length ? `Active: ${esc(names.join(', '))}` : 'No precipitation/storm alert';
        state = hubChip(row.weather_status || 'unknown', p8Tone(row.weather_status));
      } else {
        const raw = row.raw || {};
        signal = `${esc(raw.domain || '')} · ${esc(raw.source || '')} · ${esc(raw.value ?? '')}`;
        state = hubChip('SYNTHETIC CONTEXT', 'idle');
      }
      return `<tr>
        <td>${esc(p8When(row.observed_at))}${row.synthetic ? '<span class="p6-sub">synthetic</span>' : ''}</td>
        <td><strong>${esc(kind === 'radar' ? row.station_id : kind === 'nws_weather' ? `NWS ${row.station_id}` : (row.raw?.source || 'context'))}</strong><span class="p6-sub">${esc(row.station_name || '')}</span></td>
        <td>${signal}</td>
        <td>${kind === 'nws_weather' ? esc(row.weather_status || '') : kind === 'radar' ? esc(row.weather_status || 'no rows') : '—'}</td>
        <td>${state}</td>
      </tr>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">RECENT RADAR &amp; WEATHER ROWS / radar_observations</span><h2>Latest ${esc(rows.length)} of ${esc(p.summary?.observations_total ?? 0)}</h2></div>${hubChip(`${esc(p.summary?.flagged_scans ?? 0)} FLAGGED SCANS`, p.summary?.flagged_scans ? 'amber' : 'idle')}</div>
      <p class="hub-note">Radar scans log the low-CC return and peak reflectivity. NWS rows log the weather gate per station. Live mode reads Part 1 FIRMS/GDELT events and never mixes in synthetic rows.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Observed</th><th>Kind / station</th><th>Signal</th><th>Weather gate</th><th>State</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No radar observations yet. Live scans are logged by the guarded connectors on each 30-minute cycle.</div>'}
    </article>`;
  }

  function part8GuardrailsHtml(p) {
    const rows = p.guardrails || [];
    const body = rows.map((row, index) => `<article class="p6-guard"><div class="p4-item-head"><div><span class="hub-domain">RULE ${pad2(index + 1)}</span><h3>${esc(row.title)}</h3></div>${hubChip('ENFORCED', 'acid')}</div><p>${esc(row.rule)}</p></article>`).join('');
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">PART 8 GUARDRAILS / EVERY CANDIDATE</span><h2>${esc(rows.length)} rules before promotion</h2></div>${hubChip('$0 · NO WAVEFORM', 'acid')}</div>
      <div class="p7-guards">${body}</div>
    </article>`;
  }

  function part8SourcesHtml(p) {
    const rows = p.sources || [];
    const body = rows.map((row) => `<tr>
      <td><strong>${esc(row.name)}</strong><span class="p6-sub">${esc(row.id)} · ${esc(row.module)}</span></td>
      <td>${esc(p8DomainLabel(p, row.domain))}</td>
      <td>${hubChip(row.status, p8Tone(row.status))}<span class="p6-sub">$${esc(row.cost_usd ?? 0)} · ${row.waveform_free ? 'no waveform' : 'waveform'}</span></td>
      <td>${esc(row.access)}</td>
      <td>${esc(row.license)}</td>
      <td>${esc(row.note)}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE RADAR SOURCE REGISTER / $0 ONLY</span><h2>${esc(rows.length)} sources, ${esc(p.summary?.wired_sources ?? 0)} wired, ${esc(p.summary?.stub_sources ?? 0)} stub</h2></div>${hubChip('NO PAID / NO RAW WAVEFORM', 'acid')}</div>
      <p class="hub-note">Every live source is free or keyless and polled through the guard. Stubs send no request. Reused sources read existing Part 1 rows.</p>
      <div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Source</th><th>Domain</th><th>Status / cost</th><th>Access</th><th>Licence</th><th>Rule</th></tr></thead><tbody>${body}</tbody></table></div>
    </article>`;
  }

  function renderPart8() {
    const host = $('#part8-inner');
    if (!host) return;
    const p = state.part8 && state.part8.mode === state.mode ? state.part8 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 8 / WEATHER RADAR PARTICULATE &amp; CHAFF PROXY</span><h2>${state.part8Error ? 'Part 8 request failed.' : 'Loading Part 8…'}</h2><p>${esc(state.part8Error || 'Reading NEXRAD scans, NWS weather context, dual-polarization checks and promoted alerts.')}</p>${state.part8Error ? `<button type="button" class="hub-btn" data-part8-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part8HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part8AlertsHtml(p)}
      ${part8SuppressedHtml(p)}
      ${part8StationsHtml(p)}
      ${part8ModulesHtml(p)}
      ${part8ThresholdsHtml(p)}
      ${part8ObservationsHtml(p)}
      ${part8GuardrailsHtml(p)}
      ${part8SourcesHtml(p)}
    </div>`;
  }

  async function loadPart8(force = false) {
    const mode = state.mode;
    if (!force && state.part8 && state.part8Mode === mode) {
      if (state.view === 'part8') renderPart8();
      return;
    }
    state.part8Loading = true;
    state.part8Error = null;
    state.part8Mode = mode;
    if (state.view === 'part8') renderPart8();
    try {
      const doc = await fetchJSON(`/api/part8?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part8 = doc;
      state.part8Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part8Error = error.message || 'Request failed';
      state.part8 = null;
    } finally {
      if (state.mode === mode) {
        state.part8Loading = false;
        if (state.view === 'part8') renderPart8();
      }
    }
  }

  function p9Tone(status) {
    if (['promoted', 'pass', 'ok', 'wired', 'reused', 'clear', 'satellite_overhead', 'overhead'].includes(status)) return 'acid';
    if (['suppressed', 'fail', 'active', 'unknown', 'stub', 'pass_scheduled', 'scheduled_warned'].includes(status)) return 'amber';
    return 'idle';
  }

  function p9DomainLabel(p, id) {
    const meta = (p && p.domains) || {};
    return (meta[id] && meta[id].label) || id;
  }

  function p9When(value) {
    if (!value) return '—';
    return fmtDayTime(value);
  }

  function p9Checks(alert) {
    if (Array.isArray(alert.disconfirmation_check)) return alert.disconfirmation_check;
    return (alert.disconfirmation_check && alert.disconfirmation_check.checks) || [];
  }

  function part9HeroHtml(p) {
    const s = p.summary || {};
    const stats = [
      [s.promoted_alerts ?? 0, 'Promoted alerts'],
      [s.suppressed_alerts ?? 0, 'Suppressed'],
      [s.lightning_suppressed ?? 0, 'Lightning-filtered'],
      [s.flagged_triggers ?? 0, 'Flagged triggers'],
      [s.wired_sources ?? 0, 'Wired sources'],
    ];
    return `<header class="hub-hero">
      <div class="hub-hero-main">
        <span class="eyebrow">PART 9 / DIGITAL HEARTBEATS, LEADING INDICATORS &amp; ENVIRONMENTAL FILTERS / ${p.mode === 'demo' ? 'DEMO VIEW' : 'LIVE LOCAL STATE'}</span>
        <h1>Heartbeats. Notices. <em>Two domains or it stays noise.</em></h1>
        <p>Strictly $0 public feeds at a 30-minute guarded cadence: IODA outage summaries, FAA TFR notices, NGA MSI warnings, Open-Meteo air-quality and lightning-potential proxies, and CelesTrak GP passes with 6-hour caches. Outage and air-quality readings flag at 2.5 sigma below or above a rolling 30-day baseline. Lightning within 50 km / 30 minutes and active notices suppress matching cues. Promotion needs 2 or more independent domains within 50 km / 60 minutes.</p>
      </div>
      <div class="hub-hero-stats">${stats.map(([value, label]) => `<div class="hub-stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('')}</div>
    </header>`;
  }

  function part9AlertCardHtml(p, alert) {
    const checks = p9Checks(alert);
    const contributors = alert.contributors || [];
    const checkRows = checks.map((row) => {
      const tone = row.pass === false ? 'is-fail' : row.pass === true ? 'is-pass' : 'is-na';
      const label = row.pass === false ? 'FAIL' : row.pass === true ? 'PASS' : 'N/A';
      return `<li class="p7-check ${tone}"><b>${label}</b><span><strong>${esc(row.label)}</strong> ${esc(row.detail)}</span></li>`;
    }).join('');
    const contributorRows = contributors.map((c) => {
      const bits = [p9DomainLabel(p, c.domain), c.metric, c.value != null ? `${c.value}${c.unit ? ` ${c.unit}` : ''}` : '', c.distance_km != null ? `${c.distance_km} km` : '', c.time_gap_minutes != null ? `${c.time_gap_minutes} min` : '', c.spatial_alignment === 'aoi_time_only' ? 'AOI time only' : ''].filter(Boolean);
      return `<div><strong>${esc(c.source)}</strong><span>${esc(bits.join(' · '))}${c.synthetic ? ' · synthetic' : ''}</span></div>`;
    }).join('');
    return `<article class="p7-alert">
      <div class="p7-alert-head">
        <div><span class="eyebrow">MOBILE DASHBOARD ALERT / ${esc((alert.domains || []).length)} INDEPENDENT DOMAINS</span><h3>${esc(alert.summary)}</h3></div>
        <div class="p7-score"><strong>${esc(alert.confidence_score)}</strong><span>confidence</span></div>
      </div>
      <div class="p7-tuple p8-tuple">
        <div><span>timestamp</span><b>${esc(p9When(alert.timestamp))}</b></div>
        <div><span>lat / lon</span><b>${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))}</b></div>
        <div><span>trigger_sources</span><b>${esc((alert.trigger_sources || []).join(', '))}</b></div>
        <div><span>suppressed_by</span><b>${esc((alert.suppressed_by || []).join(', ') || 'none')}</b></div>
        <div><span>coverage_status</span><b>${esc(alert.coverage_status)}</b></div>
        <div><span>confidence_score</span><b>${esc(alert.confidence_score)}</b></div>
      </div>
      <div class="p7-sources"><span class="p7-label">notice_status</span>${hubChip(alert.notice_status || 'unannounced', p9Tone(alert.notice_status) === 'idle' ? 'idle' : p9Tone(alert.notice_status))}<span class="p5-key">${esc(alert.trigger_metric)} ${esc(alert.trigger_value)} ${esc(alert.trigger_unit || '')}</span><span class="p5-key">${esc(alert.baseline_mode || 'static')} baseline · z ${esc(alert.z_score ?? 'n/a')}</span></div>
      <div class="p7-domainrow">${(alert.domains || []).map((domain) => hubChip(p9DomainLabel(p, domain), 'idle')).join('')}</div>
      <p class="hub-note">${esc(alert.coverage_detail || '')}</p>
      <div class="p7-contributors">${contributorRows}</div>
      <details class="hub-details"><summary>Disconfirmation check (${checks.length})</summary><ul class="p7-checks">${checkRows}</ul></details>
    </article>`;
  }

  function part9AlertsHtml(p) {
    const alerts = p.alerts || [];
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">MOBILE DASHBOARD ALERTS / PROMOTED ≥ 2 DOMAINS</span><h2>${esc(alerts.length)} promoted cue(s)</h2></div>${hubChip(`${esc(p.summary?.promoted_alerts ?? 0)} PROMOTED`, alerts.length ? 'acid' : 'idle')}</div>
      <p class="hub-note">Output tuple: <code>(timestamp, lat/lon, trigger_sources, suppressed_by, coverage_status, confidence_score)</code>. A baseline deviation is a lead, not confirmation of an outage, release, or attack.</p>
      ${alerts.length ? `<div class="p7-alert-list">${alerts.map((alert) => part9AlertCardHtml(p, alert)).join('')}</div>` : '<div class="hub-empty-inline">No promoted alert meets the 2-domain rule yet. Single-domain, lightning-suppressed, and active-notice candidates stay below.</div>'}
    </article>`;
  }

  function part9SuppressedHtml(p) {
    const rows = p.suppressed || [];
    const body = rows.map((alert) => `<div class="p7-suppressed-item">
      <div><strong>${esc(alert.location_name || alert.location_id)} · ${esc(alert.trigger_metric)} ${esc(alert.trigger_value)} ${esc(alert.trigger_unit || '')}</strong><span>${esc(p9When(alert.timestamp))} · ${esc(Number(alert.lat).toFixed(3))}, ${esc(Number(alert.lon).toFixed(3))} · score ${esc(alert.confidence_score)} · coverage ${esc(alert.coverage_status)}</span></div>
      ${hubChip('SUPPRESSED', 'amber')}
      <p>suppressed_by: ${esc((alert.suppressed_by || []).join(', '))} · notice_status: ${esc(alert.notice_status || 'unannounced')} · ${esc(alert.summary || '')}</p>
    </div>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">SUPPRESSED CANDIDATES / NOT ON MOBILE DASHBOARD</span><h2>${esc(rows.length)} held candidate(s)</h2></div>${hubChip(`${esc(rows.length)} SUPPRESSED`, rows.length ? 'amber' : 'idle')}</div>
      <p class="hub-note">A candidate is held when lightning proxy activity is within 50 km / 30 minutes, an active TFR/MSI notice covers it within 50 km / 60 minutes, or fewer than 2 independent domains and 2 sources align.</p>
      ${rows.length ? `<div class="p7-suppressed">${body}</div>` : '<div class="hub-empty-inline">No suppressed candidates in the lookback window.</div>'}
    </article>`;
  }

  function part9LocationsHtml(p) {
    const rows = p.locations || [];
    const body = rows.map((row) => {
      const air = row.air_quality || {};
      const airText = [
        air.pm2_5 != null ? `PM2.5 ${air.pm2_5}` : '',
        air.nitrogen_dioxide != null ? `NO2 ${air.nitrogen_dioxide}` : '',
        air.sulphur_dioxide != null ? `SO2 ${air.sulphur_dioxide}` : '',
      ].filter(Boolean).join(' · ') || '—';
      return `<tr>
        <td><strong>${esc(row.id)}</strong><span class="p6-sub">${esc(row.name)} · ${esc(row.kind || '')}</span></td>
        <td>${esc(airText)}<span class="p6-sub">µg/m³ proxy</span></td>
        <td>${row.lightning_active ? hubChip('ACTIVE', 'amber') : hubChip('clear', 'idle')}<span class="p6-sub">${esc(row.lightning_value ?? 0)} J/kg</span></td>
        <td>${hubChip(row.coverage_status || 'unknown', p9Tone(row.coverage_status))}</td>
        <td>${esc(row.active_notices ?? 0)}</td>
        <td>${hubChip(row.latest_alert_status || 'clear', p9Tone(row.latest_alert_status))}${row.synthetic ? '<span class="p6-sub">synthetic</span>' : ''}</td>
      </tr>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">MONITORED LOCATIONS / PORTS, REFINERIES, RANGES, RADAR STATIONS</span><h2>${esc(rows.length)} points at 30-minute cadence</h2></div>${hubChip('50 KM / 30 MIN LIGHTNING FILTER', 'acid')}</div>
      <p class="hub-note">Three PIR port/refinery points, the Strait of Hormuz center, and four CONUS range/port/airfield stations. A positive lightning-potential value or an active geolocated notice suppresses matching candidates. Satellite coverage separates “no satellite overhead” from “no thermal event detected”.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Location</th><th>Air quality proxy</th><th>Lightning proxy</th><th>Coverage status</th><th>Notices</th><th>Latest alert</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No monitored locations configured.</div>'}
    </article>`;
  }

  function part9ModulesHtml(p) {
    const modules = p.modules || [];
    const cards = modules.map((m) => `<article class="p6-guard p7-module">
      <div class="p4-item-head"><div><span class="hub-domain">MODULE ${pad2(m.number || 0)}</span><h3>${esc(m.name)}</h3><span class="p7-module-short">${esc(m.short || '')}</span></div>${hubChip((m.domains || []).join(' · '), 'idle')}</div>
      <p>${esc(m.question || '')}</p>
      <p>${esc(m.rule || '')}</p>
      <div class="p7-module-foot"><span>${esc(m.output || '')}</span><div class="p5-keyrow">${(m.sources || []).map((s) => `<span class="p5-key">${esc(s)}</span>`).join('')}</div></div>
    </article>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE CONTEXT MODULES / HEARTBEATS + NOTICES + FILTERS</span><h2>Five proxies, then cross-domain fusion</h2></div>${hubChip('$0 PUBLIC FEEDS', 'acid')}</div>
      <p class="hub-note">Every live poll uses the Part 6 <code>fetch_with_guard()</code> at 1,800 seconds with TTL + ETag cache. Orbital elements and FAA/NGA notices use a 6-hour client TTL cache; the NWS marine alert proxy uses 1,800 s.</p>
      <div class="p7-modules p8-modules">${cards}</div>
    </article>`;
  }

  function part9ThresholdsHtml(p) {
    const t = p.thresholds || {};
    const fields = p.alert_output_fields || [];
    const schema = p.schema || {};
    const rows = [
      ['Sigma threshold', `> ${esc(t.sigma_threshold ?? 2.5)}σ from rolling baseline`],
      ['Rolling baseline', `${esc(t.rolling_baseline_days ?? 30)} days; ${esc(t.min_baseline_days ?? 14)} distinct days before rolling`],
      ['Lightning filter', `${esc(t.lightning_radius_km ?? 50)} km / ${esc(t.lightning_window_minutes ?? 30)} min`],
      ['Alignment radius', `${esc(t.alignment_radius_km ?? 50)} km`],
      ['Alignment window', `${esc(t.alignment_window_minutes ?? 60)} min`],
      ['Independent domains', `≥ ${esc(t.min_independent_domains ?? 2)}`],
      ['Corroborating sources', `≥ ${esc(t.min_corroborating_sources ?? 2)}`],
      ['Guard cadence', `${esc(t.poll_interval_seconds ?? 1800)} s · TLE/notice cache ${esc(t.orbit_cache_seconds ?? 21600)} s`],
    ];
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">THRESHOLDS &amp; OUTPUT TUPLE</span><h2>2.5 sigma. 50 km. 60 minutes.</h2></div>${hubChip('FILTERS FIRST', 'acid')}</div>
      <div class="p6-kv">${rows.map(([label, value]) => `<div><span>${esc(label)}</span><b>${value}</b></div>`).join('')}</div>
      <div class="p7-fieldrow">${fields.map((f) => `<span class="p5-key">${esc(f)}</span>`).join('')}</div>
      <div class="p6-schema">${Object.entries(schema).map(([table, cols]) => `<div><strong>${esc(table)}</strong><span>${esc((cols || []).join(', '))}</span></div>`).join('')}</div>
    </article>`;
  }

  function part9BaselinesHtml(p) {
    const rows = p.baselines || [];
    const body = rows.map((row) => `<tr>
      <td><strong>${esc(row.location_id)}</strong><span class="p6-sub">${esc(row.location_name || '')}</span></td>
      <td>${esc(row.metric)}<span class="p6-sub">${esc(row.unit || '')}</span></td>
      <td>${esc(row.value)}</td>
      <td>${row.baseline_mean != null ? esc(row.baseline_mean) : '—'}${row.baseline_std != null ? `<span class="p6-sub">σ ${esc(row.baseline_std)}</span>` : ''}</td>
      <td>${esc(row.baseline_days ?? 0)} days<span class="p6-sub">${esc(row.baseline_samples ?? 0)} samples</span></td>
      <td>${esc(row.z_score != null ? `${row.z_score}σ` : 'static')}</td>
      <td>${hubChip(row.flagged ? 'FLAGGED' : 'IN RANGE', row.flagged ? 'amber' : 'idle')}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">ROLLING BASELINE CHECK / context_observations</span><h2>${esc(rows.length)} trigger metric(s) evaluated</h2></div>${hubChip(`${esc(p.summary?.rolling_baselines_ready ?? 0)} ROLLING · ${esc(p.summary?.static_baselines ?? 0)} STATIC`, 'idle')}</div>
      <p class="hub-note">A trigger flags only when it deviates by more than 2.5 sigma from its rolling 30-day baseline. Until 14 distinct days accrue, the documented static thresholds apply and the row says “static”. Baseline rows older than 24 hours are used, so the current anomaly does not dilute its own baseline.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Location</th><th>Metric</th><th>Value</th><th>Baseline</th><th>History</th><th>Z</th><th>State</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No trigger readings yet. Live context rows are logged on each guarded cycle.</div>'}
    </article>`;
  }

  function part9ObservationsHtml(p) {
    const rows = (p.observations || []).slice(0, 60);
    const body = rows.map((row) => {
      const value = row.value != null ? `${row.value}${row.unit ? ` ${row.unit}` : ''}` : '—';
      return `<tr>
        <td>${esc(p9When(row.observed_at))}${row.synthetic ? '<span class="p6-sub">synthetic</span>' : ''}</td>
        <td><strong>${esc(row.source || row.domain || 'context')}</strong><span class="p6-sub">${esc(row.domain || '')} · ${esc(row.kind || '')}</span></td>
        <td>${esc(row.location_name || row.location_id || '—')}</td>
        <td>${esc(row.metric || '—')}<span class="p6-sub">${esc(value)}</span></td>
        <td><span class="p7-obs-title">${esc(row.title || row.summary || '')}</span></td>
        <td>${hubChip(row.domain || 'context', 'idle')}</td>
      </tr>`;
    }).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">RECENT CONTEXT ROWS / context_observations</span><h2>Latest ${esc(rows.length)} of ${esc(p.summary?.observations_total ?? 0)}</h2></div>${hubChip(`${esc(p.summary?.flagged_triggers ?? 0)} FLAGGED TRIGGERS`, p.summary?.flagged_triggers ? 'amber' : 'idle')}</div>
      <p class="hub-note">Outage, air-quality, lightning, notice, and satellite-pass readings are logged with source, domain, metric, value, location, observed time, and raw JSON. Live mode reads live connectors only.</p>
      ${rows.length ? `<div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Observed</th><th>Source / kind</th><th>Location</th><th>Metric / value</th><th>Title</th><th>Domain</th></tr></thead><tbody>${body}</tbody></table></div>` : '<div class="hub-empty-inline">No context observations yet. Use “Collect live” to poll the free feeds.</div>'}
    </article>`;
  }

  function part9GuardrailsHtml(p) {
    const rows = p.guardrails || [];
    const body = rows.map((row, index) => `<article class="p6-guard"><div class="p4-item-head"><div><span class="hub-domain">RULE ${pad2(index + 1)}</span><h3>${esc(row.title)}</h3></div>${hubChip('ENFORCED', 'acid')}</div><p>${esc(row.rule)}</p></article>`).join('');
    return `<article class="hub-card hub-span-6">
      <div class="hub-card-head"><div><span class="eyebrow">PART 9 GUARDRAILS / EVERY CANDIDATE</span><h2>${esc(rows.length)} rules before promotion</h2></div>${hubChip('$0 · NO WAVEFORM', 'acid')}</div>
      <div class="p7-guards">${body}</div>
    </article>`;
  }

  function part9SourcesHtml(p) {
    const rows = p.sources || [];
    const body = rows.map((row) => `<tr>
      <td><strong>${esc(row.name)}</strong><span class="p6-sub">${esc(row.id)} · ${esc(row.module)}</span></td>
      <td>${esc(p9DomainLabel(p, row.domain))}</td>
      <td>${hubChip(row.status, p9Tone(row.status))}<span class="p6-sub">$${esc(row.cost_usd ?? 0)} · ${row.waveform_free ? 'no waveform' : 'waveform'}</span></td>
      <td>${esc(row.access)}</td>
      <td>${esc(row.license)}</td>
      <td>${esc(row.note)}</td>
    </tr>`).join('');
    return `<article class="hub-card hub-span-12">
      <div class="hub-card-head"><div><span class="eyebrow">FREE CONTEXT SOURCE REGISTER / $0 ONLY</span><h2>${esc(rows.length)} sources, ${esc(p.summary?.wired_sources ?? 0)} wired, ${esc(p.summary?.stub_sources ?? 0)} stub</h2></div>${hubChip('NO PAID KEY / NO WAVEFORM', 'acid')}</div>
      <p class="hub-note">Every live source is free or keyless and polled through the guard. Stubs send no request. Keyed slots (Cloudflare Radar, OpenAQ, Sentinel-5P TROPOMI) stay stubs until a free key is supplied. EPA AirNow uses keyless public hourly files. US NWS marine alerts cover US coastal waters only as a proxy for part of the NGA MSI gap.</p>
      <div class="hub-scroll"><table class="hub-table p7-table"><thead><tr><th>Source</th><th>Domain</th><th>Status / cost</th><th>Access</th><th>Licence</th><th>Rule</th></tr></thead><tbody>${body}</tbody></table></div>
    </article>`;
  }

  function renderPart9() {
    const host = $('#part9-inner');
    if (!host) return;
    const p = state.part9 && state.part9.mode === state.mode ? state.part9 : null;
    if (!p) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 9 / DIGITAL HEARTBEATS, LEADING INDICATORS &amp; ENVIRONMENTAL FILTERS</span><h2>${state.part9Error ? 'Part 9 request failed.' : 'Loading Part 9…'}</h2><p>${esc(state.part9Error || 'Reading outage summaries, notices, lightning proxies, satellite passes, air-quality baselines and fused alerts.')}</p>${state.part9Error ? `<button type="button" class="hub-btn" data-part9-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${part9HeroHtml(p)}${hubGapsHtml(p)}<div class="hub-grid">
      ${part9AlertsHtml(p)}
      ${part9SuppressedHtml(p)}
      ${part9LocationsHtml(p)}
      ${part9ModulesHtml(p)}
      ${part9BaselinesHtml(p)}
      ${part9ThresholdsHtml(p)}
      ${part9ObservationsHtml(p)}
      ${part9GuardrailsHtml(p)}
      ${part9SourcesHtml(p)}
    </div>`;
  }

  async function loadPart9(force = false) {
    const mode = state.mode;
    if (!force && state.part9 && state.part9Mode === mode) {
      if (state.view === 'part9') renderPart9();
      return;
    }
    state.part9Loading = true;
    state.part9Error = null;
    state.part9Mode = mode;
    if (state.view === 'part9') renderPart9();
    try {
      const doc = await fetchJSON(`/api/part9?mode=${mode}`);
      if (state.mode !== mode) return;
      state.part9 = doc;
      state.part9Mode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.part9Error = error.message || 'Request failed';
      state.part9 = null;
    } finally {
      if (state.mode === mode) {
        state.part9Loading = false;
        if (state.view === 'part9') renderPart9();
      }
    }
  }

  function renderHub() {
    const host = $('#hub-inner');
    if (!host) return;
    const hub = state.hub && state.hub.mode === state.mode ? state.hub : null;
    if (!hub) {
      host.innerHTML = `<article class="hub-card hub-empty"><span class="eyebrow">PART 3 HUB</span><h2>${state.hubError ? 'Hub request failed.' : 'Loading Part 3 hub…'}</h2><p>${esc(state.hubError || 'Reading verticals, ER clusters, AIS gate, triggers, analyst queue, and ops state.')}</p>${state.hubError ? `<button type="button" class="hub-btn" data-hub-retry>Retry</button>` : ''}</article>`;
      return;
    }
    host.innerHTML = `${hubHeroHtml(hub)}${hubGapsHtml(hub)}<div class="hub-grid">
      ${hubTriggersHtml(hub)}
      ${hubProvenanceHtml(hub)}
      ${hubErHtml(hub)}
      ${hubAisHtml(hub)}
      ${hubQueueHtml(hub)}
      ${hubVerticalHtml(hub)}
      ${hubHardGapsHtml(hub)}
      ${hubStubsHtml(hub)}
      ${hubOpsHtml(hub)}
      ${hubTimelineHtml(hub)}
      ${hubRegisterHtml(hub)}
    </div>`;
  }

  async function loadHub(force = false) {
    const mode = state.mode;
    if (!force && state.hub && state.hubMode === mode) {
      if (state.view === 'hub') renderHub();
      return;
    }
    state.hubLoading = true;
    state.hubError = null;
    state.hubMode = mode;
    if (state.view === 'hub') renderHub();
    try {
      const doc = await fetchJSON(`/api/hub?mode=${mode}`);
      if (state.mode !== mode) return;
      state.hub = doc;
      state.hubMode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.hubError = error.message || 'Request failed';
      state.hub = null;
    } finally {
      if (state.mode === mode) {
        state.hubLoading = false;
        if (state.view === 'hub') renderHub();
      }
    }
  }

  async function sendHubFeedback(itemId, feedback) {
    if (state.hubBusy) return;
    const noteEl = document.getElementById(`hub-note-${itemId}`);
    const note = noteEl ? noteEl.value.trim() : '';
    state.hubBusy = true;
    renderHub();
    try {
      await fetchJSON(`/api/analyst/queue/${encodeURIComponent(itemId)}/feedback?mode=${state.mode}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ feedback, note }),
      });
      showToast(`Analyst feedback saved: ${feedback.replace(/_/g, ' ')}.`, 'success', 4500);
      await loadHub(true);
    } catch (error) {
      showToast(`Feedback failed: ${error.message}`, 'error', 6500);
    } finally {
      state.hubBusy = false;
      if (state.view === 'hub') renderHub();
    }
  }

  async function runHubEr() {
    if (state.hubBusy) return;
    state.hubBusy = true;
    renderHub();
    try {
      const result = await fetchJSON(`/api/entity-resolution/run?mode=${state.mode}`, { method: 'POST' });
      showToast(`Entity resolution: ${result.cluster_count ?? 0} cluster(s), ${result.profiles ?? 0} profile(s) · ${result.engine || 'unknown'} · ${result.model_version || ''}`, 'success', 6500);
      await loadHub(true);
    } catch (error) {
      showToast(`Entity resolution failed: ${error.message}`, 'error', 6500);
    } finally {
      state.hubBusy = false;
      if (state.view === 'hub') renderHub();
    }
  }

  // ---------- method & sources ----------
  function sourceStatus(source) {
    if (source.status === 'reference') return { text: 'Reference', cls: 'reference' };
    const run = source.latest_run;
    if (!run) return { text: 'Wired · not run', cls: 'empty' };
    return { text: run.status, cls: run.status };
  }

  function renderMethod() {
    const host = $('#method-inner');
    const data = state.data;
    if (!host || !data) return;
    const pir = data.pir;
    const sourceRows = data.sources.map((source) => {
      const status = sourceStatus(source);
      const runNoteText = sourceRunMessage(source);
      const runNote = runNoteText
        ? `<br><span style="font-family:var(--mono);font-size:7.5px;color:var(--faint);line-height:1.45;display:block;margin-top:4px">${esc(runNoteText.slice(0, 130))}</span>`
        : '';
      return `<tr>
        <td><strong>${esc(source.name)}</strong><span><a href="${safeUrl(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.feed)}</a></span></td>
        <td>${esc(source.auth)}<br><span style="font-family:var(--mono);font-size:8px;color:var(--faint)">${esc(source.cadence)}</span></td>
        <td><span class="status-pill ${status.cls}">${esc(status.text)}</span>${runNote}</td>
        <td class="note-cell">${esc(source.note)}</td>
      </tr>`;
    }).join('');

    host.innerHTML = `
      <header class="method-hero">
        <span class="eyebrow">METHOD &amp; SOURCES / V0.8</span>
        <h1>One PIR. One schema. <em>Two tiers.</em></h1>
        <p>LATTICE turns public proxy feeds into one reviewed cue: ${esc(pir.id)} asks whether a disruptive maritime security event is developing in the ${esc(pir.aoi_name)}. Ingestion runs as a separate job; the console only reads stored events, alerts, and data gaps. A Part 2 tradecraft layer adds entity/link/claim records, snapshots, an independence gate, ACH, and an SWPC Kp filter. The Part 3 Hub adds vertical source stubs, legal proxies for hard gaps, Splink entity resolution, an AIS anti-spoofing gate, ICS 206-01 claim provenance, and ops plumbing. Part 4 adds free-source and OSS platform slots (MISP, OpenCTI, OpenAleph, GEM, Climate TRACE) plus the 2026 ADS-B and patent overrides on the same spine; every Part 4 external slot is a stub. Part 5 adds a free mosaic triangulation layer with 23 source slots, 5 cross-plane join patterns, orthogonal/mundane/entity-scope guardrails, and 3 paid or manual-only sources excluded from automated polling; no Part 5 source is polled. Part 6 wraps every outbound request in one guarded HTTP client: a 30-minute REST cadence, tuple-keyed TTL + ETag cache, persistent token bucket, Retry-After and exponential backoff, a 30-minute circuit breaker, a daily bulk/delta lane, and fail-closed rate-limit config. Part 7 adds cross-domain physical proxy fusion on $0 public feeds: SWPC Kp/Dst, USGS/EMSC seismic summaries, and Open-Meteo surface pressure are logged to proxy_observations for a rolling 30-day baseline. Anomalies above 2.5 sigma (static thresholds before 14 days) are suppressed unless 2 or more independent domains align within 50 km and 60 minutes, with a disconfirmation check. Part 8 adds a $0 weather radar particulate and chaff proxy: NEXRAD Level II is read from the AWS Open Data archive bucket with unsigned S3 requests, and api.weather.gov supplies active precipitation and storm alerts. High reflectivity (>= 20 dBZ) with low correlation coefficient (CC < 0.80) and no active weather alert becomes a radar candidate. A candidate is promoted only when 2 or more independent domains (radar, air, thermal, news) and 2 or more sources align within 50 km and 60 minutes; missing or stale NWS context fails closed.</p>
      </header>
      <div class="method-grid">
        <article class="method-card full">
          <span class="eyebrow">Pipeline</span>
          <h2>How a raw feed becomes a cue</h2>
          <p>Every connector returns the same event schema. Nothing reaches the map until it has a source, observed time, freshness, confidence tier, and URL. Static reference geometry is drawn separately from telemetry.</p>
          <div class="flow-steps">
            <div class="flow-step"><b>01 / INGEST</b><strong>Poll on a 30-minute schedule</strong><span>FIRMS, USGS, EMSC, GDELT, IODA, NOAA SWPC Kp/Dst, Open-Meteo pressure, NEXRAD Level II, and NWS alerts are polled by a backend job through the Part 6 guard, never by the browser. Part 7 logs physical proxy readings for baseline fusion; Part 8 logs radar and weather rows for the dual-polarization filter.</span></div>
            <div class="flow-step"><b>02 / NORMALIZE</b><strong>One event schema</strong><span>Each item carries source, observed_at, freshness_seconds, confidence_tier, url, and optional point geometry.</span></div>
            <div class="flow-step"><b>03 / SCORE</b><strong>Cluster and corroborate</strong><span>Point signals cluster inside ${esc(pir.radius_km)} km / ${esc(pir.window_hours)} h. AOI-scoped feeds attach by time only.</span></div>
            <div class="flow-step"><b>04 / BRIEF</b><strong>Render, do not decide</strong><span>Multi-source alerts render by default; raw layers and the daily Markdown/HTML brief are generated from storage.</span></div>
          </div>
        </article>

        <article class="method-card">
          <span class="eyebrow">Confidence tiers</span>
          <h2>What the two tiers mean</h2>
          <div class="tier-compare">
            <div class="tier-def"><span class="tier-chip unconfirmed">Unconfirmed</span><p>One raw feed spike, or only one corroborating source type. Useful for collection, not for a finding.</p></div>
            <div class="tier-def multi"><span class="tier-chip multi-source"><i></i>Multi-source</span><p>Two or more independent source types inside the ${esc(pir.radius_km)} km / ${esc(pir.window_hours)} h rule. Still a cue, never an attribution.</p></div>
          </div>
        </article>

        <article class="method-card">
          <span class="eyebrow">Scoring</span>
          <h2>Transparent by design</h2>
          <table class="formula-table">
            <tr><td>Thermal anomaly (FIRMS)</td><td>+${esc(data.scoring.category_weights.thermal)}</td></tr>
            <tr><td>Seismic event (USGS)</td><td>+${esc(data.scoring.category_weights.seismic)} · +${esc(data.scoring.tectonic_seismic_weight)} in tectonic AOI</td></tr>
            <tr><td>Outage signal (IODA)</td><td>+${esc(data.scoring.category_weights.outage)}</td></tr>
            <tr><td>Wire / news (GDELT)</td><td>+${esc(data.scoring.category_weights.news)}</td></tr>
            <tr><td>Convergence, 2+ source types</td><td>+${esc(data.scoring.convergence_bonus)}</td></tr>
            <tr><td>Proximity, ≤25 km / ≤50 km</td><td>+${esc(data.scoring.tight_25km_bonus)} / +${esc(data.scoring.tight_50km_bonus)}</td></tr>
            <tr><td>Recency, ≤1 h / ≤3 h / ≤6 h</td><td>+${esc(data.scoring.recency_bonuses['1h'])} / +${esc(data.scoring.recency_bonuses['3h'])} / +${esc(data.scoring.recency_bonuses['6h'])}</td></tr>
            <tr><td>Maximum</td><td>100</td></tr>
          </table>
        </article>

        <article class="method-card">
          <span class="eyebrow">Event schema</span>
          <h2>One record shape</h2>
          <p>Required fields never move. Geometry is optional, so a country-level outage is stored honestly as AOI-scoped instead of being forced onto a point.</p>
          <pre class="code-block">{
  <span class="k">"source"</span>: <span class="s">"firms_viirs"</span>,
  <span class="k">"observed_at"</span>: <span class="s">"2026-12-29T17:09:00Z"</span>,
  <span class="k">"freshness_seconds"</span>: <span class="m">9600</span>,
  <span class="k">"confidence_tier"</span>: <span class="s">"unconfirmed"</span>,
  <span class="k">"url"</span>: <span class="s">"https://firms.modaps.eosdis.nasa.gov/map/"</span>,
  <span class="k">"location_precision"</span>: <span class="s">"point"</span>
}</pre>
        </article>

        <article class="method-card full">
          <span class="eyebrow">Source register</span>
          <h2>Wired now, and mapped for later</h2>
          <p>Core live feeds drive ${esc(pir.id)}: FIRMS, USGS, GDELT, and IODA. Part 7 adds EMSC as a second seismic summary feed and logs SWPC Kp/Dst plus Open-Meteo surface pressure to proxy_observations. Part 8 adds NEXRAD Level II from the AWS Open Data archive bucket and NWS Context API alerts by point. The live context layer adds GDACS, NASA EONET, IMF PortWatch, ReliefWeb (approved appname required), NOAA NDBC/CO-OPS, FAA NAS, and the OFAC SDN watchlist. Automatic regions also show a static 50 km area exposure card using Natural Earth ports and airports, WRI power plants, Wikidata hospitals, and Natural Earth populated places. These context feeds and static reference layers label the map, automatic regions, and brief; they do not add to alert scores. Every feed runs at the 30-minute guarded cadence unless a bulk policy applies. NEXRAD covers CONUS stations only; the Strait of Hormuz has no NEXRAD coverage. The other rows are integration targets from the build spec; they are shown so missing coverage is explicit, not hidden.</p>
          <div class="source-table-wrap">
            <table class="source-table">
              <thead><tr><th>Source</th><th>Access &amp; cadence</th><th>Status</th><th>Role &amp; handling rule</th></tr></thead>
              <tbody>${sourceRows}</tbody>
            </table>
          </div>
        </article>

        <article class="method-card half">
          <span class="eyebrow">Data handling</span>
          <h2>Rules that stay fixed</h2>
          <ul class="rule-list">
            <li><strong>A thermal hit is never a strike.</strong> FIRMS hotspots are clustered, labelled with FRP, and described as possible fire, flare, or industrial heat.</li>
            <li><strong>Tectonic seismicity is weak corroboration.</strong> ${esc(pir.seismic_caveat)}</li>
            <li><strong>No interpolation of missing coverage.</strong> Skipped or failed feeds become visible data gaps. Empty feeds are unknowns, not negative findings.</li>
            <li><strong>Static reference is not telemetry.</strong> The AOI and gazetteer are dashed, muted, and never update with events.</li>
            <li><strong>Live feeds only.</strong> The console shows stored results from the connected public feeds. Synthetic demo rows are not shown in the UI.</li>
            <li><strong>Licences follow the source.</strong> GDELT is open with attribution. ACLED's free tier is non-commercial research only. adsb.lol archives are ODbL 1.0.</li>
            <li><strong>Public proxies only.</strong> No classified sensors, raw intercepts, or classified weapons tables are used.</li>
          </ul>
        </article>

        <article class="method-card half">
          <span class="eyebrow">Open-source layer map</span>
          <h2>From classified stack to free tools</h2>
          <p>This repository is the fusion and briefing core. It maps to, but does not bundle, the wider open-source stack below. Integration notes are in <span class="mono" style="font-size:10px;color:var(--acid)">docs/</span>.</p>
          <div class="mapping-list">
            <div class="mapping-row"><span>Tactical chat</span><span>Self-hosted Mattermost or Matrix (Olm / Megolm E2EE)</span></div>
            <div class="mapping-row"><span>Fusion / graph / DCGS</span><span>LATTICE web console + SQLite; optional Neo4j Community for graph queries</span></div>
            <div class="mapping-row"><span>Link analysis</span><span>Evidence chain + link graph here; SIERRA or Maltego Casefile for deeper work</span></div>
            <div class="mapping-row"><span>GEOINT / planning</span><span>QGIS + DEM viewshed tooling + milsymbol.js (MIL-STD-2525D / APP-6)</span></div>
            <div class="mapping-row"><span>C2 / COP</span><span>ODIN (AGPL-3.0) or ATAK / CivTAK + TAK Server (Distribution A)</span></div>
            <div class="mapping-row"><span>Order of battle / events</span><span>GDELT wired; ACLED / UCDP for baseline; adsb.lol and CelesTrak as reference</span></div>
            <div class="mapping-row"><span>Overhead imagery</span><span>Copernicus Data Space, ASF Vertex, Off-Nadir Delta (Sentinel-1 SAR, Sentinel-2)</span></div>
            <div class="mapping-row"><span>Briefing</span><span>Automated HTML + Markdown brief; LibreOffice or print-to-PDF</span></div>
            <div class="mapping-row"><span>Part 2 tradecraft</span><span>Entity / link / claim graph, Admiralty 6×6, ACH matrix, independence gate, snapshots, SWPC Kp filter</span></div>
          </div>
        </article>
      </div>`;
  }

  // ---------- daily brief ----------
  function briefAlertHtml(alert) {
    const isMulti = alert.tier === 'multi-source';
    const events = alert.events || [];
    const evidenceRows = events.map((event) => `
      <tr>
        <td>${esc(shortSourceName(event.source_name))}<small>${esc(humanizeAge(event.freshness_seconds))}</small></td>
        <td>${esc(event.title)}</td>
        <td>${esc(fmtClock(event.observed_at))}</td>
        <td>${event.url ? `<a href="${safeUrl(event.url)}" target="_blank" rel="noopener noreferrer">Open</a>` : '—'}</td>
      </tr>`).join('');
    return `
      <div class="brief-alert">
        <div class="brief-alert-top"><span class="tier-chip ${isMulti ? 'multi-source' : 'unconfirmed'}">${isMulti ? '<i></i>Multi-source' : 'Unconfirmed'}</span><span class="brief-score">${esc(alert.score)}<small>/100</small></span></div>
        <h3>${esc(alert.title)}</h3>
        <div class="brief-alert-loc">${esc(alert.location_name)} · ${esc(fmtCoord(alert.lat, alert.lon))} · ${esc(fmtWindow(alert.window_start, alert.window_end))}</div>
        <p>${esc(alert.summary)}</p>
        <h4>Why it scored</h4>
        <ul class="brief-rationale">${(alert.rationale || []).slice(0, 3).map((item) => `<li>${esc(item)}</li>`).join('')}</ul>
        <h4>Evidence chain</h4>
        <div class="brief-table-wrap">
          <table class="brief-evidence">
            <thead><tr><th>Source</th><th>Signal</th><th>Observed (UTC)</th><th>Link</th></tr></thead>
            <tbody>${evidenceRows}</tbody>
          </table>
        </div>
        <div class="brief-alert-actions"><button class="brief-map-btn" type="button" data-brief-alert-id="${esc(alert.id)}">View on map</button></div>
      </div>`;
  }

  function briefSectionHtml(section, data) {
    const paragraphs = (section.paragraphs || []).map((text) => `<p>${esc(text)}</p>`).join('');
    const facts = section.facts && section.facts.length
      ? `<div class="brief-facts">${section.facts.map((fact) => `<div class="brief-fact"><span>${esc(fact.label)}</span><strong>${esc(fact.value)}</strong></div>`).join('')}</div>`
      : '';
    const bullets = section.bullets && section.bullets.length
      ? `<ul class="brief-bullets">${section.bullets.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`
      : '';
    let extra = '';
    if (section.id === 'alerts' && section.alerts && section.alerts.length) {
      extra = section.alerts.map((alert) => briefAlertHtml(alert)).join('');
    } else if (section.id === 'signals' && section.signals && section.signals.length) {
      extra = `<ul class="brief-signal-list">${section.signals.map((signal) =>
        `<li><strong>${esc(signal.title)}</strong><span>${esc(signal.location_name)} · ${esc(signal.score)}/100 · ${esc((signal.source_names || []).join(', '))}<button class="brief-map-btn" type="button" data-brief-alert-id="${esc(signal.id)}">Map</button></span></li>`
      ).join('')}</ul>`;
    } else if (section.id === 'exposure' && section.regions && section.regions.length) {
      const blocks = section.regions.map((region) => {
        const exposure = region.exposure || {};
        const radius = Number(exposure.radius_km || section.radius_km || 50);
        const pop = exposure.population || {};
        const rows = [
          ['Ports', exposureItemsHtml(exposure.ports, 'ports', radius)],
          ['Airports', exposureItemsHtml(exposure.airports, 'airports', radius)],
          ['Power plants', exposureItemsHtml(exposure.power_plants, 'power_plants', radius)],
          ['Hospitals', exposureItemsHtml(exposure.hospitals, 'hospitals', radius)],
          ['Population', `<span class="exposure-item">${exposurePopulationText(pop, radius)}</span>`],
        ].map(([label, value]) => `<tr><td>${esc(label)}</td><td>${value}</td></tr>`).join('');
        return `<div class="brief-exposure-region"><h3>${esc(region.name)}</h3><p class="brief-exposure-loc">${esc(fmtCoord(region.lat, region.lon))} · static reference radius ${esc(radius)} km</p><div class="brief-table-wrap"><table class="brief-runs exposure-table"><thead><tr><th>Layer</th><th>Nearby static reference</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
      }).join('');
      const caveats = (section.caveats || []).map((item) => `<li>${esc(item)}</li>`).join('');
      extra = `${blocks}${caveats ? `<ul class="brief-exposure-caveats">${caveats}</ul>` : ''}${section.source_note ? `<p class="brief-exposure-source">${esc(section.source_note)}</p>` : ''}`;
    } else if (section.id === 'context' && section.events && section.events.length) {
      const rows = section.events.map((event) => {
        const observed = String(event.observed_at || '').replace('T', ' ').slice(0, 16);
        return `<tr><td>${esc(event.source_name || event.source)}</td><td>${esc(observed)} UTC</td><td>${esc(event.location_name || '')}</td><td><a href="${esc(event.url || '#')}" target="_blank" rel="noopener">${esc(event.title || '')}</a></td></tr>`;
      }).join('');
      extra = `<div class="brief-table-wrap"><table class="brief-runs"><thead><tr><th>Source</th><th>Observed</th><th>Where</th><th>Context</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    } else if (section.id === 'health') {
      const runs = section.runs || data.runs || [];
      const rows = runs.length
        ? runs.map((run) => {
            const cls = run.status;
            const text = run.status;
            const lastSuccess = run.last_success_at ? fmtDayTime(run.last_success_at) : '—';
            const age = run.data_age_seconds != null ? humanizeAge(run.data_age_seconds) : 'unknown';
            const stale = run.stale ? '<span class="brief-status skipped">stale</span>' : 'no';
            const failed = run.status !== 'ok' && run.status !== 'empty';
            const message = failed ? (run.failure_reason || 'No failure reason recorded.') : (run.message || '');
            return `<tr><td>${esc(run.source_name)}</td><td><span class="brief-status ${esc(cls)}">${esc(text)}</span></td><td>${esc(lastSuccess)}</td><td>${esc(age)}</td><td>${stale}</td><td>${esc(run.stored ?? 0)}</td><td>${esc(message)}</td></tr>`;
          }).join('')
        : '<tr><td>—</td><td><span class="brief-status skipped">not run</span></td><td>—</td><td>unknown</td><td>no</td><td>0</td><td>No live collection recorded.</td></tr>';
      const gaps = (section.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join('');
      extra = `<div class="brief-table-wrap"><table class="brief-runs"><thead><tr><th>Source</th><th>Status</th><th>Last success</th><th>Data age</th><th>Stale</th><th>Stored</th><th>Latest message</th></tr></thead><tbody>${rows}</tbody></table></div>
        <div class="brief-gaps"><h4>Data gaps</h4><ul>${gaps}</ul></div>`;
    }
    return `
      <section class="brief-section brief-${esc(section.id)}">
        <div class="brief-section-label">${esc(section.label)}</div>
        <h2>${esc(section.title)}</h2>
        ${paragraphs}${facts}${extra}${bullets}
      </section>`;
  }

  function renderBrief() {
    const host = $('#brief-layout');
    if (!host) return;
    const doc = state.brief;
    const current = doc && doc.mode === state.mode;
    if (state.briefLoading || (!current && !state.briefError)) {
      host.innerHTML = '<div class="brief-loading" style="grid-column:1/-1">Composing daily brief…</div>';
      return;
    }
    if (!current) {
      host.innerHTML = `<div class="brief-paper"><div class="brief-section-label">Brief unavailable</div><h1>Could not compose the brief.</h1><p>${esc(state.briefError || 'Unknown error')}</p><button class="brief-side-btn secondary" type="button" data-action="back-cop">Back to map</button></div>`;
      return;
    }
    const data = state.data;
    const sections = doc.sections.map((section) => briefSectionHtml(section, data)).join('');
    host.innerHTML = `
      <article class="brief-paper">
        <header class="brief-masthead">
          <div class="brief-mast-brand"><span class="brief-logo">LATTICE</span><span>Open-source fusion / daily product</span></div>
          <span>${esc(doc.date_label)}</span>
        </header>
        <div class="brief-classification">${esc(doc.classification)}</div>
        <h1>Daily <em>Fusion</em> Brief</h1>
        <p class="brief-dek">${esc(doc.subtitle)}</p>
        <div class="brief-byline"><span>${esc(doc.edition)}</span><span>${esc(doc.word_count)} words</span><span>Auto-generated</span></div>
        ${sections}
        ${doc.method_note ? `<p class="brief-method-note"><strong>Method.</strong>${esc(doc.method_note)}</p>` : ''}
        <footer class="brief-footer"><span>LATTICE v0.2 · public proxies only</span><span>Verify every item before operational use</span></footer>
      </article>
      <aside class="brief-side">
        <div class="brief-side-card">
          <span class="eyebrow">Live edition</span>
          <h3>Brief controls</h3>
          <p>Generated from the latest stored live alerts and ingest runs.</p>
          <a class="brief-side-btn primary" href="/api/brief.md?mode=${esc(doc.mode)}" download>Download Markdown</a>
          <button class="brief-side-btn secondary" id="print-brief-btn" type="button">Print / Save PDF</button>
          <button class="brief-side-btn secondary" type="button" data-action="back-cop">Back to map</button>
        </div>
        <div class="brief-side-card">
          <span class="eyebrow">Reading rules</span>
          <div class="brief-side-note">
            <b>Thermal ≠ strike</b><span>Fire, flare, and industrial heat can all create a FIRMS hotspot.</span>
            <div class="brief-side-rule"></div>
            <b>No feed = gap</b><span>A skipped or failed feed is documented, never interpolated.</span>
            <div class="brief-side-rule"></div>
            <b>Cue, not attribution</b><span>Correlation justifies a closer look, not a conclusion.</span>
          </div>
        </div>
      </aside>`;
  }

  async function loadBrief(force = false) {
    const mode = state.mode;
    if (!force && state.brief && state.briefMode === mode) {
      if (state.view === 'brief') renderBrief();
      return;
    }
    state.briefLoading = true;
    state.briefError = null;
    state.briefMode = mode;
    if (state.view === 'brief') renderBrief();
    try {
      const doc = await fetchJSON(`/api/brief?mode=${mode}`);
      if (state.mode !== mode) return;
      state.brief = doc;
      state.briefMode = mode;
    } catch (error) {
      if (state.mode !== mode) return;
      state.briefError = error.message || 'Request failed';
      state.brief = null;
    } finally {
      if (state.mode === mode) {
        state.briefLoading = false;
        if (state.view === 'brief') renderBrief();
      }
    }
  }

  // ---------- application flow ----------
  function renderAll() {
    if (!state.data) return;
    renderStaticReference();
    renderNotice();
    renderPir();
    renderSources();
    renderFeeds();
    renderDynamicRegions();
    renderWatchlist();
    renderWatchTargets();
    renderLiveSignalFeed();
    renderHeaderStatus();
    renderMapSourceChips();
    renderTriageTimeline();
    renderDetail();
    renderLegend();
    renderLayerPanel();
    updateLayerButton();
    renderMapLayers();
    if (state.view === 'method') renderMethod();
    if (state.view === 'brief' && state.brief && state.brief.mode === state.mode) renderBrief();
    if (state.view === 'tradecraft' && state.tradecraft && state.tradecraft.mode === state.mode) renderTradecraft();
    if (state.view === 'hub' && state.hub && state.hub.mode === state.mode) renderHub();
    if (state.view === 'part4' && state.part4 && state.part4.mode === state.mode) renderPart4();
    if (state.view === 'part5' && state.part5 && state.part5.mode === state.mode) renderPart5();
    if (state.view === 'part6' && state.part6 && state.part6.mode === state.mode) renderPart6();
    if (state.view === 'part7' && state.part7 && state.part7.mode === state.mode) renderPart7();
    if (state.view === 'part8' && state.part8 && state.part8.mode === state.mode) renderPart8();
    if (state.view === 'part9' && state.part9 && state.part9.mode === state.mode) renderPart9();
  }

  function applyOverview(data, keepSelection = false) {
    state.data = data;
    if (Array.isArray(data.dynamic_regions)) {
      const base = (state.regions || []).filter((region) => region && region.kind !== 'dynamic');
      state.regions = [...base, ...data.dynamic_regions];
    }
    const alerts = allAlerts();
    if (!keepSelection || !alerts.some((alert) => alert.id === state.selectedId)) {
      state.selectedId = null;
    }
    if (state.selectedId) {
      state.detailMode = 'alert';
      state.nearby = null;
    } else if (state.detailMode === 'area' && getArea(state.selectedAreaId)) {
      state.nearby = null;
    } else if (state.detailMode === 'nearby' && state.nearby) {
      // Keep the nearby panel open across a refresh.
    } else {
      state.detailMode = 'alert';
      state.nearby = null;
    }
    if (!state.selectedId && state.detailMode === 'alert' && alerts.length) {
      const lead = visibleAlerts().find((alert) => alert.tier === 'multi-source') || visibleAlerts()[0];
      if (lead) {
        state.selectedId = lead.id;
        const leadArea = areaForAlert(lead);
        if (leadArea) state.selectedAreaId = leadArea.id;
      }
    }
    if (!state.selectedAreaId || !getArea(state.selectedAreaId)) {
      const selectedAlert = getSelected();
      const area = selectedAlert ? areaForAlert(selectedAlert) : primaryArea();
      state.selectedAreaId = area ? area.id : null;
    }
    renderAll();
    if (!state.collectRunning && data.mode === 'live') updateChangesBanner(data);
    if (!initialFitDone && map) {
      initialFitDone = true;
      requestAnimationFrame(() => {
        if (!map) return;
        map.invalidateSize();
        fitArea(state.selectedAreaId || (primaryArea() && primaryArea().id));
      });
    }
  }

  function updateCollectButton() {
    const button = $('#collect-btn');
    if (!button) return;
    button.disabled = state.collectRunning;
    button.classList.toggle('is-loading', state.collectRunning);
    const label = $('#collect-label');
    if (label) label.textContent = state.collectRunning ? (state.collectProgress ? `Collecting ${state.collectProgress}…` : 'Collecting…') : 'Run collection';
  }

  function updateModeUI() {
    updateCollectButton();
  }

  async function loadRegions() {
    try {
      const payload = await fetchJSON('/api/regions');
      const staticRegions = Array.isArray(payload.regions) ? payload.regions : [];
      const dynamicRegions = Array.isArray(payload.dynamic_regions) ? payload.dynamic_regions : [];
      state.regions = [...staticRegions, ...dynamicRegions];
      state.primaryRegionId = payload.primary_region_id || null;
    } catch (_) {
      state.regions = [];
      state.primaryRegionId = null;
    }
  }

  async function loadAlertFeedback() {
    try {
      const resp = await fetchJSON(`/api/alerts/feedback?mode=${state.mode}`);
      state.alertFeedback = (resp && resp.feedback) || {};
    } catch (_err) {
      state.alertFeedback = state.alertFeedback || {};
    }
  }

  async function saveAlertVerdict(alertId, verdict) {
    if (!alertId || !verdict) return;
    try {
      const resp = await fetch(`/api/alerts/${encodeURIComponent(alertId)}/feedback?mode=${state.mode}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ feedback: verdict, note: '' }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      if (payload && payload.item) {
        state.alertFeedback = { ...state.alertFeedback, [alertId]: payload.item };
      }
      renderFeeds();
      renderDetail();
      const label = verdict === 'useful' ? 'Useful' : (verdict === 'false_positive' ? 'False alarm' : 'Data gap');
      showToast(`Lead marked: ${label}`, 'success');
    } catch (_err) {
      showToast('Could not save triage verdict', 'warn');
    }
  }

  async function loadOverview(keepSelection = false) {
    state.loading = true;
    const workspace = $('#workspace');
    workspace.classList.add('is-busy');
    try {
      const data = await fetchJSON(`/api/overview?mode=${state.mode}`);
      await loadAlertFeedback();
      applyOverview(data, keepSelection);
    } finally {
      state.loading = false;
      workspace.classList.remove('is-busy');
    }
  }

  function renderFatal(error) {
    const strip = $('#notice-strip');
    if (strip) {
      strip.className = 'notice-strip is-warn';
      $('#notice-text').innerHTML = `<b>CONNECTION ERROR</b>${esc(error && error.message ? error.message : 'API unavailable')}`;
      $('#notice-right').textContent = 'Check the backend server';
    }
    const alertList = $('#anomaly-list');
    if (alertList) alertList.innerHTML = emptyFeedHtml('Could not load the overview', 'Start the API and reload this page.');
    const detail = $('#detail-content');
    if (detail) detail.innerHTML = emptyDetailHtml();
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  const VISIT_KEY = 'lattice.lastVisit.v2';

  function readLastVisit() {
    try {
      const raw = window.localStorage.getItem(VISIT_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function visitSnapshot(data) {
    const alerts = Array.isArray(data.alerts) ? data.alerts : [];
    const alertIds = alerts.map((alert) => alert.id).filter(Boolean);
    const alertTitles = {};
    alerts.forEach((alert) => { if (alert.id) alertTitles[alert.id] = alert.title || alert.id; });
    const sources = {};
    (Array.isArray(data.sources) ? data.sources : []).forEach((source) => {
      const health = source.health || {};
      sources[source.id] = { failed: Boolean(health.failure_reason), stale: Boolean(health.stale) };
    });
    return { savedAt: new Date().toISOString(), alertIds, alertTitles, sources };
  }

  function saveVisitSnapshot(data) {
    try {
      window.localStorage.setItem(VISIT_KEY, JSON.stringify(visitSnapshot(data)));
    } catch (_) {
      // Private mode or storage disabled: the changes banner simply stays off.
    }
  }

  function updateChangesBanner(data) {
    const banner = $('#changes-banner');
    if (!banner || !data || data.mode !== 'live') { if (banner) banner.hidden = true; return; }
    const previous = readLastVisit();
    const current = visitSnapshot(data);
    saveVisitSnapshot(data);
    if (!previous || !previous.savedAt) { banner.hidden = true; return; }
    const previousIds = Array.isArray(previous.alertIds) ? previous.alertIds : [];
    const prevIds = new Set(previousIds);
    const currIds = new Set(current.alertIds);
    const newIds = current.alertIds.filter((id) => !prevIds.has(id));
    const cleared = previousIds.filter((id) => !currIds.has(id));
    let newlyFailing = 0;
    let newlyStale = 0;
    Object.keys(current.sources).forEach((id) => {
      const now = current.sources[id] || {};
      const before = (previous.sources && previous.sources[id]) || {};
      if (now.failed && !before.failed) newlyFailing += 1;
      if (now.stale && !before.stale) newlyStale += 1;
    });
    const parts = [];
    if (newIds.length) parts.push(`${newIds.length} new ${newIds.length === 1 ? 'lead' : 'leads'}`);
    if (cleared.length) parts.push(`${cleared.length} ${cleared.length === 1 ? 'lead' : 'leads'} cleared`);
    if (newlyFailing) parts.push(`${newlyFailing} ${newlyFailing === 1 ? 'feed' : 'feeds'} newly failing`);
    if (newlyStale) parts.push(`${newlyStale} ${newlyStale === 1 ? 'feed' : 'feeds'} newly stale`);
    const when = fmtDayTime(previous.savedAt);
    let text;
    if (parts.length) {
      const titles = newIds.slice(0, 2).map((id) => current.alertTitles[id]).filter(Boolean);
      text = `<b>Since your last visit (${esc(when)})</b>${esc(parts.join(' · '))}${titles.length ? ` — ${esc(titles.join('; '))}` : ''}`;
    } else {
      text = `<b>Since your last visit (${esc(when)})</b>No new leads and no new feed failures.`;
    }
    const textEl = $('#changes-text');
    if (textEl) textEl.innerHTML = text;
    banner.hidden = false;
  }

  function resetCollectionCaches() {
    clearSelection();
    state.brief = null;
    state.briefMode = null;
    state.briefError = null;
    state.tradecraft = null;
    state.tradecraftMode = null;
    state.tradecraftError = null;
    state.tcEntityId = null;
    state.tcClaimId = null;
    state.hub = null;
    state.hubMode = null;
    state.hubError = null;
    state.hubBusy = false;
    state.part4 = null;
    state.part4Mode = null;
    state.part4Error = null;
    state.part5 = null;
    state.part5Mode = null;
    state.part5Error = null;
    state.part6 = null;
    state.part6Mode = null;
    state.part6Error = null;
    state.part7 = null;
    state.part7Mode = null;
    state.part7Error = null;
    state.part8 = null;
    state.part8Mode = null;
    state.part8Error = null;
    state.part9 = null;
    state.part9Mode = null;
    state.part9Error = null;
  }

  async function refreshSubviews() {
    if (state.view === 'brief') loadBrief(true);
    if (state.view === 'tradecraft') loadTradecraft(true);
    if (state.view === 'hub') loadHub(true);
    if (state.view === 'part4') loadPart4(true);
    if (state.view === 'part5') loadPart5(true);
    if (state.view === 'part6') loadPart6(true);
    if (state.view === 'part7') loadPart7(true);
    if (state.view === 'part8') loadPart8(true);
    if (state.view === 'part9') loadPart9(true);
  }

  async function handleCollectionSuccess(job) {
    const fresh = await fetchJSON(`/api/overview?mode=${state.mode}`);
    applyOverview(fresh, false);
    saveVisitSnapshot(fresh);
    const summary = job && job.summary;
    if (summary && Array.isArray(summary.connectors)) {
      const ok = summary.connectors.filter((connector) => connector.status === 'ok').length;
      const stored = summary.connectors.reduce((sum, connector) => sum + (connector.stored || 0), 0);
      showToast(
        `Live collection finished: ${ok} of ${summary.connectors.length} feeds returned usable data · ${stored} event(s) stored · ${summary.multi_source_alerts} alert(s).`,
        ok ? 'success' : 'warn',
        8000
      );
    } else {
      showToast('Live collection finished.', 'success', 6000);
    }
    await refreshSubviews();
  }

  async function handleCollectionError(error) {
    const failure = String(error && error.message ? error.message : error);
    if (failure.startsWith('409')) {
      showToast('A collection is already running. Wait for it to finish, then refresh the page.', 'info', 8500);
    } else {
      showToast(`Live collection failed: ${failure}. Showing the stored live dataset.`, 'error', 8500);
    }
    try { await loadOverview(false); } catch (fallbackError) { renderFatal(fallbackError); }
    await refreshSubviews();
  }

  async function pollJob(job) {
    let current = job || { status: 'running' };
    let failures = 0;
    while (current.status === 'running') {
      state.collectProgress = current.total ? `${Math.min(current.done || 0, current.total)}/${current.total}` : '';
      updateCollectButton();
      await sleep(1500);
      try {
        const status = await fetchJSON('/api/ingest/status');
        current = (status && status.job) || {};
        failures = 0;
      } catch (error) {
        failures += 1;
        if (failures >= 4) throw error;
      }
    }
    return current;
  }

  async function collectLive(options = {}) {
    if (state.collectRunning) return;
    const auto = Boolean(options && options.auto);
    state.collectRunning = true;
    state.collectProgress = '';
    resetCollectionCaches();
    state.mode = 'live';
    setLayerPanel(false);
    closeDetailRail();
    updateModeUI();
    const workspace = $('#workspace');
    workspace.classList.add('is-busy');
    showToast(
      auto
        ? 'Live data is empty or over 2 hours old. Starting a collection now.'
        : 'Collecting live feeds in parallel. You can refresh this page safely while it runs.',
      'info',
      6000
    );
    try {
      const started = await fetchJSON('/api/ingest/start', { method: 'POST' });
      let job = (started && started.job) || { status: 'running', done: 0, total: 0 };
      if (job.total) {
        state.collectProgress = `${Math.min(job.done || 0, job.total)}/${job.total}`;
        updateCollectButton();
      }
      job = await pollJob(job);
      if (job.status === 'error') throw new Error(job.error || 'Collection failed on the server.');
      await handleCollectionSuccess(job);
    } catch (error) {
      await handleCollectionError(error);
    } finally {
      state.collectRunning = false;
      state.collectProgress = '';
      workspace.classList.remove('is-busy');
      updateModeUI();
    }
  }

  function shouldAutoCollect(data) {
    if (!data || data.mode !== 'live') return false;
    const runs = (data.runs || []).filter((run) => run.status === 'ok' || run.status === 'empty');
    if (!runs.length) return true;
    const latest = runs.reduce((max, run) => {
      const value = Date.parse(run.finished_at || '');
      return Number.isFinite(value) && value > max ? value : max;
    }, 0);
    return !latest || (Date.now() - latest) > 2 * 3600 * 1000;
  }

  async function attachToRunningJob() {
    let status;
    try { status = await fetchJSON('/api/ingest/status'); } catch (_) { return false; }
    const job = status && status.job;
    if (!job || job.status !== 'running') return false;
    if (state.collectRunning) return true;
    state.collectRunning = true;
    state.collectProgress = job.total ? `${Math.min(job.done || 0, job.total)}/${job.total}` : '';
    updateModeUI();
    const workspace = $('#workspace');
    workspace.classList.add('is-busy');
    showToast('A live collection is already running. Showing its progress.', 'info', 5000);
    (async () => {
      try {
        const finished = await pollJob(job);
        if (finished.status === 'error') throw new Error(finished.error || 'Collection failed on the server.');
        await handleCollectionSuccess(finished);
      } catch (error) {
        await handleCollectionError(error);
      } finally {
        state.collectRunning = false;
        state.collectProgress = '';
        workspace.classList.remove('is-busy');
        updateModeUI();
      }
    })();
    return true;
  }

  function setMoreMenu(open) {
    const menu = $('#more-menu');
    const button = $('#more-btn');
    if (!menu || !button) return;
    menu.hidden = !open;
    button.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function closeMoreMenu() { setMoreMenu(false); }

  function setView(view) {
    if (!['cop', 'brief', 'tradecraft', 'hub', 'part4', 'part5', 'part6', 'part7', 'part8', 'part9', 'method'].includes(view)) return;
    state.view = view;
    $$('.view').forEach((section) => section.classList.toggle('is-active', section.id === `view-${view}`));
    $$('.nav-item').forEach((button) => {
      const active = button.dataset.view === view;
      button.classList.toggle('is-active', active);
      if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
    });
    const moreButton = $('#more-btn');
    if (moreButton) {
      const moreActive = ['tradecraft', 'hub', 'part4', 'part5', 'part6', 'part7', 'part8', 'part9'].includes(view);
      moreButton.classList.toggle('is-active', moreActive);
      if (moreActive) moreButton.setAttribute('aria-current', 'page'); else moreButton.removeAttribute('aria-current');
    }
    setMoreMenu(false);
    if (view !== 'cop') setLayerPanel(false);
    if (view === 'brief') {
      closeDetailRail();
      if (state.brief && state.brief.mode === state.mode) renderBrief();
      loadBrief();
    } else if (view === 'tradecraft') {
      closeDetailRail();
      if (state.tradecraft && state.tradecraft.mode === state.mode) renderTradecraft();
      loadTradecraft();
    } else if (view === 'hub') {
      closeDetailRail();
      if (state.hub && state.hub.mode === state.mode) renderHub();
      loadHub();
    } else if (view === 'part4') {
      closeDetailRail();
      if (state.part4 && state.part4.mode === state.mode) renderPart4();
      loadPart4();
    } else if (view === 'part5') {
      closeDetailRail();
      if (state.part5 && state.part5.mode === state.mode) renderPart5();
      loadPart5();
    } else if (view === 'part6') {
      closeDetailRail();
      if (state.part6 && state.part6.mode === state.mode) renderPart6();
      loadPart6();
    } else if (view === 'part7') {
      closeDetailRail();
      if (state.part7 && state.part7.mode === state.mode) renderPart7();
      loadPart7();
    } else if (view === 'part8') {
      closeDetailRail();
      if (state.part8 && state.part8.mode === state.mode) renderPart8();
      loadPart8();
    } else if (view === 'part9') {
      closeDetailRail();
      if (state.part9 && state.part9.mode === state.mode) renderPart9();
      loadPart9();
    } else if (view === 'method') {
      renderMethod();
    } else if (view === 'cop' && map) {
      setTimeout(() => { if (map) map.invalidateSize(); }, 70);
    }
  }

  function showToast(message, type = 'info', ms = 5000) {
    const toast = $('#toast');
    if (!toast) return;
    const labels = { info: 'NOTICE', success: 'UPDATED', warn: 'CAUTION', error: 'ERROR' };
    toast.className = `toast is-${type}`;
    toast.innerHTML = `<b>${esc(labels[type] || 'NOTICE')}</b>${esc(message)}`;
    requestAnimationFrame(() => toast.classList.add('is-visible'));
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => toast.classList.remove('is-visible'), ms);
  }

  function startClock() {
    const tick = () => {
      const clock = $('#clock');
      if (!clock) return;
      const iso = new Date().toISOString();
      clock.textContent = `${iso.slice(0, 10)} ${iso.slice(11, 19)} UTC`;
    };
    tick();
    setInterval(tick, 1000);
  }

  function bindEvents() {
    $$('[data-view]').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
    $('#collect-btn')?.addEventListener('click', collectLive);
    $('#changes-close')?.addEventListener('click', () => {
      const banner = $('#changes-banner');
      if (banner) banner.hidden = true;
    });
    $('#more-btn')?.addEventListener('click', (event) => {
      event.stopPropagation();
      const button = $('#more-btn');
      setMoreMenu(button?.getAttribute('aria-expanded') !== 'true');
    });

    $('#anomaly-list')?.addEventListener('click', (event) => {
      const card = event.target.closest('[data-alert-id]');
      if (card) selectAlert(card.dataset.alertId, true);
    });
    $('#anomaly-filters')?.addEventListener('click', (event) => {
      const chip = event.target.closest('[data-anomaly-filter]');
      if (!chip) return;
      state.anomalyFilter = chip.dataset.anomalyFilter;
      renderFeeds();
    });
    $('#dynamic-region-list')?.addEventListener('click', (event) => {
      const card = event.target.closest('[data-area-id]');
      if (card) selectArea(card.dataset.areaId);
    });
    $('#source-list')?.addEventListener('change', (event) => {
      const input = event.target.closest('input[data-source]');
      if (!input) return;
      setSourcesEnabled([input.dataset.source], input.checked);
    });
    $('#watch-targets-list')?.addEventListener('click', (event) => {
      const card = event.target.closest('[data-area-id]');
      if (card) selectArea(card.dataset.areaId);
    });
    $('#live-signal-list')?.addEventListener('click', (event) => {
      const more = event.target.closest('[data-signal-more]');
      if (more) {
        state.signalLimit += 10;
        renderLiveSignalFeed();
        return;
      }
      const card = event.target.closest('[data-event-id]');
      if (card) selectAlertForEvent(card.dataset.eventId);
    });
    $('#left-rail')?.addEventListener('input', (event) => {
      const input = event.target.closest('input[data-filter-scope][data-filter-field]');
      if (!input || input.dataset.filterField !== 'q') return;
      const kind = input.dataset.filterScope;
      state.filters[kind].q = input.value;
      if (kind === 'events') state.signalLimit = 5;
      refreshFilterControls(kind);
      renderFilterScope(kind);
    });
    $('#left-rail')?.addEventListener('change', (event) => {
      const select = event.target.closest('select[data-filter-scope][data-filter-field]');
      if (!select) return;
      const kind = select.dataset.filterScope;
      const field = select.dataset.filterField;
      state.filters[kind][field] = field === 'minScore' ? Number(select.value) : select.value;
      if (kind === 'events' && field !== 'sort') state.signalLimit = 5;
      refreshFilterControls(kind);
      renderFilterScope(kind);
    });
    $('#left-rail')?.addEventListener('click', (event) => {
      const toggle = event.target.closest('[data-filter-toggle]');
      if (toggle) {
        const kind = toggle.dataset.filterToggle;
        const f = state.filters[kind];
        f.open = !f.open;
        toggle.setAttribute('aria-expanded', f.open ? 'true' : 'false');
        const panel = $(`#${kind}-filter-panel`);
        if (panel) panel.hidden = !f.open;
        return;
      }
      const reset = event.target.closest('[data-filter-reset]');
      if (reset) resetFilterScope(reset.dataset.filterReset);
    });
    $('#map-source-chips')?.addEventListener('click', (event) => {
      const chip = event.target.closest('[data-source-group]');
      if (!chip) return;
      const group = MAP_SOURCE_GROUPS.find((item) => item.key === chip.dataset.sourceGroup);
      if (!group) return;
      const ids = mapSourceGroupIds(group);
      setSourcesEnabled(ids, !ids.some((id) => sourceOn(id)));
    });
    $('#triage-matrix')?.addEventListener('click', (event) => {
      const tick = event.target.closest('[data-event-id]');
      if (tick) selectAlertForEvent(tick.dataset.eventId);
    });
    $('#detail-content')?.addEventListener('click', (event) => {
      const incident = event.target.closest('[data-alert-id]');
      if (incident) { selectAlert(incident.dataset.alertId, true); return; }
      const radius = event.target.closest('[data-nearby-radius]');
      if (radius && state.nearby) {
        probeNearby(state.nearby.lat, state.nearby.lon, Number(radius.dataset.nearbyRadius));
        return;
      }
      const action = event.target.closest('[data-action]');
      if (!action) return;
      if (action.dataset.action === 'close-detail') closeDetailRail();
      if (action.dataset.action === 'collect') collectLive();
      if (action.dataset.action === 'open-area') selectArea(action.dataset.areaId);
      if (action.dataset.action === 'fit-area') showAreaOnMap(action.dataset.areaId);
      if (action.dataset.action === 'fit-lead') {
        const alert = getSelected();
        if (alert) renderMapFocus(alert, areaForAlert(alert));
      }
      if (action.dataset.action === 'copy-summary') {
        const alert = getSelected();
        if (!alert) return;
        const text = `LATTICE DISCOVERY LEAD #${alert.id} — ${alert.title}\nLocation: ${alert.location_name || 'unknown'}\nWindow: ${fmtWindow(alert.window_start, alert.window_end)}\nScore: ${alert.score}/100 (${alert.tier})\nSummary: ${alert.summary}`;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text)
            .then(() => showToast('Lead summary copied', 'success'))
            .catch(() => showToast('Clipboard unavailable', 'warn'));
        } else {
          showToast('Clipboard unavailable', 'warn');
        }
      }
      if (action.dataset.action === 'open-brief') setView('brief');
      if (action.dataset.action === 'rate-alert') {
        saveAlertVerdict(action.dataset.alertId, action.dataset.verdict);
      }
    });
    $('#brief-layout')?.addEventListener('click', (event) => {
      const printButton = event.target.closest('#print-brief-btn');
      if (printButton) { window.print(); return; }
      const mapButton = event.target.closest('[data-brief-alert-id]');
      if (mapButton) {
        const alertId = mapButton.dataset.briefAlertId;
        setView('cop');
        selectAlert(alertId, true);
        return;
      }
      const back = event.target.closest('[data-action="back-cop"]');
      if (back) setView('cop');
    });
    $('#tradecraft-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-tc-retry]');
      if (retry) { loadTradecraft(true); return; }
      const reset = event.target.closest('[data-tc-reset]');
      if (reset) { state.tcEntityId = null; state.tcClaimId = null; renderTradecraft(); return; }
      const claim = event.target.closest('[data-tc-claim]');
      if (claim) { state.tcClaimId = claim.dataset.tcClaim; renderTradecraft(); return; }
      const entity = event.target.closest('[data-tc-entity]');
      if (entity) {
        const id = entity.dataset.tcEntity;
        state.tcEntityId = state.tcEntityId === id ? null : id;
        state.tcClaimId = null;
        renderTradecraft();
      }
    });

    $('#hub-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-hub-retry]');
      if (retry) { loadHub(true); return; }
      const runEr = event.target.closest('[data-hub-run-er]');
      if (runEr) { runHubEr(); return; }
      const feedback = event.target.closest('[data-hub-feedback]');
      if (feedback) { sendHubFeedback(feedback.dataset.hubItem, feedback.dataset.hubFeedback); }
    });

    $('#part4-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part4-retry]');
      if (retry) { loadPart4(true); return; }
    });

    $('#part5-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part5-retry]');
      if (retry) { loadPart5(true); return; }
    });

    $('#part6-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part6-retry]');
      if (retry) { loadPart6(true); return; }
    });

    $('#part7-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part7-retry]');
      if (retry) { loadPart7(true); return; }
    });

    $('#part8-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part8-retry]');
      if (retry) { loadPart8(true); return; }
    });

    $('#part9-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-part9-retry]');
      if (retry) { loadPart9(true); return; }
    });

    $('#layers-btn')?.addEventListener('click', () => setLayerPanel(!state.layerPanelOpen));
    $('#layer-panel')?.addEventListener('click', (event) => {
      if (event.target.closest('[data-action="close-layers"]')) setLayerPanel(false);
    });
    $('#layer-panel')?.addEventListener('change', (event) => {
      const input = event.target.closest('input[data-layer]');
      if (!input) return;
      state.layers[input.dataset.layer] = input.checked;
      updateLayerButton();
      renderMapLayers();
    });
    document.addEventListener('click', (event) => {
      if (state.layerPanelOpen) {
        const panel = $('#layer-panel');
        const button = $('#layers-btn');
        if (panel && !panel.contains(event.target) && button && !button.contains(event.target)) setLayerPanel(false);
      }
      const wrap = event.target.closest && event.target.closest('.nav-more');
      if (!wrap) closeMoreMenu();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { setLayerPanel(false); closeDetailRail(); closeMoreMenu(); }
    });

    $('#recenter-btn')?.addEventListener('click', fitAoi);
    $('#zoom-in-btn')?.addEventListener('click', () => { if (map) map.zoomIn(); });
    $('#zoom-out-btn')?.addEventListener('click', () => { if (map) map.zoomOut(); });

    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        if (map && state.view === 'cop') map.invalidateSize();
        if (window.innerWidth > 1180) closeDetailRail();
      }, 120);
    });
    const shell = $('#map-shell');
    if (shell && 'ResizeObserver' in window && map) {
      const observer = new ResizeObserver(() => { if (map) map.invalidateSize(); });
      observer.observe(shell);
    }
  }

  async function bootstrap() {
    updateModeUI();
    initMap();
    bindEvents();
    startClock();
    await loadRegions();
    try {
      await loadOverview(false);
      if (state.view === 'brief') await loadBrief();
      if (state.view === 'tradecraft') await loadTradecraft();
      if (state.view === 'hub') await loadHub();
      if (state.view === 'part4') await loadPart4();
      if (state.view === 'part5') await loadPart5();
      if (state.view === 'part6') await loadPart6();
      if (state.view === 'part7') await loadPart7();
      if (state.view === 'part8') await loadPart8();
      if (state.view === 'part9') await loadPart9();
    } catch (error) {
      renderFatal(error);
      showToast(`Could not load overview: ${error.message}`, 'error', 8000);
    }
    const attached = await attachToRunningJob();
    if (!attached && shouldAutoCollect(state.data)) collectLive({ auto: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootstrap);
  } else {
    bootstrap();
  }
})();
