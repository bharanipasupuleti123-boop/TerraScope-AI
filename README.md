# TerraScope AI

TerraScope AI is an environmental monitoring application. The backend provides Earth Engine status, Sentinel-2 acquisition and environmental indices, Dynamic World land-cover summaries, and an evidence-backed change-detection response.

## Overview

The React workspace lets an analyst draw a study area, compare two observation periods, inspect satellite-derived indices and Dynamic World land-cover predictions, review change evidence, and download a report. Live results come from Earth Engine. The Overview also offers an explicit **Load sample data** mode with synthetic UI test inputs; a persistent warning labels it, it never calls the analysis API or enters the saved-results store, and PDF generation is disabled for it. Sample values are not environmental measurements or evidence.

To run a real analysis, open **Satellite explorer**, draw an AOI on the map or open **Enter coordinates or paste GeoJSON** and provide your own polygon, then choose baseline/comparison dates and modules. This accepts newline-separated `longitude, latitude` pairs, a GeoJSON Polygon/Feature, or a single-feature GeoJSON FeatureCollection. A real request requires the backend to be running and Earth Engine to be configured and authenticated; the status is shown in the header and analysis form. Sample mode only demonstrates the UI and never substitutes for live observations.

![TerraScope AI overview empty state](docs/screenshots/workspace-empty-state.png)

*Workspace screenshot with no analysis loaded. It is an interface capture, not satellite evidence.*

![TerraScope AI satellite explorer](docs/screenshots/satellite-explorer-empty-state.png)

*Explorer screenshot showing the AOI drawing interface. No satellite analysis is loaded.*

See the [application architecture](docs/architecture.md) for the system flow, live-data workflow, and saved-analysis replay limitations.

## Requirements

- Python 3.12
- Node.js and npm
- A Google Cloud project with Earth Engine enabled and local Earth Engine authentication are required to run live satellite analyses. FastAPI startup, health checks, and automated tests do not require Earth Engine credentials.

The project targets Python 3.12. If it is not installed, `python -m venv .venv` uses the active Python interpreter for local smoke testing; Python 3.12 should be used for the project’s target runtime.

## Configuration

From the project root, create `.env` from the example if it does not already exist:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `EE_PROJECT_ID` to your Earth Engine-enabled Google Cloud project ID and keep `FRONTEND_ORIGIN` aligned with the frontend origin (default `http://localhost:5173`). For local development, the backend also allows the equivalent `localhost`/`127.0.0.1` loopback alias on the same port; other origins remain blocked. `MAX_AOI_AREA_SQUARE_KM` defaults to 10,000. `ANALYSIS_DATABASE_PATH` optionally changes the SQLite result-store location. The `DYNAMIC_WORLD_*` settings configure the default transition-analysis center, buffer radius, and comparison periods. `VITE_API_BASE_URL` is public frontend configuration and must not contain credentials. Earth Engine credentials are managed by the official local authentication flow; never put private credentials in `.env`, source code, or frontend configuration.

The checked-in `.env.example` deliberately leaves `EE_PROJECT_ID` blank. `.env` files and local SQLite databases are ignored by Git.

## Authenticate Earth Engine locally

1. Enable Earth Engine for your Google Cloud project and make sure the Google account you will authenticate has access to that project.
2. In PowerShell, from the project root, activate the backend environment and run the official Earth Engine authentication command:

   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   earthengine authenticate
   ```

   Complete the browser sign-in as the account that will run the backend.
3. In the root `.env` file, set `EE_PROJECT_ID` to the project ID. The project ID is configuration, not a credential.
4. Start the backend and check `http://127.0.0.1:8000/api/v1/earth-engine/status`. The response reports availability without returning credentials or the project ID.

The status check initializes the official Earth Engine Python API on first use and makes a lightweight server-side request to verify live connectivity. It does not retrieve satellite collections. Missing authentication, an inaccessible project, an Earth Engine API error, or a network failure is reported as an unavailable status; the FastAPI application and `/api/v1/health` continue to work.

## Run the application locally

