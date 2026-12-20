import { lazy, Suspense, useState, type ReactNode } from 'react'

import { ChangeAreaChart, IndexTrends, LandCoverChart } from './AnalysisCharts'
import { AnalysisLibrary } from './AnalysisLibrary'
import { AnalysisReportView } from './AnalysisReportView'
import { MethodologyView } from './MethodologyView'
import { SAMPLE_DATA_NOTICE } from '../data/sampleAnalysis'
import type {
  AnalysisModule,
  AnalysisResponse,
  AreaMeasurement,
  GeoJSONPolygon,
} from '../types/analysis'
import type { WorkspaceSection } from './SidebarNavigation'

const MapExplorer = lazy(() =>
  import('./MapExplorer').then((module) => ({ default: module.MapExplorer })),
)

interface AnalysisViewsProps {
  section: WorkspaceSection
  analysis: AnalysisResponse | null
  isSample: boolean
  onLoadSample: () => void
  onNavigate: (section: WorkspaceSection) => void
  analyses: AnalysisResponse[]
  onOpenAnalysis: (analysis: AnalysisResponse) => void
  onAreaSelected: (area: GeoJSONPolygon | null) => void
}

function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

function formatDate(value: string | null | undefined): string {
  if (!value) return 'Not reported'
  const date = new Date(value.includes('T') ? value : `${value}T00:00:00`)
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function hasModule(
  analysis: AnalysisResponse,
  module: AnalysisModule,
): boolean {
  return analysis.requested_analysis_modules.includes(module)
}

function EmptyState({
  title,
  description,
  action,
  onAction,
}: {
  title: string
  description: string
  action?: string
  onAction?: () => void
}) {
  return (
    <div className="empty-state">
      <span className="empty-state-icon" aria-hidden="true">
        <svg viewBox="0 0 32 32" fill="none">
          <path d="M5 24.5 12 17l4 4 10-12" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M20 9h6v6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
      <h3>{title}</h3>
      <p>{description}</p>
      {action && onAction && (
        <button className="button button--primary" onClick={onAction} type="button">
          {action}
          <span aria-hidden="true">&gt;</span>
        </button>
      )}
    </div>
  )
}

function MetricCard({
  label,
  value,
  detail,
  tone = 'green',
}: {
  label: string
  value: ReactNode
  detail: string
  tone?: 'green' | 'amber' | 'sage' | 'ink'
}) {
  return (
    <article className={`metric-card metric-card--${tone}`}>
      <div className="metric-card-top">
        <span className="metric-label">{label}</span>
        <span className="metric-indicator" aria-hidden="true" />
      </div>
      <strong className="metric-value">{value}</strong>
      <span className="metric-detail">{detail}</span>
    </article>
  )
}

function SectionHeader({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string
  title: string
  description: string
}) {
  return (
    <div className="page-section-heading">
      <p className="eyebrow">{eyebrow}</p>
      <h1>{title}</h1>
      <p>{description}</p>
    </div>
  )
}

function ObservationRow({
  label,
  metadata,
}: {
  label: string
  metadata: AnalysisResponse['data_quality']['sentinel2_baseline']
}) {
  return (
    <div className="observation-row">
      <div>
        <strong>{label}</strong>
        <span>
          {formatDate(metadata.first_observation_date)} – {formatDate(metadata.last_observation_date)}
        </span>
      </div>
      <div className="observation-values">
        <span>{metadata.available_image_count} scenes</span>
        <span>{formatNumber(metadata.valid_coverage_percent, 1)}% valid coverage</span>
        <span>
          {metadata.mean_scene_cloud_cover_percent === null
            ? 'Cloud cover not reported'
            : `${formatNumber(metadata.mean_scene_cloud_cover_percent, 1)}% mean scene cloud`}
        </span>
      </div>
      {metadata.warnings.length > 0 && (
        <ul className="inline-warnings">
          {metadata.warnings.map((warning) => <li key={warning}>{warning}</li>)}
        </ul>
      )}
    </div>
  )
}

function AreaValue({ area }: { area: AreaMeasurement | null | undefined }) {
  if (!area) return <>—</>
  return (
    <>
      {formatNumber(area.hectares, 1)} <small>ha</small>
    </>
  )
}

function OverviewView({
  analysis,
  isSample,
  onLoadSample,
  onNavigate,
  analyses,
  onOpenAnalysis,
  onAreaSelected,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
  onLoadSample: () => void
  onNavigate: (section: WorkspaceSection) => void
  analyses: AnalysisResponse[]
  onOpenAnalysis: (analysis: AnalysisResponse) => void
  onAreaSelected: (area: GeoJSONPolygon | null) => void
}) {
  const [copyStatus, setCopyStatus] = useState('')

  async function copyAnalysisId() {
    const source = displayedAnalysis
    if (!source || isSample) return
    try {
      await navigator.clipboard.writeText(source.analysis_id)
      setCopyStatus('Analysis ID copied.')
    } catch {
      setCopyStatus('Copy was blocked. Select and copy the ID above.')
    }
  }

  const latestRealAnalysis = analyses[0] ?? null
  const displayedAnalysis = isSample ? analysis : analysis ?? latestRealAnalysis
  const monitoredAreaCount = new Set(
    analyses.map((item) => JSON.stringify(item.selected_region.coordinates)),
  ).size
  const area = displayedAnalysis?.selected_region_area_square_kilometres
  const centroidRing = displayedAnalysis?.selected_region.coordinates[0] ?? []
  const centerLongitude = centroidRing.length
    ? centroidRing.reduce((sum, point) => sum + point[0], 0) / centroidRing.length
    : null
  const centerLatitude = centroidRing.length
    ? centroidRing.reduce((sum, point) => sum + point[1], 0) / centroidRing.length
    : null
  const change = displayedAnalysis?.change_detection_results ?? null
  const isDisplayedSample = isSample && displayedAnalysis !== null
  const ndviMeanChange =
    displayedAnalysis?.ndvi_results?.baseline.statistics.mean !== null &&
    displayedAnalysis?.ndvi_results?.baseline.statistics.mean !== undefined &&
    displayedAnalysis.ndvi_results.comparison.statistics.mean !== null
      ? displayedAnalysis.ndvi_results.comparison.statistics.mean -
        displayedAnalysis.ndvi_results.baseline.statistics.mean
      : null
  const ndbiMeanChange =
    displayedAnalysis?.ndbi_results?.baseline.statistics.mean !== null &&
    displayedAnalysis?.ndbi_results?.baseline.statistics.mean !== undefined &&
    displayedAnalysis.ndbi_results.comparison.statistics.mean !== null
      ? displayedAnalysis.ndbi_results.comparison.statistics.mean -
        displayedAnalysis.ndbi_results.baseline.statistics.mean
      : null

  if (!displayedAnalysis) {
    return (
      <>
        <SectionHeader
          description="Satellite-powered environmental intelligence for monitoring land cover, vegetation and explainable geospatial change."
          eyebrow="TERRASCOPE AI · ENVIRONMENTAL INTELLIGENCE"
          title="See the landscape in context."
        />
        <section className="welcome-panel">
          <div className="welcome-copy">
            <p className="eyebrow">SATELLITE-POWERED ENVIRONMENTAL INTELLIGENCE</p>
            <h2>Ground decisions in observed change.</h2>
            <p>
              Compare genuine Sentinel-2 observations and Dynamic World
              classifications across a region and time period you choose.
            </p>
            <div className="welcome-actions">
              <button
                className="button button--primary"
                onClick={() => onNavigate('new-analysis')}
                type="button"
              >
                Start an analysis <span aria-hidden="true">→</span>
              </button>
              <button
                className="button button--small"
                onClick={() => onNavigate('methodology')}
                type="button"
              >
                Explore the methodology
              </button>
            </div>
          </div>
          <div className="welcome-aside">
            <span className="welcome-aside-label">OBSERVATION PRINCIPLE</span>
            <strong>Evidence before interpretation.</strong>
            <p>Observed surface change does not establish cause.</p>
          </div>
        </section>

        <div className="dashboard-stat-grid">
          <MetricCard
            detail="Completed results saved in this browser"
            label="Completed analyses"
            value={analyses.length}
          />
          <MetricCard
            detail="Unique AOI geometries in saved results"
            label="Monitoring areas"
            value={monitoredAreaCount}
            tone="sage"
          />
          <MetricCard
            detail="Real results are shown when available"
            label="Latest analysis"
            value={latestRealAnalysis ? formatDate(latestRealAnalysis.created_at) : '—'}
            tone="ink"
          />
        </div>

        <div className="section-subheading">
          <div>
            <p className="eyebrow">GEOSPATIAL WORKSPACE</p>
            <h2>Monitoring map</h2>
          </div>
          <button
            className="inline-link"
            onClick={() => onNavigate('monitoring-map')}
            type="button"
          >
            Open full map <span aria-hidden="true">→</span>
          </button>
        </div>
        <Suspense fallback={<div className="loading-panel">Loading map tools…</div>}>
          <MapExplorer
            analysis={null}
            areaOfInterest={null}
            heading="Choose a monitoring area"
            onAreaSelected={(area) => {
              onAreaSelected(area)
              if (area) onNavigate('new-analysis')
            }}
          />
        </Suspense>

        <section className="dashboard-bottom-grid">
          <article className="card dashboard-activity">
            <div className="card-heading">
              <div>
                <p className="eyebrow">RECENT ACTIVITY</p>
                <h3>Latest analyses</h3>
              </div>
              <button
                className="inline-link"
                onClick={() => onNavigate('history')}
                type="button"
              >
                View history <span aria-hidden="true">→</span>
              </button>
            </div>
            {analyses.length === 0 ? (
              <p className="muted-copy">
                Completed analysis activity will appear here. No results have
                been saved in this browser yet.
              </p>
            ) : (
              <div className="activity-list">
                {analyses.slice(0, 4).map((item) => (
                  <button
                    className="activity-row"
                    key={item.analysis_id}
                    onClick={() => onOpenAnalysis(item)}
                    type="button"
                  >
                    <span className="activity-marker" aria-hidden="true" />
                    <span className="activity-main">
                      <strong>
                        {item.selected_region_area_square_kilometres.toLocaleString(
                          undefined,
                          { maximumFractionDigits: 1 },
                        )}{' '}
                        km² area
                      </strong>
                      <small>
                        {item.baseline_period.start_date} — {item.comparison_period.end_date}
                      </small>
                    </span>
                    <span className="activity-date">{formatDate(item.created_at)}</span>
                    <span aria-hidden="true">→</span>
                  </button>
                ))}
              </div>
            )}
          </article>
          <article className="card dashboard-report">
            <p className="eyebrow">REPORT LIBRARY</p>
            <h3>Evidence ready to share</h3>
            <p className="muted-copy">
              Generate a PDF report from any completed analysis, including its
              data sources, observation quality and limitations.
            </p>
            <button
              className="button button--small"
              onClick={() => onNavigate('reports')}
              type="button"
            >
              Browse reports <span aria-hidden="true">→</span>
            </button>
          </article>
        </section>
        <p className="sample-action-note">
          Need to preview the interface? The synthetic sample remains available
          for UI testing only and is never presented as satellite evidence.
          <button className="text-button" onClick={onLoadSample} type="button">
            Load sample
          </button>
        </p>
      </>
    )
  }

  return (
    <>
      <SectionHeader
        description={
          isDisplayedSample
            ? 'Synthetic fixture values demonstrate the interface only; they are not satellite observations or environmental evidence.'
            : 'A decision-ready snapshot of the latest evidence-backed comparison.'
        }
        eyebrow={isDisplayedSample ? 'SYNTHETIC SAMPLE DATA' : 'MONITORING OVERVIEW'}
        title={isDisplayedSample ? 'Sample monitoring overview' : 'Environmental monitoring'}
      />
      <div className="dashboard-stat-grid">
        <MetricCard
          detail="Completed backend results saved in this browser"
          label="Completed analyses"
          value={analyses.length}
        />
        <MetricCard
          detail="Unique AOI geometries in saved results"
          label="Monitoring areas"
          value={monitoredAreaCount}
          tone="sage"
        />
        <MetricCard
          detail="Most recent saved result"
          label="Latest analysis"
          value={analyses[0] ? formatDate(analyses[0].created_at) : 'Current result'}
          tone="ink"
        />
      </div>
      <div className="analysis-context card">
        <div className="region-summary">
          <span className="context-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none">
              <path d="M12 21s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12Z" stroke="currentColor" strokeWidth="1.6" />
              <circle cx="12" cy="9" r="2.3" stroke="currentColor" strokeWidth="1.6" />
            </svg>
          </span>
          <div>
            <span className="card-kicker">SELECTED REGION</span>
            <strong>Area of interest</strong>
            <small>
              {centerLatitude?.toFixed(3)}°, {centerLongitude?.toFixed(3)}° · Polygon
            </small>
          </div>
        </div>
        <div className="context-divider" />
        <div className="period-summary">
          <span className="card-kicker">OBSERVATION PERIODS</span>
          <div><span>Baseline</span><strong>{displayedAnalysis.baseline_period.start_date} — {displayedAnalysis.baseline_period.end_date}</strong></div>
          <div><span>Comparison</span><strong>{displayedAnalysis.comparison_period.start_date} — {displayedAnalysis.comparison_period.end_date}</strong></div>
        </div>
        <div className="context-divider" />
        <div className="analysis-id-summary">
          <span className="card-kicker">{isDisplayedSample ? 'SAMPLE FIXTURE' : 'SAVED ANALYSIS ID'}</span>
          <code>{isDisplayedSample ? 'SAMPLE ONLY' : displayedAnalysis.analysis_id}</code>
          <small>
            {isDisplayedSample
              ? 'Not a saved analysis; cannot be reopened.'
              : 'Automatically created when the analysis succeeds. Keep it to reopen this result.'}
          </small>
          {!isDisplayedSample && (
            <button className="text-button" onClick={copyAnalysisId} type="button">
              Copy ID
            </button>
          )}
          {copyStatus && <small aria-live="polite">{copyStatus}</small>}
        </div>
      </div>

      <div className="metric-grid">
        <MetricCard
          detail={isDisplayedSample ? 'Synthetic fixture value; not a measured area' : 'AOI area estimate; change areas use equal-area pixel measurements'}
          label={isDisplayedSample ? 'Sample AOI area' : 'Monitored area'}
          value={`${formatNumber(area)} km²`}
          tone="ink"
        />
        <MetricCard
          detail={isDisplayedSample ? 'Synthetic fixture signal; not an observation' : displayedAnalysis.ndvi_results ? 'Difference in mean period NDVI; seasonal effects may contribute' : 'Index analysis not requested'}
          label={isDisplayedSample ? 'Sample vegetation signal' : 'NDVI mean change'}
          value={formatNumber(ndviMeanChange, 3)}
          tone="green"
        />
        <MetricCard
          detail={isDisplayedSample ? 'Synthetic fixture signal; not an observation' : displayedAnalysis.ndbi_results ? 'Difference in mean period NDBI; not a built-up classification' : 'Index analysis not requested'}
          label={isDisplayedSample ? 'Sample built-up signal' : 'NDBI mean change'}
          value={isDisplayedSample ? (change ? formatNumber(change.urban.mean_built_probability_change, 3) : '—') : formatNumber(ndbiMeanChange, 3)}
          tone="amber"
        />
        <MetricCard
          detail={isDisplayedSample ? 'Synthetic coverage fields; zero satellite observations retrieved' : 'Sentinel-2 valid AOI coverage · baseline / comparison'}
          label={isDisplayedSample ? 'Sample quality fields' : 'Observation quality'}
          value={isDisplayedSample ? 'Synthetic' : `${formatNumber(displayedAnalysis.data_quality.sentinel2_baseline.valid_coverage_percent, 0)}% / ${formatNumber(displayedAnalysis.data_quality.sentinel2_comparison.valid_coverage_percent, 0)}%`}
          tone="sage"
        />
      </div>

      <div className="section-subheading">
        <div>
          <p className="eyebrow">{isDisplayedSample ? 'SYNTHETIC SAMPLE' : 'LATEST RESULT'}</p>
          <h2>Satellite map</h2>
        </div>
        <button
          className="inline-link"
          onClick={() => onNavigate('monitoring-map')}
          type="button"
        >
          Open monitoring map <span aria-hidden="true">→</span>
        </button>
      </div>
      <Suspense fallback={<div className="loading-panel">Loading map tools…</div>}>
        <MapExplorer
          analysis={displayedAnalysis}
          areaOfInterest={displayedAnalysis.selected_region}
          heading="Analysis layers"
          isSample={isDisplayedSample}
          onAreaSelected={onAreaSelected}
        />
      </Suspense>

      <div className="overview-grid">
        <article className="card change-summary-card">
          <div className="card-heading">
            <div>
              <p className="eyebrow">{isDisplayedSample ? 'SYNTHETIC SCREENING OUTPUT' : 'DETECTED SIGNALS'}</p>
              <h3>{isDisplayedSample ? 'Illustrative change signals' : 'Environmental change'}</h3>
            </div>
            {change && <span className={`status-pill${!isDisplayedSample && change.status === 'available' ? ' status-pill--green' : ''}`}>{isDisplayedSample ? 'sample only' : change.status}</span>}
          </div>
          {change ? (
            <div className="change-summary-list">
              <div>
                <span className="signal-marker signal-marker--vegetation" />
                <span><strong>{isDisplayedSample ? 'Illustrative vegetation signal' : change.vegetation.interpretation}</strong><small>{isDisplayedSample ? 'Synthetic index and class-probability values' : 'NDVI and Dynamic World indicators'}</small></span>
                <b><AreaValue area={change.vegetation.possible_decline_area} /></b>
              </div>
              <div>
                <span className="signal-marker signal-marker--built" />
                <span><strong>{isDisplayedSample ? 'Illustrative built-up signal' : change.urban.interpretation}</strong><small>{isDisplayedSample ? 'Synthetic index and class-probability values' : 'NDBI and built probability screening'}</small></span>
                <b><AreaValue area={change.urban.potential_expansion_area} /></b>
              </div>
              <p className="interpretation-note">{change.interpretation_note}</p>
            </div>
          ) : (
            <p className="muted-copy">Change detection was not requested for this analysis.</p>
          )}
          <button className="inline-link" onClick={() => onNavigate('change')} type="button">
            View change evidence <span aria-hidden="true">&gt;</span>
          </button>
        </article>

        <article className="card observation-card">
          <div className="card-heading">
            <div>
              <p className="eyebrow">{isDisplayedSample ? 'SYNTHETIC FIELDS' : 'DATA COVERAGE'}</p>
              <h3>{isDisplayedSample ? 'No satellite observations' : 'Satellite observations'}</h3>
            </div>
            <span className="coverage-icon" aria-hidden="true">S2</span>
          </div>
          {isDisplayedSample ? (
            <p className="sample-observation-note">
              {SAMPLE_DATA_NOTICE} Sample counts, dates, and coverage fields below are synthetic.
            </p>
          ) : (
            <>
              <ObservationRow label="Baseline" metadata={displayedAnalysis.data_quality.sentinel2_baseline} />
              <ObservationRow label="Comparison" metadata={displayedAnalysis.data_quality.sentinel2_comparison} />
            </>
          )}
          <div className="observation-source">
            {displayedAnalysis.satellite_sources.map((source) => <span key={source}>{source}</span>)}
          </div>
        </article>
      </div>

      <div className="section-subheading">
        <div>
          <p className="eyebrow">{isDisplayedSample ? 'SYNTHETIC SAMPLE' : 'DYNAMIC WORLD'}</p>
          <h2>Land-cover monitoring</h2>
        </div>
        <button
          className="inline-link"
          onClick={() => onNavigate('land-cover')}
          type="button"
        >
          View class comparison <span aria-hidden="true">→</span>
        </button>
      </div>
      <div className="dashboard-land-cover">
        <LandCoverChart analysis={displayedAnalysis} isSample={isDisplayedSample} />
      </div>

      <div className="section-subheading">
        <div>
          <p className="eyebrow">{isDisplayedSample ? 'SYNTHETIC INDICATOR SNAPSHOT' : 'INDICATOR SNAPSHOT'}</p>
          <h2>{isDisplayedSample ? 'Illustrative period values' : 'Period summaries'}</h2>
        </div>
        <button className="inline-link" onClick={() => onNavigate('trends')} type="button">
          Explore index summaries <span aria-hidden="true">&gt;</span>
        </button>
      </div>
      <IndexTrends analysis={displayedAnalysis} isSample={isDisplayedSample} />
      <section className="dashboard-bottom-grid">
        <article className="card dashboard-activity">
          <div className="card-heading">
            <div>
              <p className="eyebrow">RECENT ACTIVITY</p>
              <h3>Latest analyses</h3>
            </div>
            <button
              className="inline-link"
              onClick={() => onNavigate('history')}
              type="button"
            >
              View history <span aria-hidden="true">→</span>
            </button>
          </div>
          {analyses.length === 0 ? (
            <p className="muted-copy">No real analyses are saved in this browser yet.</p>
          ) : (
            <div className="activity-list">
              {analyses.slice(0, 4).map((item) => (
                <button
                  className="activity-row"
                  key={item.analysis_id}
                  onClick={() => onOpenAnalysis(item)}
                  type="button"
                >
                  <span className="activity-marker" aria-hidden="true" />
                  <span className="activity-main">
                    <strong>
                      {item.selected_region_area_square_kilometres.toLocaleString(
                        undefined,
                        { maximumFractionDigits: 1 },
                      )}{' '}
                      km² area
                    </strong>
                    <small>
                      {item.baseline_period.start_date} — {item.comparison_period.end_date}
                    </small>
                  </span>
                  <span className="activity-date">{formatDate(item.created_at)}</span>
                  <span aria-hidden="true">→</span>
                </button>
              ))}
            </div>
          )}
        </article>
        <article className="card dashboard-report">
          <p className="eyebrow">RECENT REPORTS</p>
          <h3>Reports from saved analyses</h3>
          <p className="muted-copy">
            PDFs are generated on request from each saved result; no report is
            represented as prepared before download.
          </p>
          <button
            className="button button--small"
            onClick={() => onNavigate('reports')}
            type="button"
          >
            Browse report library <span aria-hidden="true">→</span>
          </button>
        </article>
      </section>
    </>
  )
}

function ChangeView({
  analysis,
  isSample,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
}) {
  if (!analysis || !hasModule(analysis, 'change_detection')) {
    return (
      <>
        <SectionHeader
          description="Screen vegetation and built-up signals using paired satellite indicators, persistence, and evidence quality."
          eyebrow="CHANGE ANALYSIS"
          title="Environmental change"
        />
        <EmptyState
          description="Select the change-detection module when defining an analysis. No change measurements are inferred in advance."
          title={analysis ? 'Change detection was not requested' : 'No analysis available'}
        />
      </>
    )
  }

  const change = analysis.change_detection_results
  if (!change) {
    return (
      <EmptyState
        description="The requested module did not return an integrated comparison. Review data availability and run the analysis again."
        title="Change results are unavailable"
      />
    )
  }

  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'Synthetic fixture values only; these signals are not observed environmental changes.'
            : 'Observed indicators are interpreted cautiously; screening rules are not calibrated probabilities.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'CHANGE ANALYSIS'}
        title={isSample ? 'Illustrative change signals' : 'Environmental change'}
      />
      <div className="interpretation-banner">
        <span className={`status-pill${!isSample && change.status === 'available' ? ' status-pill--green' : ''}`}>{isSample ? 'sample only' : change.status}</span>
        <p>{change.interpretation_note}</p>
      </div>
      <div className="metric-grid metric-grid--two">
        <MetricCard
          detail={change.vegetation.interpretation}
          label={isSample ? 'Sample vegetation decline' : 'Possible vegetation decline'}
          value={<AreaValue area={change.vegetation.possible_decline_area} />}
          tone="green"
        />
        <MetricCard
          detail={change.vegetation.interpretation}
          label={isSample ? 'Sample persistent vegetation loss' : 'Persistent vegetation loss'}
          value={<AreaValue area={change.vegetation.persistent_loss_area} />}
          tone="sage"
        />
        <MetricCard
          detail={change.urban.interpretation}
          label={isSample ? 'Sample built-up expansion' : 'Potential built-up expansion'}
          value={<AreaValue area={change.urban.potential_expansion_area} />}
          tone="amber"
        />
        <MetricCard
          detail={change.urban.interpretation}
          label={isSample ? 'Sample persistent built-up expansion' : 'Persistent built-up expansion'}
          value={<AreaValue area={change.urban.persistent_expansion_area} />}
          tone="ink"
        />
      </div>
      <div className="overview-grid">
        <ChangeAreaChart analysis={analysis} isSample={isSample} />
        <article className="card evidence-card">
          <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE FIELDS' : 'EVIDENCE STRENGTH'}</p>
          <h3>{isSample ? 'No evidence assessment' : 'Screening factors'}</h3>
          {[
            { label: 'Vegetation', assessment: change.vegetation.evidence },
            { label: 'Built-up', assessment: change.urban.evidence },
          ].map(({ label, assessment }) => {
            return (
              <div className="evidence-assessment" key={label}>
                <div className="evidence-assessment-header">
                  <strong>{label}</strong>
                  <span className="status-pill">{assessment.strength}</span>
                </div>
                <p>{assessment.interpretation}</p>
                <ul>
                  {assessment.factors.map((factor) => (
                    <li key={factor.criterion}>
                      <span className={factor.met ? 'factor-check factor-check--met' : 'factor-check'} aria-hidden="true">
                        {factor.met ? '✓' : '·'}
                      </span>
                      {factor.explanation}
                    </li>
                  ))}
                </ul>
              </div>
            )
          })}
        </article>
      </div>
      {change.warnings.length > 0 && (
        <div className="notice-list">
          <p className="eyebrow">ANALYSIS WARNINGS</p>
          {change.warnings.map((warning) => <p key={warning}>{warning}</p>)}
        </div>
      )}
    </>
  )
}

