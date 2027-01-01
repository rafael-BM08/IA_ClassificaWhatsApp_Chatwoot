import asyncio
import hashlib
import hmac
import logging

import httpx
import pytest

from app.api.whatsapp_logging import WebhookAccessFilter
from app.config import Settings
from app.integrations.whatsapp import (
    MetaProvider,
    ProviderError,
    SimulatedProvider,
    valid_signature,
)


def test_secure_initial_configuration():
    s = Settings(_env_file=None)
    assert s.whatsapp_provider == "SIMULADO"
    assert not s.whatsapp_external_send_enabled and not s.whatsapp_live_authorized
    assert not s.whatsapp_enabled and not s.whatsapp_allowed_numbers


def test_channel_http_contract_has_no_shadowed_routes():
    from app.main import app

    routes = [
        (route.path, method)
        for route in app.routes
        if "/whatsapp" in getattr(route, "path", "")
        for method in route.methods
    ]
    assert len(routes) == len(set(routes))


def test_no_webhook_secret_in_access_log_or_settings_repr():
    record = logging.LogRecord(
        "uvicorn.access",
        20,
        "",
        0,
        "%s",
        ("GET /webhooks/whatsapp?hub.verify_token=segredo",),
        None,
    )
    assert not WebhookAccessFilter().filter(record)
    settings = Settings(
        whatsapp_app_secret="segredo-unico",
        whatsapp_verify_token="verify-unico",
        whatsapp_access_token="token-unico",
        database_url="db-segredo-unico",
    )
    assert all(
        value not in repr(settings)
        for value in [
            "segredo-unico",
            "verify-unico",
            "token-unico",
            "db-segredo-unico",
        ]
    )


def test_signature_uses_original_bytes():
    body = b'{"test":1}'
    signature = "sha256=" + hmac.new(b"ficticio", body, hashlib.sha256).hexdigest()
    assert valid_signature(body, signature, "ficticio")
    assert not valid_signature(body + b" ", signature, "ficticio")
    assert not valid_signature(body, None, "ficticio")
    assert not valid_signature(body, signature, None)
    assert not valid_signature(body, "sha256=inválido", "ficticio")


def test_webhook_tokens_are_not_access_logged():
    import logging

    from app.api.whatsapp_logging import SuppressWebhookAccess

    record = logging.LogRecord(
        "uvicorn.access",
        20,
        "",
        0,
        "%s",
        ("GET /webhooks/whatsapp?hub.verify_token=ficticio",),
        None,
    )
    assert not SuppressWebhookAccess().filter(record)


def test_simulated_provider_never_uses_http(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("HTTP externo proibido")

    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    result = asyncio.run(SimulatedProvider().send_text("ficticio", "Texto ficticio"))
    assert result.state == "SIMULADA" and result.external_id.startswith("sim-wa:")


@pytest.mark.parametrize(
    "status,code,uncertain",
    [
        (401, "AUTENTICACAO_META_RECUSADA", False),
        (403, "AUTENTICACAO_META_RECUSADA", False),
        (500, "RESULTADO_INCERTO", True),
        (429, "RESULTADO_INCERTO", True),
        (400, "META_RECUSOU_ENVIO", False),
    ],
)
def test_meta_errors_are_sanitized(status, code, uncertain):
    s = Settings(
        whatsapp_access_token="token-ficticio",
        whatsapp_phone_number_id="123",
        whatsapp_graph_version="v99.0",
    )
    provider = MetaProvider(
        s,
        httpx.MockTransport(
            lambda request: httpx.Response(
                status, json={"secret": "nao retornar corpo"}
            )
        ),
    )
    with pytest.raises(ProviderError) as result:
        asyncio.run(provider.send_text("ficticio", "Ficticio"))
    assert result.value.code == code and result.value.uncertain == uncertain
    assert "token" not in str(result.value) and "corpo" not in str(result.value)


def test_meta_missing_token_does_not_call_transport():
    provider = MetaProvider(
        Settings(),
        httpx.MockTransport(lambda request: pytest.fail("HTTP não esperado")),
    )
    with pytest.raises(ProviderError, match="CONFIGURACAO_META_AUSENTE"):
        asyncio.run(provider.send_text("ficticio", "Ficticio"))


def test_meta_acceptance_is_not_delivery_and_timeout_is_uncertain():
    s = Settings(
        whatsapp_access_token="ficticio",
        whatsapp_phone_number_id="123",
        whatsapp_graph_version="v99.0",
    )

    def accepted(request):
        assert request.url.host == "graph.facebook.com"
        assert request.headers["Authorization"] == "Bearer ficticio"
        return httpx.Response(200, json={"messages": [{"id": "wamid.ficticio"}]})

    result = asyncio.run(
        MetaProvider(s, httpx.MockTransport(accepted)).send_text(
            "+5511000000000", "Teste"
        )
    )
    assert result.state == "ACEITO_API"

    def timeout(request):
        raise httpx.ReadTimeout("ficticio")

    with pytest.raises(ProviderError) as error:
        asyncio.run(
            MetaProvider(s, httpx.MockTransport(timeout)).send_text("ficticio", "Teste")
        )
    assert error.value.uncertain


def test_failed_after_sent_is_preserved_against_late_sent():
    from types import SimpleNamespace

    from app.models import Mensagem
    from app.services.whatsapp import apply_status

    message = SimpleNamespace(
        id="ficticio", conversa_id="ficticia", status_envio="ENVIADO"
    )
    delivery = SimpleNamespace(
        id="envio-ficticio", mensagem_id="ficticio", provedor="META", estado="ENVIADO"
    )
    conversation = SimpleNamespace(id="ficticia")

    class Session:
        def get(self, model, key):
            return message if model is Mensagem else conversation

        def add(self, event):
            pass

        def execute(self, statement, parameters):
            assert parameters["id"] == "envio-ficticio"

    apply_status(Session(), delivery, SimpleNamespace(estado="FALHA"))
    assert message.status_envio == "FALHA"
    apply_status(Session(), delivery, SimpleNamespace(estado="ENVIADO"))
    assert message.status_envio == "FALHA"
