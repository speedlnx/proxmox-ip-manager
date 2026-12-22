from datetime import datetime, timezone
from pathlib import Path
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Client, CustomerRouter, RouterChangeEvent, RouterConfigBackup
from app.schemas.schemas import (
    CustomerRouterCreate,
    CustomerRouterOut,
    CustomerRouterUpdate,
    ManualBackupCreate,
    RouterBatchCheckResult,
    RouterChangeEventOut,
    RouterCheckRequest,
    RouterCheckResult,
    RouterConfigBackupDetailOut,
    RouterConfigBackupOut,
    RouterDiffResult,
    RouterTriggerRequest,
)
from app.services.router_config_service import (
    check_router_config,
    compute_config_diff,
    create_router_backup,
    get_router_config_reader,
    router_to_out,
    run_batch_router_checks,
)
from app.services.settings_service import log_audit

router = APIRouter(prefix="/api/routers", tags=["Customer Routers"])


def _get_router_or_404(db: Session, router_id: int) -> CustomerRouter:
    obj = (
        db.query(CustomerRouter)
        .options(selectinload(CustomerRouter.client), selectinload(CustomerRouter.backups))
        .filter(CustomerRouter.id == router_id)
        .first()
    )
    if not obj:
        raise HTTPException(status_code=404, detail="Router non trovato")
    return obj


def _validate_client_id(db: Session, client_id: int | None) -> None:
    if client_id is not None and not db.get(Client, client_id):
        raise HTTPException(status_code=404, detail="Cliente non trovato")


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-")
    return cleaned or "router"


