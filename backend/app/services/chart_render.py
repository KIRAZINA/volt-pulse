"""Server-side dark-theme PNG rendering for the daily chart.

Uses Pillow only (no browser, no matplotlib) so the backend stays light. The
renderer draws two stacked panels: consumption on top and grid voltage with
shaded grid-on / outage bands below. All text is localized in ``en`` or ``uk``.
"""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from app.core.locale import normalize_locale
from app.domain.daily import DailyReport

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
VOLTAGE_LINE = (45, 212, 191)
GRID_ON_FILL = (52, 211, 153, 38)
GRID_OFF_FILL = (248, 113, 113, 46)
GRID_ON_EDGE = (52, 211, 153)
GRID_OFF_EDGE = (248, 113, 113)
SUBTLE_TEXT = (129, 149, 176)

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Daily energy & grid report",
        "consumption": "Apartment consumption",
        "consumption_estimated": "Apartment consumption (~W estimated)",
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


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a Cyrillic-capable font, falling back to Pillow's default."""
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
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


def _local_hour(timestamp: datetime, tz: ZoneInfo) -> float:
    local = timestamp.astimezone(tz)
    return local.hour + local.minute / 60.0 + local.second / 3600.0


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
) -> None:
    left, top, right, bottom = box
    for step in range(5):
        y = bottom - (bottom - top) * step / 4.0
        draw.line([(left, y), (right, y)], fill=GRID_LINE, width=1)
        value = y_max * step / 4.0
        label = f"{value:.0f}{y_suffix}"
        draw.text((left - 12, y), label, fill=AXIS_TEXT, font=font, anchor="rm")
    for hour in range(0, 25, 3):
        x = left + (right - left) * hour / 24.0
        draw.line([(x, top), (x, bottom)], fill=GRID_LINE, width=1)
        draw.text((x, bottom + 10), f"{hour:02d}:00", fill=AXIS_TEXT, font=font, anchor="mt")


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
    draw.text((WIDTH - MARGIN_RIGHT, 34), day_label, fill=SUBTLE_TEXT, font=small_font, anchor="ra")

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
            fill=AXIS_TEXT,
            font=section_font,
            anchor="mm",
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    # ---- Top panel: consumption -------------------------------------------
    measured = [
        (p.timestamp, p.consumption_watts) for p in points if p.consumption_watts is not None
    ]
    percents = [(p.timestamp, p.load_percent) for p in points if p.load_percent is not None]
    uses_percent = not measured and bool(percents)

    if uses_percent:
        top_title = strings["consumption_percent"]
        top_unit = strings["unit_percent"]
        series = [(ts, value) for ts, value in percents if value is not None]
    else:
        estimated = any(p.consumption_source == "estimated_battery_power" for p in points)
        top_title = strings["consumption_estimated"] if estimated else strings["consumption"]
        top_unit = strings["unit_watts"]
        series = [(ts, value) for ts, value in measured if value is not None]

    draw.text((plot_left, MARGIN_TOP), top_title, fill=TITLE_TEXT, font=section_font)
    top_max = _nice_max(max((v for _, v in series), default=1.0))
    _draw_axes(draw, top_panel, top_max, top_unit, label_font)

    if series:
        coords = [
            (
                plot_left + (plot_right - plot_left) * _local_hour(ts, tz) / 24.0,
                top_panel[3] - (top_panel[3] - top_panel[1]) * min(v, top_max) / top_max,
            )
            for ts, v in series
        ]
        if len(coords) > 1:
            draw.line(coords, fill=CONSUMPTION_LINE, width=3)
        for x, y in coords:
            draw.ellipse([x - 3, y - 3, x + 3, y + 3], fill=CONSUMPTION_LINE)

    # ---- Bottom panel: grid voltage with ON/OFF bands ---------------------
    draw.text(
        (plot_left, top_panel[3] + PANEL_GAP - 8),
        strings["grid"],
        fill=TITLE_TEXT,
        font=section_font,
    )
    _draw_legend(draw, plot_right - 240, top_panel[3] + PANEL_GAP - 4, small_font, strings)

    voltages = [(p.timestamp, p.grid_voltage) for p in points if p.grid_voltage is not None]
    bottom_max = _voltage_axis_max(voltages)
    _draw_axes(draw, bottom_panel, bottom_max, strings["unit_volts"], label_font)

    # Shade the grid-on / grid-off bands across the whole 24 h panel.
    band_start = 0.0
    current_state = points[0].grid_present
    for point in points:
        hour = _local_hour(point.timestamp, tz)
        if point.grid_present != current_state:
            _shade_band(shade, bottom_panel, band_start, hour, current_state)
            band_start = hour
            current_state = point.grid_present
    _shade_band(shade, bottom_panel, band_start, 24.0, current_state)

    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)

    if voltages:
        coords = [
            (
                plot_left + (plot_right - plot_left) * _local_hour(ts, tz) / 24.0,
                bottom_panel[3]
                - (bottom_panel[3] - bottom_panel[1]) * min(v, bottom_max) / bottom_max,
            )
            for ts, v in voltages
        ]
        if len(coords) > 1:
            draw.line(coords, fill=VOLTAGE_LINE, width=3)
        for x, y in coords:
            draw.ellipse([x - 3, y - 3, x + 3, y + 3], fill=VOLTAGE_LINE)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _shade_band(
    shade: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    start_hour: float,
    end_hour: float,
    grid_present: bool,
) -> None:
    if end_hour <= start_hour:
        return
    left, top, right, bottom = box
    x0 = left + (right - left) * max(start_hour, 0.0) / 24.0
    x1 = left + (right - left) * min(end_hour, 24.0) / 24.0
    fill = GRID_ON_FILL if grid_present else GRID_OFF_FILL
    shade.rectangle([x0, top, x1, bottom], fill=fill)
