import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  createAnalysis,
  fetchAnalysis,
  fetchAnalysisReport,
  fetchEarthEngineStatus,
  fetchHealth,
} from './api'
import type { AnalysisRequest } from '../types/analysis'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchHealth', () => {
  it('returns a validated backend health response', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: 'ok', service: 'TerraWatch AI API' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    )

    await expect(fetchHealth()).resolves.toEqual({
      status: 'ok',
      service: 'TerraWatch AI API',
    })
  })

  describe('analysis API', () => {
    const analysisRequest: AnalysisRequest = {
      area_of_interest: {
        type: 'Polygon',
        coordinates: [[[-122.5, 37.7], [-122.4, 37.7], [-122.4, 37.8], [-122.5, 37.7]]],
      },
      baseline_start_date: '2022-01-01',
      baseline_end_date: '2022-03-31',
      comparison_start_date: '2023-01-01',
      comparison_end_date: '2023-03-31',
      requested_analysis_modules: ['indices'],
    }

    it('posts the selected region, periods and modules', async () => {
      const result = { analysis_id: 'analysis-123' }
      const fetchMock = vi.fn().mockResolvedValue(
        new Response(JSON.stringify(result), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      vi.stubGlobal('fetch', fetchMock)

      await expect(createAnalysis(analysisRequest)).resolves.toEqual(result)
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringMatching(/\/analyses$/),
        expect.objectContaining({
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(analysisRequest),
        }),
      )
    })

    it('loads a saved analysis and exposes backend validation details', async () => {
      const savedResult = { analysis_id: 'analysis-123' }
      vi.stubGlobal(
        'fetch',
        vi.fn()
          .mockResolvedValueOnce(
            new Response(JSON.stringify(savedResult), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            }),
          )
          .mockResolvedValueOnce(
            new Response(JSON.stringify({ detail: 'No valid imagery.' }), {
              status: 422,
              headers: { 'Content-Type': 'application/json' },
            }),
          ),
      )

      await expect(fetchAnalysis('analysis-123')).resolves.toEqual(savedResult)
      await expect(createAnalysis(analysisRequest)).rejects.toThrow('No valid imagery.')
    })

    it('downloads the PDF report for the requested saved analysis', async () => {
      const pdf = new Blob(['%PDF-1.4'], { type: 'application/pdf' })
      const fetchMock = vi.fn().mockResolvedValue(
        new Response(pdf, {
          status: 200,
          headers: { 'Content-Type': 'application/pdf' },
        }),
      )
      vi.stubGlobal('fetch', fetchMock)

      const result = await fetchAnalysisReport('analysis/123')

      expect(result.type).toBe('application/pdf')
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringMatching(/\/analyses\/analysis%2F123\/report\.pdf$/),
        { headers: { Accept: 'application/pdf' } },
      )
    })

    it('surfaces a missing saved report as an API error', async () => {
      vi.stubGlobal(
        'fetch',
        vi.fn().mockResolvedValue(
          new Response(JSON.stringify({ detail: 'Analysis was not found.' }), {
            status: 404,
            headers: { 'Content-Type': 'application/json' },
          }),
        ),
      )

      await expect(fetchAnalysisReport('missing')).rejects.toThrow(
        'Analysis was not found.',
      )
    })

    it('reads Earth Engine readiness without requiring credentials in the client', async () => {
      const status = {
        available: false,
        project_id_configured: false,
        reason: 'not_configured',
        message: 'Configure the backend.',
      }
      vi.stubGlobal(
        'fetch',
        vi.fn().mockResolvedValue(
          new Response(JSON.stringify(status), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          }),
        ),
      )

      await expect(fetchEarthEngineStatus()).resolves.toEqual(status)
    })
  })

  it('reports an unsuccessful backend response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 503 })))

    await expect(fetchHealth()).rejects.toThrow('Backend health request failed (503).')
  })
})
