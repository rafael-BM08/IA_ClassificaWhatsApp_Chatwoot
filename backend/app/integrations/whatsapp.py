"""Adaptadores de texto; nenhum retry automático após efeito externo incerto."""

import asyncio
import base64
import hashlib
import hmac
import json
import re
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

import httpx

from ..config import Settings


class ProviderError(Exception):
    def __init__(self, code: str, uncertain: bool = False) -> None:
        self.code = code
        self.uncertain = uncertain
        super().__init__(code)


def valid_signature(body: bytes, signature: str | None, secret: str | None) -> bool:
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


@dataclass(frozen=True)
class SendResult:
    external_id: str | None
    state: str


class SimulatedProvider:
    async def send_text(self, recipient: str, content: str) -> SendResult:
        return SendResult("sim-wa:" + str(uuid.uuid4()), "SIMULADA")


class MetaProvider:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self.transport = transport

    async def send_text(self, recipient: str, content: str) -> SendResult:
        s = self.settings
        if (
            not s.whatsapp_access_token
            or not s.whatsapp_phone_number_id
            or not s.whatsapp_graph_version
        ):
            raise ProviderError("CONFIGURACAO_META_AUSENTE")
        if (
            not re.fullmatch(r"v\d+\.\d+", s.whatsapp_graph_version)
            or not s.whatsapp_phone_number_id.isdigit()
        ):
            raise ProviderError("CONFIGURACAO_META_INVALIDA")
        try:
            async with httpx.AsyncClient(
                transport=self.transport, timeout=20, follow_redirects=False
            ) as client:
                result = await client.post(
                    f"https://graph.facebook.com/{s.whatsapp_graph_version}/{s.whatsapp_phone_number_id}/messages",
                    headers={"Authorization": f"Bearer {s.whatsapp_access_token}"},
                    json={
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": recipient.lstrip("+"),
                        "type": "text",
                        "text": {"preview_url": False, "body": content},
                    },
                )
        except httpx.HTTPError as exc:
            raise ProviderError("RESULTADO_INCERTO", uncertain=True) from exc
        if result.status_code in (401, 403):
            raise ProviderError("AUTENTICACAO_META_RECUSADA")
        if result.status_code >= 500 or result.status_code == 429:
            raise ProviderError("RESULTADO_INCERTO", uncertain=True)
        if not result.is_success:
            raise ProviderError("META_RECUSOU_ENVIO")
        try:
            message_id = result.json()["messages"][0]["id"]
            if (
                not isinstance(message_id, str)
                or not message_id
                or len(message_id) > 200
            ):
                raise ValueError()
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("RESPOSTA_META_INCERTA", uncertain=True) from exc
        return SendResult(message_id, "ACEITO_API")


class WhatsAppWebProvider:
    """Cliente mínimo do serviço local Baileys; não contém regra comercial."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def send_text(self, recipient: str, content: str) -> SendResult:
        return await self._send(recipient, {"phone": recipient, "text": content})

    async def send_image(self, recipient: str, image: bytes, mime: str) -> SendResult:
        return await self._send(recipient, {
            "phone": recipient,
            "text": "Teste de homologação",
            "image_base64": base64.b64encode(image).decode("ascii"),
            "image_mime": mime,
        })

    async def _send(self, recipient: str, payload: dict[str, str]) -> SendResult:
        if not self.settings.whatsapp_web_control_token:
            raise ProviderError("WHATSAPP_WEB_CREDENCIAL_AUSENTE")
        body = json.dumps(payload).encode()
        request = urllib.request.Request(
            self.settings.whatsapp_web_control_url.rstrip("/") + "/send",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.settings.whatsapp_web_control_token,
            },
            method="POST",
        )
        try:
            response = await asyncio.to_thread(urllib.request.urlopen, request, timeout=20)
            payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code in {400, 401, 403, 404, 409, 422}:
                raise ProviderError(f"WHATSAPP_WEB_REJEITADO_{exc.code}") from exc
            raise ProviderError("WHATSAPP_WEB_RESULTADO_INCERTO", uncertain=True) from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ProviderError("WHATSAPP_WEB_RESULTADO_INCERTO", uncertain=True) from exc
        external_id = payload.get("external_id")
        if not isinstance(external_id, str) or not external_id or len(external_id) > 200:
            raise ProviderError("WHATSAPP_WEB_RESPOSTA_INCERTA", uncertain=True)
        return SendResult(external_id, "ACEITO_API")
