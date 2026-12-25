from langgraph.graph import StateGraph
import os
from src.hitl.approval_store import ApprovalTicketRepository, AgentAuditLogRespository, AgentAuditLogCreate,ApprovalTicketResponse
from src.hitl.interrupt_handler import get_interrupt_into,resume_graph
from src.hitl.schemas import ApprovalTicketCreate
import asyncio
import json
from datetime import datetime, timedelta, timezone
from src.observability.langfuse_client import observe_span

async def process_timed_out_ticket(
    graph_instance,
    repository: ApprovalTicketRepository,
    log: AgentAuditLogRespository,
    ticket: ApprovalTicketResponse,
    mcp_tools: list,
    mcp_tools_by_name: dict,
):
    with observe_span(name="process_timed_out_ticket", input={"ticket": ticket}) as span:
        updated = await repository.mark_ticket_timeout(ticket.id)
        if not updated:
            span.update(name="TIMEOUT WORKER", output=f"工单 #{ticket.id} 已被其他人处理，跳过")
            print(f"[TIMEOUT WORKER] 工单 #{ticket.id} 已被其他人处理，跳过")
            return

        config = {
            "configurable": {
                "thread_id": ticket.thread_id,
                "role": "SYSTEM",
                "mcp_tools": mcp_tools,
                "mcp_tools_by_name": mcp_tools_by_name,
            }
        }

        interrupt_into = await get_interrupt_into(graph_instance, config)
        if not interrupt_into:
            await repository.update_ticket_status(
                ticket.id,
                "TIMEOUT",
                {"next_ticket_id": None},
                expected_status="TIMEOUT_PENDING",
            )
            span.update(name="TIMEOUT WORKER", output=f"获取不到工单 #{ticket.id} 挂起的信息，跳过")
            return

        try:
            audilog = AgentAuditLogCreate(
                                thread_id=ticket.thread_id,
                                operator="SYSTEM_TIMEOUT",
                                role="SYSTEM",
                                tool_name=ticket.tool_name,
                                tool_call_id=ticket.tool_call_id,
                                decision="REJECTED",
                                tool_args=interrupt_into.get("tool_args"),
                                trace_id=ticket.trace_id,
                                latency_ms= int((datetime.now(timezone.utc) - ticket.created_at).total_seconds() * 1000)
                            )
            await log.insert_agent_audit_log(audilog)
            span.update(name="TIMEOUT WORKER", input={"audit log":audilog}, output=f"记录Audit Log")
        except Exception as exc:
            print(f"[TIMEOUT WORKER] 审计日志写入失败: {exc}")

        try:
            await resume_graph(graph_instance, "REJECTED", config)
            span.update(name="TIMEOUT WORKER", output=f"resume_graph the current graph")
        except Exception as exc:
            await repository.update_ticket_status(
                ticket.id,
                "TIMEOUT",
                {"next_ticket_id": None, "error": str(exc)},
                expected_status="TIMEOUT_PENDING",
            )
            return

        next_interrupt_into = await get_interrupt_into(graph_instance, config)
        next_ticket_id = None
        if next_interrupt_into:
            next_ticket = ApprovalTicketCreate(
                thread_id=ticket.thread_id,
                tool_args=json.dumps(next_interrupt_into.get("tool_args"), ensure_ascii=False),
                tool_name=next_interrupt_into.get("tool_name"),
                tool_call_id=next_interrupt_into.get("tool_call_id"),
                requester=ticket.requester,
                status="PENDING",
                expires_at=datetime.now() + timedelta(minutes=5),
                trace_id=ticket.trace_id
            )
            next_ticket_id = await repository.create_ticket(next_ticket)
            span.update(name="TIMEOUT WORKER", input={"next_interrupt_into":next_interrupt_into}, output={"creat a new ticket": next_ticket})

        await repository.update_ticket_status(
            ticket.id,
            "TIMEOUT",
            {"next_ticket_id": next_ticket_id},
            expected_status="TIMEOUT_PENDING",
        )
        span.update(name="TIMEOUT WORKER", input={"ticket": ticket}, output={"update_ticket_status":"TIMEOUT"})

async def scan_and_timeout_tickets(graph_instance: StateGraph,mcp_tools:list, mcp_tools_by_name:dict):
    repository = ApprovalTicketRepository()
    log = AgentAuditLogRespository()

    while True:

        await asyncio.sleep(int(os.getenv("SCAN_TIME")))
        try:
            expired_tickets = await repository.get_expired_tickets()

            print(f"expired_tickets {len(expired_tickets)}")

            for t in expired_tickets:

                print(f"[TIMEOUT WORKER] 发现过期工单 #{t.id} ({t.tool_name})，正在自动熔断...")
                await process_timed_out_ticket(
                    graph_instance,
                    repository,
                    log,
                    t,
                    mcp_tools,
                    mcp_tools_by_name,
                )

        except Exception as e:
            print(f"[TIMEOUT WORKER] 扫描出错: {e}")
    

