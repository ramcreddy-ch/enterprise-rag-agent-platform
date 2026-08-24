"""FastAPI application entrypoint.

Wires together the fake/real implementations of every dependency (search,
embeddings, LLM, cache, escalation, checkpointer, audit log) behind their
Protocol interfaces, per enterprise_rag.config settings, then compiles the
LangGraph supervisor+specialist graph once at startup.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from enterprise_rag.agents.graph import GraphDependencies, build_graph
from enterprise_rag.api.routes_escalation import router as escalation_router
from enterprise_rag.api.routes_health import router as health_router
from enterprise_rag.api.routes_ingestion import router as ingestion_router
from enterprise_rag.api.routes_query import router as query_router
from enterprise_rag.config import get_settings
from enterprise_rag.observability.tracing import init_tracing
from enterprise_rag.persistence.audit_log import InMemoryAuditLogger, PostgresAuditLogger
from enterprise_rag.persistence.checkpointer import build_checkpointer
from enterprise_rag.tools.cache import build_cache
from enterprise_rag.tools.embeddings import build_embedding_client
from enterprise_rag.tools.escalation import build_escalation_client
from enterprise_rag.tools.llm_client import build_llm_client
from enterprise_rag.tools.search_client import build_search_client

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_tracing(settings.service_name, settings.otel_exporter_otlp_endpoint, settings.otel_traces_enabled)

    search_client = build_search_client(settings)
    embedding_client = build_embedding_client(settings)
    llm_client = build_llm_client(settings)
    cache = build_cache(settings)
    escalation_client = build_escalation_client(settings)
    audit_logger = PostgresAuditLogger(settings.postgres_dsn) if settings.environment == "production" else InMemoryAuditLogger()

    use_postgres = settings.environment == "production"
    with build_checkpointer(settings.postgres_dsn, use_postgres) as checkpointer:
        deps = GraphDependencies(
            llm_client=llm_client,
            search_client=search_client,
            embedding_client=embedding_client,
            cache=cache,
            escalation_client=escalation_client,
            settings=settings,
        )
        app.state.settings = settings
        app.state.search_client = search_client
        app.state.embedding_client = embedding_client
        app.state.llm_client = llm_client
        app.state.cache = cache
        app.state.escalation_client = escalation_client
        app.state.audit_logger = audit_logger
        app.state.graph = build_graph(deps, checkpointer)
        yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise RAG Agent Platform",
        version="0.1.0",
        description="ACL-enforced, citation-grounded enterprise knowledge Q&A agent",
        lifespan=lifespan,
    )
    app.include_router(health_router)
    app.include_router(query_router)
    app.include_router(ingestion_router)
    app.include_router(escalation_router)
    return app


app = create_app()
