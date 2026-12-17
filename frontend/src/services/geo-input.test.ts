import { describe, expect, it } from 'vitest'

import { parseAreaOfInterestInput } from './geo'

describe('parseAreaOfInterestInput', () => {
  it('accepts user-entered lon/lat pairs and closes an open ring', () => {
    const polygon = parseAreaOfInterestInput(
      '-122.5, 37.7\n-122.4, 37.7\n-122.4, 37.8',
    )

    expect(polygon).toEqual({
      type: 'Polygon',
      coordinates: [[
        [-122.5, 37.7],
        [-122.4, 37.7],
        [-122.4, 37.8],
        [-122.5, 37.7],
      ]],
    })
  })

  it('accepts a GeoJSON Feature and preserves its interior rings', () => {
    const polygon = parseAreaOfInterestInput(JSON.stringify({
      type: 'Feature',
      properties: {},
      geometry: {
        type: 'Polygon',
        coordinates: [
          [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]],
          [[0.2, 0.2], [0.2, 0.4], [0.4, 0.4], [0.2, 0.2]],
        ],
      },
    }))

    expect(polygon.coordinates).toHaveLength(2)
    expect(polygon.coordinates[1][0]).toEqual([0.2, 0.2])
    expect(polygon.coordinates[1].at(-1)).toEqual([0.2, 0.2])
  })

  it('accepts a single-feature GeoJSON FeatureCollection', () => {
    const polygon = parseAreaOfInterestInput(JSON.stringify({
      type: 'FeatureCollection',
      features: [{
        type: 'Feature',
        geometry: {
          type: 'Polygon',
          coordinates: [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
        },
        properties: {},
      }],
    }))

    expect(polygon.type).toBe('Polygon')
    expect(polygon.coordinates[0]).toHaveLength(5)
  })

  it.each([
    ['', 'Enter polygon coordinates or paste a GeoJSON Polygon.'],
    ['-122.5, 37.7\n-122.4, nope\n-122.4, 37.8', 'Coordinate line 2 must be written as longitude, latitude.'],
    ['181, 37\n-122, 37\n-121, 38', 'Coordinates must be valid longitude, latitude pairs within the Earth’s bounds.'],
    ['0, 0\n1, 1', 'Enter at least three distinct boundary points to make a polygon.'],
  ])('rejects invalid custom geometry', (input, message) => {
    expect(() => parseAreaOfInterestInput(input)).toThrow(message)
  })
})
