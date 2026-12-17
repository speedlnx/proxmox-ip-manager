from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AuditLog,
    Client,
    CloudflareDnsRecord,
    CustomerRouter,
    DnsChangeBatch,
    DnsChangeItem,
    IntegrationSetting,
    IpSubnet,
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
    PublicIp,
    RouterChangeEvent,
    RouterConfigBackup,
    ServiceType,
    VirtualMachine,
)
from app.services.router_config_service import save_local_backup_file
from app.services.settings_service import log_audit

router = APIRouter(prefix="/api/backup", tags=["Backup & Restore"])


def _dt_to_iso(val: datetime | None) -> str | None:
    if val is None:
        return None
    if val.tzinfo is None:
        val = val.replace(tzinfo=timezone.utc)
    return val.isoformat()


def _iso_to_dt(val: str | datetime | None) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val
    return datetime.fromisoformat(val)


class BackupData(BaseModel):
    integration_settings: list[dict[str, Any]] = Field(default_factory=list)
    service_types: list[dict[str, Any]] = Field(default_factory=list)
    clients: list[dict[str, Any]] = Field(default_factory=list)
    ip_subnets: list[dict[str, Any]] = Field(default_factory=list)
    virtual_machines: list[dict[str, Any]] = Field(default_factory=list)
    public_ips: list[dict[str, Any]] = Field(default_factory=list)
    audit_logs: list[dict[str, Any]] = Field(default_factory=list)
    cloudflare_dns_records: list[dict[str, Any]] = Field(default_factory=list)
    dns_change_batches: list[dict[str, Any]] = Field(default_factory=list)
    dns_change_items: list[dict[str, Any]] = Field(default_factory=list)
    customer_routers: list[dict[str, Any]] = Field(default_factory=list)
    router_config_backups: list[dict[str, Any]] = Field(default_factory=list)
    router_change_events: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_servers: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_panel_users: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_web_domains: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_ftp_users: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_shell_users: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_db_users: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_databases: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_mail_domains: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_mailboxes: list[dict[str, Any]] = Field(default_factory=list)
    ispconfig_mail_forwards: list[dict[str, Any]] = Field(default_factory=list)


class BackupPayload(BaseModel):
    version: int = 1
    exported_at: str | None = None
    data: BackupData


