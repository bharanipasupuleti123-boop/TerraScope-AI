import { describe, expect, it } from 'vitest'

import { estimatePolygonAreaSquareKilometres } from './geo'

describe('estimatePolygonAreaSquareKilometres', () => {
  it('estimates the area of a small polygon in square kilometres', () => {
    const area = estimatePolygonAreaSquareKilometres({
      type: 'Polygon',
      coordinates: [[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1], [0, 0]]],
    })

    expect(area).toBeGreaterThan(120)
    expect(area).toBeLessThan(130)
  })

  it('subtracts holes and returns null when no polygon is selected', () => {
    const shellOnly = estimatePolygonAreaSquareKilometres({
      type: 'Polygon',
      coordinates: [[[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2], [0, 0]]],
    })
    const withHole = estimatePolygonAreaSquareKilometres({
      type: 'Polygon',
      coordinates: [
        [[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2], [0, 0]],
        [[0.05, 0.05], [0.05, 0.1], [0.1, 0.1], [0.1, 0.05], [0.05, 0.05]],
      ],
    })

    expect(withHole).toBeLessThan(shellOnly!)
    expect(estimatePolygonAreaSquareKilometres(null)).toBeNull()
  })
})
