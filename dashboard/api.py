"""HTTP boundary for the Streamlit dashboard."""
import os

import httpx


class APIError(Exception):
    pass


def request(path, *, method="GET", params=None, payload=None, timeout=10):
    base = os.getenv("RESTAURANT_API_URL", "http://127.0.0.1:8000").rstrip("/")
    try:
        response = httpx.request(method, base + path, params=params, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise APIError(f"API returned HTTP {exc.response.status_code}. "
                       + (detail if isinstance(detail, str) else "Check your inputs and try again.")) from exc
    except (httpx.RequestError, httpx.InvalidURL, ValueError) as exc:
        raise APIError("Could not read the API response. Check the backend and RESTAURANT_API_URL.") from exc
