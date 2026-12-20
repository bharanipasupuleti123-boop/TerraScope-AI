import { estimatePolygonAreaSquareKilometres } from './geo'
import type { AnalysisModule, GeoJSONPolygon } from '../types/analysis'

interface AnalysisFormValues {
  areaOfInterest: GeoJSONPolygon | null
  modules: readonly AnalysisModule[]
  baselineStart: string
  baselineEnd: string
  comparisonStart: string
  comparisonEnd: string
  maxAoiAreaSquareKm: number | null
  today: string
}

export function getAnalysisFormError({
  areaOfInterest,
  modules,
  baselineStart,
  baselineEnd,
  comparisonStart,
  comparisonEnd,
  maxAoiAreaSquareKm,
  today,
}: AnalysisFormValues): string | null {
  if (!areaOfInterest) return 'Select an area on the map before running an analysis.'

  const estimatedArea = estimatePolygonAreaSquareKilometres(areaOfInterest)
  if (estimatedArea === null) {
    return 'The selected area could not be measured. Review the polygon boundary.'
  }
  if (maxAoiAreaSquareKm !== null && estimatedArea > maxAoiAreaSquareKm) {
    return `This area is ${estimatedArea.toLocaleString(undefined, { maximumFractionDigits: 2 })} km², above the API limit of ${maxAoiAreaSquareKm.toLocaleString()} km². Reduce the polygon area before running the analysis.`
  }
  if (modules.length === 0) return 'Select at least one analysis module.'
  if (!baselineStart || !baselineEnd || !comparisonStart || !comparisonEnd) {
    return 'Choose both observation periods.'
  }
  if (baselineStart > baselineEnd) {
    return 'The baseline start date must be on or before its end date.'
  }
  if (comparisonStart > comparisonEnd) {
    return 'The comparison start date must be on or before its end date.'
  }
  if (baselineEnd >= comparisonStart) {
    return 'The comparison period must start after the baseline period ends.'
  }
  if (comparisonEnd > today) return 'Observation periods cannot end in the future.'
  return null
}
