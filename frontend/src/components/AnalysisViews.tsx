import { useState, type ReactNode } from 'react'

import { ChangeAreaChart, IndexTrends, LandCoverChart } from './AnalysisCharts'
import { SAMPLE_DATA_NOTICE } from '../data/sampleAnalysis'
import { fetchAnalysisReport } from '../services/api'
import type {
  AnalysisModule,
  AnalysisResponse,
  AreaMeasurement,
} from '../types/analysis'
import type { WorkspaceSection } from './SidebarNavigation'

interface AnalysisViewsProps {
  section: WorkspaceSection
  analysis: AnalysisResponse | null
  isSample: boolean
  onLoadSample: () => void
  onNavigate: (section: WorkspaceSection) => void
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
  const date = new Date(`${value}T00:00:00`)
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
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
  onLoadSample: () => void
  onNavigate: (section: WorkspaceSection) => void
}) {
  const [copyStatus, setCopyStatus] = useState('')

  async function copyAnalysisId() {
    if (!analysis || isSample) return
    try {
      await navigator.clipboard.writeText(analysis.analysis_id)
      setCopyStatus('Analysis ID copied.')
    } catch {
      setCopyStatus('Copy was blocked. Select and copy the ID above.')
    }
  }

  if (!analysis) {
    return (
      <>
        <SectionHeader
          description="Run a satellite analysis for real results, or load a clearly marked synthetic fixture to test the interface."
          eyebrow="ENVIRONMENTAL INTELLIGENCE"
          title="A clearer view of a changing planet."
        />
        <div className="welcome-panel">
          <div className="welcome-copy">
            <p className="eyebrow">YOUR MONITORING WORKSPACE</p>
            <h2>Observe change. Keep the evidence in view.</h2>
            <p>
              Compare genuine Sentinel-2 observations and Dynamic World land-cover information across a region you choose.
            </p>
            <div className="welcome-actions">
              <button
                className="button button--primary"
                onClick={() => onNavigate('explorer')}
                type="button"
              >
                Define an analysis
                <span aria-hidden="true">&gt;</span>
              </button>
              <button className="button button--small" onClick={onLoadSample} type="button">
                Load sample data
              </button>
            </div>
            <p className="sample-action-note">
              Sample values are synthetic UI test inputs only; no API request or satellite retrieval is made.
            </p>
          </div>
          <div className="welcome-graphic" aria-hidden="true">
            <div className="graphic-orbit graphic-orbit--one" />
            <div className="graphic-orbit graphic-orbit--two" />
            <div className="graphic-continent graphic-continent--one" />
            <div className="graphic-continent graphic-continent--two" />
            <span className="graphic-dot graphic-dot--one" />
            <span className="graphic-dot graphic-dot--two" />
          </div>
        </div>
        <div className="overview-empty-grid">
          <MetricCard label="Monitored area" value="—" detail="No region selected" />
          <MetricCard label="Vegetation change" value="—" detail="No analysis yet" tone="sage" />
          <MetricCard label="Built-up change" value="—" detail="No analysis yet" tone="amber" />
          <MetricCard label="Observation quality" value="—" detail="No satellite observations" tone="ink" />
        </div>
        <div className="card empty-summary">
          <span className="empty-status-dot" />
          <div>
            <strong>No analysis has been run</strong>
            <p>Environmental measurements and detected changes will appear after a successful API analysis.</p>
          </div>
        </div>
      </>
    )
  }

  const change = analysis.change_detection_results
  const area = analysis.selected_region_area_square_kilometres
  const centroidRing = analysis.selected_region.coordinates[0]
  const centerLongitude =
    centroidRing.reduce((sum, point) => sum + point[0], 0) / centroidRing.length
  const centerLatitude =
    centroidRing.reduce((sum, point) => sum + point[1], 0) / centroidRing.length

  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'Synthetic fixture values demonstrate the interface only; they are not satellite observations or environmental evidence.'
            : 'A decision-ready snapshot of the latest evidence-backed comparison.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'DASHBOARD OVERVIEW'}
        title={isSample ? 'Sample monitoring overview' : 'Monitoring overview'}
      />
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
            <small>{centerLatitude.toFixed(3)}°, {centerLongitude.toFixed(3)}° · Polygon</small>
          </div>
        </div>
        <div className="context-divider" />
        <div className="period-summary">
          <span className="card-kicker">OBSERVATION PERIODS</span>
          <div><span>Baseline</span><strong>{analysis.baseline_period.start_date} — {analysis.baseline_period.end_date}</strong></div>
          <div><span>Comparison</span><strong>{analysis.comparison_period.start_date} — {analysis.comparison_period.end_date}</strong></div>
        </div>
        <div className="context-divider" />
        <div className="analysis-id-summary">
          <span className="card-kicker">{isSample ? 'SAMPLE FIXTURE' : 'SAVED ANALYSIS ID'}</span>
          <code>{isSample ? 'SAMPLE ONLY' : analysis.analysis_id}</code>
          <small>
            {isSample
              ? 'Not a saved analysis; cannot be reopened.'
              : 'Automatically created when the analysis succeeds. Keep it to reopen this result.'}
          </small>
          {!isSample && (
            <button className="text-button" onClick={copyAnalysisId} type="button">
              Copy ID
            </button>
          )}
          {copyStatus && <small aria-live="polite">{copyStatus}</small>}
        </div>
      </div>

      <div className="metric-grid">
        <MetricCard
          detail={isSample ? 'Synthetic fixture value; not a measured area' : 'Spherical AOI estimate · equal-area grid used for change area'}
          label={isSample ? 'Sample AOI area' : 'Monitored area'}
          value={`${formatNumber(area)} km²`}
          tone="ink"
        />
        <MetricCard
          detail={isSample ? 'Synthetic fixture signal; not an observation' : change?.vegetation.interpretation ?? 'Change detection not requested'}
          label={isSample ? 'Sample vegetation signal' : 'Vegetation signal'}
          value={change ? formatNumber(change.vegetation.mean_ndvi_change, 3) : '—'}
          tone="green"
        />
        <MetricCard
          detail={
            isSample
              ? 'Synthetic fixture signal; not an observation'
              : change?.urban.interpretation ??
                (hasModule(analysis, 'change_detection') ? 'No comparable result' : 'Change detection not requested')
          }
          label={isSample ? 'Sample built-up signal' : 'Built-up signal'}
          value={change ? formatNumber(change.urban.mean_built_probability_change, 3) : '—'}
          tone="amber"
        />
        <MetricCard
          detail={isSample ? 'Synthetic coverage fields; zero satellite observations retrieved' : 'Sentinel-2 valid AOI coverage · baseline / comparison'}
          label={isSample ? 'Sample quality fields' : 'Observation quality'}
          value={isSample ? 'Synthetic' : `${formatNumber(analysis.data_quality.sentinel2_baseline.valid_coverage_percent, 0)}% / ${formatNumber(analysis.data_quality.sentinel2_comparison.valid_coverage_percent, 0)}%`}
          tone="sage"
        />
      </div>

      <div className="overview-grid">
        <article className="card change-summary-card">
          <div className="card-heading">
            <div>
              <p className="eyebrow">{isSample ? 'SYNTHETIC SCREENING OUTPUT' : 'DETECTED SIGNALS'}</p>
              <h3>{isSample ? 'Illustrative change signals' : 'Environmental change'}</h3>
            </div>
            {change && <span className={`status-pill${!isSample && change.status === 'available' ? ' status-pill--green' : ''}`}>{isSample ? 'sample only' : change.status}</span>}
          </div>
          {change ? (
            <div className="change-summary-list">
              <div>
                <span className="signal-marker signal-marker--vegetation" />
                <span><strong>{isSample ? 'Illustrative vegetation signal' : change.vegetation.interpretation}</strong><small>{isSample ? 'Synthetic index and class-probability values' : 'NDVI and Dynamic World indicators'}</small></span>
                <b><AreaValue area={change.vegetation.possible_decline_area} /></b>
              </div>
              <div>
                <span className="signal-marker signal-marker--built" />
                <span><strong>{isSample ? 'Illustrative built-up signal' : change.urban.interpretation}</strong><small>{isSample ? 'Synthetic index and class-probability values' : 'NDBI and built probability screening'}</small></span>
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
              <p className="eyebrow">{isSample ? 'SYNTHETIC FIELDS' : 'DATA COVERAGE'}</p>
              <h3>{isSample ? 'No satellite observations' : 'Satellite observations'}</h3>
            </div>
            <span className="coverage-icon" aria-hidden="true">S2</span>
          </div>
          {isSample ? (
            <p className="sample-observation-note">
              {SAMPLE_DATA_NOTICE} Sample counts, dates, and coverage fields below are synthetic.
            </p>
          ) : (
            <>
              <ObservationRow label="Baseline" metadata={analysis.data_quality.sentinel2_baseline} />
              <ObservationRow label="Comparison" metadata={analysis.data_quality.sentinel2_comparison} />
            </>
          )}
          <div className="observation-source">
            {analysis.satellite_sources.map((source) => <span key={source}>{source}</span>)}
          </div>
        </article>
      </div>

      <div className="section-subheading">
        <div>
          <p className="eyebrow">{isSample ? 'SYNTHETIC INDICATOR SNAPSHOT' : 'INDICATOR SNAPSHOT'}</p>
          <h2>{isSample ? 'Illustrative period values' : 'Period summaries'}</h2>
        </div>
        <button className="inline-link" onClick={() => onNavigate('trends')} type="button">
          Explore index summaries <span aria-hidden="true">&gt;</span>
        </button>
      </div>
      <IndexTrends analysis={analysis} isSample={isSample} />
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
                  <th scope="col">{isSample ? 'Sample baseline value' : 'Baseline probability'}</th>
                  <th scope="col">{isSample ? 'Sample comparison value' : 'Comparison probability'}</th>
                  <th scope="col">{isSample ? 'Sample baseline area' : 'Baseline expected area'}</th>
                  <th scope="col">{isSample ? 'Sample comparison area' : 'Comparison expected area'}</th>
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
                      <td>{formatNumber(baselineClass.probability_weighted_area_hectares, 1)} ha</td>
                      <td>{formatNumber(comparisonClass?.probability_weighted_area_hectares, 1)} ha</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </article>
      )}
      {distribution?.warnings.map((warning) => (
        <p className="warning-line" key={warning}>{warning}</p>
      ))}
    </>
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
}: {
  analysis: AnalysisResponse | null
  isSample: boolean
}) {
  const [isDownloadingPdf, setIsDownloadingPdf] = useState(false)
  const [reportError, setReportError] = useState<string | null>(null)
  const [reportStatus, setReportStatus] = useState<string | null>(null)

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
    link.download = `terrawatch-${isSample ? 'sample' : 'analysis'}-${analysis.analysis_id}.json`
    document.body.append(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function downloadPdf() {
    if (!analysis || isSample) return
    setIsDownloadingPdf(true)
    setReportError(null)
    setReportStatus(null)
    try {
      const report = await fetchAnalysisReport(analysis.analysis_id)
      const url = URL.createObjectURL(report)
      const link = document.createElement('a')
      link.href = url
      link.download = `terrawatch-environmental-report-${analysis.analysis_id}.pdf`
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      setReportStatus('PDF download started. Check your browser downloads if it does not appear.')
    } catch (error: unknown) {
      setReportError(
        error instanceof Error ? error.message : 'The PDF report could not be downloaded.',
      )
    } finally {
      setIsDownloadingPdf(false)
    }
  }

  return (
    <>
      <SectionHeader
        description={
          isSample
            ? 'Sample values cannot be turned into an environmental report. Export the fixture as explicitly marked JSON for UI testing.'
            : 'PDF reports are available after a real analysis finishes and is saved. The analysis ID is generated automatically; no manual ID is needed to create or download a new report.'
        }
        eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'ENVIRONMENTAL REPORTS'}
        title={isSample ? 'Sample export only' : 'Evidence-backed report'}
      />
      {analysis ? (
        <article className="card report-card">
          <div className="report-icon" aria-hidden="true">
            <svg viewBox="0 0 28 28" fill="none">
              <path d="M6 3.5h11l5 5V24H6V3.5Z" stroke="currentColor" strokeWidth="1.6" />
              <path d="M17 4v5h5M9 14h10M9 18h10" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
            </svg>
          </div>
          <div className="report-copy">
            <p className="eyebrow">{isSample ? 'SYNTHETIC UI FIXTURE' : 'SAVED ANALYSIS'}</p>
            <h2>{isSample ? 'Sample data · not evidence' : `Analysis ${analysis.analysis_id.slice(0, 8)}…`}</h2>
            <p>
              {isSample
                ? `${SAMPLE_DATA_NOTICE} No PDF is available for this fixture.`
                : `The PDF includes sources, observations, measured indices, model outputs, possible changes, mapped area and limitations for ${analysis.satellite_sources.join(' and ')}. It is not a causal assessment.`}
            </p>
            <div className="report-meta">
              <span>{analysis.requested_analysis_modules.join(' · ')}</span>
              <span>{analysis.baseline_period.start_date} → {analysis.comparison_period.end_date}</span>
            </div>
          </div>
          <div className="report-actions">
            <button
              className="button button--primary"
              disabled={isSample || isDownloadingPdf}
              onClick={downloadPdf}
              type="button"
            >
              {isSample ? 'PDF unavailable for sample' : isDownloadingPdf ? 'Preparing PDF…' : 'Download PDF'}
              {!isSample && <span aria-hidden="true">↓</span>}
            </button>
            <button className="button button--small" onClick={downloadAnalysis} type="button">
              {isSample ? 'Export marked sample JSON' : 'Download JSON'}
            </button>
          </div>
        </article>
      ) : (
        <EmptyState
          description="Go to Satellite explorer, enter your own area and observation dates, and run a real analysis. Once it completes and is saved, its PDF and JSON downloads appear here."
          title="Run an analysis to create a report"
        />
      )}
      {reportError && <p className="form-error" role="alert">{reportError}</p>}
      {reportStatus && <p className="download-status" role="status">{reportStatus}</p>}
      <div className="notice-banner notice-banner--subtle">
        <strong>{isSample ? 'Sample export warning' : 'Report provenance'}</strong>
        <span>
          {isSample
            ? 'The JSON export is marked as synthetic UI test data. It is not submitted to the backend, persisted, or suitable as environmental evidence.'
            : 'The PDF uses saved analysis values only. It embeds a Sentinel-2 tile preview when the temporary Earth Engine map URL is available; otherwise, it clearly labels the AOI outline-only map.'}
        </span>
      </div>
    </>
  )
}

export function AnalysisViews({
  section,
  analysis,
  isSample,
  onLoadSample,
  onNavigate,
}: AnalysisViewsProps) {
  switch (section) {
    case 'overview':
      return <OverviewView analysis={analysis} isSample={isSample} onLoadSample={onLoadSample} onNavigate={onNavigate} />
    case 'change':
      return <ChangeView analysis={analysis} isSample={isSample} />
    case 'land-cover':
      return <LandCoverView analysis={analysis} isSample={isSample} />
    case 'trends':
      return <TrendView analysis={analysis} isSample={isSample} />
    case 'evidence':
      return <EvidenceView analysis={analysis} isSample={isSample} />
    case 'reports':
      return <ReportsView analysis={analysis} isSample={isSample} />
    default:
      return null
  }
}

