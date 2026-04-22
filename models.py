from typing import Optional
from pydantic import BaseModel


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "worker"


class TaskCreate(BaseModel):
    title: str
    description: Optional[str] = None
    topic: Optional[str] = None
    text_logic: Optional[str] = None   # AI 문장 생성 지시사항
    target_count: int = 100


class SentenceDraftRequest(BaseModel):
    task_id: int
    prompt_input: str


class SentenceSubmitRequest(BaseModel):
    sentence_id: int
    final_text: str


class SentenceStatusUpdate(BaseModel):
    sentence_id: int
    status: str  # approved | rejected
