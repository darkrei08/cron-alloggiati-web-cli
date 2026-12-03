"""Small standard-library HTTP client for the pinned backend contract."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass
class ApiError(Exception):
    """An API failure with only fields safe to show to an operator."""

    status: int | None
    code: str | None = None
    request_id: str | None = None
    message: str = "API request failed"

    def __str__(self) -> str:
        parts = [self.message]
        if self.status is not None:
            parts.append(f"HTTP {self.status}")
        if self.code:
            parts.append(f"code={self.code}")
        if self.request_id:
            parts.append(f"request_id={self.request_id}")
        return "; ".join(parts)


class ApiClient:
    """Call the local API without ever printing response bodies."""

    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        base_url = base_url.rstrip("/")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base URL must use http:// or https://")
        self.base_url = base_url
        self.timeout = timeout

    def request_json(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if query:
            url = f"{url}?{urlencode({k: v for k, v in query.items() if v is not None})}"
        encoded = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            url,
            data=encoded,
            method=method.upper(),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                status = getattr(response, "status", 200)
                raw = response.read()
        except HTTPError as exc:
            # Do not expose or log the provider response: it may contain secrets.
            raise self._http_error(exc.code, exc) from None
        except (URLError, TimeoutError, OSError):
            raise ApiError(None, message="cannot reach backend") from None

        if not 200 <= status < 300:
            raise ApiError(status, message="backend returned an unexpected status")
        try:
            value = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(status, message="backend returned invalid JSON") from None
        if not isinstance(value, dict):
            raise ApiError(status, message="backend returned an invalid response")
        return value

    @staticmethod
    def _http_error(status: int, error: HTTPError) -> ApiError:
        # Extract only bounded contract metadata. Never include ``detail``.
        try:
            payload = json.loads(error.read())
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        code = payload.get("code")
        request_id = payload.get("request_id")
        return ApiError(
            status,
            code=code if isinstance(code, str) and len(code) <= 80 else None,
            request_id=request_id if isinstance(request_id, str) and len(request_id) <= 100 else None,
            message="backend rejected the request" if 400 <= status < 500 else "backend request failed",
        )
