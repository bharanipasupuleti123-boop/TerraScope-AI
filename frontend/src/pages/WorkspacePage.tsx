import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react'

import { AnalysisRequestForm } from '../components/AnalysisRequestForm'
import { ConnectionStatus } from '../components/ConnectionStatus'
import { SidebarNavigation, type WorkspaceSection } from '../components/SidebarNavigation'
import { SAMPLE_ANALYSIS, SAMPLE_DATA_NOTICE } from '../data/sampleAnalysis'
import { readAnalysisHistory, writeAnalysisHistory } from '../services/analysis-history'
import {
  createAnalysis,
  fetchAnalysis,
  fetchEarthEngineStatus,
  fetchPublicConfig,
} from '../services/api'
import type {
  AnalysisRequest,
  AnalysisResponse,
  EarthEngineStatus,
  GeoJSONPolygon,
} from '../types/analysis'

const AnalysisViews = lazy(() =>
  import('../components/AnalysisViews').then((module) => ({
    default: module.AnalysisViews,
  })),
)
const MapExplorer = lazy(() =>
  import('../components/MapExplorer').then((module) => ({
    default: module.MapExplorer,
  })),
)

const sectionTitles: Record<WorkspaceSection, string> = {
  overview: 'Overview',
  'analysis-report': 'Analysis report',
  'new-analysis': 'New analysis',
  'monitoring-map': 'Monitoring map',
  history: 'Analysis history',
  reports: 'Reports',
  methodology: 'Methodology',
  change: 'Change analysis',
  'land-cover': 'Land-cover comparison',
  trends: 'Index summaries',
  evidence: 'Evidence and provenance',
}

function NavigationActiveSection(section: WorkspaceSection): WorkspaceSection {
  return ['change', 'land-cover', 'trends', 'evidence'].includes(section)
    ? 'overview'
    : section
}

