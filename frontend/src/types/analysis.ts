export type AnalysisModule = 'indices' | 'land_cover' | 'change_detection'
export type AnalysisPeriod = 'baseline' | 'comparison' | 'change'

export interface GeoJSONPolygon {
  type: 'Polygon'
  coordinates: number[][][]
}

export interface AnalysisRequest {
  area_of_interest: GeoJSONPolygon
  baseline_start_date: string
  baseline_end_date: string
  comparison_start_date: string
  comparison_end_date: string
  requested_analysis_modules: AnalysisModule[]
}

export interface AreaMeasurement {
  hectares: number
  square_kilometres: number
}

export interface MapLayer {
  name: string
  period: AnalysisPeriod | null
  tile_url_template: string
  attribution: string
  min_zoom: number
  max_zoom: number
  visualization_min: number | null
  visualization_max: number | null
  palette: string[] | null
}

export interface ObservationMetadata {
  start_date: string
  end_date: string
  available_image_count: number
  first_observation_date: string | null
  last_observation_date: string | null
  mean_scene_cloud_cover_percent: number | null
  valid_coverage_percent: number
  mean_valid_observations_per_pixel: number
  map_layer: {
    tile_url_template: string
    min_zoom: number
    max_zoom: number
    attribution: string
  }
  warnings: string[]
}

export interface DynamicWorldObservationQuality {
  candidate_observation_count: number
  first_observation_date: string | null
  last_observation_date: string | null
  mean_source_cloud_cover_percent: number | null
  valid_coverage_percent: number
  mean_contributing_observations_per_valid_pixel: number
  warnings: string[]
}

export interface IndexStatistics {
  mean: number | null
  median: number | null
  minimum: number | null
  maximum: number | null
  valid_pixel_count: number
}

export interface IndexPeriodResult {
  period: 'baseline' | 'comparison'
  start_date: string
  end_date: string
  window_midpoint_date: string
  statistics: IndexStatistics
  map_layer: MapLayer
  threshold_measurement: {
    threshold: number
    share_above_threshold_percent: number | null
    purpose: string
  } | null
  warnings: string[]
}

export interface IndexTrendPoint {
  period: 'baseline' | 'comparison'
  window_midpoint_date: string
  mean_value: number | null
  valid_pixel_count: number
}

export interface EnvironmentalIndexResult {
  name: 'NDVI' | 'NDBI' | 'NDMI'
  formula: string
  units: 'unitless'
  visualization_min: number
  visualization_max: number
  palette: string[]
  configured_threshold: number | null
  baseline: IndexPeriodResult
  comparison: IndexPeriodResult
  trend_points: IndexTrendPoint[]
}

export interface DynamicWorldClass {
  class_id: number
  class_name: string
  mean_probability: number
  probability_weighted_area_hectares: number
  probability_weighted_area_percent: number
}

export interface DynamicWorldPeriod {
  period: 'baseline' | 'comparison'
  start_date: string
  end_date: string
  candidate_observation_count: number
  first_observation_date: string | null
  last_observation_date: string | null
  mean_source_cloud_cover_percent: number | null
  valid_coverage_percent: number
  mean_contributing_observations_per_valid_pixel: number
  mean_top_class_probability: number
  valid_area_hectares: number
  classes: DynamicWorldClass[]
  label_map_layer: MapLayer
  probability_map_layer: MapLayer
  warnings: string[]
}

export interface DynamicWorldDistribution {
  dataset: 'GOOGLE/DYNAMICWORLD/V1'
  output_crs: string
  output_resolution_m: number
  available: boolean
  probability_bands: string[]
  max_scene_cloud_cover_percent: number
  minimum_top1_probability: number
  probability_interpretation_note: string
  transition_interpretation_note: string
  baseline: DynamicWorldPeriod | null
  comparison: DynamicWorldPeriod | null
  warnings: string[]
}

export interface EvidenceFactor {
  criterion: string
  met: boolean
  explanation: string
}

export interface EvidenceAssessment {
  strength: 'insufficient evidence' | 'limited' | 'moderate' | 'strong'
  factors: EvidenceFactor[]
  interpretation: string
}

export interface ChangeDetectionResults {
  status: 'available' | 'insufficient evidence'
  data_sources: string[]
  output_crs: string
  output_resolution_m: number
  seasonal_windows_match: boolean
  baseline_quality: Record<string, unknown>
  comparison_quality: Record<string, unknown>
  vegetation: {
    interpretation: string
    mean_ndvi_change: number | null
    mean_tree_probability_change: number | null
    mean_vegetation_probability_change: number | null
    possible_decline_area: AreaMeasurement | null
    persistent_loss_area: AreaMeasurement | null
    evidence: EvidenceAssessment
    warnings: string[]
  }
  urban: {
    interpretation: string
    mean_ndbi_change: number | null
    mean_built_probability_change: number | null
    potential_expansion_area: AreaMeasurement | null
    persistent_expansion_area: AreaMeasurement | null
    evidence: EvidenceAssessment
    warnings: string[]
  }
  transition_matrix: {
    paired_valid_area: AreaMeasurement
  } | null
  land_cover_conversion_interpretation: string
  land_cover_conversion_area: AreaMeasurement | null
  possible_vegetation_or_bare_to_built_area: AreaMeasurement | null
  important_transitions: Array<{
    source_class_name: string
    target_class_name: string
    area: AreaMeasurement
  }>
  interpretation_note: string
  warnings: string[]
}

export interface AnalysisResponse {
  analysis_id: string
  created_at: string
  selected_region: GeoJSONPolygon
  baseline_period: { start_date: string; end_date: string }
  comparison_period: { start_date: string; end_date: string }
  requested_analysis_modules: AnalysisModule[]
  satellite_sources: string[]
  selected_region_area_square_kilometres: number
  spatial_resolution: {
    output_crs: string
    sentinel2_composite_m: number
    dynamic_world_summary_m: number | null
    change_detection_m: number | null
  }
  data_quality: {
    sentinel2_baseline: ObservationMetadata
    sentinel2_comparison: ObservationMetadata
    dynamic_world_baseline: DynamicWorldObservationQuality | null
    dynamic_world_comparison: DynamicWorldObservationQuality | null
    warnings: string[]
  }
  ndvi_results: EnvironmentalIndexResult | null
  ndbi_results: EnvironmentalIndexResult | null
  ndmi_results: EnvironmentalIndexResult | null
  land_cover_distribution: DynamicWorldDistribution | null
  change_detection_results: ChangeDetectionResults | null
  affected_area: {
    possible_vegetation_decline: AreaMeasurement | null
    persistent_vegetation_loss: AreaMeasurement | null
    potential_built_up_expansion: AreaMeasurement | null
    persistent_built_up_expansion: AreaMeasurement | null
    land_cover_conversion: AreaMeasurement | null
    vegetation_or_bare_to_built: AreaMeasurement | null
  }
  map_layers: MapLayer[]
  evidence_information: {
    vegetation: EvidenceAssessment | null
    urban: EvidenceAssessment | null
    interpretation_note: string | null
  }
  important_limitations: string[]
}

export interface EarthEngineStatus {
  available: boolean
  project_id_configured: boolean
  reason:
    | 'authentication_required'
    | 'project_or_access_error'
    | 'service_unavailable'
    | 'timeout'
    | 'initialization_failed'
    | 'not_configured'
    | null
  message: string
}
