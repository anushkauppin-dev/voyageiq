<p align="center">
  <img src="docs/voyageiq-logo.png" alt="VoyageIQ logo: Navigate Smarter" width="420" />
</p>

<p align="center">
  <em>Intelligent shortest-path routing for global maritime navigation</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.13-blue?logo=python&logoColor=white" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/Leaflet-1.9-199900?logo=leaflet&logoColor=white" alt="Leaflet" />
  <img src="https://img.shields.io/badge/TypeScript-6.0-3178C6?logo=typescript&logoColor=white" alt="TypeScript" />

</p>

---

## Setup for this repository

This copy adds ML arrival time (ETA) and fuel estimates to the routing engine. The frontend is in `frontend/`; it needs Node.js 20.19 or newer (or 22.12 or newer). See [frontend/README.md](frontend/README.md).

1. Clone this repository: `git clone https://github.com/anushkauppin-dev/VoyageIQ.git` (use this instead of the address in step 1 below).
2. Download the water polygons as described in step 2 below. Do not commit the `data/` folder.
3. Set up Python 3.13. In Windows Command Prompt:
   ```bat
   py -3.13 -m venv .venv
   .venv\Scripts\activate.bat
   python -m pip install -r requirements.txt
   ```
4. Start the server: `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
5. Try the endpoints at http://127.0.0.1:8000/docs
6. In a second terminal, start the frontend: `cd frontend`, `npm install`, `npm run dev`, then open http://127.0.0.1:3000

The trained models are in `app/ml/models/`. Weather comes from Open-Meteo's free service, which needs no key and has a daily limit. Some tests need training datasets that are not in this repository, so they fail on a fresh copy.

---

## 🌊 What is VoyageIQ?

**VoyageIQ** is a full-stack maritime routing engine that computes the **shortest navigable sea route** between any two coordinates on Earth. Every route segment is validated against **1.2 GB of OpenStreetMap water-polygon geometry** to guarantee that ships never cross land — even through the world's narrowest straits and canal corridors.

Unlike simple great-circle or point-to-point distance calculators, VoyageIQ builds a real routing graph over the ocean surface and applies **hierarchical refinement** to produce routes that respect coastlines, island chains, and critical maritime chokepoints.

<p align="center">
  <img src="docs/screenshots/landing.png" alt="VoyageIQ landing page with a sample route from Singapore to Rotterdam" width="850" />
  <br />
  <sub><em>Every voyage starts here</em></sub>
</p>

---

## ✨ Key Features

### 🧭 Routing Engine
- **Global shortest-path routing** using Dijkstra / A* on a precomputed ocean graph (~3,100 nodes · ~10,700 edges)
- **Geodesic distance calculation** on the WGS-84 ellipsoid via `pyproj` for sub-kilometre accuracy
- **Geometric land-avoidance** — every candidate edge is validated against high-resolution water polygons using a Shapely STRtree spatial index
- **Direct line-of-sight optimisation** — nearby open-water points bypass the graph entirely for instant results

<p align="center">
  <img src="docs/screenshots/globe.png" alt="A route from Singapore to Rotterdam on the 3D globe with sea-floor relief" width="850" />
  <br />
  <sub><em>Singapore → Rotterdam on the 3D globe, with sea-floor relief</em></sub>
</p>

### 🗺️ Multi-Level Regional Refinement
- **Level 1 — Coarse:** Fast global routing on the 3.5° grid
- **Level 2 — Standard:** Corridor re-meshing at 1.0° resolution around the coarse route
- **Level 3 — Ultra-Fine:** High-density refinement for maximum route accuracy
- Refinement operates within a **200 km corridor buffer** around the coarse path — no global graph blowup

### ⚓ Narrow-Strait & Canal Navigation
Dedicated corridor definitions with verified waypoint sequences for the world's most critical maritime passages:

| Chokepoint | Description |
|-----------|-------------|
| **Suez Canal & Red Sea Corridor** | Full transit from Mediterranean → Port Said → Great Bitter Lake → Gulf of Suez → Red Sea → Bab-el-Mandeb |
| **Bab-el-Mandeb Strait** | Red Sea ↔ Gulf of Aden connection |
| **Strait of Hormuz** | Persian Gulf ↔ Gulf of Oman |
| **Strait of Malacca & Singapore Strait** | Indian Ocean ↔ South China Sea |
| **Strait of Gibraltar & Alboran Sea** | Atlantic ↔ Mediterranean |
| **English Channel & Dover Strait** | Western Approaches ↔ North Sea |
| **Panama Canal** | Atlantic / Caribbean ↔ Pacific Ocean |

### 🔍 Chokepoint Detection
Every computed route automatically identifies which chokepoints were traversed, providing operational intelligence for voyage planning.

<p align="center">
  <img src="docs/screenshots/planner.png" alt="Route planner showing chokepoints between Singapore and Rotterdam" width="850" />
  <br />
  <sub><em>Chokepoints marked along the route in the planner</em></sub>
</p>

### 🖥️ Interactive Map Dashboard
A React + Leaflet frontend lets users:
- Select origin and destination from a curated port database or by clicking the map
- Choose from preset trade routes (Shanghai → Rotterdam, Dubai → Tokyo, New York → Piraeus, etc.)
- Toggle between coarse route, refined route, and chokepoint overlays
- Adjust refinement resolution in real time

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Dashboard with voyage totals and a global route overview" width="850" />
  <br />
  <sub><em>The dashboard keeps track of your voyages</em></sub>
</p>

### ⏱️ Arrival Time and Fuel Estimates
A trained machine learning model predicts arrival time where it applies (it learned from Baltic AIS voyages); elsewhere a speed formula is used. Fuel is an engineering estimate (ICCT/IMO bottom-up method) from engine power, maximum speed and distance, not measured consumption.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/eta.png" alt="ETA analytics showing a machine learning prediction for Trelleborg to Rostock" /></td>
    <td width="50%"><img src="docs/screenshots/fuel.png" alt="Fuel analysis showing an engineering estimate with uncertainty ranges" /></td>
  </tr>
  <tr>
    <td align="center"><sub><em>Arrival time predicted for Trelleborg → Rostock</em></sub></td>
    <td align="center"><sub><em>Fuel estimate with its uncertainty ranges</em></sub></td>
  </tr>
</table>

<sub>Screenshots use sample voyages. Maps © Esri and its data providers; 3D terrain from AWS Terrain Tiles (NOAA ETOPO1, SRTM, GMTED2010).</sub>

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                   React / Leaflet Frontend                       │
│            TypeScript · Vite · TailwindCSS v4 · Leaflet          │
└───────────────────────────┬──────────────────────────────────────┘
                            │  REST / JSON
┌───────────────────────────▼──────────────────────────────────────┐
│                       FastAPI Backend                             │
│                                                                  │
│   ┌─────────────┐    ┌────────────────┐    ┌──────────────────┐  │
│   │  API Layer   │ →  │ Routing Service │ →  │    Regional      │  │
│   │  (REST API)  │    │  (Orchestrator) │    │   Refinement     │  │
│   └─────────────┘    └───────┬────────┘    └──────────────────┘  │
│                              │                                    │
│   ┌──────────────────────────▼─────────────────────────────────┐ │
│   │  Global Graph  ·  Spatial Index  ·  Chokepoint Corridors   │ │
│   │   (NetworkX)      (STRtree)        (Verified Waypoints)    │ │
│   └────────────────────────────────────────────────────────────┘ │
│                              │                                    │
│   ┌──────────────────────────▼─────────────────────────────────┐ │
│   │            Geospatial Data Layer                            │ │
│   │   GeoPandas · Shapely · PyOGRIO · Parquet Cache            │ │
│   └────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────┘
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.13 · FastAPI · Uvicorn · Pydantic v2 |
| **Routing** | NetworkX (Dijkstra / A*) · pyproj (geodesic) |
| **Geospatial** | GeoPandas · Shapely 2.0 · PyOGRIO · PyArrow / Parquet |
| **Frontend** | React 19 · TypeScript 6 · Vite 8 · TailwindCSS v4 · Leaflet 1.9 |
| **Testing** | pytest · HTTPX |

---

## 📁 Project Structure

```
maritime-route-engine/
│
├── app/                               # FastAPI backend
│   ├── api/
│   │   ├── routes.py                  # REST endpoints (/route, /health, /route/debug)
│   │   └── schemas.py                 # Pydantic request & response models
│   ├── core/
│   │   └── config.py                  # App settings, file paths, routing parameters
│   ├── geo/
│   │   ├── data_loader.py             # Water polygon loading (SHP → Parquet cache)
│   │   ├── geometry.py                # Geodesic distance & math utilities
│   │   └── spatial_index.py           # STRtree spatial index & water validation
│   ├── routing/
│   │   ├── chokepoints.py             # Strait & canal corridor definitions
│   │   ├── global_graph.py            # Precomputed ocean graph (build / load)
│   │   ├── local_routing.py           # Connect arbitrary coordinates to graph
│   │   ├── regional_refinement.py     # Multi-level corridor refinement engine
│   │   ├── route_validation.py        # Post-route land-crossing validation
│   │   └── shortest_path.py           # Dijkstra / A* wrapper
│   ├── services/
│   │   └── routing_service.py         # Full routing pipeline orchestrator
│   └── main.py                        # FastAPI application entry point
│
├── frontend/                          # React + Leaflet interactive map
│   ├── src/
│   │   ├── components/                # MapComponent, RouteSidebar, RouteResults, Navbar
│   │   ├── data/                      # Port database & chokepoint markers
│   │   ├── services/                  # API client
│   │   └── types/                     # TypeScript type definitions
│   ├── package.json
│   └── vite.config.ts
│
├── scripts/                           # Utility, debug & cache-build scripts
├── tests/                             # pytest test suite
├── data/                              # Water polygons & graph cache (not in repo)
├── docs/                              # Documentation assets
├── requirements.txt                   # Python dependencies
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

