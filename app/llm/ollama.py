from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic
import asyncio
import json
import os

import httpx

from app.settings import load_environment


request_deadline = ContextVar("ollama_request_deadline", default=None)


@contextmanager
def model_window(until):
    """Stop model requests at `until`, so the caller keeps the rest of its deadline for other work."""
    current = request_deadline.get()
    token = request_deadline.set(until if current is None else min(current, until))
    try:
        yield
    finally:
        request_deadline.reset(token)


class ProviderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Ollama:
    def __init__(self):
        load_environment()
        try:
            self.url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            self.model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
            self.timeout = float(os.getenv("LLM_TIMEOUT", "60"))
            self.context = min(4096, int(os.getenv("LLM_CONTEXT_LENGTH", "4096")))
            self.temperature = float(os.getenv("LLM_TEMPERATURE", "0"))
            if os.getenv("LLM_PROVIDER", "ollama").lower() != "ollama" or self.timeout <= 0 or self.context < 1:
                raise ValueError
        except ValueError:
            raise ProviderError(503, "Invalid Ollama configuration.") from None

    def request(self, path, payload=None):
        try:
            limit = request_deadline.get()
            timeout = self.timeout if limit is None else min(self.timeout, limit - monotonic())
            if timeout <= 0:
                raise ProviderError(504, "Execution deadline reached.")
            if limit is not None:
                response = asyncio.run(self._bounded_request(path, payload, timeout))
            else:
                response = httpx.request("POST" if payload else "GET", self.url + path,
                                     json=payload, timeout=timeout)
            if (response.status_code == 400 and payload and "tools" in payload
                    and "does not support tools" in response.text.lower()):
                return {"unsupported_tools": True}
            if response.status_code == 404:
                raise ProviderError(503, "Configured Ollama model unavailable.")
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (httpx.TimeoutException, TimeoutError):
            raise ProviderError(504, "Ollama timed out.") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ProviderError(503, "Ollama unavailable.") from None
        except ValueError:
            raise ProviderError(502, "Invalid Ollama response.") from None

    async def _bounded_request(self, path, payload, timeout):
        async with asyncio.timeout(timeout), httpx.AsyncClient(timeout=timeout) as client:
            return await client.request("POST" if payload else "GET", self.url + path, json=payload)

    def health(self):
        data = self.request("/api/show", {"model": self.model})
        if not isinstance(data.get("details"), dict):
            raise ProviderError(502, "Invalid Ollama model details.")
        return {"status": "ok", "model": self.model}

    def chat(self, messages, schema):
        data = self.request("/api/chat", {"model": self.model, "messages": messages,
            "stream": False, "format": schema, "options": {"num_ctx": self.context,
            "num_predict": 512, "temperature": self.temperature}})
        message = data.get("message")
        if data.get("done") is not True or not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderError(502, "Invalid Ollama response.")
        return message["content"]

    def say(self, messages, words=160):
        """Free text, for wording that is checked afterwards (voice.py)."""
        data = self.request("/api/chat", {"model": self.model, "messages": messages, "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": self.context, "num_predict": words, "temperature": self.temperature}})
        message = data.get("message")
        if data.get("done") is not True or not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderError(502, "Invalid Ollama response.")
        return message["content"]

    def native(self, messages, tools):
        """Return validated-shape tool calls, [] when the model calls none, or None if tools are unsupported."""
        data = self.request("/api/chat", {"model": self.model, "messages": messages, "tools": tools,
            "stream": False, "options": {"num_ctx": self.context, "num_predict": 512, "temperature": self.temperature}})
        if data.get("unsupported_tools"):
            return None
        message = data.get("message")
        if data.get("done") is not True or not isinstance(message, dict):
            raise ProviderError(502, "Invalid Ollama tool response.")
        calls = []
        raw_calls = message.get("tool_calls", [])
        if not isinstance(raw_calls, list):
            return None
        for call in raw_calls:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                return None
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    return None
            calls.append({"name": function.get("name"), "arguments": arguments})
        return calls
