import type { AnalysisResponse } from '../types/analysis'

const HISTORY_STORAGE_KEY = 'terrascope-analysis-history-v1'

export interface AnalysisHistoryReadResult {
  analyses: AnalysisResponse[]
  warning: string | null
}

function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return (
    typeof record.analysis_id === 'string' &&
    typeof record.created_at === 'string' &&
    typeof record.selected_region === 'object' &&
    record.selected_region !== null &&
    typeof record.baseline_period === 'object' &&
    record.baseline_period !== null &&
    typeof record.comparison_period === 'object' &&
    record.comparison_period !== null &&
    Array.isArray(record.requested_analysis_modules)
  )
}

export function readAnalysisHistory(
  storage?: Pick<Storage, 'getItem'>,
): AnalysisHistoryReadResult {
  try {
    if (!storage && typeof window === 'undefined') {
      return {
        analyses: [],
        warning: 'Browser storage is unavailable. Analysis history will last for this session only.',
      }
    }
    const saved = (storage ?? window.localStorage).getItem(HISTORY_STORAGE_KEY)
    if (!saved) return { analyses: [], warning: null }

    const parsed: unknown = JSON.parse(saved)
    if (!Array.isArray(parsed)) {
      return {
        analyses: [],
        warning: 'Saved browser history could not be read. New analyses can still be saved.',
      }
    }

    const analyses = parsed.filter(isAnalysisResponse)
    return {
      analyses,
      warning:
        analyses.length === parsed.length
          ? null
          : 'Some saved browser history entries were invalid and were not shown.',
    }
  } catch {
    return {
      analyses: [],
      warning: 'Browser storage is unavailable. Analysis history will last for this session only.',
    }
  }
}

export function writeAnalysisHistory(
  analyses: AnalysisResponse[],
  storage?: Pick<Storage, 'setItem'>,
): void {
  if (!storage && typeof window === 'undefined') {
    throw new Error('Browser storage is unavailable.')
  }
  const browserStorage = storage ?? window.localStorage
  browserStorage.setItem(
    HISTORY_STORAGE_KEY,
    JSON.stringify(analyses),
  )
}
