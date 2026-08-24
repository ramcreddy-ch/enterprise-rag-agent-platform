"""OpenTelemetry span helpers, one span per graph stage: plan -> retrieve ->
synthesize -> verify. Disabled (no-op) unless OTEL_TRACES_ENABLED=true, so
tests and local dev never require a collector."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

_initialized = False


def init_tracing(service_name: str, otlp_endpoint: str, enabled: bool) -> None:
    global _initialized
    if _initialized or not enabled:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint}/v1/traces")
    except Exception:  # noqa: BLE001 - fall back to console exporter if OTLP deps/endpoint unavailable
        exporter = ConsoleSpanExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    _initialized = True


_tracer = trace.get_tracer("enterprise_rag")


@contextmanager
def stage_span(stage_name: str, **attributes: str | int | float | bool) -> Iterator[None]:
    """One span per LangGraph stage: query.plan / query.retrieve /
    query.synthesize / query.verify. Safe no-op if tracing was never
    initialized (get_tracer returns a NoOp tracer in that case)."""
    with _tracer.start_as_current_span(stage_name) as span:
        for key, value in attributes.items():
            span.set_attribute(key, value)
        yield
