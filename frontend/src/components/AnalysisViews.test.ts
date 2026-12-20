import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { AnalysisViews } from './AnalysisViews'
import { SAMPLE_ANALYSIS } from '../data/sampleAnalysis'
import type { AnalysisResponse } from '../types/analysis'

function renderView({
  analysis,
  isSample = false,
  section,
}: {
  analysis: AnalysisResponse | null
  isSample?: boolean
  section:
    | 'overview'
    | 'analysis-report'
    | 'reports'
    | 'history'
    | 'land-cover'
    | 'trends'
}) {
  return renderToStaticMarkup(
    createElement(AnalysisViews, {
      analysis,
      analyses: [],
      isSample,
      onAreaSelected: () => undefined,
      onLoadSample: () => undefined,
      onNavigate: () => undefined,
      onOpenAnalysis: () => undefined,
      section,
    }),
  )
}

describe('analysis workspace views', () => {
  it('offers the sample fixture only as a clearly labelled UI preview', () => {
    const markup = renderView({ analysis: null, section: 'overview' })

    expect(markup).toContain('Load sample')
    expect(markup).toContain('never presented as satellite evidence')
  })

  it('keeps sample reports marked synthetic and provides no PDF action', () => {
    const markup = renderView({
      analysis: SAMPLE_ANALYSIS,
      isSample: true,
      section: 'reports',
    })

    expect(markup).toContain('SYNTHETIC UI FIXTURE')
    expect(markup).toContain('PDF generation is disabled for this fixture')
    expect(markup).toContain('Export marked sample JSON')
    expect(markup).not.toContain('Download PDF')
  })

  it('shows the saved analysis identifier in the monitoring overview', () => {
    const markup = renderView({
      analysis: SAMPLE_ANALYSIS,
      section: 'overview',
    })

    expect(markup).toContain('SAVED ANALYSIS ID')
    expect(markup).toContain(SAMPLE_ANALYSIS.analysis_id)
    expect(markup).toContain('Automatically created when the analysis succeeds')
    expect(markup).toContain('Copy ID')
  })

  it('shows an honest empty state when no reports have been saved', () => {
    const markup = renderView({ analysis: null, section: 'reports' })

    expect(markup).toContain('No reports available yet')
    expect(markup).toContain('Run an analysis to create a saved result')
  })

  it('shows baseline, comparison, and differences for returned indices', () => {
    const markup = renderView({
      analysis: SAMPLE_ANALYSIS,
      section: 'trends',
    })

    expect(markup).toContain('Index values and differences')
    expect(markup).toContain('Baseline mean')
    expect(markup).toContain('Comparison mean')
    expect(markup).toContain('Valid pixels (base / comparison)')
  })

  it('renders the editorial report from returned analysis metadata and results', () => {
    const markup = renderView({
      analysis: SAMPLE_ANALYSIS,
      isSample: true,
      section: 'analysis-report',
    })

    expect(markup).toContain('Analysis summary')
    expect(markup).toContain('Vegetation analysis')
    expect(markup).toContain('Land-cover analysis')
    expect(markup).toContain('Geospatial visualization')
    expect(markup).toContain('Data quality and limitations')
    expect(markup).toContain('F · REPORT EXPORT')
    expect(markup).toContain('cannot by itself establish vegetation type')
    expect(markup).toContain('Synthetic UI fixture')
  })

  it('keeps probability-weighted area changes separate from pixel transitions', () => {
    const change = SAMPLE_ANALYSIS.change_detection_results
    const analysis: AnalysisResponse = {
      ...SAMPLE_ANALYSIS,
      change_detection_results: change
        ? {
            ...change,
            transition_matrix: {
              source_dataset: 'GOOGLE/DYNAMICWORLD/V1',
              area_basis: 'Modal labels over paired valid pixels.',
              paired_valid_area: { hectares: 20, square_kilometres: 0.2 },
              rows: [{
                source_class_id: 2,
                source_class_name: 'Grass',
                transitions: [{
                  target_class_id: 6,
                  target_class_name: 'Built area',
                  area: { hectares: 4, square_kilometres: 0.04 },
                }],
              }],
            },
          }
        : null,
    }
    const markup = renderView({ analysis, isSample: true, section: 'land-cover' })

    expect(markup).toContain('Expected area change')
    expect(markup).toContain('SYNTHETIC TRANSITIONS')
    expect(markup).toContain('distinct from the probability-weighted class-area differences')
  })
})
