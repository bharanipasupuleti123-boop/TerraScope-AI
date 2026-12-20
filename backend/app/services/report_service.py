import logging
from datetime import datetime, timezone
from io import BytesIO
from math import asinh, pi, radians, tan
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import LayoutError

from app.schemas.analyses import AnalysisMapLayer, AnalysisResponse

logger = logging.getLogger(__name__)

FOREST = colors.HexColor("#174B35")
SECONDARY = colors.HexColor("#52765A")
LIGHT_GREEN = colors.HexColor("#E5EDE5")
TEXT = colors.HexColor("#26352B")
MUTED = colors.HexColor("#758176")
BORDER = colors.HexColor("#DDE4DC")
PALE = colors.HexColor("#F7F8F5")
AMBER = colors.HexColor("#B0804D")
TILE_HOST = "earthengine.googleapis.com"
MAX_TILE_COUNT = 4
MAX_TILE_BYTES = 2_000_000
TILE_TIMEOUT_SECONDS = 2.5
MAX_MERCATOR_LATITUDE = 85.05112878
LEFT_MARGIN = 17 * mm
RIGHT_MARGIN = 17 * mm
TOP_MARGIN = 19 * mm
BOTTOM_MARGIN = 17 * mm


class ReportGenerationError(Exception):
    """Raised when an environmental report cannot be generated."""


class _EarthEngineRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, new_url):
        parsed = urlsplit(new_url)
        if parsed.scheme != "https" or parsed.hostname != TILE_HOST:
            raise URLError("Earth Engine tile redirects must remain on the tile host.")
        return super().redirect_request(
            request,
            file,
            code,
            message,
            headers,
            new_url,
        )


_TILE_OPENER = build_opener(_EarthEngineRedirectHandler())


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(value)), style)


def _format_number(value: float | int | None, digits: int = 2) -> str:
    if value is None:
        return "Not reported"
    return f"{value:,.{digits}f}"


def _format_percent(value: float | None) -> str:
    return "Not reported" if value is None else f"{value:.1f}%"


def _format_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _index_unavailable_text(analysis: AnalysisResponse) -> str:
    if "indices" in analysis.requested_analysis_modules:
        return "Requested; no result returned"
    return "Not requested"


def _period_quality_rows(analysis: AnalysisResponse, styles):
    rows = [[
        _paragraph("Source / period", styles["TableHeader"]),
        _paragraph("Scenes", styles["TableHeader"]),
        _paragraph("Observation dates", styles["TableHeader"]),
        _paragraph("Mean scene cloud", styles["TableHeader"]),
        _paragraph("Valid coverage", styles["TableHeader"]),
    ]]
    for label, metadata in (
        ("Sentinel-2 baseline", analysis.data_quality.sentinel2_baseline),
        ("Sentinel-2 comparison", analysis.data_quality.sentinel2_comparison),
    ):
        dates = (
            f"{metadata.first_observation_date or 'Not reported'} to "
            f"{metadata.last_observation_date or 'Not reported'}"
        )
        rows.append([
            _paragraph(label, styles["TableCell"]),
            _paragraph(str(metadata.available_image_count), styles["TableCell"]),
            _paragraph(dates, styles["SmallCell"]),
            _paragraph(_format_percent(metadata.mean_scene_cloud_cover_percent), styles["TableCell"]),
            _paragraph(_format_percent(metadata.valid_coverage_percent), styles["TableCell"]),
        ])
    for label, metadata in (
        ("Dynamic World baseline", analysis.data_quality.dynamic_world_baseline),
        ("Dynamic World comparison", analysis.data_quality.dynamic_world_comparison),
    ):
        if metadata is None:
            continue
        dates = (
            f"{metadata.first_observation_date or 'Not reported'} to "
            f"{metadata.last_observation_date or 'Not reported'}"
        )
        rows.append([
            _paragraph(label, styles["TableCell"]),
            _paragraph(str(metadata.candidate_observation_count), styles["TableCell"]),
            _paragraph(dates, styles["SmallCell"]),
            _paragraph(_format_percent(metadata.mean_source_cloud_cover_percent), styles["TableCell"]),
            _paragraph(_format_percent(metadata.valid_coverage_percent), styles["TableCell"]),
        ])
    return rows


def _tile_xy(longitude: float, latitude: float, zoom: int) -> tuple[int, int]:
    count = 1 << zoom
    longitude = min(180 - 1e-9, max(-180, longitude))
    latitude = min(MAX_MERCATOR_LATITUDE, max(-MAX_MERCATOR_LATITUDE, latitude))
    x = int((longitude + 180) / 360 * count)
    latitude_radians = radians(latitude)
    y = int(
        (1 - asinh(tan(latitude_radians)) / pi)
        / 2
        * count
    )
    return min(count - 1, max(0, x)), min(count - 1, max(0, y))


def _map_tile_coordinates(analysis: AnalysisResponse, layer: AnalysisMapLayer):
    points = [
        (longitude, latitude)
        for ring in analysis.selected_region.coordinates
        for longitude, latitude, *_ in ring
    ]
    if not points:
        return None

    min_zoom = max(0, layer.min_zoom)
    max_zoom = min(18, layer.max_zoom)
    for zoom in range(max_zoom, min_zoom - 1, -1):
        tile_points = [_tile_xy(longitude, latitude, zoom) for longitude, latitude in points]
        min_x = min(x for x, _ in tile_points)
        max_x = max(x for x, _ in tile_points)
        min_y = min(y for _, y in tile_points)
        max_y = max(y for _, y in tile_points)
        if (max_x - min_x + 1) * (max_y - min_y + 1) <= MAX_TILE_COUNT:
            tiles = [(x, y) for x in range(min_x, max_x + 1) for y in range(min_y, max_y + 1)]
            return zoom, min_x, max_x, min_y, max_y, tiles
    return None


