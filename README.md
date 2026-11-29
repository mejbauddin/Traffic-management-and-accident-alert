<div align="center">

# 🚦 FlowSense AI — Traffic Management & Accident Alert Command Center

### *Real-time CCTV accident detection · multi-agency emergency dispatch · live city routing*

**Team DevDynamos** · A fully runnable **Python + Flask + pre-trained YOLOv4-tiny** competition system

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![OpenCV](https://img.shields.io/badge/OpenCV-DNN%20%7C%20YOLOv4--tiny-5C9EAD?logo=opencv&logoColor=white)](https://opencv.org/)
[![Leaflet](https://img.shields.io/badge/Leaflet-1.9.4-199900?logo=leaflet&logoColor=white)](https://leafletjs.com/)
[![Status](https://img.shields.io/badge/Status-Runnable%20Prototype-22c55e)](https://github.com/)
[![Team](https://img.shields.io/badge/Team-DevDynamos-8b5cf6)](https://github.com/)

[**▶ Quick Start**](#-quick-start) · [**🖼️ Screenshots**](#-screenshots) · [**🏗️ Architecture**](#-system-architecture) · [**🔄 Flowcharts**](#-end-to-end-workflow) · [**🔌 API**](#-rest-api) · [**🧭 Roadmap**](#-honest-scope--production-roadmap)

<br/>

<img src="docs/screenshots/03-command-center.jpg" alt="FlowSense AI Command Center — two maps, three emergency rooms" width="100%"/>

</div>

---

## 📖 What is FlowSense AI?

FlowSense AI is a **sci-fi command center for traffic management and accident response**. An operator uploads a CCTV / webcam clip (or loads a bundled demo), the vision engine detects vehicles and **gates whether a real accident occurred**, and — only when an accident is confirmed — the system opens an incident, draws the blocked road on a live map, and lets the **Hospital** and **Police** verification rooms dispatch their own units independently. A public map-only view exposes the live tactical map to drivers and spectators.

> 🎯 **One end-to-end loop:** `Capture clip → AI analysis → Accident gate → Incident → Hospital / Police verification → Ambulance / Police dispatch → Road closure & detour → Driver advisory → Live event stream`

### ✨ Highlights

| 🧠 Vision | 🗺️ Live Maps | 🚑 Multi-Agency | 🌐 Public View |
|---|---|---|---|
| Pre-trained **YOLOv4-tiny (COCO)** vehicle detection via OpenCV DNN | Real dark street tiles + live traffic overlay (Gaode) | **Hospital → Ambulance A-14 only** | `/public` shows **Map 2 only** |
| Motion + overlap accident fusion with a **conservative false-positive gate** | Red accident block loop on the real road geometry | **Police → Patrol P-07 only** (separate dispatch) | Route planner, advisory & feed |
| Best impact-frame + evidence capture | OSRM real street routing + Dijkstra detour | Ambulance transport state machine | No video panel / no rooms |
| Normal clips return **“No accident detected”** — no incident created | From-to route planner with ETA & saved minutes | Road closure, green wave, broadcast | Polls live state every second |

---

## 🖼️ Screenshots

<div align="center">

| 🌆 Full Command Center (`/`) | 🌐 Public Map-Only View (`/public`) |
|:---:|:---:|
| <img src="docs/screenshots/03-command-center.jpg" alt="Full command center" width="470"/> | <img src="docs/screenshots/01-public-map.jpg" alt="Public live map" width="470"/> |
| **Two maps + three emergency rooms** | **Map 2 only — live traffic, accident block, units** |

| ✅ No-Accident Gating | 🚑 Separate Dispatch |
|:---:|:---:|
| <img src="docs/screenshots/04-no-accident-gating.jpg" alt="No accident detected verdict" width="470"/> | <img src="docs/screenshots/05-separate-dispatch.jpg" alt="Hospital dispatched, police awaiting" width="470"/> |
| **Normal clip → green “No accident detected”** | **Hospital sends A-14; Police stays independent** |

| 🚓 Police Verification Room | 🧭 Driver Advisory & Live Feed |
|:---:|:---:|
| <img src="docs/screenshots/06-police-verification.jpg" alt="Police verification room" width="470"/> | <img src="docs/screenshots/02-public-advisory-feed.jpg" alt="Advisory alternatives and event stream" width="470"/> |
| **Verify Footage & Send Help / Stand By** | **Alternative routes, reroute push, event stream** |

</div>

---

## 🚀 Quick Start

### 1️⃣ Prerequisites

- **Python 3.10 – 3.13** (tested on 3.13)
- Internet access for the dark map tiles and OSRM routing (the server and vision run fully locally)

### 2️⃣ Install & prepare the model

```bash
# From the project folder
pip install -r requirements.txt

# Download the pre-trained YOLOv4-tiny model (~23 MB, optional but recommended)
python download_model.py
```

> The vision engine automatically falls back to a motion-heuristic detector if the weights are missing, so the dashboard still boots.

### 3️⃣ Run

```bash
python app.py
```

Then open:

| URL | What you get |
|---|---|
| **http://127.0.0.1:8000** | Full **Command Center** — Map 1 analysis, Map 2 tactical map, Hospital / Ambulance / Police rooms |
| **http://127.0.0.1:8000/public** | **Public interface** — Map 2 only (live map, route planner, advisory, feed) |
| **http://127.0.0.1:8000/?demo=full** | Autopilot demo: accident → hospital verify (A-14) → police verify (P-07) → transport → route |
| **http://127.0.0.1:8000/?demo=route** | Routing-only autopilot demo |

**Windows one-click:** double-click **`run.bat`** (installs dependencies, downloads the model and starts the server).

### ⚡ 30-second demo without a video

1. Open **http://127.0.0.1:8000/?demo=full**.
2. Watch the accident appear on Map 2, the red block loop draw, and the event stream populate.
3. The **Hospital** room verifies and dispatches **Ambulance A-14**; the **Police** room independently verifies and dispatches **Patrol P-07**.
4. Use **Set Start / Set Destination** on Map 2 to route around the closed block.

---

## 🏗️ System Architecture

The system is a **monolithic Flask app** with a thin vanilla-JS front end and three domain modules. All state is held in a thread-safe in-memory store — no external database required for the prototype.

```mermaid
flowchart TB
  subgraph CLIENT["🖥️ Browser · Vanilla JS + Leaflet + Chart.js"]
    UI1["Map 1<br/>Video Capture & AI Analysis"]
    UI2["Map 2<br/>City Tactical Map"]
    UI3["Hospital · Ambulance · Police Rooms"]
    UI4["Public /public<br/>Map 2 Only"]
  end

  subgraph SERVER["⚙️ Flask app.py · REST API + Pages"]
    API["REST API<br/>/api/*"]
    PAGES["Templates<br/>index.html · public.html"]
  end

  subgraph CORE["🧠 flowsense/ domain core"]
    DET["detector.py<br/>YOLOv4-tiny + accident gate"]
    TRAF["traffic.py<br/>OSRM · Dijkstra · block geometry"]
    EMG["emergency.py<br/>thread-safe dispatch state machine"]
  end

  subgraph EXT["🌐 Local assets & external services"]
    MODEL["models/yolov4-tiny.weights"]
    VID["test_videos · uploads/evidence"]
    TILES["Gaode live traffic tiles"]
    OSRM["OSRM street routing"]
  end

  UI1 & UI2 & UI3 & UI4 -->|"fetch() JSON every 1s"| API
  PAGES --> UI1
  PAGES --> UI2
  PAGES --> UI3
  PAGES --> UI4
  API --> DET
  API --> TRAF
  API --> EMG
  DET --> MODEL
  DET --> VID
  TRAF --> TILES
  TRAF --> OSRM
  EMG --> TRAF

  classDef client fill:#0ea5e9,stroke:#7dd3fc,color:#04121f,stroke-width:1.5px;
  classDef server fill:#7c3aed,stroke:#c4b5fd,color:#ffffff,stroke-width:1.5px;
  classDef core fill:#059669,stroke:#6ee7b7,color:#04140d,stroke-width:1.5px;
  classDef ext fill:#f59e0b,stroke:#fcd34d,color:#1a1205,stroke-width:1.5px;
  class UI1,UI2,UI3,UI4 client;
  class API,PAGES server;
  class DET,TRAF,EMG core;
  class MODEL,VID,TILES,OSRM ext;
```

### 🧩 Module responsibilities

| Module | Responsibility |
|---|---|
| **`app.py`** | Flask server, page routes (`/`, `/public`), all REST endpoints, upload handling and validation |
| **`flowsense/detector.py`** | Frame sampling, YOLOv4-tiny vehicle detection, motion/overlap fusion, **accident gating**, best-impact-frame + evidence extraction |
| **`flowsense/traffic.py`** | Road network & congestion colouring, OSRM real routing, Dijkstra detour, accident road segment + closed-block ring geometry |
| **`flowsense/emergency.py`** | Thread-safe incident store, ambulance & police state machines, unit movement, feed events, hospital/police verification |
| **`templates/index.html`** | Full command-center layout (Map 1 + Map 2 + three rooms) |
| **`templates/public.html`** | Standalone public page rendering **only Map 2** |
| **`static/js/dashboard.js`** | Leaflet maps, polling, rendering, route planner, room actions, public-mode boot branch |
| **`static/css/dashboard.css`** | Sci-fi glass/HUD theme, neon glow, responsive layout |

---

## 🔄 End-to-End Workflow

### 1️⃣ Capture → Analyze → Gate → Respond

```mermaid
flowchart TD
  A["📹 Upload CCTV / webcam clip<br/>or pick a bundled sample"] --> B["🎞️ Sample frames with OpenCV"]
  B --> C["🚗 YOLOv4-tiny vehicle detection"]
  C --> D["📊 Overlap · motion · vehicle count"]
  D --> E{"🛑 Accident gate<br/>overlap ≥ 0.38<br/>OR motion ≥ 0.70 + ≥2 vehicles + overlap ≥ 0.20?"}
  E -->|"No"| F["✅ No accident detected<br/>severity = none · no incident created"]
  E -->|"Yes"| G["🚨 Confidence 0.74–0.97<br/>pick best impact frame + candidates"]
  G --> H["🗂️ Create incident · save evidence frames"]
  H --> I["🗺️ Map 2: red road + block ring + units"]
  I --> J["🏥 Hospital & 🚓 Police rooms await verification"]
  J --> K["🚑 Ambulance A-14 and/or 🚔 Patrol P-07 dispatched"]
  K --> L["🛣️ Road closure · detour · driver advisory · live feed"]

  classDef ok fill:#059669,stroke:#6ee7b7,color:#04140d;
  classDef bad fill:#e11d48,stroke:#fda4af,color:#fff;
  classDef step fill:#0ea5e9,stroke:#7dd3fc,color:#04121f;
  class E bad;
  class F ok;
  class A,B,C,D,G,H,I,J,K,L step;
```

> **False-positive control:** a normal clip (e.g. a moving highway with no collision) scores **≤ 0.45** and returns `accident:false` with `incident:null`. The no-model motion fallback only fires at **peak motion ≥ 0.82**.

### 2️⃣ Hospital vs Police — Separate Dispatch

A core requirement: clicking **Verify Footage & Send Help** in the **Hospital** room dispatches **only the ambulance**, and the same action in the **Police Station** room dispatches **only the police**. The two agencies are independent.

```mermaid
flowchart TD
  I["🚨 Incident awaiting verification"] --> H["🏥 Hospital Verification Room"]
  I --> P["🚓 Police Station Verification Room"]

  H -->|"✅ Verify Footage & Send Help"| HA["🚑 Dispatch Ambulance A-14 ONLY<br/>EMS state machine · ETA · transport to hospital"]
  H -->|"⏸ Stand By — No Ambulance Needed"| HN["No ambulance dispatched"]

  P -->|"✅ Verify Footage & Send Help"| PA["🚔 Dispatch Patrol P-07 ONLY<br/>Close road · green wave · broadcast"]
  P -->|"⏸ Stand By — No Police Needed"| PN["No police dispatched"]

  HA -. "independent · no cross-dispatch" .-> PA

  classDef hosp fill:#059669,stroke:#6ee7b7,color:#04140d;
  classDef pol fill:#2563eb,stroke:#93c5fd,color:#fff;
  classDef none fill:#475569,stroke:#94a3b8,color:#fff;
  class H,HA hosp;
  class P,PA pol;
  class HN,PN none;
```

### 3️⃣ Runtime Sequence

```mermaid
sequenceDiagram
  participant U as Operator / Public
  participant W as Dashboard / /public
  participant F as Flask API
  participant D as Vision Engine
  participant E as Emergency State
  participant T as Traffic / OSRM

  U->>W: Upload clip or load demo
  W->>F: POST /api/analyze (video + lat/lng)
  F->>D: YOLOv4-tiny + accident gate
  D-->>F: accident? · confidence · evidence frame
  alt Accident detected
    F->>E: create incident
    E->>T: build closed block + detour
    F-->>W: incident + analysis
    W->>F: POST /incident/{id}/verify (Hospital)
    F->>E: dispatch ambulance A-14
    W->>F: POST /incident/{id}/police/verify (Police)
    F->>E: dispatch patrol P-07 + close road
  else No accident
    F-->>W: accident:false · incident:null
  end
  loop Every 1 second
    W->>F: GET /api/state
    F-->>W: units · incidents · feed · advisory
  end
```

### 4️⃣ Emergency Unit State Machine

```mermaid
stateDiagram-v2
  [*] --> Standby
  Standby --> Enroute: dispatch
  Enroute --> OnScene: arrive
  OnScene --> Transport: ambulance → hospital
  OnScene --> Resolved: police clear road
  Transport --> Resolved: patient delivered
  Resolved --> [*]
```

---

## 🌐 Public Interface (`/public`)

The public page is a **Map 2-only** surface designed for a big screen or driver-facing display:

- 🗺️ **Live tactical map** — real streets, colour-coded traffic, red accident block and moving help units.
- 🧭 **Route planner** — Set Start / Set Destination / Accident→Start / Clear, with OSRM route, distance and ETA.
- 🧭 **Driver Advisory** — blocked segment, alternative routes with minutes saved, and a Push Reroute action.
- 📡 **Live Event Stream** — incident, dispatch and advisory events as they happen.
- 🚫 **Excludes** Map 1 video analysis and the Hospital / Police verification rooms.

The full control room at `/` includes a **🌐 Public Map** button in its top bar to open `/public` in a new tab.

---

## 🧩 Project Structure

```text
FlowSense-Python-System/
├── app.py                     # Flask server + REST API + page routes (/, /public)
├── requirements.txt
├── run.bat                    # Windows one-click launcher
├── download_model.py          # Fetches YOLOv4-tiny cfg + weights
├── README.md
├── flowsense/
│   ├── config.py              # Paths, stations, simulation tuning
│   ├── detector.py            # YOLOv4-tiny + motion fallback + accident gate
│   ├── traffic.py             # Road network, OSRM/Dijkstra, block geometry
│   └── emergency.py            # Hospital/EMS/Police state machine + units
├── templates/
│   ├── index.html             # Full sci-fi command-center dashboard
│   └── public.html            # Public Map-2-only interface
├── static/
│   ├── css/dashboard.css
│   ├── js/dashboard.js        # Maps, polling, rooms, public-mode branch
│   ├── vendor/                # Leaflet + Chart.js (local, no CDN dependency)
│   └── img/                   # Demo evidence / banner imagery
├── models/                    # YOLOv4-tiny weights (after download)
├── test_videos/               # Bundled real CCTV clips for one-click demo
├── docs/
│   ├── dashboard-preview.png
│   ├── public-map-preview.png
│   └── screenshots/           # README gallery (JPG)
└── uploads/
    ├── *.mp4 ...              # Uploaded clips (runtime)
    └── evidence/              # Best impact frames (runtime)
```

---

## 🔌 REST API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Full command-center dashboard |
| GET | `/public` | Public Map-2-only interface |
| GET | `/api/health` | Service + active vision engine status |
| GET | `/api/test-videos` | List bundled demo clips (`test_videos/`) |
| GET | `/test-videos/<filename>` | Stream a bundled demo clip |
| POST | `/api/analyze` | Multipart `video` + `lat` + `lng` → analysis; creates an incident **only when an accident is detected** (`accident:false`, `incident:null` otherwise) |
| POST | `/api/incident/simulate` | Generate a demo accident incident |
| GET | `/api/state` | Full snapshot: incidents, units, feed, KPIs |
| POST | `/api/route` | `start_lat/start_lng/dest_lat/dest_lng` + optional `incident_id` → route excluding the blocked segment |
| POST | `/api/incident/<id>/verify` | Hospital verify + **ambulance A-14 only** (`severity`, `notes`, `dispatch`) |
| POST | `/api/incident/<id>/ambulance` | `{status: enroute/onscene/transport/resolved}` |
| POST | `/api/incident/<id>/police/verify` | Police verify + **patrol P-07 only** (`notes`, `dispatch`; `dispatch:false` = stand by) |
| POST | `/api/incident/<id>/police` | `{closed: bool, green: bool}` toggles after police dispatch |
| POST | `/api/incident/<id>/broadcast` | Push driver advisory |
| GET | `/uploads/<file>` | Uploaded clips / evidence frames |

<details>
<summary>📝 Example: analyze a clip with curl</summary>

```bash
curl -X POST http://127.0.0.1:8000/api/analyze \
  -F "video=@test_videos/car-detection.mp4" \
  -F "lat=31.2304" -F "lng=121.4737"
```

Normal clip → `{"ok": true, "accident": false, "incident": null, "message": "No accident detected in this clip."}`

</details>

---

## 🛠️ Technology Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.10–3.13 · Flask 3 · thread-safe in-memory state machine |
| **Vision** | Pre-trained **YOLOv4-tiny (COCO)** via OpenCV DNN (`opencv-python-headless` 4.11, `<5.0`); motion-heuristic fallback |
| **Frontend** | Vanilla HTML / CSS / JavaScript · **Leaflet 1.9.4** · Chart.js · sci-fi glass/HUD theme |
| **Maps & Routing** | Gaode (AutoNavi) dark + live traffic tiles · **OSRM** real street routing · Dijkstra detour |
| **Data** | Local file uploads + evidence frames · REST JSON · 1 s polling |
| **Deployment** | `python app.py` or Windows `run.bat` (Docker roadmap) |

---

## 🎯 Competition Scoring Alignment

| Criterion | How FlowSense AI addresses it |
|---|---|
| **Innovation Value** | AI vision + multi-agency response + driver rerouting + a public live-map view in one command center |
| **Utility Value** | End-to-end loop: upload → detection → verification → dispatch → closure → detour → advisory |
| **Implementation** | Real Python/Flask backend, pre-trained model, REST API, live maps and mutable state |
| **Technology** | OpenCV DNN/YOLO, Flask, Leaflet, OSRM, Chart.js, polling state engine |
| **User Experience** | Sci-fi dashboard, two maps, three rooms, ETA/animations, clear verdicts and toasts |
| **Security Compliance** | Videos processed locally, no external upload, input validation, upload size cap, no credentials in repo |

---

## 🔒 Privacy & Security

- Uploaded videos are processed **locally** by the Flask server and are **never sent to a third party**.
- Upload size is capped and filenames are sanitized; served files are restricted to the `uploads/` directory.
- The public page exposes **read-only map/state data** and does not include upload or verification controls.
- No API keys or secrets are required for the default demo (map tiles and OSRM are keyless public services).

---

## 🚧 Honest Scope & Production Roadmap

This is a **fully clickable, runnable competition prototype** — not a production emergency system.

- 🚗 **Vision:** YOLO performs real vehicle detection; the accident layer is a **rule-based fusion** of motion, sudden-stop and vehicle overlap. Production replaces it with a trained collision classifier or **YOLOv8 + DeepSORT** tracking.
- 🚑 **Agencies:** Hospital / ambulance / police rooms are **simulated state machines** with time-accelerated movement; production connects to real EMS dispatch, hospital verification and police CAD.
- 🗺️ **Traffic:** The demo uses real tiles and OSRM routing, but live congestion is tile-based and the incident block ring is reconstructed from route geometry; production adds TomTom/HERE live traffic and OSM road geometry.
- 📡 **Drivers:** Broadcast counters are simulated; production integrates SMS/push and in-app advisory delivery.

**Recommended next steps:**

1. YOLOv8 + DeepSORT tracking and a trained collision classifier
2. Persistence with SQLite / PostgreSQL
3. WebSocket live updates instead of polling
4. JWT authentication + role-based access (operator / hospital / police / public)
5. Real EMS / hospital / police integrations and live traffic APIs
6. Docker + cloud deployment and a mobile driver app

---

## 👥 Team DevDynamos

Built for the **Traffic Management and Accident Alert** competition.

<div align="center">

**FlowSense AI** — *See the accident. Verify it. Dispatch the right help. Reroute the city.*

Made with ❤️ · Python · Flask · YOLOv4-tiny · Leaflet

</div>
