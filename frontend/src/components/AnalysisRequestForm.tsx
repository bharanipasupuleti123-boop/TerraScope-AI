import { useState, type FormEvent } from 'react'

import type {
  AnalysisModule,
  AnalysisRequest,
  EarthEngineStatus,
  GeoJSONPolygon,
} from '../types/analysis'
import {
  estimatePolygonAreaSquareKilometres,
  parseAreaOfInterestInput,
} from '../services/geo'
import { getAnalysisFormError } from '../services/analysis-validation'

interface AnalysisRequestFormProps {
  areaOfInterest: GeoJSONPolygon | null
  onClearArea: () => void
  onAreaSelected: (area: GeoJSONPolygon) => void
  onSubmit: (request: AnalysisRequest) => void
  isRunning: boolean
  error: string | null
  earthEngineStatus: EarthEngineStatus | null
  maxAoiAreaSquareKm: number | null
  configError: string | null
}

const moduleOptions: Array<{ value: AnalysisModule; label: string; detail: string }> = [
  { value: 'indices', label: 'Environmental indices', detail: 'NDVI, NDBI and NDMI' },
  { value: 'land_cover', label: 'Land-cover comparison', detail: 'Dynamic World class probabilities' },
  { value: 'change_detection', label: 'Change detection', detail: 'Vegetation and built-up screening' },
]

function formatAreaInput(area: GeoJSONPolygon | null): string {
  if (!area) return ''
  if (area.coordinates.length > 1) return JSON.stringify(area, null, 2)
  return area.coordinates[0]
    .slice(0, -1)
    .map(([longitude, latitude]) => `${longitude}, ${latitude}`)
    .join('\n')
}

