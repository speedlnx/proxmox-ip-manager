from dataclasses import dataclass
import ipaddress
import httpx

from app.schemas.schemas import IntegrationSettingsOut


@dataclass
class ProxmoxVmInfo:
    vmid: int
    node: str
    vm_type: str  # "qemu" | "lxc"
    name: str
    status: str
    cpu_cores: int | None = None
    memory_mb: int | None = None
    disk_gb: float | None = None
    private_ip: str | None = None


def _is_usable_ipv4(ip_str: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(ip_str.split("/")[0].strip())
        return not (ip.is_loopback or ip.is_link_local or ip.is_unspecified)
    except ValueError:
        return False


class ProxmoxClient:
    """Async client for Proxmox VE REST API using API Token authentication."""

    def __init__(self, cfg: IntegrationSettingsOut):
        self.base_url = cfg.proxmox_host.rstrip("/")
        self.token_id = cfg.proxmox_token_id.strip()
        self.token_secret = cfg.proxmox_token_secret.strip()
        self.verify_ssl = cfg.proxmox_verify_ssl

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"PVEAPIToken={self.token_id}={self.token_secret}"}

    def validate_config(self) -> None:
        if not self.base_url or not self.token_id or not self.token_secret:
            raise ValueError("Configurazione Proxmox incompleta: imposta Host, Token ID e Token Secret.")

    async def test_connection(self) -> dict:
        self.validate_config()
        async with httpx.AsyncClient(verify=self.verify_ssl, timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/api2/json/version", headers=self._headers())
            resp.raise_for_status()
            return resp.json().get("data", {})

    async def _fetch_qemu_ip(self, client: httpx.AsyncClient, node: str, vmid: int) -> str | None:
        try:
            resp = await client.get(
                f"{self.base_url}/api2/json/nodes/{node}/qemu/{vmid}/agent/network-get-interfaces",
                headers=self._headers(),
            )
            if resp.status_code != 200:
                return None
            interfaces = resp.json().get("data", {}).get("result", [])
            for iface in interfaces:
                if iface.get("name") == "lo":
                    continue
                for addr in iface.get("ip-addresses", []):
                    if addr.get("ip-address-type") == "ipv4":
                        candidate = addr.get("ip-address", "")
                        if _is_usable_ipv4(candidate):
                            return candidate
        except Exception:
            return None
        return None

    async def _fetch_lxc_ip(self, client: httpx.AsyncClient, node: str, vmid: int) -> str | None:
        try:
            resp = await client.get(
                f"{self.base_url}/api2/json/nodes/{node}/lxc/{vmid}/interfaces",
                headers=self._headers(),
            )
            if resp.status_code != 200:
                return None
            interfaces = resp.json().get("data", [])
            for iface in interfaces:
                if iface.get("name") == "lo":
                    continue
                inet = iface.get("inet") or ""
                if inet and _is_usable_ipv4(inet):
                    return inet.split("/")[0].strip()
        except Exception:
            return None
        return None

    async def list_vms_and_containers(self) -> list[ProxmoxVmInfo]:
        self.validate_config()
        results: list[ProxmoxVmInfo] = []
        async with httpx.AsyncClient(verify=self.verify_ssl, timeout=20.0) as client:
            resp = await client.get(
                f"{self.base_url}/api2/json/cluster/resources",
                params={"type": "vm"},
                headers=self._headers(),
            )
            resp.raise_for_status()
            items = resp.json().get("data", [])

            for item in items:
                vm_type = item.get("type")
                if vm_type not in {"qemu", "lxc"}:
                    continue
                if item.get("template"):
                    continue

                vmid = int(item["vmid"])
                node = str(item["node"])
                status = str(item.get("status", "unknown"))
                name = str(item.get("name") or f"{vm_type}-{vmid}")
                maxmem = item.get("maxmem")
                maxdisk = item.get("maxdisk")

                private_ip = None
                if status == "running":
                    if vm_type == "qemu":
                        private_ip = await self._fetch_qemu_ip(client, node, vmid)
                    else:
                        private_ip = await self._fetch_lxc_ip(client, node, vmid)

                results.append(
                    ProxmoxVmInfo(
                        vmid=vmid,
                        node=node,
                        vm_type=vm_type,
                        name=name,
                        status=status,
                        cpu_cores=item.get("maxcpu"),
                        memory_mb=round(maxmem / (1024 * 1024)) if maxmem else None,
                        disk_gb=round(maxdisk / (1024**3), 1) if maxdisk else None,
                        private_ip=private_ip,
                    )
                )
        return results
