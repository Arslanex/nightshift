from datetime import datetime, timezone

from app.lib.windows import ClockError, Degraded, LabelError, SinkError, WindowEngine, WindowRequest
from app.lib.windows.testing import FixedClock

AT = datetime(2020, 1, 1, tzinfo=timezone.utc)


class BoomClock:
    def now(self):
        raise ClockError("saat")


class BoomLabel:
    def caption(self, seconds: int) -> str:
        raise LabelError("etiket")


class BoomSink:
    def tick(self, label: str) -> None:
        raise SinkError("ilerleme")


def test_evaluate_allows_within_limit():
    got = WindowEngine(FixedClock(AT)).evaluate(WindowRequest(seconds=10, limit=20))
    assert got.allowed and got.as_of == AT and got.degraded == []


def test_evaluate_rejects_over_limit():
    got = WindowEngine(FixedClock(AT)).evaluate(WindowRequest(seconds=30, limit=20))
    assert not got.allowed


def test_clock_error_propagates():
    try:
        WindowEngine(BoomClock()).evaluate(WindowRequest(seconds=1, limit=10))
    except ClockError:
        return
    raise AssertionError("ClockError bekleniyordu")


def test_label_error_is_degraded():
    got = WindowEngine(FixedClock(AT)).evaluate(WindowRequest(seconds=1, limit=10), labels=BoomLabel())
    assert got.allowed
    assert got.degraded == [Degraded(step="caption", error="LabelError")]


def test_progress_sink_error_is_swallowed():
    got = WindowEngine(FixedClock(AT)).evaluate(WindowRequest(seconds=1, limit=10), sink=BoomSink())
    assert got.allowed and got.degraded == []
