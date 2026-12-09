import datetime
import jwt
import os
from fastapi import Header, HTTPException
from win32comext import authorization
from pydantic import BaseModel

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")

async def create_token(user_id:str, role:str)-> str:
    payload = {
        "sub": user_id,
        "role":role,
        "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)
    }

    print(payload)

    return jwt.encode(payload, os.getenv("SECRET_KEY"), os.getenv("ALGORITHM"))


class CurrentUser(BaseModel):
    user_id:str
    role:str

async def get_current_user_info(authorization:str = Header(default=None))-> CurrentUser:
    print(f"[DEBUG JWT] 收到的 Authorization 头: {authorization!r}")

    if not authorization or not authorization.startswith("Bearer"):
        raise HTTPException(401, detail="缺少或非法的 Authorization 头")

    token = authorization.split(" ")[1]
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms= [ALGORITHM])

        return CurrentUser(
            user_id = payload.get("sub") or payload.get("user_id") or "",
            role = payload.get("role","guest"))
    
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token 已过期")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="无效的Token")