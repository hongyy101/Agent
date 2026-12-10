import os
from src.repository.dto.approval_ticket_create import ApprovalTicketCreate
from src.repository.dto.approval_ticket_response import ApprovalTicketResponse
import psycopg
import json

class ApprovalTicketRepository:
    def __init__(self):
        self.dsn = os.getenv("POSTGRES_DSN")

    async def create_ticket(self, ticket: ApprovalTicketCreate):
        with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                        insert into approval_tickets
                            (thread_id, tool_name, tool_call_id, tool_args, requester, status)
                        values
                            (%s, %s, %s, %s, %s, %s)
                    ''',
                    (ticket.thread_id, ticket.tool_name, ticket.tool_call_id, ticket.tool_args, ticket.requester, ticket.status)
                )
                conn.commit()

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
                    updated_at = t[8]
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
                                    updated_at = result[8])

    async def update_ticket(self, ticket_id:int, status:str):
         with psycopg.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute('''
                    update approval_tickets set status = %s, updated_at = now() where id = %s
                ''',
                (status, ticket_id))
                conn.commit()