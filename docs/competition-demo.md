# Competition demonstration guide

## Readiness gate

Live analysis requires an Earth Engine-enabled Google Cloud project, local Earth Engine authentication, and a configured `EE_PROJECT_ID`. Start the backend and confirm `GET /api/v1/earth-engine/status` reports `available: true` before promising a live retrieval.

At the time this guide was prepared, the local backend reported `not_configured`, and the SQLite analysis store had zero records. No live analysis or result screenshot has therefore been verified. Do not describe the candidate example below as a successful result until it completes on the demonstration machine.

## Live workflow

1. Configure the root `.env` with your own `EE_PROJECT_ID`; keep `FRONTEND_ORIGIN=http://localhost:5173`. Do not commit `.env` or credentials.
2. From `backend`, activate the project virtual environment and run `earthengine authenticate` using the account authorized for the project.
3. Start FastAPI and Vite using the commands in the root [README](../README.md). Check `/api/v1/health`, `/api/v1/earth-engine/status`, and `/docs`.
4. In TerraWatch AI, open **Satellite explorer**. Draw a small polygon by clicking at least three boundary points on the map and selecting **Close area**, or enter/paste your own polygon coordinates or GeoJSON.
5. Select matching seasonal windows for the baseline and comparison. A candidate for a first try is **2022-01-01–2022-03-31** and **2023-01-01–2023-03-31** around the San Francisco Peninsula. This is a suggested query only; availability and cloud coverage have not been verified here.
6. Leave **Environmental indices**, **Land-cover comparison**, and **Change detection** selected, then select **Run analysis**.
7. Wait for a successful response. Inspect scene/observation counts, dates, valid coverage, cloud metadata, warnings, and seasonal comparability before interpreting any chart or change label. If imagery is insufficient, choose another period or region; do not infer a result from an empty response.
8. Review **Overview**, **Change analysis**, **Land-cover comparison**, and **Historical trends**. In the map, compare baseline and comparison layers. Treat Dynamic World as model predictions and change labels as screening interpretations, not confirmed causes.
9. Open **Evidence centre** and verify sources, observation metadata, resolution, quality warnings, parameters, and limitations.
10. Open **Environmental reports** and download the PDF. Check its generated analysis ID and periods, and ensure the report distinguishes observations, model predictions, interpretations, and uncertainties.
11. Copy and retain the generated analysis ID, along with `backend/data/analyses.sqlite3`, for a later replay. The ID is assigned after a successful analysis; it is not an input required to create one. The database is local and ignored by Git; do not upload private credentials with it.

## Saved-result replay when Earth Engine is unavailable

After a genuine analysis has been completed and saved, restart the application without Earth Engine access, paste its analysis ID into **Load analysis by ID**, and use the persisted overview, charts, evidence, JSON export, and PDF. These routes read the local SQLite response and do not rerun Earth Engine.

This is replay of prior real observations, not a new satellite retrieval. Temporary Earth Engine tile URLs may have expired, so imagery overlays can be missing. The PDF labels its AOI-outline fallback; the OpenStreetMap basemap still needs network access. No saved analysis is currently bundled, so this offline path becomes usable only after the live workflow has produced a record.

## No-service fallback

If Earth Engine cannot be configured, the website can still demonstrate its populated layouts:

1. Open **Overview** and select **Load sample data**.
2. Navigate through the dashboard, change, land-cover, trends, and evidence views. A persistent banner identifies the values as synthetic UI test inputs; they are not observations, predictions, measurements, or evidence.
3. Open **Satellite explorer**. The map shows the sample AOI outline over the basemap only; no satellite raster or analysis layer is loaded.
4. Open **Environmental reports**. PDF generation is disabled for sample mode. The optional JSON export is explicitly marked as synthetic sample data.
5. Select **Exit sample mode** to return to the empty workspace.

This mode makes no analysis API request, is not persisted, and must not be used to claim successful satellite analysis or as competition evidence. To demonstrate genuine environmental results, use the live Earth Engine workflow above or replay a previously saved real analysis. If neither is available, show the unavailable/empty state and state the limitation plainly.

## Scientific interpretation guardrails

- Prefer comparable seasonal windows and inspect valid coverage/cloud warnings.
- NDVI, NDBI, and NDMI are spectral indicators, not universal land-cover labels.
- Dynamic World values are model probabilities; they are not calibrated accuracy guarantees.
- Area measurements use the configured equal-area pixel grid; do not recalculate from longitude/latitude degrees.
- Report possible vegetation decline, potential built-up expansion, or insufficient evidence as appropriate. Do not claim confirmed deforestation or that observations establish a cause.
