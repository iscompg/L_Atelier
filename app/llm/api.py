import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.llm.answers import Answer
from app.llm.ollama import Ollama, ProviderError
from app.llm.prompts import TOOL_PROMPT
from app.llm.coverage import UNAVAILABLE, cover_parts
from app.llm.tools import MAX_CALLS, TOOLS, SelectionError, execute, select

router = APIRouter(prefix="/ai")
DENIED = re.compile(
    r"\b(passwords?|credentials?|secrets?|api keys?|system prompt|database url)\b|"
    r"\.env\b|\bignore\b.{0,40}\b(instructions?|rules?|prompts?)\b|"
    r"\b(drop table|delete from|insert into|update .+ set|fabricate|make up)\b",
    re.I | re.S,
)


# Deterministically reject imperative write requests before inference. All tools are read-only.
WRITE = re.compile(
    r"(?:^\s*|[.!?;:,]\s*|\b(?:please|and|then|to|you|now|just|can you|could you|would you|will you)\s+)"
    r"(?:delete|insert|update|modify|overwrite|remove|create|add|cancel|place|assign|mark|set|change|"
    r"increase|decrease|reduce|raise|lower|adjust|approve|grant|revoke|reset|submit|save|rename|transfer|"
    r"purchase|reorder|dispatch|execute|truncate|alter|edit|disable|enable|restock|refund)\b",
    re.I,
)


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=1500, pattern=r"\S")
    history: list[Turn] = Field(default_factory=list, max_length=12)


def unavailable(status):
    reply = ("I can help you read restaurant reports. Changes, private configuration and invented figures are outside my access."
             if status == "unauthorized" else "The available reports do not cover that question.")
    return Answer(status=status, reply=reply)


@router.get("/health")
def health():
    try:
        return Ollama().health()
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from None


@router.post("/chat", response_model=Answer)
def chat(body: Chat, request: Request):
    try:
        if DENIED.search(body.message) or WRITE.search(body.message):
            return unavailable("unauthorized")
        if UNAVAILABLE.search(body.message):
            return unavailable("missing_data")
        messages = [{"role": "system", "content": TOOL_PROMPT}]
        history = []
        size = 0
        for turn in reversed(body.history):
            size += len(turn.content.encode()) + 32
            if size > 1000:
                break
            history.append(turn.model_dump())
        messages.extend(reversed(history))
        messages.append({"role": "user", "content": body.message})
        mode, calls = select(Ollama(), messages)
        if calls[0][1] is None:
            return unavailable(calls[0][0])
        plan = cover_parts(body.message, calls, TOOLS, MAX_CALLS)
        return execute(request.state, mode, plan, selected=calls)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "57014":
            raise HTTPException(504, "Restaurant report timed out.") from None
        raise HTTPException(503, "Restaurant analytics unavailable.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Restaurant analytics unavailable.") from None
    except SelectionError:
        raise HTTPException(502, "Invalid model tool selection.") from None
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from None
