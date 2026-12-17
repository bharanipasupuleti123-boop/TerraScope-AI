You are working on TerraWatch AI, an AI-assisted satellite-based environmental monitoring application for the Doomsnight 2026 Tier 2 problem statement.

Read and follow these instructions for every future development task.

TECHNOLOGY STACK:

Backend:

- Python 3.12
- FastAPI
- Google Earth Engine Python API
- NumPy
- Pandas
- GeoPandas
- Shapely
- Scikit-learn
- SQLite
Satellite data:

- Sentinel-2 Surface Reflectance Harmonized: COPERNICUS/S2_SR_HARMONIZED
- Dynamic World: GOOGLE/DYNAMICWORLD/V1
- Landsat may be used for optional historical analysis.
- ERA5-Land may be used for optional climate context.
Frontend:

- React
- TypeScript
- Vite
- HTML5
- CSS3
- Leaflet / React-Leaflet
- Chart.js
Testing:

- Pytest for backend.
- Vitest for frontend.
DESIGN THEME:

The interface must follow a professional environmental technology theme inspired by the NatureLens presentation.

Primary background: #f7f8f5
Primary forest green: #174B35
Secondary green: #52765A
Light green: #E5EDE5
Text: #26352B
Muted text: #758176
Borders: #DDE4DC

Design requirements:

- Modern environmental intelligence dashboard.
- Clean, minimal and professional.
- Consistent spacing and typography.
- Subtle rounded cards.
- Clear data visualizations.
- Properly designed satellite maps.
- Responsive desktop and mobile layouts.
- Avoid excessive gradients, neon colors and unnecessary animations.
- Do not use Streamlit.
SCIENTIFIC REQUIREMENTS:

1. Use genuine satellite observations.
2. Support geographical area and observation-date selection.
3. Apply cloud and cloud-shadow masking.
4. Prefer comparable seasonal observation periods.
5. Calculate NDVI, NDBI and NDMI where appropriate.
6. Perform multi-temporal land-cover comparison.
7. Use Dynamic World class probabilities carefully.
8. Calculate affected geographical area using appropriate spatial measurements.
9. Track data sources, observation dates, image quality and analysis parameters.
10. Report missing or insufficient satellite observations.
11. Distinguish vegetation decline, possible forest disturbance and urban expansion.
12. Never automatically label every vegetation decline as deforestation.
13. Never claim satellite observations prove that climate change caused a particular environmental change.
14. Do not present unvalidated scores as statistical probabilities.
15. Clearly distinguish observed measurements, model predictions and possible interpretations.
IMPLEMENTATION RULES:

- Write modular, maintainable Python and TypeScript.
- Separate APIs, data services, analysis algorithms and UI components.
- Never hardcode API credentials or secrets.
- Use environment variables.
- Include useful error handling and logging.
- Validate geographical coordinates and date ranges.
- Avoid unnecessary dependencies.
- Do not introduce placeholder statistics as real results.
- Any demonstration data must be explicitly labelled as sample data.
- Do not rewrite unrelated existing files.
- Do not delete working features without justification.
- Write tests for important algorithms.
- Verify library APIs rather than inventing method names.
- Do not claim that a feature works until it has been tested.
DEVELOPMENT APPROACH:

Build the project in small, independently testable stages.

Do not generate the complete application in one operation.

Before implementing any major feature, inspect the existing project and explain the files that need to be changed.

When finished, report:

- Files created.
- Files modified.
- Dependencies added.
- Commands required to run.
- Tests executed.
- Known limitations.
Follow the official problem statement and keep the implementation focused on satellite-based environmental monitoring.
