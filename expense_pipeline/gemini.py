"""Gemini REST client that respects the rate limit and recovers from temporary errors."""

import logging
import time
from collections.abc import Callable

import httpx

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
MAX_WAIT_SECONDS = 60

logger = logging.getLogger(__name__)


class GeminiError(Exception):
    """No model returned a usable answer."""


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        models: list[str],
        requests_per_minute: float,
        attempts_per_model: int = 4,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.models = models
        self._headers = {"x-goog-api-key": api_key}
        self._min_interval = 60 / requests_per_minute
        self._attempts = attempts_per_model
        self._http = http or httpx.Client(timeout=60)
        self._sleep = sleep
        self._clock = clock
        self._next_request_at = 0.0

    def generate_json(self, system_prompt: str, parts: list[dict], schema: dict) -> str:
        """Return the model answer as JSON text, trying each configured model in order."""
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        errors = []
        for model in self.models:
            try:
                return self._generate(model, body)
            except GeminiError as error:
                logger.warning("%s failed: %s", model, error)
                errors.append(f"{model}: {error}")
        raise GeminiError("; ".join(errors))

    def _generate(self, model: str, body: dict) -> str:
        error = "no attempts made"
        for attempt in range(self._attempts):
            self._wait_for_slot()
            wait = min(2.0 ** (attempt + 1), MAX_WAIT_SECONDS)
            try:
                response = self._http.post(API_URL.format(model=model), json=body, headers=self._headers)
            except httpx.TransportError as exc:
                error = type(exc).__name__
            else:
                if response.is_success:
                    return _answer_text(response)
                error = f"HTTP {response.status_code}"
                if response.status_code not in TEMPORARY_STATUSES:
                    raise GeminiError(error)
                wait = max(wait, _requested_wait(response))
            if attempt + 1 < self._attempts:
                logger.info("%s: %s, retrying in %.0f s", model, error, wait)
                self._sleep(wait)
        raise GeminiError(f"{error} after {self._attempts} attempts")

    def _wait_for_slot(self) -> None:
        """Space all requests evenly, retries included, so the per-minute limit is not exceeded."""
        delay = self._next_request_at - self._clock()
        if delay > 0:
            self._sleep(delay)
        self._next_request_at = self._clock() + self._min_interval


def _answer_text(response: httpx.Response) -> str:
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
    except (ValueError, KeyError, IndexError) as exc:
        raise GeminiError("the answer has no content") from exc
    return "".join(part["text"] for part in parts if "text" in part and not part.get("thought"))


def _requested_wait(response: httpx.Response) -> float:
    """Seconds the API asks to wait (RetryInfo in a 429 answer), or 0 when it does not say."""
    try:
        for detail in response.json()["error"]["details"]:
            if "retryDelay" in detail:
                return min(float(detail["retryDelay"].rstrip("s")), MAX_WAIT_SECONDS)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return 0
