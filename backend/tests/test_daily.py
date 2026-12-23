"""Tests for daily consumption aggregation and the PNG chart renderer."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from PIL import ImageFont

from app.domain.daily import (
    MAX_SEGMENT_GAP_SECONDS,
    DailyAggregator,
    DailyReport,
    DailySample,
    local_day_bounds,
    parse_timezone,
    resolve_timezone,
)
from app.services import chart_render
from app.services.chart_render import (
    _grid_bands,
    _split_series,
    _time_fraction,
    clear_render_cache,
    font_supports_cyrillic,
    render_daily_png,
    render_daily_png_cached,
)
from app.services.notifications import format_daily_caption

KYIV = ZoneInfo("Europe/Kyiv")
DAY = date(2026, 12, 20)


def _day_start_utc(day: date = DAY) -> datetime:
    start, _ = local_day_bounds(day, KYIV)
    return start


def _sample(
    *,
    hours: float,
    mode: str = "grid",
    grid_voltage: float | None = 230.0,
    load_watts: float | None = 400.0,
    load_percent: float | None = 30.0,
    battery_voltage: float = 25.0,
    battery_current: float = -8.0,
) -> DailySample:
    return DailySample(
        timestamp=_day_start_utc() + timedelta(hours=hours),
        battery_voltage=battery_voltage,
        battery_current=battery_current,
        mode=mode,
        grid_voltage=grid_voltage,
        load_watts=load_watts,
        load_percent=load_percent,
    )


def test_resolve_timezone_falls_back_to_utc() -> None:
    assert str(resolve_timezone("Europe/Kyiv")) == "Europe/Kyiv"
    assert str(resolve_timezone("")) == "UTC"
    assert str(resolve_timezone("Not/AZone")) == "UTC"


@pytest.mark.parametrize("value", ["", "   ", "Not/AZone"])
def test_parse_timezone_rejects_blank_and_unknown_names(value: str) -> None:
    with pytest.raises(ValueError, match=r"[Tt]imezone"):
        parse_timezone(value)


def test_local_day_bounds_cover_one_local_calendar_day() -> None:
    start, end = local_day_bounds(DAY, KYIV)
    assert end - start == timedelta(hours=24)
    # Kyiv is UTC+2 in December.
    assert start == datetime(2026, 12, 19, 22, 0, tzinfo=UTC)


def test_local_day_bounds_follow_dst_transitions() -> None:
    spring_start, spring_end = local_day_bounds(date(2026, 3, 29), KYIV)
    assert spring_end - spring_start == timedelta(hours=23)
    assert spring_start == datetime(2026, 3, 28, 22, 0, tzinfo=UTC)
    assert spring_end == datetime(2026, 3, 29, 21, 0, tzinfo=UTC)

    fall_start, fall_end = local_day_bounds(date(2026, 10, 25), KYIV)
    assert fall_end - fall_start == timedelta(hours=25)
    assert fall_start == datetime(2026, 10, 24, 21, 0, tzinfo=UTC)
    assert fall_end == datetime(2026, 10, 25, 22, 0, tzinfo=UTC)


def test_chart_time_fraction_uses_elapsed_dst_aware_time() -> None:
    start, end = local_day_bounds(date(2026, 3, 29), KYIV)
    midday_local = datetime(2026, 3, 29, 12, 0, tzinfo=KYIV)

    assert _time_fraction(start, start, end) == pytest.approx(0.0)
    assert _time_fraction(midday_local, start, end) == pytest.approx(11.0 / 23.0)
    assert _time_fraction(start + (end - start) / 2, start, end) == pytest.approx(0.5)
    assert _time_fraction(end, start, end) == pytest.approx(1.0)


def test_measured_load_watts_is_preferred() -> None:
    report = DailyAggregator.build(
        "dev-1", DAY, KYIV, [_sample(hours=1, load_watts=450.0, load_percent=30.0)]
    )

    point = report.points[0]
    assert point.consumption_watts == pytest.approx(450.0)
    assert point.consumption_source == "measured"
    assert report.summary.measured_sample_count == 1


def test_battery_mode_without_load_watts_estimates_from_battery_power() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(
                hours=2,
                mode="battery",
                grid_voltage=None,
                load_watts=None,
                battery_voltage=25.0,
                battery_current=-8.0,
            )
        ],
    )

    point = report.points[0]
    assert point.consumption_watts == pytest.approx(200.0)
    assert point.consumption_source == "estimated_battery_power"
    assert point.grid_present is False
    assert report.summary.estimated_sample_count == 1


def test_grid_without_load_watts_falls_back_to_load_percent() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [_sample(hours=3, mode="grid", load_watts=None, load_percent=42.0)],
    )

    point = report.points[0]
    assert point.consumption_watts is None
    assert point.consumption_source == "load_percent"
    assert point.load_percent == pytest.approx(42.0)
    assert report.summary.load_percent_sample_count == 1
    assert report.summary.peak_consumption_watts is None
    assert report.summary.peak_load_percent == pytest.approx(42.0)


def test_grid_presence_uses_voltage_or_mode() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="battery", grid_voltage=230.0),
            _sample(hours=1, mode="grid", grid_voltage=None),
            _sample(hours=2, mode="battery", grid_voltage=None),
        ],
    )

    assert [point.grid_present for point in report.points] == [True, True, False]
    assert [point.grid_state for point in report.points] == ["on", "on", "off"]


def test_grid_state_prefers_voltage_and_reports_unknown_modes() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="battery", grid_voltage=230.0),
            _sample(hours=1, mode="grid", grid_voltage=0.0),
            _sample(hours=2, mode="grid", grid_voltage=None),
            _sample(hours=3, mode="battery", grid_voltage=None),
            _sample(hours=4, mode="bypass", grid_voltage=None),
            _sample(hours=5, mode="fault", grid_voltage=None),
        ],
    )

    assert [point.grid_state for point in report.points] == [
        "on",
        "off",
        "on",
        "off",
        "unknown",
        "unknown",
    ]
    assert [point.grid_present for point in report.points] == [
        True,
        False,
        True,
        False,
        None,
        None,
    ]


def test_summary_counts_outages_and_durations() -> None:
    samples = [
        _sample(hours=0, mode="grid", grid_voltage=230.0),
        _sample(hours=1, mode="grid", grid_voltage=232.0),
        _sample(hours=2, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=3, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=4, mode="grid", grid_voltage=228.0),
        _sample(hours=5, mode="grid", grid_voltage=231.0),
    ]

    report = DailyAggregator.build("dev-1", DAY, KYIV, samples)
    summary = report.summary

    assert summary.outage_count == 1
    assert summary.outage_minutes == pytest.approx(120.0)
    assert summary.uptime_minutes == pytest.approx(180.0)
    assert summary.grid_voltage_min == pytest.approx(228.0)
    assert summary.grid_voltage_max == pytest.approx(232.0)
    assert summary.grid_voltage_avg == pytest.approx((230 + 232 + 228 + 231) / 4)


def test_summary_ignores_gaps_larger_than_the_segment_threshold() -> None:
    samples = [
        _sample(hours=0, mode="grid", grid_voltage=230.0),
        _sample(hours=6, mode="grid", grid_voltage=230.0),
    ]

    report = DailyAggregator.build("dev-1", DAY, KYIV, samples)

    assert report.summary.uptime_minutes == 0.0
    assert report.summary.outage_minutes == 0.0


def test_summary_excludes_unknown_grid_state_from_durations() -> None:
    samples = [
        _sample(hours=0, mode="grid", grid_voltage=230.0),
        _sample(hours=1, mode="bypass", grid_voltage=None),
        _sample(hours=2, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=3, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=4, mode="grid", grid_voltage=229.0),
        _sample(hours=5, mode="bypass", grid_voltage=None),
        _sample(hours=6, mode="grid", grid_voltage=230.0),
    ]

    summary = DailyAggregator.build("dev-1", DAY, KYIV, samples).summary

    assert summary.outage_count == 1
    assert summary.outage_minutes == pytest.approx(60.0)
    assert summary.uptime_minutes == pytest.approx(60.0)
    assert summary.grid_voltage_min == pytest.approx(229.0)
    assert summary.grid_voltage_max == pytest.approx(230.0)
    assert summary.grid_voltage_avg == pytest.approx((230.0 + 229.0 + 230.0) / 3.0)


def test_outage_count_counts_transitions_and_resets_after_gaps() -> None:
    consecutive = [
        _sample(hours=0, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=1, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=2, mode="grid", grid_voltage=230.0),
        _sample(hours=3, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=4, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=5, mode="grid", grid_voltage=230.0),
    ]
    summary = DailyAggregator.build("dev-1", DAY, KYIV, consecutive).summary
    assert summary.outage_count == 2
    assert summary.outage_minutes == pytest.approx(180.0)
    assert summary.uptime_minutes == pytest.approx(120.0)

    gapped = [
        _sample(hours=0, mode="battery", grid_voltage=None, load_watts=None),
        _sample(hours=2, mode="battery", grid_voltage=None, load_watts=None),
    ]
    gap_summary = DailyAggregator.build("dev-1", DAY, KYIV, gapped).summary
    assert MAX_SEGMENT_GAP_SECONDS < (2 * 3600)
    assert gap_summary.outage_count == 2
    assert gap_summary.outage_minutes == 0.0


def test_mixed_consumption_sources_keep_each_value_and_caption_clear() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="grid", load_watts=300.0, load_percent=25.0),
            _sample(
                hours=1,
                mode="battery",
                grid_voltage=None,
                load_watts=None,
                load_percent=40.0,
                battery_voltage=25.0,
                battery_current=-8.0,
            ),
            _sample(hours=2, mode="grid", load_watts=None, load_percent=55.0),
        ],
    )

    assert [point.consumption_source for point in report.points] == [
        "measured",
        "estimated_battery_power",
        "load_percent",
    ]
    assert report.summary.measured_sample_count == 1
    assert report.summary.estimated_sample_count == 1
    assert report.summary.load_percent_sample_count == 1
    assert report.summary.peak_consumption_watts == pytest.approx(300.0)
    assert report.summary.avg_consumption_watts == pytest.approx(250.0)
    assert report.summary.peak_load_percent == pytest.approx(55.0)
    assert report.summary.avg_load_percent == pytest.approx((25.0 + 40.0 + 55.0) / 3.0)

    caption = format_daily_caption(report, "en")
    assert "mixed measured + estimated" in caption
    assert "Load: peak 55%, avg 40%" in caption


def test_empty_day_is_reported_without_error() -> None:
    report = DailyAggregator.build("dev-1", DAY, KYIV, [])

    assert report.sample_count == 0
    assert report.points == []
    assert report.summary.outage_count == 0
    assert report.summary.grid_voltage_min is None
    assert report.summary.peak_consumption_watts is None


def test_png_renderer_returns_png_bytes() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="grid"),
            _sample(hours=1, mode="battery", grid_voltage=None, load_watts=None),
            _sample(hours=2, mode="grid"),
        ],
    )

    png = render_daily_png(report, "en")

    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 1000


def test_png_renderer_handles_empty_day() -> None:
    report = DailyAggregator.build("dev-1", DAY, KYIV, [])

    png = render_daily_png(report, "uk")

    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_cached_chart_reuses_render_until_samples_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_render_cache()
    calls: list[tuple[str, str | None]] = []

    def fake_render(report: DailyReport, locale: str | None = None) -> bytes:
        calls.append((report.device_id, locale))
        return b"png"

    monkeypatch.setattr(chart_render, "render_daily_png", fake_render)
    first = DailyAggregator.build("dev-1", DAY, KYIV, [_sample(hours=0)])
    updated = DailyAggregator.build("dev-1", DAY, KYIV, [_sample(hours=0), _sample(hours=1)])

    assert render_daily_png_cached(first, "en") == b"png"
    assert render_daily_png_cached(first, "en") == b"png"
    assert len(calls) == 1

    assert render_daily_png_cached(updated, "en") == b"png"
    assert len(calls) == 2
    clear_render_cache()


def test_cached_chart_is_bounded_lru(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_render_cache()
    calls: list[str] = []

    def fake_render(report: DailyReport, locale: str | None = None) -> bytes:
        device_id = report.device_id
        calls.append(device_id)
        return device_id.encode()

    monkeypatch.setattr(chart_render, "render_daily_png", fake_render)
    reports = [
        DailyAggregator.build(f"dev-{index}", DAY, KYIV, [_sample(hours=0)]) for index in range(33)
    ]

    for report in reports:
        render_daily_png_cached(report, "en")
    assert len(calls) == 33

    # dev-0 was evicted by the 33rd insert; dev-1 is still cached.
    render_daily_png_cached(reports[1], "en")
    assert len(calls) == 33
    render_daily_png_cached(reports[0], "en")
    assert len(calls) == 34

    # Touching dev-1 made it most-recently-used, so dev-2 is evicted instead.
    render_daily_png_cached(reports[1], "en")
    assert len(calls) == 34
    render_daily_png_cached(reports[2], "en")
    assert len(calls) == 35
    clear_render_cache()


def test_png_renderer_handles_percent_only_day() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [_sample(hours=0, load_watts=None, load_percent=55.0)],
    )

    png = render_daily_png(report, "en")

    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_png_renderer_handles_mixed_watts_and_percent_day() -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="grid", load_watts=300.0, load_percent=25.0),
            _sample(hours=1, mode="grid", load_watts=None, load_percent=55.0),
            _sample(
                hours=2,
                mode="battery",
                grid_voltage=None,
                load_watts=None,
                load_percent=40.0,
                battery_voltage=25.0,
                battery_current=-8.0,
            ),
        ],
    )

    png = render_daily_png(report, "en")

    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_split_series_breaks_on_telemetry_gaps_and_keeps_boundary_points() -> None:
    start = _day_start_utc()
    boundary = [
        (start, 1.0),
        (start + timedelta(seconds=MAX_SEGMENT_GAP_SECONDS), 2.0),
    ]
    assert [len(segment) for segment in _split_series(boundary)] == [2]

    gapped = [
        (start, 1.0),
        (start + timedelta(minutes=30), 2.0),
        (start + timedelta(minutes=30 + 61), 3.0),
    ]
    assert [len(segment) for segment in _split_series(gapped)] == [2, 1]


def test_grid_bands_cover_full_intervals_without_unknown_or_gaps() -> None:
    samples = [
        _sample(hours=0, mode="grid", grid_voltage=230.0),
        _sample(hours=1, mode="grid", grid_voltage=230.0),
        _sample(hours=2, mode="battery", grid_voltage=0.0, load_watts=None),
        _sample(hours=2.5, mode="battery", grid_voltage=0.0, load_watts=None),
        _sample(hours=3, mode="bypass", grid_voltage=None, load_watts=None),
        _sample(hours=4, mode="grid", grid_voltage=230.0),
        _sample(hours=5, mode="grid", grid_voltage=230.0),
        _sample(hours=8, mode="grid", grid_voltage=230.0),
    ]
    report = DailyAggregator.build("dev-1", DAY, KYIV, samples)
    base = _day_start_utc()

    assert _grid_bands(report.points) == [
        (base, base + timedelta(hours=2), "on"),
        (base + timedelta(hours=2), base + timedelta(hours=2.5), "off"),
        (base + timedelta(hours=4), base + timedelta(hours=5), "on"),
    ]


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_daily_caption_is_localized(locale: str) -> None:
    report = DailyAggregator.build(
        "dev-1",
        DAY,
        KYIV,
        [
            _sample(hours=0, mode="grid"),
            _sample(hours=1, mode="battery", grid_voltage=None, load_watts=None),
            _sample(hours=2, mode="grid"),
        ],
    )

    caption = format_daily_caption(report, locale)

    assert report.day in caption
    if locale == "uk":
        assert "Без світла" in caption
        assert "Мережа" in caption
    else:
        assert "Grid off" in caption
        assert "Grid:" in caption


def test_daily_caption_reports_missing_data() -> None:
    report = DailyAggregator.build("dev-1", DAY, KYIV, [])

    assert "No telemetry" in format_daily_caption(report, "en")
    assert "телеметрії" in format_daily_caption(report, "uk")


def test_grid_voltage_stats_ignore_outage_zero_readings() -> None:
    samples = [
        _sample(hours=0, mode="grid", grid_voltage=230.0),
        _sample(hours=1, mode="battery", grid_voltage=0.0, load_watts=None),
        _sample(hours=2, mode="grid", grid_voltage=228.0),
    ]

    report = DailyAggregator.build("dev-1", DAY, KYIV, samples)

    assert report.summary.grid_voltage_min == pytest.approx(228.0)
    assert report.summary.grid_voltage_max == pytest.approx(230.0)
    assert report.summary.grid_voltage_avg == pytest.approx(229.0)


def test_font_renders_ukrainian_glyphs() -> None:
    from app.services.chart_render import CYRILLIC_PROBE, _load_font

    font = _load_font(24)

    assert font_supports_cyrillic(font), (
        f"Loaded font {font!r} cannot render Ukrainian text {CYRILLIC_PROBE!r}; "
        "install fonts-dejavu-core or point _FONT_CANDIDATES at a Cyrillic font."
    )


def test_font_check_rejects_latin_only_font() -> None:
    # Pillow's built-in default is Latin-only; the check must catch it so a
    # regression back to tofu boxes fails the suite.
    assert font_supports_cyrillic(ImageFont.load_default(24)) is False


def test_load_font_skips_latin_only_candidates_and_caches_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good_candidate = next(
        (candidate for candidate in chart_render._FONT_CANDIDATES if Path(candidate).exists()),
        None,
    )
    assert good_candidate is not None, "No installed font candidate found for the test."
    real_truetype = ImageFont.truetype
    latin_only = ImageFont.load_default(22)
    calls: list[str] = []

    def fake_truetype(candidate: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        calls.append(str(candidate))
        if str(candidate) == "latin-only.ttf":
            return latin_only
        return real_truetype(good_candidate, size)

    monkeypatch.setattr(chart_render, "_FONT_CANDIDATES", ("latin-only.ttf", "good.ttf"))
    monkeypatch.setattr(chart_render.Path, "exists", lambda self: True)
    monkeypatch.setattr(chart_render.ImageFont, "truetype", fake_truetype)
    chart_render._load_font.cache_clear()
    try:
        font = chart_render._load_font(22)
        assert calls == ["latin-only.ttf", "good.ttf"]
        assert font_supports_cyrillic(font)
        assert chart_render._load_font(22) is font
        assert calls == ["latin-only.ttf", "good.ttf"]
    finally:
        chart_render._load_font.cache_clear()


def test_voltage_axis_max_clamps_all_zero_outage_day() -> None:
    from app.services.chart_render import VOLTAGE_AXIS_DEFAULT_MAX, _voltage_axis_max

    zero_day = [(_day_start_utc(), 0.0), (_day_start_utc(), 0.0)]
    assert _voltage_axis_max(zero_day) == VOLTAGE_AXIS_DEFAULT_MAX
    assert _voltage_axis_max([(_day_start_utc(), None)]) == VOLTAGE_AXIS_DEFAULT_MAX
    assert _voltage_axis_max([]) == VOLTAGE_AXIS_DEFAULT_MAX


def test_voltage_axis_max_uses_nice_scale_for_normal_readings() -> None:
    from app.services.chart_render import _voltage_axis_max

    # A normal 218-236 V day should scale to 250 V, not the 260 V fallback.
    assert _voltage_axis_max([(_day_start_utc(), 218.0), (_day_start_utc(), 236.0)]) == 250.0


def test_voltage_axis_ticks_are_distinct_for_all_zero_day() -> None:
    from app.services.chart_render import _voltage_axis_max

    axis_max = _voltage_axis_max([(_day_start_utc(), 0.0), (_day_start_utc(), 0.0)])
    ticks = [axis_max * step / 4.0 for step in range(5)]

    assert ticks == [0.0, 65.0, 130.0, 195.0, 260.0]
    assert len(set(ticks)) == 5
    assert all(later > earlier for earlier, later in pairwise(ticks))
