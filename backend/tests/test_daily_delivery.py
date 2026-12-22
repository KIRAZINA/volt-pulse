"""Tests for daily report loading and Telegram delivery fallbacks."""

from __future__ import annotations

import logging
import threading
from datetime import date
from uuid import UUID

import pytest

from app.services import daily_delivery
from app.services.daily_delivery import (
    deliver_daily_chart,
    deliver_daily_summary,
    load_daily_report,
)
from tests.fakes import FakeResult

DAY = date(2026, 12, 20)
DEVICE_ID = UUID(int=1)


class _RecordingSession:
    """AsyncSession stand-in that records executed statements."""

    def __init__(self, rows: list[object]) -> None:
        self._rows = rows
        self.statements: list[object] = []

    async def execute(self, statement: object) -> FakeResult[object]:
        self.statements.append(statement)
        return FakeResult(self._rows)


class _FakeNotifier:
    """Minimal EventNotifier stand-in for delivery tests."""

    def __init__(self, *, photo_result: bool = True, text_result: bool = True) -> None:
        self.photo_result = photo_result
        self.text_result = text_result
        self.photos: list[tuple[bytes, str]] = []
        self.texts: list[str] = []

    async def send_photo(self, photo_bytes: bytes, caption: str) -> bool:
        self.photos.append((photo_bytes, caption))
        return self.photo_result

    async def send_text(self, text: str) -> bool:
        self.texts.append(text)
        return self.text_result


class _PhotoFailingNotifier(_FakeNotifier):
    """Notifier that raises during the photo upload transport call."""

    async def send_photo(self, photo_bytes: bytes, caption: str) -> bool:
        raise RuntimeError("photo transport failed")


class _MarkupNotifier:
    """Notifier that records optional inline keyboard reply markup."""

    def __init__(self, *, photo_result: bool = True, text_result: bool = True) -> None:
        self.photo_result = photo_result
        self.text_result = text_result
        self.photos: list[tuple[bytes, str, dict[str, object] | None]] = []
        self.texts: list[tuple[str, dict[str, object] | None]] = []

    async def send_photo(
        self,
        photo_bytes: bytes,
        caption: str,
        *,
        reply_markup: dict[str, object] | None = None,
    ) -> bool:
        self.photos.append((photo_bytes, caption, reply_markup))
        return self.photo_result

    async def send_text(
        self,
        text: str,
        *,
        reply_markup: dict[str, object] | None = None,
    ) -> bool:
        self.texts.append((text, reply_markup))
        return self.text_result


async def test_load_daily_report_projects_columns_without_raw_payload() -> None:
    session = _RecordingSession([])

    report = await load_daily_report(session, DEVICE_ID, DAY, "Europe/Kyiv")

    assert report.sample_count == 0
    assert len(session.statements) == 1
    statement = session.statements[0]
    selected = [column.key for column in statement.selected_columns]  # type: ignore[attr-defined]
    assert selected == [
        "timestamp",
        "battery_voltage",
        "battery_current",
        "mode",
        "grid_voltage",
        "load_watts",
        "load_percent",
    ]
    assert "raw_payload" not in selected


async def test_deliver_daily_chart_renders_in_worker_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _RecordingSession([])
    notifier = _FakeNotifier()
    render_threads: list[int] = []

    def fake_render(report: object, locale: str | None = None) -> bytes:
        render_threads.append(threading.get_ident())
        return b"\x89PNG\r\n\x1a\nfake"

    monkeypatch.setattr(daily_delivery, "render_daily_png", fake_render)

    report, mode, sent = await deliver_daily_chart(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        notifier,  # type: ignore[arg-type]
        day=DAY,
        tz_name="Europe/Kyiv",
        locale="en",
    )

    assert report.sample_count == 0
    assert mode == "photo"
    assert sent is True
    assert render_threads
    assert render_threads[0] != threading.get_ident()
    assert len(notifier.photos) == 1


