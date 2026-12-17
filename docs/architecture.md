# TerraWatch AI architecture

## Request and data flow

```mermaid
flowchart LR
    Browser[React + TypeScript UI] -->|JSON over REST| API[FastAPI v1]
    Browser -->|Map layers| EEtiles[Temporary Earth Engine tile URLs]
    Browser -->|Basemap| OSM[OpenStreetMap tiles]
    API --> Config[Environment settings]
    API --> Orchestrator[Analysis orchestration]
    Orchestrator --> Sentinel[Sentinel-2 service]
    Orchestrator --> Indices[Environmental index service]
    Orchestrator --> DynamicWorld[Dynamic World service]
    Orchestrator --> Change[Change detection service]
    Sentinel --> EE[Google Earth Engine]
    Indices --> EE
    DynamicWorld --> EE
    Change --> EE
    Orchestrator --> Store[(SQLite saved analyses)]
    API --> Reports[ReportLab PDF service]
    Reports --> Store
```

Earth Engine work is lazy: importing and starting FastAPI does not authenticate or retrieve collections. A submitted analysis triggers the server-side Earth Engine operations. Private Earth Engine credentials remain on the backend host.

## Backend modules

| Location | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI application, versioned router and frontend-origin CORS. |
| `backend/app/core/config.py` | Environment-backed settings and local `.env` loading. |
| `backend/app/api/routes/` | Health, Earth Engine status, direct Sentinel-2 retrieval, analysis submission/retrieval, and PDF endpoints. |
| `backend/app/schemas/` | Pydantic request/response validation and AOI/date constraints. |
| `backend/app/services/earth_engine_service.py` | Lazy Earth Engine initialization and safe availability errors. |
| `backend/app/services/satellite_service.py` | Sentinel-2 filtering, SCL masking, composites, observation quality, and tile metadata. |
| `backend/app/services/analysis_service.py` | NDVI, NDBI, and NDMI Earth Engine expressions and summaries. |
| `backend/app/services/land_cover_service.py` | Dynamic World probabilities, quality filtering, and class summaries. |
| `backend/app/services/change_detection_service.py` | Indicator comparisons, persistence screening, transition areas, and ordinal evidence. |
| `backend/app/services/analysis_orchestration_service.py` | Runs selected modules and assembles the persisted analysis response. |
| `backend/app/services/analysis_store.py` | SQLite storage and retrieval of completed response JSON. |
| `backend/app/services/report_service.py` | PDF generation from saved results; does not rerun satellite analysis. |
| `backend/tests/` | Pytest coverage, with Earth Engine calls mocked for offline unit/API tests. |

Analysis computations stay in Earth Engine; the backend does not download full image collections into local memory. Sentinel-2 composites and indices use the shared 20 m SR-ORG:6974 sinusoidal equal-area grid. Dynamic World summaries use a 10 m SR-ORG:6974 grid; change-area measurements use equal-area pixel-area calculations.

## Frontend modules

| Location | Responsibility |
| --- | --- |
| `frontend/src/pages/WorkspacePage.tsx` | Workspace navigation, request submission, status display, and saved-analysis loading. |
| `frontend/src/components/AnalysisRequestForm.tsx` | AOI, dates, and module form; supports map selection or user-entered coordinates/GeoJSON. |
| `frontend/src/services/geo.ts` | Area estimates and validation/parser for user-provided polygon coordinates. |
| `frontend/src/components/MapExplorer.tsx` | Leaflet map, polygon drawing, layer selection, and period comparison. |
| `frontend/src/components/AnalysisCharts.tsx` | Chart.js views derived from returned analysis fields. |
| `frontend/src/components/AnalysisViews.tsx` | Overview, change, land-cover, trends, evidence, and report screens. |
| `frontend/src/data/sampleAnalysis.ts` | Clearly labelled synthetic UI fixture; not sent to the backend or stored as an analysis. |
| `frontend/src/services/api.ts` | Typed REST calls and PDF download handling. |
| `frontend/src/types/analysis.ts` | API request/response contracts. |
| `frontend/src/App.css`, `frontend/src/index.css` | Responsive NatureLens-inspired visual system. |

The frontend reads `VITE_API_BASE_URL` (default `http://localhost:8000/api/v1`). It never receives Earth Engine credentials.

## Configuration and persistence

| Variable | Required | Purpose |
| --- | --- | --- |
| `EE_PROJECT_ID` | For live Earth Engine operations | Google Cloud project with Earth Engine access; project ID is not a credential. |
| `FRONTEND_ORIGIN` | No | Exact browser origin allowed by CORS; default `http://localhost:5173`. |
| `MAX_AOI_AREA_SQUARE_KM` | No | Input AOI limit; default `10000`. |
| `ANALYSIS_DATABASE_PATH` | No | SQLite file path; default `backend/data/analyses.sqlite3`. |
| `VITE_API_BASE_URL` | No | Public frontend API base URL; default `http://localhost:8000/api/v1`. |

Earth Engine authentication uses the official local Earth Engine credential flow. Do not check in credential JSON files or paste secrets into the frontend. Root `.env` files and SQLite databases are ignored by Git.

## Analysis lifecycle and offline replay

1. The user draws a polygon or enters their own GeoJSON/longitude-latitude pairs. The browser validates required form fields and sends that AOI, two periods, and selected module names to `POST /api/v1/analyses`.
2. FastAPI validates geometry/date/area limits and invokes only the selected analysis modules.
3. Services query Earth Engine collections, report observation quality and warnings, create derived measurements, and return temporary map tile references.
4. The assembled response is stored in SQLite and returned with an analysis UUID.
5. The successful response includes a generated analysis ID. `GET /api/v1/analyses/{analysis_id}` reads that stored response without Earth Engine; the report endpoint generates a PDF from the saved response. The ID is only needed to reopen an earlier analysis, not to submit a new one.

This makes saved measurements and evidence replayable without Earth Engine after a live run. The repository contains no saved real analysis or offline satellite dataset. The frontend does include an explicitly labelled synthetic fixture for interface testing; it is not sent to the API, persisted, rendered as satellite imagery, or eligible for PDF report generation. Earth Engine visualization URLs can expire, so old map overlays may no longer load; the PDF has an explicitly labelled AOI-outline fallback. OpenStreetMap basemap tiles require network access.

## REST endpoints

- `GET /api/v1/health`
- `GET /api/v1/earth-engine/status`
- `POST /api/v1/satellite/sentinel-2/retrieve`
- `POST /api/v1/analyses`
- `GET /api/v1/analyses/{analysis_id}`
- `GET /api/v1/analyses/{analysis_id}/report.pdf`

Interactive API documentation is served at `/docs`.