def _download_map_tile(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "TerraScope-AI-report/1.0"})
    with _TILE_OPENER.open(request, timeout=TILE_TIMEOUT_SECONDS) as response:
        final_url = urlsplit(response.geturl())
        if final_url.scheme != "https" or final_url.hostname != TILE_HOST:
            raise URLError("Earth Engine tile response left the approved host.")
        if response.headers.get_content_type() != "image/png":
            raise ValueError("Earth Engine tile response was not a PNG image.")
        payload = response.read(MAX_TILE_BYTES + 1)
    if len(payload) > MAX_TILE_BYTES or not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Earth Engine tile image was invalid or exceeded the size limit.")
    return payload


def _load_map_snapshot(analysis: AnalysisResponse):
    layer = next(
        (
            item
            for item in analysis.map_layers
            if item.name == "Sentinel-2 true color" and item.period == "baseline"
        ),
        None,
    )
    if layer is None:
        return None
    parsed = urlsplit(layer.tile_url_template)
    if (
        parsed.scheme != "https"
        or parsed.hostname != TILE_HOST
        or not all(placeholder in layer.tile_url_template for placeholder in ("{z}", "{x}", "{y}"))
    ):
        logger.info("Skipping PDF imagery preview: the saved map URL is not an approved Earth Engine template.")
        return None

    tile_plan = _map_tile_coordinates(analysis, layer)
    if tile_plan is None:
        return None

    zoom, min_x, max_x, min_y, max_y, coordinates = tile_plan
    images: dict[tuple[int, int], bytes] = {}
    try:
        for x, y in coordinates:
            url = (
                layer.tile_url_template
                .replace("{z}", str(zoom))
                .replace("{x}", str(x))
                .replace("{y}", str(y))
            )
            images[(x, y)] = _download_map_tile(url)
    except (HTTPError, URLError, OSError, ValueError) as error:
        logger.warning(
            "Earth Engine imagery preview unavailable for report (%s).",
            type(error).__name__,
        )
        return None
    return zoom, min_x, max_x, min_y, max_y, images


class _AreaOfInterestMap(Flowable):
    def __init__(self, analysis: AnalysisResponse, snapshot):
        super().__init__()
        self.analysis = analysis
        self.snapshot = snapshot
        self.width = 100
        self.height = 78 * mm

    def wrap(
        self,
        available_width: float,
        available_height: float,
    ) -> tuple[float, float]:
        del available_height
        self.width = available_width
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        canvas.saveState()
        canvas.setFillColor(PALE)
        canvas.setStrokeColor(BORDER)
        canvas.roundRect(0, 0, self.width, self.height, 5, fill=1, stroke=1)
        padding = 12 * mm
        map_left = padding
        map_bottom = 10 * mm
        map_width = self.width - 2 * padding
        map_height = self.height - 2 * map_bottom
        snapshot = self.snapshot
        if snapshot is not None:
            zoom, min_x, max_x, min_y, max_y, images = snapshot
            columns = max_x - min_x + 1
            rows = max_y - min_y + 1
            tile_width = map_width / columns
            tile_height = map_height / rows
            for (tile_x, tile_y), payload in images.items():
                image_x = map_left + (tile_x - min_x) * tile_width
                image_y = map_bottom + (max_y - tile_y) * tile_height
                canvas.drawImage(
                    ImageReader(BytesIO(payload)),
                    image_x,
                    image_y,
                    width=tile_width,
                    height=tile_height,
                    preserveAspectRatio=False,
                    mask="auto",
                )
            world_scale = 256 * (1 << zoom)

            def project(longitude: float, latitude: float) -> tuple[float, float]:
                fractional_x = (longitude + 180) / 360 * world_scale
                clamped_latitude = min(
                    MAX_MERCATOR_LATITUDE,
                    max(-MAX_MERCATOR_LATITUDE, latitude),
                )
                latitude_radians = radians(clamped_latitude)
                fractional_y = (
                    1 - asinh(tan(latitude_radians)) / pi
                ) / 2 * world_scale
                projected_x = map_left + (fractional_x - min_x * 256) / (columns * 256) * map_width
                projected_y = map_bottom + map_height - (
                    fractional_y - min_y * 256
                ) / (rows * 256) * map_height
                return projected_x, projected_y
        else:
            all_points = [
                (longitude, latitude)
                for ring in self.analysis.selected_region.coordinates
                for longitude, latitude, *_ in ring
            ]
            min_longitude = min(point[0] for point in all_points)
            max_longitude = max(point[0] for point in all_points)
            min_latitude = min(point[1] for point in all_points)
            max_latitude = max(point[1] for point in all_points)
            longitude_span = max(max_longitude - min_longitude, 1e-9)
            latitude_span = max(max_latitude - min_latitude, 1e-9)

            def project(longitude: float, latitude: float) -> tuple[float, float]:
                return (
                    map_left + (longitude - min_longitude) / longitude_span * map_width,
                    map_bottom + (latitude - min_latitude) / latitude_span * map_height,
                )

            canvas.setFillColor(colors.HexColor("#EFF3EC"))
            canvas.rect(map_left, map_bottom, map_width, map_height, fill=1, stroke=0)

        canvas.setStrokeColor(colors.white)
        canvas.setLineWidth(4)
        for ring in self.analysis.selected_region.coordinates:
            if len(ring) < 2:
                continue
            path = canvas.beginPath()
            first_x, first_y = project(ring[0][0], ring[0][1])
            path.moveTo(first_x, first_y)
            for longitude, latitude, *_ in ring[1:]:
                path.lineTo(*project(longitude, latitude))
            canvas.drawPath(path, stroke=1, fill=0)
        canvas.setStrokeColor(FOREST)
        canvas.setLineWidth(2)
        for ring in self.analysis.selected_region.coordinates:
            if len(ring) < 2:
                continue
            path = canvas.beginPath()
            path.moveTo(*project(ring[0][0], ring[0][1]))
            for longitude, latitude, *_ in ring[1:]:
                path.lineTo(*project(longitude, latitude))
            canvas.drawPath(path, stroke=1, fill=0)

        canvas.setFillColor(FOREST)
        canvas.setFont("Helvetica-Bold", 8)
        map_label = (
            "Sentinel-2 true-color preview with AOI boundary"
            if snapshot is not None
            else "AOI boundary only; satellite preview unavailable"
        )
        canvas.drawString(padding, self.height - 6 * mm, map_label)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(
            self.width - padding,
            4 * mm,
            "Preview only; reported measurements use the analysis grids.",
        )
        canvas.restoreState()


