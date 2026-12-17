import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import { AnalysisViews } from './AnalysisViews'
import { SAMPLE_ANALYSIS } from '../data/sampleAnalysis'

describe('sample analysis views', () => {
  it('offers the sample fixture from the empty overview', () => {
    const markup = renderToStaticMarkup(
      createElement(AnalysisViews, {
        analysis: null,
        isSample: false,
        onLoadSample: () => undefined,
        onNavigate: () => undefined,
        section: 'overview',
      }),
    )

    expect(markup).toContain('Load sample data')
    expect(markup).toContain('no API request or satellite retrieval')
  })

  it('labels sample report data and disables PDF generation', () => {
    const markup = renderToStaticMarkup(
      createElement(AnalysisViews, {
        analysis: SAMPLE_ANALYSIS,
        isSample: true,
        onLoadSample: () => undefined,
        onNavigate: () => undefined,
        section: 'reports',
      }),
    )

    expect(markup).toContain('SYNTHETIC SAMPLE DATA')
    expect(markup).toContain('PDF unavailable for sample')
    expect(markup).toContain('disabled=""')
    expect(markup).toContain('Export marked sample JSON')
    expect(markup).not.toContain('Download PDF')
  })

  it('explains that real analysis IDs are generated and can be copied', () => {
    const markup = renderToStaticMarkup(
      createElement(AnalysisViews, {
        analysis: SAMPLE_ANALYSIS,
        isSample: false,
        onLoadSample: () => undefined,
        onNavigate: () => undefined,
        section: 'overview',
      }),
    )

    expect(markup).toContain('SAVED ANALYSIS ID')
    expect(markup).toContain(SAMPLE_ANALYSIS.analysis_id)
    expect(markup).toContain('Automatically created when the analysis succeeds')
    expect(markup).toContain('Copy ID')
  })

  it('explains how to create a report when no analysis exists', () => {
    const markup = renderToStaticMarkup(
      createElement(AnalysisViews, {
        analysis: null,
        isSample: false,
        onLoadSample: () => undefined,
        onNavigate: () => undefined,
        section: 'reports',
      }),
    )

    expect(markup).toContain('Run an analysis to create a report')
    expect(markup).toContain('enter your own area and observation dates')
  })
})
