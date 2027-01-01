# VoyageIQ Frontend

React 19 + TypeScript + Vite 8 + Tailwind CSS 4 + Leaflet client for the VoyageIQ FastAPI backend.
It plans real maritime routes (`POST /route/eta`), shows them on an interactive map, explains how
the ETA was produced (ML model vs. baseline vs. user speed), and lists the sea conditions along the route.
Voyage Analysis also shows a fuel estimate when the backend can produce one (it needs the vessel's engine power
and maximum speed, and is not given for ETAs based on a default speed). This is an engineering estimate
(ICCT/IMO bottom-up method) calculated from engine power, speed and route distance. It is not measured fuel
consumption and not a trained ML prediction.

## Run (Windows CMD)

Backend, from the project root:

```cmd
cd VoyageIQ
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Frontend, in a second terminal:

```cmd
cd VoyageIQ\frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000.

To let FastAPI serve the built app instead: run `npm run build`, restart the backend, and open http://127.0.0.1:8000/ui.

## Scripts

| Command             | What it does                                  |
| ------------------- | --------------------------------------------- |
| `npm run dev`       | Dev server on port 3000 with an `/api` proxy  |
| `npm run build`     | Type check, then production build in `dist/`  |
| `npm run typecheck` | TypeScript project check only                 |
| `npm run lint`      | oxlint                                        |
| `npm run preview`   | Serve `dist/` on port 4173 with the same proxy |

## Configuration

Copy `.env.example` to `.env.local` if you need to change anything:

- `VITE_API_BASE_URL`: empty (the default) calls the same origin under `/api`. The dev server proxies `/api` to
  `VITE_PROXY_TARGET`, and FastAPI also mounts every route under `/api` when it serves `/ui`. Set it to
  `http://127.0.0.1:8000` to call the backend directly (the backend allows CORS).
- `VITE_PROXY_TARGET`: proxy target for dev/preview (default `http://127.0.0.1:8000`).
- `VITE_ROUTE_TIMEOUT_MS`: client timeout for route requests (default 180000).
- `VITE_PLACE_SEARCH_URL`: Photon geocoder for live terminal/harbour search (default `https://photon.komoot.io`;
  `off` searches only the bundled port index).

## Structure

```
src/
  config.ts                 backend URL and timeouts
  types/api.ts              request/response types mirroring app/api/schemas.py
  services/api.ts           the only place that calls fetch; normalises errors (ApiError)
  lib/                      validation, formatting, ETA labels, geometry helpers
  state/                    voyage store (history in localStorage), backend status polling, toasts
  data/                     example voyages, port shortcuts, chokepoint marker positions
  components/
    layout/                 app shell, navigation, connection status
    map/VoyageMap.tsx       Leaflet map: backend route, pins, chokepoints, controls
    planner/                route planning form
    voyage/                 stats, ETA analytics, weather, route details, history
    ui/                     design-system primitives (Card, Stat, Badge, Button, fields)
  pages/                    Dashboard, Route Planner, Voyage Analysis, History, Saved Routes,
                            Environmental Insights, Settings, Help, Captain's Voyage Report
```

## Notes

- Route lines are drawn from the backend's `(lon, lat)` coordinates with no simplification. Longitudes are
  unwrapped so a route that crosses the antimeridian stays continuous.
- Short routes with a clear line of sight over water come back from the backend as two points; the map shows
  them as returned.
- Routing uses a HashRouter (`/#/plan`), so client routes also work under FastAPI's `/ui`, which has no SPA fallback.
- Recent voyages are stored only in this browser (localStorage, last 12).

## Port search (Origin / Destination)

The search box above each coordinate pair combines two sources. Picking a result fills that point's latitude and
longitude; typed text is never sent to the backend.

- **Port index** (`src/data/ports.generated.json`, lazy-loaded). It holds 3,463 ports from the World Port Index
  (NGA Pub 150) that lie within 40 km of the OSM water polygons the backend routes on. That removes inland river
  and lake ports such as Chicago and Toronto, while keeping estuary ports such as Rotterdam, Antwerp, Hamburg and
  Shanghai. To regenerate it, download `UpdatedPub150.csv` from https://msi.nga.mil/Publications/WPI, then run:

  ```cmd
  .venv\Scripts\python.exe frontend\scripts\build_port_index.py path\to\UpdatedPub150.csv
  ```
- **Photon (OpenStreetMap)**, queried after 3 letters with a 350 ms debounce. It returns only ferry terminals,
  harbours, marinas, piers and docks, and only those within 40 km of an indexed seaport. It fills gaps the
  port index does not list.

Port index positions mark the port as a whole, not a berth, and some are listed up to 40 km from sea water. The backend still snaps every point to navigable water and rejects points with no sea
connection.
