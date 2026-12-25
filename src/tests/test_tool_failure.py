import json
import os
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage

os.environ.setdefault("DEEPSEEK_API_KEY", "test-key")

from src.agent import nodes as nodes_module
from src.hitl import approval_service
from src.hitl import timeout_worker
from src.resilience import tool_excutor
from src.resilience.circuit_breaker import CircuitBreaker
from src.resilience.tool_excutor import ToolExecutionResult
from src.security.jwt_auth import CurrentUser


async def test_execute_tool_returns_error_result_when_mcp_server_is_down(monkeypatch):
    saved = {}

    async def fake_save(key, result, status):
        saved.update(key=key, result=result, status=status)

    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30)
    monkeypatch.setattr(tool_excutor, "save_result", fake_save)
    monkeypatch.setattr(tool_excutor, "get_breaker", lambda _: breaker)

    class BrokenTool:
        async def ainvoke(self, args):
            raise RuntimeError("user server is unavailable")

    result = await tool_excutor.execute_tool(
        tool=BrokenTool(),
        tool_name="delete_user",
        tool_args={"user_id": "u-1"},
        idempotency_key="delete:u-1",
    )

    payload = json.loads(result.content)
    assert result.is_error is True
    assert payload["code"] == "EXECUTION_FAILED"
    assert "user server is unavailable" in payload["message"]
    assert saved["status"] == "FAILED"
    assert "user server is unavailable" in saved["result"]["error"]
    assert breaker.failure_count == 1


async def test_execute_tool_records_structured_failure(monkeypatch):
    saved = {}

    async def fake_save(key, result, status):
        saved.update(key=key, result=result, status=status)

    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30)
    monkeypatch.setattr(tool_excutor, "save_result", fake_save)
    monkeypatch.setattr(tool_excutor, "get_breaker", lambda _: breaker)

    class RejectingTool:
        async def ainvoke(self, args):
            return json.dumps({
                "ok": False,
                "error": {
                    "code": "INVALID_ARGUMENT",
                    "message": "user does not exist",
                    "retryable": False,
                },
            })

    result = await tool_excutor.execute_tool(
        tool=RejectingTool(),
        tool_name="delete_user",
        tool_args={"user_id": "missing"},
        idempotency_key="delete:missing",
    )

    assert result.is_error is True
    assert json.loads(result.content)["code"] == "INVALID_ARGUMENT"
    assert saved["status"] == "FAILED"
    assert saved["result"]["error"] == "user does not exist"
    assert breaker.failure_count == 1


async def test_tools_node_marks_failed_execution_as_error_tool_message(monkeypatch):
    class AllowPolicy:
        def get_decision(self, tool_name, role):
            return "allow"

    async def fake_acquire_execution(tool_name, tool_args):
        return True, None, "delete:u-1"

    async def fake_execute_tool(tool, tool_name, tool_args, idempotency_key):
        return ToolExecutionResult(
            content=json.dumps({
                "error": True,
                "code": "EXECUTION_FAILED",
                "message": "user server is unavailable",
                "retryable": False,
            }),
            is_error=True,
        )

    monkeypatch.setattr(nodes_module, "PolicyEngine", AllowPolicy)
    monkeypatch.setattr(nodes_module, "acquire_execution", fake_acquire_execution)
    monkeypatch.setattr(nodes_module, "execute_tool", fake_execute_tool)

    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "call-1", "name": "delete_user", "args": {"user_id": "u-1"}}],
            )
        ]
    }
    config = {
        "configurable": {
            "role": "admin",
            "mcp_tools_by_name": {"delete_user": object()},
        }
    }

    result = await nodes_module.tools_node(state, config)

    tool_message = result["messages"][0]
    assert tool_message.tool_call_id == "call-1"
    assert tool_message.status == "error"
    assert json.loads(tool_message.content)["code"] == "EXECUTION_FAILED"
    assert result["pending_tool_calls"] == []


