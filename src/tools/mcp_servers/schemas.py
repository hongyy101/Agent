from pydantic import BaseModel,Field, ConfigDict
from enum import Enum

class ErrorCode(str, Enum):
    """全局统一的错误码"""
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    INVALID_JSON = "INVALID_JSON"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    TIME_OUT = "TIME_OUT"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_DENIED = "APPROVAL_DENIED"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    EMPTY_RESULT = "EMPTY_RESULT"
    MISSING_TOOL_CALL_ID = "MISSING_TOOL_CALL_ID"
    RETRY_EXHAUSTED = "RETRY_EXHAUSTED"
    VECTOR_STORE_UNAVAILABLE = "VECTOR_STORE_UNAVAILABLE"
    SEARCH_FAILED = "SEARCH_FAILED"

class WeatherInput(BaseModel):
    city:str = Field(description="城市名，如'北京'、'上海'", max_length=20, min_length=2)

class WeatherOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True) # 禁止额外字段, 严格按照定义的类型返回

    city:str = Field(description="城市名")
    condition:str = Field(description="天气状况，如晴、雨")
    temperature_c:int = Field(description="温度，摄氏度")
    humidity_pct:int = Field(description="百分比")

class SearchInput(BaseModel):
    query:str = Field(min_length=1, description="搜索关键词")
    max_result:int = Field(default=2, ge=1, le=5, description="返回结果数量，1-5")

class SearchResultItem(BaseModel):
    title:str = Field(description="标题")
    snippet:str = Field(description="查询结果片段")

class SearchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True) # 禁止额外字段, 严格按照定义的类型返回
    total:int = Field(description="结果总记录数")
    query:str = Field(description="用户查询的内容")
    results : list[SearchResultItem]

class DeleteUserInput(BaseModel):
    user_id:str = Field(min_length=1, description="要删除的用户ID")