async def test_deliver_daily_chart_passes_reply_markup_to_photo_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _RecordingSession([])
    markup = {"inline_keyboard": [[{"text": "Refresh", "callback_data": "charts:2026-12-20"}]]}
    notifier = _MarkupNotifier()

    def fake_render(report: object, locale: str | None = None) -> bytes:
        return b"\x89PNG\r\n\x1a\nfake"

    monkeypatch.setattr(daily_delivery, "render_daily_png", fake_render)

    _, mode, sent = await deliver_daily_chart(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        notifier,  # type: ignore[arg-type]
        day=DAY,
        locale="en",
        reply_markup=markup,
    )

    assert mode == "photo"
    assert sent is True
    assert notifier.photos[0][2] == markup

    failing_photo = _MarkupNotifier(photo_result=False)
    _, mode, sent = await deliver_daily_chart(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        failing_photo,  # type: ignore[arg-type]
        day=DAY,
        locale="en",
        reply_markup=markup,
    )
    assert mode == "text_fallback"
    assert sent is True
    assert failing_photo.texts[0][1] == markup


async def test_deliver_daily_summary_sends_text_and_handles_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    session = _RecordingSession([])

    notifier = _MarkupNotifier()
    report, sent = await deliver_daily_summary(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        notifier,  # type: ignore[arg-type]
        day=DAY,
        tz_name="Europe/Kyiv",
        locale="uk",
    )
    assert report.sample_count == 0
    assert sent is True
    assert len(notifier.texts) == 1
    assert "Денний звіт" in notifier.texts[0][0]

    failing = _MarkupNotifier(text_result=False)
    _, sent = await deliver_daily_summary(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        failing,  # type: ignore[arg-type]
        day=DAY,
        locale="en",
    )
    assert sent is False

    class _RaisingNotifier(_MarkupNotifier):
        async def send_text(
            self,
            text: str,
            *,
            reply_markup: dict[str, object] | None = None,
        ) -> bool:
            raise RuntimeError("telegram down")

    _, sent = await deliver_daily_summary(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        _RaisingNotifier(),  # type: ignore[arg-type]
        day=DAY,
        locale="en",
    )
    assert sent is False
    events = [getattr(record, "event", None) for record in caplog.records]
    assert "notifications.daily_summary_text_failed" in events


async def test_deliver_daily_chart_logs_render_failure_separately(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    session = _RecordingSession([])
    notifier = _FakeNotifier()

    def failing_render(report: object, locale: str | None = None) -> bytes:
        raise RuntimeError("render failed")

    monkeypatch.setattr(daily_delivery, "render_daily_png", failing_render)

    _, mode, sent = await deliver_daily_chart(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        notifier,  # type: ignore[arg-type]
        day=DAY,
        tz_name="Europe/Kyiv",
        locale="en",
    )

    events = [getattr(record, "event", None) for record in caplog.records]
    assert "notifications.daily_chart_render_failed" in events
    assert "notifications.daily_chart_photo_failed" not in events
    assert mode == "text_fallback"
    assert sent is True
    assert notifier.photos == []
    assert len(notifier.texts) == 1


async def test_deliver_daily_chart_logs_photo_transport_failure_separately(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.WARNING)
    session = _RecordingSession([])
    notifier = _PhotoFailingNotifier()

    def fake_render(report: object, locale: str | None = None) -> bytes:
        return b"\x89PNG\r\n\x1a\nfake"

    monkeypatch.setattr(daily_delivery, "render_daily_png", fake_render)

    _, mode, sent = await deliver_daily_chart(
        session,  # type: ignore[arg-type]
        DEVICE_ID,
        notifier,  # type: ignore[arg-type]
        day=DAY,
        tz_name="Europe/Kyiv",
        locale="en",
    )

    events = [getattr(record, "event", None) for record in caplog.records]
    assert "notifications.daily_chart_photo_failed" in events
    assert "notifications.daily_chart_render_failed" not in events
    assert mode == "text_fallback"
    assert sent is True
    assert notifier.texts