class _IndexComparisonChart(Flowable):
    def __init__(self, analysis: AnalysisResponse):
        super().__init__()
        self.analysis = analysis
        self.width = 100
        self.height = 52 * mm

    def wrap(
        self,
        available_width: float,
        available_height: float,
    ) -> tuple[float, float]:
        del available_height
        self.width = available_width
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        values = [
            ("NDVI", self.analysis.ndvi_results),
            ("NDBI", self.analysis.ndbi_results),
            ("NDMI", self.analysis.ndmi_results),
        ]
        canvas.saveState()
        canvas.setFillColor(TEXT)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(0, self.height - 9, "Mean index values (-1 to +1)")
        chart_left = 34 * mm
        chart_width = self.width - chart_left - 18 * mm
        axis_top = self.height - 18 * mm
        axis_bottom = 9 * mm
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.7)
        for tick, label in ((0, "-1"), (0.5, "0"), (1, "+1")):
            x = chart_left + tick * chart_width
            canvas.line(x, axis_bottom, x, axis_top)
            canvas.setFillColor(MUTED)
            canvas.setFont("Helvetica", 7)
            canvas.drawCentredString(x, 1, label)
        row_gap = (axis_top - axis_bottom) / 3
        for index, (name, result) in enumerate(values):
            y = axis_top - (index + 0.5) * row_gap
            canvas.setFillColor(TEXT)
            canvas.setFont("Helvetica-Bold", 8)
            canvas.drawRightString(chart_left - 3 * mm, y + 1, name)
            if result is None:
                canvas.setFillColor(MUTED)
                canvas.setFont("Helvetica-Oblique", 7)
                canvas.drawString(chart_left, y + 1, _index_unavailable_text(self.analysis))
                continue
            for offset, period_result, bar_color in (
                (2, result.baseline, SECONDARY),
                (-3, result.comparison, AMBER),
            ):
                value = period_result.statistics.mean
                if value is None:
                    canvas.setFillColor(MUTED)
                    canvas.setFont("Helvetica-Oblique", 6)
                    canvas.drawString(chart_left, y + offset, "No valid pixels")
                    continue
                zero_x = chart_left + chart_width / 2
                end_x = chart_left + max(0, min(1, (value + 1) / 2)) * chart_width
                canvas.setFillColor(bar_color)
                canvas.rect(
                    min(zero_x, end_x),
                    y + offset,
                    max(0.7, abs(end_x - zero_x)),
                    3,
                    fill=1,
                    stroke=0,
                )
        legend_y = self.height - 7 * mm
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(SECONDARY)
        canvas.rect(self.width - 48 * mm, legend_y - 1, 5, 5, fill=1, stroke=0)
        canvas.setFillColor(TEXT)
        canvas.drawString(self.width - 41 * mm, legend_y, "Baseline")
        canvas.setFillColor(AMBER)
        canvas.rect(self.width - 23 * mm, legend_y - 1, 5, 5, fill=1, stroke=0)
        canvas.setFillColor(TEXT)
        canvas.drawString(self.width - 16 * mm, legend_y, "Comparison")
        canvas.restoreState()


