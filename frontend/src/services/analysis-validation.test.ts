import { describe, expect, it } from 'vitest'

import { getAnalysisFormError } from './analysis-validation'
import type { GeoJSONPolygon } from '../types/analysis'

const areaOfInterest: GeoJSONPolygon = {
  type: 'Polygon',
  coordinates: [[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1], [0, 0]]],
}

const validPeriods = {
  baselineStart: '2022-01-01',
  baselineEnd: '2022-03-31',
  comparisonStart: '2023-01-01',
  comparisonEnd: '2023-03-31',
}

describe('getAnalysisFormError', () => {
  it('rejects areas above the server-provided limit', () => {
    expect(
      getAnalysisFormError({
        areaOfInterest,
        modules: ['indices'],
        ...validPeriods,
        maxAoiAreaSquareKm: 1,
        today: '2026-01-01',
      }),
    ).toContain('above the API limit of 1 km²')
  })

  it('rejects future or overlapping periods and accepts valid submissions', () => {
    const form = {
      areaOfInterest,
      modules: ['indices'] as const,
      maxAoiAreaSquareKm: null,
      today: '2022-01-01',
      ...validPeriods,
    }

    expect(getAnalysisFormError(form)).toBe('Observation periods cannot end in the future.')
    expect(
      getAnalysisFormError({
        ...form,
        today: '2026-01-01',
        comparisonStart: '2022-03-31',
      }),
    ).toBe('The comparison period must start after the baseline period ends.')
    expect(
      getAnalysisFormError({ ...form, today: '2026-01-01' }),
    ).toBeNull()
  })
})