@router.get("/export")
def export_backup(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    payload = {
        "version": 1,
        "exported_at": now.isoformat(),
        "data": {
            "integration_settings": [
                {
                    "key": row.key,
                    "value": row.value,
                    "updated_at": _dt_to_iso(row.updated_at),
                }
                for row in db.query(IntegrationSetting).order_by(IntegrationSetting.key.asc()).all()
            ],
            "service_types": [
                {
                    "id": row.id,
                    "name": row.name,
                    "description": row.description,
                    "is_default": row.is_default,
                }
                for row in db.query(ServiceType).order_by(ServiceType.id.asc()).all()
            ],
            "clients": [
                {
                    "id": row.id,
                    "fic_id": row.fic_id,
                    "name": row.name,
                    "vat_number": row.vat_number,
                    "tax_code": row.tax_code,
                    "email": row.email,
                    "phone": row.phone,
                    "address": row.address,
                    "city": row.city,
                    "country": row.country,
                    "synced_at": _dt_to_iso(row.synced_at),
                }
                for row in db.query(Client).order_by(Client.id.asc()).all()
            ],
            "ip_subnets": [
                {
                    "id": row.id,
                    "name": row.name,
                    "cidr": row.cidr,
                    "network": row.network,
                    "prefix_length": row.prefix_length,
                    "gateway": row.gateway,
                    "mikrotik_interface": row.mikrotik_interface,
                    "notes": row.notes,
                    "created_at": _dt_to_iso(row.created_at),
                }
                for row in db.query(IpSubnet).order_by(IpSubnet.id.asc()).all()
            ],
            "virtual_machines": [
                {
                    "id": row.id,
                    "proxmox_vmid": row.proxmox_vmid,
                    "node": row.node,
                    "vm_type": row.vm_type,
                    "name": row.name,
                    "proxmox_status": row.proxmox_status,
                    "cpu_cores": row.cpu_cores,
                    "memory_mb": row.memory_mb,
                    "disk_gb": row.disk_gb,
                    "proxmox_private_ip": row.proxmox_private_ip,
                    "private_ip": row.private_ip,
                    "ownership_type": row.ownership_type,
                    "client_id": row.client_id,
                    "service_type": row.service_type,
                    "notes": row.notes,
                    "is_archived": row.is_archived,
                    "archived_at": _dt_to_iso(row.archived_at),
                    "archive_reason": row.archive_reason,
                    "archived_public_ip": row.archived_public_ip,
                    "last_seen_at": _dt_to_iso(row.last_seen_at),
                    "created_at": _dt_to_iso(row.created_at),
                    "updated_at": _dt_to_iso(row.updated_at),
                }
                for row in db.query(VirtualMachine).order_by(VirtualMachine.id.asc()).all()
            ],
            "public_ips": [
                {
                    "id": row.id,
                    "subnet_id": row.subnet_id,
                    "ip_address": row.ip_address,
                    "status": row.status,
                    "notes": row.notes,
                    "assigned_vm_id": row.assigned_vm_id,
                    "assigned_at": _dt_to_iso(row.assigned_at),
                    "mikrotik_address_id": row.mikrotik_address_id,
                    "mikrotik_dstnat_id": row.mikrotik_dstnat_id,
                    "mikrotik_srcnat_id": row.mikrotik_srcnat_id,
                    "mikrotik_synced": row.mikrotik_synced,
                    "mikrotik_error": row.mikrotik_error,
                }
                for row in db.query(PublicIp).order_by(PublicIp.id.asc()).all()
            ],
            "audit_logs": [
                {
                    "id": row.id,
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "details": row.details,
                    "status": row.status,
                    "created_at": _dt_to_iso(row.created_at),
                }
                for row in db.query(AuditLog).order_by(AuditLog.id.asc()).all()
            ],
            "cloudflare_dns_records": [
                {
                    "id": row.id,
                    "zone_id": row.zone_id,
                    "zone_name": row.zone_name,
                    "record_id": row.record_id,
                    "record_name": row.record_name,
                    "record_type": row.record_type,
                    "content": row.content,
                    "proxied": row.proxied,
                    "ttl": row.ttl,
                    "synced_at": _dt_to_iso(row.synced_at),
                }
                for row in db.query(CloudflareDnsRecord).order_by(CloudflareDnsRecord.id.asc()).all()
            ],
            "dns_change_batches": [
                {
                    "id": row.id,
                    "vm_id": row.vm_id,
                    "vm_name": row.vm_name,
                    "old_ip": row.old_ip,
                    "new_ip": row.new_ip,
                    "status": row.status,
                    "rolled_back_at": _dt_to_iso(row.rolled_back_at),
                    "created_at": _dt_to_iso(row.created_at),
                }
                for row in db.query(DnsChangeBatch).order_by(DnsChangeBatch.id.asc()).all()
            ],
            "dns_change_items": [
                {
                    "id": row.id,
                    "batch_id": row.batch_id,
                    "zone_id": row.zone_id,
                    "zone_name": row.zone_name,
                    "record_id": row.record_id,
                    "record_name": row.record_name,
                    "record_type": row.record_type,
                    "old_content": row.old_content,
                    "new_content": row.new_content,
                    "status": row.status,
                    "error": row.error,
                }
                for row in db.query(DnsChangeItem).order_by(DnsChangeItem.id.asc()).all()
            ],
            "customer_routers": [
                {
                    "id": row.id,
                    "name": row.name,
                    "vendor": row.vendor,
                    "model": row.model,
                    "client_id": row.client_id,
                    "location": row.location,
                    "management_host": row.management_host,
                    "management_port": row.management_port,
                    "api_protocol": row.api_protocol,
                    "use_ssl": row.use_ssl,
                    "verify_ssl": row.verify_ssl,
                    "rest_url": row.rest_url,
                    "username": row.username,
                    "password": row.password,
                    "wan_ip": row.wan_ip,
                    "lan_subnet": row.lan_subnet,
                    "serial_number": row.serial_number,
                    "firmware_version": row.firmware_version,
                    "notes": row.notes,
                    "auto_check_enabled": row.auto_check_enabled,
                    "check_interval_minutes": row.check_interval_minutes,
                    "auto_save_on_change": row.auto_save_on_change,
                    "webhook_url": row.webhook_url,
                    "last_check_at": _dt_to_iso(row.last_check_at),
                    "last_backup_at": _dt_to_iso(row.last_backup_at),
                    "last_check_status": row.last_check_status,
                    "last_error": row.last_error,
                    "has_unacknowledged_changes": row.has_unacknowledged_changes,
                    "latest_diff_summary": row.latest_diff_summary,
                    "latest_diff_text": row.latest_diff_text,
                    "latest_live_config": row.latest_live_config,
                    "latest_live_hash": row.latest_live_hash,
                    "created_at": _dt_to_iso(row.created_at),
                    "updated_at": _dt_to_iso(row.updated_at),
                }
                for row in db.query(CustomerRouter).order_by(CustomerRouter.id.asc()).all()
            ],
            "router_config_backups": [
                {
                    "id": row.id,
                    "router_id": row.router_id,
                    "version": row.version,
                    "source": row.source,
                    "config_format": row.config_format,
                    "config_hash": row.config_hash,
                    "config_text": row.config_text,
                    "local_file_path": row.local_file_path,
                    "firmware_version": row.firmware_version,
                    "identity": row.identity,
                    "notes": row.notes,
                    "created_at": _dt_to_iso(row.created_at),
                }
                for row in db.query(RouterConfigBackup).order_by(RouterConfigBackup.id.asc()).all()
            ],
            "router_change_events": [
                {
                    "id": row.id,
                    "router_id": row.router_id,
                    "previous_backup_id": row.previous_backup_id,
                    "new_backup_id": row.new_backup_id,
                    "trigger_type": row.trigger_type,
                    "previous_hash": row.previous_hash,
                    "current_hash": row.current_hash,
                    "added_lines": row.added_lines,
                    "removed_lines": row.removed_lines,
                    "diff_text": row.diff_text,
                    "acknowledged": row.acknowledged,
                    "acknowledged_at": _dt_to_iso(row.acknowledged_at),
                    "detected_at": _dt_to_iso(row.detected_at),
                }
                for row in db.query(RouterChangeEvent).order_by(RouterChangeEvent.id.asc()).all()
            ],
            "ispconfig_servers": [
                {
                    "id": row.id,
                    "vm_id": row.vm_id,
                    "api_url": row.api_url,
                    "username": row.username,
                    "password": row.password,
                    "verify_ssl": row.verify_ssl,
                    "ispconfig_server_id": row.ispconfig_server_id,
                    "last_sync_at": _dt_to_iso(row.last_sync_at),
                    "last_sync_status": row.last_sync_status,
                    "last_error": row.last_error,
                    "disk_stats_json": row.disk_stats_json,
                    "total_web_used_mb": row.total_web_used_mb,
                    "total_web_quota_mb": row.total_web_quota_mb,
                    "total_db_used_mb": row.total_db_used_mb,
                    "total_db_quota_mb": row.total_db_quota_mb,
                    "total_mail_used_mb": row.total_mail_used_mb,
                    "total_mail_quota_mb": row.total_mail_quota_mb,
                    "notes": row.notes,
                    "created_at": _dt_to_iso(row.created_at),
                    "updated_at": _dt_to_iso(row.updated_at),
                }
                for row in db.query(IspConfigServer).order_by(IspConfigServer.id.asc()).all()
            ],
            "ispconfig_panel_users": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_client_id": row.isp_client_id,
                    "sys_groupid": row.sys_groupid,
                    "username": row.username,
                    "company_name": row.company_name,
                    "contact_name": row.contact_name,
                    "email": row.email,
                    "active": row.active,
                    "mapped_client_id": row.mapped_client_id,
                }
                for row in db.query(IspConfigPanelUser).order_by(IspConfigPanelUser.id.asc()).all()
            ],
            "ispconfig_web_domains": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_domain_id": row.isp_domain_id,
                    "sys_groupid": row.sys_groupid,
                    "domain": row.domain,
                    "domain_type": row.domain_type,
                    "ip_address": row.ip_address,
                    "php_mode": row.php_mode,
                    "ssl_enabled": row.ssl_enabled,
                    "letsencrypt_enabled": row.letsencrypt_enabled,
                    "hd_quota_mb": row.hd_quota_mb,
                    "used_mb": row.used_mb,
                    "traffic_quota_mb": row.traffic_quota_mb,
                    "active": row.active,
                    "mapped_client_id": row.mapped_client_id,
                }
                for row in db.query(IspConfigWebDomain).order_by(IspConfigWebDomain.id.asc()).all()
            ],
            "ispconfig_ftp_users": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_ftp_id": row.isp_ftp_id,
                    "sys_groupid": row.sys_groupid,
                    "parent_domain_id": row.parent_domain_id,
                    "parent_domain_name": row.parent_domain_name,
                    "username": row.username,
                    "directory": row.directory,
                    "quota_mb": row.quota_mb,
                    "active": row.active,
                }
                for row in db.query(IspConfigFtpUser).order_by(IspConfigFtpUser.id.asc()).all()
            ],
            "ispconfig_shell_users": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_shell_id": row.isp_shell_id,
                    "sys_groupid": row.sys_groupid,
                    "parent_domain_id": row.parent_domain_id,
                    "parent_domain_name": row.parent_domain_name,
                    "username": row.username,
                    "chroot": row.chroot,
                    "directory": row.directory,
                    "quota_mb": row.quota_mb,
                    "active": row.active,
                }
                for row in db.query(IspConfigShellUser).order_by(IspConfigShellUser.id.asc()).all()
            ],
            "ispconfig_db_users": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_db_user_id": row.isp_db_user_id,
                    "sys_groupid": row.sys_groupid,
                    "username": row.username,
                }
                for row in db.query(IspConfigDbUser).order_by(IspConfigDbUser.id.asc()).all()
            ],
            "ispconfig_databases": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_database_id": row.isp_database_id,
                    "sys_groupid": row.sys_groupid,
                    "parent_domain_id": row.parent_domain_id,
                    "parent_domain_name": row.parent_domain_name,
                    "database_name": row.database_name,
                    "database_user": row.database_user,
                    "database_type": row.database_type,
                    "quota_mb": row.quota_mb,
                    "used_mb": row.used_mb,
                    "remote_access": row.remote_access,
                    "active": row.active,
                    "mapped_client_id": row.mapped_client_id,
                }
                for row in db.query(IspConfigDatabase).order_by(IspConfigDatabase.id.asc()).all()
            ],
            "ispconfig_mail_domains": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_mail_domain_id": row.isp_mail_domain_id,
                    "sys_groupid": row.sys_groupid,
                    "domain": row.domain,
                    "active": row.active,
                    "mapped_client_id": row.mapped_client_id,
                }
                for row in db.query(IspConfigMailDomain).order_by(IspConfigMailDomain.id.asc()).all()
            ],
            "ispconfig_mailboxes": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_mailuser_id": row.isp_mailuser_id,
                    "sys_groupid": row.sys_groupid,
                    "email": row.email,
                    "domain": row.domain,
                    "name": row.name,
                    "quota_mb": row.quota_mb,
                    "used_mb": row.used_mb,
                    "active": row.active,
                    "autoresponder": row.autoresponder,
                }
                for row in db.query(IspConfigMailbox).order_by(IspConfigMailbox.id.asc()).all()
            ],
            "ispconfig_mail_forwards": [
                {
                    "id": row.id,
                    "server_id": row.server_id,
                    "isp_forwarding_id": row.isp_forwarding_id,
                    "sys_groupid": row.sys_groupid,
                    "entry_type": row.entry_type,
                    "source": row.source,
                    "destination": row.destination,
                    "domain": row.domain,
                    "active": row.active,
                }
                for row in db.query(IspConfigMailForward).order_by(IspConfigMailForward.id.asc()).all()
            ],
        },
    }
    filename = f"proxmox-ip-manager-backup-{now.strftime('%Y%m%d-%H%M%S')}.json"
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/restore")
def restore_backup(payload: BackupPayload, db: Session = Depends(get_db)):
    if payload.version != 1:
        raise HTTPException(status_code=400, detail=f"Versione backup non supportata: {payload.version}")

    data = payload.data
    try:
        # Delete in reverse foreign-key order
        db.query(IspConfigMailForward).delete()
        db.query(IspConfigMailbox).delete()
        db.query(IspConfigMailDomain).delete()
        db.query(IspConfigDatabase).delete()
        db.query(IspConfigDbUser).delete()
        db.query(IspConfigShellUser).delete()
        db.query(IspConfigFtpUser).delete()
        db.query(IspConfigWebDomain).delete()
        db.query(IspConfigPanelUser).delete()
        db.query(IspConfigServer).delete()
        db.query(RouterChangeEvent).delete()
        db.query(RouterConfigBackup).delete()
        db.query(CustomerRouter).delete()
        db.query(DnsChangeItem).delete()
        db.query(DnsChangeBatch).delete()
        db.query(CloudflareDnsRecord).delete()
        db.query(PublicIp).delete()
        db.query(VirtualMachine).delete()
        db.query(IpSubnet).delete()
        db.query(Client).delete()
        db.query(ServiceType).delete()
        db.query(IntegrationSetting).delete()
        db.query(AuditLog).delete()
        db.flush()

        for row in data.integration_settings:
            db.add(
                IntegrationSetting(
                    key=row["key"],
                    value=row.get("value", ""),
                    updated_at=_iso_to_dt(row.get("updated_at")) or datetime.now(timezone.utc),
                )
            )

        for row in data.service_types:
            db.add(
                ServiceType(
                    id=row.get("id"),
                    name=row["name"],
                    description=row.get("description"),
                    is_default=bool(row.get("is_default", False)),
                )
            )

        for row in data.clients:
            db.add(
                Client(
                    id=row.get("id"),
                    fic_id=row["fic_id"],
                    name=row["name"],
                    vat_number=row.get("vat_number"),
                    tax_code=row.get("tax_code"),
                    email=row.get("email"),
                    phone=row.get("phone"),
                    address=row.get("address"),
                    city=row.get("city"),
                    country=row.get("country"),
                    synced_at=_iso_to_dt(row.get("synced_at")) or datetime.now(timezone.utc),
                )
            )

        for row in data.ip_subnets:
            db.add(
                IpSubnet(
                    id=row.get("id"),
                    name=row["name"],
                    cidr=row["cidr"],
                    network=row["network"],
                    prefix_length=row["prefix_length"],
                    gateway=row.get("gateway"),
                    mikrotik_interface=row.get("mikrotik_interface", "ether1"),
                    notes=row.get("notes"),
                    created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                )
            )
        db.flush()

        for row in data.virtual_machines:
            db.add(
                VirtualMachine(
                    id=row.get("id"),
                    proxmox_vmid=row["proxmox_vmid"],
                    node=row["node"],
                    vm_type=row["vm_type"],
                    name=row["name"],
                    proxmox_status=row.get("proxmox_status", "unknown"),
                    cpu_cores=row.get("cpu_cores"),
                    memory_mb=row.get("memory_mb"),
                    disk_gb=row.get("disk_gb"),
                    proxmox_private_ip=row.get("proxmox_private_ip"),
                    private_ip=row.get("private_ip"),
                    ownership_type=row.get("ownership_type", "direct"),
                    client_id=row.get("client_id"),
                    service_type=row.get("service_type"),
                    notes=row.get("notes"),
                    is_archived=bool(row.get("is_archived", False)),
                    archived_at=_iso_to_dt(row.get("archived_at")),
                    archive_reason=row.get("archive_reason"),
                    archived_public_ip=row.get("archived_public_ip"),
                    last_seen_at=_iso_to_dt(row.get("last_seen_at")) or datetime.now(timezone.utc),
                    created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                    updated_at=_iso_to_dt(row.get("updated_at")) or datetime.now(timezone.utc),
                )
            )
        db.flush()

        for row in data.public_ips:
            db.add(
                PublicIp(
                    id=row.get("id"),
                    subnet_id=row["subnet_id"],
                    ip_address=row["ip_address"],
                    status=row.get("status", "available"),
                    notes=row.get("notes"),
                    assigned_vm_id=row.get("assigned_vm_id"),
                    assigned_at=_iso_to_dt(row.get("assigned_at")),
                    mikrotik_address_id=row.get("mikrotik_address_id"),
                    mikrotik_dstnat_id=row.get("mikrotik_dstnat_id"),
                    mikrotik_srcnat_id=row.get("mikrotik_srcnat_id"),
                    mikrotik_synced=bool(row.get("mikrotik_synced", False)),
                    mikrotik_error=row.get("mikrotik_error"),
                )
            )

        for row in data.audit_logs:
            db.add(
                AuditLog(
                    id=row.get("id"),
                    action=row["action"],
                    entity_type=row["entity_type"],
                    entity_id=row.get("entity_id"),
                    details=row["details"],
                    status=row.get("status", "success"),
                    created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                )
            )

        for row in data.cloudflare_dns_records:
            db.add(
                CloudflareDnsRecord(
                    id=row.get("id"),
                    zone_id=row["zone_id"],
                    zone_name=row["zone_name"],
                    record_id=row["record_id"],
                    record_name=row["record_name"],
                    record_type=row.get("record_type", "A"),
                    content=row["content"],
                    proxied=bool(row.get("proxied", False)),
                    ttl=int(row.get("ttl", 1)),
                    synced_at=_iso_to_dt(row.get("synced_at")) or datetime.now(timezone.utc),
                )
            )

        for row in data.dns_change_batches:
            db.add(
                DnsChangeBatch(
                    id=row.get("id"),
                    vm_id=row.get("vm_id"),
                    vm_name=row["vm_name"],
                    old_ip=row["old_ip"],
                    new_ip=row["new_ip"],
                    status=row.get("status", "applied"),
                    rolled_back_at=_iso_to_dt(row.get("rolled_back_at")),
                    created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                )
            )
        db.flush()

        for row in data.dns_change_items:
            db.add(
                DnsChangeItem(
                    id=row.get("id"),
                    batch_id=row["batch_id"],
                    zone_id=row["zone_id"],
                    zone_name=row["zone_name"],
                    record_id=row["record_id"],
                    record_name=row["record_name"],
                    record_type=row.get("record_type", "A"),
                    old_content=row["old_content"],
                    new_content=row["new_content"],
                    status=row.get("status", "updated"),
                    error=row.get("error"),
                )
            )

        router_vendors: dict[int, str] = {}
        for row in data.customer_routers:
            r_obj = CustomerRouter(
                id=row.get("id"),
                name=row["name"],
                vendor=row.get("vendor", "mikrotik"),
                model=row.get("model"),
                client_id=row.get("client_id"),
                location=row.get("location"),
                management_host=row.get("management_host", ""),
                management_port=int(row.get("management_port", 8728)),
                api_protocol=row.get("api_protocol", "routeros_api"),
                use_ssl=bool(row.get("use_ssl", False)),
                verify_ssl=bool(row.get("verify_ssl", False)),
                rest_url=row.get("rest_url"),
                username=row.get("username"),
                password=row.get("password"),
                wan_ip=row.get("wan_ip"),
                lan_subnet=row.get("lan_subnet"),
                serial_number=row.get("serial_number"),
                firmware_version=row.get("firmware_version"),
                notes=row.get("notes"),
                auto_check_enabled=bool(row.get("auto_check_enabled", False)),
                check_interval_minutes=int(row.get("check_interval_minutes", 60)),
                auto_save_on_change=bool(row.get("auto_save_on_change", False)),
                webhook_url=row.get("webhook_url"),
                last_check_at=_iso_to_dt(row.get("last_check_at")),
                last_backup_at=_iso_to_dt(row.get("last_backup_at")),
                last_check_status=row.get("last_check_status", "never"),
                last_error=row.get("last_error"),
                has_unacknowledged_changes=bool(row.get("has_unacknowledged_changes", False)),
                latest_diff_summary=row.get("latest_diff_summary"),
                latest_diff_text=row.get("latest_diff_text"),
                latest_live_config=row.get("latest_live_config"),
                latest_live_hash=row.get("latest_live_hash"),
                created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                updated_at=_iso_to_dt(row.get("updated_at")) or datetime.now(timezone.utc),
            )
            db.add(r_obj)
            if row.get("id") is not None:
                router_vendors[int(row["id"])] = r_obj.vendor
        db.flush()

        for row in data.router_config_backups:
            created_at = _iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc)
            r_id = int(row["router_id"])
            ext = "rsc" if router_vendors.get(r_id) == "mikrotik" else "cfg"
            local_path = save_local_backup_file(
                router_id=r_id,
                version=int(row["version"]),
                config_text=row["config_text"],
                created_at=created_at,
                extension=ext,
            )
            db.add(
                RouterConfigBackup(
                    id=row.get("id"),
                    router_id=r_id,
                    version=int(row["version"]),
                    source=row.get("source", "manual"),
                    config_format=row.get("config_format", "routeros_api_snapshot"),
                    config_hash=row["config_hash"],
                    config_text=row["config_text"],
                    local_file_path=local_path,
                    firmware_version=row.get("firmware_version"),
                    identity=row.get("identity"),
                    notes=row.get("notes"),
                    created_at=created_at,
                )
            )
        db.flush()

        for row in data.router_change_events:
            db.add(
                RouterChangeEvent(
                    id=row.get("id"),
                    router_id=row["router_id"],
                    previous_backup_id=row.get("previous_backup_id"),
                    new_backup_id=row.get("new_backup_id"),
                    trigger_type=row.get("trigger_type", "manual"),
                    previous_hash=row["previous_hash"],
                    current_hash=row["current_hash"],
                    added_lines=int(row.get("added_lines", 0)),
                    removed_lines=int(row.get("removed_lines", 0)),
                    diff_text=row["diff_text"],
                    acknowledged=bool(row.get("acknowledged", False)),
                    acknowledged_at=_iso_to_dt(row.get("acknowledged_at")),
                    detected_at=_iso_to_dt(row.get("detected_at")) or datetime.now(timezone.utc),
                )
            )

        for row in data.ispconfig_servers:
            db.add(
                IspConfigServer(
                    id=row.get("id"),
                    vm_id=row["vm_id"],
                    api_url=row.get("api_url", ""),
                    username=row.get("username", ""),
                    password=row.get("password", ""),
                    verify_ssl=bool(row.get("verify_ssl", False)),
                    ispconfig_server_id=row.get("ispconfig_server_id"),
                    last_sync_at=_iso_to_dt(row.get("last_sync_at")),
                    last_sync_status=row.get("last_sync_status", "never"),
                    last_error=row.get("last_error"),
                    disk_stats_json=row.get("disk_stats_json"),
                    total_web_used_mb=float(row.get("total_web_used_mb", 0.0)),
                    total_web_quota_mb=float(row.get("total_web_quota_mb", 0.0)),
                    total_db_used_mb=float(row.get("total_db_used_mb", 0.0)),
                    total_db_quota_mb=float(row.get("total_db_quota_mb", 0.0)),
                    total_mail_used_mb=float(row.get("total_mail_used_mb", 0.0)),
                    total_mail_quota_mb=float(row.get("total_mail_quota_mb", 0.0)),
                    notes=row.get("notes"),
                    created_at=_iso_to_dt(row.get("created_at")) or datetime.now(timezone.utc),
                    updated_at=_iso_to_dt(row.get("updated_at")) or datetime.now(timezone.utc),
                )
            )
        db.flush()

        for row in data.ispconfig_panel_users:
            db.add(IspConfigPanelUser(**row))
        for row in data.ispconfig_web_domains:
            db.add(IspConfigWebDomain(**row))
        for row in data.ispconfig_ftp_users:
            db.add(IspConfigFtpUser(**row))
        for row in data.ispconfig_shell_users:
            db.add(IspConfigShellUser(**row))
        for row in data.ispconfig_db_users:
            db.add(IspConfigDbUser(**row))
        for row in data.ispconfig_databases:
            db.add(IspConfigDatabase(**row))
        for row in data.ispconfig_mail_domains:
            db.add(IspConfigMailDomain(**row))
        for row in data.ispconfig_mailboxes:
            db.add(IspConfigMailbox(**row))
        for row in data.ispconfig_mail_forwards:
            db.add(IspConfigMailForward(**row))

        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Ripristino backup fallito: {exc}") from exc

    counts = {
        "integration_settings": len(data.integration_settings),
        "service_types": len(data.service_types),
        "clients": len(data.clients),
        "ip_subnets": len(data.ip_subnets),
        "virtual_machines": len(data.virtual_machines),
        "public_ips": len(data.public_ips),
        "audit_logs": len(data.audit_logs),
        "customer_routers": len(data.customer_routers),
        "router_config_backups": len(data.router_config_backups),
        "ispconfig_servers": len(data.ispconfig_servers),
        "ispconfig_web_domains": len(data.ispconfig_web_domains),
    }
    log_audit(
        db,
        "RESTORE_BACKUP",
        "backup",
        f"Ripristinato backup completo ({counts['virtual_machines']} VM, {counts['ip_subnets']} subnet, {counts['clients']} clienti)",
    )
    return {"ok": True, "restored": counts}