class _LandCoverProbabilityChart(Flowable):
    def __init__(self, analysis: AnalysisResponse):
        super().__init__()
        self.analysis = analysis
        self.width = 100
        self.height = 72 * mm

    def wrap(
        self,
        available_width: float,
        available_height: float,
    ) -> tuple[float, float]:
        del available_height
        self.width = available_width
        return self.width, self.height

    def draw(self):
        distribution = self.analysis.land_cover_distribution
        canvas = self.canv
        canvas.saveState()
        canvas.setFillColor(TEXT)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(0, self.height - 9, "Dynamic World mean class probabilities (model predictions)")
        if distribution is None or distribution.baseline is None:
            canvas.setFillColor(MUTED)
            canvas.setFont("Helvetica-Oblique", 8)
            label = (
                "Requested; no distribution returned."
                if "land_cover" in self.analysis.requested_analysis_modules
                else "Land-cover distribution was not requested."
            )
            canvas.drawString(0, self.height - 22, label)
            canvas.restoreState()
            return

        baseline = {item.class_id: item for item in distribution.baseline.classes}
        comparison = (
            {item.class_id: item for item in distribution.comparison.classes}
            if distribution.comparison is not None
            else {}
        )
        class_names = [item.class_name for item in distribution.baseline.classes]
        label_width = 37 * mm
        chart_width = self.width - label_width - 17 * mm
        row_gap = 5.2 * mm
        for index, name in enumerate(class_names):
            y = self.height - 21 * mm - index * row_gap
            class_id = next(
                item.class_id
                for item in distribution.baseline.classes
                if item.class_name == name
            )
            canvas.setFillColor(TEXT)
            canvas.setFont("Helvetica", 6.7)
            canvas.drawRightString(label_width - 2 * mm, y + 1, name)
            for offset, values, bar_color in (
                (1, baseline, SECONDARY),
                (-2, comparison, AMBER),
            ):
                item = values.get(class_id)
                if item is None:
                    continue
                canvas.setFillColor(bar_color)
                canvas.rect(
                    label_width,
                    y + offset,
                    chart_width * item.mean_probability,
                    2.5,
                    fill=1,
                    stroke=0,
                )
        legend_y = 4
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(SECONDARY)
        canvas.rect(label_width, legend_y, 5, 5, fill=1, stroke=0)
        canvas.setFillColor(TEXT)
        canvas.drawString(label_width + 7, legend_y, "Baseline")
        canvas.setFillColor(AMBER)
        canvas.rect(label_width + 30 * mm, legend_y, 5, 5, fill=1, stroke=0)
        canvas.setFillColor(TEXT)
        canvas.drawString(label_width + 30 * mm + 7, legend_y, "Comparison")
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 6)
        canvas.drawRightString(self.width, legend_y, "Scale: 0 to 1")
        canvas.restoreState()


def _section(title: str, styles) -> list:
    return [
        Spacer(1, 4 * mm),
        Paragraph(escape(title), styles["SectionHeading"]),
    ]


def _styled_table(rows, widths, header=True):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands.extend([
            ("BACKGROUND", (0, 0), (-1, 0), FOREST),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ])
    for row_index in range(1 if header else 0, len(rows)):
        if row_index % 2 == 0:
            commands.append(("BACKGROUND", (0, row_index), (-1, row_index), PALE))
    table.setStyle(TableStyle(commands))
    return table


def _quality_warnings(analysis: AnalysisResponse, styles) -> list:
    messages = list(analysis.data_quality.warnings)
    if analysis.land_cover_distribution is not None:
        messages.extend(analysis.land_cover_distribution.warnings)
    if analysis.change_detection_results is not None:
        messages.extend(analysis.change_detection_results.warnings)
    for item in (
        analysis.data_quality.sentinel2_baseline,
        analysis.data_quality.sentinel2_comparison,
        analysis.data_quality.dynamic_world_baseline,
        analysis.data_quality.dynamic_world_comparison,
    ):
        if item is not None:
            messages.extend(item.warnings)
    unique_messages = list(dict.fromkeys(messages))
    if not unique_messages:
        return [_paragraph("No quality warnings were returned by the analysis.", styles["TableCell"])]
    return [
        _paragraph(f"- {message}", styles["TableCell"])
        for message in unique_messages
    ]


def _index_rows(analysis: AnalysisResponse, styles):
    rows = [[
        _paragraph("Index", styles["TableHeader"]),
        _paragraph("Period", styles["TableHeader"]),
        _paragraph("Mean", styles["TableHeader"]),
        _paragraph("Median", styles["TableHeader"]),
        _paragraph("Range (min–max)", styles["TableHeader"]),
        _paragraph("Valid pixels", styles["TableHeader"]),
    ]]
    for name, result in (
        ("NDVI", analysis.ndvi_results),
        ("NDBI", analysis.ndbi_results),
        ("NDMI", analysis.ndmi_results),
    ):
        if result is None:
            rows.append([
                _paragraph(name, styles["TableCell"]),
                _paragraph(_index_unavailable_text(analysis), styles["TableCell"]),
                _paragraph("Not reported", styles["TableCell"]),
                _paragraph("Not reported", styles["TableCell"]),
                _paragraph("Not reported", styles["TableCell"]),
                _paragraph("Not reported", styles["TableCell"]),
            ])
            continue
        for period_name, period in (
            ("Baseline", result.baseline),
            ("Comparison", result.comparison),
        ):
            stats = period.statistics
            rows.append([
                _paragraph(name, styles["TableCell"]),
                _paragraph(period_name, styles["TableCell"]),
                _paragraph(_format_number(stats.mean), styles["TableCell"]),
                _paragraph(_format_number(stats.median), styles["TableCell"]),
                _paragraph(
                    (
                        f"{_format_number(stats.minimum)} to {_format_number(stats.maximum)}"
                        if stats.minimum is not None and stats.maximum is not None
                        else "Not reported"
                    ),
                    styles["SmallCell"],
                ),
                _paragraph(f"{stats.valid_pixel_count:,}", styles["TableCell"]),
            ])
        baseline_mean = result.baseline.statistics.mean
        comparison_mean = result.comparison.statistics.mean
        difference = (
            comparison_mean - baseline_mean
            if baseline_mean is not None and comparison_mean is not None
            else None
        )
        rows.append([
            _paragraph(name, styles["TableCell"]),
            _paragraph("Comparison − baseline mean", styles["SmallCell"]),
            _paragraph(_format_number(difference), styles["TableCell"]),
            _paragraph("—", styles["TableCell"]),
            _paragraph("—", styles["TableCell"]),
            _paragraph("—", styles["TableCell"]),
        ])
    return rows


