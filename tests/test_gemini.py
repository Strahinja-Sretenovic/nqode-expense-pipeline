import httpx
import pytest

from expense_pipeline.gemini import GeminiClient, GeminiError

ANSWER = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
QUOTA_ERROR = {"error": {"details": [{"retryDelay": "17s"}]}}


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self):
        return self.now


def make_client(responses, models=("first",), rpm=60_000):
    """Client whose API returns the given responses in order. An exception in the list is raised."""
    calls, fake_time, queue = [], FakeTime(), iter(responses)

    def handler(request):
        calls.append(request.url.path)
        response = next(queue)
        if isinstance(response, Exception):
            raise response
        return response

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GeminiClient("key", list(models), rpm, http=http, sleep=fake_time.sleep, clock=fake_time.clock)
    return client, calls, fake_time


def test_requests_are_spaced_to_the_rate_limit():
    client, _, fake_time = make_client([httpx.Response(200, json=ANSWER)] * 3, rpm=12)
    for _ in range(3):
        client.generate_json("", [], {})
    assert fake_time.now == pytest.approx(10)


def test_retries_temporary_errors_and_waits_as_long_as_the_api_asks():
    client, calls, fake_time = make_client([
        httpx.Response(429, json=QUOTA_ERROR), httpx.Response(503), httpx.ReadTimeout("slow"),
        httpx.Response(200, json=ANSWER),
    ])
    assert client.generate_json("", [], {}) == "{}"
    assert len(calls) == 4
    assert max(fake_time.sleeps) == 17


def test_next_model_is_used_when_the_first_is_retired():
    client, calls, _ = make_client([httpx.Response(404), httpx.Response(200, json=ANSWER)], ("old", "new"))
    assert client.generate_json("", [], {}) == "{}"
    assert "old" in calls[0] and "new" in calls[1]


def test_gives_up_with_a_clear_error():
    client, calls, _ = make_client([httpx.Response(503)] * 4)
    with pytest.raises(GeminiError, match="HTTP 503 after 4 attempts"):
        client.generate_json("", [], {})
    assert len(calls) == 4
