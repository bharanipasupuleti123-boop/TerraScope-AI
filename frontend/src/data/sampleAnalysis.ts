import type {
  AnalysisResponse,
  DynamicWorldClass,
  DynamicWorldPeriod,
  EnvironmentalIndexResult,
  GeoJSONPolygon,
  VisualizationMapLayer,
} from '../types/analysis'

export const SAMPLE_DATA_NOTICE =
  'SYNTHETIC SAMPLE DATA — for interface testing only; these values are not satellite observations or environmental evidence.'

const samplePolygon: GeoJSONPolygon = {
  type: 'Polygon',
  coordinates: [[
    [-122.5, 37.7],
    [-122.4, 37.7],
    [-122.4, 37.8],
    [-122.5, 37.8],
    [-122.5, 37.7],
  ]],
}

function sampleLayer(): VisualizationMapLayer {
  return {
    tile_url_template: '',
    attribution: 'Synthetic fixture; no satellite raster is available.',
    min_zoom: 1,
    max_zoom: 16,
    visualization_min: -1,
    visualization_max: 1,
    palette: ['#8c510a', '#f6e8c3', '#01665e'],
  }
}

function sampleIndex(
  name: EnvironmentalIndexResult['name'],
  formula: string,
  baselineMean: number,
  comparisonMean: number,
  palette: string[],
): EnvironmentalIndexResult {
  const statistics = (mean: number) => ({
    mean,
    median: mean,
    minimum: mean - 0.2,
    maximum: Math.min(1, mean + 0.2),
    valid_pixel_count: 850,
  })

  return {
    name,
    formula,
    units: 'unitless',
    visualization_min: -1,
    visualization_max: 1,
    palette,
    configured_threshold: null,
    baseline: {
      period: 'baseline',
      start_date: '2022-01-01',
      end_date: '2022-03-31',
      window_midpoint_date: '2022-02-15',
      statistics: statistics(baselineMean),
      map_layer: sampleLayer(),
      threshold_measurement: null,
      warnings: [SAMPLE_DATA_NOTICE],
    },
    comparison: {
      period: 'comparison',
      start_date: '2023-01-01',
      end_date: '2023-03-31',
      window_midpoint_date: '2023-02-15',
      statistics: statistics(comparisonMean),
      map_layer: sampleLayer(),
      threshold_measurement: null,
      warnings: [SAMPLE_DATA_NOTICE],
    },
    trend_points: [
      {
        period: 'baseline',
        window_midpoint_date: '2022-02-15',
        mean_value: baselineMean,
        valid_pixel_count: 850,
      },
      {
        period: 'comparison',
        window_midpoint_date: '2023-02-15',
        mean_value: comparisonMean,
        valid_pixel_count: 850,
      },
    ],
  }
}

const classNames = [
  'Water',
  'Trees',
  'Grass',
  'Flooded vegetation',
  'Crops',
  'Shrub and scrub',
  'Built area',
  'Bare ground',
  'Snow and ice',
]

function sampleClasses(probabilities: number[]): DynamicWorldClass[] {
  return classNames.map((className, classId) => ({
    class_id: classId,
    class_name: className,
    mean_probability: probabilities[classId],
    probability_weighted_area_hectares: probabilities[classId] * 8_500,
    probability_weighted_area_percent: probabilities[classId] * 100,
  }))
}

function sampleLandCoverPeriod(
  period: 'baseline' | 'comparison',
  probabilities: number[],
): DynamicWorldPeriod {
  const isBaseline = period === 'baseline'
  return {
    period,
    start_date: isBaseline ? '2022-01-01' : '2023-01-01',
    end_date: isBaseline ? '2022-03-31' : '2023-03-31',
    candidate_observation_count: isBaseline ? 5 : 6,
    first_observation_date: isBaseline ? '2022-01-09' : '2023-01-08',
    last_observation_date: isBaseline ? '2022-03-24' : '2023-03-26',
    mean_source_cloud_cover_percent: 18,
    valid_coverage_percent: 92,
    mean_contributing_observations_per_valid_pixel: 3.5,
    mean_top_class_probability: 0.68,
    valid_area_hectares: 8_500,
    classes: sampleClasses(probabilities),
    label_map_layer: sampleLayer(),
    probability_map_layer: sampleLayer(),
    warnings: [SAMPLE_DATA_NOTICE],
  }
}

function sampleEvidence(topic: string) {
  return {
    strength: 'limited' as const,
    factors: [
      {
        criterion: 'data_availability' as const,
        met: false,
        explanation: 'This synthetic assessment is not derived from observations.',
      },
    ],
    interpretation: `Synthetic ${topic} example; not an evidence assessment.`,
  }
}