def _land_cover_rows(analysis: AnalysisResponse, styles):
    rows = [[
        _paragraph("Dynamic World class", styles["TableHeader"]),
        _paragraph("Baseline probability", styles["TableHeader"]),
        _paragraph("Comparison probability", styles["TableHeader"]),
        _paragraph("Baseline expected area (ha)", styles["TableHeader"]),
        _paragraph("Comparison expected area (ha)", styles["TableHeader"]),
        _paragraph("Difference (km²)", styles["TableHeader"]),
        _paragraph("Change vs. baseline (%)", styles["TableHeader"]),
    ]]
    distribution = analysis.land_cover_distribution
    if distribution is None or distribution.baseline is None:
        explanation = (
            "Land-cover analysis was requested, but no distribution was returned."
            if "land_cover" in analysis.requested_analysis_modules
            else "Land-cover analysis was not requested."
        )
        rows.append([
            _paragraph(explanation, styles["TableCell"]),
            "", "", "", "", "", "",
        ])
        return rows

    baseline = {item.class_id: item for item in distribution.baseline.classes}
    comparison = (
        {item.class_id: item for item in distribution.comparison.classes}
        if distribution.comparison is not None
        else {}
    )
    for class_id, baseline_item in baseline.items():
        comparison_item = comparison.get(class_id)
        area_difference_hectares = (
            comparison_item.probability_weighted_area_hectares
            - baseline_item.probability_weighted_area_hectares
            if comparison_item is not None
            else None
        )
        baseline_area = baseline_item.probability_weighted_area_hectares
        relative_change = (
            area_difference_hectares / baseline_area * 100
            if (
                area_difference_hectares is not None
                and baseline_area > 0
                and distribution.baseline.valid_area_hectares > 0
                and distribution.comparison is not None
                and distribution.comparison.valid_area_hectares > 0
            )
            else None
        )
        rows.append([
            _paragraph(baseline_item.class_name, styles["TableCell"]),
            _paragraph(_format_percent(baseline_item.mean_probability * 100), styles["TableCell"]),
            _paragraph(
                _format_percent(
                    comparison_item.mean_probability * 100
                    if comparison_item is not None
                    else None
                ),
                styles["TableCell"],
            ),
            _paragraph(_format_number(baseline_item.probability_weighted_area_hectares, 1), styles["TableCell"]),
            _paragraph(
                _format_number(
                    comparison_item.probability_weighted_area_hectares
                    if comparison_item is not None
                    else None,
                    1,
                ),
                styles["TableCell"],
            ),
            _paragraph(
                _format_number(area_difference_hectares / 100, 3)
                if area_difference_hectares is not None
                else "Not reported",
                styles["TableCell"],
            ),
            _paragraph(
                _format_percent(relative_change)
                if relative_change is not None
                else "Not reported",
                styles["TableCell"],
            ),
        ])
    return rows


def _availability_summary(analysis: AnalysisResponse) -> str:
    sentinel2_available = (
        analysis.data_quality.sentinel2_baseline.available_image_count > 0
        and analysis.data_quality.sentinel2_comparison.available_image_count > 0
    )
    land_cover = analysis.land_cover_distribution
    if "land_cover" not in analysis.requested_analysis_modules:
        land_cover_status = "not requested"
    elif (
        land_cover is not None
        and land_cover.available
        and land_cover.baseline is not None
        and land_cover.comparison is not None
    ):
        land_cover_status = "available for both periods"
    else:
        land_cover_status = "requested; complete period summaries unavailable"

    change = analysis.change_detection_results
    if "change_detection" not in analysis.requested_analysis_modules:
        change_status = "not requested"
    elif change is None:
        change_status = "requested; no result returned"
    else:
        change_status = change.status

    return (
        f"Sentinel-2: {'available for both periods' if sentinel2_available else 'incomplete'}; "
        f"Dynamic World: {land_cover_status}; change detection: {change_status}."
    )


def _ndvi_summary_text(analysis: AnalysisResponse) -> str:
    index = analysis.ndvi_results
    if index is None:
        return f"NDVI: {_index_unavailable_text(analysis)}."
    baseline = index.baseline.statistics.mean
    comparison = index.comparison.statistics.mean
    if baseline is None or comparison is None:
        return "NDVI was returned, but a mean comparison was unavailable for one or both periods."
    difference = comparison - baseline
    if difference > 0:
        direction = "higher"
    elif difference < 0:
        direction = "lower"
    else:
        direction = "unchanged at the reported precision"
    return (
        f"Mean NDVI was {direction} by {_format_number(abs(difference), 3)} "
        "between the comparison and baseline periods."
    )


def _transition_rows(analysis: AnalysisResponse, styles):
    headers = [
        _paragraph("Baseline class", styles["TableHeader"]),
        _paragraph("Comparison class", styles["TableHeader"]),
        _paragraph("Area (ha)", styles["TableHeader"]),
        _paragraph("Area (km²)", styles["TableHeader"]),
    ]
    change = analysis.change_detection_results
    if change is None or change.transition_matrix is None:
        return [headers], None

    matrix = change.transition_matrix
    transitions = sorted(
        (
            (
                row.source_class_name,
                transition.target_class_name,
                transition.area,
            )
            for row in matrix.rows
            for transition in row.transitions
            if transition.area.hectares > 0
        ),
        key=lambda item: item[2].hectares,
        reverse=True,
    )[:10]
    rows = [headers]
    for source, target, area in transitions:
        rows.append([
            _paragraph(source, styles["TableCell"]),
            _paragraph(target, styles["TableCell"]),
            _paragraph(_format_number(area.hectares, 1), styles["TableCell"]),
            _paragraph(_format_number(area.square_kilometres, 3), styles["TableCell"]),
        ])
    return rows, matrix.area_basis


