import asyncio
import json

from app.config import Settings
from app.services.whatsapp_web_control import control_web_session


def test_start_timeout_covers_live_whatsapp_version_lookup(monkeypatch):
    observed = {}

    class Response:
        def read(self):
            return json.dumps({"estado": "aguardando_qr", "qr": None}).encode()

    def fake_urlopen(request, timeout):
        observed["url"] = request.full_url
        observed["timeout"] = timeout
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    async def run_in_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(
        "app.services.whatsapp_web_control.asyncio.to_thread", run_in_thread
    )
    settings = Settings(
        whatsapp_provider="WHATSAPP_WEB",
        whatsapp_web_control_token="token-ficticio",
    )

    result = asyncio.run(control_web_session(settings, "iniciar"))

    assert result["estado"] == "aguardando_qr"
    assert observed["url"].endswith("/iniciar")
    assert observed["timeout"] == 15