export function AnalysisRequestForm({
  areaOfInterest,
  onClearArea,
  onAreaSelected,
  onSubmit,
  isRunning,
  error,
  earthEngineStatus,
  maxAoiAreaSquareKm,
  configError,
}: AnalysisRequestFormProps) {
  const [baselineStart, setBaselineStart] = useState('')
  const [baselineEnd, setBaselineEnd] = useState('')
  const [comparisonStart, setComparisonStart] = useState('')
  const [comparisonEnd, setComparisonEnd] = useState('')
  const [modules, setModules] = useState<AnalysisModule[]>([
    'indices',
    'land_cover',
    'change_detection',
  ])
  const [formError, setFormError] = useState<string | null>(null)
  const [areaInput, setAreaInput] = useState<{
    selectedArea: GeoJSONPolygon | null
    value: string
  } | null>(null)
  const [areaInputError, setAreaInputError] = useState<string | null>(null)
  const areaInputValue =
    areaInput?.selectedArea === areaOfInterest
      ? areaInput.value
      : formatAreaInput(areaOfInterest)
  const estimatedArea = estimatePolygonAreaSquareKilometres(areaOfInterest)
  const [todayLocal] = useState(() => {
    const today = new Date()
    return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
  })

  function applyAreaInput() {
    setAreaInputError(null)
    try {
      onAreaSelected(parseAreaOfInterestInput(areaInputValue))
    } catch (error: unknown) {
      setAreaInputError(
        error instanceof Error ? error.message : 'The area of interest could not be read.',
      )
    }
  }

  function toggleModule(module: AnalysisModule) {
    setModules((current) =>
      current.includes(module)
        ? current.filter((value) => value !== module)
        : [...current, module],
    )
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    const validationError = getAnalysisFormError({
      areaOfInterest,
      modules,
      baselineStart,
      baselineEnd,
      comparisonStart,
      comparisonEnd,
      maxAoiAreaSquareKm,
      today: todayLocal,
    })
    if (validationError) {
      setFormError(validationError)
      return
    }

    if (!areaOfInterest) return
    onSubmit({
      area_of_interest: areaOfInterest,
      baseline_start_date: baselineStart,
      baseline_end_date: baselineEnd,
      comparison_start_date: comparisonStart,
      comparison_end_date: comparisonEnd,
      requested_analysis_modules: modules,
    })
  }

  return (
    <form
      aria-busy={isRunning}
      className="request-form"
      onSubmit={submit}
    >
      <div className="section-heading section-heading--compact">
        <div>
          <p className="eyebrow">NEW ANALYSIS</p>
          <h2>Define your comparison</h2>
        </div>
        <span className="step-count">01 / 03</span>
      </div>

      <section className="form-block">
        <div className="form-block-heading">
          <span className="step-number">1</span>
          <div>
            <h3>Area of interest</h3>
            <p>Draw a boundary on the map or enter your own coordinates.</p>
          </div>
        </div>
        <div className={`selection-summary${areaOfInterest ? ' selection-summary--ready' : ''}`}>
          <span className="selection-indicator" aria-hidden="true" />
          <span>
            {areaOfInterest
              ? `${areaOfInterest.coordinates[0].length - 1} boundary vertices selected`
              : 'No region selected'}
          </span>
          {areaOfInterest && (
            <button
              className="text-button"
              onClick={() => {
                setAreaInput(null)
                setAreaInputError(null)
                onClearArea()
              }}
              type="button"
            >
              Clear
            </button>
          )}
        </div>
        {estimatedArea !== null && (
          <p className="area-estimate" role="status">
            Estimated AOI area <strong>{estimatedArea.toLocaleString(undefined, { maximumFractionDigits: 2 })} km²</strong>
            <span>
              {maxAoiAreaSquareKm === null
                ? 'The API validates its configured maximum before processing.'
                : `API maximum: ${maxAoiAreaSquareKm.toLocaleString()} km².`}
            </span>
          </p>
        )}
        {configError && (
          <p className="field-hint" role="status">
            {configError} The backend will still enforce its configured limit.
          </p>
        )}
        <details className="coordinate-input">
          <summary>Enter coordinates or paste GeoJSON</summary>
          <label htmlFor="area-of-interest-input">
            Polygon boundary
            <textarea
              id="area-of-interest-input"
              onChange={(event) => {
                setAreaInput({
                  selectedArea: areaOfInterest,
                  value: event.target.value,
                })
                setAreaInputError(null)
              }}
              placeholder={'-122.5, 37.7\n-122.4, 37.7\n-122.4, 37.8'}
              rows={4}
              value={areaInputValue}
            />
          </label>
          <p className="field-hint">
            Enter longitude, latitude pairs on separate lines, or paste a GeoJSON Polygon/Feature. The first point is closed automatically.
          </p>
          <button className="button button--small" onClick={applyAreaInput} type="button">
            Apply area
          </button>
          {areaInputError && <p className="form-error" role="alert">{areaInputError}</p>}
        </details>
        <p className="field-hint">Polygon geometry and the configured maximum area are validated before satellite processing.</p>
      </section>

      <section className="form-block">
        <div className="form-block-heading">
          <span className="step-number">2</span>
          <div>
            <h3>Observation periods</h3>
            <p>Use comparable seasons where possible.</p>
          </div>
        </div>
        <div className="period-inputs">
          <fieldset className="period-fieldset">
            <legend>Baseline</legend>
            <label>
              Start date
              <input
                onChange={(event) => setBaselineStart(event.target.value)}
                max={todayLocal}
                required
                type="date"
                value={baselineStart}
              />
            </label>
            <label>
              End date
              <input
                onChange={(event) => setBaselineEnd(event.target.value)}
                max={todayLocal}
                required
                type="date"
                value={baselineEnd}
              />
            </label>
          </fieldset>
          <fieldset className="period-fieldset">
            <legend>Comparison</legend>
            <label>
              Start date
              <input
                onChange={(event) => setComparisonStart(event.target.value)}
                max={todayLocal}
                required
                type="date"
                value={comparisonStart}
              />
            </label>
            <label>
              End date
              <input
                onChange={(event) => setComparisonEnd(event.target.value)}
                max={todayLocal}
                required
                type="date"
                value={comparisonEnd}
              />
            </label>
          </fieldset>
        </div>
        {baselineStart && baselineEnd && comparisonStart && comparisonEnd && (
          <p className="period-selection-summary" aria-live="polite">
            Baseline: <strong>{baselineStart} — {baselineEnd}</strong>
            <span aria-hidden="true"> · </span>
            Comparison: <strong>{comparisonStart} — {comparisonEnd}</strong>
          </p>
        )}
      </section>

      <section className="form-block form-block--last">
        <div className="form-block-heading">
          <span className="step-number">3</span>
          <div>
            <h3>Analysis modules</h3>
            <p>Only selected modules are processed.</p>
          </div>
        </div>
        <div className="module-options">
          {moduleOptions.map((option) => (
            <label className="module-option" key={option.value}>
              <input
                checked={modules.includes(option.value)}
                onChange={() => toggleModule(option.value)}
                type="checkbox"
              />
              <span className="module-checkbox" aria-hidden="true" />
              <span className="module-copy">
                <strong>{option.label}</strong>
                <small>{option.detail}</small>
              </span>
            </label>
          ))}
        </div>
      </section>

      {(formError || error) && (
        <p className="form-error" role="alert">
          {formError ?? error}
        </p>
      )}
      {earthEngineStatus && !earthEngineStatus.available && (
        <div className="analysis-prerequisite" role="status">
          <strong>Live satellite analysis is not ready</strong>
          <p>{earthEngineStatus.message}</p>
          <small>
            You can enter your own area and dates here. Real results require a running backend and authorized Earth Engine project; sample values are not used for live analysis.
          </small>
        </div>
      )}
      <button
        className="button button--primary run-analysis-button"
        disabled={isRunning || !areaOfInterest || modules.length === 0}
        type="submit"
      >
        {isRunning ? (
          <>
            <span className="button-spinner" aria-hidden="true" />
            Analysing satellite observations
          </>
        ) : (
          <>
            Run analysis
            <span aria-hidden="true">→</span>
          </>
        )}
      </button>
      {isRunning && (
        <div className="analysis-progress" aria-live="polite" role="status">
          <span className="progress-indicator" aria-hidden="true" />
          <span>
            Submitting to Earth Engine. Larger areas and date windows may take
            longer to process.
          </span>
        </div>
      )}
      <p className="form-footnote">Enter your own region and dates. Analysis uses real Earth Engine observations; processing requires a running backend and configured Earth Engine access.</p>
    </form>
  )
}
