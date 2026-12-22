import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import difflib
import hashlib
import logging
from pathlib import Path
import re
import ssl
from typing import Any

from urllib.parse import urlparse

import httpx
import routeros_api
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import CustomerRouter, RouterChangeEvent, RouterConfigBackup
from app.schemas.schemas import (
    CustomerRouterOut,
    RouterBatchCheckResult,
    RouterChangeEventOut,
    RouterCheckResult,
    RouterConfigBackupOut,
)
from app.services.settings_service import log_audit

logger = logging.getLogger(__name__)

# RouterOS sections read via API/REST to build a deterministic configuration snapshot.
ROUTEROS_CONFIG_SECTIONS: list[tuple[str, str]] = [
    ("system_identity", "/system/identity"),
    ("system_ntp_client", "/system/ntp/client"),
    ("interface", "/interface"),
    ("interface_bridge", "/interface/bridge"),
    ("interface_bridge_port", "/interface/bridge/port"),
    ("interface_vlan", "/interface/vlan"),
    ("interface_wireguard", "/interface/wireguard"),
    ("interface_wireguard_peers", "/interface/wireguard/peers"),
    ("interface_list", "/interface/list"),
    ("interface_list_member", "/interface/list/member"),
    ("ip_address", "/ip/address"),
    ("ip_route", "/ip/route"),
    ("ip_dns", "/ip/dns"),
    ("ip_dns_static", "/ip/dns/static"),
    ("ip_pool", "/ip/pool"),
    ("ip_dhcp_server", "/ip/dhcp-server"),
    ("ip_dhcp_server_network", "/ip/dhcp-server/network"),
    ("ip_dhcp_server_lease", "/ip/dhcp-server/lease"),
    ("ip_firewall_filter", "/ip/firewall/filter"),
    ("ip_firewall_nat", "/ip/firewall/nat"),
    ("ip_firewall_mangle", "/ip/firewall/mangle"),
    ("ip_firewall_address_list", "/ip/firewall/address-list"),
    ("ip_service", "/ip/service"),
    ("ip_ipsec_peer", "/ip/ipsec/peer"),
    ("ip_ipsec_policy", "/ip/ipsec/policy"),
    ("ip_ipsec_identity", "/ip/ipsec/identity"),
    ("ppp_profile", "/ppp/profile"),
    ("ppp_secret", "/ppp/secret"),
    ("user", "/user"),
    ("system_scheduler", "/system/scheduler"),
    ("system_script", "/system/script"),
]

# Volatile/runtime attributes ignored so traffic counters or uptimes don't trigger false diffs.
VOLATILE_FIELDS = {
    "id",
    ".id",
    ".nextid",
    "nextid",
    "bytes",
    "packets",
    "uptime",
    "tx-byte",
    "rx-byte",
    "tx-packet",
    "rx-packet",
    "tx-drop",
    "rx-drop",
    "tx-queue-drop",
    "rx-queue-drop",
    "fp-rps-drop",
    "tx-error",
    "rx-error",
    "fp-rx-byte",
    "fp-tx-byte",
    "fp-rx-packet",
    "fp-tx-packet",
    "last-link-up-time",
    "last-link-down-time",
    "link-downs",
    "running",
    "dynamic",
    "invalid",
    "active",
    "inactive",
    "last-seen",
    "expires-after",
    "creation-time",
    "actual-mtu",
    "last-logged-in",
    "next-run",
    "run-count",
    "last-started",
    "time",
    "date",
    "gmt-offset",
    "dst-active",
    "active-peers",
    "last-handshake",
    "current-tx-bytes",
    "current-rx-bytes",
    "status",
    # NTP runtime
    "freq-drift",
    "synced-server",
    "synced-stratum",
    "system-offset",
    # DNS runtime
    "cache-used",
    "dynamic-servers",
    # IP Pool runtime counters
    "available",
    "used",
    "total",
    # Bridge / STP runtime state
    "debug-info",
    "designated-bridge-id",
    "designated-cost",
    "designated-port-id",
    "discard-transitions",
    "forward-transitions",
    "forwarding",
    "learning",
    "hw-offload-group",
    "last-topology-change",
    "topology-changes",
    "rx-bpdu",
    "rx-tc",
    "tx-bpdu",
    "tx-tc",
    "edge-port",
    "point-to-point-port",
    "actual-path-cost",
    "external-fdb-status",
    "mvrp-applicant-state",
    "mvrp-registrar-state",
    "port-id",
    "role",
    "root-path-cost",
    # WireGuard / DHCP lease runtime
    "rx",
    "tx",
    "current-endpoint-address",
    "current-endpoint-port",
    "active-address",
    "active-mac-address",
    "active-client-id",
    "active-server",
    "host-name",
}

