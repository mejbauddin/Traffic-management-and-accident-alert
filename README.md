# FlowSense AI — Traffic Management & Accident Alert System

**Team DevDynamos · Competition Build**

An actual runnable **Python + Flask** command-center system with a **pre-trained
vision model** (YOLOv4-tiny / OpenCV DNN), two live sci-fi maps and three
emergency response rooms (Hospital · Ambulance · Police).

> Traffic That Flows. Accidents That Respond in Seconds.

---

## 1. What the system does

### Top row — two maps
1. **Map 1 · Incident Capture & AI Analysis**
   - Click anywhere on the map (or use GPS) to pin the camera position.
   - Upload a CCTV / webcam video clip (MP4/WebM/MOV/MKV/AVI).
   - The pre-trained vision engine samples frames, detects vehicles
     (car / motorcycle / bus / truck), measures motion energy and collision
     overlap, and produces a confidence score, severity, impact time, a
     motion chart and annotated evidence frames.
2. **Map 2 · City Traffic & Emergency Response**
   - Colour-coded roads: green = flowing, amber = busy, red = congested,
     pulsing red = accident closure.
   - Accident marker, green detour corridor and alternative routes with
     time savings.
   - Live **ambulance 🚑 and police 🚓 markers moving** along routes to the scene.
   - Driver advisory panel: blocked road, alternative corridors, broadcast
     reach (notified / rerouted / delivery rate) and a live event stream.
   - **🎯 Destination routing for another driver** — click **Select Destination**,
     then click any point on Map 2. The road-graph engine (Dijkstra over the
     synthetic road network) draws a glowing animated route with a moving 🚗
     driver marker, reports distance / ETA / route mode and **automatically
     avoids the blocked accident segment AND busy/congested roads** (heavy
     segments carry a strong travel-cost penalty). If the clicked point is
     outside the connected graph, a smooth corridor route is used.

### Bottom row — three emergency rooms
- **🏥 Hospital Verification Room** — review the clip/evidence, choose severity
  (Minor/Moderate/Severe/Critical), add clinical notes, then
  **Verify Footage & Send Help** (or Stand By).
- **🚑 Ambulance Service Room** — ETA countdown ring, status pipeline
  En route → On scene → Transport → Resolved. **Transport to Hospital**
  re-routes A-14 from the scene to the trauma centre: the unit marker and a
  glowing cyan path move on Map 2, the ring counts down ETA to hospital, and
  arrival is logged when the patient is handed over.
- **🚓 Police Station Room** — road closure switch, green-wave signal switch,
  driver broadcast, notified/rerouted counters and unit ETA.

Every action is wired to a real REST API and reflected on Map 2 and the event
stream in real time (1 s polling).

---

## 2. Run it (Windows / macOS / Linux)

```bash
# 1. Install dependencies (Python 3.10–3.13)
pip install -r requirements.txt

# 2. Download the pre-trained YOLOv4-tiny model (~23 MB, optional but recommended)
python download_model.py

# 3. Start the server
python app.py
```

Then open **http://127.0.0.1:8000** in Chrome/Edge.

Windows one-click: double-click **`run.bat`** (installs deps, downloads model, starts server).

> The dashboard maps load dark tiles from the internet. The page probes the
> fastest source automatically — **AutoNavi (Gaode) inverted sci-fi tiles**
> first (keyless, fast in China networks), **CARTO Dark Matter** as the
> overseas fallback — with a grid / scan-line / vignette HUD overlay. The
> server and all analysis run locally; uploaded videos never leave the machine.

**Try it in 30 seconds (no video needed):**

- Map 1 ships bundled test clips in `test_videos/` (`car-detection.mp4`,
  `traffic-surveillance.avi`). Click a sample chip to run the full YOLO
  analysis and generate an incident.
- Open **http://127.0.0.1:8000/?demo=full** for an autopilot demo: simulated
  accident → hospital verification (ambulance A-14) → independent police
  verification (P-07) → transport to hospital → destination route. The Hospital
  and Police rooms dispatch their own units separately. Use **`?demo=route`**
  for routing only.

**Public interface (Map 2 only):** open **http://127.0.0.1:8000/public**.
This standalone public view shows only the **City Traffic & Emergency Response**
map — live colour-coded traffic on real streets, the red accident block loop,
moving ambulance/police units, the from-to route planner, Driver Advisory
alternatives and the live event stream. It deliberately omits Map 1 (video
analysis) and the Hospital / Police verification rooms. The full control room
stays at `/`; its top bar has a **🌐 Public Map** link to open `/public`.

---

## 3. Project structure

