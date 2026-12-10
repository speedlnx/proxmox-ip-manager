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
    DnsChangeBatch,
    DnsChangeItem,
    IntegrationSetting,
    IpSubnet,
    PublicIp,
    ServiceType,
    VirtualMachine,
)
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
    }
    log_audit(
        db,
        "RESTORE_BACKUP",
        "backup",
        f"Ripristinato backup completo ({counts['virtual_machines']} VM, {counts['ip_subnets']} subnet, {counts['clients']} clienti)",
    )
    return {"ok": True, "restored": counts}