_VOLATILE_SUFFIXES = (
    "-byte",
    "-bytes",
    "-packet",
    "-packets",
    "-drop",
    "-drops",
    "-error",
    "-errors",
)

_SCHEDULER_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}$")


def resolve_backups_dir() -> Path:
    """Resolve and ensure the local directory where router config backups are stored on disk."""
    configured = settings.router_backups_dir.strip()
    if configured:
        target = Path(configured)
    elif settings.database_url.startswith("sqlite:///"):
        raw_path = settings.database_url.removeprefix("sqlite:///")
        db_file = Path(raw_path)
        if db_file.name and db_file.parent != Path("."):
            target = db_file.parent / "router_backups"
        else:
            target = Path("./data/router_backups")
    else:
        target = Path("./data/router_backups")

    target.mkdir(parents=True, exist_ok=True)
    return target


def hash_config_text(config_text: str) -> str:
    return hashlib.sha256(config_text.encode("utf-8")).hexdigest()


def _is_truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"true", "yes", "1"}


def _clean_mikrotik_item(item: dict[str, Any], path: str = "") -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key in sorted(item.keys()):
        low_key = key.lower()
        if low_key in VOLATILE_FIELDS or low_key.endswith(_VOLATILE_SUFFIXES):
            continue
        val = item[key]
        if val is None or val == "":
            continue
        if path == "/system/scheduler" and low_key == "comment" and _SCHEDULER_TIMESTAMP_RE.match(str(val).strip()):
            continue
        if isinstance(val, bool):
            cleaned[key] = "yes" if val else "no"
        elif isinstance(val, (list, dict)):
            cleaned[key] = str(val)
        else:
            cleaned[key] = str(val)
    return cleaned


def _format_rsc_value(val: str) -> str:
    if any(ch in val for ch in (' ', '\t', '\n', '"', '=', ';', '#')):
        escaped = val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    return val


def normalize_mikrotik_sections(
    sections: dict[str, list[dict[str, Any]] | dict[str, Any]],
    identity: str | None = None,
    firmware_version: str | None = None,
) -> str:
    """Serialize RouterOS API sections into a deterministic, human-readable .rsc-like snapshot."""
    lines: list[str] = [
        "# MikroTik RouterOS API Configuration Snapshot",
    ]
    if identity:
        lines.append(f"# Identity: {identity}")
    if firmware_version:
        lines.append(f"# RouterOS: {firmware_version}")

    for _, path in ROUTEROS_CONFIG_SECTIONS:
        raw = sections.get(path)
        if raw is None:
            continue
        items = [raw] if isinstance(raw, dict) else list(raw)
        normalized_rows: list[str] = []
        for row in items:
            if not isinstance(row, dict):
                continue
            if _is_truthy(row.get("dynamic", False)):
                continue
            cleaned = _clean_mikrotik_item(row, path=path)
            if not cleaned:
                continue
            attrs = " ".join(f"{k}={_format_rsc_value(v)}" for k, v in cleaned.items())
            normalized_rows.append(attrs)

        if not normalized_rows:
            continue

        # Sort lines deterministically unless order matters (firewall/nat/mangle/route)
        if not path.startswith("/ip/firewall/") and path != "/ip/route":
            normalized_rows.sort()

        lines.append("")
        lines.append(path)
        for attrs in normalized_rows:
            lines.append(f"  {attrs}")

    return "\n".join(lines).strip() + "\n"


def compute_config_diff(
    old_text: str,
    new_text: str,
    from_label: str = "saved",
    to_label: str = "current",
) -> tuple[str, int, int, str]:
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=from_label,
            tofile=to_label,
            n=3,
        )
    )
    diff_text = "".join(diff_lines)
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    if added == 0 and removed == 0:
        summary = "Nessuna differenza rilevata"
    else:
        summary = f"+{added} / -{removed} righe modificate"
    return diff_text, added, removed, summary


@dataclass
class MikrotikConfigSnapshot:
    identity: str | None
    firmware_version: str | None
    board_name: str | None
    config_text: str
    config_hash: str
    sections_read: int