@router.get("", response_model=list[CustomerRouterOut])
def list_routers(
    vendor: str | None = Query(default=None),
    client_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    only_changed: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    q = db.query(CustomerRouter).options(
        selectinload(CustomerRouter.client),
        selectinload(CustomerRouter.backups),
    )
    if vendor:
        q = q.filter(CustomerRouter.vendor == vendor)
    if client_id is not None:
        q = q.filter(CustomerRouter.client_id == client_id)
    if only_changed:
        q = q.filter(CustomerRouter.has_unacknowledged_changes.is_(True))
    if search:
        like = f"%{search.strip()}%"
        q = q.outerjoin(Client, CustomerRouter.client_id == Client.id).filter(
            or_(
                CustomerRouter.name.ilike(like),
                CustomerRouter.management_host.ilike(like),
                CustomerRouter.model.ilike(like),
                CustomerRouter.location.ilike(like),
                CustomerRouter.wan_ip.ilike(like),
                CustomerRouter.lan_subnet.ilike(like),
                Client.name.ilike(like),
            )
        )
    rows = q.order_by(CustomerRouter.name.asc()).all()
    return [router_to_out(r) for r in rows]


@router.post("", response_model=CustomerRouterOut, status_code=201)
def create_router(payload: CustomerRouterCreate, db: Session = Depends(get_db)):
    _validate_client_id(db, payload.client_id)

    api_protocol = payload.api_protocol
    management_port = payload.management_port
    if payload.vendor == "ubiquiti" and api_protocol in ("routeros_api", "routeros_rest"):
        api_protocol = "unifi_api"
        if management_port == 8728:
            management_port = 443

    obj = CustomerRouter(
        name=payload.name.strip(),
        vendor=payload.vendor,
        model=payload.model.strip() if payload.model else None,
        client_id=payload.client_id,
        location=payload.location.strip() if payload.location else None,
        management_host=payload.management_host.strip(),
        management_port=management_port,
        api_protocol=api_protocol,
        use_ssl=payload.use_ssl,
        verify_ssl=payload.verify_ssl,
        rest_url=payload.rest_url.strip() if payload.rest_url else None,
        username=payload.username.strip() if payload.username else None,
        password=payload.password,
        wan_ip=payload.wan_ip.strip() if payload.wan_ip else None,
        lan_subnet=payload.lan_subnet.strip() if payload.lan_subnet else None,
        serial_number=payload.serial_number.strip() if payload.serial_number else None,
        firmware_version=payload.firmware_version.strip() if payload.firmware_version else None,
        notes=payload.notes,
        auto_check_enabled=payload.auto_check_enabled,
        check_interval_minutes=payload.check_interval_minutes,
        auto_save_on_change=payload.auto_save_on_change,
        webhook_url=payload.webhook_url.strip() if payload.webhook_url else None,
    )
    db.add(obj)
    db.commit()
    obj = _get_router_or_404(db, obj.id)
    log_audit(
        db,
        "CREATE_ROUTER",
        "router",
        f"Aggiunto router {obj.name} ({obj.vendor})",
        entity_id=str(obj.id),
    )
    return router_to_out(obj)


@router.post("/check-all", response_model=RouterBatchCheckResult)
def check_all_mikrotik_routers(
    payload: RouterCheckRequest | None = None,
    db: Session = Depends(get_db),
):
    routers = (
        db.query(CustomerRouter)
        .options(selectinload(CustomerRouter.client), selectinload(CustomerRouter.backups))
        .filter(
            or_(
                CustomerRouter.vendor == "mikrotik",
                (CustomerRouter.vendor == "ubiquiti") & (CustomerRouter.api_protocol == "unifi_api"),
            )
        )
        .order_by(CustomerRouter.name.asc())
        .all()
    )
    save_if_changed = payload.save_if_changed if payload else None
    return run_batch_router_checks(db, routers, trigger_type="manual", save_if_changed=save_if_changed)


@router.post("/triggers/run", response_model=RouterBatchCheckResult)
def run_router_trigger(
    payload: RouterTriggerRequest | None = None,
    db: Session = Depends(get_db),
):
    req = payload or RouterTriggerRequest()
    q = (
        db.query(CustomerRouter)
        .options(selectinload(CustomerRouter.client), selectinload(CustomerRouter.backups))
        .filter(
            or_(
                CustomerRouter.vendor == "mikrotik",
                (CustomerRouter.vendor == "ubiquiti") & (CustomerRouter.api_protocol == "unifi_api"),
            )
        )
    )
    if req.router_id is not None:
        q = q.filter(CustomerRouter.id == req.router_id)
    if req.client_id is not None:
        q = q.filter(CustomerRouter.client_id == req.client_id)
    if req.only_auto_enabled:
        q = q.filter(CustomerRouter.auto_check_enabled.is_(True))

    routers = q.order_by(CustomerRouter.name.asc()).all()
    if req.router_id is not None and not routers:
        raise HTTPException(status_code=404, detail="Router MikroTik non trovato per il trigger")

    return run_batch_router_checks(
        db,
        routers,
        trigger_type="api_trigger",
        save_if_changed=req.save_if_changed,
    )


@router.get("/{router_id}", response_model=CustomerRouterOut)
def get_router(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    return router_to_out(obj)


@router.patch("/{router_id}", response_model=CustomerRouterOut)
def update_router(router_id: int, payload: CustomerRouterUpdate, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    data = payload.model_dump(exclude_unset=True)

    if "client_id" in data:
        _validate_client_id(db, data["client_id"])

    # Do not overwrite stored password if omitted or empty string unless explicitly changed to a non-empty value
    if "password" in data and (data["password"] is None or data["password"] == ""):
        data.pop("password")

    for field, value in data.items():
        if isinstance(value, str) and field in {
            "name",
            "model",
            "location",
            "management_host",
            "rest_url",
            "username",
            "wan_ip",
            "lan_subnet",
            "serial_number",
            "firmware_version",
            "webhook_url",
        }:
            cleaned = value.strip()
            value = cleaned if cleaned or field == "management_host" else None
        setattr(obj, field, value)

    db.commit()
    obj = _get_router_or_404(db, router_id)
    log_audit(
        db,
        "UPDATE_ROUTER",
        "router",
        f"Aggiornato router {obj.name}",
        entity_id=str(obj.id),
    )
    return router_to_out(obj)


@router.delete("/{router_id}", status_code=204)
def delete_router(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    name = obj.name
    db.delete(obj)
    db.commit()
    log_audit(db, "DELETE_ROUTER", "router", f"Eliminato router {name}", entity_id=str(router_id))


class RouterDetectRequest(BaseModel):
    router_id: int | None = None
    vendor: str = "mikrotik"
    management_host: str = ""
    management_port: int = 8728
    api_protocol: str = "routeros_api"
    use_ssl: bool = False
    verify_ssl: bool = False
    rest_url: str | None = None
    username: str | None = None
    password: str | None = None


@router.post("/detect-info")
def detect_router_info(payload: RouterDetectRequest, db: Session = Depends(get_db)):
    if payload.vendor not in {"mikrotik", "ubiquiti"}:
        raise HTTPException(
            status_code=400,
            detail="Il rilevamento automatico via API è supportato per MikroTik e Ubiquiti UniFi.",
        )

    password = payload.password or ""
    if not password and payload.router_id is not None:
        existing = _get_router_or_404(db, payload.router_id)
        password = existing.password or ""

    temp_router = CustomerRouter(
        name="temp-detect",
        vendor=payload.vendor,
        management_host=payload.management_host,
        management_port=payload.management_port,
        api_protocol=payload.api_protocol,
        use_ssl=payload.use_ssl,
        verify_ssl=payload.verify_ssl,
        rest_url=payload.rest_url,
        username=payload.username,
        password=password,
    )
    try:
        info = get_router_config_reader(temp_router).test_connection()
        return {"ok": True, **info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Rilevamento router fallito: {exc}") from exc


@router.post("/{router_id}/test")
def test_router_connection(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    if obj.vendor not in {"mikrotik", "ubiquiti"}:
        raise HTTPException(
            status_code=400,
            detail="Il test API automatico è disponibile solo per router MikroTik e Ubiquiti UniFi.",
        )
    try:
        info = get_router_config_reader(obj).test_connection()
        if info.get("version"):
            obj.firmware_version = str(info["version"])
        detected_model = info.get("model") or info.get("board_name")
        if detected_model and not obj.model:
            obj.model = str(detected_model)
        if info.get("serial_number") and not obj.serial_number:
            obj.serial_number = str(info["serial_number"])
        obj.last_error = None
        db.commit()
        return {"ok": True, "info": info}
    except Exception as exc:
        obj.last_error = str(exc)
        db.commit()
        raise HTTPException(status_code=400, detail=f"Connessione router fallita: {exc}") from exc


@router.post("/{router_id}/backup", response_model=RouterConfigBackupDetailOut, status_code=201)
def create_live_router_backup(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    if obj.vendor not in {"mikrotik", "ubiquiti"}:
        raise HTTPException(
            status_code=400,
            detail="Il backup automatico via API è disponibile per router MikroTik e Ubiquiti UniFi.",
        )
    try:
        snapshot = get_router_config_reader(obj).fetch_config_snapshot()
    except Exception as exc:
        obj.last_error = str(exc)
        obj.last_check_status = "error"
        db.commit()
        log_audit(
            db,
            "ROUTER_BACKUP",
            "router",
            f"Errore backup router {obj.name}: {exc}",
            entity_id=str(obj.id),
            status="error",
        )
        raise HTTPException(status_code=400, detail=f"Lettura configurazione MikroTik fallita: {exc}") from exc

    backup = create_router_backup(
        db=db,
        router=obj,
        config_text=snapshot.config_text,
        source="manual",
        config_format="routeros_api_snapshot",
        firmware_version=snapshot.firmware_version,
        identity=snapshot.identity,
        notes="Backup manuale via API",
    )
    obj.last_check_at = backup.created_at
    obj.last_check_status = "ok"
    obj.last_error = None
    obj.has_unacknowledged_changes = False
    obj.latest_diff_summary = None
    obj.latest_diff_text = None
    obj.latest_live_config = None
    obj.latest_live_hash = snapshot.config_hash

    db.query(RouterChangeEvent).filter(
        RouterChangeEvent.router_id == obj.id,
        RouterChangeEvent.acknowledged.is_(False),
    ).update(
        {"acknowledged": True, "acknowledged_at": datetime.now(timezone.utc)},
        synchronize_session=False,
    )

    db.commit()
    db.refresh(backup)
    log_audit(
        db,
        "ROUTER_BACKUP",
        "router",
        f"Salvato backup v{backup.version} per router {obj.name}",
        entity_id=str(obj.id),
    )
    return backup


@router.post("/{router_id}/backups/manual", response_model=RouterConfigBackupDetailOut, status_code=201)
def create_manual_router_backup(
    router_id: int,
    payload: ManualBackupCreate,
    db: Session = Depends(get_db),
):
    obj = _get_router_or_404(db, router_id)
    backup = create_router_backup(
        db=db,
        router=obj,
        config_text=payload.config_text,
        source="manual_upload",
        config_format=payload.config_format,
        firmware_version=obj.firmware_version,
        notes=payload.notes or "Backup caricato manualmente",
    )
    obj.has_unacknowledged_changes = False
    obj.last_check_status = "ok"
    obj.latest_diff_summary = None
    obj.latest_diff_text = None
    obj.latest_live_config = None
    obj.latest_live_hash = backup.config_hash
    db.commit()
    db.refresh(backup)
    log_audit(
        db,
        "ROUTER_BACKUP_MANUAL",
        "router",
        f"Caricato backup manuale v{backup.version} per router {obj.name}",
        entity_id=str(obj.id),
    )
    return backup


@router.get("/{router_id}/backups", response_model=list[RouterConfigBackupOut])
def list_router_backups(router_id: int, db: Session = Depends(get_db)):
    _get_router_or_404(db, router_id)
    return (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.router_id == router_id)
        .order_by(RouterConfigBackup.version.desc())
        .all()
    )


@router.get("/{router_id}/backups/diff", response_model=RouterDiffResult)
def diff_router_backups(
    router_id: int,
    from_id: int = Query(...),
    to_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    obj = _get_router_or_404(db, router_id)
    from_b = (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.id == from_id, RouterConfigBackup.router_id == router_id)
        .first()
    )
    if not from_b:
        raise HTTPException(status_code=404, detail="Backup di partenza non trovato")

    if to_id is not None:
        to_b = (
            db.query(RouterConfigBackup)
            .filter(RouterConfigBackup.id == to_id, RouterConfigBackup.router_id == router_id)
            .first()
        )
        if not to_b:
            raise HTTPException(status_code=404, detail="Backup di destinazione non trovato")
        to_label = f"v{to_b.version} ({to_b.created_at.strftime('%Y-%m-%d %H:%M')})"
        to_text = to_b.config_text
    elif obj.latest_live_config:
        to_label = "live (non ancora salvata)"
        to_text = obj.latest_live_config
    else:
        raise HTTPException(status_code=400, detail="Specifica to_id oppure esegui prima un controllo configurazione")

    diff_text, added, removed, summary = compute_config_diff(
        from_b.config_text,
        to_text,
        from_label=f"v{from_b.version} ({from_b.created_at.strftime('%Y-%m-%d %H:%M')})",
        to_label=to_label,
    )
    return RouterDiffResult(
        from_label=f"v{from_b.version}",
        to_label=to_label,
        changed=bool(added or removed),
        added_lines=added,
        removed_lines=removed,
        summary=summary,
        diff_text=diff_text,
    )


@router.get("/{router_id}/backups/{backup_id}", response_model=RouterConfigBackupDetailOut)
def get_router_backup_detail(router_id: int, backup_id: int, db: Session = Depends(get_db)):
    _get_router_or_404(db, router_id)
    backup = (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.id == backup_id, RouterConfigBackup.router_id == router_id)
        .first()
    )
    if not backup:
        raise HTTPException(status_code=404, detail="Backup non trovato")
    return backup


@router.get("/{router_id}/backups/{backup_id}/download")
def download_router_backup(router_id: int, backup_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    backup = (
        db.query(RouterConfigBackup)
        .filter(RouterConfigBackup.id == backup_id, RouterConfigBackup.router_id == router_id)
        .first()
    )
    if not backup:
        raise HTTPException(status_code=404, detail="Backup non trovato")

    content = backup.config_text
    if not content and backup.local_file_path:
        p = Path(backup.local_file_path)
        if p.is_file():
            content = p.read_text(encoding="utf-8")

    ext = "rsc" if obj.vendor == "mikrotik" else "cfg"
    filename = f"{_safe_filename(obj.name)}-v{backup.version}.{ext}"
    return PlainTextResponse(
        content=content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{router_id}/check-config", response_model=RouterCheckResult)
def check_single_router_config(
    router_id: int,
    payload: RouterCheckRequest | None = None,
    db: Session = Depends(get_db),
):
    obj = _get_router_or_404(db, router_id)
    if obj.vendor not in {"mikrotik", "ubiquiti"}:
        raise HTTPException(
            status_code=400,
            detail="Il rilevamento automatico delle modifiche è supportato per MikroTik e Ubiquiti UniFi.",
        )
    save_if_changed = payload.save_if_changed if payload else None
    return check_router_config(db, obj, trigger_type="manual", save_if_changed=save_if_changed)


@router.post("/{router_id}/trigger-check", response_model=RouterCheckResult)
def trigger_single_router_check(
    router_id: int,
    payload: RouterCheckRequest | None = None,
    db: Session = Depends(get_db),
):
    obj = _get_router_or_404(db, router_id)
    if obj.vendor not in {"mikrotik", "ubiquiti"}:
        raise HTTPException(
            status_code=400,
            detail="Il trigger automatico è supportato per MikroTik e Ubiquiti UniFi.",
        )
    save_if_changed = payload.save_if_changed if payload else None
    return check_router_config(db, obj, trigger_type="api_trigger", save_if_changed=save_if_changed)


@router.post("/{router_id}/accept-changes", response_model=RouterConfigBackupDetailOut)
def accept_and_save_live_changes(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    if not obj.latest_live_config:
        raise HTTPException(
            status_code=400,
            detail="Nessuna configurazione live pendente da salvare: esegui prima un controllo configurazione.",
        )
    backup = create_router_backup(
        db=db,
        router=obj,
        config_text=obj.latest_live_config,
        source="manual",
        config_format="routeros_api_snapshot",
        firmware_version=obj.firmware_version,
        notes=f"Accettate modifiche rilevate ({obj.latest_diff_summary or 'diff confermato'})",
    )
    now = datetime.now(timezone.utc)
    obj.last_check_status = "ok"
    obj.has_unacknowledged_changes = False
    obj.latest_diff_summary = None
    obj.latest_diff_text = None
    obj.latest_live_config = None
    obj.latest_live_hash = backup.config_hash

    db.query(RouterChangeEvent).filter(
        RouterChangeEvent.router_id == obj.id,
        RouterChangeEvent.acknowledged.is_(False),
    ).update(
        {
            "acknowledged": True,
            "acknowledged_at": now,
            "new_backup_id": backup.id,
        },
        synchronize_session=False,
    )

    db.commit()
    db.refresh(backup)
    log_audit(
        db,
        "ROUTER_ACCEPT_CHANGES",
        "router",
        f"Salvate modifiche come backup v{backup.version} per router {obj.name}",
        entity_id=str(obj.id),
    )
    return backup


@router.post("/{router_id}/acknowledge-changes", response_model=CustomerRouterOut)
def acknowledge_router_changes(router_id: int, db: Session = Depends(get_db)):
    obj = _get_router_or_404(db, router_id)
    now = datetime.now(timezone.utc)
    obj.has_unacknowledged_changes = False
    if obj.last_check_status == "changed":
        obj.last_check_status = "ok"
    db.query(RouterChangeEvent).filter(
        RouterChangeEvent.router_id == obj.id,
        RouterChangeEvent.acknowledged.is_(False),
    ).update(
        {"acknowledged": True, "acknowledged_at": now},
        synchronize_session=False,
    )
    db.commit()
    obj = _get_router_or_404(db, router_id)
    log_audit(
        db,
        "ROUTER_ACK_CHANGES",
        "router",
        f"Segnate come verificate le modifiche del router {obj.name}",
        entity_id=str(obj.id),
    )
    return router_to_out(obj)


@router.get("/{router_id}/changes", response_model=list[RouterChangeEventOut])
def list_router_changes(router_id: int, db: Session = Depends(get_db)):
    _get_router_or_404(db, router_id)
    return (
        db.query(RouterChangeEvent)
        .filter(RouterChangeEvent.router_id == router_id)
        .order_by(RouterChangeEvent.detected_at.desc())
        .all()
    )
