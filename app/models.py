from typing import Any, Dict, List, Optional
from pydantic import BaseModel

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    sql: Optional[str] = None  
    results: List[Dict[str, Any]]
    execution_time_ms: float
    message: Optional[str] = None

class EfficiencyRequest(BaseModel):
    sql: str

class EfficiencyResponse(BaseModel):
    analysis: Dict[str, Any]

class SchemaResponse(BaseModel):
    tables: Dict[str, Any]
