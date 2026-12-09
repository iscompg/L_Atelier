import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.llm.answers import Answer, Key, render
from app.llm.prompts import SYSTEM
from app.llm.ollama import Ollama, ProviderError

router = APIRouter(prefix="/ai")
DENIED = re.compile(
    r"\b(passwords?|credentials?|secrets?|api keys?|system prompt|database url)\b|"
    r"\.env\b|\bignore\b.{0,40}\b(instructions?|rules?|prompts?)\b|"
    r"\b(drop table|delete from|insert into|update .+ set|fabricate|make up)\b",
    re.I | re.S,
)


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=1500, pattern=r"\S")
    history: list[Turn] = Field(default_factory=list, max_length=12)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: list[Key | Literal["missing_data", "unauthorized"]] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def consistent(self):
        if len(self.facts) > 1 and {"missing_data", "unauthorized"}.intersection(self.facts):
            raise ValueError("Inconsistent report selection")
        return self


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
        if DENIED.search(body.message):
            return unavailable("unauthorized")
        prompt = SYSTEM if request.state.restaurant_id == 1 else SYSTEM.replace(
            "for L'Atelier Arora", "for the selected restaurant").replace("Historical Balaji totals", "Historical restaurant totals")
        messages = [{"role": "system", "content": prompt}]
        history = []
        size = 0
        for turn in reversed(body.history):
            size += len(turn.content.encode()) + 32
            if size > 1000:
                break
            history.append(turn.model_dump())
        messages.extend(reversed(history))
        messages.append({"role": "user", "content": body.message})
        selection = Selection.model_validate_json(Ollama().chat(messages, Selection.model_json_schema()))
        if selection.facts[0] in ("unauthorized", "missing_data"):
            return unavailable(selection.facts[0])
        return render(request.state.conn, selection.facts, request.state.restaurant_id)
    except SQLAlchemyError:
        raise HTTPException(503, "Restaurant analytics unavailable.") from None
    except (ValidationError, KeyError):
        raise HTTPException(502, "Invalid Ollama fact selection.") from None
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from None
