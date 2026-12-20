import { describe, expect, it } from 'vitest'

import { SAMPLE_ANALYSIS } from '../data/sampleAnalysis'
import { readAnalysisHistory, writeAnalysisHistory } from './analysis-history'

function createStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial))
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  }
}

describe('analysis history storage', () => {
  it('stores and reads actual analysis responses', () => {
    const storage = createStorage()
    writeAnalysisHistory([SAMPLE_ANALYSIS], storage)

    expect(readAnalysisHistory(storage)).toEqual({
      analyses: [SAMPLE_ANALYSIS],
      warning: null,
    })
  })

  it('surfaces invalid saved history without failing the page', () => {
    const storage = createStorage({
      'terrascope-analysis-history-v1': JSON.stringify([null]),
    })

    expect(readAnalysisHistory(storage)).toEqual({
      analyses: [],
      warning: 'Some saved browser history entries were invalid and were not shown.',
    })
  })
})
