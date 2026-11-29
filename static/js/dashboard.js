/* ============================================================
   FlowSense AI — Command Center Dashboard Logic
   Team DevDynamos · Flask backend + Leaflet + Chart.js
   ============================================================ */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  // Public standalone page (/public) renders only Map 2; skip Map 1 / rooms.
  const PUBLIC = document.body && document.body.dataset.page === 'public';

  /* Gaode (AutoNavi) tiles use GCJ-02; backend/OSRM geometry is WGS-84.
     Convert WGS->GCJ when plotting backend coordinates on Map 2 so the red
     accident segment and routes sit exactly on the displayed streets. */
  function _outOfChina(lat, lng) {
    return lat < 0.8293 || lat > 55.8271 || lng < 72.004 || lng > 137.8347;
  }
  function _tLat(x, y) {
    let r = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
    r += (20 * Math.sin(6 * x * Math.PI) + 20 * Math.sin(2 * x * Math.PI)) * 2 / 3;
    r += (20 * Math.sin(y * Math.PI) + 40 * Math.sin(y / 3 * Math.PI)) * 2 / 3;
    r += (160 * Math.sin(y / 12 * Math.PI) + 320 * Math.sin(y * Math.PI / 30)) * 2 / 3;
    return r;
  }
  function _tLng(x, y) {
    let r = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
    r += (20 * Math.sin(6 * x * Math.PI) + 20 * Math.sin(2 * x * Math.PI)) * 2 / 3;
    r += (20 * Math.sin(x * Math.PI) + 40 * Math.sin(x / 3 * Math.PI)) * 2 / 3;
    r += (150 * Math.sin(x / 12 * Math.PI) + 300 * Math.sin(x / 30 * Math.PI)) * 2 / 3;
    return r;
  }
  function wgs2gcj(lat, lng) {
    if (_outOfChina(lat, lng)) return [lat, lng];
    const a = 6378245.0, ee = 0.00669342162296594323;
    let dLat = _tLat(lng - 105.0, lat - 35.0);
    let dLng = _tLng(lng - 105.0, lat - 35.0);
    const radLat = lat / 180.0 * Math.PI;
    let magic = Math.sin(radLat);
    magic = 1 - ee * magic * magic;
    const sqrtMagic = Math.sqrt(magic);
    dLat = (dLat * 180.0) / ((a * (1 - ee)) / (magic * sqrtMagic) * Math.PI);
    dLng = (dLng * 180.0) / (a / sqrtMagic * Math.cos(radLat) * Math.PI);
    return [lat + dLat, lng + dLng];
  }
  function gcj2wgs(lat, lng) {
    if (_outOfChina(lat, lng)) return [lat, lng];
    const g = wgs2gcj(lat, lng);
    return [lat * 2 - g[0], lng * 2 - g[1]];
  }
  function Wp(pts) { return (pts || []).map(p => wgs2gcj(p[0], p[1])); }

  const state = {
    capLat: 31.2304, capLng: 121.4737,
    mapCap: null, mapCity: null, capMarker: null,
    roadLayer: null, incidentLayer: null, unitLayer: null, stationLayer: null,
    unitRouteLayer: null, unitMarkers: {},
    currentIncident: null, drawnIncidentId: null,
    motionChart: null, severity: 'moderate', pickedFile: null,
    pickMode: null, routeStart: null, routeDest: null,
    startMarker: null, endMarker: null, destMarker: null, routeLayer: null,
    driverMarker: null, driverTimer: null,
  };

  /* ---------------------------------------------------------- toast */
  let toastTimer = null;
  function toast(msg, ms = 3200) {
    const t = $('toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), ms);
  }

  /* ---------------------------------------------------------- clock */
  function tickClock() {
    const el = $('clock');
    if (!el) return;
    el.textContent = new Date().toLocaleTimeString('en-GB');
  }
  setInterval(tickClock, 1000); tickClock();

  /* ---------------------------------------------------------- maps */
  function addDarkTiles(map) {
    const container = map.getContainer();
    let chosen = false;
    container.classList.add('map-scifi-carto');

    // Fallback: AutoNavi road tiles inverted + cyan-shifted (fast in CN networks).
    const addGaode = () => {
      if (chosen) return; chosen = true;
      container.classList.remove('map-scifi-carto');
      container.classList.add('map-scifi-gaode');
      L.tileLayer(
        'https://webrd0{s}.is.autonavi.com/appmaptile?lang=en&size=1&scale=1&style=8&x={x}&y={y}&z={z}',
        { subdomains: ['1', '2', '3', '4'], maxZoom: 18, attribution: '© AutoNavi' }
      ).addTo(map);
    };

    // Primary: CARTO Dark Matter (designed dark, futuristic after cyan filter).
    const addCarto = () => {
      if (chosen) return; chosen = true;
      container.classList.add('map-scifi-carto');
      const carto = L.tileLayer(
        'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
        { subdomains: 'abcd', maxZoom: 19, attribution: '© OpenStreetMap © CARTO' }
      );
      let errors = 0, loaded = 0;
      carto.on('tileerror', () => { errors += 1; if (errors >= 6) addGaode(); });
      carto.on('tileload', () => { loaded += 1; });
      carto.addTo(map);
      // Hard safety net: unreachable hosts may fail slowly; switch after 9s.
      setTimeout(() => { if (loaded === 0) addGaode(); }, 9000);
    };

    // Fast reachability probe so the map picks the fastest dark tile source.
    const probe = (url, ms) => new Promise((resolve) => {
      const img = new Image();
      let done = false;
      const finish = (ok) => { if (!done) { done = true; resolve(ok); } };
      img.onload = () => finish(true);
      img.onerror = () => finish(false);
      setTimeout(() => finish(false), ms);
      img.src = url;
    });

    // Gaode first: keyless, fast and reliable in CN networks (inverted sci-fi).
    // CARTO Dark Matter is the overseas fallback.
    const GAODE_PROBE = 'https://webrd01.is.autonavi.com/appmaptile?lang=en&size=1&scale=1&style=8&x=6860&y=3347&z=13';
    const CARTO_PROBE = 'https://a.basemaps.cartocdn.com/dark_all/13/6437/3123.png';
    probe(GAODE_PROBE, 3500).then((ok) => {
      if (ok) { addGaode(); return; }
      probe(CARTO_PROBE, 3500).then((ok2) => { if (ok2) addCarto(); else addGaode(); });
    });
    // Safety net: never leave the map without a tile layer.
    setTimeout(() => { if (!chosen) addGaode(); }, 8000);
  }

  function initMaps() {
    // Map 1 — capture (control-room page only; absent on the public page)
    if (!PUBLIC) {
      state.mapCap = L.map('mapCapture', { zoomControl: true, attributionControl: true })
        .setView([state.capLat, state.capLng], 14);
      addDarkTiles(state.mapCap);
      state.capMarker = L.marker([state.capLat, state.capLng], {
        icon: L.divIcon({ className: '', html: '<div class="cap-marker"></div>', iconSize: [18, 18], iconAnchor: [9, 9] })
      }).addTo(state.mapCap);
      state.mapCap.on('click', (e) => {
        state.capLat = e.latlng.lat; state.capLng = e.latlng.lng;
        state.capMarker.setLatLng(e.latlng);
        updateCapCoords();
      });
      updateCapCoords();
    }

    // Map 2 — city
    state.mapCity = L.map('mapCity', { zoomControl: true }).setView([31.2304, 121.4737], 13);
    addDarkTiles(state.mapCity);
    // Real-time traffic overlay on actual streets (Gaode traffic tiles),
    // kept on a dedicated pane so the dark base filter does not invert it.
    const trafficPane = state.mapCity.createPane('trafficPane');
    trafficPane.style.zIndex = 250;
    trafficPane.style.pointerEvents = 'none';
    state.trafficLayer = L.tileLayer(
      'https://tm.amap.com/trafficengine/mapabc/traffictile?v=1.0&t=1&x={x}&y={y}&z={z}',
      { pane: 'trafficPane', maxZoom: 18, opacity: .95, attribution: '© AutoNavi Live Traffic' }
    ).addTo(state.mapCity);
    state.roadLayer = L.layerGroup().addTo(state.mapCity);
    state.incidentLayer = L.layerGroup().addTo(state.mapCity);
    state.stationLayer = L.layerGroup().addTo(state.mapCity);
    state.unitLayer = L.layerGroup().addTo(state.mapCity);
    state.unitRouteLayer = L.layerGroup().addTo(state.mapCity);
    state.routeLayer = L.layerGroup().addTo(state.mapCity);

    state.mapCity.on('click', (e) => {
      if (state.pickMode) handleMapPick(e.latlng.lat, e.latlng.lng);
    });

    setTimeout(() => { if (state.mapCap) state.mapCap.invalidateSize(); state.mapCity.invalidateSize(); }, 300);
  }

  function updateCapCoords() {
    $('capCoords').textContent = `LAT ${state.capLat.toFixed(5)} · LNG ${state.capLng.toFixed(5)}`;
  }

  /* ---------------------------------------------------------- map 1 controls */
  function initCaptureControls() {
    const dz = $('dropzone'), input = $('fileInput');
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault(); dz.classList.remove('drag');
      if (e.dataTransfer.files && e.dataTransfer.files[0]) {
        input.files = e.dataTransfer.files;
        onFilePicked();
      }
    });
    input.addEventListener('change', onFilePicked);

    $('btnGps').addEventListener('click', () => {
      if (!navigator.geolocation) return toast('Geolocation not supported by this browser.');
      toast('Locating your device…');
      navigator.geolocation.getCurrentPosition((pos) => {
        state.capLat = pos.coords.latitude; state.capLng = pos.coords.longitude;
        state.capMarker.setLatLng([state.capLat, state.capLng]);
        state.mapCap.setView([state.capLat, state.capLng], 15);
        updateCapCoords();
        toast('GPS position pinned.');
      }, () => toast('GPS permission denied — click the map to pin manually.'), { timeout: 8000 });
    });

    $('btnAnalyze').addEventListener('click', analyzeVideo);
    $('btnSimulate').addEventListener('click', simulateIncident);
  }

  function onFilePicked() {
    const f = $('fileInput').files[0];
    if (!f) return;
    state.pickedFile = f;
    $('fileLabel').textContent = `Selected: ${f.name} (${(f.size / 1048576).toFixed(1)} MB)`;
  }

  async function analyzeVideo() {
    if (!state.pickedFile) return toast('Please choose a CCTV / webcam video clip first.');
    return analyzeFile(state.pickedFile);
  }

  async function analyzeFile(file) {
    const btn = $('btnAnalyze');
    btn.disabled = true; const old = btn.innerHTML; btn.innerHTML = '⏳ Analyzing frames…';
    try {
      const fd = new FormData();
      fd.append('video', file);
      fd.append('lat', state.capLat);
      fd.append('lng', state.capLng);
      const res = await fetch('/api/analyze', { method: 'POST', body: fd });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || 'Analysis failed');
      if (data.accident === false || !data.incident) {
        renderNoAccident(data.analysis || {});
        state.currentIncident = null;
        toast('No accident detected — clip appears normal. No incident created.', 4500);
        pollState();
        return;
      }
      renderAnalysis(data.incident);
      state.currentIncident = data.incident;
      toast(`Accident detected · confidence ${(data.incident.analysis.confidence * 100).toFixed(0)}% · incident ${data.incident.id}`);
      pollState();
    } catch (err) {
      toast('Analysis error: ' + err.message, 5000);
    } finally {
      btn.disabled = false; btn.innerHTML = old;
    }
  }

  async function simulateIncident() {
    const btn = $('btnSimulate');
    btn.disabled = true;
    try {
      const res = await fetch('/api/incident/simulate', { method: 'POST' });
      const data = await res.json();
      if (!data.ok) throw new Error('simulate failed');
      renderAnalysis(data.incident);
      state.currentIncident = data.incident;
      toast('Demo accident incident generated — watch Map 2 and the rooms.');
      pollState();
    } catch (err) {
      toast('Simulation error: ' + err.message);
    } finally { btn.disabled = false; }
  }

  /* ---------------------------------------------------------- analysis render */
  function renderAnalysis(inc) {
    const a = inc.analysis;
    $('analysisBox').hidden = false;
    const verdict = $('anVerdict');
    verdict.hidden = true; verdict.className = 'an-verdict'; verdict.innerHTML = '';
    const pct = Math.round((a.confidence || 0) * 100);
    $('anGauge').style.setProperty('--p', pct);
    $('anScore').textContent = pct + '%';
    $('anSeverity').textContent = (a.severity || '—').toUpperCase();
    $('anVehicles').textContent = a.vehicle_count != null ? a.vehicle_count + ' vehicles' : '—';
    $('anMotion').textContent = a.peak_motion != null ? a.peak_motion.toFixed(2) : '—';
    $('anImpact').textContent = a.impact_time_s != null ? a.impact_time_s + ' s' : '—';
    $('anEngine').textContent = a.engine || '—';

    const grid = $('evidenceGrid');
    grid.innerHTML = '';
    (a.evidence || []).forEach((src) => {
      const img = document.createElement('img');
      img.src = src; img.alt = 'evidence frame';
      grid.appendChild(img);
    });

    renderMotionChart(a);

    // sync severity segmented control
    state.severity = inc.severity || 'moderate';
    document.querySelectorAll('#severitySeg button').forEach(b =>
      b.classList.toggle('active', b.dataset.sev === state.severity));
  }

  function renderMotionChart(a) {
    if (state.motionChart) state.motionChart.destroy();
    const ctx = $('motionChart').getContext('2d');
    state.motionChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: (a.series || []).map((_, i) => i),
        datasets: [{
          label: 'Motion energy', data: a.series || [],
          borderColor: '#38e1ff', backgroundColor: 'rgba(56,225,255,.15)',
          fill: true, tension: .35, pointRadius: 0, borderWidth: 2,
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { display: false },
          y: {
            min: 0, max: 1,
            grid: { color: 'rgba(142,166,200,.12)' },
            ticks: { color: '#8ea6c8', font: { size: 10 } }
          }
        }
      }
    });
  }

  function renderNoAccident(a) {
    $('analysisBox').hidden = false;
    const verdict = $('anVerdict');
    verdict.hidden = false;
    verdict.className = 'an-verdict ok';
    verdict.innerHTML = '✅ <span><b>No accident detected.</b> The clip appears to show normal traffic — no incident, map alert or emergency room was created.</span>';
    const pct = Math.round((a.confidence || 0) * 100);
    $('anGauge').style.setProperty('--p', pct);
    $('anScore').textContent = pct + '%';
    $('anSeverity').textContent = 'NO ACCIDENT';
    $('anVehicles').textContent = a.vehicle_count != null ? a.vehicle_count + ' vehicles' : '—';
    $('anMotion').textContent = a.peak_motion != null ? a.peak_motion.toFixed(2) : '—';
    $('anImpact').textContent = '—';
    $('anEngine').textContent = a.engine || '—';
    $('evidenceGrid').innerHTML = '';
    renderMotionChart(a);
  }

  /* ---------------------------------------------------------- map 2 drawing */
  const ROAD_STYLE = {
    free:     { core: '#35e89b', glow: 'rgba(53,232,155,.42)',  halo: 'rgba(53,232,155,.10)',  w: 2.4 },
    moderate: { core: '#ffc24b', glow: 'rgba(255,194,75,.40)',   halo: 'rgba(255,194,75,.11)',  w: 2.4 },
    heavy:    { core: '#ff5470', glow: 'rgba(255,84,112,.46)',   halo: 'rgba(255,84,112,.14)',  w: 2.7 },
    blocked:  { core: '#ff2e63', glow: 'rgba(255,46,99,.60)',    halo: 'rgba(255,46,99,.24)',   w: 3.2 },
  };

  function drawRoads(roads) {
    state.roadLayer.clearLayers();
    roads.forEach(r => {
      const st = ROAD_STYLE[r.level] || ROAD_STYLE.free;
      const blocked = r.blocked || r.level === 'blocked';
      // wide soft outer glow
      L.polyline(r.points, {
        color: st.halo, weight: blocked ? 10 : 8, opacity: 1,
        lineCap: 'round', lineJoin: 'round',
      }).addTo(state.roadLayer);
      // mid glow tube
      L.polyline(r.points, {
        color: st.glow, weight: blocked ? 5 : 4, opacity: .45,
        lineCap: 'round', lineJoin: 'round',
      }).addTo(state.roadLayer);
      // bright smooth core
      const core = L.polyline(r.points, {
        color: st.core, weight: blocked ? 3.2 : st.w, opacity: .98,
        lineCap: 'round', lineJoin: 'round',
        dashArray: blocked ? '14 10' : null,
        className: blocked ? 'road-blocked-anim' : 'road-core',
      });
      core.bindTooltip(`${r.name} · ${r.speed_kmh} km/h · ${(r.level || 'free').toUpperCase()}`, { direction: 'top' });
      core.addTo(state.roadLayer);
      // travelling light pulse = live traffic flow
      if (!blocked) {
        L.polyline(r.points, {
          color: '#ffffff', weight: 1.7, opacity: .34,
          dashArray: '1 30', className: 'road-flow',
          lineCap: 'round', lineJoin: 'round',
        }).addTo(state.roadLayer);
      }
    });
  }

  function unitIcon(kind) {
    const emoji = kind === 'ambulance' ? '🚑' : '🚓';
    const color = kind === 'ambulance' ? '#38e1ff' : '#9b6bff';
    return L.divIcon({ className: '', html: `<div class="unit-marker" style="color:${color}">${emoji}</div>`, iconSize: [30, 30], iconAnchor: [15, 15] });
  }

  function drawIncidentOnMap(inc) {
    state.incidentLayer.clearLayers();
    state.stationLayer.clearLayers();

    // Gaode tiles are GCJ-02; backend geometry is WGS-84 → convert for display.
    const il = wgs2gcj(inc.lat, inc.lng);
    // Trace the REAL accident street in red — same visual language as the
    // yellow congestion lines on the live traffic tiles.
    const roadGeom = Array.isArray(inc.road_geometry) ? Wp(inc.road_geometry) : null;
    if (roadGeom && roadGeom.length > 1) {
      L.polyline(roadGeom, {
        color: '#ff2e63', weight: 20, opacity: .18, lineCap: 'round', lineJoin: 'round',
        className: 'accident-road-glow',
      }).addTo(state.incidentLayer);
      L.polyline(roadGeom, {
        color: '#ff2e63', weight: 7.5, opacity: .98, lineCap: 'round', lineJoin: 'round',
        className: 'accident-road-line',
      }).addTo(state.incidentLayer)
        .bindTooltip(`<b>Accident segment</b><br>${inc.road_name ? inc.road_name + ' · ' : ''}red line = affected road`);
      const mid = roadGeom[Math.floor(roadGeom.length / 2)];
      L.marker(mid, {
        icon: L.divIcon({ className: '', html: '<div class="accident-road-tag">⚠ ACCIDENT ROAD</div>', iconSize: [164, 24], iconAnchor: [82, 26] }),
        interactive: false,
      }).addTo(state.incidentLayer);
    } else {
      // Fallback zone circle when real road geometry could not be resolved.
      L.circle([il[0], il[1]], {
        radius: 210, color: '#ff2e63', weight: 2.5, opacity: .95,
        fillColor: '#ff2e63', fillOpacity: .13, className: 'accident-zone',
      }).addTo(state.incidentLayer);
    }
    // Closed real-road block perimeter around the accident (the full red block).
    const blockGeom = Array.isArray(inc.block_geometry) ? Wp(inc.block_geometry) : null;
    if (blockGeom && blockGeom.length >= 4) {
      L.polygon(blockGeom, {
        color: '#ff2e63', weight: 18, opacity: .14, fill: false, lineJoin: 'round',
        className: 'accident-block-glow',
      }).addTo(state.incidentLayer);
      L.polygon(blockGeom, {
        color: '#ff2e63', weight: 5, opacity: .95, fillColor: '#ff2e63', fillOpacity: .10,
        lineJoin: 'round', className: 'accident-block',
      }).addTo(state.incidentLayer)
        .bindTooltip('<b>Accident road block</b><br>Closed affected block · red perimeter');
    }
    L.marker([il[0], il[1]], {
      icon: L.divIcon({ className: '', html: '<div class="radar-sweep radar-red"></div>', iconSize: [84, 84], iconAnchor: [42, 42] }),
      interactive: false
    }).addTo(state.incidentLayer);
    L.marker([il[0], il[1]], {
      icon: L.divIcon({ className: '', html: '<div class="pulse-marker"><div class="pm-dot"></div></div>', iconSize: [22, 22], iconAnchor: [11, 11] })
    }).addTo(state.incidentLayer).bindPopup(`<b>${inc.id}</b><br>Accident zone · ${inc.severity}`);

    // stations (backend offsets are WGS-84 → convert to Gaode datum)
    const h0 = wgs2gcj(inc.lat + 0.0062, inc.lng + 0.0058);
    const p0 = wgs2gcj(inc.lat - 0.0074, inc.lng + 0.0046);
    const hLat = h0[0], hLng = h0[1], pLat = p0[0], pLng = p0[1];
    L.marker([hLat, hLng], { icon: L.divIcon({ className: '', html: '<div class="station-marker">🏥</div>', iconSize: [26, 26], iconAnchor: [13, 13] }) })
      .addTo(state.stationLayer).bindTooltip('City General Trauma Center');
    L.marker([pLat, pLng], { icon: L.divIcon({ className: '', html: '<div class="station-marker">🚓</div>', iconSize: [26, 26], iconAnchor: [13, 13] }) })
      .addTo(state.stationLayer).bindTooltip('Central Police Precinct');

    // Focus on the full red block when available, else the traced street,
    // else the whole response scene (hospital/police).
    let bounds;
    if (blockGeom && blockGeom.length >= 4) {
      bounds = [[il[0], il[1]], ...blockGeom];
    } else if (roadGeom) {
      bounds = [[il[0], il[1]], ...roadGeom];
    } else {
      bounds = [[il[0], il[1]], [hLat, hLng], [pLat, pLng]];
    }
    state.mapCity.fitBounds(L.latLngBounds(bounds), { padding: [70, 70], maxZoom: 15 });
  }

  function updateUnits(units) {
    const seen = {};
    units.forEach(u => {
      seen[u.id] = true;
      const up = wgs2gcj(u.lat, u.lng);
      if (state.unitMarkers[u.id]) {
        state.unitMarkers[u.id].setLatLng(up);
      } else {
        state.unitMarkers[u.id] = L.marker(up, { icon: unitIcon(u.kind) })
          .addTo(state.unitLayer).bindTooltip(`${u.id} · ${u.label} · ${u.status}`);
      }
    });
    Object.keys(state.unitMarkers).forEach(id => {
      if (!seen[id]) { state.unitLayer.removeLayer(state.unitMarkers[id]); delete state.unitMarkers[id]; }
    });

    // glowing movement paths for units currently en route / transporting
    state.unitRouteLayer.clearLayers();
    units.forEach(u => {
      if ((u.status === 'enroute' || u.status === 'transport') && u.route && u.route.length > 1) {
        const col = u.kind === 'ambulance' ? '#38e1ff' : '#9b6bff';
        const ur = Wp(u.route);
        L.polyline(ur, { color: col, weight: 9, opacity: .16, lineCap: 'round', lineJoin: 'round' })
          .addTo(state.unitRouteLayer);
        L.polyline(ur, {
          color: col, weight: 2.8, opacity: .95, dashArray: '10 8',
          className: 'unit-route-anim', lineCap: 'round',
        }).addTo(state.unitRouteLayer);
      }
    });
  }

  /* ---------------------------------------------------------- rooms */
  function fmtETA(sec) {
    if (sec == null || sec <= 0) return '00:00';
    const m = Math.floor(sec / 60), s = Math.floor(sec % 60);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function renderRoomMedia(prefix, inc) {
    const img = $(prefix + 'Evidence');
    const vid = $(prefix + 'Video');
    const a = (inc && inc.analysis) || {};
    const frame = a.accident_frame || (a.evidence && a.evidence[0]) || null;
    const t = (a.accident_time_s != null ? a.accident_time_s : a.impact_time_s) || 0;

    // Clear detected accident-moment still.
    if (frame) { img.src = frame; img.hidden = false; img.alt = 'Detected accident moment'; }
    else { img.removeAttribute('src'); img.hidden = true; }

    // Playable source clip, poster = accident frame, opens at the impact time.
    if (inc && inc.video_url) {
      vid.src = inc.video_url;
      if (frame) vid.poster = frame; else vid.removeAttribute('poster');
      vid.hidden = false;
      vid.dataset.seeked = '0';
      const seek = () => { try { vid.currentTime = Math.max(0, t); } catch (e) { /* metadata not ready */ } };
      vid.onloadedmetadata = seek;
      vid.onplay = () => { if (vid.dataset.seeked === '0') { vid.dataset.seeked = '1'; seek(); } };
    } else {
      vid.removeAttribute('src');
      vid.hidden = true;
    }
  }

  function renderRooms(inc, units) {
    // HOSPITAL
    if (!inc) {
      $('hospEmpty').hidden = false; $('hospBody').hidden = true;
      $('hospStatusPill').textContent = 'AWAITING FOOTAGE'; $('hospStatusPill').className = 'room-pill';
    } else {
      $('hospEmpty').hidden = true; $('hospBody').hidden = false;
      $('hospId').textContent = inc.id;
      $('hospLoc').textContent = `${inc.lat.toFixed(4)}, ${inc.lng.toFixed(4)}`;
      $('hospTime').textContent = inc.time;
      renderRoomMedia('hosp', inc);
      const pill = $('hospStatusPill');
      if (inc.hospital && inc.hospital.verified) {
        pill.textContent = inc.ambulance_id ? 'VERIFIED · DISPATCHED' : 'VERIFIED · STAND BY';
        pill.className = 'room-pill ' + (inc.ambulance_id ? 'live' : 'busy');
      } else {
        pill.textContent = 'AWAITING VERIFICATION'; pill.className = 'room-pill busy';
      }
      state.severity = inc.severity || 'moderate';
      document.querySelectorAll('#severitySeg button').forEach(b =>
        b.classList.toggle('active', b.dataset.sev === state.severity));
    }

    // AMBULANCE
    const amb = inc && inc.ambulance_id ? units.find(u => u.id === inc.ambulance_id) : null;
    if (!amb) {
      $('ambEmpty').hidden = false; $('ambBody').hidden = true;
      $('ambStatusPill').textContent = 'STANDBY'; $('ambStatusPill').className = 'room-pill';
    } else {
      $('ambEmpty').hidden = true; $('ambBody').hidden = false;
      $('ambUnit').textContent = amb.id;
      const toHospital = amb.status === 'transport' || amb.status === 'at_hospital';
      $('ambDest').textContent = toHospital
        ? 'City General Trauma Center'
        : `${inc.lat.toFixed(4)}, ${inc.lng.toFixed(4)}`;
      const etaEl = $('ambEta');
      const moving = amb.status === 'enroute' || amb.status === 'transport';
      if (moving) { etaEl.textContent = fmtETA(amb.eta_s); etaEl.classList.remove('arrived'); }
      else if (amb.status === 'at_hospital') { etaEl.textContent = 'AT HOSPITAL'; etaEl.classList.add('arrived'); }
      else if (amb.status === 'resolved') { etaEl.textContent = 'DONE'; etaEl.classList.add('arrived'); }
      else { etaEl.textContent = 'ARRIVED'; etaEl.classList.add('arrived'); }
      const etaLabel = $('ambEtaLabel');
      if (etaLabel) etaLabel.textContent = toHospital ? 'ETA to hospital' : 'ETA to scene';
      const C = 326.7;
      $('ambEtaRing').style.strokeDashoffset = C * (1 - (moving ? (amb.progress || 0) : 1));
      const pill = $('ambStatusPill');
      const pillText = {
        enroute: 'EN ROUTE', onscene: 'ON SCENE', transport: 'TO HOSPITAL',
        at_hospital: 'AT HOSPITAL', resolved: 'RESOLVED',
      }[amb.status] || amb.status.toUpperCase();
      pill.textContent = pillText;
      pill.className = 'room-pill ' + (moving ? 'busy' : 'live');
      const order = ['enroute', 'onscene', 'transport', 'resolved'];
      let idx = order.indexOf(amb.status);
      if (amb.status === 'at_hospital') idx = 2;
      document.querySelectorAll('#ambSteps .step').forEach((el, i) => {
        el.classList.toggle('active', i === idx && moving);
        el.classList.toggle('done', i < idx || amb.status === 'resolved' || amb.status === 'at_hospital');
      });
    }

    // POLICE — verification decision, stand-by, or dispatched operations
    const pol = inc && inc.police_id ? units.find(u => u.id === inc.police_id) : null;
    const polState = inc && inc.police ? inc.police.status : 'awaiting';
    if (!inc) {
      $('polEmpty').hidden = false; $('polBody').hidden = true;
      $('polStatusPill').textContent = 'AWAITING FOOTAGE'; $('polStatusPill').className = 'room-pill';
    } else {
      $('polEmpty').hidden = true; $('polBody').hidden = false;
      $('polId').textContent = inc.id;

      renderRoomMedia('pol', inc);

      const decisionBox = $('polDecisionBox'), standbyBox = $('polStandbyBox'), ops = $('polOps');
      const pill = $('polStatusPill');
      if (pol) {
        decisionBox.hidden = true; standbyBox.hidden = true; ops.hidden = false;
        $('polEta').textContent = `P-07 ETA ${pol.status === 'enroute' ? fmtETA(pol.eta_s) : 'ON SCENE'}`;
        $('closureSwitch').checked = !!inc.closed;
        $('greenSwitch').checked = !!inc.green_wave;
        $('polNotified').textContent = (inc.notified || 0).toLocaleString();
        $('polRerouted').textContent = (inc.rerouted || 0).toLocaleString();
        pill.textContent = inc.closed ? 'ROAD CLOSED · P-07' : 'PATROL ACTIVE · P-07';
        pill.className = 'room-pill ' + (inc.closed ? 'busy' : 'live');
      } else if (polState === 'standby') {
        decisionBox.hidden = true; ops.hidden = true; standbyBox.hidden = false;
        $('polEta').textContent = 'P-07 STANDING BY';
        pill.textContent = 'STAND BY · NO UNIT'; pill.className = 'room-pill busy';
      } else {
        decisionBox.hidden = false; standbyBox.hidden = true; ops.hidden = true;
        $('polEta').textContent = 'P-07 ETA --:--';
        pill.textContent = 'AWAITING VERIFICATION'; pill.className = 'room-pill busy';
      }
    }
  }

  /* ---------------------------------------------------------- advisory + feed */
  function renderAdvisory(inc) {
    if (!inc) { $('advEmpty').hidden = false; $('advBody').hidden = true; return; }
    $('advEmpty').hidden = true; $('advBody').hidden = false;
    $('advBlocked').textContent = (inc.detour && inc.detour.blocked_road_id) || 'Nearest segment';
    const list = $('advList'); list.innerHTML = '';
    (inc.detour ? inc.detour.alternatives : []).forEach(alt => {
      const div = document.createElement('div');
      div.className = 'adv-item';
      div.innerHTML = `<span class="ai-name">🛣️ ${alt.name}</span>
        <span class="ai-meta">${alt.distance_km} km · ${alt.eta_min} min</span>
        <span class="ai-save">−${alt.saved_min} min</span>`;
      list.appendChild(div);
    });
    $('advNotified').textContent = (inc.notified || 0).toLocaleString();
    $('advRerouted').textContent = (inc.rerouted || 0).toLocaleString();
  }

  function renderFeed(feed) {
    const box = $('feedList'); box.innerHTML = '';
    feed.forEach(f => {
      const item = document.createElement('div');
      item.className = 'feed-item kind-' + (f.kind || 'system');
      item.innerHTML = `<span class="feed-time">${f.time}</span><span class="feed-text">${f.text}</span>`;
      box.appendChild(item);
    });
  }

  /* ---------------------------------------------------------- polling */
  async function pollState() {
    try {
      const res = await fetch('/api/state');
      const d = await res.json();
      if (!d.ok) return;
      $('kpiActive').textContent = d.stats.active_incidents;
      $('kpiAlerts').textContent = d.stats.alerts_dispatched;
      $('kpiVehicles').textContent = d.stats.vehicles_tracked.toLocaleString();
      $('kpiSpeed').textContent = d.stats.avg_speed_kmh;
      renderFeed(d.feed);
      updateUnits(d.units || []);

      const inc = d.incidents && d.incidents[0];
      if (inc) {
        state.currentIncident = inc;
        if (state.drawnIncidentId !== inc.id) {
          // real Gaode traffic tiles show the roads; do not draw synthetic
          // incident roads over the map (they looked like random lines).
          drawIncidentOnMap(inc);
          state.drawnIncidentId = inc.id;
        }
        renderRooms(inc, d.units || []);
        renderAdvisory(inc);
      } else {
        renderRooms(null, []);
        renderAdvisory(null);
      }
    } catch (e) {
      $('engineText').textContent = 'Backend offline — start python app.py';
    }
  }

  /* ---------------------------------------------------------- public poller */
  // Public /public page: Map 2 only — no KPI strip, rooms or Map 1.
  async function pollPublic() {
    try {
      const res = await fetch('/api/state');
      const d = await res.json();
      if (!d.ok) return;
      renderFeed(d.feed || []);
      updateUnits(d.units || []);
      const inc = d.incidents && d.incidents[0];
      if (inc) {
        state.currentIncident = inc;
        if (state.drawnIncidentId !== inc.id) { drawIncidentOnMap(inc); state.drawnIncidentId = inc.id; }
        renderAdvisory(inc);
      } else {
        state.currentIncident = null;
        renderAdvisory(null);
      }
    } catch (e) { /* backend offline — map tiles still render */ }
  }

  /* ---------------------------------------------------------- room actions */
  function initRoomActions() {
    document.querySelectorAll('#severitySeg button').forEach(b => {
      b.addEventListener('click', () => {
        state.severity = b.dataset.sev;
        document.querySelectorAll('#severitySeg button').forEach(x => x.classList.toggle('active', x === b));
      });
    });

    $('btnVerify').addEventListener('click', async () => {
      const inc = state.currentIncident; if (!inc) return toast('No active incident.');
      const btn = $('btnVerify'); btn.disabled = true; btn.textContent = '⏳ Verifying & dispatching…';
      try {
        const res = await fetch(`/api/incident/${inc.id}/verify`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ severity: state.severity, notes: $('hospNotes').value, dispatch: true })
        });
        const d = await res.json();
        if (!d.ok) throw new Error(d.error);
        toast('Hospital verified · ambulance A-14 dispatched. Police stays on standby until the Police room verifies.');
        pollState();
      } catch (e) { toast('Dispatch failed: ' + e.message); }
      finally { btn.disabled = false; btn.innerHTML = '✅ Verify Footage &amp; Send Help'; }
    });

    $('btnStandby').addEventListener('click', async () => {
      const inc = state.currentIncident; if (!inc) return;
      const res = await fetch(`/api/incident/${inc.id}/verify`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ severity: state.severity, notes: $('hospNotes').value, dispatch: false })
      });
      const d = await res.json();
      if (d.ok) toast('Hospital reviewed footage — stand by, no ambulance dispatched.');
      pollState();
    });

    const polVerify = async (dispatch) => {
      const inc = state.currentIncident; if (!inc) return toast('No active incident.');
      const btn = dispatch ? $('btnPolVerify') : $('btnPolStandby');
      const oldHtml = btn.innerHTML; btn.disabled = true;
      btn.textContent = dispatch ? '⏳ Verifying & dispatching…' : '⏳ Standing by…';
      try {
        const res = await fetch(`/api/incident/${inc.id}/police/verify`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ notes: $('polNotes').value, dispatch })
        });
        const d = await res.json();
        if (!d.ok) throw new Error(d.error);
        toast(dispatch
          ? 'Police verified · P-07 dispatched, road closure initiated.'
          : 'Police Station standing by — no patrol unit dispatched.');
        pollState();
      } catch (e) { toast('Police action failed: ' + e.message); }
      finally { btn.disabled = false; btn.innerHTML = oldHtml; }
    };
    $('btnPolVerify').addEventListener('click', () => polVerify(true));
    $('btnPolStandby').addEventListener('click', () => polVerify(false));
    $('btnPolDispatchLater').addEventListener('click', () => polVerify(true));

    const amb = (status, msg) => async () => {
      const inc = state.currentIncident; if (!inc) return;
      const res = await fetch(`/api/incident/${inc.id}/ambulance`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status })
      });
      const d = await res.json();
      if (d.ok) { toast(msg); pollState(); } else toast(d.error || 'Action failed');
    };
    $('btnAmbScene').addEventListener('click', amb('onscene', 'Ambulance arrived on scene.'));
    $('btnAmbTransport').addEventListener('click', amb('transport', 'Patient transport started.'));
    $('btnAmbResolve').addEventListener('click', amb('resolved', 'Incident resolved · road reopened.'));

    $('closureSwitch').addEventListener('change', async (e) => {
      const inc = state.currentIncident; if (!inc) return;
      await fetch(`/api/incident/${inc.id}/police`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ closed: e.target.checked })
      });
      toast(e.target.checked ? 'Road closure activated.' : 'Road reopened.'); pollState();
    });
    $('greenSwitch').addEventListener('change', async (e) => {
      const inc = state.currentIncident; if (!inc) return;
      await fetch(`/api/incident/${inc.id}/police`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ green: e.target.checked })
      });
      toast(e.target.checked ? 'Green-wave corridor active.' : 'Green-wave off.'); pollState();
    });

    const broadcast = async () => {
      const inc = state.currentIncident; if (!inc) return toast('No active incident.');
      const res = await fetch(`/api/incident/${inc.id}/broadcast`, { method: 'POST' });
      const d = await res.json();
      if (d.ok) { toast('Driver advisory broadcast pushed.'); pollState(); }
    };
    $('btnBroadcast').addEventListener('click', broadcast);
    $('btnPoliceBroadcast').addEventListener('click', broadcast);
  }

  /* ---------------------------------------------------------- bundled samples */
  async function loadSamples() {
    const row = $('sampleRow');
    try {
      const res = await fetch('/api/test-videos');
      const d = await res.json();
      row.innerHTML = '';
      if (!d.videos || !d.videos.length) {
        row.innerHTML = '<span class="muted">No clips in the test_videos folder yet.</span>';
        return;
      }
      d.videos.forEach((v) => {
        const b = document.createElement('button');
        b.className = 'sample-btn'; b.type = 'button';
        b.textContent = `▶ ${v.name} · ${v.size_mb} MB`;
        b.addEventListener('click', () => loadSampleClip(v.name, b));
        row.appendChild(b);
      });
    } catch (e) {
      row.innerHTML = '<span class="muted">Sample clip list unavailable.</span>';
    }
  }

  async function loadSampleClip(name, btn) {
    if (btn) btn.disabled = true;
    toast('Loading bundled clip “' + name + '”…');
    try {
      const res = await fetch(`/test-videos/${encodeURIComponent(name)}`);
      if (!res.ok) throw new Error('clip download failed');
      const blob = await res.blob();
      const file = new File([blob], name, { type: blob.type || 'video/mp4' });
      await analyzeFile(file);
    } catch (e) {
      toast('Could not load sample clip: ' + e.message, 4500);
      if (btn) btn.disabled = false;
    }
  }

  /* ---------------------------------------------------------- destination routing */
  function initRouteControls() {
    $('btnPickStart').addEventListener('click', () => setPickMode('start'));
    $('btnPickDest').addEventListener('click', () => setPickMode('dest'));
    $('btnUseIncident').addEventListener('click', useIncidentAsStart);
    $('btnClearRoute').addEventListener('click', clearRoute);
  }

  function setPickMode(mode) {
    state.pickMode = state.pickMode === mode ? null : mode;
    const active = state.pickMode;
    $('btnPickStart').classList.toggle('btn-pick-active', active === 'start');
    $('btnPickDest').classList.toggle('btn-pick-active', active === 'dest');
    $('mapCity').classList.toggle('picking', !!active);
    if (active === 'start') {
      $('routeHint').innerHTML = 'Click Map 2 to place the <b>START</b> point (origin).';
    } else if (active === 'dest') {
      $('routeHint').innerHTML = 'Click Map 2 to place the <b>DESTINATION</b> — the safest route is computed automatically.';
    } else {
      $('routeHint').textContent = 'Pick Start then Destination on Map 2 — the safest route avoids the accident and busy roads.';
    }
  }

  function pinIcon(kind) {
    const emoji = kind === 'start' ? '📍' : '🎯';
    return L.divIcon({
      className: '',
      html: `<div class="pin pin-${kind}"><span>${emoji}</span><i class="pin-ring"></i></div>`,
      iconSize: [34, 34], iconAnchor: [17, 17],
    });
  }

  function handleMapPick(lat, lng) {
    if (state.pickMode === 'start') {
      setRouteStart(lat, lng);
      setPickMode('dest');
      toast('Start pinned — now click the destination.');
    } else if (state.pickMode === 'dest') {
      setRouteDest(lat, lng);
      setPickMode(null);
    }
  }

  function setRouteStart(lat, lng) {
    // lat/lng here are map (GCJ-02) click coordinates; the backend uses WGS-84.
    const w = gcj2wgs(lat, lng);
    state.routeStart = { lat: w[0], lng: w[1], gcjLat: lat, gcjLng: lng };
    if (state.startMarker) state.routeLayer.removeLayer(state.startMarker);
    state.startMarker = L.marker([lat, lng], { icon: pinIcon('start'), zIndexOffset: 900 }).addTo(state.routeLayer);
    $('routeFrom').textContent = `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
    if (state.routeDest) computeRoute();
  }

  function setRouteDest(lat, lng) {
    const w = gcj2wgs(lat, lng);
    state.routeDest = { lat: w[0], lng: w[1], gcjLat: lat, gcjLng: lng };
    if (state.endMarker) state.routeLayer.removeLayer(state.endMarker);
    state.endMarker = L.marker([lat, lng], { icon: pinIcon('end'), zIndexOffset: 900 }).addTo(state.routeLayer);
    $('routeTo').textContent = `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
    if (state.routeStart) {
      computeRoute();
    } else {
      toast('Destination pinned — now click “Set Start” and pick the origin.');
    }
  }

  function useIncidentAsStart() {
    const inc = state.currentIncident;
    if (inc) {
      const g = wgs2gcj(inc.lat, inc.lng);
      setRouteStart(g[0], g[1]);
    } else {
      setRouteStart(state.capLat, state.capLng);
    }
    setPickMode('dest');
    toast(inc ? 'Start set to the accident scene — pick a destination.' : 'Start set to the Map 1 pin — pick a destination.');
  }

  async function computeRoute() {
    if (!state.routeStart || !state.routeDest) return;
    toast('Computing safest route…');
    try {
      const body = {
        start_lat: state.routeStart.lat, start_lng: state.routeStart.lng,
        dest_lat: state.routeDest.lat, dest_lng: state.routeDest.lng,
      };
      if (state.currentIncident) body.incident_id = state.currentIncident.id;
      const res = await fetch('/api/route', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      const d = await res.json();
      if (!d.ok) throw new Error(d.error || 'route failed');
      drawRoute(d.route);
    } catch (e) {
      toast('Route failed: ' + e.message, 4500);
    }
  }

  function clearRoute() {
    state.routeLayer.clearLayers();
    state.routeStart = null; state.routeDest = null;
    state.startMarker = null; state.endMarker = null; state.destMarker = null;
    if (state.driverTimer) { clearInterval(state.driverTimer); state.driverTimer = null; }
    state.driverMarker = null;
    $('routeInfo').hidden = true;
    $('routeFrom').textContent = '—';
    $('routeTo').textContent = '—';
    setPickMode(null);
  }

  function pointAlong(pts, frac) {
    if (!pts || !pts.length) return null;
    if (pts.length < 2) return pts[0];
    const segLens = [];
    let total = 0;
    for (let i = 0; i < pts.length - 1; i++) {
      const d = haversineJs(pts[i], pts[i + 1]);
      segLens.push(d); total += d;
    }
    let target = frac * total, walked = 0;
    for (let i = 0; i < segLens.length; i++) {
      if (walked + segLens[i] >= target) {
        const t = segLens[i] === 0 ? 0 : (target - walked) / segLens[i];
        return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t,
                pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t];
      }
      walked += segLens[i];
    }
    return pts[pts.length - 1];
  }

  function haversineJs(a, b) {
    const R = 6371000, toRad = (x) => x * Math.PI / 180;
    const dLat = toRad(b[0] - a[0]), dLng = toRad(b[1] - a[1]);
    const la1 = toRad(a[0]), la2 = toRad(b[0]);
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dLng / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(h));
  }

  function drawRoute(r) {
    state.routeLayer.clearLayers();
    if (state.driverTimer) { clearInterval(state.driverTimer); state.driverTimer = null; }
    const pts = Wp(r.route);
    // re-add endpoint pins (clearLayers removed them); pins live in GCJ map coords
    if (state.routeStart) {
      const sp = state.routeStart.gcjLat != null
        ? [state.routeStart.gcjLat, state.routeStart.gcjLng]
        : wgs2gcj(state.routeStart.lat, state.routeStart.lng);
      state.startMarker = L.marker(sp, { icon: pinIcon('start'), zIndexOffset: 900 }).addTo(state.routeLayer);
    }
    if (state.routeDest) {
      const dp = state.routeDest.gcjLat != null
        ? [state.routeDest.gcjLat, state.routeDest.gcjLng]
        : wgs2gcj(state.routeDest.lat, state.routeDest.lng);
      state.endMarker = L.marker(dp, { icon: pinIcon('end'), zIndexOffset: 900 }).addTo(state.routeLayer);
    }
    // outer glow + mid halo + bright flowing dashed core (holographic corridor)
    L.polyline(pts, { color: 'rgba(56,225,255,.13)', weight: 13, opacity: 1, lineCap: 'round', lineJoin: 'round' }).addTo(state.routeLayer);
    L.polyline(pts, { color: 'rgba(56,225,255,.30)', weight: 7, opacity: 1, lineCap: 'round', lineJoin: 'round' }).addTo(state.routeLayer);
    L.polyline(pts, {
      color: '#a8f7ff', weight: 3.4, opacity: .98, dashArray: '18 12',
      className: 'route-anim', lineCap: 'round', lineJoin: 'round',
    }).addTo(state.routeLayer);
    // a driver marker travels the recommended route (another driver rerouted)
    const driver = L.marker(pts[0], {
      icon: L.divIcon({ className: '', html: '<div class="driver-marker">🚗</div>', iconSize: [24, 24], iconAnchor: [12, 12] })
    }).addTo(state.routeLayer);
    state.driverMarker = driver;
    let prog = 0;
    state.driverTimer = setInterval(() => {
      prog += 0.012;
      if (prog >= 1) { prog = 1; clearInterval(state.driverTimer); state.driverTimer = null; }
      const p = pointAlong(pts, prog);
      if (p) driver.setLatLng(p);
    }, 60);
    state.mapCity.fitBounds(L.latLngBounds(pts), { padding: [70, 70], maxZoom: 15 });
    $('routeDist').textContent = r.distance_km;
    $('routeEta').textContent = r.eta_min;
    $('routeMode').textContent = r.mode === 'osrm-real'
      ? 'REAL STREET ROUTE · OSRM'
      : (r.mode === 'graph' ? 'SAFE ROAD-GRAPH ROUTE' : 'SAFE CORRIDOR ROUTE');
    $('routeNote').textContent = r.note || '';
    $('routeInfo').hidden = false;
    toast(`Safest route: ${r.distance_km} km · ~${r.eta_min} min · accident & congestion avoided`);
  }

  /* ---------------------------------------------------------- health */
  async function checkHealth() {
    try {
      const res = await fetch('/api/health');
      const d = await res.json();
      $('engineText').textContent = d.vision_engine || 'Vision engine ready';
      $('engineBadge').style.color = d.model_loaded ? 'var(--green)' : 'var(--amber)';
    } catch (e) {
      $('engineText').textContent = 'Backend offline — run python app.py';
    }
  }

  /* ---------------------------------------------------------- boot */
  document.addEventListener('DOMContentLoaded', () => {
    initMaps();
    initRouteControls();
    if (PUBLIC) {
      // Public Map-2-only interface: live map, route planner, advisory, feed.
      setInterval(() => { if (state.trafficLayer) state.trafficLayer.redraw(); }, 60000);
      pollPublic();
      setInterval(pollPublic, 1000);
      return;
    }
    initCaptureControls();
    initRoomActions();
    loadSamples();
    checkHealth();
    // live traffic tiles refresh themselves; force a tile refresh every 60s
    setInterval(() => { if (state.trafficLayer) state.trafficLayer.redraw(); }, 60000);
    pollState();
    setInterval(pollState, 1000);

    // Optional competition demo autopilot:
    //   /?demo=route  -> simulate incident + draw a destination route on Map 2
    //   /?demo=full   -> also verify footage & dispatch units (ETA rings, rooms)
    const demo = new URLSearchParams(location.search).get('demo');
    if (demo === 'route' || demo === 'full') {
      setTimeout(async () => {
        try {
          if (!state.currentIncident) {
            const res = await fetch('/api/incident/simulate', { method: 'POST' });
            const d = await res.json();
            if (d.ok) { renderAnalysis(d.incident); state.currentIncident = d.incident; pollState(); }
          }
          await new Promise((r) => setTimeout(r, 2200));
          if (demo === 'full' && state.currentIncident) {
            await fetch(`/api/incident/${state.currentIncident.id}/verify`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ severity: 'severe', notes: 'Demo autopilot: CCTV footage verified, ambulance dispatched.', dispatch: true })
            });
            pollState();
            // Police room is independent: verify + dispatch P-07 via its own endpoint.
            await new Promise((r) => setTimeout(r, 1500));
            await fetch(`/api/incident/${state.currentIncident.id}/police/verify`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ notes: 'Demo autopilot: traffic control verified footage, P-07 dispatched.', dispatch: true })
            });
            pollState();
            // after on-scene assessment, transport the patient to hospital
            await new Promise((r) => setTimeout(r, 3500));
            await fetch(`/api/incident/${state.currentIncident.id}/ambulance`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ status: 'transport' })
            });
            pollState();
          }
          await new Promise((r) => setTimeout(r, 1800));
          const inc = state.currentIncident;
          const start = inc
            ? { lat: inc.lat, lng: inc.lng }
            : { lat: 31.2304, lng: 121.4737 };
          const dest = inc
            ? { lat: inc.lat + 0.014, lng: inc.lng + 0.016 }
            : { lat: 31.244, lng: 121.488 };
          // demo coordinates are WGS-84; setters expect map (GCJ-02) coords
          const sg = wgs2gcj(start.lat, start.lng);
          const dg = wgs2gcj(dest.lat, dest.lng);
          setRouteStart(sg[0], sg[1]);
          setRouteDest(dg[0], dg[1]);
        } catch (e) { /* demo hook stays silent */ }
      }, 3200);
    }
  });
})();
