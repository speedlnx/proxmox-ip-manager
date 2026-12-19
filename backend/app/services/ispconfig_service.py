from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any

import httpx
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Client,
    IspConfigDatabase,
    IspConfigDbUser,
    IspConfigFtpUser,
    IspConfigMailDomain,
    IspConfigMailForward,
    IspConfigMailbox,
    IspConfigPanelUser,
    IspConfigServer,
    IspConfigShellUser,
    IspConfigWebDomain,
    VirtualMachine,
)
from app.schemas.schemas import (
    IspConfigClientServerBreakdownOut,
    IspConfigClientSummaryOut,
    IspConfigDatabaseOut,
    IspConfigDbUserOut,
    IspConfigDiskPartitionOut,
    IspConfigFtpUserOut,
    IspConfigMailDomainOut,
    IspConfigMailForwardOut,
    IspConfigMailboxOut,
    IspConfigPanelUserOut,
    IspConfigServerDetailOut,
    IspConfigServerSummaryOut,
    IspConfigShellUserOut,
    IspConfigSyncResult,
    IspConfigWebDomainOut,
)
from app.services.settings_service import log_audit

ISPCONFIG_SERVICE_NAME = "ISPConfig"


def normalize_ispconfig_url(url: str) -> str:
    raw = (url or "").strip().rstrip("/")
    if not raw:
        return ""
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = f"https://{raw}"
    if raw.endswith("/remote/json.php"):
        return raw
    if raw.endswith("/remote"):
        return f"{raw}/json.php"
    return f"{raw}/remote/json.php"


