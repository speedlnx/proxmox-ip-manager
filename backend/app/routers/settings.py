from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, Client, CustomerRouter, PublicIp, ServiceType, VirtualMachine
from app.schemas.schemas import (
    AuditLogOut,
    DashboardStats,
    IntegrationSettingsIn,
    IntegrationSettingsOut,
    ServiceTypeCreate,
    ServiceTypeOut,
)
from app.services.cloudflare_service import CloudflareClient
from app.services.fattureincloud_service import FattureInCloudClient
from app.services.mikrotik_service import MikrotikClient
from app.services.proxmox_service import ProxmoxClient
from app.services.settings_service import get_runtime_settings, log_audit, save_runtime_settings

router = APIRouter(prefix="/api", tags=["Settings & Dashboard"])


@router.get("/dashboard/stats", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db)):
    active_vms = db.query(VirtualMachine).filter(VirtualMachine.is_archived.is_(False))
    total_active = active_vms.count()
    total_qemu = active_vms.filter(VirtualMachine.vm_type == "qemu").count()
    total_lxc = active_vms.filter(VirtualMachine.vm_type == "lxc").count()
    direct_managed = active_vms.filter(VirtualMachine.ownership_type == "direct").count()
    client_managed = active_vms.filter(VirtualMachine.ownership_type == "client").count()
    total_archived = db.query(VirtualMachine).filter(VirtualMachine.is_archived.is_(True)).count()
    total_clients = db.query(Client).count()

    total_ips = db.query(PublicIp).count()
    avail_ips = db.query(PublicIp).filter(PublicIp.status == "available").count()
    assigned_ips = db.query(PublicIp).filter(PublicIp.status == "assigned").count()
    reserved_ips = db.query(PublicIp).filter(PublicIp.status == "reserved").count()

    total_routers = db.query(CustomerRouter).count()
    mikrotik_routers = db.query(CustomerRouter).filter(CustomerRouter.vendor == "mikrotik").count()
    ubiquiti_routers = db.query(CustomerRouter).filter(CustomerRouter.vendor == "ubiquiti").count()
    routers_with_changes = (
        db.query(CustomerRouter).filter(CustomerRouter.has_unacknowledged_changes.is_(True)).count()
    )

    total_ispconfig_servers = active_vms.filter(VirtualMachine.service_type == "ISPConfig").count()

    return DashboardStats(
        total_active_vms=total_active,
        total_qemu=total_qemu,
        total_lxc=total_lxc,
        total_archived_vms=total_archived,
        direct_managed_vms=direct_managed,
        client_managed_vms=client_managed,
        total_clients=total_clients,
        total_public_ips=total_ips,
        available_public_ips=avail_ips,
        assigned_public_ips=assigned_ips,
        reserved_public_ips=reserved_ips,
        total_routers=total_routers,
        mikrotik_routers=mikrotik_routers,
        ubiquiti_routers=ubiquiti_routers,
        routers_with_changes=routers_with_changes,
        total_ispconfig_servers=total_ispconfig_servers,
    )


@router.get("/settings", response_model=IntegrationSettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return get_runtime_settings(db)


@router.put("/settings", response_model=IntegrationSettingsOut)
def update_settings(payload: IntegrationSettingsIn, db: Session = Depends(get_db)):
    saved = save_runtime_settings(db, payload)
    log_audit(db, "UPDATE_SETTINGS", "settings", "Impostazioni integrazioni aggiornate")
    return saved


@router.post("/settings/test-proxmox")
async def test_proxmox(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    try:
        info = await ProxmoxClient(cfg).test_connection()
        return {"ok": True, "info": info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connessione Proxmox fallita: {exc}") from exc


class FicTokenRequest(BaseModel):
    fic_access_token: str = ""


@router.post("/settings/test-fic")
async def test_fic(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    try:
        info = await FattureInCloudClient(cfg).test_connection()
        return {"ok": True, "info": info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connessione Fatture in Cloud fallita: {exc}") from exc


@router.post("/settings/fic-companies")
async def list_fic_companies(payload: FicTokenRequest | None = None, db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    if payload and payload.fic_access_token.strip():
        cfg = cfg.model_copy(update={"fic_access_token": payload.fic_access_token.strip()})
    try:
        companies = await FattureInCloudClient(cfg).list_companies()
        return {
            "companies": [
                {
                    "id": c.get("id"),
                    "name": c.get("name"),
                    "vat_number": c.get("vat_number"),
                    "tax_code": c.get("tax_code"),
                }
                for c in companies
            ]
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Rilevamento aziende Fatture in Cloud fallito: {exc}") from exc


@router.post("/settings/test-mikrotik")
def test_mikrotik(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    try:
        info = MikrotikClient(cfg).test_connection()
        return {"ok": True, "info": info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connessione MikroTik fallita: {exc}") from exc


@router.post("/settings/test-cloudflare")
async def test_cloudflare(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    try:
        info = await CloudflareClient(cfg).test_connection()
        return {"ok": True, "info": info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Connessione Cloudflare fallita: {exc}") from exc


@router.get("/service-types", response_model=list[ServiceTypeOut])
def list_service_types(db: Session = Depends(get_db)):
    return db.query(ServiceType).order_by(ServiceType.name.asc()).all()


@router.post("/service-types", response_model=ServiceTypeOut, status_code=201)
def create_service_type(payload: ServiceTypeCreate, db: Session = Depends(get_db)):
    name = payload.name.strip()
    if db.query(ServiceType).filter(ServiceType.name == name).first():
        raise HTTPException(status_code=409, detail="Tipologia servizio già esistente")
    st = ServiceType(name=name, description=payload.description, is_default=False)
    db.add(st)
    db.commit()
    db.refresh(st)
    return st


@router.delete("/service-types/{st_id}", status_code=204)
def delete_service_type(st_id: int, db: Session = Depends(get_db)):
    st = db.get(ServiceType, st_id)
    if not st:
        raise HTTPException(status_code=404, detail="Tipologia servizio non trovata")
    db.delete(st)
    db.commit()


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(limit: int = 50, db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