```
FlowSense-Python-System/
├── app.py                     # Flask server + REST API + page route
├── requirements.txt
├── run.bat                    # Windows one-click launcher
├── download_model.py          # Fetches YOLOv4-tiny cfg + weights
├── README.md
├── flowsense/
│   ├── config.py              # Paths, stations, simulation tuning
│   ├── detector.py           # Pre-trained YOLOv4-tiny + motion fallback
│   ├── traffic.py             # Road network, congestion, detour engine
│   └── emergency.py           # Hospital/EMS/Police state machine + units
├── templates/
│   └── index.html             # Sci-fi command-center dashboard
├── static/
│   ├── css/dashboard.css
│   ├── js/dashboard.js
│   ├── vendor/                # Leaflet + Chart.js (local, no CDN dependency)
│   └── img/                   # Demo evidence imagery
├── models/                    # YOLOv4-tiny weights (after download)
├── test_videos/               # Bundled real CCTV clips for one-click demo
├── docs/                      # Dashboard preview screenshots
└── uploads/
    ├── *.mp4 ...              # Uploaded clips (runtime)
    └── evidence/              # Annotated evidence frames (runtime)
```

---

## 4. REST API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Service + active vision engine status |
| GET | `/api/roads?lat=&lng=` | Colour-coded road network around a point |
| GET | `/api/test-videos` | List bundled demo clips (`test_videos/`) |
| GET | `/test-videos/<filename>` | Stream a bundled demo clip |
| POST | `/api/route` | `start_lat/start_lng/dest_lat/dest_lng` + optional `incident_id` → route (blocked segment excluded) |
| POST | `/api/analyze` | Multipart `video` + `lat` + `lng` → analysis; creates an incident **only when an accident is detected** (`accident:false` + `incident:null` for normal clips) |
| POST | `/api/incident/simulate` | Generate a demo accident incident |
| GET | `/api/state` | Full snapshot: incidents, units, feed, KPIs |
| POST | `/api/incident/<id>/verify` | Hospital verify + **ambulance A-14 only** (`severity`, `notes`, `dispatch`) |
| POST | `/api/incident/<id>/ambulance` | `{status: enroute/onscene/transport/resolved}` |
| POST | `/api/incident/<id>/police/verify` | Police verify + **patrol P-07 only** (`notes`, `dispatch`; `dispatch:false` = stand by) |
| POST | `/api/incident/<id>/police` | `{closed: bool, green: bool}` toggles after police dispatch |
| POST | `/api/incident/<id>/broadcast` | Push driver advisory |
| GET | `/uploads/<file>` | Uploaded clips / evidence frames |

---

## 5. Technology stack

- **Backend:** Python 3, Flask 3, thread-safe in-memory state machine.
- **Vision:** pre-trained **YOLOv4-tiny (COCO)** via OpenCV DNN; vehicle
  detection + motion/overlap accident inference; automatic motion-heuristic
  fallback when weights are absent.
- **Frontend:** vanilla HTML/CSS/JS, Leaflet 1.9 maps, Chart.js motion signal,
  sci-fi HUD design (glass panels, neon glow, pulse markers, animations).
- **Traffic:** deterministic stylised road graph with congestion colouring,
  geometric detour/alternative-route generation and **Dijkstra destination
  routing** that excludes blocked segments.

---

## 6. Honest scope & production roadmap

This is a **fully clickable, runnable competition prototype**:

- The YOLO model performs **real vehicle detection**; the accident event layer
  is a rule-based fusion of motion, sudden-stop and vehicle overlap. A
  production system replaces it with a trained collision classifier or
  **YOLOv8 + DeepSORT** tracking.
- Hospital / ambulance / police rooms are **simulated state machines** with
  time-accelerated unit movement; production connects to real EMS dispatch,
  hospital verification APIs and police CAD.
- Roads and routes are a **synthetic demo network**; production uses OSM/Google
  road geometry, live traffic feeds (TomTom/HERE) and OSRM/GraphHopper routing.
- Driver broadcast counters are simulated; production integrates SMS/push and
  in-app advisory delivery.

Recommended next steps: real YOLOv8 weights + tracking, OSRM detour routing,
SQLite/PostgreSQL persistence, WebSocket live updates, user auth (JWT), and
Docker deployment.

---

## 7. Competition scoring alignment

- **Innovation:** AI vision + multi-agency response + driver rerouting in one command center.
- **Utility:** end-to-end flow from clip upload → detection → verification → dispatch → advisory.
- **Implementation:** real Python backend, pre-trained model, REST API, live maps and state.
- **Technology:** OpenCV DNN/YOLO, Flask, Leaflet, Chart.js, polling state engine.
- **User Experience:** sci-fi dashboard, two maps, three rooms, ETA, animations, clear feedback.
- **Security:** local video processing, no external upload, input validation, upload size cap.
