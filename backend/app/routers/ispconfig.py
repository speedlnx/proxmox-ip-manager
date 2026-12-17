from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import (
    Client,
    IspConfigDatabase,
    IspConfigMailDomain,
    IspConfigPanelUser,
    IspConfigServer,
    IspConfigWebDomain,
    VirtualMachine,
)
from app.schemas.schemas import (
    IspConfigClientMappingUpdate,
    IspConfigClientSummaryOut,
    IspConfigServerConfigIn,
    IspConfigServerDetailOut,
    IspConfigServerSummaryOut,
    IspConfigSyncResult,
)
from app.services.ispconfig_service import (
    ISPCONFIG_SERVICE_NAME,
    IspConfigClient,
    build_client_summary,
    build_server_detail,
    build_server_summary,
    normalize_ispconfig_url,
    sync_ispconfig_server,
)
from app.services.settings_service import log_audit

router = APIRouter(prefix="/api/ispconfig", tags=["ISPConfig"])


def _load_ispconfig_vm_or_404(db: Session, vm_id: int) -> VirtualMachine:
    vm = (
        db.query(VirtualMachine)
        .options(
            selectinload(VirtualMachine.client),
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
        .filter(VirtualMachine.id == vm_id, VirtualMachine.is_archived.is_(False))
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="Server VM/LXC non trovato")
    if vm.service_type != ISPCONFIG_SERVICE_NAME:
        raise HTTPException(
            status_code=400,
            detail=f"La macchina '{vm.name}' non ha la tipologia di servizio 'ISPConfig'.",
        )
    return vm


def _validate_client_or_404(db: Session, client_id: int | None) -> None:
    if client_id is not None and not db.get(Client, client_id):
        raise HTTPException(status_code=404, detail="Cliente non trovato")


@router.get("/servers", response_model=list[IspConfigServerSummaryOut])
def list_ispconfig_servers(db: Session = Depends(get_db)):
    vms = (
        db.query(VirtualMachine)
        .options(
            selectinload(VirtualMachine.client),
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
        .order_by(VirtualMachine.name.asc())
        .all()
    )
    return [build_server_summary(vm) for vm in vms]


@router.post("/sync-all", response_model=list[IspConfigSyncResult])
async def sync_all_ispconfig_servers(db: Session = Depends(get_db)):
    vms = (
        db.query(VirtualMachine)
        .options(selectinload(VirtualMachine.ispconfig_server))
        .filter(
            VirtualMachine.is_archived.is_(False),
            VirtualMachine.service_type == ISPCONFIG_SERVICE_NAME,
        )
        .order_by(VirtualMachine.name.asc())
        .all()
    )
    results: list[IspConfigSyncResult] = []
    for vm in vms:
        srv = vm.ispconfig_server
        if not srv or not srv.api_url or not srv.username or not srv.password:
            continue
        try:
            res = await sync_ispconfig_server(db, srv)
            results.append(res)
        except Exception as exc:
            results.append(
                IspConfigSyncResult(
                    vm_id=vm.id,
                    vm_name=vm.name,
                    warnings=[f"Errore sync: {exc}"],
                )
            )
    return results


@router.get("/client-summary", response_model=list[IspConfigClientSummaryOut])
def get_ispconfig_client_summary(
    client_id: int | None = Query(default=None),
    vm_id: int | None = Query(default=None),
    assigned: Literal["all", "yes", "no"] = Query(default="all"),
    only_active: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    return build_client_summary(
        db,
        client_id=client_id,
        vm_id=vm_id,
        assigned=assigned,
        only_active=only_active,
    )


@router.put("/servers/{vm_id}/config", response_model=IspConfigServerSummaryOut)
def configure_ispconfig_server(
    vm_id: int,
    payload: IspConfigServerConfigIn,
    db: Session = Depends(get_db),
):
    vm = _load_ispconfig_vm_or_404(db, vm_id)
    api_url = normalize_ispconfig_url(payload.api_url)
    if not api_url:
        raise HTTPException(status_code=400, detail="URL API ISPConfig non valido")

    srv = vm.ispconfig_server
    if srv is None:
        if not payload.password:
            raise HTTPException(status_code=400, detail="Inserisci la password dell'utente remoto ISPConfig")
        srv = IspConfigServer(
            vm_id=vm.id,
            api_url=api_url,
            username=payload.username.strip(),
            password=payload.password,
            verify_ssl=payload.verify_ssl,
            ispconfig_server_id=payload.ispconfig_server_id,
            notes=payload.notes,
        )
        db.add(srv)
    else:
        srv.api_url = api_url
        srv.username = payload.username.strip()
        if payload.password:
            srv.password = payload.password
        srv.verify_ssl = payload.verify_ssl
        srv.ispconfig_server_id = payload.ispconfig_server_id
        srv.notes = payload.notes

    db.commit()
    vm = _load_ispconfig_vm_or_404(db, vm_id)
    log_audit(
        db,
        "ISPCONFIG_CONFIG",
        "ispconfig",
        f"Configurata API ISPConfig per server {vm.name}",
        entity_id=str(vm.id),
    )
    return build_server_summary(vm)


@router.post("/servers/{vm_id}/test")
async def test_ispconfig_server(vm_id: int, db: Session = Depends(get_db)):
    vm = _load_ispconfig_vm_or_404(db, vm_id)
    srv = vm.ispconfig_server
    if not srv:
        raise HTTPException(status_code=400, detail="Configura prima le credenziali API ISPConfig del server")
    try:
        info = await IspConfigClient(
            api_url=srv.api_url,
            username=srv.username,
            password=srv.password,
            verify_ssl=srv.verify_ssl,
            ispconfig_server_id=srv.ispconfig_server_id,
        ).test_connection()
        srv.last_error = None
        db.commit()
        return {"ok": True, "info": info}
    except Exception as exc:
        srv.last_error = str(exc)
        db.commit()
        raise HTTPException(status_code=400, detail=f"Connessione ISPConfig fallita: {exc}") from exc


@router.post("/servers/{vm_id}/sync", response_model=IspConfigSyncResult)
async def sync_single_ispconfig_server(vm_id: int, db: Session = Depends(get_db)):
    vm = _load_ispconfig_vm_or_404(db, vm_id)
    srv = vm.ispconfig_server
    if not srv:
        raise HTTPException(status_code=400, detail="Configura prima le credenziali API ISPConfig del server")
    try:
        return await sync_ispconfig_server(db, srv)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Sincronizzazione ISPConfig fallita: {exc}") from exc


@router.get("/servers/{vm_id}/detail", response_model=IspConfigServerDetailOut)
def get_ispconfig_server_detail(vm_id: int, db: Session = Depends(get_db)):
    vm = _load_ispconfig_vm_or_404(db, vm_id)
    return build_server_detail(db, vm)


@router.patch("/panel-users/{panel_user_id}/client")
def assign_panel_user_client(
    panel_user_id: int,
    payload: IspConfigClientMappingUpdate,
    db: Session = Depends(get_db),
):
    _validate_client_or_404(db, payload.client_id)
    pu = db.get(IspConfigPanelUser, panel_user_id)
    if not pu:
        raise HTTPException(status_code=404, detail="Utente pannello ISPConfig non trovato")
    pu.mapped_client_id = payload.client_id
    db.commit()
    log_audit(
        db,
        "ISPCONFIG_MAP_CLIENT",
        "ispconfig",
        f"Associato utente pannello {pu.username} a client_id={payload.client_id}",
        entity_id=str(pu.id),
    )
    return {"ok": True, "id": pu.id, "mapped_client_id": pu.mapped_client_id}


@router.patch("/web-domains/{domain_id}/client")
def assign_web_domain_client(
    domain_id: int,
    payload: IspConfigClientMappingUpdate,
    db: Session = Depends(get_db),
):
    _validate_client_or_404(db, payload.client_id)
    wd = db.get(IspConfigWebDomain, domain_id)
    if not wd:
        raise HTTPException(status_code=404, detail="Dominio web ISPConfig non trovato")
    wd.mapped_client_id = payload.client_id
    db.commit()
    log_audit(
        db,
        "ISPCONFIG_MAP_CLIENT",
        "ispconfig",
        f"Associato sito {wd.domain} a client_id={payload.client_id}",
        entity_id=str(wd.id),
    )
    return {"ok": True, "id": wd.id, "mapped_client_id": wd.mapped_client_id}


@router.patch("/databases/{db_id}/client")
def assign_database_client(
    db_id: int,
    payload: IspConfigClientMappingUpdate,
    db: Session = Depends(get_db),
):
    _validate_client_or_404(db, payload.client_id)
    row = db.get(IspConfigDatabase, db_id)
    if not row:
        raise HTTPException(status_code=404, detail="Database ISPConfig non trovato")
    row.mapped_client_id = payload.client_id
    db.commit()
    log_audit(
        db,
        "ISPCONFIG_MAP_CLIENT",
        "ispconfig",
        f"Associato database {row.database_name} a client_id={payload.client_id}",
        entity_id=str(row.id),
    )
    return {"ok": True, "id": row.id, "mapped_client_id": row.mapped_client_id}


@router.patch("/mail-domains/{mail_domain_id}/client")
def assign_mail_domain_client(
    mail_domain_id: int,
    payload: IspConfigClientMappingUpdate,
    db: Session = Depends(get_db),
):
    _validate_client_or_404(db, payload.client_id)
    md = db.get(IspConfigMailDomain, mail_domain_id)
    if not md:
        raise HTTPException(status_code=404, detail="Dominio email ISPConfig non trovato")
    md.mapped_client_id = payload.client_id
    db.commit()
    log_audit(
        db,
        "ISPCONFIG_MAP_CLIENT",
        "ispconfig",
        f"Associato dominio email {md.domain} a client_id={payload.client_id}",
        entity_id=str(md.id),
    )
    return {"ok": True, "id": md.id, "mapped_client_id": md.mapped_client_id}