async def test_tools_node_commits_one_call_before_processing_next(monkeypatch):
    class AllowPolicy:
        def get_decision(self, tool_name, role):
            return "allow"

    async def fake_acquire_execution(tool_name, tool_args):
        return True, None, f"key:{tool_args['user_id']}"

    async def fake_execute_tool(tool, tool_name, tool_args, idempotency_key):
        return ToolExecutionResult(
            content=json.dumps({"status": "deleted", "user_id": tool_args["user_id"]})
        )

    monkeypatch.setattr(nodes_module, "PolicyEngine", AllowPolicy)
    monkeypatch.setattr(nodes_module, "acquire_execution", fake_acquire_execution)
    monkeypatch.setattr(nodes_module, "execute_tool", fake_execute_tool)

    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "call-1", "name": "delete_user", "args": {"user_id": "u-1"}},
                    {"id": "call-2", "name": "delete_user", "args": {"user_id": "u-2"}},
                ],
            )
        ]
    }
    config = {
        "configurable": {
            "role": "admin",
            "mcp_tools_by_name": {"delete_user": object()},
        }
    }

    first = await nodes_module.tools_node(state, config)
    assert first["messages"][0].tool_call_id == "call-1"
    assert [call["id"] for call in first["pending_tool_calls"]] == ["call-2"]

    state["messages"].extend(first["messages"])
    state["pending_tool_calls"] = first["pending_tool_calls"]
    second = await nodes_module.tools_node(state, config)
    assert second["messages"][0].tool_call_id == "call-2"
    assert second["pending_tool_calls"] == []


class FakeTicketRepository:
    last_instance = None
    instances = []
    created_tickets = []

    def __init__(self):
        self.updates = []
        self.instances.append(self)
        FakeTicketRepository.last_instance = self

    async def get_ticket_by_id(self, ticket_id):
        return SimpleNamespace(id=ticket_id, status="PENDING", requester="user-1")

    async def update_ticket_status(self, ticket_id, status, execution_result=None, expected_status="PENDING"):
        self.updates.append({
            "ticket_id": ticket_id,
            "status": status,
            "execution_result": execution_result,
            "expected_status": expected_status,
        })
        return True

    async def create_ticket(self, ticket):
        self.created_tickets.append(ticket)
        return 2


class FakeAuditRepository:
    logs = []

    async def insert_agent_audit_log(self, log):
        self.logs.append(log)


def make_request():
    state = SimpleNamespace(graph_instance=object(), mcp_tools=[], mcp_tools_by_name={})
    return SimpleNamespace(app=SimpleNamespace(state=state))


@pytest.mark.parametrize(
    ("tool_status", "expected_status", "expected_result_status"),
    [
        ("error", "EXECUTION_FAILED", "execution_failed"),
        ("success", "COMPLETED", "completed"),
    ],
)
async def test_process_approval_uses_real_tool_outcome(
    monkeypatch,
    tool_status,
    expected_status,
    expected_result_status,
):
    FakeTicketRepository.last_instance = None
    FakeTicketRepository.instances = []
    FakeTicketRepository.created_tickets = []
    FakeAuditRepository.logs = []
    interrupts = [
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-1"},
            "tool_call_id": "call-1",
        },
        None,
    ]

    async def fake_get_interrupt_into(graph_instance, config):
        return interrupts.pop(0) if interrupts else None

    async def fake_resume_graph(graph_instance, config, decision):
        if tool_status == "error":
            content = json.dumps({
                "error": True,
                "code": "EXECUTION_FAILED",
                "message": "user server is unavailable",
                "retryable": False,
            })
            reply = "用户服务不可用，操作执行失败。"
        else:
            content = json.dumps({"status": "deleted", "user_id": "u-1"})
            reply = "用户已删除。"
        return {
            "messages": [
                ToolMessage(content=content, tool_call_id="call-1", status=tool_status),
                AIMessage(content=reply),
            ]
        }

    monkeypatch.setattr(approval_service, "ApprovalTicketRepository", FakeTicketRepository)
    monkeypatch.setattr(approval_service, "AgentAuditLogRespository", FakeAuditRepository)
    monkeypatch.setattr(approval_service, "get_interrupt_into", fake_get_interrupt_into)
    monkeypatch.setattr(approval_service, "resume_graph", fake_resume_graph)

    response = await approval_service.process_approval_core(
        request=make_request(),
        decision="APPROVED",
        thread_id="thread-1",
        user=CurrentUser(user_id="admin-1", role="admin"),
        ticket_id=1,
    )

    updates = FakeTicketRepository.last_instance.updates
    assert response["status"] == expected_result_status
    assert updates[0]["status"] == "EXECUTING"
    assert updates[0]["expected_status"] == "PENDING"
    assert updates[-1]["status"] == expected_status
    assert updates[-1]["expected_status"] == "EXECUTING"
    if tool_status == "error":
        assert response["error"]["code"] == "EXECUTION_FAILED"
        assert "user server is unavailable" in response["error"]["message"]
        assert updates[-1]["execution_result"]["message"] == "user server is unavailable"
    else:
        assert response["reply"] == "用户已删除。"