class MikrotikConfigReader:
    """Read-only client to test connectivity and export configuration snapshots from customer MikroTik routers."""

    def __init__(self, router: CustomerRouter):
        self.router = router
        self.host = (router.management_host or "").strip()
        self.port = router.management_port or (443 if router.api_protocol == "routeros_rest" else 8728)
        self.use_rest = router.api_protocol == "routeros_rest"
        self.rest_url = (router.rest_url or "").strip().rstrip("/")
        self.username = (router.username or "").strip()
        self.password = router.password or ""
        self.use_ssl = bool(router.use_ssl)
        self.verify_ssl = bool(router.verify_ssl)

    def validate_config(self) -> None:
        if self.router.vendor != "mikrotik":
            raise ValueError(
                f"La lettura automatica via API è supportata solo per router MikroTik (vendor attuale: {self.router.vendor})."
            )
        if self.use_rest:
            if (not self.rest_url and not self.host) or not self.username:
                raise ValueError("Configurazione MikroTik REST incompleta: imposta Host/REST URL e Username.")
        elif self.router.api_protocol == "routeros_api":
            if not self.host or not self.username:
                raise ValueError("Configurazione MikroTik API incompleta: imposta Host e Username.")
        else:
            raise ValueError(
                f"Il protocollo '{self.router.api_protocol}' non supporta il polling automatico MikroTik; seleziona RouterOS API o RouterOS REST."
            )

    def _rest_base(self) -> str:
        if self.rest_url:
            return self.rest_url
        scheme = "https" if self.use_ssl else "http"
        port_part = f":{self.port}" if self.port and self.port not in (80, 443) else ""
        return f"{scheme}://{self.host}{port_part}/rest"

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

    def test_connection(self) -> dict[str, Any]:
        self.validate_config()
        if self.use_rest:
            base = self._rest_base()
            with httpx.Client(
                auth=(self.username, self.password),
                verify=self.verify_ssl,
                timeout=15.0,
            ) as client:
                r_res = client.get(f"{base}/system/resource")
                r_res.raise_for_status()
                resource = r_res.json()
                identity = None
                rb_model = None
                rb_serial = None
                try:
                    r_id = client.get(f"{base}/system/identity")
                    if r_id.status_code == 200:
                        id_data = r_id.json()
                        if isinstance(id_data, dict):
                            identity = id_data.get("name")
                        elif isinstance(id_data, list) and id_data:
                            identity = id_data[0].get("name")
                except Exception:
                    pass
                try:
                    r_rb = client.get(f"{base}/system/routerboard")
                    if r_rb.status_code == 200:
                        rb_data = r_rb.json()
                        if isinstance(rb_data, list) and rb_data:
                            rb_data = rb_data[0]
                        if isinstance(rb_data, dict):
                            rb_model = rb_data.get("model") or None
                            rb_serial = rb_data.get("serial-number") or None
                except Exception:
                    pass
                board_name = resource.get("board-name") if isinstance(resource, dict) else None
                return {
                    "identity": identity,
                    "version": resource.get("version") if isinstance(resource, dict) else None,
                    "board_name": board_name,
                    "model": rb_model or board_name,
                    "serial_number": rb_serial,
                    "architecture": resource.get("architecture-name") if isinstance(resource, dict) else None,
                    "uptime": resource.get("uptime") if isinstance(resource, dict) else None,
                }

        pool = self._create_pool()
        try:
            api = pool.get_api()
            res_list = api.get_resource("/system/resource").get()
            resource = res_list[0] if res_list else {}
            identity = None
            rb_model = None
            rb_serial = None
            try:
                id_list = api.get_resource("/system/identity").get()
                if id_list:
                    identity = id_list[0].get("name")
            except Exception:
                pass
            try:
                rb_list = api.get_resource("/system/routerboard").get()
                if rb_list:
                    rb_model = rb_list[0].get("model") or None
                    rb_serial = rb_list[0].get("serial-number") or None
            except Exception:
                pass
            board_name = resource.get("board-name")
            return {
                "identity": identity,
                "version": resource.get("version"),
                "board_name": board_name,
                "model": rb_model or board_name,
                "serial_number": rb_serial,
                "architecture": resource.get("architecture-name"),
                "uptime": resource.get("uptime"),
            }
        finally:
            pool.disconnect()

    def fetch_config_snapshot(self) -> MikrotikConfigSnapshot:
        self.validate_config()
        sections: dict[str, list[dict[str, Any]] | dict[str, Any]] = {}
        identity: str | None = None
        firmware_version: str | None = None
        board_name: str | None = None
        sections_read = 0

        if self.use_rest:
            base = self._rest_base()
            with httpx.Client(
                auth=(self.username, self.password),
                verify=self.verify_ssl,
                timeout=20.0,
            ) as client:
                r_res = client.get(f"{base}/system/resource")
                r_res.raise_for_status()
                resource = r_res.json()
                if isinstance(resource, dict):
                    firmware_version = resource.get("version")
                    board_name = resource.get("board-name")
                try:
                    r_rb = client.get(f"{base}/system/routerboard")
                    if r_rb.status_code == 200:
                        rb_data = r_rb.json()
                        if isinstance(rb_data, list) and rb_data:
                            rb_data = rb_data[0]
                        if isinstance(rb_data, dict) and rb_data.get("model"):
                            board_name = rb_data.get("model")
                except Exception:
                    pass

                for _, path in ROUTEROS_CONFIG_SECTIONS:
                    try:
                        resp = client.get(f"{base}{path}")
                        if resp.status_code == 200:
                            data = resp.json()
                            sections[path] = data
                            sections_read += 1
                    except Exception:
                        continue
        else:
            pool = self._create_pool()
            try:
                api = pool.get_api()
                res_list = api.get_resource("/system/resource").get()
                if res_list:
                    firmware_version = res_list[0].get("version")
                    board_name = res_list[0].get("board-name")
                try:
                    rb_list = api.get_resource("/system/routerboard").get()
                    if rb_list and rb_list[0].get("model"):
                        board_name = rb_list[0].get("model")
                except Exception:
                    pass

                for _, path in ROUTEROS_CONFIG_SECTIONS:
                    try:
                        data = api.get_resource(path).get()
                        sections[path] = data
                        sections_read += 1
                    except Exception:
                        continue
            finally:
                pool.disconnect()

        id_section = sections.get("/system/identity")
        if isinstance(id_section, dict):
            identity = id_section.get("name")
        elif isinstance(id_section, list) and id_section and isinstance(id_section[0], dict):
            identity = id_section[0].get("name")

        config_text = normalize_mikrotik_sections(
            sections=sections,
            identity=identity,
            firmware_version=firmware_version,
        )
        return MikrotikConfigSnapshot(
            identity=identity,
            firmware_version=firmware_version,
            board_name=board_name,
            config_text=config_text,
            config_hash=hash_config_text(config_text),
            sections_read=sections_read,
        )


