import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react'

import { AnalysisRequestForm } from '../components/AnalysisRequestForm'
import { SidebarNavigation, type WorkspaceSection } from '../components/SidebarNavigation'
import { ConnectionStatus } from '../components/ConnectionStatus'
import { SAMPLE_ANALYSIS, SAMPLE_DATA_NOTICE } from '../data/sampleAnalysis'
import { createAnalysis, fetchAnalysis, fetchEarthEngineStatus } from '../services/api'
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
  explorer: 'Satellite explorer',
  change: 'Change analysis',
  'land-cover': 'Land-cover comparison',
  trends: 'Historical trends',
  evidence: 'Evidence centre',
  reports: 'Environmental reports',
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
  const [analysisIdInput, setAnalysisIdInput] = useState('')
  const [earthEngineStatus, setEarthEngineStatus] = useState<EarthEngineStatus | null>(null)

  useEffect(() => {
    let active = true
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

  async function runAnalysis(request: AnalysisRequest) {
    setIsRunning(true)
    setAnalysisError(null)
    setLoadError(null)
    try {
      const result = await createAnalysis(request)
      setAnalysis(result)
      setIsSampleAnalysis(false)
      setAreaOfInterest(result.selected_region)
      setAnalysisIdInput(result.analysis_id)
      setActiveSection('overview')
    } catch (error: unknown) {
      setAnalysisError(
        error instanceof Error ? error.message : 'The analysis request failed.',
      )
    } finally {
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
      setAnalysis(result)
      setIsSampleAnalysis(false)
      setAreaOfInterest(result.selected_region)
      setActiveSection('overview')
    } catch (error: unknown) {
      setLoadError(
        error instanceof Error ? error.message : 'The saved analysis could not be loaded.',
      )
    } finally {
      setIsLoadingSaved(false)
    }
  }

  function loadSampleAnalysis() {
    setAnalysis(SAMPLE_ANALYSIS)
    setIsSampleAnalysis(true)
    setAreaOfInterest(SAMPLE_ANALYSIS.selected_region)
    setAnalysisIdInput('')
    setAnalysisError(null)
    setLoadError(null)
    setActiveSection('overview')
  }

  function exitSampleMode() {
    setAnalysis(null)
    setIsSampleAnalysis(false)
    setAreaOfInterest(null)
    setAnalysisIdInput('')
    setActiveSection('overview')
  }

  return (
    <div className="app-shell">
      <SidebarNavigation
        activeSection={activeSection}
        onNavigate={setActiveSection}
      />
      <div className="workspace-main">
        <header className="main-topbar">
          <div className="topbar-context">
            <span className="topbar-breadcrumb">TerraWatch AI</span>
            <span className="breadcrumb-divider">/</span>
            <strong>{sectionTitles[activeSection]}</strong>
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
          </div>
        </header>

        <main className="workspace-content">
          <div className="page-toolbar">
            <div className="breadcrumb-small">
              <span>Workspace</span>
              <span aria-hidden="true">/</span>
              <strong>{sectionTitles[activeSection]}</strong>
            </div>
            <details className="saved-analysis-tools">
              <summary>Open a saved result</summary>
              <form className="saved-analysis-form" onSubmit={loadSavedAnalysis}>
                <label htmlFor="saved-analysis-id">Analysis ID</label>
                <p>Paste the ID shown after a successful analysis to reopen its saved results.</p>
                <div>
                  <input
                    autoComplete="off"
                    id="saved-analysis-id"
                    onChange={(event) => setAnalysisIdInput(event.target.value)}
                    placeholder="Paste saved analysis ID"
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

          {loadError && <p className="form-error saved-load-error" role="alert">{loadError}</p>}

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

          {activeSection === 'explorer' ? (
            <div className="explorer-layout">
              <AnalysisRequestForm
                areaOfInterest={areaOfInterest}
                error={analysisError}
                isRunning={isRunning}
                earthEngineStatus={earthEngineStatus}
                onAreaSelected={setAreaOfInterest}
                onClearArea={() => setAreaOfInterest(null)}
                onSubmit={runAnalysis}
              />
              <Suspense fallback={<div className="loading-panel">Loading map tools…</div>}>
                <MapExplorer
                  analysis={analysis}
                  areaOfInterest={areaOfInterest}
                  isSample={isSampleAnalysis}
                  onAreaSelected={setAreaOfInterest}
                />
              </Suspense>
            </div>
          ) : (
            <Suspense fallback={<div className="loading-panel">Loading analysis view…</div>}>
              <AnalysisViews
                analysis={analysis}
                isSample={isSampleAnalysis}
                onLoadSample={loadSampleAnalysis}
                onNavigate={setActiveSection}
                section={activeSection}
              />
            </Suspense>
          )}

          <footer className="workspace-footer">
            <span>TerraWatch AI · Satellite environmental monitoring</span>
            <span>Observed change is not proof of cause</span>
          </footer>
        </main>
      </div>
    </div>
  )
}
