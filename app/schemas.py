from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_id: str 
    file_name: str
    status: str
    pages: int | None
    error: str | None
    created_at: datetime


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    email_domain: str | None
    created_at: datetime

class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    client_id: str | None = None      # diya toh sirf us client ke contracts


class Source(BaseModel):
    file: str | None
    page: str | None
    score: float
    text: str


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]
    model: str | None


class UsageSummary(BaseModel):
    total_questions: int
    input_tokens: int
    output_tokens: int
    avg_latency_ms: int