import uuid

from app.anomaly_detection.model import IsolationForestDetector
from app.chaos import service as chaos_service
from app.config import settings

FIELDS = ("cpu_percent", "memory_percent", "error_rate", "api_latency_ms")


def test_warmup_rows_are_healthy_with_margin():
    detector = IsolationForestDetector.load()
    score, _ = detector.score(*(chaos_service._HEALTHY_VALUES[f] for f in FIELDS))
    assert score - settings.ANOMALY_THRESHOLD >= 0.04


def test_drive_stream_ingests_healthy_warmup_before_burst(monkeypatch):
    cpu_values = []

    class FakeService:
        def __init__(self, db):
            pass

        def ingest(self, **kwargs):
            cpu_values.append(kwargs["cpu_percent"])

    class FakeDb:
        def close(self):
            pass

    monkeypatch.setattr(chaos_service, "SessionLocal", lambda: FakeDb())
    monkeypatch.setattr(chaos_service, "MetricSnapshotService", FakeService)
    chaos_service._drive_stream("high-error-rate", uuid.uuid4())
    warmup = cpu_values[: chaos_service._WARMUP_COUNT]
    burst = cpu_values[chaos_service._WARMUP_COUNT :]
    assert warmup == [38.0] * chaos_service._WARMUP_COUNT
    assert len(burst) == chaos_service._SNAPSHOT_COUNT
    assert all(v == 70.0 for v in burst)