def _is_active_flag(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in {"y", "yes", "1", "true", "active"}


def _to_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return f
    except (TypeError, ValueError):
        return None


def _normalize_quota_mb(val: Any) -> float | None:
    f = _to_float(val)
    if f is None or f < 0:
        return None
    return round(f, 2)


def _bytes_to_mb(val: Any) -> float | None:
    f = _to_float(val)
    if f is None or f < 0:
        return None
    return round(f / (1024.0 * 1024.0), 2)


def _kb_to_mb(val: Any) -> float | None:
    f = _to_float(val)
    if f is None or f < 0:
        return None
    return round(f / 1024.0, 2)


def _parse_size_to_mb(val: Any) -> float | None:
    """Parse ISPConfig size strings ('1.5G', '512M', '102400K') or raw bytes/MB numbers."""
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    s = str(val).strip().replace(",", ".")
    if not s:
        return None
    if s.upper().endswith(("TB", "GB", "MB", "KB")):
        s = s[:-1]
    unit = s[-1].upper()
    try:
        if unit == "T":
            return round(float(s[:-1]) * 1024.0 * 1024.0, 2)
        if unit == "G":
            return round(float(s[:-1]) * 1024.0, 2)
        if unit == "M":
            return round(float(s[:-1]), 2)
        if unit == "K":
            return round(float(s[:-1]) / 1024.0, 2)
        if unit == "B":
            return round(float(s[:-1]) / (1024.0 * 1024.0), 2)
        return round(float(s), 2)
    except ValueError:
        return None


def _as_dict_list(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        # Some ISPConfig endpoints return dict keyed by id or a single object
        if all(isinstance(v, dict) for v in raw.values()) and raw:
            return list(raw.values())
        return [raw]
    return []


@dataclass
class IspConfigSnapshot:
    clients: list[dict[str, Any]] = field(default_factory=list)
    web_domains: list[dict[str, Any]] = field(default_factory=list)
    ftp_users: list[dict[str, Any]] = field(default_factory=list)
    shell_users: list[dict[str, Any]] = field(default_factory=list)
    db_users: list[dict[str, Any]] = field(default_factory=list)
    databases: list[dict[str, Any]] = field(default_factory=list)
    mail_domains: list[dict[str, Any]] = field(default_factory=list)
    mailboxes: list[dict[str, Any]] = field(default_factory=list)
    mail_aliases: list[dict[str, Any]] = field(default_factory=list)
    mail_forwards: list[dict[str, Any]] = field(default_factory=list)
    disk_partitions: list[dict[str, Any]] = field(default_factory=list)
    web_usage_by_domain: dict[str, float] = field(default_factory=dict)
    web_usage_by_user: dict[str, float] = field(default_factory=dict)
    db_usage_by_name: dict[str, float] = field(default_factory=dict)
    mail_usage_by_email: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class IspConfigClient:
    """Async client for ISPConfig 3.2+ JSON Remote API (/remote/json.php)."""

    def __init__(
        self,
        api_url: str,
        username: str,
        password: str,
        verify_ssl: bool = False,
        ispconfig_server_id: int | None = None,
    ):
        self.api_url = normalize_ispconfig_url(api_url)
        self.username = (username or "").strip()
        self.password = password or ""
        self.verify_ssl = bool(verify_ssl)
        self.ispconfig_server_id = ispconfig_server_id

    def validate_config(self) -> None:
        if not self.api_url or not self.username or not self.password:
            raise ValueError("Configurazione ISPConfig incompleta: imposta URL pannello, username e password.")

    async def _call(self, client: httpx.AsyncClient, method: str, payload: dict[str, Any]) -> Any:
        resp = await client.post(f"{self.api_url}?{method}", json=payload)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise RuntimeError(f"Risposta ISPConfig non valida per {method}")
        if data.get("code") != "ok":
            raise RuntimeError(data.get("message") or f"Errore ISPConfig su {method}")
        return data.get("response")

    async def _login(self, client: httpx.AsyncClient) -> str:
        session_id = await self._call(
            client,
            "login",
            {"username": self.username, "password": self.password},
        )
        if not session_id:
            raise RuntimeError("ISPConfig login non ha restituito un session_id valido.")
        return str(session_id)

    async def _logout(self, client: httpx.AsyncClient, session_id: str) -> None:
        try:
            await self._call(client, "logout", {"session_id": session_id})
        except Exception:
            pass

    async def test_connection(self) -> dict[str, Any]:
        self.validate_config()
        async with httpx.AsyncClient(verify=self.verify_ssl, timeout=20.0) as client:
            session_id = await self._login(client)
            try:
                servers: list[dict[str, Any]] = []
                try:
                    raw_srv = await self._call(client, "server_get_all", {"session_id": session_id})
                    servers = _as_dict_list(raw_srv)
                except Exception:
                    # Fallback if remote user doesn't have server_get_all permission
                    await self._call(client, "client_get", {"session_id": session_id, "client_id": {}})
                return {
                    "api_url": self.api_url,
                    "servers": [
                        {
                            "server_id": _to_int(s.get("server_id")),
                            "server_name": s.get("server_name"),
                        }
                        for s in servers
                    ],
                }
            finally:
                await self._logout(client, session_id)

    async def _safe_list_call(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        method: str,
        payload: dict[str, Any],
        warnings: list[str],
    ) -> list[dict[str, Any]]:
        try:
            raw = await self._call(client, method, {"session_id": session_id, **payload})
            return _as_dict_list(raw)
        except Exception as exc:
            warnings.append(f"{method}: {exc}")
            return []

    def _filter_server(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if self.ispconfig_server_id is None:
            return rows
        filtered = []
        for r in rows:
            sid = _to_int(r.get("server_id"))
            if sid is None or sid == self.ispconfig_server_id:
                filtered.append(r)
        return filtered

    async def fetch_full_snapshot(self) -> IspConfigSnapshot:
        self.validate_config()
        snap = IspConfigSnapshot()

        async with httpx.AsyncClient(verify=self.verify_ssl, timeout=45.0) as client:
            session_id = await self._login(client)
            try:
                # 1. Clients / panel users
                clients = await self._safe_list_call(client, session_id, "client_get", {"client_id": {}}, snap.warnings)
                for c in clients:
                    if c.get("sys_groupid") is None and c.get("client_id") is not None:
                        try:
                            gid = await self._call(
                                client,
                                "client_get_groupid",
                                {"session_id": session_id, "client_id": c["client_id"]},
                            )
                            c["sys_groupid"] = gid
                        except Exception:
                            pass
                snap.clients = clients

                # 2. Sites, FTP, SSH, DB Users, Databases
                snap.web_domains = self._filter_server(
                    await self._safe_list_call(client, session_id, "sites_web_domain_get", {"primary_id": {}}, snap.warnings)
                )
                snap.ftp_users = self._filter_server(
                    await self._safe_list_call(client, session_id, "sites_ftp_user_get", {"primary_id": {}}, snap.warnings)
                )
                snap.shell_users = self._filter_server(
                    await self._safe_list_call(client, session_id, "sites_shell_user_get", {"primary_id": {}}, snap.warnings)
                )
                snap.db_users = self._filter_server(
                    await self._safe_list_call(client, session_id, "sites_database_user_get", {"primary_id": {}}, snap.warnings)
                )
                snap.databases = self._filter_server(
                    await self._safe_list_call(client, session_id, "sites_database_get", {"primary_id": {}}, snap.warnings)
                )

                # 3. Mail domains, mailboxes, aliases, forwards
                snap.mail_domains = self._filter_server(
                    await self._safe_list_call(client, session_id, "mail_domain_get", {"primary_id": {}}, snap.warnings)
                )
                snap.mailboxes = self._filter_server(
                    await self._safe_list_call(client, session_id, "mail_user_get", {"primary_id": {}}, snap.warnings)
                )
                snap.mail_aliases = self._filter_server(
                    await self._safe_list_call(client, session_id, "mail_alias_get", {"primary_id": {}}, snap.warnings)
                )
                snap.mail_forwards = self._filter_server(
                    await self._safe_list_call(client, session_id, "mail_forward_get", {"primary_id": {}}, snap.warnings)
                )

                # 4. Monitor / Disk & Quota usage stats (best-effort)
                target_srv_ids: list[int] = []
                if self.ispconfig_server_id is not None:
                    target_srv_ids = [self.ispconfig_server_id]
                else:
                    try:
                        srv_list = _as_dict_list(
                            await self._call(client, "server_get_all", {"session_id": session_id})
                        )
                        target_srv_ids = [
                            sid for sid in (_to_int(s.get("server_id")) for s in srv_list) if sid is not None
                        ]
                    except Exception:
                        pass
                    if not target_srv_ids:
                        target_srv_ids = [1]

                await self._collect_monitor_stats(client, session_id, target_srv_ids[0], snap)
            finally:
                await self._logout(client, session_id)

        return snap

    @staticmethod
    def _iter_monitor_rows(raw: Any) -> list[dict[str, Any]]:
        if isinstance(raw, dict):
            data = raw.get("data", raw)
            rows = data.values() if isinstance(data, dict) else (data if isinstance(data, list) else [])
        elif isinstance(raw, list):
            rows = raw
        else:
            rows = []
        return [item for item in rows if isinstance(item, dict)]

    async def _collect_monitor_stats(
        self,
        client: httpx.AsyncClient,
        session_id: str,
        server_id: int,
        snap: IspConfigSnapshot,
    ) -> None:
        mon_errors: list[str] = []

        async def _get_mon(mon_type: str) -> Any:
            try:
                return await self._call(
                    client,
                    "monitor_data_get",
                    {"session_id": session_id, "server_id": server_id, "type": mon_type},
                )
            except Exception as exc:
                mon_errors.append(f"{mon_type}: {exc}")
                return None

        # Disk usage partitions (filter/sort so real root/data filesystems appear first)
        disk_raw = await _get_mon("disk_usage")
        for item in self._iter_monitor_rows(disk_raw):
            fs = str(item.get("filesystem") or item.get("fs") or "")
            mnt = str(item.get("mounted") or item.get("mountpoint") or "")
            fstype = str(item.get("type") or "").lower()
            if not fs and not mnt:
                continue
            total_mb = _parse_size_to_mb(item.get("size") or item.get("total")) or 0.0
            used_mb = _parse_size_to_mb(item.get("used")) or 0.0
            avail_mb = _parse_size_to_mb(item.get("available") or item.get("avail") or item.get("free")) or 0.0
            pct_raw = str(item.get("use_percent") or item.get("percent") or "0").rstrip("%")
            pct = _to_float(pct_raw) or (round((used_mb / total_mb) * 100.0, 1) if total_mb > 0 else 0.0)
            snap.disk_partitions.append(
                {
                    "filesystem": fs or "disk",
                    "mountpoint": mnt or "/",
                    "fstype": fstype,
                    "total_mb": total_mb,
                    "used_mb": used_mb,
                    "available_mb": avail_mb,
                    "used_percent": pct,
                }
            )
        snap.disk_partitions.sort(
            key=lambda p: (
                0 if p["mountpoint"] == "/" else (2 if p["mountpoint"].startswith(("/dev", "/run", "/sys")) or p.get("fstype") in {"tmpfs", "devtmpfs", "udev"} else 1),
                -p["total_mb"],
            )
        )

        # Web harddisk quota usage:
        # ISPConfig monitor_data stores {'user': {'web1': {'used': <KB>, 'soft': ..., 'hard': ...}}}
        # or list/dict keyed by domain/username.
        hd_raw = await _get_mon("harddisk_quota")
        hd_data = hd_raw.get("data", hd_raw) if isinstance(hd_raw, dict) else hd_raw
        if isinstance(hd_data, dict):
            user_map = hd_data.get("user") if isinstance(hd_data.get("user"), dict) else None
            if user_map is not None:
                for uname, uinfo in user_map.items():
                    if not isinstance(uinfo, dict):
                        continue
                    ukey = str(uname).strip().lower()
                    if not ukey:
                        continue
                    used_mb = (
                        _kb_to_mb(uinfo.get("used"))
                        if uinfo.get("used") is not None
                        else _parse_size_to_mb(uinfo.get("used_mb"))
                    )
                    if used_mb is not None:
                        snap.web_usage_by_user[ukey] = used_mb
            for k, v in hd_data.items():
                if k == "user" or not isinstance(v, dict):
                    continue
                dom = str(v.get("domain") or "").strip().lower()
                uname = str(v.get("username") or v.get("system_user") or (k if "." not in str(k) else "")).strip().lower()
                used_mb = (
                    _kb_to_mb(v.get("used"))
                    if v.get("used") is not None
                    else _parse_size_to_mb(v.get("used_mb"))
                )
                if used_mb is not None:
                    if dom:
                        snap.web_usage_by_domain[dom] = used_mb
                    elif "." in str(k):
                        snap.web_usage_by_domain[str(k).strip().lower()] = used_mb
                    if uname:
                        snap.web_usage_by_user[uname] = used_mb
        else:
            for item in self._iter_monitor_rows(hd_raw):
                dom = str(item.get("domain") or "").strip().lower()
                uname = str(item.get("username") or item.get("system_user") or "").strip().lower()
                used_mb = (
                    _kb_to_mb(item.get("used"))
                    if item.get("used") is not None
                    else _parse_size_to_mb(item.get("used_mb"))
                )
                if used_mb is not None:
                    if dom:
                        snap.web_usage_by_domain[dom] = used_mb
                    if uname:
                        snap.web_usage_by_user[uname] = used_mb

        # Database sizes
        db_raw = await _get_mon("database_size")
        db_data = db_raw.get("data", db_raw) if isinstance(db_raw, dict) else db_raw
        if isinstance(db_data, dict):
            for k, v in db_data.items():
                if isinstance(v, dict):
                    dbname = str(v.get("database_name") or v.get("name") or k).strip()
                    used_mb = (
                        _bytes_to_mb(v.get("size"))
                        if v.get("size") is not None
                        else _to_float(v.get("used_mb"))
                    )
                else:
                    dbname = str(k).strip()
                    used_mb = _bytes_to_mb(v)
                if dbname and used_mb is not None:
                    snap.db_usage_by_name[dbname] = used_mb
        else:
            for item in self._iter_monitor_rows(db_raw):
                dbname = str(item.get("database_name") or item.get("name") or "").strip()
                if not dbname:
                    continue
                used_mb = (
                    _bytes_to_mb(item.get("size"))
                    if item.get("size") is not None
                    else _to_float(item.get("used_mb"))
                )
                if used_mb is not None:
                    snap.db_usage_by_name[dbname] = used_mb

        # Mailbox sizes:
        # ISPConfig monitor_data may store {'info@example.it': {'used': <bytes>}} or list of {'email': ..., 'used': ...}
        mail_raw = await _get_mon("mail_quota")
        mail_data = mail_raw.get("data", mail_raw) if isinstance(mail_raw, dict) else mail_raw
        if isinstance(mail_data, dict):
            for k, v in mail_data.items():
                if isinstance(v, dict):
                    email = str(v.get("email") or v.get("mail_user") or (k if "@" in str(k) else "")).strip().lower()
                    raw_used = v.get("used")
                    used_mb = (
                        _bytes_to_mb(raw_used)
                        if raw_used is not None and _to_float(raw_used) is not None
                        else (_parse_size_to_mb(raw_used) if raw_used is not None else _to_float(v.get("used_mb")))
                    )
                else:
                    email = str(k).strip().lower() if "@" in str(k) else ""
                    used_mb = _bytes_to_mb(v) if _to_float(v) is not None else _parse_size_to_mb(v)
                if email and used_mb is not None:
                    snap.mail_usage_by_email[email] = used_mb
        else:
            for item in self._iter_monitor_rows(mail_raw):
                email = str(item.get("email") or item.get("mail_user") or "").strip().lower()
                if not email:
                    continue
                raw_used = item.get("used")
                used_mb = (
                    _bytes_to_mb(raw_used)
                    if raw_used is not None and _to_float(raw_used) is not None
                    else (_parse_size_to_mb(raw_used) if raw_used is not None else _to_float(item.get("used_mb")))
                )
                if used_mb is not None:
                    snap.mail_usage_by_email[email] = used_mb

        if mon_errors:
            snap.warnings.append(
                f"Statistiche spazio occupato ISPConfig non disponibili (installa custom_monitor.inc.php sul pannello): {mon_errors[0]}"
            )


async def sync_ispconfig_server(db: Session, server: IspConfigServer) -> IspConfigSyncResult:
    """Fetch full ISPConfig state via JSON API, preserve manual client mappings, and persist locally."""
    client_api = IspConfigClient(
        api_url=server.api_url,
        username=server.username,
        password=server.password,
        verify_ssl=server.verify_ssl,
        ispconfig_server_id=server.ispconfig_server_id,
    )
    vm_name = server.vm.name if server.vm else f"VM {server.vm_id}"
    try:
        snap = await client_api.fetch_full_snapshot()
    except Exception as exc:
        server.last_sync_at = datetime.now(timezone.utc)
        server.last_sync_status = "error"
        server.last_error = str(exc)
        db.commit()
        log_audit(
            db,
            "ISPCONFIG_SYNC",
            "ispconfig",
            f"Errore sync ISPConfig su {vm_name}: {exc}",
            entity_id=str(server.vm_id),
            status="error",
        )
        raise

    # Preserve existing manual client mappings across syncs
    panel_map = {
        row.isp_client_id: row.mapped_client_id
        for row in db.query(IspConfigPanelUser).filter(IspConfigPanelUser.server_id == server.id).all()
        if row.mapped_client_id is not None
    }
    web_map = {
        row.isp_domain_id: row.mapped_client_id
        for row in db.query(IspConfigWebDomain).filter(IspConfigWebDomain.server_id == server.id).all()
        if row.mapped_client_id is not None
    }
    db_map = {
        row.isp_database_id: row.mapped_client_id
        for row in db.query(IspConfigDatabase).filter(IspConfigDatabase.server_id == server.id).all()
        if row.mapped_client_id is not None
    }
    mail_dom_map = {
        row.isp_mail_domain_id: row.mapped_client_id
        for row in db.query(IspConfigMailDomain).filter(IspConfigMailDomain.server_id == server.id).all()
        if row.mapped_client_id is not None
    }

    # Replace child records atomically
    db.query(IspConfigMailForward).filter(IspConfigMailForward.server_id == server.id).delete()
    db.query(IspConfigMailbox).filter(IspConfigMailbox.server_id == server.id).delete()
    db.query(IspConfigMailDomain).filter(IspConfigMailDomain.server_id == server.id).delete()
    db.query(IspConfigDatabase).filter(IspConfigDatabase.server_id == server.id).delete()
    db.query(IspConfigDbUser).filter(IspConfigDbUser.server_id == server.id).delete()
    db.query(IspConfigShellUser).filter(IspConfigShellUser.server_id == server.id).delete()
    db.query(IspConfigFtpUser).filter(IspConfigFtpUser.server_id == server.id).delete()
    db.query(IspConfigWebDomain).filter(IspConfigWebDomain.server_id == server.id).delete()
    db.query(IspConfigPanelUser).filter(IspConfigPanelUser.server_id == server.id).delete()
    db.flush()

    domain_name_by_id: dict[int, str] = {}
    for w in snap.web_domains:
        did = _to_int(w.get("domain_id"))
        if did is not None and w.get("domain"):
            domain_name_by_id[did] = str(w["domain"])

    seen_panel: set[int] = set()
    for c in snap.clients:
        cid = _to_int(c.get("client_id"))
        if cid is None or cid in seen_panel:
            continue
        seen_panel.add(cid)
        locked = str(c.get("locked") or "n").strip().lower() == "y"
        canceled = str(c.get("canceled") or "n").strip().lower() == "y"
        db.add(
            IspConfigPanelUser(
                server_id=server.id,
                isp_client_id=cid,
                sys_groupid=_to_int(c.get("sys_groupid")),
                username=str(c.get("username") or c.get("company_name") or f"client_{cid}"),
                company_name=c.get("company_name") or None,
                contact_name=c.get("contact_name") or None,
                email=c.get("email") or None,
                active=not (locked or canceled),
                mapped_client_id=panel_map.get(cid),
            )
        )

    total_web_used = 0.0
    total_web_quota = 0.0
    seen_web: set[int] = set()
    for w in snap.web_domains:
        did = _to_int(w.get("domain_id"))
        if did is None or did in seen_web:
            continue
        seen_web.add(did)
        dom_name = str(w.get("domain") or f"domain-{did}")
        sys_user = str(w.get("system_user") or "").strip().lower()
        hd_quota = _normalize_quota_mb(w.get("hd_quota"))
        used_mb = snap.web_usage_by_domain.get(dom_name.lower())
        if used_mb is None and sys_user:
            used_mb = snap.web_usage_by_user.get(sys_user)
        if used_mb is None:
            used_mb = _kb_to_mb(w.get("used")) if w.get("used") is not None else None
        if used_mb is not None:
            total_web_used += used_mb
        if hd_quota is not None:
            total_web_quota += hd_quota
        db.add(
            IspConfigWebDomain(
                server_id=server.id,
                isp_domain_id=did,
                sys_groupid=_to_int(w.get("sys_groupid")),
                domain=dom_name,
                domain_type=str(w.get("type") or "vhost"),
                ip_address=w.get("ip_address") or None,
                php_mode=w.get("php") or None,
                ssl_enabled=_is_active_flag(w.get("ssl")),
                letsencrypt_enabled=_is_active_flag(w.get("ssl_letsencrypt")),
                hd_quota_mb=hd_quota,
                used_mb=used_mb,
                traffic_quota_mb=_normalize_quota_mb(w.get("traffic_quota")),
                active=_is_active_flag(w.get("active", "y")),
                mapped_client_id=web_map.get(did),
            )
        )

    seen_ftp: set[int] = set()
    for f in snap.ftp_users:
        fid = _to_int(f.get("ftp_user_id"))
        if fid is None or fid in seen_ftp:
            continue
        seen_ftp.add(fid)
        pdid = _to_int(f.get("parent_domain_id"))
        db.add(
            IspConfigFtpUser(
                server_id=server.id,
                isp_ftp_id=fid,
                sys_groupid=_to_int(f.get("sys_groupid")),
                parent_domain_id=pdid,
                parent_domain_name=domain_name_by_id.get(pdid) if pdid else None,
                username=str(f.get("username") or f"ftp_{fid}"),
                directory=f.get("dir") or None,
                quota_mb=_normalize_quota_mb(f.get("quota_size")),
                active=_is_active_flag(f.get("active", "y")),
            )
        )

    seen_shell: set[int] = set()
    for s in snap.shell_users:
        sid = _to_int(s.get("shell_user_id"))
        if sid is None or sid in seen_shell:
            continue
        seen_shell.add(sid)
        pdid = _to_int(s.get("parent_domain_id"))
        db.add(
            IspConfigShellUser(
                server_id=server.id,
                isp_shell_id=sid,
                sys_groupid=_to_int(s.get("sys_groupid")),
                parent_domain_id=pdid,
                parent_domain_name=domain_name_by_id.get(pdid) if pdid else None,
                username=str(s.get("username") or f"shell_{sid}"),
                chroot=s.get("chroot") or None,
                directory=s.get("dir") or None,
                quota_mb=_normalize_quota_mb(s.get("quota_size")),
                active=_is_active_flag(s.get("active", "y")),
            )
        )

    db_user_name_by_id: dict[int, str] = {}
    seen_dbu: set[int] = set()
    for u in snap.db_users:
        uid = _to_int(u.get("database_user_id"))
        if uid is None or uid in seen_dbu:
            continue
        seen_dbu.add(uid)
        uname = str(u.get("database_user") or f"dbuser_{uid}")
        db_user_name_by_id[uid] = uname
        db.add(
            IspConfigDbUser(
                server_id=server.id,
                isp_db_user_id=uid,
                sys_groupid=_to_int(u.get("sys_groupid")),
                username=uname,
            )
        )

    total_db_used = 0.0
    total_db_quota = 0.0
    seen_dbs: set[int] = set()
    for d in snap.databases:
        dbid = _to_int(d.get("database_id"))
        if dbid is None or dbid in seen_dbs:
            continue
        seen_dbs.add(dbid)
        pdid = _to_int(d.get("parent_domain_id"))
        dbname = str(d.get("database_name") or f"db_{dbid}")
        db_uid = _to_int(d.get("database_user_id"))
        db_uname = db_user_name_by_id.get(db_uid) if db_uid else (d.get("database_user") or None)
        quota_mb = _normalize_quota_mb(d.get("database_quota"))
        used_mb = snap.db_usage_by_name.get(dbname)
        if used_mb is not None:
            total_db_used += used_mb
        if quota_mb is not None:
            total_db_quota += quota_mb
        db.add(
            IspConfigDatabase(
                server_id=server.id,
                isp_database_id=dbid,
                sys_groupid=_to_int(d.get("sys_groupid")),
                parent_domain_id=pdid,
                parent_domain_name=domain_name_by_id.get(pdid) if pdid else None,
                database_name=dbname,
                database_user=db_uname,
                database_type=str(d.get("type") or "mysql"),
                quota_mb=quota_mb,
                used_mb=used_mb,
                remote_access=_is_active_flag(d.get("remote_access", "n")),
                active=_is_active_flag(d.get("active", "y")),
                mapped_client_id=db_map.get(dbid),
            )
        )

    seen_md: set[int] = set()
    for md in snap.mail_domains:
        mdid = _to_int(md.get("domain_id"))
        if mdid is None or mdid in seen_md:
            continue
        seen_md.add(mdid)
        db.add(
            IspConfigMailDomain(
                server_id=server.id,
                isp_mail_domain_id=mdid,
                sys_groupid=_to_int(md.get("sys_groupid")),
                domain=str(md.get("domain") or f"mail-{mdid}"),
                active=_is_active_flag(md.get("active", "y")),
                mapped_client_id=mail_dom_map.get(mdid),
            )
        )

    total_mail_used = 0.0
    total_mail_quota = 0.0
    seen_mb: set[int] = set()
    for m in snap.mailboxes:
        muid = _to_int(m.get("mailuser_id"))
        if muid is None or muid in seen_mb:
            continue
        seen_mb.add(muid)
        email = str(m.get("email") or m.get("login") or f"user_{muid}")
        domain_part = email.split("@", 1)[1].lower() if "@" in email else ""
        # ISPConfig stores mailbox quota in bytes (0 = unlimited)
        raw_q = _to_float(m.get("quota"))
        quota_mb = _bytes_to_mb(raw_q) if raw_q and raw_q > 0 else None
        used_mb = snap.mail_usage_by_email.get(email.lower())
        if used_mb is not None:
            total_mail_used += used_mb
        if quota_mb is not None:
            total_mail_quota += quota_mb
        postfix_flag = m.get("postfix")
        access_flag = m.get("access")
        is_active = True
        if postfix_flag is not None:
            is_active = _is_active_flag(postfix_flag)
        elif access_flag is not None:
            is_active = _is_active_flag(access_flag)
        db.add(
            IspConfigMailbox(
                server_id=server.id,
                isp_mailuser_id=muid,
                sys_groupid=_to_int(m.get("sys_groupid")),
                email=email,
                domain=domain_part,
                name=m.get("name") or None,
                quota_mb=quota_mb,
                used_mb=used_mb,
                active=is_active,
                autoresponder=_is_active_flag(m.get("autoresponder", "n")),
            )
        )

    seen_fwd: set[tuple[int, str]] = set()
    for entry_type, rows in (("alias", snap.mail_aliases), ("forward", snap.mail_forwards)):
        for row in rows:
            fid = _to_int(row.get("forwarding_id"))
            if fid is None:
                continue
            row_type = str(row.get("type") or entry_type).strip().lower() or entry_type
            key = (fid, row_type)
            if key in seen_fwd:
                continue
            seen_fwd.add(key)
            source = str(row.get("source") or "")
            dest = str(row.get("destination") or "")
            dom = source.split("@", 1)[1].lower() if "@" in source else source.lstrip("@").lower()
            db.add(
                IspConfigMailForward(
                    server_id=server.id,
                    isp_forwarding_id=fid,
                    sys_groupid=_to_int(row.get("sys_groupid")),
                    entry_type=row_type,
                    source=source,
                    destination=dest,
                    domain=dom,
                    active=_is_active_flag(row.get("active", "y")),
                )
            )

    now = datetime.now(timezone.utc)
    server.last_sync_at = now
    server.last_sync_status = "ok"
    server.last_error = None
    server.disk_stats_json = json.dumps(snap.disk_partitions) if snap.disk_partitions else None
    server.total_web_used_mb = round(total_web_used, 2)
    server.total_web_quota_mb = round(total_web_quota, 2)
    server.total_db_used_mb = round(total_db_used, 2)
    server.total_db_quota_mb = round(total_db_quota, 2)
    server.total_mail_used_mb = round(total_mail_used, 2)
    server.total_mail_quota_mb = round(total_mail_quota, 2)

    db.commit()
    log_audit(
        db,
        "ISPCONFIG_SYNC",
        "ispconfig",
        (
            f"Sync ISPConfig {vm_name}: {len(seen_panel)} utenti, {len(seen_web)} siti, "
            f"{len(seen_dbs)} DB, {len(seen_md)} domini mail, {len(seen_mb)} caselle, {len(seen_fwd)} alias/forward."
        ),
        entity_id=str(server.vm_id),
    )

    return IspConfigSyncResult(
        vm_id=server.vm_id,
        vm_name=vm_name,
        panel_users=len(seen_panel),
        web_domains=len(seen_web),
        ftp_users=len(seen_ftp),
        shell_users=len(seen_shell),
        db_users=len(seen_dbu),
        databases=len(seen_dbs),
        mail_domains=len(seen_md),
        mailboxes=len(seen_mb),
        mail_forwards=len(seen_fwd),
        warnings=snap.warnings,
    )


def _client_name_map(db: Session) -> dict[int, str]:
    return {c.id: c.name for c in db.query(Client.id, Client.name).all()}


def _build_resolution_context(server: IspConfigServer):
    panel_client_by_gid: dict[int, int] = {}
    for pu in server.panel_users:
        if pu.sys_groupid is not None and pu.mapped_client_id is not None:
            panel_client_by_gid[pu.sys_groupid] = pu.mapped_client_id

    web_client_by_did: dict[int, int] = {}
    for wd in server.web_domains:
        eff = wd.mapped_client_id if wd.mapped_client_id is not None else panel_client_by_gid.get(wd.sys_groupid or -1)
        if eff is not None:
            web_client_by_did[wd.isp_domain_id] = eff

    mail_client_by_dom: dict[str, int] = {}
    for md in server.mail_domains:
        eff = md.mapped_client_id if md.mapped_client_id is not None else panel_client_by_gid.get(md.sys_groupid or -1)
        if eff is not None:
            mail_client_by_dom[md.domain.lower()] = eff

    return panel_client_by_gid, web_client_by_did, mail_client_by_dom


def _parse_disk_partitions(raw_json: str | None) -> list[IspConfigDiskPartitionOut]:
    if not raw_json:
        return []
    try:
        items = json.loads(raw_json)
        if isinstance(items, list):
            return [IspConfigDiskPartitionOut(**x) for x in items if isinstance(x, dict)]
    except Exception:
        pass
    return []


def build_server_summary(vm: VirtualMachine) -> IspConfigServerSummaryOut:
    srv = vm.ispconfig_server
    base = dict(
        vm_id=vm.id,
        vm_name=vm.name,
        proxmox_vmid=vm.proxmox_vmid,
        node=vm.node,
        vm_type=vm.vm_type,
        proxmox_status=vm.proxmox_status,
        private_ip=vm.private_ip,
        public_ip_address=vm.public_ip.ip_address if vm.public_ip else None,
        vm_client_id=vm.client_id,
        vm_client_name=vm.client.name if vm.client else None,
    )
    if not srv:
        return IspConfigServerSummaryOut(**base)

    return IspConfigServerSummaryOut(
        **base,
        configured=bool(srv.api_url and srv.username and srv.password),
        server_db_id=srv.id,
        api_url=srv.api_url,
        username=srv.username,
        has_password=bool(srv.password),
        verify_ssl=srv.verify_ssl,
        ispconfig_server_id=srv.ispconfig_server_id,
        notes=srv.notes,
        last_sync_at=srv.last_sync_at,
        last_sync_status=srv.last_sync_status,
        last_error=srv.last_error,
        panel_users_total=len(srv.panel_users),
        panel_users_active=sum(1 for x in srv.panel_users if x.active),
        web_domains_total=len(srv.web_domains),
        web_domains_active=sum(1 for x in srv.web_domains if x.active),
        ftp_users_total=len(srv.ftp_users),
        ftp_users_active=sum(1 for x in srv.ftp_users if x.active),
        shell_users_total=len(srv.shell_users),
        shell_users_active=sum(1 for x in srv.shell_users if x.active),
        db_users_total=len(srv.db_users),
        databases_total=len(srv.databases),
        databases_active=sum(1 for x in srv.databases if x.active),
        mail_domains_total=len(srv.mail_domains),
        mail_domains_active=sum(1 for x in srv.mail_domains if x.active),
        mailboxes_total=len(srv.mailboxes),
        mailboxes_active=sum(1 for x in srv.mailboxes if x.active),
        mail_forwards_total=len(srv.mail_forwards),
        mail_forwards_active=sum(1 for x in srv.mail_forwards if x.active),
        total_web_used_mb=srv.total_web_used_mb,
        total_web_quota_mb=srv.total_web_quota_mb,
        total_db_used_mb=srv.total_db_used_mb,
        total_db_quota_mb=srv.total_db_quota_mb,
        total_mail_used_mb=srv.total_mail_used_mb,
        total_mail_quota_mb=srv.total_mail_quota_mb,
        disk_partitions=_parse_disk_partitions(srv.disk_stats_json),
    )


def build_server_detail(db: Session, vm: VirtualMachine) -> IspConfigServerDetailOut:
    summary = build_server_summary(vm)
    srv = vm.ispconfig_server
    if not srv:
        return IspConfigServerDetailOut(server=summary)

    c_names = _client_name_map(db)
    panel_gid, web_did, mail_dom = _build_resolution_context(srv)

    panel_users = [
        IspConfigPanelUserOut(
            id=x.id,
            server_id=x.server_id,
            isp_client_id=x.isp_client_id,
            sys_groupid=x.sys_groupid,
            username=x.username,
            company_name=x.company_name,
            contact_name=x.contact_name,
            email=x.email,
            active=x.active,
            mapped_client_id=x.mapped_client_id,
            effective_client_id=x.mapped_client_id,
            effective_client_name=c_names.get(x.mapped_client_id) if x.mapped_client_id else None,
        )
        for x in sorted(srv.panel_users, key=lambda r: (r.company_name or r.username).lower())
    ]

    web_domains = []
    for x in sorted(srv.web_domains, key=lambda r: r.domain.lower()):
        eff = x.mapped_client_id if x.mapped_client_id is not None else panel_gid.get(x.sys_groupid or -1)
        web_domains.append(
            IspConfigWebDomainOut(
                id=x.id,
                server_id=x.server_id,
                isp_domain_id=x.isp_domain_id,
                sys_groupid=x.sys_groupid,
                domain=x.domain,
                domain_type=x.domain_type,
                ip_address=x.ip_address,
                php_mode=x.php_mode,
                ssl_enabled=x.ssl_enabled,
                letsencrypt_enabled=x.letsencrypt_enabled,
                hd_quota_mb=x.hd_quota_mb,
                used_mb=x.used_mb,
                traffic_quota_mb=x.traffic_quota_mb,
                active=x.active,
                mapped_client_id=x.mapped_client_id,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
                is_direct_mapping=x.mapped_client_id is not None,
            )
        )

    ftp_users = []
    for x in sorted(srv.ftp_users, key=lambda r: r.username.lower()):
        eff = (
            web_did.get(x.parent_domain_id)
            if x.parent_domain_id and x.parent_domain_id in web_did
            else panel_gid.get(x.sys_groupid or -1)
        )
        ftp_users.append(
            IspConfigFtpUserOut(
                id=x.id,
                server_id=x.server_id,
                isp_ftp_id=x.isp_ftp_id,
                sys_groupid=x.sys_groupid,
                parent_domain_id=x.parent_domain_id,
                parent_domain_name=x.parent_domain_name,
                username=x.username,
                directory=x.directory,
                quota_mb=x.quota_mb,
                active=x.active,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
            )
        )

    shell_users = []
    for x in sorted(srv.shell_users, key=lambda r: r.username.lower()):
        eff = (
            web_did.get(x.parent_domain_id)
            if x.parent_domain_id and x.parent_domain_id in web_did
            else panel_gid.get(x.sys_groupid or -1)
        )
        shell_users.append(
            IspConfigShellUserOut(
                id=x.id,
                server_id=x.server_id,
                isp_shell_id=x.isp_shell_id,
                sys_groupid=x.sys_groupid,
                parent_domain_id=x.parent_domain_id,
                parent_domain_name=x.parent_domain_name,
                username=x.username,
                chroot=x.chroot,
                directory=x.directory,
                quota_mb=x.quota_mb,
                active=x.active,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
            )
        )

    db_users = []
    for x in sorted(srv.db_users, key=lambda r: r.username.lower()):
        eff = panel_gid.get(x.sys_groupid or -1)
        db_users.append(
            IspConfigDbUserOut(
                id=x.id,
                server_id=x.server_id,
                isp_db_user_id=x.isp_db_user_id,
                sys_groupid=x.sys_groupid,
                username=x.username,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
            )
        )

    databases = []
    for x in sorted(srv.databases, key=lambda r: r.database_name.lower()):
        eff = x.mapped_client_id
        if eff is None and x.parent_domain_id and x.parent_domain_id in web_did:
            eff = web_did[x.parent_domain_id]
        if eff is None:
            eff = panel_gid.get(x.sys_groupid or -1)
        databases.append(
            IspConfigDatabaseOut(
                id=x.id,
                server_id=x.server_id,
                isp_database_id=x.isp_database_id,
                sys_groupid=x.sys_groupid,
                parent_domain_id=x.parent_domain_id,
                parent_domain_name=x.parent_domain_name,
                database_name=x.database_name,
                database_user=x.database_user,
                database_type=x.database_type,
                quota_mb=x.quota_mb,
                used_mb=x.used_mb,
                remote_access=x.remote_access,
                active=x.active,
                mapped_client_id=x.mapped_client_id,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
                is_direct_mapping=x.mapped_client_id is not None,
            )
        )

    mail_domains = []
    for x in sorted(srv.mail_domains, key=lambda r: r.domain.lower()):
        eff = x.mapped_client_id if x.mapped_client_id is not None else panel_gid.get(x.sys_groupid or -1)
        mail_domains.append(
            IspConfigMailDomainOut(
                id=x.id,
                server_id=x.server_id,
                isp_mail_domain_id=x.isp_mail_domain_id,
                sys_groupid=x.sys_groupid,
                domain=x.domain,
                active=x.active,
                mapped_client_id=x.mapped_client_id,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
                is_direct_mapping=x.mapped_client_id is not None,
            )
        )

    mailboxes = []
    for x in sorted(srv.mailboxes, key=lambda r: r.email.lower()):
        eff = mail_dom.get(x.domain.lower()) or panel_gid.get(x.sys_groupid or -1)
        mailboxes.append(
            IspConfigMailboxOut(
                id=x.id,
                server_id=x.server_id,
                isp_mailuser_id=x.isp_mailuser_id,
                sys_groupid=x.sys_groupid,
                email=x.email,
                domain=x.domain,
                name=x.name,
                quota_mb=x.quota_mb,
                used_mb=x.used_mb,
                active=x.active,
                autoresponder=x.autoresponder,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
            )
        )

    mail_forwards = []
    for x in sorted(srv.mail_forwards, key=lambda r: (r.domain.lower(), r.source.lower())):
        eff = mail_dom.get(x.domain.lower()) or panel_gid.get(x.sys_groupid or -1)
        mail_forwards.append(
            IspConfigMailForwardOut(
                id=x.id,
                server_id=x.server_id,
                isp_forwarding_id=x.isp_forwarding_id,
                sys_groupid=x.sys_groupid,
                entry_type=x.entry_type,
                source=x.source,
                destination=x.destination,
                domain=x.domain,
                active=x.active,
                effective_client_id=eff,
                effective_client_name=c_names.get(eff) if eff else None,
            )
        )

    return IspConfigServerDetailOut(
        server=summary,
        panel_users=panel_users,
        web_domains=web_domains,
        ftp_users=ftp_users,
        shell_users=shell_users,
        db_users=db_users,
        databases=databases,
        mail_domains=mail_domains,
        mailboxes=mailboxes,
        mail_forwards=mail_forwards,
    )


def build_client_summary(
    db: Session,
    client_id: int | None = None,
    vm_id: int | None = None,
    assigned: str = "all",
    only_active: bool = True,
) -> list[IspConfigClientSummaryOut]:
    q = (
        db.query(VirtualMachine)
        .options(
            selectinload(VirtualMachine.public_ip),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.panel_users),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.web_domains),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.ftp_users),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.shell_users),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.db_users),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.databases),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.mail_domains),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.mailboxes),
            selectinload(VirtualMachine.ispconfig_server).selectinload(IspConfigServer.mail_forwards),
        )
        .filter(
            VirtualMachine.is_archived.is_(False),
            VirtualMachine.service_type == ISPCONFIG_SERVICE_NAME,
        )
    )
    if vm_id is not None:
        q = q.filter(VirtualMachine.id == vm_id)
    vms = q.order_by(VirtualMachine.name.asc()).all()

    c_names = _client_name_map(db)
    # key: effective client_id (None for unassigned) -> vm_id -> breakdown
    per_client: dict[int | None, dict[int, IspConfigClientServerBreakdownOut]] = {}

    def get_bk(cid: int | None, vm: VirtualMachine) -> IspConfigClientServerBreakdownOut:
        by_srv = per_client.setdefault(cid, {})
        if vm.id not in by_srv:
            by_srv[vm.id] = IspConfigClientServerBreakdownOut(
                vm_id=vm.id,
                vm_name=vm.name,
                public_ip_address=vm.public_ip.ip_address if vm.public_ip else None,
                private_ip=vm.private_ip,
            )
        return by_srv[vm.id]

    for vm in vms:
        srv = vm.ispconfig_server
        if not srv:
            continue
        panel_gid, web_did, mail_dom = _build_resolution_context(srv)

        for pu in srv.panel_users:
            if only_active and not pu.active:
                continue
            bk = get_bk(pu.mapped_client_id, vm)
            bk.panel_users_count += 1
            bk.panel_users.append(pu.username)

        for wd in srv.web_domains:
            if only_active and not wd.active:
                continue
            eff = wd.mapped_client_id if wd.mapped_client_id is not None else panel_gid.get(wd.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.web_domains_count += 1
            bk.web_domains.append(wd.domain)
            if wd.used_mb:
                bk.web_used_mb = round(bk.web_used_mb + wd.used_mb, 2)
            if wd.hd_quota_mb:
                bk.web_quota_mb = round(bk.web_quota_mb + wd.hd_quota_mb, 2)

        for f in srv.ftp_users:
            if only_active and not f.active:
                continue
            eff = (
                web_did.get(f.parent_domain_id)
                if f.parent_domain_id and f.parent_domain_id in web_did
                else panel_gid.get(f.sys_groupid or -1)
            )
            bk = get_bk(eff, vm)
            bk.ftp_users_count += 1
            bk.ftp_users.append(f.username)

        for s in srv.shell_users:
            if only_active and not s.active:
                continue
            eff = (
                web_did.get(s.parent_domain_id)
                if s.parent_domain_id and s.parent_domain_id in web_did
                else panel_gid.get(s.sys_groupid or -1)
            )
            bk = get_bk(eff, vm)
            bk.shell_users_count += 1
            bk.shell_users.append(s.username)

        for u in srv.db_users:
            eff = panel_gid.get(u.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.db_users_count += 1
            bk.db_users.append(u.username)

        for d in srv.databases:
            if only_active and not d.active:
                continue
            eff = d.mapped_client_id
            if eff is None and d.parent_domain_id and d.parent_domain_id in web_did:
                eff = web_did[d.parent_domain_id]
            if eff is None:
                eff = panel_gid.get(d.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.databases_count += 1
            bk.databases.append(d.database_name)
            if d.used_mb:
                bk.db_used_mb = round(bk.db_used_mb + d.used_mb, 2)
            if d.quota_mb:
                bk.db_quota_mb = round(bk.db_quota_mb + d.quota_mb, 2)

        for md in srv.mail_domains:
            if only_active and not md.active:
                continue
            eff = md.mapped_client_id if md.mapped_client_id is not None else panel_gid.get(md.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.mail_domains_count += 1
            bk.mail_domains.append(md.domain)

        for m in srv.mailboxes:
            if only_active and not m.active:
                continue
            eff = mail_dom.get(m.domain.lower()) or panel_gid.get(m.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.mailboxes_count += 1
            bk.mailboxes.append(m.email)
            if m.used_mb:
                bk.mail_used_mb = round(bk.mail_used_mb + m.used_mb, 2)
            if m.quota_mb:
                bk.mail_quota_mb = round(bk.mail_quota_mb + m.quota_mb, 2)

        for fw in srv.mail_forwards:
            if only_active and not fw.active:
                continue
            eff = mail_dom.get(fw.domain.lower()) or panel_gid.get(fw.sys_groupid or -1)
            bk = get_bk(eff, vm)
            bk.mail_forwards_count += 1
            bk.mail_forwards.append(f"{fw.source} -> {fw.destination}" if fw.destination else fw.source)

    out: list[IspConfigClientSummaryOut] = []
    for cid, by_srv in per_client.items():
        if assigned == "yes" and cid is None:
            continue
        if assigned == "no" and cid is not None:
            continue
        if client_id is not None and cid != client_id:
            continue
        servers_list = list(by_srv.values())
        total_used = round(
            sum(s.web_used_mb + s.db_used_mb + s.mail_used_mb for s in servers_list), 2
        )
        total_quota = round(
            sum(s.web_quota_mb + s.db_quota_mb + s.mail_quota_mb for s in servers_list), 2
        )
        out.append(
            IspConfigClientSummaryOut(
                client_id=cid,
                client_name=c_names.get(cid, "Non associato a cliente") if cid is not None else "Non associato a cliente",
                total_servers=len(servers_list),
                total_panel_users=sum(s.panel_users_count for s in servers_list),
                total_web_domains=sum(s.web_domains_count for s in servers_list),
                total_ftp_users=sum(s.ftp_users_count for s in servers_list),
                total_shell_users=sum(s.shell_users_count for s in servers_list),
                total_db_users=sum(s.db_users_count for s in servers_list),
                total_databases=sum(s.databases_count for s in servers_list),
                total_mail_domains=sum(s.mail_domains_count for s in servers_list),
                total_mailboxes=sum(s.mailboxes_count for s in servers_list),
                total_mail_forwards=sum(s.mail_forwards_count for s in servers_list),
                total_used_mb=total_used,
                total_quota_mb=total_quota,
                servers=servers_list,
            )
        )

    out.sort(key=lambda item: (item.client_id is None, item.client_name.lower()))
    return out
