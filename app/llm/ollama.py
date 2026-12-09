import os

import httpx
from dotenv import load_dotenv

from app.db import ROOT


class ProviderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Ollama:
    def __init__(self):
        load_dotenv(ROOT / ".env", interpolate=False)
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
            response = httpx.request("POST" if payload else "GET", self.url + path,
                                     json=payload, timeout=self.timeout)
            if response.status_code == 404:
                raise ProviderError(503, "Configured Ollama model unavailable.")
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
        except httpx.TimeoutException:
            raise ProviderError(504, "Ollama timed out.") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ProviderError(503, "Ollama unavailable.") from None
        except ValueError:
            raise ProviderError(502, "Invalid Ollama response.") from None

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
