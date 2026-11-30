from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from config.auth import verify_jwt_token
from config.rate_limit import limiter
from config.schemas import ChatRequest, ChatResponse, ApprovalRequest, ApprovalInfo
from config.settings import APPROVAL_RATE_LIMIT, CHAT_RATE_LIMIT
from services.agent_service import agent_service

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


@router.post("", response_model=ChatResponse)
@limiter.limit(CHAT_RATE_LIMIT)
async def send_message(
    request: Request,
    body: ChatRequest,
    token_payload: dict = Depends(verify_jwt_token),
):
    """
    Send a message to the agent.

    If the agent needs to perform a write action, the response will have
    `type: "approval_required"` with details in `approval_info`.
    Call `/api/v1/chat/approve` to continue.
    """
    result = await agent_service.send_message(
        message=body.message,
        session_id=body.session_id,
        namespace=body.namespace,
    )
    return _to_chat_response(result)


@router.post("/stream")
@limiter.limit(CHAT_RATE_LIMIT)
async def stream_message(
    request: Request,
    body: ChatRequest,
    token_payload: dict = Depends(verify_jwt_token),
):
    """
    Send a message to the agent using Server-Sent Events (SSE).
    Returns real-time updates as the agent executes tools and reasons.

    Uses POST so the JWT stays in the Authorization header (not leaked
    in the URL) and request bodies survive Cloudflare proxying.
    """
    return _sse(agent_service.stream_message(body.message, body.session_id, body.namespace))


@router.post("/approve/stream")
@limiter.limit(APPROVAL_RATE_LIMIT)
async def stream_approval(
    request: Request,
    body: ApprovalRequest,
    token_payload: dict = Depends(verify_jwt_token),
):
    """Approve or deny a pending write action, streaming the resumed run over SSE."""
    return _sse(agent_service.stream_approval(body.session_id, body.approved))


@router.post("/{session_id}/cancel", status_code=204)
async def cancel_run(
    session_id: str,
    token_payload: dict = Depends(verify_jwt_token),
):
    """Stop the agent run currently streaming for this session, if any."""
    agent_service.cancel(session_id)


def _sse(generator) -> StreamingResponse:
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

@router.post("/approve", response_model=ChatResponse)
@limiter.limit(APPROVAL_RATE_LIMIT)
async def approve_action(
    request: Request,
    body: ApprovalRequest,
    token_payload: dict = Depends(verify_jwt_token),
):
    """
    Approve or deny a pending write action.

    Must be called after a `send_message` response with
    `type: "approval_required"`.
    """
    result = await agent_service.approve_action(
        session_id=body.session_id,
        approved=body.approved,
    )
    return _to_chat_response(result)


def _to_chat_response(result) -> ChatResponse:
    """Map an AgentResult to the ChatResponse schema."""
    approval_info = None
    if result.approval_info:
        approval_info = ApprovalInfo(
            message=result.approval_info.get("message", ""),
            actions=result.approval_info.get("actions", []),
        )

    return ChatResponse(
        session_id=result.session_id,
        type=result.type,
        content=result.content,
        approval_info=approval_info,
    )
