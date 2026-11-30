from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.graph import _close_dangling_tool_calls, extract_text, extract_thoughts
from services.agent_service import AgentService


def _ai(text="", thought="", tool_calls=None):
    content = []
    if thought:
        content.append({"type": "thinking", "thinking": thought})
    if text:
        content.append({"type": "text", "text": text})
    return AIMessage(content=content, tool_calls=tool_calls or [])


def _history(messages, next_nodes=()):
    service = AgentService()
    service._graph = SimpleNamespace(
        get_state=lambda config: SimpleNamespace(values={"messages": messages}, next=next_nodes)
    )
    with patch("services.agent_service.session_service") as sessions:
        sessions.get_session.return_value = SimpleNamespace(thread_id="t")
        return service.get_session_history("s")


def test_extractors_split_thoughts_from_text():
    content = _ai(text="answer", thought="pondering").content
    assert extract_text(content) == "answer"
    assert extract_thoughts(content) == "pondering"
    assert extract_thoughts("plain") == ""


def test_history_attaches_steps_and_approval_status():
    restart = {"id": "w1", "name": "restart_deployment", "args": {"deployment_name": "api"}}
    scale = {"id": "w2", "name": "scale_deployment", "args": {"replicas": 0}}
    history = _history([
        HumanMessage("why is api down"),
        _ai(thought="check pods", tool_calls=[{"id": "r1", "name": "list_resources", "args": {}}]),
        ToolMessage("pod api crashloop", tool_call_id="r1"),
        _ai(tool_calls=[restart]),
        ToolMessage("restarted", tool_call_id="w1", name="restart_deployment"),
        _ai(text="Restarted api."),
        HumanMessage("scale it down"),
        _ai(tool_calls=[scale]),
        ToolMessage("Action 'scale_deployment' was DENIED by the operator.", tool_call_id="w2"),
        _ai(text="OK, left it."),
        HumanMessage("scale again"),
        _ai(tool_calls=[{**scale, "id": "w3"}]),
    ], next_nodes=("approval_gate",))

    roles = [(h["role"], h.get("approval_status", "-")) for h in history]
    assert roles == [
        ("human", "-"), ("agent", "approved"), ("agent", "-"),
        ("human", "-"), ("agent", "denied"), ("agent", "-"),
        ("human", "-"), ("agent", None),
    ]
    first_steps = history[1]["steps"]
    assert first_steps[0] == {"step": "thinking", "content": "check pods"}
    assert first_steps[2]["tool"] == "list_resources"
    assert history[2]["steps"][0]["tool"] == "restart_deployment"


def test_history_marks_stopped_runs_and_unanswered_approvals():
    history = _history([
        HumanMessage("restart api"),
        _ai(tool_calls=[{"id": "w1", "name": "restart_deployment", "args": {}}]),
        HumanMessage("never mind, list pods"),
        _ai(tool_calls=[{"id": "r1", "name": "list_resources", "args": {}}]),
    ])
    assert history[1]["approval_status"] == "cancelled"
    assert history[-1]["content"] == "_Stopped._"


def test_dangling_tool_calls_get_closed():
    msgs = [_ai(tool_calls=[{"id": "x", "name": "restart_deployment", "args": {}}]), HumanMessage("hi")]
    closed = _close_dangling_tool_calls(msgs)
    assert isinstance(closed[1], ToolMessage) and closed[1].tool_call_id == "x"
    assert closed[2] is msgs[1]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
