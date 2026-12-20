import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js'
import type { ChartOptions } from 'chart.js'
import type { ReactNode } from 'react'
import { Bar, Line } from 'react-chartjs-2'

import { SAMPLE_DATA_NOTICE } from '../data/sampleAnalysis'
import type { AnalysisResponse, EnvironmentalIndexResult } from '../types/analysis'

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Tooltip,
  Legend,
)

const axisColor = '#758176'
const gridColor = '#e8ede7'

const lineOptions: ChartOptions<'line'> = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { display: true, position: 'bottom', labels: { usePointStyle: true, boxWidth: 7 } },
    tooltip: { intersect: false, mode: 'index' },
  },
  scales: {
    x: { grid: { display: false }, ticks: { color: axisColor } },
    y: {
      grid: { color: gridColor },
      ticks: { color: axisColor },
      title: { display: true, text: 'Index value' },
    },
  },
}

const barOptions: ChartOptions<'bar'> = {
  responsive: true,
  maintainAspectRatio: false,
  indexAxis: 'y',
  plugins: {
    legend: { display: true, position: 'bottom', labels: { usePointStyle: true, boxWidth: 7 } },
    tooltip: { intersect: false },
  },
  scales: {
    x: { grid: { color: gridColor }, ticks: { color: axisColor } },
    y: { grid: { display: false }, ticks: { color: axisColor } },
  },
}

function MetricChartCard({
  eyebrow,
  title,
  note,
  children,
}: {
  eyebrow: string
  title: string
  note: string
  children: ReactNode
}) {
  return (
    <article className="card chart-card">
      <div className="card-heading">
        <div>
          <p className="eyebrow">{eyebrow}</p>
          <h3>{title}</h3>
        </div>
      </div>
      {children}
      <p className="chart-note">{note}</p>
    </article>
  )
}

function EmptyChart({ message }: { message: string }) {
  return <div className="chart-empty">{message}</div>
}

export function NDVIComparisonChart({
  index,
  isSample,
}: {
  index: EnvironmentalIndexResult | null
  isSample: boolean
}) {
  if (!index) {
    return (
      <article className="card">
        <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE DATA' : 'NDVI'}</p>
        <h3>Vegetation index comparison</h3>
        <EmptyChart message="No NDVI result was returned for this analysis." />
      </article>
    )
  }

  const baselineMean = index.baseline.statistics.mean
  const comparisonMean = index.comparison.statistics.mean
  if (baselineMean === null && comparisonMean === null) {
    return (
      <article className="card">
        <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE DATA' : 'NDVI'}</p>
        <h3>Vegetation index comparison</h3>
        <EmptyChart message="No valid NDVI pixels were available in either period." />
      </article>
    )
  }

  return (
    <MetricChartCard
      eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'SENTINEL-2 PERIOD MEANS'}
      note={`${index.formula} · Unitless index · Period means only; no pixel distribution is returned.`}
      title="Mean NDVI by period"
    >
      <div className="chart-frame">
        <Line
          data={{
            labels: [
              `Baseline · ${index.baseline.window_midpoint_date}`,
              `Comparison · ${index.comparison.window_midpoint_date}`,
            ],
            datasets: [
              {
                label: 'Mean NDVI',
                data: [baselineMean, comparisonMean],
                borderColor: '#174B35',
                backgroundColor: 'rgba(23, 75, 53, 0.1)',
                pointBackgroundColor: ['#52765A', '#D3A34D'],
                pointRadius: 5,
                tension: 0,
                spanGaps: false,
              },
            ],
          }}
          options={{
            ...lineOptions,
            scales: {
              ...lineOptions.scales,
              y: {
                ...lineOptions.scales?.y,
                min: -1,
                max: 1,
              },
            },
          }}
        />
      </div>
    </MetricChartCard>
  )
}

function IndexChart({
  title,
  index,
  isSample,
}: {
  title: string
  index: EnvironmentalIndexResult | null
  isSample: boolean
}) {
  const points = index?.trend_points ?? []
  if (points.length === 0) {
    return <EmptyChart message="Run an index analysis to see period summaries." />
  }
  const values = points.map((point) => point.mean_value)
  if (values.every((value) => value === null)) {
    return <EmptyChart message="No valid pixels were available for this index." />
  }

  return (
    <MetricChartCard
      eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'PERIOD SUMMARY'}
      note={
        isSample
          ? SAMPLE_DATA_NOTICE
          : 'Two period summaries only; this is not a continuous historical trend.'
      }
      title={title}
    >
      <div className="chart-frame">
        <Line
          data={{
            labels: points.map((point) =>
              `${point.period === 'baseline' ? 'Baseline' : 'Comparison'} · ${point.window_midpoint_date}`,
            ),
            datasets: [
              {
                label: title,
                data: values,
                borderColor: '#174B35',
                backgroundColor: 'rgba(23, 75, 53, 0.1)',
                pointBackgroundColor: '#52765A',
                pointRadius: 4,
                tension: 0.25,
                spanGaps: false,
              },
            ],
          }}
          options={lineOptions}
        />
      </div>
    </MetricChartCard>
  )
}

