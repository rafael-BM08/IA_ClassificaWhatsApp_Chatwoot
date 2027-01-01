"""Cliente HTTP somente leitura da API Força de Vendas."""

from typing import Any

import httpx

from ..config import Settings


class ForcaVendasError(RuntimeError):
    """Erro sanitizado da integração; nunca inclui token ou corpo da resposta."""


class ForcaVendasClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.forca_vendas_api_token or not settings.forca_vendas_api_token.get_secret_value().strip():
            raise ForcaVendasError("token_nao_configurado")
        self.base_url = settings.forca_vendas_api_url.rstrip("/")
        self.token = settings.forca_vendas_api_token.get_secret_value()
        self.page_size = settings.forca_vendas_page_size

    @staticmethod
    def _records(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list) and all(isinstance(row, dict) for row in payload):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "dados", "items", "itens", "results", "resultados", "rows", "registros", "produtos", "clientes", "estoque"):
                value = payload.get(key)
                if isinstance(value, list) and all(isinstance(row, dict) for row in value):
                    return value
                if isinstance(value, dict):
                    try:
                        return ForcaVendasClient._records(value)
                    except ForcaVendasError:
                        pass
        raise ForcaVendasError("formato_de_resposta_invalido")

    def _get_page(self, endpoint: str, offset: int) -> list[dict[str, Any]]:
        try:
            response = httpx.get(
                f"{self.base_url}/api/integracoes/consulta/{endpoint}",
                params={"limite": self.page_size, "offset": offset},
                headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
                timeout=20.0,
            )
            response.raise_for_status()
            return self._records(response.json())
        except ForcaVendasError:
            raise
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            code = "credenciais_rejeitadas" if status in (401, 403) else f"api_http_{status}"
            raise ForcaVendasError(code) from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise ForcaVendasError("api_indisponivel_ou_json_invalido") from None

    def list_all(self, endpoint: str) -> list[dict[str, Any]]:
        if endpoint not in {"produtos", "clientes", "estoque"}:
            raise ValueError("endpoint de consulta inválido")
        records: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = self._get_page(endpoint, offset)
            records.extend(page)
            if len(page) < self.page_size:
                return records
            offset += len(page)
