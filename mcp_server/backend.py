import logging
from collections.abc import Mapping
from typing import Any

import requests
from asgi_correlation_id import correlation_id
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class BackendError(Exception):
    """The backend could not provide a usable response."""


class BackendAuthenticationError(BackendError):
    """The backend rejected the customer's access token."""


class BackendNotFoundError(BackendError):
    """The requested backend resource does not exist for this customer."""


class BackendClient:
    def __init__(self, base_url: str, timeout: float) -> None:
        if timeout <= 0:
            raise ValueError("Backend timeout must be positive")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def check_app_server(self) -> None:
        """Require the backend and its database to be ready at startup."""
        try:
            response = requests.get(
                f"{self.base_url}/health/ready",
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise BackendError("Backend readiness check failed") from exc

        if response.status_code != 200:
            raise BackendError(
                f"Backend readiness returned HTTP {response.status_code}"
            )
        try:
            status = response.json().get("status")
        except (AttributeError, ValueError) as exc:
            raise BackendError("Backend readiness returned invalid JSON") from exc
        if status != "ready":
            raise BackendError("Backend is not ready")

    def request[ResponseT: BaseModel](
        self,
        method: str,
        path: str,
        response_model: type[ResponseT],
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
        expected_status: int = 200,
    ) -> ResponseT:
        """Call a backend endpoint and validate its JSON response."""
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Backend path must start with one slash")
        request_headers: dict[str, str] | None = (
            dict(headers) if headers is not None else None
        )
        current_correlation_id = correlation_id.get()
        if current_correlation_id and not any(
            name.lower() == "x-correlation-id" for name in (request_headers or {})
        ):
            if request_headers is None:
                request_headers = {}
            request_headers["X-Correlation-ID"] = current_correlation_id
        try:
            response = requests.request(
                method,
                f"{self.base_url}{path}",
                headers=request_headers,
                params=params,
                json=body,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.error("Backend %s %s failed: %s", method, path, type(exc).__name__)
            raise BackendError("Backend request failed") from exc

        if response.status_code in (401, 403):
            raise BackendAuthenticationError("Customer authentication failed")
        if response.status_code == 404:
            raise BackendNotFoundError("Backend resource not found")
        if response.status_code != expected_status:
            raise BackendError(f"Backend returned HTTP {response.status_code}")

        try:
            return response_model.model_validate(response.json())
        except ValueError as exc:
            logger.error("Backend %s %s returned invalid JSON", method, path)
            raise BackendError("Backend returned an invalid response") from exc
