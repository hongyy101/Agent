from langgraph.graph import StateGraph
import os
from src.hitl.approval_store import ApprovalTicketRepository, AgentAuditLogRespository, AgentAuditLogCreate
from src.hitl.interrupt_handler import get_interrupt_into,resume_graph
import asyncio

async def scan_and_timeout_tickets(graph_instance: StateGraph,mcp_tools:list, mcp_tools_by_name:dict):
    repository = ApprovalTicketRepository()
    log = AgentAuditLogRespository()


    print(f"刷新时长： {os.getenv("SCAN_TIME")}")
    while True:

        await asyncio.sleep(int(os.getenv("SCAN_TIME")))
        try:
            expired_tickets = await repository.get_expired_tickets()

            print(f"expired_tickets {len(expired_tickets)}")

            for t in expired_tickets:

                print(f"[TIMEOUT WORKER] 发现过期工单 #{t.id} ({t.tool_name})，正在自动熔断...")
                updated = await repository.mark_ticket_timeout(t.id)  
                if not updated:
                    print(f"[TIMEOUT WORKER] 工单 #{t.id} 已被其他人处理，跳过")
                    continue

                config = {
                    "configurable" : {
                        "thread_id": t.thread_id, 
                        "role": "SYSTEM",
                        "mcp_tools":mcp_tools,
                        "mcp_tools_by_name": mcp_tools_by_name                   
                    }
                }

                interrupt_into = await get_interrupt_into(graph_instance, config)
                if interrupt_into:
                    await resume_graph(graph_instance, "REJECTED", config)

                    await log.insert_agent_audit_log(
                        AgentAuditLogCreate(
                            thread_id=t.thread_id,
                            operator="SYSTEM_TIMEOUT",
                            role="SYSTEM",
                            tool_name=t.tool_name,
                            tool_call_id=t.tool_call_id,
                            decision="REJECTED",
                            tool_args=interrupt_into.get("tool_args")
                        )
                    )

        except Exception as e:
            print(f"[TIMEOUT WORKER] 扫描出错: {e}")
    
        