async def test_approval_chain_exposes_next_ticket_and_keeps_original_requester(monkeypatch):
    FakeTicketRepository.last_instance = None
    FakeTicketRepository.instances = []
    FakeTicketRepository.created_tickets = []
    FakeAuditRepository.logs = []
    interrupts = iter([
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-1"},
            "tool_call_id": "call-1",
        },
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-2"},
            "tool_call_id": "call-2",
        },
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-2"},
            "tool_call_id": "call-2",
        },
        None,
    ])
    resume_count = 0

    async def fake_get_interrupt_into(graph_instance, config):
        return next(interrupts)

    async def fake_resume_graph(graph_instance, config, decision):
        nonlocal resume_count
        resume_count += 1
        if resume_count == 1:
            return {
                "messages": [
                    ToolMessage(
                        content=json.dumps({"status": "deleted", "user_id": "u-1"}),
                        tool_call_id="call-1",
                        status="success",
                    )
                ]
            }
        return {
            "messages": [
                ToolMessage(
                    content=json.dumps({"status": "deleted", "user_id": "u-1"}),
                    tool_call_id="call-1",
                    status="success",
                ),
                ToolMessage(
                    content=json.dumps({"status": "deleted", "user_id": "u-2"}),
                    tool_call_id="call-2",
                    status="success",
                ),
                AIMessage(content="两个用户都已删除。"),
            ]
        }

    monkeypatch.setattr(approval_service, "ApprovalTicketRepository", FakeTicketRepository)
    monkeypatch.setattr(approval_service, "AgentAuditLogRespository", FakeAuditRepository)
    monkeypatch.setattr(approval_service, "get_interrupt_into", fake_get_interrupt_into)
    monkeypatch.setattr(approval_service, "resume_graph", fake_resume_graph)

    admin = CurrentUser(user_id="admin-1", role="admin")
    first_response = await approval_service.process_approval_core(
        request=make_request(),
        decision="APPROVED",
        thread_id="thread-1",
        user=admin,
        ticket_id=1,
    )
    second_response = await approval_service.process_approval_core(
        request=make_request(),
        decision="APPROVED",
        thread_id="thread-1",
        user=admin,
        ticket_id=2,
    )

    updates = [update for repo in FakeTicketRepository.instances for update in repo.updates]
    ticket_one_updates = [update for update in updates if update["ticket_id"] == 1]
    ticket_two_updates = [update for update in updates if update["ticket_id"] == 2]
    assert first_response["status"] == "interrupted"
    assert first_response["ticket_id"] == 2
    assert ticket_one_updates[-1]["status"] == "COMPLETED"
    assert ticket_one_updates[-1]["execution_result"] == {
        "reply": "",
        "next_ticket_id": 2,
    }
    assert FakeTicketRepository.created_tickets[0].requester == "user-1"
    assert FakeTicketRepository.created_tickets[0].tool_call_id == "call-2"
    assert second_response["status"] == "completed"
    assert second_response["reply"] == "两个用户都已删除。"
    assert ticket_two_updates[-1]["status"] == "COMPLETED"
    assert ticket_two_updates[-1]["execution_result"]["next_ticket_id"] is None