Create the local environment file once from the project root if it does not already exist:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The default settings use SQLite and local file storage. Backend startup, health checks, and the sample workspace do not require AWS or Earth Engine credentials. To run live satellite analyses, complete the [configuration](#configuration) and [Earth Engine authentication](#authenticate-earth-engine-locally) steps first.

Keep the backend and frontend running in two separate PowerShell terminals.

### Terminal 1: backend

From the project root, create the virtual environment once, install the backend packages, and start FastAPI:

```powershell
cd backend
if (-not (Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The backend loads `.env` from the project root, even though these commands run from `backend`. Check `http://127.0.0.1:8000/api/v1/health` for service health, `http://127.0.0.1:8000/api/v1/earth-engine/status` for Earth Engine readiness, and `http://127.0.0.1:8000/docs` for the API documentation.

### Terminal 2: frontend

Open a second PowerShell terminal at the project root, install the npm packages, and start Vite:

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open the frontend at `http://127.0.0.1:5173`. Its default API URL points to the backend at `http://localhost:8000/api/v1`; set `VITE_API_BASE_URL` only if your backend uses a different address.

## Retrieve Sentinel-2 imagery

After authenticating Earth Engine, submit a GeoJSON Polygon and two non-overlapping date periods to `POST /api/v1/satellite/sentinel-2/retrieve`:

```json
{
  "area_of_interest": {
    "type": "Polygon",
    "coordinates": [[
      [-122.5, 37.7],
      [-122.4, 37.7],
      [-122.4, 37.8],
      [-122.5, 37.7]
    ]]
  },
  "baseline_period": {
    "start_date": "2022-01-01",
    "end_date": "2022-03-31"
  },
  "comparison_period": {
    "start_date": "2023-01-01",
    "end_date": "2023-03-31"
  },
  "dynamic_world_quality": {
    "max_scene_cloud_cover_percent": 35,
    "minimum_top1_probability": 0.5
  },
  "change_detection": {
    "ndvi_decline_threshold": 0.15,
    "vegetation_probability_decline_threshold": 0.15,
    "ndbi_increase_threshold": 0.15,
    "built_probability_increase_threshold": 0.15,
    "minimum_persistent_observations": 3,
    "minimum_persistence_fraction": 0.6,
    "minimum_valid_coverage_percent": 80
  }
}
```

Dates are inclusive. The API filters the `COPERNICUS/S2_SR_HARMONIZED` collection by AOI and dates, applies the Scene Classification Layer mask (retaining classes 4, 5, and 6), and creates a median composite for each period. It reports candidate image counts, first/last observation dates, mean scene-level cloud cover, and the share of the AOI with at least one valid observation. Empty periods and zero valid coverage are rejected; fewer than three candidate scenes or less than 80% valid coverage produce explicit warnings. These warning cutoffs are operational indicators, not confidence scores.

Both composites and coverage summaries use the Earth Engine-supported SR-ORG:6974 sinusoidal equal-area grid at 20 m, matching the native scale of SCL and Sentinel-2 SWIR bands. The response identifies each composite band’s native resolution; native 10 m bands are evaluated on the common 20 m grid. RGB map tiles use B4/B3/B2. The response includes Earth Engine tile URL templates and attribution for Leaflet; request fresh URLs rather than persisting the temporary map URLs. Different calendar-season windows are allowed but are reported as not directly season-matched.

## Environmental indices

The Sentinel-2 retrieval response also calculates NDVI `(B8 - B4) / (B8 + B4)`, NDBI `(B11 - B8) / (B11 + B8)`, and NDMI `(B8 - B11) / (B8 + B11)` for both period composites. Reflectance bands are cast to floating point before arithmetic. Pixels with zero denominators are masked, and source/SCL masks are preserved. Index rasters, statistics, and tile maps use the same AOI and SR-ORG:6974 20 m grid, including B11-based calculations.

Each period returns mean, median, minimum, maximum, valid-pixel count, an index visualization tile layer, and warnings where no index pixels are valid. Each index also includes two dated, period-midpoint summary points for downstream trend charts. They are summaries of the selected periods, not a continuous time series or trend estimate.

No universal vegetation, urbanization, or moisture classification thresholds are applied. The request may optionally provide `thresholds` with `ndvi`, `ndbi`, and/or `ndmi` values in `[-1, 1]`. An explicitly supplied value produces the share of valid pixels above it for each period; that measurement is exploratory and is not a validated land-cover classification or probability. Omitted thresholds remain unset. The fixed `[-1, 1]` map display range reflects the normalized-index scale and is not a classification threshold.

## Dynamic World land cover

The same retrieval endpoint queries `GOOGLE/DYNAMICWORLD/V1` for the AOI and both date periods. It preserves all nine model probability bands (water, trees, grass, flooded vegetation, crops, shrub and scrub, built area, bare ground, and snow and ice) and returns their period means, probability-weighted area summaries, valid coverage, observation counts, and Leaflet tile layers for modal labels and top-class probability. Land-cover statistics use an SR-ORG:6974 10 m grid, matching Dynamic World's native pixel size; these are separate from the Sentinel-2 index grid at 20 m.

Dynamic World observations are linked to `COPERNICUS/S2_HARMONIZED` scenes to apply a source-scene cloud-cover filter. `dynamic_world_quality.max_scene_cloud_cover_percent` defaults to 35%, and `minimum_top1_probability` defaults to 0.5. The latter is a configurable selection filter applied per pixel and observation, not a calibrated accuracy guarantee or universal scientific cutoff. The response echoes both settings and the SR-ORG:6974 10 m analysis grid. It reports candidate observations after scene filtering and the mean number contributing per valid pixel after the probability filter. Warnings are emitted below three candidate observations or 80% valid coverage; these are operational warning cutoffs, not validated confidence scores. Dynamic World includes its own cloud/shadow quality masking.

Per-class probability-weighted area is an expected area based on the model outputs, not a hard classified area. The reported mean top-class probability is the spatial mean of the per-pixel maximum in the period-mean probability composite. Possible vegetation-to-built transitions compare the modal labels from the two periods after quality filtering; they are not proof of deforestation, illegal construction, intent, or cause. The transition list includes only non-zero measured areas. A period with no observations or no pixels meeting the configured probability filter is reported as unavailable with a warning; the service does not synthesize missing results. Dynamic World map tiles include dataset attribution and, like the Sentinel-2 tiles, are temporary Earth Engine URLs.

### Pixel-level transition analysis

`POST /api/v1/satellite/dynamic-world/transitions` compares the dominant class from each period's mean Dynamic World probability bands on the common valid-pixel mask. By default, the request uses the configured Hyderabad point (longitude 78.4867, latitude 17.3850), a 5,000 m geodesic buffer, and November 1–December 1, 2024 versus November 1–December 1, 2025. All defaults are environment-backed and can be overridden in `.env`; a request may instead supply a valid `area_of_interest` polygon or a `center` pair and `buffer_radius_m`, plus custom periods and quality filters.

The endpoint returns an 81-cell transition matrix using `baseline_class_id * 9 + comparison_class_id`, every cell's measured area and share of common valid area, non-zero ranked transitions, priority vegetation/built/bare-ground transitions, period summaries, and tile layers for the two common-pixel class maps and categorical transition map. It also reports total study area, each period's valid area, common valid area, matrix-area total, and common valid coverage. All measured areas use `ee.Image.pixelArea()` reduced on the shared SR-ORG:6974 10 m grid. The matrix is checked for area conservation against common valid area; pixels missing from either period are excluded rather than counted as changes. Dynamic World class transitions are model-derived observations, not proof of deforestation, construction, or cause. If either period or the common valid mask is unavailable, the response marks the analysis unavailable and includes warnings rather than synthetic transitions.

### Dataset attribution

- **Sentinel-2 Surface Reflectance Harmonized** — European Union / ESA / Copernicus, Earth Engine asset `COPERNICUS/S2_SR_HARMONIZED`. See the [Earth Engine dataset catalog](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_S2_SR_HARMONIZED) and [Copernicus Sentinel data legal notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice).
- **Dynamic World V1** — produced for the Dynamic World Project by Google in partnership with National Geographic Society and the World Resources Institute; licensed CC BY 4.0. Required attribution: “This dataset is produced for the Dynamic World Project by Google in partnership with National Geographic Society and the World Resources Institute.” See the [Earth Engine dataset catalog](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1) and Brown et al., *Scientific Data* 9, 251 (2022), [doi:10.1038/s41597-022-01307-4](https://doi.org/10.1038/s41597-022-01307-4). Dynamic World contains modified Copernicus Sentinel data.
- **Basemap** — © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright); attribution is displayed on the map.

Google Earth Engine is the processing and delivery platform, not the producer of these source observations. Satellite map tile URLs are temporary.

## Environmental change detection

The retrieval response includes `change_detection`, which compares the selected Sentinel-2 composites and Dynamic World probability products. The service reuses the NDVI/NDBI formulas, reports comparison-minus-baseline changes for NDVI, NDBI, tree probability, aggregate vegetation probability, and built probability, and produces change-map tile layers. Raster area calculations and the 9×9 modal-label transition matrix use Earth Engine `pixelArea` on an SR-ORG:6974 20 m grid. Dynamic World probabilities are spatially averaged and modal labels use the mode reducer when they are brought to this shared grid for comparison with Sentinel-2 indices. Persistence support is evaluated against each comparison observation at Dynamic World's 10 m scale using 10 m baseline probability references; the support fraction is then averaged to 20 m and screened at a 50% majority threshold.

The request may override the `change_detection` parameters shown above. Defaults are screening heuristics, not universal scientific thresholds:

- Possible vegetation decline is screened where NDVI falls by at least 0.15 **or** Dynamic World tree/aggregate-vegetation probability falls by at least 0.15.
- Possible persistent vegetation loss requires NDVI and Dynamic World decline to agree, plus at least three quality-filtered comparison observations at a pixel, with the decline supported by at least 60% of its valid observations.
- Potential built-up expansion requires both NDBI and Dynamic World built probability to increase by at least 0.15. Its persistent subset additionally requires the built-probability increase to recur under the same observation-count and support-fraction rules.
- The transition matrix compares each period’s modal Dynamic World label, reports measured hectares and square kilometres for every class pair, and highlights the five largest non-zero transitions. Vegetation-or-bare-to-built area is reported separately.

These are configurable screening rules, not calibrated land-cover classifications. The response records the parameters, source observation dates/counts, mean cloud cover, valid coverage, season-window match, data sources, grid, warnings, and evidence factors. Evidence strength is an ordinal checklist of data availability, observation quality, temporal persistence, indicator agreement, and seasonal comparability—not a statistical probability. Different seasonal windows are reported as a potential confounder. “Insufficient evidence” means the configured analysis could not support a change label; absence of a label does not prove that no environmental change occurred. No result establishes deforestation, illegal construction, intent, or cause.

## Analysis API

The versioned API exposes:

- `GET /api/v1/health` for service health.
- `GET /api/v1/earth-engine/status` for Earth Engine readiness without returning credentials.
- `POST /api/v1/analyses` to run a comparison and persist its result.
- `POST /api/v1/satellite/dynamic-world/transitions` for a pixel-level 81-category Dynamic World transition comparison.
- `GET /api/v1/analyses/{analysis_id}` to retrieve a saved result by UUID.
- `GET /api/v1/analyses/{analysis_id}/report.pdf` to download a PDF report for a saved result.

Example request:

```json
{
  "area_of_interest": {
    "type": "Polygon",
    "coordinates": [[
      [-122.5, 37.7],
      [-122.4, 37.7],
      [-122.4, 37.8],
      [-122.5, 37.7]
    ]]
  },
  "baseline_start_date": "2022-01-01",
  "baseline_end_date": "2022-03-31",
  "comparison_start_date": "2023-01-01",
  "comparison_end_date": "2023-03-31",
  "requested_analysis_modules": ["indices", "land_cover", "change_detection"]
}
```

Module selection is honored: `indices`, `land_cover`, and `change_detection` computations run only when requested. Change detection internally uses Dynamic World data, but its standalone land-cover distribution is `null` unless `land_cover` was also selected. Results for unrequested modules are `null`, not zero or evidence of no change. Index thresholds, Dynamic World quality filters, and change-detection screening parameters can be supplied using the correspondingly named request fields.

Request validation checks coordinate ranges, polygon topology and closure, ordered non-overlapping date periods, a non-empty unique module selection, and AOI size. The AOI limit defaults to 10,000 km² and can be set with `MAX_AOI_AREA_SQUARE_KM`; input-area screening uses a spherical surface-area approximation. Measured affected areas in analysis results continue to use Earth Engine `pixelArea` on the equal-area grid. Earth Engine work occurs during the `POST`, never at application startup. API write bodies are limited to 1,000,000 bytes; oversized requests return a structured `413` error. The API has no file-upload endpoints. Results are saved in SQLite at `backend/data/analyses.sqlite3` by default; `ANALYSIS_DATABASE_PATH` can override the database path.

The response includes the analysis UUID, selected region and periods, a spherical estimate of the AOI area, source-specific spatial resolutions, satellite quality metadata, NDVI/NDBI/NDMI results, land-cover summaries, change detections, measured areas, map tile references, evidence factors, and limitations. Affected change areas remain Earth Engine `pixelArea` measurements on the equal-area grid. Earth Engine tile URLs are temporary and can expire before a later `GET`. Validation errors return `422`, missing observations return `422`, unavailable Earth Engine access returns `503`, Earth Engine timeouts return `504`, retrieval failures return `502`, and unknown analysis IDs return `404`. The interactive OpenAPI UI is available at `/docs`.

## Download environmental reports

After an analysis has completed, `GET /api/v1/analyses/{analysis_id}/report.pdf` returns an attachment PDF. The report uses the saved analysis response without rerunning satellite processing. It includes the AOI and observation periods, satellite sources and quality metadata, NDVI/NDBI/NDMI summaries, Dynamic World model outputs, possible change interpretations, affected areas, evidence strength, limitations, and a UTC generation timestamp. Index and land-cover charts use only values present in the saved analysis; missing or unrequested results are identified rather than filled with zeros.

The report attempts to embed a small Sentinel-2 true-color tile preview from the analysis's temporary Earth Engine map URL. If that URL has expired or is unavailable, the PDF shows the AOI boundary without a satellite basemap and labels that fallback. Map tile URLs and their temporary access tokens are not printed in the PDF. The AOI diagram is not used to calculate affected area; reported change areas remain Earth Engine pixel-area measurements on the equal-area grid. Dynamic World outputs are explicitly identified as model predictions, evidence strength is ordinal rather than a probability, and satellite observations do not establish cause.

After a real analysis completes, its generated analysis ID appears in the overview; copy and retain it to reopen the saved result later. It is not required to create a new analysis. The frontend's **Environmental reports** view then offers the formatted PDF and original JSON export. PDF generation uses the saved backend analysis and is unavailable for synthetic sample mode. The PDF endpoint is documented in the FastAPI OpenAPI page at `/docs`.

## Saved-analysis replay

Completed real analyses are persisted in SQLite (`backend/data/analyses.sqlite3` by default). After creating an analysis while Earth Engine is available, retain the database file and analysis ID. The frontend can load that saved result later through **Load analysis by ID**; reading the saved metrics and generating its PDF do not rerun Earth Engine. This is the offline replay path for genuine analyses. No real saved satellite analysis is bundled. Temporary Earth Engine map URLs can expire, so an offline replay may show the saved metrics and evidence while satellite overlays are unavailable; the PDF then labels its AOI-outline fallback. The OpenStreetMap basemap itself requires network access.

The separate website sample mode is only for checking populated layouts: its synthetic values are prominently marked, are not persisted, and cannot be used to generate a PDF report. It does not provide offline environmental results.

## Live analysis checklist

Choose an area of interest and observation periods that match your use case. Confirm Earth Engine availability, imagery coverage, and data-quality warnings before interpreting results. Treat model outputs and change interpretations as supporting evidence, and review the reported limitations alongside each result.

## Run tests and checks

Run backend tests from the project root:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Run frontend tests, lint, and the TypeScript-checked production build from the project root:

```powershell
cd frontend
npm test
npm run lint
npm run build
```

## Current scope

- FastAPI application with a health endpoint and frontend-origin-restricted CORS.
- React, TypeScript, and Vite frontend with a backend connectivity indicator.
- Lazy Earth Engine initialization and an authenticated-service status endpoint.
- Sentinel-2 baseline/comparison acquisition with SCL masking, coverage metadata, warnings, and Leaflet tile URLs.
- NDVI, NDBI, and NDMI calculations with masked summaries, map layers, optional caller thresholds, and trend-ready period summaries.
- Dynamic World baseline/comparison probability summaries, quality-filtered modal-label maps, and cautious vegetation-to-built transition measurements.
- Integrated NDVI/NDBI and Dynamic World change screening with persistence measures, equal-area transition tables, map layers, and ordinal evidence factors.
- Validated analysis REST endpoints with selective module execution, stable-ID retrieval, and selectable SQLite or DynamoDB persistence with paginated history.
- Evidence-backed PDF reports generated from saved analyses, JSON exports, and local or private S3 artifact storage with safe download references.
## AWS integration

AWS integrations are optional. The default configuration uses local report/export files and SQLite and makes no AWS SDK calls. The backend uses `boto3` and its standard credential provider chain; it does not accept or store access keys in application configuration. Local development can continue without AWS credentials. Install backend dependencies with `python -m pip install -r requirements.txt` before selecting an AWS backend.

Configure the backend with these environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `AWS_REGION` | `ap-south-1` | Region used for S3 and DynamoDB clients. |
| `AWS_S3_BUCKET` | empty | Existing private bucket for generated PDF reports and JSON analysis exports. |
| `AWS_DYNAMODB_TABLE` | empty | Existing table for analysis results, failure status, and history metadata. |
| `STORAGE_BACKEND` | `local` | `local` or `s3`; controls report and export storage. |
| `ANALYSIS_REPOSITORY` | `sqlite` | `sqlite` or `dynamodb`; controls analysis metadata and history persistence. |

To keep local behavior, leave `STORAGE_BACKEND=local` and `ANALYSIS_REPOSITORY=sqlite`. The application does not initialize boto3 clients in local mode. Selecting `s3` requires `AWS_S3_BUCKET`; selecting `dynamodb` requires `AWS_DYNAMODB_TABLE`. Missing credentials, missing resources, and IAM permission errors return explicit service errors instead of reporting a successful write.

### S3 resources and access

Create the bucket yourself in `AWS_REGION`. Keep S3 Block Public Access enabled and do not add a public bucket policy. The application never sets an object ACL. The workload identity needs only the actions required for its workflow, typically `s3:PutObject` and `s3:GetObject` on the application prefix `analyses/*`; bucket-level listing is not used. Configure bucket default encryption and lifecycle/retention rules to match your data policy.

`GET /api/v1/analyses/{analysis_id}/report.pdf` stores the generated report and still returns the PDF response. `GET /api/v1/analyses/{analysis_id}/export.json` stores and returns the saved analysis JSON. Both responses include object key, storage backend, ETag, and a download reference. `GET /api/v1/analyses/{analysis_id}/artifacts/report/metadata` and `GET /api/v1/analyses/{analysis_id}/artifacts/export/metadata` return object metadata as JSON. In S3 mode the reference is a time-limited presigned GET URL (15 minutes by default); in local mode it is an application download path. The bucket remains private.

### DynamoDB table and history index

Create a DynamoDB table in `AWS_REGION` with string partition key `analysis_id` and no sort key. The stable analysis UUID is the key, so `GET /api/v1/analyses/{analysis_id}` is a direct strongly consistent lookup. Add a global secondary index named `analysis-history-index` with string partition key `history_partition`, string sort key `history_sort_key`, and `ProjectionType=ALL` (or project at least `created_at`, `status`, and `error_code`). The repository writes `history_partition=ANALYSIS` and a UTC timestamp plus analysis ID in `history_sort_key`; `GET /api/v1/analyses/history` queries this index newest first and paginates without a table scan. The table stores the serialized completed response or a failed status and safe error summary. The backend does not create or migrate DynamoDB resources.

### Credentials and IAM roles

For local AWS testing, use an AWS CLI profile or another supported provider-chain source (for example, environment-based credentials or IAM Identity Center). For deployed workloads, attach an IAM role to the compute service. Do not put AWS access keys in `.env`, source control, or frontend configuration. The DynamoDB workload identity needs `dynamodb:DescribeTable`, `dynamodb:GetItem`, `dynamodb:PutItem`, and `dynamodb:Query` on the configured table and its history index. Restrict the role to the selected bucket prefix and DynamoDB table/index. Resource names and IAM policies must match the deployed resources; verify them in an AWS test account before enabling cloud modes in production.
