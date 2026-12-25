# 审批记录读写 Postgres
import os
import psycopg
import json

from src.hitl.schemas import AgentAuditLogCreate, AgentAuditLogResponse, ApprovalTicketCreate, ApprovalTicketResponse


def _ticket_from_row(row) -> ApprovalTicketResponse:
    tool_args = row[4] if isinstance(row[4], str) else json.dumps(row[4], ensure_ascii=False)
    return ApprovalTicketResponse(
        id=row[0],
        thread_id=row[1],
        tool_name=row[2],
        tool_call_id=row[3],
        tool_args=tool_args,
        requester=row[5],
        status=row[6],
        trace_id=row[7],
        execution_result=row[8],
        timeout_reason=row[9],
        created_at=row[10],
        updated_at=row[11],
        expires_at=row[12]
    )


class AgentAuditLogRespository:
    def __init__(self):
        self.dsn = os.getenv("POSTGRES_DSN")

    async def insert_agent_audit_log(self,log:AgentAuditLogCreate):
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        insert into agent_audit_log
                            (thread_id, operator, role, tool_name, tool_call_id, decision, tool_args, latency_ms, trace_id)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ''',
                    (
                        log.thread_id,
                        log.operator,
                        log.role,
                        log.tool_name,
                        log.tool_call_id,
                        log.decision,
                        json.dumps(log.tool_args, ensure_ascii=False) if log.tool_args is not None else None,
                        log.latency_ms,
                        log.trace_id
                    )
                )
                conn.commit()

    async def get_recent_logs(self, 
                            thread_id: str | None = None,
                            tool_name:str | None = None,
                            decision: str | None = None,
                            operator:str | None = None,
                            limit: int=10)-> list[AgentAuditLogResponse]:

        conditions=[]
        params=[]

        if thread_id:
            conditions.append("thread_id=%s")
            params.append(thread_id)
        
        if tool_name:
            conditions.append("tool_name=%s")
            params.append(tool_name)

        if decision:
            conditions.append("decision=%s")
            params.append(decision)

        if operator:
            conditions.append("operator=%s")
            params.append(operator)

        whese_clause = f"where { ' and '.join(conditions) }" if conditions else ""
        sql = f"""
                select * from agent_audit_log
                {whese_clause}
                order by created_at desc limit %s
            """
        params.append(limit)

        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                rows = cur.fetchall()

        results = []
        for row in rows:
            results.append(AgentAuditLogResponse(
                id=row[0], thread_id=row[1], operator=row[2], role=row[3],
                tool_name=row[4], tool_call_id=row[5], decision=row[6],
                tool_args=row[7] if row[7] else None, created_at=row[8],
                latency_ms=row[9], trace_id=row[10]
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
                            (thread_id, tool_name, tool_call_id, tool_args, requester, status, trace_id, expires_at)
                        values
                            (%s, %s, %s, %s, %s, %s, %s, %s)
                        returning id
                    ''',
                    (ticket.thread_id, ticket.tool_name, ticket.tool_call_id, ticket.tool_args, ticket.requester, ticket.status, ticket.trace_id, ticket.expires_at)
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
                return [_ticket_from_row(t) for t in rows]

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
                return [_ticket_from_row(t) for t in rows]

    async def get_ticket_by_id(self, ticket_id: int)-> ApprovalTicketResponse:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    select * from approval_tickets where id = %s
                ''',
                (ticket_id,)
                )
                result = cur.fetchone()
                return _ticket_from_row(result) if result else None

    async def update_ticket_status(
        self,
        ticket_id: int,
        status: str,
        execution_result: dict | None = None,
        expected_status: str = "PENDING",
    ) -> bool:
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    update approval_tickets 
                    set status = %s, 
                        execution_result = %s,
                        updated_at = now() 
                    where id = %s and status = %s
                    returning id
                ''',
                (
                    status,
                    json.dumps(execution_result, ensure_ascii=False) if execution_result is not None else None,
                    ticket_id,
                    expected_status,
                ))
                row = cur.fetchone()
                conn.commit()
                return row is not None

    async def mark_ticket_timeout(self, ticket_id:int) -> bool:
            with psycopg.connect(self.dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute('''
                        update approval_tickets 
                        set status = 'TIMEOUT_PENDING',
                            timeout_reason = 'TIMEOUT', 
                            updated_at = now() 
                        where id = %s and status = 'PENDING'
                        returning id
                    ''',
                    (ticket_id,))
                    row = cur.fetchone()
                    conn.commit()
                    return row is not None