function area(hectares: number) {
  return {
    hectares,
    square_kilometres: hectares / 100,
  }
}

const treeBaseline = 0.32
const treeComparison = 0.29

export const SAMPLE_ANALYSIS: AnalysisResponse = {
  analysis_id: 'SAMPLE-ONLY-0001',
  created_at: '2026-12-14T00:00:00Z',
  selected_region: samplePolygon,
  baseline_period: { start_date: '2022-01-01', end_date: '2022-03-31' },
  comparison_period: { start_date: '2023-01-01', end_date: '2023-03-31' },
  requested_analysis_modules: ['indices', 'land_cover', 'change_detection'],
  satellite_sources: ['Synthetic sample fixture — no satellite source'],
  selected_region_area_square_kilometres: 90,
  spatial_resolution: {
    output_crs: 'Sample fixture only',
    sentinel2_composite_m: 20,
    dynamic_world_summary_m: 10,
    change_detection_m: 20,
  },
  data_quality: {
    sentinel2_baseline: {
      start_date: '2022-01-01',
      end_date: '2022-03-31',
      available_image_count: 5,
      first_observation_date: '2022-01-09',
      last_observation_date: '2022-03-24',
      mean_scene_cloud_cover_percent: 18,
      valid_coverage_percent: 92,
      mean_valid_observations_per_pixel: 3.5,
      map_layer: {
        tile_url_template: '',
        min_zoom: 1,
        max_zoom: 16,
        attribution: 'Synthetic fixture; no satellite raster is available.',
      },
      warnings: [SAMPLE_DATA_NOTICE],
    },
    sentinel2_comparison: {
      start_date: '2023-01-01',
      end_date: '2023-03-31',
      available_image_count: 6,
      first_observation_date: '2023-01-08',
      last_observation_date: '2023-03-26',
      mean_scene_cloud_cover_percent: 16,
      valid_coverage_percent: 90,
      mean_valid_observations_per_pixel: 4,
      map_layer: {
        tile_url_template: '',
        min_zoom: 1,
        max_zoom: 16,
        attribution: 'Synthetic fixture; no satellite raster is available.',
      },
      warnings: [SAMPLE_DATA_NOTICE],
    },
    dynamic_world_baseline: {
      candidate_observation_count: 5,
      first_observation_date: '2022-01-09',
      last_observation_date: '2022-03-24',
      mean_source_cloud_cover_percent: 18,
      valid_coverage_percent: 92,
      mean_contributing_observations_per_valid_pixel: 3.5,
      warnings: [SAMPLE_DATA_NOTICE],
    },
    dynamic_world_comparison: {
      candidate_observation_count: 6,
      first_observation_date: '2023-01-08',
      last_observation_date: '2023-03-26',
      mean_source_cloud_cover_percent: 16,
      valid_coverage_percent: 90,
      mean_contributing_observations_per_valid_pixel: 4,
      warnings: [SAMPLE_DATA_NOTICE],
    },
    warnings: [SAMPLE_DATA_NOTICE],
  },
  ndvi_results: sampleIndex(
    'NDVI',
    '(B8 - B4) / (B8 + B4)',
    0.62,
    0.55,
    ['#8c510a', '#f6e8c3', '#01665e'],
  ),
  ndbi_results: sampleIndex(
    'NDBI',
    '(B11 - B8) / (B11 + B8)',
    0.04,
    0.09,
    ['#f7f7f7', '#7bccc4', '#084081'],
  ),
  ndmi_results: sampleIndex(
    'NDMI',
    '(B8 - B11) / (B8 + B11)',
    0.21,
    0.16,
    ['#8c510a', '#f6e8c3', '#01665e'],
  ),
  land_cover_distribution: {
    dataset: 'GOOGLE/DYNAMICWORLD/V1',
    output_crs: 'Sample fixture only',
    output_resolution_m: 10,
    available: true,
    probability_bands: [
      'water',
      'trees',
      'grass',
      'flooded_vegetation',
      'crops',
      'shrub_and_scrub',
      'built',
      'bare',
      'snow_and_ice',
    ],
    max_scene_cloud_cover_percent: 35,
    minimum_top1_probability: 0.5,
    minimum_image_count_warning_threshold: 3,
    low_coverage_warning_threshold_percent: 80,
    probability_interpretation_note: SAMPLE_DATA_NOTICE,
    transition_interpretation_note: SAMPLE_DATA_NOTICE,
    baseline: sampleLandCoverPeriod(
      'baseline',
      [0.08, 0.32, 0.18, 0.04, 0.18, 0.08, 0.08, 0.03, 0.01],
    ),
    comparison: sampleLandCoverPeriod(
      'comparison',
      [0.08, 0.29, 0.17, 0.04, 0.18, 0.07, 0.11, 0.05, 0.01],
    ),
    warnings: [SAMPLE_DATA_NOTICE],
  },
  change_detection_results: {
    status: 'available',
    data_sources: ['Synthetic sample fixture — no satellite source'],
    output_crs: 'Sample fixture only',
    output_resolution_m: 20,
    seasonal_windows_match: true,
    parameters: {
      ndvi_decline_threshold: 0.15,
      vegetation_probability_decline_threshold: 0.15,
      ndbi_increase_threshold: 0.15,
      built_probability_increase_threshold: 0.15,
      minimum_persistent_observations: 3,
      minimum_persistence_fraction: 0.6,
      minimum_valid_coverage_percent: 80,
    },
    baseline_quality: {
      period: 'baseline',
      start_date: '2022-01-01',
      end_date: '2022-03-31',
      sentinel2_observation_count: 5,
      sentinel2_first_observation_date: '2022-01-09',
      sentinel2_last_observation_date: '2022-03-24',
      sentinel2_mean_scene_cloud_cover_percent: 18,
      sentinel2_valid_coverage_percent: 92,
      sentinel2_mean_valid_observations_per_pixel: 3.5,
      dynamic_world_observation_count: 5,
      dynamic_world_first_observation_date: '2022-01-09',
      dynamic_world_last_observation_date: '2022-03-24',
      dynamic_world_mean_scene_cloud_cover_percent: 18,
      dynamic_world_valid_coverage_percent: 92,
      dynamic_world_mean_contributing_observations_per_valid_pixel: 3.5,
    },
    comparison_quality: {
      period: 'comparison',
      start_date: '2023-01-01',
      end_date: '2023-03-31',
      sentinel2_observation_count: 6,
      sentinel2_first_observation_date: '2023-01-08',
      sentinel2_last_observation_date: '2023-03-26',
      sentinel2_mean_scene_cloud_cover_percent: 16,
      sentinel2_valid_coverage_percent: 90,
      sentinel2_mean_valid_observations_per_pixel: 4,
      dynamic_world_observation_count: 6,
      dynamic_world_first_observation_date: '2023-01-08',
      dynamic_world_last_observation_date: '2023-03-26',
      dynamic_world_mean_scene_cloud_cover_percent: 16,
      dynamic_world_valid_coverage_percent: 90,
      dynamic_world_mean_contributing_observations_per_valid_pixel: 4,
    },
    vegetation: {
      interpretation: 'Sample-only vegetation decrease pattern',
      mean_ndvi_change: -0.07,
      mean_tree_probability_change: treeComparison - treeBaseline,
      mean_vegetation_probability_change: -0.04,
      possible_decline_area: area(12.4),
      persistent_loss_area: area(4.8),
      persistent_share_of_decline_area_percent: 38.7,
      ndvi_change_map: null,
      possible_decline_map: null,
      persistent_loss_map: null,
      evidence: sampleEvidence('vegetation'),
      warnings: [SAMPLE_DATA_NOTICE],
    },
    urban: {
      interpretation: 'Sample-only built-up increase pattern',
      mean_ndbi_change: 0.05,
      mean_built_probability_change: 0.03,
      potential_expansion_area: area(8.2),
      persistent_expansion_area: area(3.1),
      persistent_share_of_expansion_area_percent: 37.8,
      ndbi_change_map: null,
      built_probability_change_map: null,
      expansion_map: null,
      evidence: sampleEvidence('built-up'),
      warnings: [SAMPLE_DATA_NOTICE],
    },
    transition_matrix: null,
    land_cover_conversion_interpretation:
      'Synthetic sample transition only; not a real observation.',
    land_cover_conversion_area: area(8.2),
    possible_vegetation_or_bare_to_built_area: area(5.4),
    important_transitions: [
      {
        source_class_id: 2,
        source_class_name: 'Grass',
        target_class_id: 6,
        target_class_name: 'Built area',
        area: area(5.4),
      },
    ],
    interpretation_note: SAMPLE_DATA_NOTICE,
    warnings: [SAMPLE_DATA_NOTICE],
  },
  affected_area: {
    possible_vegetation_decline: area(12.4),
    persistent_vegetation_loss: area(4.8),
    potential_built_up_expansion: area(8.2),
    persistent_built_up_expansion: area(3.1),
    land_cover_conversion: area(8.2),
    vegetation_or_bare_to_built: area(5.4),
  },
  map_layers: [],
  evidence_information: {
    vegetation: sampleEvidence('vegetation'),
    urban: sampleEvidence('built-up'),
    interpretation_note: SAMPLE_DATA_NOTICE,
  },
  important_limitations: [
    SAMPLE_DATA_NOTICE,
    'No real satellite observations, model predictions, or measured areas are included in this sample.',
  ],
}
