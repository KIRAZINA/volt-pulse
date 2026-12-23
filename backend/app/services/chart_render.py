"""Server-side dark-theme PNG rendering for the daily chart.

Uses Pillow only (no browser, no matplotlib) so the backend stays light. The
renderer draws two stacked panels: consumption on top and grid voltage with
shaded grid-on / outage bands below. All text is localized in ``en`` or ``uk``.
"""

from __future__ import annotations

import io
from collections import OrderedDict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from app.core.locale import normalize_locale
from app.domain.daily import MAX_SEGMENT_GAP_SECONDS, DailyPoint, DailyReport

WIDTH = 1200
HEIGHT = 720
MARGIN_LEFT = 96
MARGIN_RIGHT = 48
MARGIN_TOP = 64
MARGIN_BOTTOM = 56
PANEL_GAP = 64

# Grid-voltage axis fallback: a nominal 230 V grid reads cleanly on a 0-260 V
# scale, and a full-outage day (all zeros) still gets distinct tick labels.
VOLTAGE_AXIS_DEFAULT_MAX = 260.0
# Below this peak-to-peak span the axis is treated as collapsed. A real grid
# day fluctuates by tens of volts; only a flat/zero reading falls under this.
VOLTAGE_AXIS_MIN_SPAN = 5.0

# Dark engineering palette, matching the dashboard.
BACKGROUND = (6, 11, 20)
PANEL_BG = (13, 24, 41)
GRID_LINE = (29, 47, 73)
AXIS_TEXT = (143, 163, 191)
TITLE_TEXT = (232, 238, 248)
CONSUMPTION_LINE = (56, 189, 248)
ESTIMATED_LINE = (251, 191, 36)
PERCENT_LINE = (251, 191, 36)
VOLTAGE_LINE = (45, 212, 191)
GRID_ON_FILL = (52, 211, 153, 38)
GRID_OFF_FILL = (248, 113, 113, 46)
GRID_ON_EDGE = (52, 211, 153)
GRID_OFF_EDGE = (248, 113, 113)
SUBTLE_TEXT = (129, 149, 176)
NO_DATA_TEXT = (143, 163, 191)

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Daily energy & grid report",
        "consumption": "Apartment consumption",
        "consumption_estimated": "Apartment consumption (~W estimated)",
        "consumption_mixed": "Apartment consumption (W, measured + estimated)",
        "consumption_mixed_units": "Apartment consumption (W) + load % fallback",
        "consumption_percent": "Load (% of inverter rating)",
        "grid": "Central grid voltage",
        "grid_on": "Grid ON",
        "grid_off": "Grid OFF",
        "unit_watts": "W",
        "unit_volts": "V",
        "unit_percent": "%",
        "no_data": "No telemetry for this day",
    },
    "uk": {
        "title": "Денний звіт: споживання та мережа",
        "consumption": "Споживання квартири",
        "consumption_estimated": "Споживання квартири (~Вт, оцінка)",
        "consumption_mixed": "Споживання квартири (Вт, виміряно + оцінка)",
        "consumption_mixed_units": "Споживання квартири (Вт) + % навантаження",
        "consumption_percent": "Навантаження (% від номіналу)",
        "grid": "Напруга центральної мережі",
        "grid_on": "Мережа є",
        "grid_off": "Мережі немає",
        "unit_watts": "Вт",
        "unit_volts": "В",  # noqa: RUF001
        "unit_percent": "%",
        "no_data": "Немає телеметрії за цей день",
    },
}

# DejaVu Sans has full Cyrillic/Ukrainian coverage. It is installed in the
# container via ``fonts-dejavu-core``; the other paths cover local dev on
# macOS/Windows. Pillow's built-in default (Aileron) is Latin-only and renders
# Ukrainian text as tofu boxes, so it is a last resort only.
_FONT_CANDIDATES: tuple[str, ...] = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)

