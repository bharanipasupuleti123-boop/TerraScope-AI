import { lazy, Suspense, useState } from 'react'

import { LandCoverChart, NDVIComparisonChart } from './AnalysisCharts'
import { fetchAnalysisReport } from '../services/api'
import type {
  AnalysisResponse,
  DynamicWorldClass,
  DynamicWorldPeriod,
  IndexStatistics as IndexStatisticsData,
} from '../types/analysis'
import type { WorkspaceSection } from './SidebarNavigation'
import './AnalysisReportView.css'

const MapExplorer = lazy(() =>
  import('./MapExplorer').then((module) => ({ default: module.MapExplorer })),
)

interface AnalysisReportViewProps {
  analysis: AnalysisResponse
  isSample: boolean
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
  const parsed = new Date(value.includes('T') ? value : `${value}T00:00:00`)
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(parsed)
}

function approximateCenter(analysis: AnalysisResponse): string {
  const outerRing = analysis.selected_region.coordinates[0] ?? []
  const vertices = outerRing.slice(0, -1)
  if (vertices.length === 0) return 'Not reported'
  const longitude =
    vertices.reduce((total, point) => total + point[0], 0) / vertices.length
  const latitude =
    vertices.reduce((total, point) => total + point[1], 0) / vertices.length
  return `${Math.abs(latitude).toFixed(4)}° ${latitude < 0 ? 'S' : 'N'}, ${Math.abs(longitude).toFixed(4)}° ${longitude < 0 ? 'W' : 'E'}`
}

function availability(analysis: AnalysisResponse) {
  const sentinel2Available =
    analysis.data_quality.sentinel2_baseline.available_image_count > 0 &&
    analysis.data_quality.sentinel2_comparison.available_image_count > 0
  const landCover = analysis.land_cover_distribution
  const landCoverAvailable =
    landCover?.available === true &&
    landCover.baseline !== null &&
    landCover.comparison !== null
  const change = analysis.change_detection_results

  return [
    {
      label: 'Sentinel-2',
      value: sentinel2Available ? 'Both periods available' : 'Incomplete',
      tone: sentinel2Available ? 'available' : 'limited',
    },
    {
      label: 'Dynamic World',
      value:
        !analysis.requested_analysis_modules.includes('land_cover')
          ? 'Not requested'
          : landCoverAvailable
            ? 'Both periods available'
            : 'Incomplete or unavailable',
      tone: landCoverAvailable ? 'available' : 'limited',
    },
    {
      label: 'Change detection',
      value:
        !analysis.requested_analysis_modules.includes('change_detection')
          ? 'Not requested'
          : change?.status ?? 'No result returned',
      tone: change?.status === 'available' ? 'available' : 'limited',
    },
  ]
}

function SectionHeading({
  id,
  letter,
  title,
  detail,
}: {
  id?: string
  letter: string
  title: string
  detail?: string
}) {
  return (
    <div className="analysis-report-section-heading">
      <span aria-hidden="true">{letter}</span>
      <div>
        <h2 id={id}>{title}</h2>
        {detail && <p>{detail}</p>}
      </div>
    </div>
  )
}