export function IndexTrends({
  analysis,
  isSample = false,
}: {
  analysis: AnalysisResponse | null
  isSample?: boolean
}) {
  return (
    <div className="chart-grid chart-grid--indices">
      <IndexChart title="NDVI · vegetation" index={analysis?.ndvi_results ?? null} isSample={isSample} />
      <IndexChart title="NDMI · moisture" index={analysis?.ndmi_results ?? null} isSample={isSample} />
      <IndexChart title="NDBI · built-up signal" index={analysis?.ndbi_results ?? null} isSample={isSample} />
    </div>
  )
}

export function LandCoverChart({
  analysis,
  isSample = false,
}: {
  analysis: AnalysisResponse | null
  isSample?: boolean
}) {
  const distribution = analysis?.land_cover_distribution
  const baseline = distribution?.baseline
  const comparison = distribution?.comparison
  if (!baseline || !comparison) {
    return (
      <article className="card">
        <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE DATA' : 'DYNAMIC WORLD'}</p>
        <h3>Land-cover distribution</h3>
        <EmptyChart
          message={
            distribution && !distribution.available
              ? 'Dynamic World did not return valid observations for both selected periods.'
              : 'No land-cover period summaries were returned for this analysis.'
          }
        />
      </article>
    )
  }

  const comparisonById = new Map(
    comparison.classes.map((item) => [item.class_id, item]),
  )
  const labels = baseline.classes.map((item) => item.class_name)
  const baselineValues = baseline.classes.map(
    (item) => item.probability_weighted_area_percent,
  )
  const comparisonValues = baseline.classes.map(
    (item) =>
      comparisonById.get(item.class_id)?.probability_weighted_area_percent ?? null,
  )
  const data = {
    labels,
    datasets: [
      {
        label: 'Baseline · probability-weighted area %',
        data: baselineValues,
        backgroundColor: '#9ab59d',
        borderRadius: 4,
      },
      {
        label: 'Comparison · probability-weighted area %',
        data: comparisonValues,
        backgroundColor: '#174B35',
        borderRadius: 4,
      },
    ],
  }

  return (
    <MetricChartCard
      eyebrow={isSample ? 'SYNTHETIC SAMPLE DATA' : 'CLASS DISTRIBUTION'}
      note={isSample ? SAMPLE_DATA_NOTICE : distribution.probability_interpretation_note}
      title="Land-cover comparison"
    >
      <div className="chart-frame chart-frame--land-cover">
        <Bar data={data} options={barOptions} />
      </div>
    </MetricChartCard>
  )
}

export function ChangeAreaChart({
  analysis,
  isSample = false,
}: {
  analysis: AnalysisResponse | null
  isSample?: boolean
}) {
  const areas = analysis?.affected_area
  const values: Array<[string, number | null, string]> = [
    ['Possible vegetation decline', areas?.possible_vegetation_decline?.hectares ?? null, '#789b7b'],
    ['Persistent vegetation loss', areas?.persistent_vegetation_loss?.hectares ?? null, '#174B35'],
    ['Potential built-up expansion', areas?.potential_built_up_expansion?.hectares ?? null, '#bd8b52'],
    ['Persistent built-up expansion', areas?.persistent_built_up_expansion?.hectares ?? null, '#855f39'],
  ]
  const measured = values.filter(([, value]) => value !== null)
  if (measured.length === 0) {
    return (
      <article className="card">
        <p className="eyebrow">{isSample ? 'SYNTHETIC SAMPLE AREAS' : 'MEASURED AREAS'}</p>
        <h3>Environmental change</h3>
        <EmptyChart message="Change-area measurements appear here after running change detection." />
      </article>
    )
  }

  return (
    <MetricChartCard
      eyebrow={isSample ? 'SYNTHETIC SAMPLE AREAS' : 'SCREENED CHANGE AREAS'}
      note={
        isSample
          ? SAMPLE_DATA_NOTICE
          : 'Measured hectares from the analysis; screening criteria are not calibrated probabilities.'
      }
      title="Potential affected area"
    >
      <div className="chart-frame chart-frame--area">
        <Bar
          data={{
            labels: measured.map(([label]) => label),
            datasets: [
              {
                label: 'Area (ha)',
                data: measured.map(([, value]) => value),
                backgroundColor: measured.map(([, , color]) => color),
                borderRadius: 5,
              },
            ],
          }}
          options={{
            ...barOptions,
            plugins: { ...barOptions.plugins, legend: { display: false } },
          }}
        />
      </div>
    </MetricChartCard>
  )
}
