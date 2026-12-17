import type { GeoJSONPolygon } from '../types/analysis'

const EARTH_MEAN_RADIUS_METRES = 6_371_008.8

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function ringAreaSquareMetres(ring: number[][]): number {
  const radians = ring.map(([longitude, latitude]) => [
    (longitude * Math.PI) / 180,
    (latitude * Math.PI) / 180,
  ])
  let sum = 0
  for (let index = 0; index < radians.length - 1; index += 1) {
    const [longitude1, latitude1] = radians[index]
    const [longitude2, latitude2] = radians[index + 1]
    const longitudeDelta =
      ((longitude2 - longitude1 + Math.PI) % (2 * Math.PI) +
        2 * Math.PI) %
        (2 * Math.PI) -
      Math.PI
    sum += longitudeDelta * (Math.sin(latitude1) + Math.sin(latitude2))
  }
  return (Math.abs(sum) * EARTH_MEAN_RADIUS_METRES ** 2) / 2
}

export function estimatePolygonAreaSquareKilometres(
  polygon: GeoJSONPolygon | null,
): number | null {
  if (!polygon || polygon.coordinates.length === 0) return null
  const [shell, ...holes] = polygon.coordinates
  if (!shell || shell.length < 4) return null
  const area = Math.max(
    0,
    ringAreaSquareMetres(shell) -
      holes.reduce((total, ring) => total + ringAreaSquareMetres(ring), 0),
  )
  return area / 1_000_000
}

function polygonFromGeoJson(value: unknown): unknown[][][] | null {
  if (!isRecord(value)) return null
  const geometry =
    value.type === 'Feature' && isRecord(value.geometry)
      ? value.geometry
      : value
  if (
    geometry.type !== 'Polygon' ||
    !Array.isArray(geometry.coordinates) ||
    !geometry.coordinates.every(Array.isArray)
  ) {
    return null
  }
  return geometry.coordinates as unknown[][][]
}

function validateAndCloseRing(coordinates: unknown[]): number[][] {
  const ring = coordinates.map((point) => {
    if (
      !Array.isArray(point) ||
      point.length !== 2 ||
      typeof point[0] !== 'number' ||
      typeof point[1] !== 'number' ||
      !Number.isFinite(point[0]) ||
      !Number.isFinite(point[1]) ||
      point[0] < -180 ||
      point[0] > 180 ||
      point[1] < -90 ||
      point[1] > 90
    ) {
      throw new Error('Coordinates must be valid longitude, latitude pairs within the Earth’s bounds.')
    }
    return [point[0], point[1]]
  })

  if (ring.length === 0) {
    throw new Error('The polygon contains an empty boundary ring.')
  }

  const first = ring[0]
  const last = ring[ring.length - 1]
  if (first && last && (first[0] !== last[0] || first[1] !== last[1])) {
    ring.push([...first])
  }

  const distinctPoints = new Set(
    ring.slice(0, -1).map(([longitude, latitude]) => `${longitude},${latitude}`),
  )
  if (distinctPoints.size < 3 || ring.length < 4) {
    throw new Error('Enter at least three distinct boundary points to make a polygon.')
  }

  return ring
}

function validateAndClosePolygon(rings: unknown[][][]): GeoJSONPolygon {
  if (rings.length === 0) {
    throw new Error('The GeoJSON Polygon does not contain a boundary ring.')
  }
  const coordinates = rings.map(validateAndCloseRing)
  const polygon: GeoJSONPolygon = { type: 'Polygon', coordinates }
  if (!estimatePolygonAreaSquareKilometres(polygon)) {
    throw new Error('The polygon must enclose a non-zero area.')
  }
  return polygon
}

export function parseAreaOfInterestInput(input: string): GeoJSONPolygon {
  const trimmedInput = input.trim()
  if (!trimmedInput) {
    throw new Error('Enter polygon coordinates or paste a GeoJSON Polygon.')
  }

  if (trimmedInput.startsWith('{')) {
    let parsed: unknown
    try {
      parsed = JSON.parse(trimmedInput)
    } catch {
      throw new Error('The pasted GeoJSON is not valid JSON.')
    }

    if (isRecord(parsed) && parsed.type === 'FeatureCollection') {
      if (!Array.isArray(parsed.features) || parsed.features.length !== 1) {
        throw new Error('Use a GeoJSON FeatureCollection containing exactly one area feature.')
      }
      parsed = parsed.features[0]
    }

    const rings = polygonFromGeoJson(parsed)
    if (!rings) {
      throw new Error('Paste a GeoJSON Polygon, Feature, or single-feature FeatureCollection.')
    }
    return validateAndClosePolygon(rings)
  }

  const coordinates = trimmedInput.split(/\r?\n/).map((line, index) => {
    const match = line.trim().match(
      /^(-?(?:\d+\.?\d*|\.\d+))\s*[, ]\s*(-?(?:\d+\.?\d*|\.\d+))$/,
    )
    if (!match) {
      throw new Error(`Coordinate line ${index + 1} must be written as longitude, latitude.`)
    }
    return [Number(match[1]), Number(match[2])]
  })

  return validateAndClosePolygon([coordinates])
}
