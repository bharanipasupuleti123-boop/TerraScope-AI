import type {
  AnalysisRequest,
  AnalysisResponse,
  EarthEngineStatus,
} from '../types/analysis'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1'

export interface HealthResponse {
  status: 'ok'
  service: string
}

function getApiUrl(path: string): string {
  return `${API_BASE_URL.replace(/\/+$/, '')}/${path.replace(/^\/+/, '')}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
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
    throw new Error(`${requestLabel} could not reach the TerraWatch API.`)
  }

  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail =
      isRecord(payload) && typeof payload.detail === 'string'
        ? payload.detail
        : `${requestLabel} failed (${response.status}).`
    throw new Error(detail)
  }
  if (!isRecord(payload)) {
    throw new Error('The TerraWatch API returned an unexpected response.')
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
    typeof payload.service !== 'string'
  ) {
    throw new Error('Backend health response had an unexpected format.')
  }

  return { status: payload.status, service: payload.service }
}

export function createAnalysis(request: AnalysisRequest): Promise<AnalysisResponse> {
  return requestJson<AnalysisResponse>('analyses', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
}

export function fetchAnalysis(analysisId: string): Promise<AnalysisResponse> {
  return requestJson<AnalysisResponse>(
    `analyses/${encodeURIComponent(analysisId)}`,
  )
}

export async function fetchAnalysisReport(analysisId: string): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(
      getApiUrl(`analyses/${encodeURIComponent(analysisId)}/report.pdf`),
      { headers: { Accept: 'application/pdf' } },
    )
  } catch {
    throw new Error('Report download could not reach the TerraWatch API.')
  }

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null)
    const detail =
      isRecord(payload) && typeof payload.detail === 'string'
        ? payload.detail
        : `Report download failed (${response.status}).`
    throw new Error(detail)
  }
  if (!response.headers.get('content-type')?.toLowerCase().includes('application/pdf')) {
    throw new Error('The TerraWatch API returned an unexpected report format.')
  }
  return response.blob()
}

export function fetchEarthEngineStatus(): Promise<EarthEngineStatus> {
  return requestJson<EarthEngineStatus>('earth-engine/status')
}
