import os
from src.repository.dto.agent_audit_log_create import AgentAuditLogCreate
from src.repository.dto.agent_audit_log_response import AgentAuditLogResponse
import psycopg
import json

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

    def get_recent_logs(self, limit: int=10)-> list[AgentAuditLogResponse]:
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