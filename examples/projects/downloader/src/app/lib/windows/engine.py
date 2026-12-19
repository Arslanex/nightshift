from .ports import Clock, ClockError, LabelError, LabelPort, ProgressSink, SinkError
from .types import Degraded, Window, WindowRequest


class WindowEngine:
    """Cephe: tek orkestratör. Durumsuz; saat kurucudan, ilerleme argümandan."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock

    def evaluate(self, request: WindowRequest, sink: ProgressSink | None = None,
                 labels: LabelPort | None = None) -> Window:
        if sink is not None:
            try:
                sink.tick("window")
            except SinkError:
                pass
        try:
            as_of = self.clock.now()
        except ClockError:
            raise
        degraded: list[Degraded] = []
        if labels is not None:
            try:
                labels.caption(request.seconds)
            except LabelError as exc:
                degraded.append(Degraded(step="caption", error=type(exc).__name__))
        return Window(allowed=request.seconds <= request.limit, as_of=as_of, degraded=degraded)
