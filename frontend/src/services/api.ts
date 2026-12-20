import type {
  AnalysisRequest,
  AnalysisResponse,
  EarthEngineStatus,
  PublicConfig,
} from '../types/analysis'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'

export interface HealthResponse {
  status: 'ok'
  service: string
  analysis_store: 'available'
}

function getApiUrl(path: string): string {
  return `${API_BASE_URL.replace(/\/+$/, '')}/${path.replace(/^\/+/, '')}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function errorDetail(payload: unknown, fallback: string): string {
  if (isRecord(payload) && isRecord(payload.error)) {
    const message =
      typeof payload.error.message === 'string' ? payload.error.message : fallback
    const details = Array.isArray(payload.error.details)
      ? payload.error.details.flatMap((item) =>
          isRecord(item) && typeof item.message === 'string' ? [item.message] : [],
        )
      : []
    const analysisId =
      typeof payload.error.analysis_id === 'string'
        ? ` Analysis ID: ${payload.error.analysis_id}.`
        : ''
    const validationDetails = details.length > 0 ? ` ${details.join(' ')}` : ''
    return `${message}${validationDetails}${analysisId}`
  }
  if (!isRecord(payload) || !('detail' in payload)) return fallback
  if (typeof payload.detail === 'string') return payload.detail
  if (Array.isArray(payload.detail)) {
    const messages = payload.detail.flatMap((item) =>
      isRecord(item) && typeof item.msg === 'string' ? [item.msg] : [],
    )
    if (messages.length > 0) return messages.join(' ')
  }
  return fallback
}

function isAnalysisResponse(value: unknown): value is AnalysisResponse {
  if (!isRecord(value) || !isRecord(value.selected_region)) return false
  if (
    typeof value.analysis_id !== 'string' ||
    typeof value.created_at !== 'string' ||
    value.selected_region.type !== 'Polygon' ||
    !Array.isArray(value.selected_region.coordinates) ||
    !Array.isArray(value.requested_analysis_modules) ||
    !Array.isArray(value.satellite_sources) ||
    typeof value.selected_region_area_square_kilometres !== 'number' ||
    !isRecord(value.baseline_period) ||
    !isRecord(value.comparison_period) ||
    !isRecord(value.spatial_resolution) ||
    !isRecord(value.data_quality) ||
    !isRecord(value.data_quality.sentinel2_baseline) ||
    !isRecord(value.data_quality.sentinel2_comparison) ||
    !isRecord(value.affected_area) ||
    !Array.isArray(value.map_layers) ||
    !Array.isArray(value.important_limitations)
  ) {
    return false
  }
  return (
    typeof value.baseline_period.start_date === 'string' &&
    typeof value.baseline_period.end_date === 'string' &&
    typeof value.comparison_period.start_date === 'string' &&
    typeof value.comparison_period.end_date === 'string' &&
    Array.isArray(value.data_quality.warnings)
  )
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
  requestLabel = 'Request',
): Promise<T> {
  let response: Response
  try {
    response = await fetch(getApiUrl(path), init)
  } catch {
    throw new Error(`${requestLabel} could not reach the TerraScope API.`)
  }

  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(
      errorDetail(payload, `${requestLabel} failed (${response.status}).`),
    )
  }
  if (!isRecord(payload)) {
    throw new Error('The TerraScope API returned an unexpected response.')
  }
  return payload as T
}

export async function fetchHealth(): Promise<HealthResponse> {
  const payload: unknown = await requestJson<unknown>(
    'health',
    undefined,
    'Backend health request',
  )
  if (
    !isRecord(payload) ||
    !('status' in payload) ||
    payload.status !== 'ok' ||
    !('service' in payload) ||
    typeof payload.service !== 'string' ||
    payload.analysis_store !== 'available'
  ) {
    throw new Error('Backend health response had an unexpected format.')
  }

  return {
    status: payload.status,
    service: payload.service,
    analysis_store: payload.analysis_store,
  }
}

export function createAnalysis(request: AnalysisRequest): Promise<AnalysisResponse> {
  return requestJson<unknown>('analyses', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  }).then((payload) => {
    if (!isAnalysisResponse(payload)) {
      throw new Error('The TerraScope API returned an incomplete analysis result.')
    }
    return payload
  })
}

export function fetchAnalysis(analysisId: string): Promise<AnalysisResponse> {
  return requestJson<unknown>(
    `analyses/${encodeURIComponent(analysisId)}`,
  ).then((payload) => {
    if (!isAnalysisResponse(payload)) {
      throw new Error('The TerraScope API returned an incomplete analysis result.')
    }
    return payload
  })
}

export async function fetchAnalysisReport(analysisId: string): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(
      getApiUrl(`analyses/${encodeURIComponent(analysisId)}/report.pdf`),
      { headers: { Accept: 'application/pdf' } },
    )
  } catch {
    throw new Error('Report download could not reach the TerraScope API.')
  }

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null)
    throw new Error(
      errorDetail(payload, `Report download failed (${response.status}).`),
    )
  }
  if (!response.headers.get('content-type')?.toLowerCase().includes('application/pdf')) {
    throw new Error('The TerraScope API returned an unexpected report format.')
  }
  return response.blob()
}

export function fetchEarthEngineStatus(): Promise<EarthEngineStatus> {
  return requestJson<EarthEngineStatus>('earth-engine/status')
}

export async function fetchPublicConfig(): Promise<PublicConfig> {
  const payload = await requestJson<unknown>(
    'config',
    undefined,
    'Configuration request',
  )
  if (
    !isRecord(payload) ||
    typeof payload.max_aoi_area_square_km !== 'number' ||
    !Number.isFinite(payload.max_aoi_area_square_km) ||
    payload.max_aoi_area_square_km <= 0
  ) {
    throw new Error('The API returned an invalid area-of-interest limit.')
  }
  return { max_aoi_area_square_km: payload.max_aoi_area_square_km }
}