UNIFI_CONFIG_ENDPOINTS: list[tuple[str, str]] = [
    ("networkconf", "rest/networkconf"),
    ("portforward", "rest/portforward"),
    ("firewallrule", "rest/firewallrule"),
    ("firewallgroup", "rest/firewallgroup"),
    ("routing", "rest/routing"),
    ("dynamicdns", "rest/dynamicdns"),
    ("wlanconf", "rest/wlanconf"),
]

UNIFI_VOLATILE_FIELDS = {
    "_id",
    "site_id",
    "attr_hidden_id",
    "attr_no_delete",
    "attr_no_edit",
    "last_seen",
    "uptime",
    "tx_bytes",
    "rx_bytes",
}


class UniFiConfigReader:
    """Read-only client to test connectivity and export config snapshots from Ubiquiti UniFi gateways/controllers."""

    def __init__(self, router: CustomerRouter):
        self.router = router
        self.host = (router.management_host or "").strip()
        self.port = router.management_port or 443
        self.rest_url = (router.rest_url or "").strip().rstrip("/")
        self.username = (router.username or "").strip()
        self.password = router.password or ""
        self.use_ssl = bool(router.use_ssl)
        self.verify_ssl = bool(router.verify_ssl)

    def validate_config(self) -> None:
        if self.router.vendor != "ubiquiti" or self.router.api_protocol != "unifi_api":
            raise ValueError("La lettura automatica UniFi richiede vendor 'ubiquiti' e protocollo 'unifi_api'.")
        if not self.rest_url and not self.host:
            raise ValueError("Configurazione UniFi incompleta: imposta Host/IP o URL.")
        if not self.password:
            raise ValueError("Configurazione UniFi incompleta: imposta Password (o API Key).")

    def _base_and_site(self) -> tuple[str, str]:
        site = "default"
        if self.rest_url:
            raw = self.rest_url
            if not raw.startswith("http://") and not raw.startswith("https://"):
                raw = f"{'https' if self.use_ssl else 'http'}://{raw}"
            parsed = urlparse(raw)
            base = f"{parsed.scheme}://{parsed.netloc}"
            m = re.search(r"/api/s/([^/]+)", parsed.path)
            if m:
                site = m.group(1)
            return base, site

        scheme = "https" if self.use_ssl else "http"
        port_part = f":{self.port}" if self.port and self.port not in (80, 443) else ""
        return f"{scheme}://{self.host}{port_part}", site

    def _login_and_prefix(self, client: httpx.Client) -> str:
        base, site = self._base_and_site()
        # API Key mode when username is omitted
        if not self.username and self.password:
            client.headers["X-API-KEY"] = self.password
            for prefix in (f"{base}/proxy/network/api/s/{site}", f"{base}/api/s/{site}"):
                r = client.get(f"{prefix}/stat/device")
                if r.status_code == 200:
                    return prefix
            raise ValueError("API Key UniFi non valida o endpoint non raggiungibile.")

        creds = {"username": self.username, "password": self.password}
        # 1. Try UniFi OS (UDM / UDM-Pro / UCG / UXG)
        r_os = client.post(f"{base}/api/auth/login", json=creds)
        if r_os.status_code == 200:
            csrf = r_os.headers.get("x-csrf-token")
            if csrf:
                client.headers["x-csrf-token"] = csrf
            return f"{base}/proxy/network/api/s/{site}"

        # 2. Fallback to Classic UniFi Network Controller (port 8443)
        if r_os.status_code in (404, 405):
            r_classic = client.post(f"{base}/api/login", json=creds)
            if r_classic.status_code == 200:
                return f"{base}/api/s/{site}"
            raise ValueError(f"Login UniFi Controller fallito ({r_classic.status_code}).")

        raise ValueError(f"Login UniFi OS fallito ({r_os.status_code}).")

    @staticmethod
    def _pick_gateway(devices: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not devices:
            return None
        for dev in devices:
            dtype = str(dev.get("type") or "").lower()
            model = str(dev.get("model") or "").upper()
            if dtype in {"udm", "ugw", "uxg"} or model.startswith(("UDM", "UCG", "UXG", "UGW", "USG")):
                return dev
        return devices[0]

    def test_connection(self) -> dict[str, Any]:
        self.validate_config()
        with httpx.Client(verify=self.verify_ssl, timeout=15.0) as client:
            prefix = self._login_and_prefix(client)
            r_dev = client.get(f"{prefix}/stat/device")
            r_dev.raise_for_status()
            devices = r_dev.json().get("data", [])
            gw = self._pick_gateway(devices) or {}
            wan1 = gw.get("wan1") if isinstance(gw.get("wan1"), dict) else {}
            model = gw.get("model") or gw.get("shortname")
            return {
                "identity": gw.get("name") or self.router.name,
                "version": gw.get("version"),
                "board_name": model,
                "model": model,
                "serial_number": gw.get("serial"),
                "wan_ip": wan1.get("ip") or gw.get("ip"),
            }

    @staticmethod
    def _normalize_unifi_sections(
        sections: dict[str, list[dict[str, Any]]],
        identity: str | None,
        firmware_version: str | None,
        model: str | None,
    ) -> str:
        lines: list[str] = ["# Ubiquiti UniFi API Configuration Snapshot"]
        if identity:
            lines.append(f"# Device: {identity}")
        if model:
            lines.append(f"# Model: {model}")
        if firmware_version:
            lines.append(f"# Firmware: {firmware_version}")

        for sec_name, _ in UNIFI_CONFIG_ENDPOINTS:
            rows = sections.get(sec_name) or []
            norm_rows: list[str] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                parts: list[str] = []
                for k in sorted(row.keys()):
                    if k.lower() in UNIFI_VOLATILE_FIELDS:
                        continue
                    v = row[k]
                    if v is None or v == "":
                        continue
                    if isinstance(v, bool):
                        parts.append(f"{k}={'yes' if v else 'no'}")
                    else:
                        parts.append(f"{k}={_format_rsc_value(str(v))}")
                if parts:
                    norm_rows.append(" ".join(parts))
            if not norm_rows:
                continue
            if sec_name not in {"firewallrule", "routing"}:
                norm_rows.sort()
            lines.append("")
            lines.append(f"[{sec_name}]")
            for r in norm_rows:
                lines.append(f"  {r}")
        return "\n".join(lines).strip() + "\n"

    def fetch_config_snapshot(self) -> MikrotikConfigSnapshot:
        self.validate_config()
        sections: dict[str, list[dict[str, Any]]] = {}
        sections_read = 0
        identity: str | None = None
        firmware_version: str | None = None
        model: str | None = None

        with httpx.Client(verify=self.verify_ssl, timeout=20.0) as client:
            prefix = self._login_and_prefix(client)
            r_dev = client.get(f"{prefix}/stat/device")
            if r_dev.status_code == 200:
                gw = self._pick_gateway(r_dev.json().get("data", [])) or {}
                identity = gw.get("name") or None
                firmware_version = gw.get("version") or None
                model = gw.get("model") or gw.get("shortname") or None

            for sec_name, endpoint in UNIFI_CONFIG_ENDPOINTS:
                try:
                    resp = client.get(f"{prefix}/{endpoint}")
                    if resp.status_code == 200:
                        data = resp.json().get("data", [])
                        if isinstance(data, list):
                            sections[sec_name] = data
                            sections_read += 1
                except Exception:
                    continue

        config_text = self._normalize_unifi_sections(sections, identity, firmware_version, model)
        return MikrotikConfigSnapshot(
            identity=identity,
            firmware_version=firmware_version,
            board_name=model,
            config_text=config_text,
            config_hash=hash_config_text(config_text),
            sections_read=sections_read,
        )


def get_router_config_reader(router: CustomerRouter) -> MikrotikConfigReader | UniFiConfigReader:
    if router.vendor == "ubiquiti":
        return UniFiConfigReader(router)
    return MikrotikConfigReader(router)


def save_local_backup_file(
    router_id: int,
    version: int,
    config_text: str,
    created_at: datetime,
    extension: str = "rsc",
) -> str:
    base_dir = resolve_backups_dir() / f"router_{router_id}"
    base_dir.mkdir(parents=True, exist_ok=True)
    ts = created_at.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"v{version:04d}_{ts}.{extension}"
    file_path = base_dir / filename
    file_path.write_text(config_text, encoding="utf-8")

    latest_path = base_dir / f"latest.{extension}"
    latest_path.write_text(config_text, encoding="utf-8")
    return str(file_path)


def create_router_backup(
    db: Session,
    router: CustomerRouter,
    config_text: str,
    source: str = "manual",
    config_format: str = "routeros_api_snapshot",
    firmware_version: str | None = None,
    identity: str | None = None,
    notes: str | None = None,
) -> RouterConfigBackup:
    now = datetime.now(timezone.utc)
    latest = (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.router_id == router.id)
        .order_by(RouterConfigBackup.version.desc())
        .first()
    )
    next_version = (latest.version + 1) if latest else 1
    ext = "rsc" if router.vendor == "mikrotik" else "cfg"
    local_path = save_local_backup_file(
        router_id=router.id,
        version=next_version,
        config_text=config_text,
        created_at=now,
        extension=ext,
    )
    backup = RouterConfigBackup(
        router_id=router.id,
        version=next_version,
        source=source,
        config_format=config_format,
        config_hash=hash_config_text(config_text),
        config_text=config_text,
        local_file_path=local_path,
        firmware_version=firmware_version or router.firmware_version,
        identity=identity,
        notes=notes,
        created_at=now,
    )
    db.add(backup)
    db.flush()

    router.last_backup_at = now
    if firmware_version:
        router.firmware_version = firmware_version
    return backup