# Ukrainian letters that a Latin-only font cannot draw. Used to verify the
# loaded font actually has the glyphs instead of silently drawing tofu.
CYRILLIC_PROBE = "Зїієґ"


@lru_cache(maxsize=16)
def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a Cyrillic-capable font, falling back to Pillow's default."""
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                font = ImageFont.truetype(candidate, size)
            except OSError:
                continue
            if font_supports_cyrillic(font):
                return font
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


# A private-use codepoint no normal font defines, so it always renders as the
# font's "missing glyph" box. Comparing against it detects tofu reliably.
_MISSING_GLYPH_PROBE = "\ue000"


def _glyph_signature(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    char: str,
) -> tuple[tuple[int, int], bytes]:
    mask = font.getmask(char)
    return (mask.size, bytes(mask))


def font_supports_cyrillic(font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> bool:
    """Return whether ``font`` has real glyphs for Ukrainian letters.

    A missing glyph still produces a non-empty bounding box (the tofu box), so
    presence is checked by comparing each letter's raster against the font's
    missing-glyph raster rather than by bbox size alone.
    """
    try:
        missing = _glyph_signature(font, _MISSING_GLYPH_PROBE)
        return all(_glyph_signature(font, char) != missing for char in CYRILLIC_PROBE)
    except Exception:
        return False


def _strings(locale: str | None) -> dict[str, str]:
    return _STRINGS[normalize_locale(locale)]


def _time_fraction(timestamp: datetime, window_start: datetime, window_end: datetime) -> float:
    """Map an aware timestamp to a 0..1 position across the report's day window.

    Using elapsed time rather than local wall-clock hours keeps DST transition
    days monotonic: a Kyiv spring-forward day is 23 h and a fall-back day 25 h.
    """
    span = (window_end - window_start).total_seconds()
    if span <= 0.0:
        return 0.0
    elapsed = (timestamp.astimezone(UTC) - window_start.astimezone(UTC)).total_seconds()
    return min(max(elapsed / span, 0.0), 1.0)


def _voltage_axis_max(voltages: list[tuple[datetime, float | None]]) -> float:
    """Pick a readable grid-voltage axis maximum.

    A full outage day reports ``0 V`` throughout, which would otherwise collapse
    the axis to ``0, 0, 0, 1, 1``. Clamp to the nominal 260 V scale whenever the
    observed span is too small to produce distinct tick labels.
    """
    values = [v for _, v in voltages if v is not None]
    if not values:
        return VOLTAGE_AXIS_DEFAULT_MAX
    peak = max(values)
    span = peak - min(values)
    if peak <= 0.0 or span < VOLTAGE_AXIS_MIN_SPAN:
        return VOLTAGE_AXIS_DEFAULT_MAX
    return _nice_max(peak)


def _nice_max(value: float) -> float:
    if value <= 0.0:
        return 1.0
    magnitude = 10 ** (len(str(int(value))) - 1)
    for step in (1.0, 2.0, 2.5, 5.0, 10.0):
        candidate = step * magnitude
        if candidate >= value:
            return candidate
    return value


def _draw_axes(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    y_max: float,
    y_suffix: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    window_start: datetime,
    window_end: datetime,
    tz: ZoneInfo,
    secondary_y_max: float | None = None,
    secondary_suffix: str | None = None,
) -> None:
    left, top, right, bottom = box
    for step in range(5):
        y = bottom - (bottom - top) * step / 4.0
        draw.line([(left, y), (right, y)], fill=GRID_LINE, width=1)
        value = y_max * step / 4.0
        label = f"{value:.0f}{y_suffix}"
        draw.text((left - 12, y), label, fill=AXIS_TEXT, font=font, anchor="rm")
        if secondary_y_max is not None:
            secondary_value = secondary_y_max * step / 4.0
            secondary_label = f"{secondary_value:.0f}{secondary_suffix or ''}"
            draw.text(
                (right + 12, y),
                secondary_label,
                fill=AXIS_TEXT,
                font=font,
                anchor="lm",
            )

    span_seconds = (window_end - window_start).total_seconds()
    for step in range(7):
        fraction = step / 6.0
        x = left + (right - left) * fraction
        draw.line([(x, top), (x, bottom)], fill=GRID_LINE, width=1)
        if step == 6:
            label = "24:00"
        else:
            tick_time = window_start + timedelta(seconds=span_seconds * fraction)
            label = tick_time.astimezone(tz).strftime("%H:%M")
        draw.text((x, bottom + 10), label, fill=AXIS_TEXT, font=font, anchor="mt")


def _draw_legend(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    strings: dict[str, str],
) -> None:
    draw.rectangle([x, y, x + 14, y + 14], fill=GRID_ON_FILL, outline=GRID_ON_EDGE)
    draw.text((x + 20, y + 7), strings["grid_on"], fill=AXIS_TEXT, font=font, anchor="lm")
    x2 = x + 20 + int(draw.textlength(strings["grid_on"], font=font)) + 24
    draw.rectangle([x2, y, x2 + 14, y + 14], fill=GRID_OFF_FILL, outline=GRID_OFF_EDGE)
    draw.text((x2 + 20, y + 7), strings["grid_off"], fill=AXIS_TEXT, font=font, anchor="lm")


def _split_series(
    series: Sequence[tuple[datetime, float]],
) -> list[list[tuple[datetime, float]]]:
    """Split a series into continuous segments no longer than the gap limit."""
    segments: list[list[tuple[datetime, float]]] = []
    current: list[tuple[datetime, float]] = []
    previous_timestamp: datetime | None = None
    for timestamp, value in series:
        if (
            previous_timestamp is not None
            and (timestamp - previous_timestamp).total_seconds() > MAX_SEGMENT_GAP_SECONDS
        ):
            if current:
                segments.append(current)
            current = []
        current.append((timestamp, value))
        previous_timestamp = timestamp
    if current:
        segments.append(current)
    return segments


def _draw_series(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    series: Sequence[tuple[datetime, float]],
    color: tuple[int, int, int],
    window_start: datetime,
    window_end: datetime,
    y_max: float,
    *,
    point_colors: Sequence[tuple[int, int, int]] | None = None,
) -> None:
    if not series or y_max <= 0.0:
        return
    left, top, right, bottom = box
    offset = 0
    for segment in _split_series(series):
        coords: list[tuple[float, float]] = []
        for timestamp, value in segment:
            x = left + (right - left) * _time_fraction(timestamp, window_start, window_end)
            y = bottom - (bottom - top) * min(max(value, 0.0), y_max) / y_max
            coords.append((x, y))
        if len(coords) > 1:
            draw.line(coords, fill=color, width=3)
        for index, (x, y) in enumerate(coords):
            point_color = (
                point_colors[offset + index]
                if point_colors is not None and offset + index < len(point_colors)
                else color
            )
            draw.ellipse([x - 3, y - 3, x + 3, y + 3], fill=point_color)
        offset += len(segment)


def _grid_bands(points: Sequence[DailyPoint]) -> list[tuple[datetime, datetime, str]]:
    """Return contiguous observed grid-state bands without bridging telemetry gaps."""
    bands: list[tuple[datetime, datetime, str]] = []
    for previous, current in pairwise(points):
        elapsed = (current.timestamp - previous.timestamp).total_seconds()
        if elapsed <= 0.0 or elapsed > MAX_SEGMENT_GAP_SECONDS:
            continue
        if previous.grid_state not in ("on", "off") or current.grid_state not in ("on", "off"):
            continue
        state = previous.grid_state
        if bands and bands[-1][1] == previous.timestamp and bands[-1][2] == state:
            bands[-1] = (bands[-1][0], current.timestamp, state)
        else:
            bands.append((previous.timestamp, current.timestamp, state))
    return bands


def render_daily_png(report: DailyReport, locale: str | None = None) -> bytes:
    """Render the daily report as a dark-theme PNG and return its bytes."""
    strings = _strings(locale)
    tz = ZoneInfo(report.timezone)
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    shade = ImageDraw.Draw(overlay)

    title_font = _load_font(28)
    section_font = _load_font(20)
    label_font = _load_font(16)
    small_font = _load_font(14)

    draw.text((MARGIN_LEFT, 24), strings["title"], fill=TITLE_TEXT, font=title_font)
    day_label = f"{report.day} · {report.timezone}"
    draw.text(
        (WIDTH - MARGIN_RIGHT, 34),
        day_label,
        fill=SUBTLE_TEXT,
        font=small_font,
        anchor="ra",
    )

    plot_left = MARGIN_LEFT
    plot_right = WIDTH - MARGIN_RIGHT
    top_panel = (plot_left, MARGIN_TOP + 40, plot_right, MARGIN_TOP + 40 + 232)
    bottom_panel = (
        plot_left,
        top_panel[3] + PANEL_GAP + 40,
        plot_right,
        top_panel[3] + PANEL_GAP + 40 + 232,
    )

    points = report.points
    if not points:
        draw.text(
            (WIDTH // 2, HEIGHT // 2),
            strings["no_data"],
            fill=NO_DATA_TEXT,
            font=section_font,
            anchor="mm",
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    window_start = report.window_start
    window_end = report.window_end

    # ---- Top panel: consumption -------------------------------------------
    measured_points = [
        point
        for point in points
        if point.consumption_source == "measured" and point.consumption_watts is not None
    ]
    estimated_points = [
        point
        for point in points
        if point.consumption_source == "estimated_battery_power"
        and point.consumption_watts is not None
    ]
    watt_points = [
        point
        for point in points
        if point.consumption_source in ("measured", "estimated_battery_power")
        and point.consumption_watts is not None
    ]
    percent_only_points = [
        point
        for point in points
        if point.consumption_source == "load_percent" and point.load_percent is not None
    ]
    has_watts = bool(watt_points)
    has_percent_only = bool(percent_only_points)

    secondary_y_max: float | None = None
    secondary_suffix: str | None = None
    if has_watts:
        if has_percent_only:
            top_title = strings["consumption_mixed_units"]
        elif measured_points and estimated_points:
            top_title = strings["consumption_mixed"]
        elif estimated_points:
            top_title = strings["consumption_estimated"]
        else:
            top_title = strings["consumption"]
        top_unit = strings["unit_watts"]
        watt_values = [
            point.consumption_watts for point in watt_points if point.consumption_watts is not None
        ]
        top_max = _nice_max(max(watt_values, default=1.0))
        if has_percent_only:
            secondary_y_max = 100.0
            secondary_suffix = strings["unit_percent"]
        _draw_axes(
            draw,
            top_panel,
            top_max,
            top_unit,
            label_font,
            window_start=window_start,
            window_end=window_end,
            tz=tz,
            secondary_y_max=secondary_y_max,
            secondary_suffix=secondary_suffix,
        )
        watt_series = [
            (point.timestamp, float(point.consumption_watts))
            for point in watt_points
            if point.consumption_watts is not None
        ]
        primary_color = (
            CONSUMPTION_LINE if measured_points or not estimated_points else ESTIMATED_LINE
        )
        point_colors = [
            ESTIMATED_LINE
            if point.consumption_source == "estimated_battery_power" and measured_points
            else primary_color
            for point in watt_points
        ]
        _draw_series(
            draw,
            top_panel,
            watt_series,
            primary_color,
            window_start,
            window_end,
            top_max,
            point_colors=point_colors,
        )
        if has_percent_only:
            percent_series = [
                (point.timestamp, float(point.load_percent))
                for point in percent_only_points
                if point.load_percent is not None
            ]
            _draw_series(
                draw,
                top_panel,
                percent_series,
                PERCENT_LINE,
                window_start,
                window_end,
                100.0,
            )
    else:
        top_title = strings["consumption_percent"]
        top_unit = strings["unit_percent"]
        series = [
            (point.timestamp, float(point.load_percent))
            for point in percent_only_points
            if point.load_percent is not None
        ]
        top_max = _nice_max(max((value for _, value in series), default=1.0))
        _draw_axes(
            draw,
            top_panel,
            top_max,
            top_unit,
            label_font,
            window_start=window_start,
            window_end=window_end,
            tz=tz,
        )
        _draw_series(
            draw,
            top_panel,
            series,
            CONSUMPTION_LINE,
            window_start,
            window_end,
            top_max,
        )

    draw.text((plot_left, MARGIN_TOP), top_title, fill=TITLE_TEXT, font=section_font)

    # ---- Bottom panel: grid voltage with ON/OFF bands ---------------------
    draw.text(
        (plot_left, top_panel[3] + PANEL_GAP - 8),
        strings["grid"],
        fill=TITLE_TEXT,
        font=section_font,
    )
    _draw_legend(draw, plot_right - 240, top_panel[3] + PANEL_GAP - 4, small_font, strings)

    voltages = [
        (point.timestamp, point.grid_voltage) for point in points if point.grid_voltage is not None
    ]
    bottom_max = _voltage_axis_max(voltages)
    _draw_axes(
        draw,
        bottom_panel,
        bottom_max,
        strings["unit_volts"],
        label_font,
        window_start=window_start,
        window_end=window_end,
        tz=tz,
    )

    for start, end, state in _grid_bands(points):
        _shade_band(
            shade,
            bottom_panel,
            _time_fraction(start, window_start, window_end),
            _time_fraction(end, window_start, window_end),
            state == "on",
        )

    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)

    voltage_series = [
        (timestamp, float(value)) for timestamp, value in voltages if value is not None
    ]
    _draw_series(
        draw,
        bottom_panel,
        voltage_series,
        VOLTAGE_LINE,
        window_start,
        window_end,
        bottom_max,
    )

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue()


def _report_cache_key(report: DailyReport, locale: str | None) -> tuple[object, ...]:
    """Build a cache key that changes whenever the rendered chart would.

    A past day is immutable, so its key never changes and the PNG is reused.
    Today's key includes the sample count and newest timestamp, so a new poll
    invalidates it automatically.
    """
    last_timestamp = report.points[-1].timestamp if report.points else None
    return (
        report.device_id,
        report.day,
        normalize_locale(locale),
        report.timezone,
        report.sample_count,
        last_timestamp,
    )


# Bounded dict cache: the report holds a list of points, so it cannot be part
# of an lru_cache key; the key tuple is hashable and the value is the PNG.
_RENDER_CACHE: OrderedDict[tuple[object, ...], bytes] = OrderedDict()
_RENDER_CACHE_MAX = 32


def render_daily_png_cached(report: DailyReport, locale: str | None = None) -> bytes:
    """Return the daily chart PNG, reusing a bounded LRU cache when unchanged."""
    key = _report_cache_key(report, locale)
    cached = _RENDER_CACHE.get(key)
    if cached is not None:
        _RENDER_CACHE.move_to_end(key)
        return cached
    png = render_daily_png(report, locale)
    _RENDER_CACHE[key] = png
    _RENDER_CACHE.move_to_end(key)
    if len(_RENDER_CACHE) > _RENDER_CACHE_MAX:
        _RENDER_CACHE.popitem(last=False)
    return png


def clear_render_cache() -> None:
    """Drop every cached PNG (used by tests)."""
    _RENDER_CACHE.clear()


def _shade_band(
    shade: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    start_fraction: float,
    end_fraction: float,
    grid_present: bool,
) -> None:
    if end_fraction <= start_fraction:
        return
    left, top, right, bottom = box
    x0 = left + (right - left) * max(start_fraction, 0.0)
    x1 = left + (right - left) * min(end_fraction, 1.0)
    fill = GRID_ON_FILL if grid_present else GRID_OFF_FILL
    shade.rectangle([x0, top, x1, bottom], fill=fill)
