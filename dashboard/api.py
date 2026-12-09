"""HTTP boundary for the Streamlit dashboard."""
import os

import httpx
import streamlit as st
from dotenv import dotenv_values
from pathlib import Path


class APIError(Exception):
    status = None


def request(path, *, method="GET", params=None, payload=None, timeout=10):
    base = os.getenv("RESTAURANT_API_URL")
    if not base:
        config = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
        base = config.get("RESTAURANT_API_URL") or "http://127.0.0.1:8000"
    base = base.rstrip("/")
    try:
        token = st.session_state.get("access_token")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = httpx.request(method, base + path, headers=headers, params=params, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        error = APIError(f"API returned HTTP {exc.response.status_code}. "
                       + (detail if isinstance(detail, str) else "Check your inputs and try again."))
        error.status = exc.response.status_code
        raise error from exc
    except (httpx.RequestError, httpx.InvalidURL, ValueError) as exc:
        raise APIError("Could not read the API response. Check the backend and RESTAURANT_API_URL.") from exc


def login(username, password):
    # Verify the public contract before sending credentials to the configured URL.
    try:
        spec = request("/openapi.json")
    except APIError as exc:
        if exc.status == 404:
            raise APIError("The configured API URL does not serve FastAPI's schema. Check RESTAURANT_API_URL and its prefix.") from None
        raise
    paths = spec.get("paths", {}) if isinstance(spec, dict) else {}
    if not isinstance(paths, dict) or not all(
        method in paths.get(path, {}) for path, method in (
            ("/auth/login", "post"), ("/auth/me", "get"), ("/auth/logout", "post")
        )
    ):
        raise APIError("The configured backend lacks the Phase 2E authentication routes. Restart app.main:app from this project and verify RESTAURANT_API_URL.")
    return request("/auth/login", method="POST", payload={"username":username,"password":password})