def _evidence_rows(analysis: AnalysisResponse, styles):
    rows = [[
        _paragraph("Assessment", styles["TableHeader"]),
        _paragraph("Ordinal strength", styles["TableHeader"]),
        _paragraph("Interpretation", styles["TableHeader"]),
    ]]
    assessments = (
        ("Vegetation", analysis.evidence_information.vegetation),
        ("Urban", analysis.evidence_information.urban),
    )
    found = False
    for label, assessment in assessments:
        if assessment is None:
            continue
        found = True
        rows.append([
            _paragraph(label, styles["TableCell"]),
            _paragraph(assessment.strength.title(), styles["TableCell"]),
            _paragraph(assessment.interpretation, styles["TableCell"]),
        ])
        for factor in assessment.factors:
            rows.append([
                _paragraph(f"  - {factor.criterion}: {'met' if factor.met else 'not met'}", styles["SmallCell"]),
                "",
                _paragraph(factor.explanation, styles["SmallCell"]),
            ])
    if not found:
        rows.append([
            _paragraph("No evidence assessment was returned.", styles["TableCell"]),
            "",
            "",
        ])
    return rows


def _build_story(analysis: AnalysisResponse, generated_at: datetime, styles) -> list:
    story = [
        Paragraph("TerraScope AI", styles["ReportTitle"]),
        Paragraph("Satellite-powered Environmental Intelligence", styles["Subtitle"]),
        Spacer(1, 2 * mm),
    ]
    metadata_rows = [
        [_paragraph("Analysis ID", styles["TableLabel"]), _paragraph(str(analysis.analysis_id), styles["TableCell"])],
        [_paragraph("Analysis completed (UTC)", styles["TableLabel"]), _paragraph(_format_datetime(analysis.created_at), styles["TableCell"])],
        [_paragraph("Report generated (UTC)", styles["TableLabel"]), _paragraph(_format_datetime(generated_at), styles["TableCell"])],
        [_paragraph("Study area estimate", styles["TableLabel"]), _paragraph(f"{analysis.selected_region_area_square_kilometres:,.2f} km² (spherical screening estimate)", styles["TableCell"])],
        [_paragraph("Baseline period", styles["TableLabel"]), _paragraph(f"{analysis.baseline_period.start_date} to {analysis.baseline_period.end_date}", styles["TableCell"])],
        [_paragraph("Comparison period", styles["TableLabel"]), _paragraph(f"{analysis.comparison_period.start_date} to {analysis.comparison_period.end_date}", styles["TableCell"])],
        [_paragraph("Satellite data sources", styles["TableLabel"]), _paragraph(", ".join(analysis.satellite_sources), styles["TableCell"])],
        [_paragraph("Data availability", styles["TableLabel"]), _paragraph(_availability_summary(analysis), styles["TableCell"])],
        [_paragraph("Requested analyses", styles["TableLabel"]), _paragraph(", ".join(analysis.requested_analysis_modules), styles["TableCell"])],
        [_paragraph("Analysis grid", styles["TableLabel"]), _paragraph(f"{analysis.spatial_resolution.output_crs}; Sentinel-2 {analysis.spatial_resolution.sentinel2_composite_m} m; Dynamic World {analysis.spatial_resolution.dynamic_world_summary_m or 'not requested'} m", styles["TableCell"])],
    ]
    coordinates = [
        (longitude, latitude)
        for ring in analysis.selected_region.coordinates
        for longitude, latitude, *_ in ring
    ]
    min_longitude = min(point[0] for point in coordinates)
    max_longitude = max(point[0] for point in coordinates)
    min_latitude = min(point[1] for point in coordinates)
    max_latitude = max(point[1] for point in coordinates)
    metadata_rows.insert(3, [
        _paragraph("Geographical extent (lon, lat)", styles["TableLabel"]),
        _paragraph(
            f"{min_longitude:.4f} to {max_longitude:.4f}, "
            f"{min_latitude:.4f} to {max_latitude:.4f}",
            styles["TableCell"],
        ),
    ])
    story.append(_styled_table(metadata_rows, [42 * mm, 130 * mm], header=False))
    story.extend(_section("Analysis summary", styles))
    story.append(_paragraph(_ndvi_summary_text(analysis), styles["Body"]))
    story.append(_paragraph(
        "NDVI is a spectral vegetation signal derived from red and near-infrared reflectance. A change in NDVI alone cannot establish ecological recovery, deforestation, or the cause of a surface change.",
        styles["Caution"],
    ))
    story.extend(_section("1. Area of interest and map evidence", styles))
    story.append(Paragraph(
        "The map shows the selected polygon over a true-color Sentinel-2 tile preview when the saved Earth Engine tile is still available. If that temporary URL has expired, the report shows the polygon outline without a satellite basemap.",
        styles["Body"],
    ))
    snapshot = _load_map_snapshot(analysis)
    story.append(_AreaOfInterestMap(analysis, snapshot))
    layer_names = list(dict.fromkeys(
        f"{layer.name} ({layer.period})" if layer.period else layer.name
        for layer in analysis.map_layers
    ))
    satellite_layer = next(
        (
            layer
            for layer in analysis.map_layers
            if layer.name == "Sentinel-2 true color" and layer.period == "baseline"
        ),
        None,
    )
    story.append(Spacer(1, 2 * mm))
    attributions = list(dict.fromkeys(layer.attribution for layer in analysis.map_layers))
    story.append(_paragraph(
        f"Available interactive map layers: {', '.join(layer_names) if layer_names else 'None returned'}. "
        "Tile URLs are temporary and are not printed in this report."
        + (
            f" Data attribution: {'; '.join(attributions)}."
            if attributions
            else ""
        ),
        styles["SmallCell"],
    ))

    story.extend(_section("2. Observation sources and quality", styles))
    story.append(_styled_table(
        _period_quality_rows(analysis, styles),
        [39 * mm, 17 * mm, 48 * mm, 31 * mm, 34 * mm],
    ))
    story.append(Spacer(1, 2 * mm))
    for warning in _quality_warnings(analysis, styles):
        story.append(warning)
    story.append(_paragraph(
        "Cloud handling details: the saved analysis response reports mean scene cloud cover and valid coverage, but does not include the Sentinel-2 cloud/shadow masking method or excluded SCL class list. Those processing details are not inferred here.",
        styles["SmallCell"],
    ))

    story.extend(_section("3. Environmental indices", styles))
    story.append(Paragraph(
        "The following summaries are measured from the selected satellite composites. A missing or unrequested value is not a zero measurement.",
        styles["Body"],
    ))
    story.append(_styled_table(
        _index_rows(analysis, styles),
        [19 * mm, 35 * mm, 22 * mm, 22 * mm, 45 * mm, 22 * mm],
    ))
    story.append(Spacer(1, 3 * mm))
    story.append(_IndexComparisonChart(analysis))
    story.append(Paragraph(
        "Index values are unitless and summarize the selected composites. Period differences may reflect season, surface moisture, soil background, or other observation conditions; they do not prove ecological recovery or a specific cause.",
        styles["SmallCell"],
    ))

    story.extend(_section("4. Land-cover model outputs", styles))
    story.append(Paragraph(
        "Dynamic World values are model-predicted class probabilities. Probability-weighted area is an expected area from those probabilities, not a hard classified measurement.",
        styles["Body"],
    ))
    story.append(_styled_table(
        _land_cover_rows(analysis, styles),
        [31 * mm, 21 * mm, 21 * mm, 27 * mm, 27 * mm, 22 * mm, 25 * mm],
    ))
    story.append(Spacer(1, 3 * mm))
    story.append(_LandCoverProbabilityChart(analysis))
    distribution = analysis.land_cover_distribution
    if distribution is not None:
        story.append(_paragraph(
            f"{distribution.dataset}: {distribution.probability_interpretation_note} "
            f"Configured scene-cloud limit: {distribution.max_scene_cloud_cover_percent:.1f}%; "
            f"minimum top-class probability: {distribution.minimum_top1_probability:.2f}.",
            styles["SmallCell"],
        ))
    transition_rows, transition_area_basis = _transition_rows(analysis, styles)
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("Pixel-to-pixel modal transitions", styles["Heading3"]))
    if transition_area_basis is None:
        story.append(_paragraph(
            "No transition matrix was returned. Probability-weighted class-area differences above are not pixel-to-pixel transitions.",
            styles["SmallCell"],
        ))
    else:
        story.append(_paragraph(
            f"{transition_area_basis} Transition areas use paired valid pixels and are distinct from probability-weighted area differences.",
            styles["SmallCell"],
        ))
        story.append(_styled_table(transition_rows, [48 * mm, 48 * mm, 35 * mm, 35 * mm]))

    story.extend(_section("5. Detected changes and affected area", styles))
    change = analysis.change_detection_results
    if change is None:
        story.append(Paragraph(
            (
                "Change detection was requested, but no result was returned."
                if "change_detection" in analysis.requested_analysis_modules
                else "Change detection was not requested. No change interpretation or affected-area measurement is inferred."
            ),
            styles["Body"],
        ))
    else:
        story.append(Paragraph(
            f"Status: {escape(change.status.title())}. {escape(change.interpretation_note)}",
            styles["Body"],
        ))
        story.append(_styled_table([
            [_paragraph("Indicator", styles["TableHeader"]), _paragraph("Comparison minus baseline", styles["TableHeader"]), _paragraph("Interpretation", styles["TableHeader"])],
            [_paragraph("Mean NDVI change", styles["TableCell"]), _paragraph(_format_number(change.vegetation.mean_ndvi_change), styles["TableCell"]), _paragraph(change.vegetation.interpretation, styles["SmallCell"])],
            [_paragraph("Mean tree probability change", styles["TableCell"]), _paragraph(_format_number(change.vegetation.mean_tree_probability_change), styles["TableCell"]), _paragraph("Dynamic World model output", styles["SmallCell"])],
            [_paragraph("Mean vegetation probability change", styles["TableCell"]), _paragraph(_format_number(change.vegetation.mean_vegetation_probability_change), styles["TableCell"]), _paragraph("Dynamic World model output", styles["SmallCell"])],
            [_paragraph("Mean NDBI change", styles["TableCell"]), _paragraph(_format_number(change.urban.mean_ndbi_change), styles["TableCell"]), _paragraph(change.urban.interpretation, styles["SmallCell"])],
            [_paragraph("Mean built probability change", styles["TableCell"]), _paragraph(_format_number(change.urban.mean_built_probability_change), styles["TableCell"]), _paragraph("Dynamic World model output", styles["SmallCell"])],
        ], [42 * mm, 40 * mm, 93 * mm]))

    affected_rows = [[
        _paragraph("Affected-area category", styles["TableHeader"]),
        _paragraph("Hectares", styles["TableHeader"]),
        _paragraph("Square kilometres", styles["TableHeader"]),
    ]]
    for label, area in (
        ("Possible vegetation decline", analysis.affected_area.possible_vegetation_decline),
        ("Possible persistent vegetation loss", analysis.affected_area.persistent_vegetation_loss),
        ("Potential built-up expansion", analysis.affected_area.potential_built_up_expansion),
        ("Persistent built-up expansion", analysis.affected_area.persistent_built_up_expansion),
        ("Land-cover conversion", analysis.affected_area.land_cover_conversion),
        ("Vegetation or bare ground to built area", analysis.affected_area.vegetation_or_bare_to_built),
    ):
        affected_rows.append([
            _paragraph(label, styles["TableCell"]),
            _paragraph(_format_number(area.hectares, 1) if area is not None else "Not reported", styles["TableCell"]),
            _paragraph(_format_number(area.square_kilometres, 3) if area is not None else "Not reported", styles["TableCell"]),
        ])
    story.append(Spacer(1, 3 * mm))
    story.append(_styled_table(affected_rows, [85 * mm, 43 * mm, 47 * mm]))
    story.append(Paragraph(
        "Affected areas are Earth Engine pixel-area measurements on the analysis grid. Screening labels describe possible change; they do not prove deforestation, illegal construction, intent, or cause.",
        styles["SmallCell"],
    ))

    story.extend(_section("6. Evidence strength and interpretation", styles))
    story.append(Paragraph(
        "Evidence strength is an ordinal assessment, not a calibrated probability. Observations, model predictions, and interpretations are separated above.",
        styles["Body"],
    ))
    story.append(_styled_table(
        _evidence_rows(analysis, styles),
        [35 * mm, 34 * mm, 103 * mm],
    ))
    if analysis.evidence_information.interpretation_note:
        story.append(Spacer(1, 2 * mm))
        story.append(_paragraph(analysis.evidence_information.interpretation_note, styles["SmallCell"]))

    story.extend(_section("7. Uncertainties and limitations", styles))
    limitations = list(dict.fromkeys(analysis.important_limitations))
    if analysis.change_detection_results is not None:
        limitations.extend(analysis.change_detection_results.warnings)
    if not limitations:
        limitations = ["No additional limitations were returned by the analysis."]
    for limitation in dict.fromkeys(limitations):
        story.append(_paragraph(f"- {limitation}", styles["Body"]))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(
        "TerraScope AI reports satellite-derived observations and model outputs. Satellite evidence alone does not establish why a change occurred or attribute it to climate change.",
        styles["Caution"],
    ))
    return story


