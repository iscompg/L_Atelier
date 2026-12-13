"""Counts local model calls and tokens made in this process, without changing the application."""
from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch

from app.llm.ollama import Ollama


@contextmanager
def meter():
    real, used = Ollama.request, Counter()

    def request(self, path, payload=None):
        if path == "/api/chat":
            used["calls"] += 1  # attempts count, whether or not the model answers
        data = real(self, path, payload)
        if path == "/api/chat":
            used["tokens_in"] += data.get("prompt_eval_count", 0)
            used["tokens_out"] += data.get("eval_count", 0)
        return data
    with patch.object(Ollama, "request", request):
        yield used
