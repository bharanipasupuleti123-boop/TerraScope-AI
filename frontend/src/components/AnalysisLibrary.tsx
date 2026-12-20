import { useState } from 'react'

import { fetchAnalysisReport } from '../services/api'
import type { AnalysisResponse } from '../types/analysis'
import type { WorkspaceSection } from './SidebarNavigation'

interface AnalysisLibraryProps {
  analyses: AnalysisResponse[]
  section: 'history' | 'reports'
  onOpenAnalysis: (analysis: AnalysisResponse) => void
  onNavigate: (section: WorkspaceSection) => void
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function getRegionLabel(analysis: AnalysisResponse): string {
  const ring = analysis.selected_region.coordinates[0]
  if (!ring?.length) return 'AOI polygon'
  const points = ring.slice(0, -1)
  if (!points.length) return 'AOI polygon'
  const longitude = points.reduce((sum, point) => sum + point[0], 0) / points.length
  const latitude = points.reduce((sum, point) => sum + point[1], 0) / points.length
  return `${latitude.toFixed(3)}°, ${longitude.toFixed(3)}°`
}

function downloadBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function AnalysisLibrary({
  analyses,
  section,
  onOpenAnalysis,
  onNavigate,
}: AnalysisLibraryProps) {
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState<string | null>(null)

  async function downloadReport(analysis: AnalysisResponse) {
    setDownloadingId(analysis.analysis_id)
    setDownloadError(null)
    try {
      const report = await fetchAnalysisReport(analysis.analysis_id)
      downloadBlob(
        report,
        `terrascope-environmental-report-${analysis.analysis_id}.pdf`,
      )
    } catch (error: unknown) {
      setDownloadError(
        error instanceof Error ? error.message : 'The report could not be downloaded.',
      )
    } finally {
      setDownloadingId(null)
    }
  }

  const isReports = section === 'reports'
  return (
    <>
      <header className="page-section-heading">
        <p className="eyebrow">{isReports ? 'REPORT LIBRARY' : 'MONITORING RECORD'}</p>
        <h1>{isReports ? 'Environmental reports' : 'Analysis history'}</h1>
        <p>
          {isReports
            ? 'Download an evidence-backed PDF generated from a completed analysis. Reports are created on request from the saved backend result.'
            : 'This view shows completed analyses saved in this browser. The backend API also provides paginated history from the configured analysis repository.'}
        </p>
      </header>

      <section className="library-toolbar" aria-label="History scope">
        <span>
          <strong>{analyses.length}</strong>{' '}
          {analyses.length === 1 ? 'saved analysis' : 'saved analyses'}
        </span>
        <span>Stored in this browser</span>
      </section>

      {downloadError && <p className="form-error" role="alert">{downloadError}</p>}

      {analyses.length === 0 ? (
        <section className="library-empty">
          <span className="library-empty-mark" aria-hidden="true">—</span>
          <h2>{isReports ? 'No reports available yet' : 'Your analysis history is empty'}</h2>
          <p>
            {isReports
              ? 'Run an analysis to create a saved result. Its PDF report can then be generated here.'
              : 'Run a satellite analysis to save its real result in this browser and make it available here.'}
          </p>
          <button
            className="button button--primary"
            onClick={() => onNavigate('new-analysis')}
            type="button"
          >
            Start a new analysis
          </button>
        </section>
      ) : (
        <div className="library-table-wrap">
          <table className="library-table">
            <thead>
              <tr>
                <th scope="col">Analysis / region</th>
                <th scope="col">Observation periods</th>
                <th scope="col">Created</th>
                <th scope="col">Status</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {analyses.map((analysis) => {
                const status = analysis.change_detection_results?.status ?? 'completed'
                return (
                  <tr key={analysis.analysis_id}>
                    <td>
                      <strong>{getRegionLabel(analysis)}</strong>
                      <small title={analysis.analysis_id}>
                        {analysis.analysis_id.slice(0, 8)}… · {analysis.selected_region_area_square_kilometres.toLocaleString(undefined, { maximumFractionDigits: 1 })} km²
                      </small>
                    </td>
                    <td>
                      <strong>{analysis.baseline_period.start_date} — {analysis.baseline_period.end_date}</strong>
                      <small>{analysis.comparison_period.start_date} — {analysis.comparison_period.end_date}</small>
                    </td>
                    <td>{formatDate(analysis.created_at)}</td>
                    <td>
                      <span className={`status-pill${status === 'available' || status === 'completed' ? ' status-pill--green' : ''}`}>
                        {status}
                      </span>
                    </td>
                    <td>
                      <div className="library-actions">
                        <button
                          className="button button--small"
                          onClick={() => onOpenAnalysis(analysis)}
                          type="button"
                        >
                          View result
                        </button>
                        <button
                          className="button button--small"
                          disabled={downloadingId !== null}
                          onClick={() => void downloadReport(analysis)}
                          type="button"
                        >
                          {downloadingId === analysis.analysis_id ? 'Preparing…' : 'PDF report'}
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
