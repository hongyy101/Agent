# 幂等键生成与校验
import hashlib
import json
import os
import psycopg

def build_idempotency_key(tool_name:str, args:dict) -> str:
    normalized = json.dumps(args, sort_keys=True, ensure_ascii=False)
    raw = f'{tool_name}:{normalized}'
    return hashlib.sha256(raw.encode()).hexdigest()

async def try_acquire(idempotency_key:str, tool_name:str, pending_ttl_seconds: int = 300) -> tuple[bool, dict | None]:
    """
    尝试抢执行权。返回 (是否抢到, 已完成缓存结果或 None)。
    抢到 → (True, None)，可以执行工具。
    没抢到 → (False, cached_result)；如果 cached_result 是 None 说明前一次还在 PENDING/FAILED。
    """
    dsn = os.getenv("POSTGRES_DSN")
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute('''
                insert into idempotency_records (idempotency_key, tool_name, result, status)
                values (%s, %s, %s, %s)
                on conflict(idempotency_key) do nothing
                returning idempotency_key
            ''',
            (idempotency_key, tool_name, None, 'PENDING'))
            newRaw = cur.fetchone()
            conn.commit()
            if newRaw is not None:
                return True, None

            cur.execute('''
                select status, result from idempotency_records where idempotency_key=%s
            ''', (idempotency_key,))
            row = cur.fetchone()
            conn.commit()

            if row is None:
                return False, None

            status, result = row[0], row[1]
            
            if status == 'COMPLETED':
                return False, result

             # PENDING / FAILED 超过 TTL 允许重新抢锁
            if status in ('PENDING', 'FAILED'):
                cur.execute(
                    """
                    update idempotency_records
                    set status='PENDING', result=null, created_at=now()
                    where idempotency_key=%s
                      and status in ('PENDING','FAILED')
                      and created_at < now() - (%s * interval '1 second')
                    returning idempotency_key
                    """,
                    (idempotency_key, pending_ttl_seconds)
                )
                if cur.fetchone() is not None:
                    conn.commit()
                    print("PENDING / FAILED 超过 TTL 允许重新抢锁")
                    return True, None

            conn.commit()
            return False, None

async def save_result(idempotency_key:str, result:dict,  status:str = "COMPLETED"):
    """执行完后写结果。status: COMPLETED / FAILED"""
    dsn = os.getenv("POSTGRES_DSN")
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute('''
                update idempotency_records set status = %s, result = %s 
                where idempotency_key = %s 
            ''',(status,
                 json.dumps(result, ensure_ascii= False), 
                 idempotency_key))
            conn.commit()