def router_to_out(router: CustomerRouter) -> CustomerRouterOut:
    backups = router.backups or []
    latest_version = backups[0].version if backups else None
    return CustomerRouterOut(
        id=router.id,
        name=router.name,
        vendor=router.vendor,
        model=router.model,
        client_id=router.client_id,
        client_name=router.client.name if router.client else None,
        location=router.location,
        management_host=router.management_host,
        management_port=router.management_port,
        api_protocol=router.api_protocol,
        use_ssl=router.use_ssl,
        verify_ssl=router.verify_ssl,
        rest_url=router.rest_url,
        username=router.username,
        has_password=bool(router.password),
        wan_ip=router.wan_ip,
        lan_subnet=router.lan_subnet,
        serial_number=router.serial_number,
        firmware_version=router.firmware_version,
        notes=router.notes,
        auto_check_enabled=router.auto_check_enabled,
        check_interval_minutes=router.check_interval_minutes,
        auto_save_on_change=router.auto_save_on_change,
        webhook_url=router.webhook_url,
        last_check_at=router.last_check_at,
        last_backup_at=router.last_backup_at,
        last_check_status=router.last_check_status,
        last_error=router.last_error,
        has_unacknowledged_changes=router.has_unacknowledged_changes,
        latest_diff_summary=router.latest_diff_summary,
        latest_diff_text=router.latest_diff_text,
        latest_live_hash=router.latest_live_hash,
        backups_count=len(backups),
        latest_backup_version=latest_version,
        created_at=router.created_at,
        updated_at=router.updated_at,
    )


