from dataclasses import dataclass
import ssl
import httpx
import routeros_api

from app.schemas.schemas import IntegrationSettingsOut


@dataclass
class MikrotikAssignmentResult:
    address_id: str | None
    dstnat_id: str | None
    srcnat_id: str | None


class MikrotikClient:
    """Client for MikroTik RouterOS supporting both REST API (v7+) and binary API (8728/8729)."""

    def __init__(self, cfg: IntegrationSettingsOut):
        self.host = cfg.mikrotik_host.strip()
        self.port = cfg.mikrotik_port
        self.use_rest = cfg.mikrotik_use_rest
        self.rest_url = cfg.mikrotik_rest_url.rstrip("/")
        self.username = cfg.mikrotik_username.strip()
        self.password = cfg.mikrotik_password
        self.use_ssl = cfg.mikrotik_use_ssl
        self.verify_ssl = cfg.mikrotik_verify_ssl
        self.default_interface = cfg.mikrotik_default_interface or "ether1"

    def validate_config(self) -> None:
        if self.use_rest:
            if not self.rest_url or not self.username:
                raise ValueError("Configurazione MikroTik REST incompleta: imposta REST URL e Username.")
        else:
            if not self.host or not self.username:
                raise ValueError("Configurazione MikroTik API incompleta: imposta Host e Username.")

    def _rest_base(self) -> str:
        if self.rest_url:
            return self.rest_url
        scheme = "https" if self.use_ssl else "http"
        return f"{scheme}://{self.host}/rest"

    def _create_pool(self) -> routeros_api.RouterOsApiPool:
        ssl_context = None
        if self.use_ssl and not self.verify_ssl:
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
        return routeros_api.RouterOsApiPool(
            self.host,
            username=self.username,
            password=self.password,
            port=self.port,
            use_ssl=self.use_ssl,
            ssl_verify=self.verify_ssl,
            ssl_verify_hostname=self.verify_ssl,
            ssl_context=ssl_context,
            plaintext_login=True,
        )

    def test_connection(self) -> dict:
        self.validate_config()
        if self.use_rest:
            with httpx.Client(
                auth=(self.username, self.password),
                verify=self.verify_ssl,
                timeout=15.0,
            ) as client:
                resp = client.get(f"{self._rest_base()}/system/resource")
                resp.raise_for_status()
                return resp.json()

        pool = self._create_pool()
        try:
            api = pool.get_api()
            res = api.get_resource("/system/resource").get()
            return res[0] if res else {}
        finally:
            pool.disconnect()

    def configure_public_ip(
        self,
        public_ip: str,
        prefix_length: int,
        network: str,
        interface: str,
        private_ip: str,
        vm_name: str,
        vmid: int,
        address_mode: str = "standard",
        manual_network: str | None = None,
    ) -> MikrotikAssignmentResult:
        """
        Configure public IP on MikroTik:
        1) Add public IP to /ip/address (standard IP/mask + subnet network, or IP without mask + manual network)
        2) Add two netmap rules in /ip/firewall/nat (dstnat inbound & srcnat outbound)
        """
        self.validate_config()
        iface = interface or self.default_interface
        if address_mode == "manual_network":
            if not manual_network:
                raise ValueError("Specifica l'IP di network manuale per MikroTik.")
            addr_str = public_ip
            net_str = manual_network
        else:
            addr_str = f"{public_ip}/{prefix_length}"
            net_str = network

        addr_payload = {
            "address": addr_str,
            "network": net_str,
            "interface": iface,
            "comment": f"PVE-Manager: {vm_name} (VMID {vmid})",
        }
        dstnat_payload = {
            "chain": "dstnat",
            "dst-address": public_ip,
            "action": "netmap",
            "to-addresses": private_ip,
            "comment": f"PVE-Manager IN: {vm_name} ({public_ip} -> {private_ip})",
        }
        srcnat_payload = {
            "chain": "srcnat",
            "src-address": private_ip,
            "action": "netmap",
            "to-addresses": public_ip,
            "comment": f"PVE-Manager OUT: {vm_name} ({private_ip} -> {public_ip})",
        }

        if self.use_rest:
            return self._configure_via_rest(addr_payload, dstnat_payload, srcnat_payload)
        return self._configure_via_api(addr_payload, dstnat_payload, srcnat_payload)

    def _configure_via_rest(
        self, addr_payload: dict, dstnat_payload: dict, srcnat_payload: dict
    ) -> MikrotikAssignmentResult:
        base = self._rest_base()
        with httpx.Client(
            auth=(self.username, self.password),
            verify=self.verify_ssl,
            timeout=20.0,
        ) as client:
            r_addr = client.put(f"{base}/ip/address", json=addr_payload)
            r_addr.raise_for_status()
            addr_id = r_addr.json().get(".id")

            try:
                existing_nat_resp = client.get(f"{base}/ip/firewall/nat")
                existing_nat_resp.raise_for_status()
                existing_nat = existing_nat_resp.json()
                place_before_id = (
                    existing_nat[1].get(".id")
                    if isinstance(existing_nat, list) and len(existing_nat) > 1
                    else None
                )

                dst_body = {**dstnat_payload, **({"place-before": place_before_id} if place_before_id else {})}
                r_dst = client.put(f"{base}/ip/firewall/nat", json=dst_body)
                r_dst.raise_for_status()
                dst_id = r_dst.json().get(".id")

                src_body = {**srcnat_payload, **({"place-before": place_before_id} if place_before_id else {})}
                r_src = client.put(f"{base}/ip/firewall/nat", json=src_body)
                r_src.raise_for_status()
                src_id = r_src.json().get(".id")
            except Exception:
                # Rollback partially created rules
                if addr_id:
                    client.delete(f"{base}/ip/address/{addr_id}")
                raise

            return MikrotikAssignmentResult(address_id=addr_id, dstnat_id=dst_id, srcnat_id=src_id)

    def _configure_via_api(
        self, addr_payload: dict, dstnat_payload: dict, srcnat_payload: dict
    ) -> MikrotikAssignmentResult:
        pool = self._create_pool()
        try:
            api = pool.get_api()
            ip_addr_res = api.get_resource("/ip/address")
            nat_res = api.get_resource("/ip/firewall/nat")

            addr_id = self._extract_id(ip_addr_res.add(**addr_payload))
            if not addr_id:
                candidates = [addr_payload["address"]]
                if "/" not in addr_payload["address"]:
                    candidates.append(f"{addr_payload['address']}/32")
                for cand in candidates:
                    matches = ip_addr_res.get(address=cand)
                    if matches:
                        addr_id = matches[0].get("id")
                        break

            existing_nat = nat_res.get()
            place_before_id = (
                (existing_nat[1].get("id") or existing_nat[1].get(".id"))
                if isinstance(existing_nat, list) and len(existing_nat) > 1
                else None
            )

            dst_body = {**dstnat_payload, **({"place-before": place_before_id} if place_before_id else {})}
            dst_id = self._extract_id(nat_res.add(**dst_body))
            if not dst_id:
                matches = nat_res.get(comment=dstnat_payload["comment"])
                dst_id = matches[0].get("id") if matches else None

            src_body = {**srcnat_payload, **({"place-before": place_before_id} if place_before_id else {})}
            src_id = self._extract_id(nat_res.add(**src_body))
            if not src_id:
                matches = nat_res.get(comment=srcnat_payload["comment"])
                src_id = matches[0].get("id") if matches else None

            return MikrotikAssignmentResult(address_id=addr_id, dstnat_id=dst_id, srcnat_id=src_id)
        finally:
            pool.disconnect()

    @staticmethod
    def _extract_id(result) -> str | None:
        if isinstance(result, dict):
            return result.get("ret") or result.get(".id") or result.get("id")
        if isinstance(result, list) and result:
            first = result[0]
            if isinstance(first, dict):
                return first.get("ret") or first.get(".id") or first.get("id")
        if isinstance(result, str):
            return result
        return None

    @staticmethod
    def _safe_api_remove(resource, item_id: str) -> bool:
        try:
            resource.remove(id=item_id)
            return True
        except Exception as exc:
            if "no such item" not in str(exc).lower():
                raise
            return False

    @staticmethod
    def _safe_rest_delete(client: httpx.Client, url: str) -> bool:
        resp = client.delete(url)
        if resp.status_code == 404:
            return False
        resp.raise_for_status()
        return True

    @staticmethod
    def _nat_matches_ip_and_comment(row: dict, public_ip: str) -> bool:
        comment = str(row.get("comment") or "")
        if "PVE-Manager" not in comment:
            return False
        return (
            public_ip in comment
            or str(row.get("dst-address") or "").split("/")[0] == public_ip
            or str(row.get("to-addresses") or "").split("/")[0] == public_ip
        )

    @staticmethod
    def _addr_matches_ip(row: dict, public_ip: str, prefix_length: int | None) -> bool:
        addr = str(row.get("address") or "")
        candidates = {public_ip, f"{public_ip}/32"}
        if prefix_length:
            candidates.add(f"{public_ip}/{prefix_length}")
        if addr in candidates:
            return True
        comment = str(row.get("comment") or "")
        return "PVE-Manager" in comment and addr.split("/")[0] == public_ip

    def remove_public_ip(
        self,
        address_id: str | None,
        dstnat_id: str | None,
        srcnat_id: str | None,
        public_ip: str | None = None,
        prefix_length: int | None = None,
    ) -> None:
        """Remove /ip/address and both /ip/firewall/nat netmap rules from MikroTik."""
        self.validate_config()
        if self.use_rest:
            base = self._rest_base()
            with httpx.Client(
                auth=(self.username, self.password),
                verify=self.verify_ssl,
                timeout=20.0,
            ) as client:
                addr_removed = (
                    self._safe_rest_delete(client, f"{base}/ip/address/{address_id}")
                    if address_id
                    else False
                )
                if not addr_removed and public_ip:
                    r_addr = client.get(f"{base}/ip/address")
                    r_addr.raise_for_status()
                    for row in r_addr.json():
                        rid = row.get(".id")
                        if rid and self._addr_matches_ip(row, public_ip, prefix_length):
                            self._safe_rest_delete(client, f"{base}/ip/address/{rid}")

                dst_removed = (
                    self._safe_rest_delete(client, f"{base}/ip/firewall/nat/{dstnat_id}")
                    if dstnat_id
                    else False
                )
                src_removed = (
                    self._safe_rest_delete(client, f"{base}/ip/firewall/nat/{srcnat_id}")
                    if srcnat_id
                    else False
                )
                if (not dst_removed or not src_removed) and public_ip:
                    r_nat = client.get(f"{base}/ip/firewall/nat")
                    r_nat.raise_for_status()
                    for row in r_nat.json():
                        rid = row.get(".id")
                        if rid and self._nat_matches_ip_and_comment(row, public_ip):
                            self._safe_rest_delete(client, f"{base}/ip/firewall/nat/{rid}")
            return

        pool = self._create_pool()
        try:
            api = pool.get_api()
            ip_addr_res = api.get_resource("/ip/address")
            nat_res = api.get_resource("/ip/firewall/nat")

            addr_removed = self._safe_api_remove(ip_addr_res, address_id) if address_id else False
            if not addr_removed and public_ip:
                for row in ip_addr_res.get():
                    rid = row.get("id") or row.get(".id")
                    if rid and self._addr_matches_ip(row, public_ip, prefix_length):
                        self._safe_api_remove(ip_addr_res, rid)

            dst_removed = self._safe_api_remove(nat_res, dstnat_id) if dstnat_id else False
            src_removed = self._safe_api_remove(nat_res, srcnat_id) if srcnat_id else False
            if (not dst_removed or not src_removed) and public_ip:
                for row in nat_res.get():
                    rid = row.get("id") or row.get(".id")
                    if rid and self._nat_matches_ip_and_comment(row, public_ip):
                        self._safe_api_remove(nat_res, rid)
        finally:
            pool.disconnect()