export function WorkspacePage() {
  const [activeSection, setActiveSection] = useState<WorkspaceSection>('overview')
  const [areaOfInterest, setAreaOfInterest] = useState<GeoJSONPolygon | null>(null)
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null)
  const [isSampleAnalysis, setIsSampleAnalysis] = useState(false)
  const [isRunning, setIsRunning] = useState(false)
  const [isLoadingSaved, setIsLoadingSaved] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [savedHistory] = useState(readAnalysisHistory)
  const [historyWarning, setHistoryWarning] = useState<string | null>(savedHistory.warning)
  const [analysisIdInput, setAnalysisIdInput] = useState('')
  const [earthEngineStatus, setEarthEngineStatus] = useState<EarthEngineStatus | null>(null)
  const [maxAoiAreaSquareKm, setMaxAoiAreaSquareKm] = useState<number | null>(null)
  const [configError, setConfigError] = useState<string | null>(null)
  const submissionInFlight = useRef(false)
  const [analysisHistory, setAnalysisHistory] = useState<AnalysisResponse[]>(
    savedHistory.analyses,
  )

  useEffect(() => {
    let active = true
    fetchPublicConfig()
      .then(({ max_aoi_area_square_km }) => {
        if (active) setMaxAoiAreaSquareKm(max_aoi_area_square_km)
      })
      .catch((error: unknown) => {
        if (active) {
          setConfigError(
            error instanceof Error
              ? error.message
              : 'The configured area limit could not be loaded.',
          )
        }
      })
    fetchEarthEngineStatus()
      .then((status) => {
        if (active) setEarthEngineStatus(status)
      })
      .catch(() => {
        if (active) setEarthEngineStatus(null)
      })
    return () => {
      active = false
    }
  }, [])

  function rememberAnalysis(result: AnalysisResponse) {
    const next = [
      result,
      ...analysisHistory.filter((item) => item.analysis_id !== result.analysis_id),
    ].sort((first, second) => second.created_at.localeCompare(first.created_at))
    setAnalysisHistory(next)
    try {
      writeAnalysisHistory(next)
      setHistoryWarning(null)
    } catch {
      setHistoryWarning(
        'This analysis is available for the current session, but browser storage could not save it for later.',
      )
    }
  }

  async function runAnalysis(request: AnalysisRequest) {
    if (submissionInFlight.current) return
    submissionInFlight.current = true
    setIsRunning(true)
    setAnalysisError(null)
    setLoadError(null)
    try {
      const result = await createAnalysis(request)
      rememberAnalysis(result)
      setAnalysis(result)
      setIsSampleAnalysis(false)
      setAreaOfInterest(result.selected_region)
      setAnalysisIdInput(result.analysis_id)
      setActiveSection('analysis-report')
    } catch (error: unknown) {
      setAnalysisError(
        error instanceof Error ? error.message : 'The analysis request failed.',
      )
    } finally {
      submissionInFlight.current = false
      setIsRunning(false)
    }
  }

  async function loadSavedAnalysis(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const analysisId = analysisIdInput.trim()
    if (!analysisId) return
    setIsLoadingSaved(true)
    setLoadError(null)
    try {
      const result = await fetchAnalysis(analysisId)
      rememberAnalysis(result)
      setAnalysis(result)
      setIsSampleAnalysis(false)
      setAreaOfInterest(result.selected_region)
      setActiveSection('analysis-report')
    } catch (error: unknown) {
      setLoadError(
        error instanceof Error ? error.message : 'The saved analysis could not be loaded.',
      )
    } finally {
      setIsLoadingSaved(false)
    }
  }

  function openAnalysis(result: AnalysisResponse) {
    setAnalysis(result)
    setIsSampleAnalysis(false)
    setAreaOfInterest(result.selected_region)
    setAnalysisIdInput(result.analysis_id)
    setActiveSection('analysis-report')
  }

  function loadSampleAnalysis() {
    setAnalysis(SAMPLE_ANALYSIS)
    setIsSampleAnalysis(true)
    setAreaOfInterest(SAMPLE_ANALYSIS.selected_region)
    setAnalysisIdInput('')
    setAnalysisError(null)
    setLoadError(null)
    setActiveSection('analysis-report')
  }

  function exitSampleMode() {
    setAnalysis(null)
    setIsSampleAnalysis(false)
    setAreaOfInterest(null)
    setAnalysisIdInput('')
    setActiveSection('overview')
  }

  const selectedAnalysis = isSampleAnalysis
    ? analysis
    : analysis ?? analysisHistory[0] ?? null
  const title = sectionTitles[activeSection]
  const sidebarSection = NavigationActiveSection(activeSection)

  return (
    <div className="app-shell">
      <SidebarNavigation
        activeSection={sidebarSection}
        onNavigate={setActiveSection}
      />
      <div className="workspace-main">
        <header className="main-topbar">
          <div className="topbar-context">
            <span className="topbar-breadcrumb">TerraScope AI</span>
            <span className="breadcrumb-divider" aria-hidden="true">/</span>
            <strong>{title}</strong>
          </div>
          <div className="topbar-statuses">
            <ConnectionStatus />
            <div className="earth-engine-status" aria-live="polite">
              <span
                className={`status-dot${
                  earthEngineStatus?.available ? ' status-dot--online' : ''
                }${
                  earthEngineStatus && !earthEngineStatus.available
                    ? ' status-dot--offline'
                    : ''
                }`}
                aria-hidden="true"
              />
              <span>
                {earthEngineStatus
                  ? earthEngineStatus.available
                    ? 'Earth Engine ready'
                    : 'Earth Engine unavailable'
                  : 'Earth Engine status unknown'}
              </span>
              {earthEngineStatus && !earthEngineStatus.available && (
                <span className="status-tooltip">{earthEngineStatus.message}</span>
              )}
            </div>
            <button
              className="button button--primary topbar-action"
              onClick={() => setActiveSection('new-analysis')}
              type="button"
            >
              <span aria-hidden="true">＋</span> New analysis
            </button>
          </div>
        </header>

        <main className="workspace-content">
          {activeSection !== 'new-analysis' && (
            <div className="page-toolbar">
              <div className="breadcrumb-small">
                <span>Workspace</span>
                <span aria-hidden="true">/</span>
                <strong>{title}</strong>
              </div>
              <details className="saved-analysis-tools">
                <summary>Open saved result</summary>
                <form className="saved-analysis-form" onSubmit={loadSavedAnalysis}>
                  <label htmlFor="saved-analysis-id">Analysis ID</label>
                  <p>Retrieve an analysis saved by the backend using its identifier.</p>
                  <div>
                    <input
                      autoComplete="off"
                      id="saved-analysis-id"
                      onChange={(event) => setAnalysisIdInput(event.target.value)}
                      placeholder="Paste analysis ID"
                      value={analysisIdInput}
                    />
                    <button
                      className="button button--small"
                      disabled={isLoadingSaved || !analysisIdInput.trim()}
                      type="submit"
                    >
                      {isLoadingSaved ? 'Loading…' : 'Open result'}
                    </button>
                  </div>
                </form>
              </details>
            </div>
          )}

          {loadError && <p className="form-error saved-load-error" role="alert">{loadError}</p>}
          {historyWarning && <p className="history-warning" role="status">{historyWarning}</p>}

          {isSampleAnalysis && (
            <section aria-label="Sample data notice" className="sample-data-banner" role="status">
              <div>
                <strong>Sample data · synthetic UI test only</strong>
                <p>{SAMPLE_DATA_NOTICE} No satellite observations were retrieved.</p>
              </div>
              <button className="button button--small" onClick={exitSampleMode} type="button">
                Exit sample mode
              </button>
            </section>
          )}

          {activeSection === 'new-analysis' ? (
            <>
              <header className="page-section-heading analysis-page-heading">
                <p className="eyebrow">NEW ANALYSIS · DEFINE YOUR STUDY</p>
                <h1>Set the comparison area and periods.</h1>
                <p>
                  Draw an area on the map or enter coordinates, then choose
                  comparable observation windows before requesting live satellite analysis.
                </p>
              </header>
              <div className="analysis-workspace">
                <Suspense fallback={<div className="loading-panel">Loading map tools…</div>}>
                  <MapExplorer
                    analysis={selectedAnalysis}
                    areaOfInterest={areaOfInterest}
                    heading="Select your area of interest"
                    isSample={isSampleAnalysis}
                    onAreaSelected={setAreaOfInterest}
                  />
                </Suspense>
                <AnalysisRequestForm
                  areaOfInterest={areaOfInterest}
                  error={analysisError}
                  isRunning={isRunning}
                  earthEngineStatus={earthEngineStatus}
                  maxAoiAreaSquareKm={maxAoiAreaSquareKm}
                  configError={configError}
                  onAreaSelected={setAreaOfInterest}
                  onClearArea={() => setAreaOfInterest(null)}
                  onSubmit={runAnalysis}
                />
              </div>
            </>
          ) : activeSection === 'monitoring-map' ? (
            <>
              <header className="page-section-heading">
                <p className="eyebrow">GEOSPATIAL WORKSPACE</p>
                <h1>Monitoring map</h1>
                <p>
                  Explore the latest saved satellite layers or draw an area of
                  interest to start a new comparison.
                </p>
              </header>
              <Suspense fallback={<div className="loading-panel">Loading map tools…</div>}>
                <MapExplorer
                  analysis={selectedAnalysis}
                  areaOfInterest={areaOfInterest ?? selectedAnalysis?.selected_region ?? null}
                  heading="Monitoring map"
                  isSample={isSampleAnalysis}
                  onAreaSelected={setAreaOfInterest}
                />
              </Suspense>
              {!selectedAnalysis && (
                <div className="map-empty-caption">
                  No saved satellite analysis is available yet. The basemap
                  remains available; result layers appear after a successful analysis.
                  <button
                    className="button button--small"
                    onClick={() => setActiveSection('new-analysis')}
                    type="button"
                  >
                    Define an area
                  </button>
                </div>
              )}
            </>
          ) : (
            <Suspense fallback={<div className="loading-panel">Loading workspace…</div>}>
              <AnalysisViews
                analysis={selectedAnalysis}
                analyses={analysisHistory}
                isSample={isSampleAnalysis}
                onAreaSelected={setAreaOfInterest}
                onLoadSample={loadSampleAnalysis}
                onNavigate={setActiveSection}
                onOpenAnalysis={openAnalysis}
                section={activeSection}
              />
            </Suspense>
          )}

          <footer className="workspace-footer">
            <span>TerraScope AI · Satellite-powered Environmental Intelligence</span>
            <span>Observed change is not proof of cause</span>
          </footer>
        </main>
      </div>
    </div>
  )
}
