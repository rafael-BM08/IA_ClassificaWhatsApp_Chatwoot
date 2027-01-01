"""Ponte autenticada e somente local para o processo Baileys."""

import asyncio
import json
import urllib.error
import urllib.request

from ..config import Settings


async def control_web_session(settings: Settings, action: str) -> dict:
    if settings.whatsapp_provider != "WHATSAPP_WEB":
        return {"estado": "desconectado", "erro": "provedor não selecionado"}
    if not settings.whatsapp_web_control_token:
        return {"estado": "erro", "erro": "serviço local sem credencial"}
    method = "GET" if action == "status" else "POST"
    request = urllib.request.Request(
        settings.whatsapp_web_control_url.rstrip("/") + "/" + action,
        headers={"Authorization": "Bearer " + settings.whatsapp_web_control_token},
        method=method,
    )
    try:
        timeout = 15 if action == "iniciar" else 5
        response = await asyncio.to_thread(
            urllib.request.urlopen, request, timeout=timeout
        )
        value = json.loads(response.read())
        return value if isinstance(value, dict) else {"estado": "erro"}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
        return {"estado": "desconectado", "erro": "serviço local indisponível"}