| Tool | Version |
|------|---------|
| **Python** | 3.11+ |
| **Node.js** | 18+ (for the frontend) |
| **Git** | any recent version |

### 1. Clone the repository

```bash
git clone https://github.com/suprithdotenv/maritime-route-engine.git
cd maritime-route-engine
```

### 2. Download the data files

The `data/` folder is **not included** in the repository due to its size (~2.4 GB).

Download the [OpenStreetMap Water Polygons (split, EPSG:4326)](https://osmdata.openstreetmap.de/data/water-polygons.html) shapefile and place it inside the project:

```
data/
├── water-polygons-split-4326/
│   ├── water_polygons.shp
│   ├── water_polygons.shx
│   ├── water_polygons.dbf
│   ├── water_polygons.prj
│   └── water_polygons.cpg
└── cache/                     # auto-generated on first run
```

### 3. Set up the backend

```bash
# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# Windows (PowerShell)
.\venv\Scripts\Activate.ps1
# macOS / Linux
source venv/bin/activate

# Install dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Start the API server

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On **first launch** the engine will:
1. Load water polygons from the shapefile and cache them as **Parquet** for faster subsequent loads
2. Build the global routing graph and cache it as a **pickle** file

Subsequent startups load from cache and are significantly faster.

Loading the map data needs about 3 GB of memory.

Settings (data folder, allowed browser origins, logging, route signing key) are optional environment variables, described in [.env.example](.env.example). Set `VOYAGEIQ_ROUTE_SIGNING_KEY` when you run more than one worker or want planned routes to survive a restart.

### 5. Verify the server is running

```bash
curl http://127.0.0.1:8000/health
```

```json
{
  "status": "healthy",
  "data_loaded": true,
  "features_count": 42029,
  "graph_loaded": true,
  "graph_nodes": 3116,
  "graph_edges": 10718,
  "supported_chokepoints": [
    "Suez Canal & Red Sea Corridor",
    "Bab-el-Mandeb Strait",
    "Strait of Hormuz",
    "Strait of Malacca & Singapore Strait",
    "Strait of Gibraltar & Alboran Sea Corridor",
    "English Channel & Strait of Dover",
    "Panama Canal"
  ]
}
```

### 6. (Optional) Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** — the UI proxies API calls to the backend at port 8000.

---

## 📡 API Reference

### `GET /`

Returns API metadata, server status, and a list of all supported functionality.

### `GET /health`

Returns application health, data-load status, graph dimensions, and chokepoint support. `status` is `degraded` when the map data or the graph cannot be used. Loads the data first if startup has not.

### `GET /health/live` and `GET /health/ready`

Probes that never load anything. `ready` answers 503 until routes can be calculated.

### `GET /metrics`

Request counts and durations per endpoint, and weather cache and provider counters, for this server process. Restrict it at your proxy if these numbers should not be public.

### Weather risk

`/route/eta`, `/route/options` and `/route/analysis` return `route_risk`. It uses fixed wind and wave thresholds (see [app/services/risk.py](app/services/risk.py)); it is not a prediction. The route gets the level of its worst segment, and segments without data count as unknown, never as low.

### Accounts, ships and voyages

Calculating routes needs no account. Saving and monitoring voyages does:

| Endpoint | Purpose |
|---|---|
| `POST /auth/register`, `POST /auth/login` | Create an account; get an access token, sent as `Authorization: Bearer ...` |
| `GET /auth/me`, `POST /auth/logout`, `POST /auth/password` | Own account. Logging out or changing the password ends all logins |
| `/ships` | Own ships, with optional wave and wind limits |
| `/voyages` | Save a route from `/route/plan` as a voyage; `PATCH` with `{"status": "active"}` starts it |
| `GET /voyages/{id}/checks` | Weather checks; `?alerts_only=true` shows those where the risk rose to high or severe |
| `/users` | Administrators only: list users, change role or access |

Create the first administrator with `python -m app.create_admin you@example.org`. Administrators can read, but not change, other users' ships and voyages.

Active voyages are checked every hour. Alerts are stored and logged, not sent by email. There are no screens for these features in the frontend yet.

### Errors

Errors are `{"detail": ...}`: 400 or 422 for invalid input or no route, 401 without a valid login, 404 for items of other users, 503 when the map data or database is unavailable or weather analysis is busy, 500 for internal errors. Every response has an `X-Request-ID` header that matches the server log.

### `POST /route`

Compute the shortest maritime route between two coordinates.

**Request:**

```json
{
  "origin": { "lon": 32.30, "lat": 31.23 },
  "destination": { "lon": 103.85, "lat": 1.29 },
  "refinement_level": 2
}
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `origin` | `{lon, lat}` | *required* | Starting coordinate (WGS-84, decimal degrees) |
| `destination` | `{lon, lat}` | *required* | Ending coordinate (WGS-84, decimal degrees) |
| `refinement_level` | `1 \| 2 \| 3` | `1` | Coarse → Standard → Ultra-Fine |

**Response:**

```json
{
  "route_found": true,
  "coordinates": [[32.30, 31.23], [32.31, 31.17], "..."],
  "total_distance_km": 8432.17,
  "global_nodes_count": 3116,
  "global_edges_count": 10718,
  "regional_nodes_count": 487,
  "regional_edges_count": 1253,
  "refinement_level_reached": 2,
  "traversed_chokepoints": [
    "Suez Canal & Red Sea Corridor",
    "Bab-el-Mandeb Strait",
    "Strait of Malacca & Singapore Strait"
  ],
  "warnings": []
}
```

### `POST /route/debug`

Same as `/route` but includes an additional `debug` object with the coarse route, validation report, computation time, and diagnostics.

---

## 🧪 Running Tests

```bash
pytest tests/unit   # seconds; needs neither the map data nor the network
pytest              # everything; needs the map data and about 3 GB of memory
```

Four tests need training datasets that are not in this repository and fail on a fresh copy.

The test suite covers API endpoints, data loading, global routing, narrow-passage traversal, and regional refinement.

---

## 📊 How It Works

```mermaid
flowchart TD
    A["📍 Origin & Destination"] --> B["🌊 Snap to Navigable Water"]
    B --> C{"Direct Line-of-Sight?"}
    C -- "Yes (< 400 km, unobstructed)" --> D["⚡ Return Direct Route"]
    C -- "No" --> E["🔗 Connect to Global Graph"]
    E --> F["🧭 Dijkstra / A* Shortest Path"]
    F --> G["⚓ Detect Chokepoints"]
    G --> H["🔬 Regional Corridor Refinement"]
    H --> I["✅ Validate Against Water Polygons"]
    I --> J["📤 Return Optimised Route"]
```

1. **Snap to Water** — Origin and destination coordinates are validated and snapped to the nearest navigable water polygon
2. **Line-of-Sight Check** — If the two points are close (< 400 km) and have an unobstructed water path, the route is returned immediately
3. **Global Graph Routing** — The coordinates are connected to the precomputed ocean graph, and Dijkstra's algorithm finds the shortest path
4. **Chokepoint Detection** — The coarse route is scanned to identify which maritime chokepoints it traverses
5. **Regional Refinement** — A higher-resolution sub-graph is built within a corridor around the coarse route, producing a smoother and shorter path
6. **Validation** — Every segment of the refined route is checked against water polygons to ensure no land crossings

---

## 🤝 Contributing

Contributions are welcome! Here's how to get started:

1. **Fork** the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit your changes: `git commit -m "Add my feature"`
4. Push to the branch: `git push origin feature/my-feature`
5. Open a **Pull Request**

Please ensure all tests pass before submitting a PR.

---

<p align="center">
  Built with ☕ and geodesic math &nbsp;·&nbsp; <a href="https://github.com/suprithdotenv/maritime-route-engine">github.com/suprithdotenv/maritime-route-engine</a>
</p>
