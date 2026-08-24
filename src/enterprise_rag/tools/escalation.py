"""Human-escalation / ticketing tool.

Triggered on low retrieval confidence, out-of-corpus-scope questions, or
sensitivity-flagged topics (e.g. legal advice, active HR grievance,
security incident). Escalation payloads intentionally exclude the raw
chunk text of sensitive documents; the human reviewer gets the query,
reason, and citations metadata only, minimizing further exposure.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel
from tenacity import retry, stop_after_attempt, wait_exponential

from enterprise_rag.config import Settings

EscalationReason = Literal["low_confidence", "out_of_scope", "sensitive_topic", "groundedness_failure"]


class EscalationRequest(BaseModel):
    user_id: str
    query_text: str
    reason: EscalationReason
    conversation_id: str
    candidate_answer: str | None = None
    retrieval_confidence: float | None = None


@dataclass
class EscalationTicket:
    ticket_id: str
    status: str
    queue: str
    request: EscalationRequest = field(repr=False)


class EscalationClient(Protocol):
    def create_ticket(self, request: EscalationRequest) -> EscalationTicket: ...


class FakeEscalationClient:
    """In-memory ticket queue for tests/dev; records every ticket for
    assertions."""

    def __init__(self, queue: str = "rag-human-review") -> None:
        self.queue = queue
        self.tickets: list[EscalationTicket] = []

    def create_ticket(self, request: EscalationRequest) -> EscalationTicket:
        ticket = EscalationTicket(
            ticket_id=f"ESC-{uuid.uuid4().hex[:10]}",
            status="open",
            queue=self.queue,
            request=request,
        )
        self.tickets.append(ticket)
        return ticket


class HttpEscalationClient:
    """Calls a real ticketing webhook (e.g. ServiceNow/Jira integration
    endpoint). Not exercised in unit tests."""

    def __init__(self, webhook_url: str, queue: str) -> None:
        self.webhook_url = webhook_url
        self.queue = queue

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=0.5, max=4))
    def create_ticket(self, request: EscalationRequest) -> EscalationTicket:
        import httpx

        resp = httpx.post(
            self.webhook_url,
            json={"queue": self.queue, **request.model_dump()},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return EscalationTicket(ticket_id=data["ticket_id"], status=data.get("status", "open"), queue=self.queue, request=request)


def build_escalation_client(settings: Settings) -> EscalationClient:
    if settings.environment == "production":
        return HttpEscalationClient(settings.escalation_webhook_url, settings.escalation_queue)
    return FakeEscalationClient(settings.escalation_queue)
