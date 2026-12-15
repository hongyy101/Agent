# 审批记录读写 Postgres
import os
import psycopg
import json

from src.hitl.schemas import AgentAuditLogCreate, AgentAuditLogResponse, ApprovalTicketCreate, ApprovalTicketResponse

class AgentAuditLogRespository:
    def __init__(self):
        self.dsn = os.getenv("POSTGRES_DSN")

    async def insert_agent_audit_log(self,log:AgentAuditLogCreate):
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        insert into agent_audit_log
                            (thread_id, operator, role, tool_name, tool_call_id, decision, tool_args)
                        values (%s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        log.thread_id,
                        log.operator,
                        log.role,
                        log.tool_name,
                        log.tool_call_id,
                        log.decision,
                        json.dumps(log.tool_args, ensure_ascii=False) if log.tool_args is not None else None
                    )
                )
                conn.commit()

    async def get_recent_logs(self, limit: int=10)-> list[AgentAuditLogResponse]:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    select * from agent_audit_log order by created_at desc limit %s
                """,
                (limit,))

                rows = cur.fetchall()

        results = []
        for row in rows:
            results.append(AgentAuditLogResponse(
                id=row[0], thread_id=row[1], operator=row[2], role=row[3],
                tool_name=row[4], tool_call_id=row[5], decision=row[6],
                tool_args=row[7] if row[7] else None, created_at=row[8]
            ))  

        return results


class ApprovalTicketRepository:
    def __init__(self):
        self.dsn = os.getenv("POSTGRES_DSN")

    async def create_ticket(self, ticket: ApprovalTicketCreate)-> int:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        insert into approval_tickets
                            (thread_id, tool_name, tool_call_id, tool_args, requester, status, expires_at)
                        values
                            (%s, %s, %s, %s, %s, %s, %s)
                        returning id
                    ''',
                    (ticket.thread_id, ticket.tool_name, ticket.tool_call_id, ticket.tool_args, ticket.requester, ticket.status, ticket.expires_at)
                )
                result = cur.fetchone()
                ticket_id = result[0] if result else None
                conn.commit()           
                return ticket_id

    async def get_pending_tickets(self)->list[ApprovalTicketResponse]:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        select * from approval_tickets where status = 'PENDING'
                        order by created_at desc
                    '''
                )
                rows = cur.fetchall()
                return [ApprovalTicketResponse(
                    id = t[0],
                    thread_id = t[1],
                    tool_name = t[2],
                    tool_call_id = t[3],
                    tool_args = json.dumps(t[4],ensure_ascii = False),
                    requester = t[5],
                    status = t[6],
                    created_at = t[7],
                    updated_at = t[8],
                    expires_at = t[9],
                    timeout_reason = t[10]
                ) for t in rows]

    async def get_expired_tickets(self)->list[ApprovalTicketResponse]:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        select * from approval_tickets where status = 'PENDING' and expires_at < now()
                        order by created_at desc
                    '''
                )
                rows = cur.fetchall()
                return [ApprovalTicketResponse(
                    id = t[0],
                    thread_id = t[1],
                    tool_name = t[2],
                    tool_call_id = t[3],
                    tool_args = json.dumps(t[4],ensure_ascii = False),
                    requester = t[5],
                    status = t[6],
                    created_at = t[7],
                    updated_at = t[8],
                    expires_at = t[9],
                    timeout_reason = t[10]
                ) for t in rows]

    async def get_ticket_by_id(self, ticket_id: int)-> ApprovalTicketResponse:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    select * from approval_tickets where id = %s
                ''',
                (ticket_id,)
                )
                result = cur.fetchone()
                return ApprovalTicketResponse(id = result[0],
                                    thread_id = result[1],
                                    tool_name = result[2],
                                    tool_call_id = result[3],
                                    tool_args = json.dumps(result[4],ensure_ascii = False),
                                    requester = result[5],
                                    status = result[6],
                                    created_at = result[7],
                                    updated_at = result[8],
                                    expires_at = result[9],
                                    timeout_reason = result[10])

    async def update_ticket(self, ticket_id:int, status:str) -> bool:
         with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    update approval_tickets 
                    set status = %s, 
                        updated_at = now() 
                    where id = %s and status = 'PENDING'
                    returning id
                ''',
                (status, ticket_id))
                row = cur.fetchone()
                conn.commit()
                return row is not None

    async def mark_ticket_timeout(self, ticket_id:int) -> bool:
            with psycopg.connect(self.dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute('''
                        update approval_tickets 
                        set status = 'TIMEOUT', 
                            timeout_reason = 'TIMEOUT', 
                            updated_at = now() 
                        where id = %s and status = 'PENDING'
                        returning id
                    ''',
                    (ticket_id,))
                    row = cur.fetchone()
                    conn.commit()
                    return row is not None