def _send_change_webhook(
    router: CustomerRouter,
    event: RouterChangeEvent,
    diff_summary: str,
) -> None:
    if not router.webhook_url:
        return
    payload = {
        "event": "router_config_changed",
        "router_id": router.id,
        "router_name": router.name,
        "vendor": router.vendor,
        "client_id": router.client_id,
        "client_name": router.client.name if router.client else None,
        "management_host": router.management_host,
        "trigger_type": event.trigger_type,
        "previous_hash": event.previous_hash,
        "current_hash": event.current_hash,
        "added_lines": event.added_lines,
        "removed_lines": event.removed_lines,
        "diff_summary": diff_summary,
        "detected_at": event.detected_at.isoformat(),
    }
    try:
        with httpx.Client(timeout=10.0) as client:
            client.post(router.webhook_url, json=payload)
    except Exception as exc:
        logger.warning("Webhook notification failed for router %s: %s", router.id, exc)


def check_router_config(
    db: Session,
    router: CustomerRouter,
    trigger_type: str = "manual",
    save_if_changed: bool | None = None,
) -> RouterCheckResult:
    """Read live MikroTik configuration via API, compare against latest saved backup, and record drift/backup."""
    now = datetime.now(timezone.utc)
    try:
        snapshot = get_router_config_reader(router).fetch_config_snapshot()
    except Exception as exc:
        router.last_check_at = now
        router.last_check_status = "error"
        router.last_error = str(exc)
        db.commit()
        db.refresh(router)
        log_audit(
            db,
            "ROUTER_CHECK",
            "router",
            f"Errore controllo configurazione router {router.name}: {exc}",
            entity_id=str(router.id),
            status="error",
        )
        return RouterCheckResult(
            router=router_to_out(router),
            status="error",
            changed=False,
            error=str(exc),
        )

    prev_firmware_version = router.firmware_version
    router.last_check_at = now
    router.last_error = None
    if snapshot.firmware_version:
        router.firmware_version = snapshot.firmware_version
    if snapshot.board_name and not router.model:
        router.model = snapshot.board_name

    version_changed = bool(
        snapshot.firmware_version
        and prev_firmware_version
        and snapshot.firmware_version != prev_firmware_version
    )

    latest_backup = (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.router_id == router.id)
        .order_by(RouterConfigBackup.version.desc())
        .first()
    )

    backup_format = "unifi_api_snapshot" if router.vendor == "ubiquiti" else "routeros_api_snapshot"
    if not latest_backup:
        backup = create_router_backup(
            db=db,
            router=router,
            config_text=snapshot.config_text,
            source="initial",
            config_format=backup_format,
            firmware_version=snapshot.firmware_version,
            identity=snapshot.identity,
            notes="Backup iniziale automatico",
        )
        router.last_check_status = "ok"
        router.has_unacknowledged_changes = False
        router.latest_diff_summary = None
        router.latest_diff_text = None
        router.latest_live_config = None
        router.latest_live_hash = snapshot.config_hash
        db.commit()
        db.refresh(router)
        db.refresh(backup)
        log_audit(
            db,
            "ROUTER_BACKUP",
            "router",
            f"Creato backup iniziale v{backup.version} per router {router.name}"
            f"{f' (RouterOS {snapshot.firmware_version})' if snapshot.firmware_version else ''}",
            entity_id=str(router.id),
        )
        return RouterCheckResult(
            router=router_to_out(router),
            status="initial_backup",
            changed=False,
            backup_created=RouterConfigBackupOut.model_validate(backup),
        )

    if latest_backup.config_hash == snapshot.config_hash and not version_changed:
        router.last_check_status = "ok"
        router.has_unacknowledged_changes = False
        router.latest_diff_summary = None
        router.latest_diff_text = None
        router.latest_live_config = None
        router.latest_live_hash = snapshot.config_hash
        db.commit()
        db.refresh(router)
        return RouterCheckResult(
            router=router_to_out(router),
            status="unchanged",
            changed=False,
        )

    diff_text, added_lines, removed_lines, diff_summary = compute_config_diff(
        latest_backup.config_text,
        snapshot.config_text,
        from_label=f"v{latest_backup.version} (salvata)",
        to_label="live (attuale)",
    )
    if version_changed:
        ver_note = f"RouterOS: {prev_firmware_version} -> {snapshot.firmware_version}"
        diff_summary = f"{ver_note} | {diff_summary}" if diff_text else ver_note

    should_save = router.auto_save_on_change if save_if_changed is None else save_if_changed
    created_backup: RouterConfigBackup | None = None
    if should_save:
        created_backup = create_router_backup(
            db=db,
            router=router,
            config_text=snapshot.config_text,
            source=trigger_type,
            config_format=backup_format,
            firmware_version=snapshot.firmware_version,
            identity=snapshot.identity,
            notes=f"Auto-backup su cambio configurazione ({diff_summary})",
        )

    existing_pending_event = (
        db.query(RouterChangeEvent)
        .filter(
            RouterChangeEvent.router_id == router.id,
            RouterChangeEvent.acknowledged.is_(False),
            RouterChangeEvent.current_hash == snapshot.config_hash,
        )
        .order_by(RouterChangeEvent.detected_at.desc())
        .first()
    )

    if existing_pending_event and not created_backup:
        event = existing_pending_event
    else:
        event = RouterChangeEvent(
            router_id=router.id,
            previous_backup_id=latest_backup.id,
            new_backup_id=created_backup.id if created_backup else None,
            trigger_type=trigger_type,
            previous_hash=latest_backup.config_hash,
            current_hash=snapshot.config_hash,
            added_lines=added_lines,
            removed_lines=removed_lines,
            diff_text=diff_text,
            acknowledged=bool(created_backup),
            acknowledged_at=now if created_backup else None,
            detected_at=now,
        )
        db.add(event)
        db.flush()

    if created_backup:
        router.last_check_status = "ok"
        router.has_unacknowledged_changes = False
        router.latest_diff_summary = f"Auto-salvato v{created_backup.version} ({diff_summary})"
        router.latest_diff_text = diff_text
        router.latest_live_config = None
        router.latest_live_hash = snapshot.config_hash
    else:
        router.last_check_status = "changed"
        router.has_unacknowledged_changes = True
        router.latest_diff_summary = diff_summary
        router.latest_diff_text = diff_text
        router.latest_live_config = snapshot.config_text
        router.latest_live_hash = snapshot.config_hash

    db.commit()
    db.refresh(router)
    db.refresh(event)
    if created_backup:
        db.refresh(created_backup)

    log_audit(
        db,
        "ROUTER_CONFIG_CHANGED",
        "router",
        f"Modifica configurazione rilevata su {router.name} ({trigger_type}): {diff_summary}",
        entity_id=str(router.id),
    )
    _send_change_webhook(router, event, diff_summary)

    return RouterCheckResult(
        router=router_to_out(router),
        status="changed",
        changed=True,
        backup_created=RouterConfigBackupOut.model_validate(created_backup) if created_backup else None,
        change_event=RouterChangeEventOut.model_validate(event),
        diff_summary=diff_summary,
        diff_text=diff_text,
    )