def generate_environmental_report(analysis: AnalysisResponse) -> bytes:
    buffer = BytesIO()
    generated_at = datetime.now(timezone.utc)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=26,
        textColor=FOREST,
        alignment=TA_LEFT,
        spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="Subtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=12,
        leading=16,
        textColor=SECONDARY,
        spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="SectionHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=FOREST,
        spaceBefore=4,
        spaceAfter=7,
        keepWithNext=True,
    ))
    styles.add(ParagraphStyle(
        name="Body",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=TEXT,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="TableHeader",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=9,
        textColor=colors.white,
    ))
    styles.add(ParagraphStyle(
        name="TableCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=7.2,
        leading=9,
        textColor=TEXT,
    ))
    styles.add(ParagraphStyle(
        name="TableLabel",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=FOREST,
    ))
    styles.add(ParagraphStyle(
        name="SmallCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=6.5,
        leading=8.5,
        textColor=MUTED,
    ))
    styles.add(ParagraphStyle(
        name="Caution",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=FOREST,
        backColor=LIGHT_GREEN,
        borderColor=BORDER,
        borderWidth=0.5,
        borderPadding=7,
    ))

    def draw_page(canvas, document):
        canvas.saveState()
        canvas.setTitle(f"TerraScope AI environmental report - {analysis.analysis_id}")
        canvas.setAuthor("TerraScope AI")
        canvas.setSubject("Evidence-backed satellite environmental monitoring report")
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.6)
        canvas.line(
            LEFT_MARGIN,
            A4[1] - 13 * mm,
            A4[0] - RIGHT_MARGIN,
            A4[1] - 13 * mm,
        )
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(LEFT_MARGIN, 8 * mm, "Observed change is not proof of cause")
        canvas.drawRightString(
            A4[0] - RIGHT_MARGIN,
            8 * mm,
            f"TerraScope AI | Page {document.page}",
        )
        canvas.restoreState()

    def create_canvas(*args, **kwargs):
        kwargs["pageCompression"] = 0
        return Canvas(*args, **kwargs)

    try:
        document = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=RIGHT_MARGIN,
            leftMargin=LEFT_MARGIN,
            topMargin=TOP_MARGIN,
            bottomMargin=BOTTOM_MARGIN,
            title=f"TerraScope AI environmental report - {analysis.analysis_id}",
            author="TerraScope AI",
            subject="Evidence-backed satellite environmental monitoring report",
        )
        document.build(
            _build_story(analysis, generated_at, styles),
            onFirstPage=draw_page,
            onLaterPages=draw_page,
            canvasmaker=create_canvas,
        )
    except (LayoutError, OSError, TypeError, ValueError) as error:
        logger.exception("Environmental report generation failed.")
        raise ReportGenerationError(
            "The environmental report could not be generated."
        ) from error
    return buffer.getvalue()
