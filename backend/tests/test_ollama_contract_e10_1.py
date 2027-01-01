import asyncio

import httpx
import pytest

from app.core.enums import InterestCategory
from app.integrations.ai import ollama


@pytest.mark.parametrize(
    ("payload", "expected_raw"),
    [
        ({"response": ""}, ""),
        ({"response": "PRECO"}, "PRECO"),
        ({"response": "INTERESSADO e SEM_INTERESSE"}, "INTERESSADO E SEM_INTERESSE"),
        ({"response": "x" * 600}, "ollama:response_too_long"),
        ([], "ollama:invalid_response"),
    ],
)
def test_invalid_model_responses_require_review(monkeypatch, payload, expected_raw):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(ollama.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(ollama.OllamaClassifier().classify("Você sabe se vai chover hoje?"))
    assert result.category == InterestCategory.INDEFINIDO
    assert result.needs_human_review
    assert result.raw_response == expected_raw


@pytest.mark.parametrize("failure", ["timeout", "http", "json"])
def test_transport_and_json_failure_require_review(monkeypatch, failure):
    class FakeResponse:
        def raise_for_status(self):
            if failure == "http":
                raise httpx.HTTPStatusError("500", request=httpx.Request("POST", "http://localhost"), response=httpx.Response(500))

        def json(self):
            raise ValueError("invalid json") if failure == "json" else AssertionError("unexpected")

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            if failure == "timeout":
                raise httpx.TimeoutException("timeout")
            return FakeResponse()

    monkeypatch.setattr(ollama.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(ollama.OllamaClassifier().classify("Você sabe se vai chover hoje?"))
    assert result.category == InterestCategory.INDEFINIDO
    assert result.needs_human_review