function IndexStatistics({
  analysis,
}: {
  analysis: AnalysisResponse
}) {
  const index = analysis.ndvi_results
  if (!index) {
    return (
      <p className="report-empty-note">
        {analysis.requested_analysis_modules.includes('indices')
          ? 'NDVI was requested, but no result was returned.'
          : 'Environmental indices were not requested for this analysis.'}
      </p>
    )
  }

  const baseline = index.baseline.statistics
  const comparison = index.comparison.statistics
  const difference =
    baseline.mean !== null && comparison.mean !== null
      ? comparison.mean - baseline.mean
      : null
  const interpretation =
    difference === null
      ? 'A mean NDVI comparison could not be calculated for both periods.'
      : difference > 0
        ? `Mean NDVI increased by ${formatNumber(difference, 3)} between the baseline and comparison summaries. This is a spectral-index difference, not proof of ecological recovery.`
        : difference < 0
          ? `Mean NDVI decreased by ${formatNumber(Math.abs(difference), 3)} between the baseline and comparison summaries. This alone does not establish deforestation or its cause.`
          : 'Mean NDVI was unchanged at the reported precision.'

  return (
    <>
      <div className="report-index-interpretation">
        <strong>{interpretation}</strong>
        <span>
          NDVI reflects red and near-infrared surface response. It cannot by itself
          establish vegetation type, ecological recovery, deforestation, or why a
          surface signal changed.
        </span>
      </div>
      <div className="report-table-scroll">
        <table className="analysis-report-table">
          <thead>
            <tr>
              <th scope="col">Period</th>
              <th scope="col">Mean</th>
              <th scope="col">Median</th>
              <th scope="col">Observed range</th>
              <th scope="col">Valid pixels</th>
            </tr>
          </thead>
          <tbody>
            {([
              { period: 'Baseline', statistics: baseline },
              { period: 'Comparison', statistics: comparison },
            ] satisfies Array<{ period: string; statistics: IndexStatisticsData }>).map(
              ({ period, statistics }) => (
              <tr key={period}>
                <th scope="row">{period}</th>
                <td>{formatNumber(statistics.mean, 3)}</td>
                <td>{formatNumber(statistics.median, 3)}</td>
                <td>
                  {statistics.minimum === null || statistics.maximum === null
                    ? '—'
                    : `${formatNumber(statistics.minimum, 3)} to ${formatNumber(statistics.maximum, 3)}`}
                </td>
                <td>{statistics.valid_pixel_count.toLocaleString()}</td>
              </tr>
            ))}
            <tr>
              <th scope="row">Comparison − baseline mean</th>
              <td colSpan={4}>{formatNumber(difference, 3)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </>
  )
}

function classAreaDifference(
  baselineClass: DynamicWorldClass,
  comparisonClass: DynamicWorldClass | undefined,
  baseline: DynamicWorldPeriod,
  comparison: DynamicWorldPeriod | null,
): { squareKilometres: number | null; percent: number | null } {
  if (!comparisonClass || !comparison) {
    return { squareKilometres: null, percent: null }
  }
  const differenceHectares =
    comparisonClass.probability_weighted_area_hectares -
    baselineClass.probability_weighted_area_hectares
  const hasValidDenominators =
    baseline.valid_area_hectares > 0 &&
    comparison.valid_area_hectares > 0 &&
    baselineClass.probability_weighted_area_hectares > 0
  return {
    squareKilometres: differenceHectares / 100,
    percent: hasValidDenominators
      ? (differenceHectares /
          baselineClass.probability_weighted_area_hectares) *
        100
      : null,
  }
}

function LandCoverAreaTable({ analysis }: { analysis: AnalysisResponse }) {
  const distribution = analysis.land_cover_distribution
  const baseline = distribution?.baseline
  const comparison = distribution?.comparison
  if (!baseline || !comparison) {
    return (
      <p className="report-empty-note">
        {distribution && !distribution.available
          ? 'Dynamic World did not return valid observations for both selected periods.'
          : 'A baseline and comparison class summary are required to calculate area differences.'}
      </p>
    )
  }

  return (
    <div className="report-table-scroll">
      <table className="analysis-report-table analysis-report-table--land-cover">
        <thead>
          <tr>
            <th scope="col">Class</th>
            <th scope="col">Baseline expected area</th>
            <th scope="col">Comparison expected area</th>
            <th scope="col">Difference (km²)</th>
            <th scope="col">Change vs. baseline (%)</th>
          </tr>
        </thead>
        <tbody>
          {baseline.classes.map((baselineClass) => {
            const comparisonClass = comparison.classes.find(
              (item) => item.class_id === baselineClass.class_id,
            )
            const difference = classAreaDifference(
              baselineClass,
              comparisonClass,
              baseline,
              comparison,
            )
            return (
              <tr key={baselineClass.class_id}>
                <th scope="row">{baselineClass.class_name}</th>
                <td>
                  {formatNumber(
                    baselineClass.probability_weighted_area_hectares / 100,
                    3,
                  )}{' '}
                  km²
                </td>
                <td>
                  {comparisonClass
                    ? `${formatNumber(comparisonClass.probability_weighted_area_hectares / 100, 3)} km²`
                    : '—'}
                </td>
                <td>{formatNumber(difference.squareKilometres, 3)}</td>
                <td>
                  {difference.percent === null
                    ? '— · no valid baseline denominator'
                    : `${formatNumber(difference.percent, 1)}%`}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function ObservationMetrics({
  label,
  startDate,
  endDate,
  count,
  firstDate,
  lastDate,
  cloudCover,
  coverage,
  detail,
}: {
  label: string
  startDate: string
  endDate: string
  count: number
  firstDate: string | null
  lastDate: string | null
  cloudCover: number | null
  coverage: number | null
  detail?: string
}) {
  return (
    <article className="report-observation">
      <div>
        <h3>{label}</h3>
        <p>{formatDate(startDate)} — {formatDate(endDate)}</p>
      </div>
      <dl>
        <div><dt>Observations</dt><dd>{count}</dd></div>
        <div>
          <dt>Observed dates</dt>
          <dd>{formatDate(firstDate)} — {formatDate(lastDate)}</dd>
        </div>
        <div>
          <dt>Mean scene cloud</dt>
          <dd>{cloudCover === null ? 'Not reported' : `${formatNumber(cloudCover, 1)}%`}</dd>
        </div>
        {coverage !== null && (
          <div><dt>Valid AOI coverage</dt><dd>{formatNumber(coverage, 1)}%</dd></div>
        )}
      </dl>
      {detail && <p className="report-observation-detail">{detail}</p>}
    </article>
  )
}

function ReportExport({
  analysisId,
  isSample,
  onNavigate,
}: {
  analysisId: string
  isSample: boolean
  onNavigate: (section: WorkspaceSection) => void
}) {
  const [isDownloading, setIsDownloading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function download() {
    setIsDownloading(true)
    setError(null)
    try {
      const blob = await fetchAnalysisReport(analysisId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `terrascope-environmental-report-${analysisId}.pdf`
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (downloadError: unknown) {
      setError(
        downloadError instanceof Error
          ? downloadError.message
          : 'The PDF report could not be downloaded.',
      )
    } finally {
      setIsDownloading(false)
    }
  }

  return (
    <section
      aria-labelledby="report-export-heading"
      className="analysis-report-export"
    >
      <div>
        <p className="report-overline">F · REPORT EXPORT</p>
        <h2 id="report-export-heading">Share the evidence, sources, and limitations.</h2>
        <p>
          The PDF is generated from this saved API result and includes its
          metadata, available charts, map preview, and methodological caveats.
        </p>
      </div>
      {isSample ? (
        <button
          className="button button--primary"
          onClick={() => onNavigate('reports')}
          type="button"
        >
          View marked sample export
        </button>
      ) : (
        <button
          className="button button--primary"
          disabled={isDownloading}
          onClick={() => void download()}
          type="button"
        >
          {isDownloading ? 'Preparing PDF…' : 'Download PDF report'}
        </button>
      )}
      {error && <p className="form-error" role="alert">{error}</p>}
    </section>
  )
}

export function AnalysisReportView({
  analysis,
  isSample,
  onNavigate,
}: AnalysisReportViewProps) {
  const dataAvailability = availability(analysis)
  const distribution = analysis.land_cover_distribution
  const dynamicWorldBaseline = distribution?.baseline
  const dynamicWorldComparison = distribution?.comparison
  const warnings = [...new Set([
    ...analysis.data_quality.warnings,
    ...(distribution?.warnings ?? []),
    ...(analysis.change_detection_results?.warnings ?? []),
  ])]

  return (
    <article className="analysis-report">
      {isSample && (
        <div className="analysis-report-sample" role="status">
          Synthetic UI fixture — not satellite observations or environmental evidence.
        </div>
      )}
      <header className="analysis-report-header">
        <div>
          <p className="report-overline">TERRASCOPE AI · ANALYSIS REPORT</p>
          <h1>Environmental monitoring report</h1>
          <p>
            A structured account of the observed satellite measurements,
            model outputs, coverage, and uncertainty for this study area.
          </p>
        </div>
        <button
          className="button button--small"
          onClick={() => onNavigate('overview')}
          type="button"
        >
          Back to overview
        </button>
      </header>

      <section className="analysis-report-summary" aria-label="Analysis summary">
        <div>
          <span>Study area</span>
          <strong>
            {formatNumber(analysis.selected_region_area_square_kilometres, 2)} km²
          </strong>
        </div>
        <div>
          <span>Baseline</span>
          <strong>
            {formatDate(analysis.baseline_period.start_date)} — {formatDate(analysis.baseline_period.end_date)}
          </strong>
        </div>
        <div>
          <span>Comparison</span>
          <strong>
            {formatDate(analysis.comparison_period.start_date)} — {formatDate(analysis.comparison_period.end_date)}
          </strong>
        </div>
        <div>
          <span>Analysis completed</span>
          <strong>{formatDate(analysis.created_at)}</strong>
        </div>
      </section>

      <section className="analysis-report-section" aria-labelledby="report-summary-heading">
        <SectionHeading
          detail="Region, study design, sources, and returned data availability."
          id="report-summary-heading"
          letter="A"
          title="Analysis summary"
        />
        <div className="analysis-report-overview">
          <dl className="analysis-report-facts">
            <div><dt>AOI reference location</dt><dd>{approximateCenter(analysis)} · approximate vertex mean</dd></div>
            <div><dt>Geometry</dt><dd>GeoJSON polygon</dd></div>
            <div><dt>Satellite sources</dt><dd>{analysis.satellite_sources.join(', ') || 'Not reported'}</dd></div>
            <div><dt>Analysis identifier</dt><dd><code>{analysis.analysis_id}</code></dd></div>
          </dl>
          <div className="analysis-report-availability">
            <h3>Data availability</h3>
            {dataAvailability.map((item) => (
              <div className="analysis-report-status" key={item.label}>
                <span>{item.label}</span>
                <strong className={`analysis-report-status--${item.tone}`}>{item.value}</strong>
              </div>
            ))}
          </div>
        </div>
        <p className="analysis-report-lead">
          {analysis.ndvi_results
            ? 'The vegetation comparison below summarizes returned Sentinel-2 index measurements. Read it alongside observation coverage and the limitations in this report.'
            : 'This analysis did not return an NDVI comparison. The sections below present only the available measurements and model outputs.'}
        </p>
      </section>

      <section className="analysis-report-section" aria-labelledby="report-vegetation-heading">
        <SectionHeading
          detail="Observed period means, summary statistics, and a cautious interpretation."
          id="report-vegetation-heading"
          letter="B"
          title="Vegetation analysis"
        />
        <div className="analysis-report-two-column">
          <NDVIComparisonChart
            index={analysis.ndvi_results}
            isSample={isSample}
          />
          <IndexStatistics analysis={analysis} />
        </div>
        <p className="analysis-report-footnote">
          The response provides summary statistics, not an NDVI pixel histogram.
          The observed minimum-to-maximum range is shown where reported; it is
          not a distribution estimate.
        </p>
      </section>

      <section className="analysis-report-section" aria-labelledby="report-land-cover-heading">
        <SectionHeading
          detail="Dynamic World class probabilities and probability-weighted area."
          id="report-land-cover-heading"
          letter="C"
          title="Land-cover analysis"
        />
        <LandCoverChart analysis={analysis} isSample={isSample} />
        <LandCoverAreaTable analysis={analysis} />
        {distribution && (
          <div className="analysis-report-model-note">
            <p>
              <strong>Model interpretation:</strong> {distribution.probability_interpretation_note}
            </p>
            <p>
              Scene-cloud limit {formatNumber(distribution.max_scene_cloud_cover_percent, 1)}%;
              {' '}minimum top-class probability {formatNumber(distribution.minimum_top1_probability, 2)}.
              {' '}Mean top-class probability:
              {' '}{dynamicWorldBaseline
                ? `${formatNumber(dynamicWorldBaseline.mean_top_class_probability * 100, 1)}% baseline`
                : 'not reported for baseline'}
              {dynamicWorldComparison
                ? `, ${formatNumber(dynamicWorldComparison.mean_top_class_probability * 100, 1)}% comparison`
                : ', not reported for comparison'}.
            </p>
            <p>
              Probability-weighted areas are expected areas, not hard pixel
              classifications. The area differences above do not establish
              which pixels changed class.
            </p>
          </div>
        )}
      </section>

      <section className="analysis-report-section" aria-labelledby="report-map-heading">
        <SectionHeading
          detail="Only imagery, index, land-cover, and change layers returned by this analysis are offered."
          id="report-map-heading"
          letter="D"
          title="Geospatial visualization"
        />
        <Suspense fallback={<div className="loading-panel">Loading map layers…</div>}>
          <MapExplorer
            allowSelection={false}
            analysis={analysis}
            areaOfInterest={analysis.selected_region}
            heading="Returned analysis layers"
            isSample={isSample}
            onAreaSelected={() => undefined}
          />
        </Suspense>
      </section>

      <section className="analysis-report-section" aria-labelledby="report-quality-heading">
        <SectionHeading
          detail="Observation counts, dates, coverage, model-probability context, and returned warnings."
          id="report-quality-heading"
          letter="E"
          title="Data quality and limitations"
        />
        <div className="analysis-report-observations">
          <ObservationMetrics
            cloudCover={analysis.data_quality.sentinel2_baseline.mean_scene_cloud_cover_percent}
            count={analysis.data_quality.sentinel2_baseline.available_image_count}
            coverage={analysis.data_quality.sentinel2_baseline.valid_coverage_percent}
            endDate={analysis.data_quality.sentinel2_baseline.end_date}
            firstDate={analysis.data_quality.sentinel2_baseline.first_observation_date}
            label="Sentinel-2 · baseline"
            lastDate={analysis.data_quality.sentinel2_baseline.last_observation_date}
            startDate={analysis.data_quality.sentinel2_baseline.start_date}
          />
          <ObservationMetrics
            cloudCover={analysis.data_quality.sentinel2_comparison.mean_scene_cloud_cover_percent}
            count={analysis.data_quality.sentinel2_comparison.available_image_count}
            coverage={analysis.data_quality.sentinel2_comparison.valid_coverage_percent}
            endDate={analysis.data_quality.sentinel2_comparison.end_date}
            firstDate={analysis.data_quality.sentinel2_comparison.first_observation_date}
            label="Sentinel-2 · comparison"
            lastDate={analysis.data_quality.sentinel2_comparison.last_observation_date}
            startDate={analysis.data_quality.sentinel2_comparison.start_date}
          />
          {dynamicWorldBaseline && distribution?.baseline && (
            <ObservationMetrics
              cloudCover={dynamicWorldBaseline.mean_source_cloud_cover_percent}
              count={dynamicWorldBaseline.candidate_observation_count}
              coverage={dynamicWorldBaseline.valid_coverage_percent}
              detail={`Mean contributing observations per valid pixel: ${formatNumber(dynamicWorldBaseline.mean_contributing_observations_per_valid_pixel, 2)}.`}
              endDate={distribution.baseline.end_date}
              firstDate={dynamicWorldBaseline.first_observation_date}
              label="Dynamic World · baseline"
              lastDate={dynamicWorldBaseline.last_observation_date}
              startDate={distribution.baseline.start_date}
            />
          )}
          {dynamicWorldComparison && distribution?.comparison && (
            <ObservationMetrics
              cloudCover={dynamicWorldComparison.mean_source_cloud_cover_percent}
              count={dynamicWorldComparison.candidate_observation_count}
              coverage={dynamicWorldComparison.valid_coverage_percent}
              detail={`Mean contributing observations per valid pixel: ${formatNumber(dynamicWorldComparison.mean_contributing_observations_per_valid_pixel, 2)}.`}
              endDate={distribution.comparison.end_date}
              firstDate={dynamicWorldComparison.first_observation_date}
              label="Dynamic World · comparison"
              lastDate={dynamicWorldComparison.last_observation_date}
              startDate={distribution.comparison.start_date}
            />
          )}
        </div>
        <div className="analysis-report-notice">
          <strong>Cloud and shadow masking details</strong>
          <p>
            This saved analysis response does not include the Sentinel-2
            cloud/shadow masking method or the excluded scene-classification
            classes. Scene-cloud summaries and valid coverage are shown above;
            masking details are not inferred.
          </p>
        </div>
        {warnings.length > 0 && (
          <div className="analysis-report-warnings">
            <h3>Analysis warnings</h3>
            <ul>{warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
          </div>
        )}
        <ul className="analysis-report-limitations">
          {analysis.important_limitations.map((limitation) => (
            <li key={limitation}>{limitation}</li>
          ))}
        </ul>
      </section>

      <ReportExport
        analysisId={analysis.analysis_id}
        isSample={isSample}
        onNavigate={onNavigate}
      />
    </article>
  )
}