function LandCoverView({
  analysis,
  isSample,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
}) {
  if (!analysis || !hasModule(analysis, 'land_cover')) {
    return (
      <>
        <SectionHeader
          description="Compare Dynamic World class probabilities and probability-weighted area across the selected periods."
          eyebrow="LAND-COVER COMPARISON"
          title="Land-cover composition"
        />
        <EmptyState
          description="Choose the land-cover module to request Dynamic World summaries from Earth Engine."
          title={analysis ? 'Land-cover analysis was not requested' : 'No land-cover results'}
        />
      </>
    )
  }

  const distribution = analysis.land_cover_distribution
  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'Synthetic sample values demonstrate the layout only and are not Dynamic World predictions.'
            : 'Dynamic World is a machine-learning classification product. Probabilities and weighted areas are not hard classifications.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'LAND-COVER COMPARISON'}
        title={isSample ? 'Illustrative land-cover composition' : 'Land-cover composition'}
      />
      <LandCoverChart analysis={analysis} isSample={isSample} />
      {distribution?.baseline && distribution.comparison && (
        <article className="card class-table-card">
          <div className="card-heading">
            <div>
              <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE VALUES' : 'PROBABILITY-WEIGHTED AREA'}</p>
              <h3>{isSample ? 'Illustrative class comparison' : 'Class comparison'}</h3>
            </div>
            <span className="resolution-badge">{isSample ? 'Not measured' : `${distribution.output_resolution_m} m grid`}</span>
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Class</th>
                  <th scope="col">Baseline probability</th>
                  <th scope="col">Comparison probability</th>
                  <th scope="col">Probability change</th>
                  <th scope="col">Baseline expected area</th>
                  <th scope="col">Comparison expected area</th>
                  <th scope="col">Expected area change</th>
                </tr>
              </thead>
              <tbody>
                {distribution.baseline.classes.map((baselineClass) => {
                  const comparisonClass = distribution.comparison?.classes.find(
                    (item) => item.class_id === baselineClass.class_id,
                  )
                  return (
                    <tr key={baselineClass.class_id}>
                      <th scope="row">{baselineClass.class_name}</th>
                      <td>{formatNumber(baselineClass.mean_probability * 100, 1)}%</td>
                      <td>{formatNumber(comparisonClass ? comparisonClass.mean_probability * 100 : null, 1)}%</td>
                      <td>
                        {formatNumber(
                          comparisonClass
                            ? (comparisonClass.mean_probability - baselineClass.mean_probability) * 100
                            : null,
                          1,
                        )} pp
                      </td>
                      <td>{formatNumber(baselineClass.probability_weighted_area_hectares, 1)} ha</td>
                      <td>{formatNumber(comparisonClass?.probability_weighted_area_hectares, 1)} ha</td>
                      <td>
                        {formatNumber(
                          comparisonClass
                            ? comparisonClass.probability_weighted_area_hectares -
                                baselineClass.probability_weighted_area_hectares
                            : null,
                          1,
                        )} ha
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </article>
      )}
      {distribution?.baseline && distribution.comparison && (
        <p className="muted-copy">
          Dynamic World candidate observations: baseline {distribution.baseline.candidate_observation_count},
          {' '}comparison {distribution.comparison.candidate_observation_count}. Mean top-class probabilities:
          {' '}{formatNumber(distribution.baseline.mean_top_class_probability * 100, 1)}% and
          {' '}{formatNumber(distribution.comparison.mean_top_class_probability * 100, 1)}%.
          These probability-weighted area differences are not pixel transitions.
        </p>
      )}
      {analysis.change_detection_results?.transition_matrix && (
        <PixelTransitionSummary
          matrix={analysis.change_detection_results.transition_matrix}
          isSample={isSample}
        />
      )}
      {distribution?.warnings.map((warning) => (
        <p className="warning-line" key={warning}>{warning}</p>
      ))}
    </>
  )
}

function PixelTransitionSummary({
  matrix,
  isSample,
}: {
  matrix: NonNullable<NonNullable<AnalysisResponse['change_detection_results']>['transition_matrix']>
  isSample: boolean
}) {
  const transitions = matrix.rows
    .flatMap((row) =>
      row.transitions.map((transition) => ({
        source: row.source_class_name,
        target: transition.target_class_name,
        area: transition.area,
      })),
    )
    .filter((transition) => transition.area.hectares > 0)
    .sort((first, second) => second.area.hectares - first.area.hectares)
    .slice(0, 10)

  return (
    <article className="card class-table-card">
      <div className="card-heading">
        <div>
          <p className="eyebrow">{isSample ? 'SYNTHETIC TRANSITIONS' : 'PIXEL-TO-PIXEL TRANSITIONS'}</p>
          <h3>Modal land-cover transitions</h3>
        </div>
        <span className="resolution-badge">
          {formatNumber(matrix.paired_valid_area.square_kilometres, 1)} km² paired area
        </span>
      </div>
      <p className="muted-copy">
        {matrix.area_basis} This is distinct from the probability-weighted class-area differences above.
      </p>
      {transitions.length === 0 ? (
        <p className="muted-copy">No non-zero pixel transitions were returned.</p>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Baseline class</th>
                <th scope="col">Comparison class</th>
                <th scope="col">Area</th>
              </tr>
            </thead>
            <tbody>
              {transitions.map((transition) => (
                <tr key={`${transition.source}-${transition.target}`}>
                  <th scope="row">{transition.source}</th>
                  <td>{transition.target}</td>
                  <td>{formatNumber(transition.area.hectares, 1)} ha</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}

function TrendView({
  analysis,
  isSample,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
}) {
  const requested = analysis && hasModule(analysis, 'indices')
  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'Synthetic sample values only; they do not represent a historical satellite time series.'
            : 'The API returns period-midpoint summaries for the selected comparison, not a continuous long-term series.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'HISTORICAL TRENDS'}
        title={isSample ? 'Illustrative index values' : 'Index period summaries'}
      />
      {!analysis || !requested ? (
        <EmptyState
          description="Request environmental indices to compare NDVI, NDBI and NDMI across the two selected periods."
          title={analysis ? 'Index calculations were not requested' : 'No trend data available'}
        />
      ) : (
        <>
          <div className="notice-banner">
            <strong>{isSample ? 'Sample data notice' : 'Interpretation note'}</strong>
            <span>{isSample ? SAMPLE_DATA_NOTICE : 'Only two observation windows are available. Do not interpret these points as a long-term trend.'}</span>
          </div>
          <article className="card class-table-card">
            <div className="card-heading">
              <div>
                <p className="eyebrow">RETURNED PERIOD SUMMARIES</p>
                <h3>Index values and differences</h3>
              </div>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Index</th>
                    <th scope="col">Baseline mean</th>
                    <th scope="col">Comparison mean</th>
                    <th scope="col">Difference</th>
                    <th scope="col">Valid pixels (base / comparison)</th>
                  </tr>
                </thead>
                <tbody>
                  {([
                    ['NDVI', analysis.ndvi_results],
                    ['NDBI', analysis.ndbi_results],
                    ['NDMI', analysis.ndmi_results],
                  ] as const).map(([name, index]) => (
                    <tr key={name}>
                      <th scope="row">{name}</th>
                      <td>{formatNumber(index?.baseline.statistics.mean, 3)}</td>
                      <td>{formatNumber(index?.comparison.statistics.mean, 3)}</td>
                      <td>
                        {formatNumber(
                          index?.baseline.statistics.mean !== null &&
                            index?.baseline.statistics.mean !== undefined &&
                            index.comparison.statistics.mean !== null
                            ? index.comparison.statistics.mean -
                                index.baseline.statistics.mean
                            : null,
                          3,
                        )}
                      </td>
                      <td>
                        {index
                          ? `${index.baseline.statistics.valid_pixel_count.toLocaleString()} / ${index.comparison.statistics.valid_pixel_count.toLocaleString()}`
                          : 'Not returned'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
          <IndexTrends analysis={analysis} isSample={isSample} />
        </>
      )}
    </>
  )
}

function QualityTile({
  label,
  value,
  detail,
}: {
  label: string
  value: string
  detail: string
}) {
  return (
    <div className="quality-tile">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  )
}

function EvidenceView({
  analysis,
  isSample,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
}) {
  if (!analysis) {
    return (
      <>
        <SectionHeader
          description="Review acquisition dates, sources, image quality, indicators and limitations for each completed comparison."
          eyebrow="EVIDENCE CENTRE"
          title="Evidence and provenance"
        />
        <EmptyState
          description="Run an analysis to view its source metadata, valid coverage and supporting indicators."
          title="No evidence record yet"
        />
      </>
    )
  }

  const change = analysis.change_detection_results
  const quality = analysis.data_quality
  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'This synthetic fixture has no satellite source observations or environmental evidence.'
            : 'Source and quality metadata travels with the reported measurements.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE · NO EVIDENCE' : 'EVIDENCE CENTRE'}
        title={isSample ? 'Sample fields, not provenance' : 'Evidence and provenance'}
      />
      <article className="card source-card">
        <div className="card-heading">
          <div>
            <p className="eyebrow">{isSample ? 'NO SATELLITE SOURCE' : 'SATELLITE SOURCES'}</p>
            <h3>{isSample ? 'Synthetic UI fixture' : 'Observation provenance'}</h3>
          </div>
          <span className="resolution-badge">{isSample ? 'No measured grid' : analysis.spatial_resolution.output_crs}</span>
        </div>
        <div className="source-list">
          {isSample ? (
            <div className="source-row">
              <span className="source-mark" aria-hidden="true">!</span>
              <div>
                <strong>Not a satellite dataset</strong>
                <small>{SAMPLE_DATA_NOTICE}</small>
              </div>
            </div>
          ) : analysis.satellite_sources.map((source) => (
            <div className="source-row" key={source}>
              <span className="source-mark" aria-hidden="true">S</span>
              <div>
                <strong>{source}</strong>
                <small>
                  {source.includes('S2')
                    ? `Sentinel-2 composite · ${analysis.spatial_resolution.sentinel2_composite_m} m`
                    : `Dynamic World summary · ${analysis.spatial_resolution.dynamic_world_summary_m ?? '—'} m`}
                </small>
              </div>
            </div>
          ))}
        </div>
        <div className="quality-grid">
          <QualityTile
            detail={isSample ? 'Synthetic fixture field; no scenes were retrieved' : `Baseline ${formatDate(quality.sentinel2_baseline.first_observation_date)} — ${formatDate(quality.sentinel2_baseline.last_observation_date)}`}
            label={isSample ? 'Sample baseline count' : 'Sentinel-2 baseline'}
            value={isSample ? 'Synthetic' : `${quality.sentinel2_baseline.available_image_count} scenes`}
          />
          <QualityTile
            detail={isSample ? 'Synthetic fixture field; not measured coverage' : `${formatNumber(quality.sentinel2_baseline.mean_scene_cloud_cover_percent, 1)}% mean scene cloud`}
            label={isSample ? 'Sample baseline coverage' : 'Baseline valid coverage'}
            value={isSample ? 'Synthetic' : `${formatNumber(quality.sentinel2_baseline.valid_coverage_percent, 1)}%`}
          />
          <QualityTile
            detail={isSample ? 'Synthetic fixture field; no scenes were retrieved' : `Comparison ${formatDate(quality.sentinel2_comparison.first_observation_date)} — ${formatDate(quality.sentinel2_comparison.last_observation_date)}`}
            label={isSample ? 'Sample comparison count' : 'Sentinel-2 comparison'}
            value={isSample ? 'Synthetic' : `${quality.sentinel2_comparison.available_image_count} scenes`}
          />
          <QualityTile
            detail={isSample ? 'Synthetic fixture field; not measured coverage' : `${formatNumber(quality.sentinel2_comparison.mean_scene_cloud_cover_percent, 1)}% mean scene cloud`}
            label={isSample ? 'Sample comparison coverage' : 'Comparison valid coverage'}
            value={isSample ? 'Synthetic' : `${formatNumber(quality.sentinel2_comparison.valid_coverage_percent, 1)}%`}
          />
          {quality.dynamic_world_baseline && (
            <QualityTile
              detail={isSample ? 'Synthetic fixture field; not measured coverage' : `${formatNumber(quality.dynamic_world_baseline.valid_coverage_percent, 1)}% valid coverage`}
              label={isSample ? 'Sample class count' : 'Dynamic World baseline'}
              value={isSample ? 'Synthetic' : `${quality.dynamic_world_baseline.candidate_observation_count} observations`}
            />
          )}
          {quality.dynamic_world_comparison && (
            <QualityTile
              detail={isSample ? 'Synthetic fixture field; not measured coverage' : `${formatNumber(quality.dynamic_world_comparison.valid_coverage_percent, 1)}% valid coverage`}
              label={isSample ? 'Sample class count' : 'Dynamic World comparison'}
              value={isSample ? 'Synthetic' : `${quality.dynamic_world_comparison.candidate_observation_count} observations`}
            />
          )}
          {analysis.spatial_resolution.change_detection_m && (
            <QualityTile
              detail={isSample ? 'No raster analysis was performed' : analysis.spatial_resolution.output_crs}
              label={isSample ? 'Sample grid metadata' : 'Change detection grid'}
              value={isSample ? 'Not measured' : `${analysis.spatial_resolution.change_detection_m} m`}
            />
          )}
        </div>
      </article>

      <div className="overview-grid evidence-columns">
        <article className="card">
          <p className="eyebrow">{isSample ? 'SYNTHETIC INDICATORS' : 'SUPPORTING INDICATORS'}</p>
          <h3>{isSample ? 'Illustrative sample inputs' : 'Measurements used'}</h3>
          {change ? (
            <dl className="indicator-list">
              <div><dt>Mean NDVI change</dt><dd>{formatNumber(change.vegetation.mean_ndvi_change, 3)}</dd></div>
              <div><dt>Mean tree probability change</dt><dd>{formatNumber(change.vegetation.mean_tree_probability_change, 3)}</dd></div>
              <div><dt>Mean aggregate vegetation probability change</dt><dd>{formatNumber(change.vegetation.mean_vegetation_probability_change, 3)}</dd></div>
              <div><dt>Mean NDBI change</dt><dd>{formatNumber(change.urban.mean_ndbi_change, 3)}</dd></div>
              <div><dt>Mean built probability change</dt><dd>{formatNumber(change.urban.mean_built_probability_change, 3)}</dd></div>
            </dl>
          ) : (
            <p className="muted-copy">Integrated change indicators were not requested.</p>
          )}
        </article>
        <article className="card">
          <p className="eyebrow">{isSample ? 'SAMPLE LIMITATIONS' : 'INTERPRETATION LIMITS'}</p>
          <h3>{isSample ? 'Not environmental evidence' : 'Read results in context'}</h3>
          <ul className="limitation-list">
            {analysis.important_limitations.map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </article>
      </div>
      {quality.warnings.length > 0 && (
        <div className="notice-list">
          <p className="eyebrow">DATA QUALITY WARNINGS</p>
          {quality.warnings.map((warning) => <p key={warning}>{warning}</p>)}
        </div>
      )}
    </>
  )
}

function ReportsView({
  analysis,
  isSample,
  analyses,
  onOpenAnalysis,
  onNavigate,
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
  analyses: AnalysisResponse[]
  onOpenAnalysis: (analysis: AnalysisResponse) => void
  onNavigate: (section: WorkspaceSection) => void
}) {
  function downloadAnalysis() {
    if (!analysis) return
    const exportData = isSample
      ? {
          sample_data: true,
          data_kind: 'synthetic-ui-fixture',
          warning: SAMPLE_DATA_NOTICE,
          analysis,
        }
      : analysis
    const blob = new Blob([JSON.stringify(exportData, null, 2)], {
      type: 'application/json',
    })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `terrascope-${isSample ? 'sample' : 'analysis'}-${analysis.analysis_id}.json`
    document.body.append(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <>
      <AnalysisLibrary
        analyses={analyses}
        onNavigate={onNavigate}
        onOpenAnalysis={onOpenAnalysis}
        section="reports"
      />
      {isSample && analysis && (
        <section className="sample-export-panel">
          <div>
            <p className="eyebrow">SYNTHETIC UI FIXTURE</p>
            <h2>Sample values are not environmental evidence</h2>
            <p>{SAMPLE_DATA_NOTICE} PDF generation is disabled for this fixture.</p>
          </div>
          <button className="button button--small" onClick={downloadAnalysis} type="button">
            Export marked sample JSON
          </button>
        </section>
      )}
    </>
  )
}

export function AnalysisViews({
  section,
  analysis,
  isSample,
  onLoadSample,
  onNavigate,
  analyses,
  onOpenAnalysis,
  onAreaSelected,
}: AnalysisViewsProps) {
  switch (section) {
    case 'overview':
      return (
        <OverviewView
          analysis={analysis}
          analyses={analyses}
          isSample={isSample}
          onAreaSelected={onAreaSelected}
          onLoadSample={onLoadSample}
          onNavigate={onNavigate}
          onOpenAnalysis={onOpenAnalysis}
        />
      )
    case 'analysis-report':
      return analysis ? (
        <AnalysisReportView
          analysis={analysis}
          isSample={isSample}
          onNavigate={onNavigate}
        />
      ) : (
        <EmptyState
          description="Run or open an analysis to view its measurements, map layers, data quality, and limitations."
          onAction={() => onNavigate('new-analysis')}
          action="Start an analysis"
          title="No analysis report is available"
        />
      )
    case 'change':
      return <ChangeView analysis={analysis} isSample={isSample} />
    case 'land-cover':
      return <LandCoverView analysis={analysis} isSample={isSample} />
    case 'trends':
      return <TrendView analysis={analysis} isSample={isSample} />
    case 'evidence':
      return <EvidenceView analysis={analysis} isSample={isSample} />
    case 'reports':
      return (
        <ReportsView
          analysis={analysis}
          analyses={analyses}
          isSample={isSample}
          onNavigate={onNavigate}
          onOpenAnalysis={onOpenAnalysis}
        />
      )
    case 'history':
      return (
        <AnalysisLibrary
          analyses={analyses}
          onNavigate={onNavigate}
          onOpenAnalysis={onOpenAnalysis}
          section="history"
        />
      )
    case 'methodology':
      return <MethodologyView />
    default:
      return null
  }
}

