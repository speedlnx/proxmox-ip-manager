from dataclasses import dataclass
import httpx

from app.schemas.schemas import IntegrationSettingsOut


@dataclass
class CfDnsRecordInfo:
    zone_id: str
    zone_name: str
    record_id: str
    record_name: str
    record_type: str
    content: str
    proxied: bool
    ttl: int


class CloudflareClient:
    """Async client for Cloudflare API v4."""

    BASE_URL = "https://api.cloudflare.com/client/v4"

    def __init__(self, cfg: IntegrationSettingsOut):
        token = cfg.cloudflare_api_token.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        self.api_token = token

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def validate_config(self) -> None:
        if not self.api_token:
            raise ValueError("Configurazione Cloudflare incompleta: imposta l'API Token.")

    @staticmethod
    def _extract_error(resp: httpx.Response) -> str:
        try:
            body = resp.json()
            errors = body.get("errors") or []
            if errors and isinstance(errors, list):
                msgs = [str(e.get("message") or e) for e in errors]
                return "; ".join(msgs)
        except Exception:
            pass
        return f"HTTP {resp.status_code}"

    async def test_connection(self) -> dict:
        self.validate_config()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.BASE_URL}/zones",
                headers=self._headers(),
                params={"per_page": 1},
            )
            if not resp.is_success:
                raise ValueError(f"Errore Cloudflare ({resp.status_code}): {self._extract_error(resp)}")
            body = resp.json()
            if not body.get("success", False):
                raise ValueError(f"Errore Cloudflare: {self._extract_error(resp)}")
            info = body.get("result_info") or {}
            return {"total_zones": info.get("total_count", len(body.get("result", [])))}

    async def list_all_a_records(self) -> tuple[int, list[CfDnsRecordInfo]]:
        self.validate_config()
        zones: list[dict] = []
        records: list[CfDnsRecordInfo] = []
        async with httpx.AsyncClient(timeout=30.0) as client:
            page = 1
            while True:
                resp = await client.get(
                    f"{self.BASE_URL}/zones",
                    headers=self._headers(),
                    params={"page": page, "per_page": 50},
                )
                if not resp.is_success:
                    raise ValueError(f"Errore lettura zone Cloudflare: {self._extract_error(resp)}")
                body = resp.json()
                zones.extend(body.get("result") or [])
                info = body.get("result_info") or {}
                total_pages = int(info.get("total_pages") or 1)
                if page >= total_pages:
                    break
                page += 1

            for z in zones:
                zone_id = str(z["id"])
                zone_name = str(z.get("name") or zone_id)
                rec_page = 1
                while True:
                    r_resp = await client.get(
                        f"{self.BASE_URL}/zones/{zone_id}/dns_records",
                        headers=self._headers(),
                        params={"type": "A", "page": rec_page, "per_page": 100},
                    )
                    if not r_resp.is_success:
                        raise ValueError(
                            f"Errore lettura record DNS per {zone_name}: {self._extract_error(r_resp)}"
                        )
                    r_body = r_resp.json()
                    for row in r_body.get("result") or []:
                        records.append(
                            CfDnsRecordInfo(
                                zone_id=zone_id,
                                zone_name=zone_name,
                                record_id=str(row["id"]),
                                record_name=str(row.get("name") or ""),
                                record_type=str(row.get("type") or "A"),
                                content=str(row.get("content") or "").strip(),
                                proxied=bool(row.get("proxied", False)),
                                ttl=int(row.get("ttl") or 1),
                            )
                        )
                    r_info = r_body.get("result_info") or {}
                    r_total_pages = int(r_info.get("total_pages") or 1)
                    if rec_page >= r_total_pages:
                        break
                    rec_page += 1

        return len(zones), records

    async def update_dns_record_content(self, zone_id: str, record_id: str, new_ip: str) -> dict:
        self.validate_config()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.patch(
                f"{self.BASE_URL}/zones/{zone_id}/dns_records/{record_id}",
                headers=self._headers(),
                json={"content": new_ip},
            )
            if not resp.is_success:
                raise ValueError(f"Errore aggiornamento DNS Cloudflare: {self._extract_error(resp)}")
            body = resp.json()
            if not body.get("success", False):
                raise ValueError(f"Errore aggiornamento DNS Cloudflare: {self._extract_error(resp)}")
            return body.get("result") or {}