async def test_rejected_ticket_is_finalized_after_next_ticket_is_created(monkeypatch):
    FakeTicketRepository.last_instance = None
    FakeTicketRepository.instances = []
    FakeTicketRepository.created_tickets = []
    FakeAuditRepository.logs = []
    interrupts = iter([
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-1"},
            "tool_call_id": "call-1",
        },
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-2"},
            "tool_call_id": "call-2",
        },
    ])

    async def fake_get_interrupt_into(graph_instance, config):
        return next(interrupts)

    async def fake_resume_graph(graph_instance, config, decision):
        return {"messages": [AIMessage(content="等待下一步处理。")]}

    monkeypatch.setattr(approval_service, "ApprovalTicketRepository", FakeTicketRepository)
    monkeypatch.setattr(approval_service, "AgentAuditLogRespository", FakeAuditRepository)
    monkeypatch.setattr(approval_service, "get_interrupt_into", fake_get_interrupt_into)
    monkeypatch.setattr(approval_service, "resume_graph", fake_resume_graph)

    response = await approval_service.process_approval_core(
        request=make_request(),
        decision="REJECTED",
        thread_id="thread-1",
        user=CurrentUser(user_id="admin-1", role="admin"),
        ticket_id=1,
    )

    updates = [update for repo in FakeTicketRepository.instances for update in repo.updates]
    assert response["status"] == "interrupted"
    assert response["ticket_id"] == 2
    assert updates[0]["status"] == "REJECTING"
    assert updates[-1]["status"] == "REJECTED"
    assert updates[-1]["expected_status"] == "REJECTING"
    assert updates[-1]["execution_result"]["next_ticket_id"] == 2


async def test_timeout_worker_creates_next_ticket(monkeypatch):
    class FakeTimeoutRepository(FakeTicketRepository):
        async def mark_ticket_timeout(self, ticket_id):
            self.updates.append({
                "ticket_id": ticket_id,
                "status": "TIMEOUT_PENDING",
                "execution_result": None,
                "expected_status": "PENDING",
            })
            return True

    interrupts = iter([
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-2"},
            "tool_call_id": "call-2",
        },
        {
            "type": "approval_required",
            "tool_name": "delete_user",
            "tool_args": {"user_id": "u-3"},
            "tool_call_id": "call-3",
        },
    ])

    async def fake_get_interrupt_into(graph_instance, config):
        return next(interrupts)

    async def fake_resume_graph(graph_instance, decision, config):
        return {"messages": []}

    monkeypatch.setattr(timeout_worker, "get_interrupt_into", fake_get_interrupt_into)
    monkeypatch.setattr(timeout_worker, "resume_graph", fake_resume_graph)

    repository = FakeTimeoutRepository()
    ticket = SimpleNamespace(
        id=1,
        thread_id="thread-1",
        tool_name="delete_user",
        tool_call_id="call-1",
        requester="user-1",
    )
    await timeout_worker.process_timed_out_ticket(
        graph_instance=object(),
        repository=repository,
        log=FakeAuditRepository(),
        ticket=ticket,
        mcp_tools=[],
        mcp_tools_by_name={},
    )

    assert repository.updates[-1]["status"] == "TIMEOUT"
    assert repository.updates[-1]["execution_result"]["next_ticket_id"] == 2
    assert FakeTicketRepository.created_tickets[-1].requester == "user-1"
    assert FakeTicketRepository.created_tickets[-1].tool_call_id == "call-3"
