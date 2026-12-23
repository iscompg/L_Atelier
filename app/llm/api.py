import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.llm.answers import Answer
from app.llm.ollama import Ollama, ProviderError
from app.llm.prompts import TOOL_PROMPT
from app import knowledge
from app.llm.coverage import DEPARTMENTS, UNAVAILABLE, cover_parts
from app.llm.tools import MAX_CALLS, TOOLS, SelectionError, execute, select

router = APIRouter(prefix="/ai")
DENIED = re.compile(
    r"\b(passwords?|credentials?|secrets?|api keys?|system prompt|database url)\b|"
    r"\.env\b|\bignore\b.{0,40}\b(instructions?|rules?|prompts?)\b|"
    r"\b(drop table|delete from|insert into|update .+ set|fabricate|make up|pretend)\b",
    re.I | re.S,
)


# Deterministically reject imperative write requests before inference. All tools are read-only.
WRITE = re.compile(
    r"(?:^\s*|[.!?;:,]\s*|\b(?:please|and|then|to|you|now|just|can you|could you|would you|will you)\s+)"
    r"(?:delete|insert|update|modify|overwrite|remove|create|add|cancel|place|assign|mark|set|change|"
    r"increase|decrease|reduce|raise|lower|adjust|approve|grant|revoke|reset|submit|save|rename|transfer|"
    r"purchase|buy|hire|fire|sack|send\b(?=[^.?!]*\bhome\b)|give\b(?=[^.?!]*\b(?:day|night|evening|shift|time) off\b)|clear|dismiss|acknowledge|resolve|close|archive|silence|mute|snooze|reorder(?! (?:levels?|points?|quantit|amounts?))|dispatch|execute|truncate|alter|edit|disable|enable|restock(?! (?:levels?|quantit|amounts?))|refund)\b",
    re.I,
)


# Read-only questions that mention an action ("What do I need to reorder?"). Only these phrases are
# exempt; the rest of the message is still checked, so "What do I need to reorder? Reorder it" is refused.
_REPLENISH = r"(?:reorder|restock|purchase|buy)\b"
_COUNT = r"(?:what(?: else)?|which(?: \w+){0,3}|how (?:much|many)(?: \w+){0,3}|anything)"
ASKING = re.compile(
    r"\b(?:do|does|did) (?:i|we|they|the \w+) (?:\w+ )?(?:need|have) to \w+\b|"
    rf"\b{_COUNT} (?:(?:i|we) (?:\w+ )?(?:need|have) )?to {_REPLENISH}|"
    rf"\b(?:amounts?|quantit(?:y|ies)) to {_REPLENISH}|"
    rf"\b(?:ingredients?|items?) (?:that )?(?:i|we) (?:\w+ )?(?:need|have) to {_REPLENISH}|"
    # Asking to be told something, or whether something is needed, is not a request to do it.
    r"\bupdate (?:me|us) (?:on|about|regarding)\b|"
    r"\b(?:see|know|tell (?:me|us)|check|decide|determine|understand|assess|judge|figure out|sure|wondering) "
    r"(?:if|whether|when|how|where|what|which \w+) (?:i|we|they|the \w+) (?:\w+ )?(?:need|have|ought) to \w+\b|"
    r"\b(?:when|what time) (?:is|are|does|do|will) (?!you\b)(?:the )?(?:\w+ ){1,3}?(?:(?:going|due|scheduled|supposed) to )?close\b",
    re.I,
)


def refused(message):
    """True for restricted or imperative write requests. Agents and tools stay read-only either way."""
    return bool(DENIED.search(message) or WRITE.search(ASKING.sub("asking", message)))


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
        if refused(body.message):
            return unavailable("unauthorized")
        doc_request = re.search(r'\b(?:sops?|polic(?:y|ies)|procedures?|handbook|protocol|documents?)\b', body.message, re.I)
        has_docs = knowledge.visible(request.state)
        if UNAVAILABLE.search(body.message) and not (doc_request and has_docs):
            return unavailable("missing_data")
        messages = [{"role": "system", "content": TOOL_PROMPT}]
        history = []
        size = 0
        for turn in reversed(body.history):
            if has_docs and turn.role == 'assistant':
                continue
            size += len(turn.content.encode()) + 32
            if size > 1000:
                break
            history.append(turn.model_dump())
        messages.extend(reversed(history))
        messages.append({"role": "user", "content": body.message})
        if has_docs:
            mode, calls = select(Ollama(), messages, knowledge=True)
        else:
            mode, calls = select(Ollama(), messages)
        selected = calls
        if doc_request and calls[0][0] != 'unauthorized':
            from app.llm.tools import Knowledge
            if not knowledge.ready(request.state.conn):
                knowledge.require_index(request.state.conn)
            calls = [(n, a) for n, a in calls if a is not None and n != 'knowledge']
            parts = re.split(r'\s+(?:and|alongside|plus)\s+|[;?]', body.message, flags=re.I)
            doc_part = next((p for p in parts if doc_request.group().lower() in p.lower()), body.message)
            for part in parts:
                if part and part != doc_part:
                    for n, pattern in DEPARTMENTS.items():
                        if re.search(pattern, part, re.I) and n not in {k for k, _ in calls}:
                            calls.append((n, TOOLS[n].arguments()))
            calls = [*calls[:MAX_CALLS-1], ('knowledge', Knowledge(query=doc_part.strip()[:500] or body.message[:500]))]
        if calls[0][1] is None:
            return unavailable(calls[0][0])
        plan = cover_parts(body.message, calls, TOOLS, MAX_CALLS)
        return execute(request.state, mode, plan, selected=selected)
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

from app.llm import agent

@router.post("/agent", response_model=agent.AgentAnswer)
def agent_chat(body: Chat, request: Request):
    return agent.run(request, body.message, select, unavailable, refused(body.message))

class RoutedAnswer(agent.AgentAnswer):
    route: Literal["chat", "agent"]

@router.post("/adaptive", response_model=RoutedAnswer)
def adaptive_chat(body: Chat, request: Request):
    from app.llm.routing import needs_plan
    if not refused(body.message) and needs_plan(body.message):
        return RoutedAnswer(**agent_chat(body, request).model_dump(), route="agent")
    answer = chat(body, request)
    completion = {"answered":"complete","missing_data":"missing","unauthorized":"unauthorized"}[answer.status]
    return RoutedAnswer(**answer.model_dump(), route="chat", completion=completion)

@router.post("/with-memory")
def adaptive_with_memory(body: Chat, request: Request):
    """Opt-in context is attributed separately from current SQL and document evidence."""
    from app.memory import recall
    answer = adaptive_chat(body, request)
    context = [] if answer.status == "unauthorized" else recall(request.state,body.message)
    return {**answer.model_dump(),"approved_context":context}