def _is_pollable_router(router: CustomerRouter) -> bool:
    return router.vendor == "mikrotik" or (router.vendor == "ubiquiti" and router.api_protocol == "unifi_api")


def run_batch_router_checks(
    db: Session,
    routers: list[CustomerRouter],
    trigger_type: str = "manual",
    save_if_changed: bool | None = None,
) -> RouterBatchCheckResult:
    batch = RouterBatchCheckResult()
    for router in routers:
        if not _is_pollable_router(router):
            continue
        res = check_router_config(
            db,
            router,
            trigger_type=trigger_type,
            save_if_changed=save_if_changed,
        )
        batch.checked += 1
        batch.results.append(res)
        if res.status == "unchanged":
            batch.unchanged += 1
        elif res.status == "changed":
            batch.changed += 1
        elif res.status == "initial_backup":
            batch.initialized += 1
        elif res.status == "error":
            batch.errors += 1
    return batch


def run_scheduled_router_checks() -> int:
    """Check MikroTik routers that have auto_check_enabled=True and whose check interval has elapsed."""
    db = SessionLocal()
    checked = 0
    try:
        now = datetime.now(timezone.utc)
        candidates = (
            db.query(CustomerRouter)
            .filter(
                CustomerRouter.auto_check_enabled.is_(True),
            )
            .all()
        )
        for router in candidates:
            if not _is_pollable_router(router):
                continue
            if router.last_check_at is not None:
                last_check = router.last_check_at
                if last_check.tzinfo is None:
                    last_check = last_check.replace(tzinfo=timezone.utc)
                interval = max(1, router.check_interval_minutes or 60)
                if now - last_check < timedelta(minutes=interval):
                    continue
            check_router_config(db, router, trigger_type="scheduled")
            checked += 1
    finally:
        db.close()
    return checked


async def router_monitor_loop(stop_event: asyncio.Event) -> None:
    """Background task polling customer MikroTik routers according to their configured interval."""
    poll_seconds = max(10, settings.router_monitor_poll_seconds)
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(run_scheduled_router_checks)
        except Exception as exc:
            logger.exception("Router monitor loop iteration failed: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            continue
