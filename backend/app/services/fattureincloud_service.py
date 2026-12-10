from dataclasses import dataclass
import httpx

from app.schemas.schemas import IntegrationSettingsOut


@dataclass
class FicClientInfo:
    fic_id: int
    name: str
    vat_number: str | None = None
    tax_code: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None


class FattureInCloudClient:
    """Async client for Fatture in Cloud API v2."""

    BASE_URL = "https://api-v2.fattureincloud.it"

    def __init__(self, cfg: IntegrationSettingsOut):
        token = cfg.fic_access_token.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        self.access_token = token
        self.company_id = cfg.fic_company_id.strip()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json",
        }

    def validate_token(self) -> None:
        if not self.access_token:
            raise ValueError(
                "Configurazione Fatture in Cloud incompleta: imposta l'Access Token."
            )

    def validate_config(self) -> None:
        if not self.access_token or not self.company_id:
            raise ValueError(
                "Configurazione Fatture in Cloud incompleta: imposta Access Token e Company ID."
            )

    @staticmethod
    def _extract_error(resp: httpx.Response) -> str:
        try:
            body = resp.json()
            err = body.get("error")
            if isinstance(err, dict):
                return str(err.get("message") or err)
            if err:
                return str(err)
            if body.get("error_description"):
                return str(body["error_description"])
            if body.get("message"):
                return str(body["message"])
        except Exception:
            pass
        return f"HTTP {resp.status_code}"

    async def list_companies(self) -> list[dict]:
        self.validate_token()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.BASE_URL}/user/companies",
                headers=self._headers(),
            )
            if resp.status_code == 401:
                raise ValueError(
                    "Access Token Fatture in Cloud non valido o scaduto (401)."
                )
            if not resp.is_success:
                raise ValueError(
                    f"Errore Fatture in Cloud ({resp.status_code}): {self._extract_error(resp)}"
                )
            return resp.json().get("data", {}).get("companies", [])

    async def test_connection(self) -> dict:
        self.validate_config()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.BASE_URL}/c/{self.company_id}/company/info",
                headers=self._headers(),
            )
            if resp.is_success:
                return resp.json().get("data", {})

            if resp.status_code in (401, 403, 404):
                companies = await self.list_companies()
                available = ", ".join(
                    f"{c.get('id')} ({c.get('name', 'Azienda')})" for c in companies
                )
                matched_vat = any(
                    str(c.get("vat_number") or "").strip() == self.company_id
                    or str(c.get("tax_code") or "").strip() == self.company_id
                    for c in companies
                )
                if matched_vat:
                    raise ValueError(
                        f"Company ID '{self.company_id}' non valido: hai inserito la Partita IVA/Codice Fiscale. "
                        f"Usa l'ID numerico azienda: {available or 'nessuna azienda trovata'}."
                    )
                if available:
                    raise ValueError(
                        f"Company ID '{self.company_id}' non autorizzato o errato ({resp.status_code}). "
                        f"Company ID disponibili per questo token: {available}."
                    )
                raise ValueError(
                    f"Accesso negato per Company ID '{self.company_id}' ({resp.status_code}): {self._extract_error(resp)}"
                )

            raise ValueError(
                f"Errore Fatture in Cloud ({resp.status_code}): {self._extract_error(resp)}"
            )

    async def list_clients(self) -> list[FicClientInfo]:
        self.validate_config()
        clients: list[FicClientInfo] = []
        page = 1
        async with httpx.AsyncClient(timeout=25.0) as client:
            while True:
                resp = await client.get(
                    f"{self.BASE_URL}/c/{self.company_id}/entities/clients",
                    headers=self._headers(),
                    params={"page": page, "per_page": 100},
                )
                resp.raise_for_status()
                body = resp.json()
                for row in body.get("data", []):
                    clients.append(
                        FicClientInfo(
                            fic_id=int(row["id"]),
                            name=str(row.get("name") or f"Cliente #{row['id']}"),
                            vat_number=row.get("vat_number") or None,
                            tax_code=row.get("tax_code") or None,
                            email=row.get("email") or None,
                            phone=row.get("phone") or None,
                            address=row.get("address_street") or None,
                            city=row.get("address_city") or None,
                            country=row.get("country") or None,
                        )
                    )
                last_page = body.get("last_page") or 1
                if page >= int(last_page):
                    break
                page += 1
        return clients
