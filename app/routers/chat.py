"""Authenticated student chat with private, non-cacheable responses."""
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.database import DatabaseSession
from app.dependencies import CurrentUser
from app.services import student_chat


router = APIRouter(prefix='/api/chat', tags=['Student chat'])
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
Language = Literal['kk', 'ru', 'en']
window, limit = 60, 10
attempts: dict[int, tuple[int, float]] = {}
lock = Lock()


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')

    role: Literal['user', 'assistant']
    content: Message


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')

    message: Message
    history: list[Turn] = Field(default_factory=list, max_length=6)
    language: Language = 'kk'


class Citation(BaseModel):
    title: str
    url: str
    source: str
    date: str | None
    place: str | None


class Answer(BaseModel):
    answer: str
    sources: list[Citation]
    action: Literal['moodle', 'sync'] | None
    status: Literal['ok', 'not_found', 'unavailable']


def reserve(owner):
    now = monotonic()
    with lock:
        count, deadline = attempts.get(owner, (0, now + window))
        if deadline <= now:
            count, deadline = 0, now + window
        if count >= limit:
            raise HTTPException(429, 'Сұрау тым көп. Біраздан кейін қайталап көріңіз.',
                                headers={'Retry-After': str(max(1, int(deadline - now)))})
        if len(attempts) >= 2048 and owner not in attempts:
            for user, (_, expires) in list(attempts.items()):
                if expires <= now:
                    attempts.pop(user)
            if len(attempts) >= 2048:
                raise HTTPException(429, 'Кейінірек қайталап көріңіз.', headers={'Retry-After': '60'})
        attempts[owner] = (count + 1, deadline)


@router.post('', response_model=Answer)
def chat(question: Question, db: DatabaseSession, user: CurrentUser):
    reserve(user.id)
    return student_chat.ask(db, user.id, question.message, question.history, question.language)
