/* LATTICE console — client-side state and rendering */
(() => {
  'use strict';

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const STATE_KEY = 'lattice-mode';

  const state = {
    mode: 'demo',
    view: 'cop',
    data: null,
    selectedId: null,
    loading: true,
    collectRunning: false,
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
    layers: { alerts: true, thermal: true, seismic: true, news: true, outage: true, aoi: true, places: true },
    layerPanelOpen: false,
    toastTimer: null,
  };

  let map = null;
  let mapGroups = null;
  let staticReferenceReady = false;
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
  function catColor(category) {
    return state.data?.category_meta?.[category]?.color || '#a7b4b0';
  }
  function catLabel(category) {
    return state.data?.category_meta?.[category]?.label || category || 'Signal';
  }
  function shortSourceName(name) {
    const n = String(name || '');
    if (n.startsWith('NASA FIRMS')) return 'FIRMS';
    if (n.startsWith('GDELT')) return 'GDELT';
    if (n.includes('IODA')) return 'IODA';
    if (n.startsWith('USGS')) return 'USGS';
    if (n.includes('Cloudflare')) return 'CF Radar';
    if (n.startsWith('adsb')) return 'adsb.lol';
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

  function pickInitialMode() {
    const requested = new URLSearchParams(window.location.search).get('mode');
    if (requested === 'live' || requested === 'demo') return requested;
    try {
      const saved = window.localStorage.getItem(STATE_KEY);
      if (saved === 'live' || saved === 'demo') return saved;
    } catch (_) { /* storage can be blocked */ }
    return 'demo';
  }

  function rememberMode() {
    try { window.localStorage.setItem(STATE_KEY, state.mode); } catch (_) { /* ignore */ }
  }

  // ---------- map ----------
  function initMap() {
    if (!window.L) return;
    const mapEl = $('#map');
    if (!mapEl) return;
    map = L.map(mapEl, {
      center: [26.25, 56.5],
      zoom: 7,
      minZoom: 5,
      maxZoom: 12,
      zoomControl: false,
      attributionControl: false,
      zoomSnap: 0.25,
      maxBounds: [[22.3, 51.0], [30.2, 62.0]],
      maxBoundsViscosity: 0.7,
    });
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 18,
      attribution: 'Tiles &copy; Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community',
    }).addTo(map);
    mapGroups = {
      raw: L.layerGroup().addTo(map),
      links: L.layerGroup().addTo(map),
      alerts: L.layerGroup().addTo(map),
      aoi: L.layerGroup(),
      places: L.layerGroup(),
    };
    map.on('click', () => {
      if (state.layerPanelOpen) setLayerPanel(false);
      if (window.innerWidth <= 1180) closeDetailRail();
    });
  }

  function renderStaticReference() {
    if (!map || !state.data || staticReferenceReady) return;
    const pir = state.data.pir;
    staticReferenceReady = true;
    L.polygon(pir.polygon, {
      color: '#d4dfda',
      weight: 1,
      opacity: 0.5,
      dashArray: '3 6',
      fillColor: '#d6f36a',
      fillOpacity: 0.024,
      interactive: false,
    }).addTo(mapGroups.aoi);
    const labelLatLng = [27.56, 55.52];
    L.marker(labelLatLng, {
      icon: L.divIcon({ className: 'aoi-icon', html: '<div class="aoi-label">PIR-01 AOI · STATIC REFERENCE</div>', iconSize: [0, 0] }),
      interactive: false,
    }).addTo(mapGroups.aoi);
    (pir.places || []).forEach((place) => {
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

  function fitAoi() {
    if (!map || !state.data) return;
    const points = state.data.pir.polygon.map(([lat, lon]) => L.latLng(lat, lon));
    const bounds = L.latLngBounds(points);
    if (window.innerWidth <= 900) {
      map.fitBounds(bounds, { padding: [18, 18], maxZoom: 8 });
    } else {
      map.fitBounds(bounds, { paddingTopLeft: [46, 92], paddingBottomRight: [46, 130], maxZoom: 8 });
    }
  }

  function renderMapLayers() {
    if (!map || !mapGroups || !state.data) return;
    const data = state.data;
    const selected = getSelected();
    const evidenceIds = new Set(selected ? selected.event_ids : []);
    const multiSelected = Boolean(selected && selected.tier === 'multi-source');

    mapGroups.raw.clearLayers();
    mapGroups.links.clearLayers();
    mapGroups.alerts.clearLayers();

    // Raw telemetry points only. AOI-scoped feeds are not plotted.
    data.events.forEach((event) => {
      if (event.location_precision !== 'point' || event.lat == null || event.lon == null) return;
      if (state.layers[event.category] === false) return;
      const isEvidence = evidenceIds.has(event.id);
      const dimmed = multiSelected && !isEvidence;
      const markerClass = ['evt-marker', isEvidence ? 'is-evidence' : '', dimmed ? 'is-dimmed' : ''].join(' ').trim();
      const marker = L.marker([event.lat, event.lon], {
        icon: L.divIcon({
          className: 'evt-icon',
          html: `<div class="evt-icon-inner"><div class="${markerClass}" style="--cat:${catColor(event.category)}"></div></div>`,
          iconSize: [20, 20],
          iconAnchor: [10, 10],
        }),
        keyboard: true,
        title: event.title,
        zIndexOffset: isEvidence ? 300 : 0,
      });
      marker.on('click', (e) => { if (e && e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent); selectAlertForEvent(event.id); });
      marker.bindTooltip(
        `<b>${esc(shortSourceName(event.source_name))}</b> · ${esc(catLabel(event.category))}<br>${esc(event.title)}<br>${humanizeAge(event.freshness_seconds)}`,
        { className: 'lattice-tooltip', direction: 'top', offset: [0, -10], opacity: 1 }
      );
      marker.addTo(mapGroups.raw);
    });

    // Multi-source alert markers only; raw layers stay separate.
    if (state.layers.alerts !== false) {
      data.alerts.forEach((alert) => {
        if (alert.lat == null || alert.lon == null) return;
        const isSelected = selected && selected.id === alert.id;
        const dimmed = multiSelected && !isSelected;
        const marker = L.marker([alert.lat, alert.lon], {
          icon: L.divIcon({
            className: 'alert-icon',
            html: `<div class="alert-marker ${isSelected ? 'is-selected' : ''} ${dimmed ? 'is-dimmed' : ''}"><span class="pulse"></span><span class="pulse p2"></span><div class="core">${alert.score}<small>/100</small></div></div>`,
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

    // Evidence links for the selected alert.
    if (selected && selected.lat != null && selected.lon != null) {
      selected.events.forEach((event) => {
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
    if (alert) selectAlert(alert.id, true);
  }

  function selectAlert(alertId, openRail) {
    if (!allAlerts().some((item) => item.id === alertId)) return;
    state.selectedId = alertId;
    $$('.alert-card').forEach((card) => card.classList.toggle('is-selected', card.dataset.alertId === alertId));
    renderDetail();
    renderMapLayers();
    if (openRail) openDetailRail();
  }

  function openDetailRail() {
    const rail = $('#right-rail');
    if (rail) rail.classList.add('is-open');
  }
  function closeDetailRail() {
    const rail = $('#right-rail');
    if (rail) rail.classList.remove('is-open');
  }

  // ---------- layer panel ----------
  function layerRowHtml(key, name, count, color, sub, reference = false) {
    const checked = state.layers[key] !== false ? 'checked' : '';
    return `<label class="layer-row ${reference ? 'reference' : ''}"><input type="checkbox" data-layer="${esc(key)}" ${checked}><span class="checkbox-ui"></span><span class="layer-symbol ${reference ? 'reference' : ''}" style="--layer-color:${color}"></span><span class="layer-row-body"><span class="layer-row-name">${esc(name)}</span><span class="layer-row-sub">${esc(sub)}</span></span>${count !== '' ? `<span class="layer-count">${esc(count)}</span>` : ''}</label>`;
  }

  function renderLayerPanel() {
    if (!state.data) return;
    const data = state.data;
    const pointEvents = data.events.filter((event) => event.location_precision === 'point');
    const countThermal = pointEvents.filter((event) => event.category === 'thermal').length;
    const countSeismic = pointEvents.filter((event) => event.category === 'seismic').length;
    const nonspatial = data.metrics.nonspatial_events;
    const liveLabel = data.mode === 'demo' ? 'Telemetry · demo' : 'Live telemetry';
    $('#layer-panel').innerHTML = `
      <div class="layer-head"><span>Map layers</span><button class="layer-close" type="button" data-action="close-layers" aria-label="Close layers">×</button></div>
      <div class="layer-group">
        <div class="layer-group-title"><span style="width:5px;height:5px;border-radius:50%;background:var(--coral)"></span>${liveLabel}<span class="layer-group-tag">EVENTS</span></div>
        ${layerRowHtml('alerts', 'Multi-source alerts', data.alerts.length, '#ff6b4b', 'Tier: multi-source')}
        ${layerRowHtml('thermal', 'Thermal anomalies', countThermal, '#ff6b45', 'VIIRS clusters')}
        ${layerRowHtml('seismic', 'Seismic events', countSeismic, '#f3c969', 'M≥2.5 · weak in AOI')}
        <p class="layer-note">${nonspatial} AOI-scoped wire/outage signal${nonspatial === 1 ? '' : 's'} not plotted — no point geometry.</p>
      </div>
      <div class="layer-group">
        <div class="layer-group-title"><span style="width:7px;height:7px;border:1px dashed #b6c2bd;border-radius:2px"></span>Static reference<span class="layer-group-tag">HYGIENE</span></div>
        ${layerRowHtml('aoi', 'PIR-01 AOI boundary', '', '#aebcb7', 'Reference geometry', true)}
        ${layerRowHtml('places', 'Reference places', '', '#aebcb7', 'Gazetteer labels', true)}
        <p class="layer-note">Reference geometry never updates. It stays visually separate from telemetry.</p>
      </div>`;
  }

  function updateLayerButton() {
    const total = ['alerts', 'thermal', 'seismic', 'aoi', 'places'].length;
    const active = ['alerts', 'thermal', 'seismic', 'aoi', 'places'].filter((key) => state.layers[key] !== false).length;
    const counter = $('#layers-count');
    if (counter) { counter.textContent = `${active}/${total}`; counter.title = `${active} of ${total} map layers on`; }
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
    let cls = 'is-demo', label = 'DEMO DATASET';
    let message = 'Synthetic signals for interface evaluation — not live intelligence.';
    let right = 'Refreshes every 6 h';
    if (data.mode === 'live') {
      if (!runs.length) {
        cls = 'is-warn'; label = 'LIVE / NOT COLLECTED';
        message = 'No live collection has run yet. Use Collect live to poll the wired feeds.';
        right = 'Public proxy feeds only';
      } else if (!okRuns.length) {
        cls = 'is-warn'; label = 'LIVE / NO DATA';
        message = 'The latest live run returned no usable data. Read the data gaps.';
        right = `${fmtDayTime(latestRun.finished_at)}`;
      } else {
        cls = 'is-live'; label = 'LIVE PUBLIC FEEDS';
        message = `Latest collection ${fmtDayTime(latestRun.finished_at)}. Raw feeds are stored; alerts rebuild only from the latest lookback.`;
        right = `${okRuns.length} of ${runs.length} wired feeds returned usable data`;
      }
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
      <div class="eyebrow-row"><span class="eyebrow accent">${esc(pir.id)} / ${esc(pir.name)}</span><span class="eyebrow">Lookback ${esc(pir.lookback_hours)} h</span></div>
      <h1>${question}</h1>
      <p class="pir-intent">${esc(pir.intent)}</p>
      <div class="rule-strip">
        <div class="rule-item"><span class="rule-value">2+</span><span class="rule-label">feeds</span></div>
        <div class="rule-item"><span class="rule-value">${esc(pir.radius_km)} km</span><span class="rule-label">radius</span></div>
        <div class="rule-item"><span class="rule-value">${esc(pir.window_hours)} h</span><span class="rule-label">window</span></div>
      </div>`;
    const mapTitle = $('#map-title');
    if (mapTitle) mapTitle.textContent = `${pir.aoi_name}`;
  }

  function renderMetrics() {
    const m = state.data.metrics;
    const tiles = [
      { label: 'Multi-source', value: m.multi_source_alerts, cls: m.multi_source_alerts ? 'is-hot' : '' },
      { label: 'Unconfirmed', value: m.unconfirmed_signals, cls: m.unconfirmed_signals ? 'is-warm' : '' },
      { label: 'Raw signals · 24h', value: m.raw_events_24h, cls: '' },
      { label: 'Sources in view', value: m.sources_in_view, suffix: '/4', cls: m.sources_in_view ? 'is-live' : '' },
    ];
    $('#metrics-grid').innerHTML = tiles.map((tile) => `
      <div class="metric ${tile.cls}">
        <div class="metric-top"><span class="metric-label">${esc(tile.label)}</span><span class="metric-dot"></span></div>
        <div class="metric-value">${esc(tile.value)}${tile.suffix ? `<small>${esc(tile.suffix)}</small>` : ''}</div>
      </div>`).join('');
  }

  function sourceTagsHtml(alert) {
    const seen = new Map();
    (alert.events || []).forEach((event) => {
      if (!seen.has(event.source)) seen.set(event.source, { name: event.source_name, category: event.category });
    });
    (alert.sources || []).forEach((sourceId) => {
      if (!seen.has(sourceId)) seen.set(sourceId, { name: sourceId, category: alert.primary_category });
    });
    return Array.from(seen.values()).map((info) =>
      `<span class="src-tag" title="${esc(info.name)}"><i style="--cat:${catColor(info.category)}"></i>${esc(shortSourceName(info.name))}</span>`
    ).join('');
  }

  function alertCardHtml(alert, compact = false) {
    const selected = alert.id === state.selectedId;
    const classes = ['alert-card', `tier-${alert.tier}`, selected ? 'is-selected' : ''].join(' ').trim();
    const why = compact ? '' : `<span class="alert-why">${esc(alert.summary)}</span>`;
    return `
      <button class="${classes}" type="button" data-alert-id="${esc(alert.id)}" aria-pressed="${selected ? 'true' : 'false'}">
        <span class="alert-top"><span class="tier-chip ${alert.tier === 'multi-source' ? 'multi-source' : 'unconfirmed'}">${alert.tier === 'multi-source' ? '<i></i>Multi-source' : 'Unconfirmed'}</span><span class="alert-score">${esc(alert.score)}<small>/100</small></span></span>
        <span class="alert-title">${esc(alert.title)}</span>
        <span class="alert-loc">${ICON_PIN}${esc(alert.location_name)}</span>
        <span class="alert-sources">${sourceTagsHtml(alert)}</span>
        ${why}
      </button>`;
  }

  function emptyFeedHtml(title, body) {
    return `<div class="feed-empty"><strong>${esc(title)}</strong><p>${esc(body)}</p></div>`;
  }

  function renderFeeds() {
    const data = state.data;
    const alerts = data.alerts || [];
    const signals = data.signals || [];
    $('#multi-count').textContent = String(alerts.length);
    $('#signal-count').textContent = String(signals.length);
    if (alerts.length) {
      $('#alert-list').innerHTML = alerts.map((alert) => alertCardHtml(alert, false)).join('');
    } else {
      const body = data.mode === 'live'
        ? 'No cluster of two or more independent feeds met the rule in the last 24 h. Raw signals and data gaps remain visible.'
        : 'No cluster of two or more independent feeds met the rule in the last 24 h.';
      $('#alert-list').innerHTML = emptyFeedHtml('No corroborated alert', body);
    }
    if (signals.length) {
      $('#signal-list').innerHTML = signals.map((signal) => alertCardHtml(signal, true)).join('');
    } else {
      $('#signal-list').innerHTML = emptyFeedHtml('No unconfirmed point signals', 'Single-feed thermal or seismic clusters will appear here when they are present.');
    }
  }

  function renderGaps() {
    const gaps = (state.data.data_gaps || []).slice(0, 3);
    $('#left-gaps').innerHTML = `<span class="eyebrow">Collection gaps</span><ul>${gaps.map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul>`;
  }

  function renderLegend() {
    const data = state.data;
    const pointCats = [...new Set(data.events.filter((event) => event.location_precision === 'point').map((event) => event.category))];
    const order = ['thermal', 'seismic', 'news', 'outage', 'maritime', 'air', 'other'];
    const ordered = order.filter((category) => pointCats.includes(category));
    const items = [];
    if (data.alerts.length) items.push('<span class="legend-item"><i class="legend-ring"></i>Multi-source alert</span>');
    ordered.forEach((category) => {
      items.push(`<span class="legend-item"><i class="legend-dot" style="--cat:${catColor(category)}"></i>${esc(catLabel(category))}</span>`);
    });
    if (!items.length) items.push('<span class="legend-item" style="color:var(--faint)">No point telemetry in view</span>');
    $('#legend-items').innerHTML = items.join('');
    const n = data.metrics.nonspatial_events;
    $('#map-nonspatial').textContent = n > 0
      ? `${n} AOI-scoped signal${n === 1 ? '' : 's'} without point geometry — not plotted`
      : 'All signals in view have point geometry';
  }

  function renderTimeline() {
    const data = state.data;
    const nowMs = Date.parse(data.generated_at);
    const startMs = nowMs - 24 * 3600 * 1000;
    const bins = Array.from({ length: 24 }, () => ({}));
    data.events.forEach((event) => {
      const t = Date.parse(event.observed_at);
      const index = Math.floor((t - startMs) / 3600000);
      if (index >= 0 && index < 24) bins[index][event.category] = (bins[index][event.category] || 0) + 1;
    });
    const totals = bins.map((bin) => Object.values(bin).reduce((sum, value) => sum + value, 0));
    const max = Math.max(1, ...totals);
    $('#timeline-bars').innerHTML = bins.map((bin, index) => {
      const total = totals[index];
      const hoursAgo = 23 - index;
      const label = `${hoursAgo}h ago · ${total} signal${total === 1 ? '' : 's'}`;
      if (!total) return `<div class="tl-bin" title="${esc(label)}"><div class="tl-stack is-empty"></div></div>`;
      const segments = Object.entries(bin).map(([category, count]) =>
        `<span class="tl-seg" style="flex:${count};background:${catColor(category)}"></span>`
      ).join('');
      const height = Math.max(10, Math.round((total / max) * 100));
      return `<div class="tl-bin" title="${esc(label)}"><div class="tl-stack" style="height:${height}%">${segments}</div></div>`;
    }).join('');
    const latest = data.metrics.latest_observation;
    let summary = 'No raw signals in 24 h';
    if (latest) {
      const age = Math.max(0, Math.round((nowMs - Date.parse(latest)) / 1000));
      summary = `${data.metrics.raw_events_24h} event${data.metrics.raw_events_24h === 1 ? '' : 's'} · newest ${humanizeAge(age)}`;
    }
    $('#timeline-summary').textContent = summary;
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
      ? `<p class="evidence-more">Showing the latest ${shown.length} of ${allEvents.length} raw AOI-scoped items.</p>`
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

  function emptyDetailHtml() {
    const data = state.data;
    let body = 'Select an alert or raw signal to inspect its evidence chain and link graph.';
    if (data && data.mode === 'live') {
      body = (data.runs || []).length
        ? 'No point-anchored alert is stored for the live dataset. Raw signals and collection gaps remain visible.'
        : 'No live collection has run yet. Poll the wired public feeds to populate this view.';
    }
    const action = data && data.mode === 'live'
      ? `<button class="btn-ghost" type="button" data-action="collect">${state.collectRunning ? 'Collecting…' : 'Collect live'}</button>`
      : '';
    return `<div class="detail-empty"><div class="detail-empty-icon">${ICON_RADAR}</div><h3>No signal selected</h3><p>${esc(body)}</p>${action}</div>`;
  }

  function renderDetail() {
    const host = $('#detail-content');
    if (!host) return;
    const alert = getSelected();
    if (!alert) { host.innerHTML = emptyDetailHtml(); return; }
    const data = state.data;
    const isMulti = alert.tier === 'multi-source';
    const windowText = fmtWindow(alert.window_start, alert.window_end);
    const gaps = (data.data_gaps || []).slice(0, 3);
    const caveat = isMulti
      ? 'Collection cue only. Correlation does not establish intent, authorship, or that a strike occurred.'
      : 'Unconfirmed raw signal. Do not brief as a confirmed event.';
    const moreCount = Math.max(0, (alert.events || []).length - 7);
    host.innerHTML = `
      <div class="detail-scroll">
        <div class="detail-top">
          <div class="detail-crumb"><span class="eyebrow">${isMulti ? 'Corroborated alert' : 'Unconfirmed signal'}</span><span class="detail-id">${esc(alert.id)}</span></div>
          <button class="icon-btn detail-close" type="button" data-action="close-detail" aria-label="Close detail">×</button>
        </div>
        <div class="detail-hero">
          <div class="detail-hero-main">
            ${tierChip(alert.tier)}
            <h2 class="detail-title">${esc(alert.title)}</h2>
          </div>
          <div class="score-dial ${isMulti ? 'is-multi' : ''}" style="--score:${esc(alert.score)}" title="Corroboration score ${esc(alert.score)} of 100"><span>${esc(alert.score)}</span><small>/100</small></div>
        </div>
        <div class="detail-meta">
          <span>${ICON_PIN}${esc(alert.location_name)}</span>
          <span>${ICON_CLOCK}${esc(windowText)}</span>
        </div>
        <p class="detail-summary">${esc(alert.summary)}</p>
        <div class="detail-sources">${sourcePillsHtml(alert)}</div>

        <section class="detail-section">
          <h3>Fusion rationale</h3>
          <ul class="rationale-list">${(alert.rationale || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul>
          ${breakdownHtml(alert)}
        </section>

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

        <section class="detail-section">
          <h3>Collection gaps</h3>
          <ul class="detail-gaps">${gaps.map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul>
          <p class="caveat-line">${esc(caveat)}</p>
        </section>
      </div>`;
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
        <article class="tc-card tc-empty-card"><span class="eyebrow">LIVE TRADECRAFT / NO CLAIM GRAPH</span><h2>${(tc.snapshots || []).length ? 'Snapshots are stored, but no live claim graph exists.' : 'No live tradecraft case is stored.'}</h2><p>The live layer shows only what keyless public feeds return. Run a live collection to store NOAA SWPC Kp and capture snapshots through the API. No synthetic records are mixed in.</p><ul class="tc-gap-list">${(tc.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join('')}</ul><button type="button" class="tc-btn" data-tc-demo>Open the synthetic Demo exercise</button></article>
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

  // ---------- method & sources ----------
  function sourceStatus(source, mode) {
    if (source.status === 'reference') return { text: 'Reference', cls: 'reference' };
    const run = source.latest_run;
    if (!run) return { text: 'Wired · not run', cls: 'empty' };
    if (mode === 'demo' && run.status === 'ok') return { text: 'Demo ok', cls: 'demo' };
    return { text: run.status, cls: run.status };
  }

  function renderMethod() {
    const host = $('#method-inner');
    const data = state.data;
    if (!host || !data) return;
    const pir = data.pir;
    const sourceRows = data.sources.map((source) => {
      const status = sourceStatus(source, data.mode);
      const run = source.latest_run;
      const runNote = data.mode === 'live' && run && run.message
        ? `<br><span style="font-family:var(--mono);font-size:7.5px;color:var(--faint);line-height:1.45;display:block;margin-top:4px">${esc(run.message.slice(0, 130))}</span>`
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
        <span class="eyebrow">METHOD &amp; SOURCES / V0.2</span>
        <h1>One PIR. One schema. <em>Two tiers.</em></h1>
        <p>LATTICE turns public proxy feeds into one reviewed cue: ${esc(pir.id)} asks whether a disruptive maritime security event is developing in the ${esc(pir.aoi_name)}. Ingestion runs as a separate job; the console only reads stored events, alerts, and data gaps. A Part 2 tradecraft layer adds entity/link/claim records, snapshots, an independence gate, ACH, and an SWPC Kp filter.</p>
      </header>
      <div class="method-grid">
        <article class="method-card full">
          <span class="eyebrow">Pipeline</span>
          <h2>How a raw feed becomes a cue</h2>
          <p>Every connector returns the same event schema. Nothing reaches the map until it has a source, observed time, freshness, confidence tier, and URL. Static reference geometry is drawn separately from telemetry.</p>
          <div class="flow-steps">
            <div class="flow-step"><b>01 / INGEST</b><strong>Poll on a schedule</strong><span>FIRMS, USGS, GDELT, IODA, and NOAA SWPC Kp are polled by a backend job, never by the browser. Kp feeds a filter, not an event.</span></div>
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
          <p>Four event feeds drive ${esc(pir.id)}: FIRMS, USGS, GDELT, and IODA. NOAA SWPC Kp is wired as a space-weather filter, not an event cue. The other rows are integration targets from the build spec; they are shown so missing coverage is explicit, not hidden.</p>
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
            <li><strong>Demo rows are synthetic.</strong> They are labelled on every screen and in the brief. Never read them as live reporting.</li>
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
        <table class="brief-evidence">
          <thead><tr><th>Source</th><th>Signal</th><th>Observed (UTC)</th><th>Link</th></tr></thead>
          <tbody>${evidenceRows}</tbody>
        </table>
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
        `<li><strong>${esc(signal.title)}</strong><span>${esc(signal.location_name)} · ${esc(signal.score)}/100 · ${esc((signal.source_names || []).join(', '))}</span></li>`
      ).join('')}</ul>`;
    } else if (section.id === 'health') {
      const runs = data.runs || [];
      const rows = runs.length
        ? runs.map((run) => {
            const cls = data.mode === 'demo' ? 'demo' : run.status;
            const text = data.mode === 'demo' ? 'demo' : run.status;
            return `<tr><td>${esc(run.source_name)}</td><td><span class="brief-status ${esc(cls)}">${esc(text)}</span></td><td>${esc(run.stored ?? 0)}</td><td>${esc(run.message || '')}</td></tr>`;
          }).join('')
        : '<tr><td>—</td><td><span class="brief-status skipped">not run</span></td><td>0</td><td>No live collection recorded.</td></tr>';
      const gaps = (section.gaps || []).map((gap) => `<li>${esc(gap)}</li>`).join('');
      extra = `<table class="brief-runs"><thead><tr><th>Source</th><th>Status</th><th>Stored</th><th>Latest message</th></tr></thead><tbody>${rows}</tbody></table>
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
      host.innerHTML = `<div class="brief-paper"><div class="brief-section-label">Brief unavailable</div><h1>Could not compose the brief.</h1><p>${esc(state.briefError || 'Unknown error')}</p><button class="brief-side-btn secondary" type="button" data-action="back-cop">Back to COP</button></div>`;
      return;
    }
    const data = state.data;
    const sections = doc.sections.map((section) => briefSectionHtml(section, data)).join('');
    const demo = doc.mode === 'demo';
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
          <span class="eyebrow">${demo ? 'Demo edition' : 'Live edition'}</span>
          <h3>Brief controls</h3>
          <p>${demo ? 'This edition uses synthetic signals. Switch to Live or collect live data to replace it.' : 'Generated from the latest stored live alerts and ingest runs.'}</p>
          <a class="brief-side-btn primary" href="/api/brief.md?mode=${esc(doc.mode)}" download>Download Markdown</a>
          <button class="brief-side-btn secondary" id="print-brief-btn" type="button">Print / Save PDF</button>
          <button class="brief-side-btn secondary" type="button" data-action="back-cop">Back to COP</button>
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
    renderMetrics();
    renderFeeds();
    renderGaps();
    renderDetail();
    renderTimeline();
    renderLegend();
    renderLayerPanel();
    updateLayerButton();
    renderMapLayers();
    renderMethod();
    if (state.view === 'brief' && state.brief && state.brief.mode === state.mode) renderBrief();
    if (state.view === 'tradecraft' && state.tradecraft && state.tradecraft.mode === state.mode) renderTradecraft();
  }

  function applyOverview(data, keepSelection = false) {
    state.data = data;
    const alerts = allAlerts();
    if (!keepSelection || !alerts.some((alert) => alert.id === state.selectedId)) {
      state.selectedId = alerts.length ? alerts[0].id : null;
    }
    renderAll();
    if (!initialFitDone && map) {
      initialFitDone = true;
      requestAnimationFrame(() => {
        if (!map) return;
        map.invalidateSize();
        fitAoi();
      });
    }
  }

  function updateCollectButton() {
    const button = $('#collect-btn');
    if (!button) return;
    button.disabled = state.collectRunning;
    button.classList.toggle('is-loading', state.collectRunning);
    const label = $('#collect-label');
    if (label) label.textContent = state.collectRunning ? 'Collecting…' : (state.mode === 'demo' ? 'Collect live' : 'Run collection');
  }

  function updateModeUI() {
    $$('.mode-btn').forEach((button) => {
      const active = button.dataset.mode === state.mode;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
      button.disabled = state.collectRunning;
    });
    rememberMode();
    updateCollectButton();
  }

  async function loadOverview(keepSelection = false) {
    state.loading = true;
    const workspace = $('#workspace');
    workspace.classList.add('is-busy');
    try {
      const data = await fetchJSON(`/api/overview?mode=${state.mode}`);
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
    const alertList = $('#alert-list');
    if (alertList) alertList.innerHTML = emptyFeedHtml('Could not load the overview', 'Start the API and reload this page.');
    const detail = $('#detail-content');
    if (detail) detail.innerHTML = emptyDetailHtml();
  }

  async function setMode(mode) {
    if (mode === state.mode || state.collectRunning) return;
    const previous = state.mode;
    state.mode = mode;
    state.selectedId = null;
    state.brief = null;
    state.briefMode = null;
    state.briefError = null;
    state.tradecraft = null;
    state.tradecraftMode = null;
    state.tradecraftError = null;
    state.tcEntityId = null;
    state.tcClaimId = null;
    setLayerPanel(false);
    closeDetailRail();
    updateModeUI();
    try {
      await loadOverview(false);
      if (state.view === 'brief') await loadBrief(true);
      if (state.view === 'tradecraft') await loadTradecraft(true);
    } catch (error) {
      state.mode = previous;
      state.selectedId = null;
      updateModeUI();
      showToast(`Could not switch dataset: ${error.message}`, 'error', 7000);
      try { await loadOverview(false); } catch (fallbackError) { renderFatal(fallbackError); }
      if (state.view === 'tradecraft') loadTradecraft(true);
    }
  }

  async function collectLive() {
    if (state.collectRunning) return;
    const previousMode = state.mode;
    state.collectRunning = true;
    state.selectedId = null;
    state.brief = null;
    state.briefMode = null;
    state.briefError = null;
    state.tradecraft = null;
    state.tradecraftMode = null;
    state.tradecraftError = null;
    state.tcEntityId = null;
    state.tcClaimId = null;
    state.mode = 'live';
    setLayerPanel(false);
    closeDetailRail();
    updateModeUI();
    const workspace = $('#workspace');
    workspace.classList.add('is-busy');
    showToast('Polling wired live feeds. FIRMS is skipped without a key; GDELT may rate-limit shared IPs.', 'info', 7000);
    try {
      const result = await fetchJSON('/api/ingest', { method: 'POST' });
      applyOverview(result.overview, false);
      const summary = result.summary;
      const ok = summary.connectors.filter((connector) => connector.status === 'ok').length;
      const stored = summary.connectors.reduce((sum, connector) => sum + (connector.stored || 0), 0);
      showToast(
        `Live collection finished: ${ok} of ${summary.connectors.length} feeds returned usable data · ${stored} event(s) stored · ${summary.multi_source_alerts} alert(s).`,
        ok ? 'success' : 'warn',
        8000
      );
      if (state.view === 'brief') loadBrief(true);
      if (state.view === 'tradecraft') loadTradecraft(true);
    } catch (error) {
      state.mode = previousMode;
      state.selectedId = null;
      updateModeUI();
      showToast(`Live collection failed: ${error.message}. Showing the ${previousMode} dataset.`, 'error', 8500);
      try { await loadOverview(false); } catch (fallbackError) { renderFatal(fallbackError); }
      if (state.view === 'tradecraft') loadTradecraft(true);
    } finally {
      state.collectRunning = false;
      workspace.classList.remove('is-busy');
      updateModeUI();
    }
  }

  function setView(view) {
    if (!['cop', 'brief', 'tradecraft', 'method'].includes(view)) return;
    state.view = view;
    $$('.view').forEach((section) => section.classList.toggle('is-active', section.id === `view-${view}`));
    $$('.nav-item').forEach((button) => {
      const active = button.dataset.view === view;
      button.classList.toggle('is-active', active);
      if (active) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
    });
    if (view !== 'cop') setLayerPanel(false);
    if (view === 'brief') {
      closeDetailRail();
      if (state.brief && state.brief.mode === state.mode) renderBrief();
      loadBrief();
    } else if (view === 'tradecraft') {
      closeDetailRail();
      if (state.tradecraft && state.tradecraft.mode === state.mode) renderTradecraft();
      loadTradecraft();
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
      if (clock) clock.textContent = new Date().toISOString().slice(11, 19);
    };
    tick();
    setInterval(tick, 1000);
  }

  function bindEvents() {
    $$('[data-view]').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
    $$('.mode-btn').forEach((button) => button.addEventListener('click', () => setMode(button.dataset.mode)));
    $('#collect-btn')?.addEventListener('click', collectLive);

    $('#alert-list')?.addEventListener('click', (event) => {
      const card = event.target.closest('[data-alert-id]');
      if (card) selectAlert(card.dataset.alertId, true);
    });
    $('#signal-list')?.addEventListener('click', (event) => {
      const card = event.target.closest('[data-alert-id]');
      if (card) selectAlert(card.dataset.alertId, true);
    });
    $('#detail-content')?.addEventListener('click', (event) => {
      const action = event.target.closest('[data-action]');
      if (!action) return;
      if (action.dataset.action === 'close-detail') closeDetailRail();
      if (action.dataset.action === 'collect') collectLive();
    });
    $('#brief-layout')?.addEventListener('click', (event) => {
      const printButton = event.target.closest('#print-brief-btn');
      if (printButton) { window.print(); return; }
      const back = event.target.closest('[data-action="back-cop"]');
      if (back) setView('cop');
    });
    $('#tradecraft-inner')?.addEventListener('click', (event) => {
      const retry = event.target.closest('[data-tc-retry]');
      if (retry) { loadTradecraft(true); return; }
      const demo = event.target.closest('[data-tc-demo]');
      if (demo) { setMode('demo'); return; }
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
      if (!state.layerPanelOpen) return;
      const panel = $('#layer-panel');
      const button = $('#layers-btn');
      if (panel && !panel.contains(event.target) && button && !button.contains(event.target)) setLayerPanel(false);
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { setLayerPanel(false); closeDetailRail(); }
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
    state.mode = pickInitialMode();
    updateModeUI();
    initMap();
    bindEvents();
    startClock();
    try {
      await loadOverview(false);
      if (state.view === 'brief') await loadBrief();
    } catch (error) {
      renderFatal(error);
      showToast(`Could not load overview: ${error.message}`, 'error', 8000);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootstrap);
  } else {
    bootstrap();
  }
})();
