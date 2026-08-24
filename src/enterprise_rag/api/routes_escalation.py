"""GET /v1/escalations: operational visibility into pending human-review
tickets. Backed by whatever EscalationClient the app was configured with;
in production that is an external ticketing system and this endpoint
degrades to a 501 pointer at the real queue, since the app itself does not
own that state."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from enterprise_rag.api.schemas import EscalationOut
from enterprise_rag.tools.escalation import FakeEscalationClient

router = APIRouter(prefix="/v1", tags=["escalation"])


@router.get("/escalations", response_model=list[EscalationOut])
def list_escalations(request: Request) -> list[EscalationOut]:
    client = request.app.state.escalation_client
    if not isinstance(client, FakeEscalationClient):
        raise HTTPException(
            status_code=501,
            detail=f"Escalations are tracked in the external ticketing queue '{client.queue}'; not readable from this API.",
        )
    return [
        EscalationOut(
            ticket_id=t.ticket_id,
            status=t.status,
            reason=t.request.reason,
            user_id=t.request.user_id,
            query_text=t.request.query_text,
        )
        for t in client.tickets
    ]
