import { useEffect, useMemo, useState } from 'react'
import {
  CircleMarker,
  MapContainer,
  Polygon,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet'
import type { LatLngTuple } from 'leaflet'

import type { AnalysisResponse, GeoJSONPolygon, MapLayer } from '../types/analysis'
import { parseAreaOfInterestInput } from '../services/geo'

interface MapExplorerProps {
  areaOfInterest: GeoJSONPolygon | null
  onAreaSelected: (area: GeoJSONPolygon | null) => void
  analysis: AnalysisResponse | null
  isSample?: boolean
  heading?: string
  allowSelection?: boolean
}

type Position = [latitude: number, longitude: number]

const BASEMAP_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const BASEMAP_ATTRIBUTION = '&copy; OpenStreetMap contributors'
const EMPTY_LAYERS: MapLayer[] = []

function MapClickHandler({
  enabled,
  onPoint,
}: {
  enabled: boolean
  onPoint: (point: Position) => void
}) {
  useMapEvents({
    click(event) {
      if (enabled) {
        onPoint([event.latlng.lat, event.latlng.lng])
      }
    },
  })
  return null
}

function FitSelectedArea({ area }: { area: GeoJSONPolygon | null }) {
  const map = useMap()

  useEffect(() => {
    if (!area) return
    const points = area.coordinates[0].map(
      ([longitude, latitude]) => [latitude, longitude] as LatLngTuple,
    )
    map.fitBounds(points, { padding: [32, 32], maxZoom: 12 })
  }, [area, map])

  return null
}

function MapSizeHandler() {
  const map = useMap()

  useEffect(() => {
    const container = map.getContainer()
    const observer = new ResizeObserver(() => map.invalidateSize({ pan: false }))
    observer.observe(container)
    const frame = requestAnimationFrame(() => map.invalidateSize({ pan: false }))
    return () => {
      observer.disconnect()
      cancelAnimationFrame(frame)
    }
  }, [map])

  return null
}

function MapPanel({
  layer,
  title,
  area,
  points,
  selectionEnabled,
  onPoint,
}: {
  layer: MapLayer | undefined
  title: string
  area: GeoJSONPolygon | null
  points: Position[]
  selectionEnabled: boolean
  onPoint: (point: Position) => void
}) {
  const center: LatLngTuple = area
    ? [
        area.coordinates[0].reduce((sum, point) => sum + point[1], 0) /
          area.coordinates[0].length,
        area.coordinates[0].reduce((sum, point) => sum + point[0], 0) /
          area.coordinates[0].length,
      ]
    : [18, 0]
  const polygonRings: LatLngTuple[][] = area
    ? area.coordinates.map((ring) =>
        ring.map(
          ([longitude, latitude]) => [latitude, longitude] as LatLngTuple,
        ),
      )
    : [points]

  return (
    <div className="map-panel">
      <div className="map-panel-title">
        <span>{title}</span>
        {layer?.period && <small>{layer.period}</small>}
      </div>
      <MapContainer
        center={center}
        className={`leaflet-map${selectionEnabled ? ' leaflet-map--drawing' : ''}`}
        scrollWheelZoom
        zoom={area ? 8 : 2}
      >
        <TileLayer attribution={BASEMAP_ATTRIBUTION} url={BASEMAP_URL} />
        {layer && (
          <TileLayer
            attribution={layer.attribution}
            maxZoom={layer.max_zoom}
            minZoom={layer.min_zoom}
            opacity={0.88}
            url={layer.tile_url_template}
          />
        )}
        {polygonRings[0]?.length >= 2 && (
          <Polygon
            positions={
              polygonRings[0].length >= 3
                ? polygonRings
                : [[...polygonRings[0], polygonRings[0][0]]]
            }
            pathOptions={{
              color: '#174B35',
              fillColor: '#78a17f',
              fillOpacity: 0.18,
              weight: 2,
              dashArray: selectionEnabled ? '5 5' : undefined,
            }}
          />
        )}
        {points.map(([latitude, longitude], index) => (
          <CircleMarker
            center={[latitude, longitude]}
            key={`${latitude}-${longitude}-${index}`}
            pathOptions={{
              color: '#ffffff',
              fillColor: '#174B35',
              fillOpacity: 1,
              weight: 2,
            }}
            radius={5}
            interactive={false}
          />
        ))}
        <MapClickHandler enabled={selectionEnabled} onPoint={onPoint} />
        <FitSelectedArea area={area} />
        <MapSizeHandler />
      </MapContainer>
    </div>
  )
}

function legendStyle(palette: string[] | null): string | undefined {
  if (!palette || palette.length < 2) return undefined
  const stops = palette.map((color, index) => {
    const percent = (index / (palette.length - 1)) * 100
    return `${color} ${percent}%`
  })
  return `linear-gradient(90deg, ${stops.join(', ')})`
}

export function MapExplorer({
  areaOfInterest,
  onAreaSelected,
  analysis,
  isSample = false,
  heading,
  allowSelection = true,
}: MapExplorerProps) {
  const [points, setPoints] = useState<Position[]>([])
  const [isDrawingArea, setIsDrawingArea] = useState(false)
  const [selectedLayerName, setSelectedLayerName] = useState('Sentinel-2 true color')
  const [viewMode, setViewMode] = useState<'single' | 'compare'>('single')
  const [period, setPeriod] = useState<'baseline' | 'comparison' | 'change'>('baseline')
  const [areaError, setAreaError] = useState<string | null>(null)

  const layers = analysis?.map_layers ?? EMPTY_LAYERS
  const selectionEnabled =
    allowSelection && (isDrawingArea || areaOfInterest === null)
  const analysisAreaMatchesSelection =
    areaOfInterest !== null &&
    JSON.stringify(areaOfInterest) === JSON.stringify(analysis?.selected_region)
  const layerNames = useMemo(
    () => [...new Set(layers.map((layer) => layer.name))],
    [layers],
  )
  const activeLayerName = layerNames.includes(selectedLayerName)
    ? selectedLayerName
    : layerNames[0] ?? selectedLayerName
  const layerPeriods = useMemo(
    () => [
      ...new Set(
        layers
          .filter(
            (layer): layer is MapLayer & { period: NonNullable<MapLayer['period']> } =>
              layer.name === activeLayerName && layer.period !== null,
          )
          .map((layer) => layer.period),
      ),
    ],
    [layers, activeLayerName],
  )
  const activePeriod = layerPeriods.includes(period)
    ? period
    : layerPeriods[0] ?? period
  const selectedLayer = layers.find(
    (layer) => layer.name === activeLayerName && layer.period === activePeriod,
  )
  const baselineLayer = layers.find(
    (layer) => layer.name === activeLayerName && layer.period === 'baseline',
  )
  const comparisonLayer = layers.find(
    (layer) => layer.name === activeLayerName && layer.period === 'comparison',
  )
  const selectedLegend = selectedLayer ?? baselineLayer ?? comparisonLayer
  const areaPoints = areaOfInterest
    ? areaOfInterest.coordinates[0].map(
        ([longitude, latitude]) => [latitude, longitude] as Position,
      )
    : []

  function addPoint(point: Position) {
    setPoints((current) => [...current, point])
  }

  function finishArea() {
    if (points.length < 3) return
    const ring = points.map(([latitude, longitude]) => [longitude, latitude])
    ring.push(ring[0])
    try {
      const polygon = parseAreaOfInterestInput(
        JSON.stringify({ type: 'Polygon', coordinates: [ring] }),
      )
      onAreaSelected(polygon)
      setPoints([])
      setIsDrawingArea(false)
      setAreaError(null)
    } catch (error: unknown) {
      setAreaError(
        error instanceof Error ? error.message : 'The drawn boundary is invalid.',
      )
    }
  }

  function drawAnotherArea() {
    setPoints([])
    setIsDrawingArea(true)
    setAreaError(null)
    onAreaSelected(null)
  }

  function chooseLayer(name: string) {
    setSelectedLayerName(name)
    const periods = layers
      .filter(
        (layer): layer is MapLayer & { period: NonNullable<MapLayer['period']> } =>
          layer.name === name && layer.period !== null,
      )
      .map((layer) => layer.period)
    if (periods.length > 0 && !periods.includes(period)) {
      setPeriod(periods[0])
    }
    if (!periods.includes('baseline') || !periods.includes('comparison')) {
      setViewMode('single')
    }
  }

  function choosePeriod(value: string) {
    if (value === 'baseline' || value === 'comparison' || value === 'change') {
      setPeriod(value)
    }
  }

  return (
    <section className="map-card" aria-label={heading ?? 'Satellite monitoring map'}>
      <div className="map-toolbar">
        <div>
          <p className="eyebrow">
            {isSample ? 'SYNTHETIC SAMPLE' : layers.length ? 'ANALYSIS LAYERS' : 'GEOSPATIAL VIEWER'}
          </p>
          <h2>{isSample ? 'Sample area of interest' : heading ?? 'Monitoring map'}</h2>
        </div>
        <div className="map-toolbar-controls">
          {layers.length > 0 && (
            <>
              <label className="map-control">
                <span>Layer</span>
                <select
                  onChange={(event) => chooseLayer(event.target.value)}
                  value={activeLayerName}
                >
                  {layerNames.map((name) => (
                    <option key={name} value={name}>{name}</option>
                  ))}
                </select>
              </label>
              <label className="map-control">
                <span>Period</span>
                <select
                  onChange={(event) => choosePeriod(event.target.value)}
                  value={activePeriod}
                >
                  {layerPeriods.map((layerPeriod) => (
                    <option key={layerPeriod} value={layerPeriod}>
                      {layerPeriod === 'baseline'
                        ? 'Baseline'
                        : layerPeriod === 'comparison'
                          ? 'Comparison'
                          : 'Change'}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          {analysis && (
            <button
              aria-pressed={viewMode === 'compare'}
              className={`button button--small${viewMode === 'compare' ? ' button--selected' : ''}`}
              disabled={
                !analysisAreaMatchesSelection || !baselineLayer || !comparisonLayer
              }
              onClick={() =>
                setViewMode((current) => current === 'single' ? 'compare' : 'single')
              }
              type="button"
            >
              Compare periods
            </button>
          )}
        </div>
      </div>

      <div className={`map-stage${viewMode === 'compare' ? ' map-stage--compare' : ''}`}>
        {viewMode === 'compare' && baselineLayer && comparisonLayer ? (
          <>
            <MapPanel
              area={areaOfInterest}
              layer={analysisAreaMatchesSelection ? baselineLayer : undefined}
              onPoint={addPoint}
              points={points}
              selectionEnabled={selectionEnabled}
              title="Baseline"
            />
            <MapPanel
              area={areaOfInterest}
              layer={analysisAreaMatchesSelection ? comparisonLayer : undefined}
              onPoint={addPoint}
              points={points}
              selectionEnabled={selectionEnabled}
              title="Comparison"
            />
          </>
        ) : (
          <MapPanel
            area={areaOfInterest}
            layer={analysisAreaMatchesSelection ? selectedLayer : undefined}
            onPoint={addPoint}
            points={areaOfInterest ? areaPoints : points}
            selectionEnabled={selectionEnabled}
            title={
              isSample
                ? 'Sample AOI only'
                : selectedLegend?.name ?? (selectionEnabled ? 'Area selection' : 'Basemap')
            }
          />
        )}
        {selectionEnabled && (
          <div className="map-instructions">
            <span className="map-instruction-mark" aria-hidden="true">+</span>
            <span>
              {selectionEnabled
                ? `Click the map to add boundary points (${points.length} selected)`
                : 'Area selected'}
            </span>
          </div>
        )}
        {areaError && <p className="map-data-notice" role="alert">{areaError}</p>}
        {allowSelection && (selectionEnabled || areaOfInterest) && (
          <div className="map-draw-actions">
            {selectionEnabled ? (
              <>
                <button
                  className="button button--small"
                  disabled={points.length < 3}
                  onClick={finishArea}
                  type="button"
                >
                  Close area
                </button>
                <button
                  className="button button--small button--quiet"
                  disabled={points.length === 0}
                  onClick={() => setPoints([])}
                  type="button"
                >
                  Undo all
                </button>
              </>
            ) : (
              <button
                className="button button--small"
                onClick={drawAnotherArea}
                type="button"
              >
                Draw another area
              </button>
            )}
          </div>
        )}
        {analysis && areaOfInterest && !analysisAreaMatchesSelection && (
          <div className="map-data-notice" role="status">
            Map results belong to the previously analysed region.
          </div>
        )}
        {isSample && (
          <div className="map-data-notice sample-map-notice" role="note">
            Synthetic sample: AOI outline only. No satellite imagery or analysis layer is loaded.
          </div>
        )}
      </div>

      <div className="map-footer">
        {selectedLegend?.palette && (
          <div className="map-legend">
            <span>{selectedLegend.name}</span>
            <span className="legend-ramp" style={{ background: legendStyle(selectedLegend.palette) }} />
            {selectedLegend.visualization_min !== null && selectedLegend.visualization_max !== null && (
              <span className="legend-range">
                {selectedLegend.visualization_min} to {selectedLegend.visualization_max}
              </span>
            )}
          </div>
        )}
        <span className="map-attribution">Base map {BASEMAP_ATTRIBUTION.replace('&copy;', '©')}</span>
      </div>
    </section>
  )
}
