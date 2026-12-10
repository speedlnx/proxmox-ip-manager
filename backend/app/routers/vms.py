from datetime import datetime, timezone
import ipaddress
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import Client, CloudflareDnsRecord, DnsChangeBatch, DnsChangeItem, PublicIp, VirtualMachine
from app.schemas.schemas import (
    ArchiveVmRequest,
    AssignPublicIpRequest,
    ChangeIpResult,
    ChangePublicIpRequest,
    SyncResult,
    UnassignPublicIpRequest,
    VirtualMachineOut,
    VirtualMachineUpdate,
)
from app.services.cloudflare_service import CloudflareClient
from app.services.mikrotik_service import MikrotikClient
from app.services.proxmox_service import ProxmoxClient
from app.services.settings_service import get_runtime_settings, log_audit

router = APIRouter(prefix="/api/vms", tags=["Virtual Machines"])


def _to_vm_out(vm: VirtualMachine) -> VirtualMachineOut:
    return VirtualMachineOut(
        id=vm.id,
        proxmox_vmid=vm.proxmox_vmid,
        node=vm.node,
        vm_type=vm.vm_type,
        name=vm.name,
        proxmox_status=vm.proxmox_status,
        cpu_cores=vm.cpu_cores,
        memory_mb=vm.memory_mb,
        disk_gb=vm.disk_gb,
        proxmox_private_ip=vm.proxmox_private_ip,
        private_ip=vm.private_ip,
        ownership_type=vm.ownership_type,
        client_id=vm.client_id,
        client_name=vm.client.name if vm.client else None,
        service_type=vm.service_type,
        notes=vm.notes,
        is_archived=vm.is_archived,
        archived_at=vm.archived_at,
        archive_reason=vm.archive_reason,
        archived_public_ip=vm.archived_public_ip,
        public_ip_id=vm.public_ip.id if vm.public_ip else None,
        public_ip_address=vm.public_ip.ip_address if vm.public_ip else None,
        mikrotik_synced=vm.public_ip.mikrotik_synced if vm.public_ip else None,
        mikrotik_error=vm.public_ip.mikrotik_error if vm.public_ip else None,
        last_seen_at=vm.last_seen_at,
        created_at=vm.created_at,
        updated_at=vm.updated_at,
    )


def _release_vm_public_ip(
    db: Session,
    vm: VirtualMachine,
    remove_from_mikrotik: bool = True,
    keep_archive_record: bool = False,
) -> str | None:
    """Release any PublicIp attached to the VM and optionally clean up MikroTik rules."""
    pub_ip = vm.public_ip
    if not pub_ip:
        return None

    released_addr = pub_ip.ip_address
    if keep_archive_record:
        vm.archived_public_ip = released_addr

    if remove_from_mikrotik and pub_ip.mikrotik_synced:
        cfg = get_runtime_settings(db)
        mt = MikrotikClient(cfg)
        mt.remove_public_ip(
            address_id=pub_ip.mikrotik_address_id,
            dstnat_id=pub_ip.mikrotik_dstnat_id,
            srcnat_id=pub_ip.mikrotik_srcnat_id,
            public_ip=pub_ip.ip_address,
            prefix_length=pub_ip.subnet.prefix_length if pub_ip.subnet else None,
        )

    pub_ip.assigned_vm_id = None
    pub_ip.assigned_at = None
    pub_ip.status = "available"
    pub_ip.mikrotik_address_id = None
    pub_ip.mikrotik_dstnat_id = None
    pub_ip.mikrotik_srcnat_id = None
    pub_ip.mikrotik_synced = False
    pub_ip.mikrotik_error = None
    db.flush()
    return released_addr


@router.get("", response_model=list[VirtualMachineOut])
def list_vms(
    archived: bool = Query(default=False),
    ownership_type: str | None = Query(default=None),
    client_id: int | None = Query(default=None),
    vm_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    q = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip))
        .filter(VirtualMachine.is_archived == archived)
    )
    if ownership_type:
        q = q.filter(VirtualMachine.ownership_type == ownership_type)
    if client_id is not None:
        q = q.filter(VirtualMachine.client_id == client_id)
    if vm_type:
        q = q.filter(VirtualMachine.vm_type == vm_type)
    if search:
        like = f"%{search.strip()}%"
        q = q.filter(
            or_(
                VirtualMachine.name.ilike(like),
                VirtualMachine.private_ip.ilike(like),
                VirtualMachine.node.ilike(like),
                VirtualMachine.service_type.ilike(like),
            )
        )
    vms = q.order_by(VirtualMachine.proxmox_vmid.asc()).all()
    return [_to_vm_out(vm) for vm in vms]


@router.post("/sync", response_model=SyncResult)
async def sync_proxmox_vms(db: Session = Depends(get_db)):
    cfg = get_runtime_settings(db)
    pve = ProxmoxClient(cfg)
    try:
        remote_vms = await pve.list_vms_and_containers()
    except Exception as exc:
        log_audit(db, "PROXMOX_SYNC", "virtual_machine", f"Errore sync Proxmox: {exc}", status="error")
        raise HTTPException(status_code=400, detail=f"Errore connessione Proxmox: {exc}") from exc

    now = datetime.now(timezone.utc)
    result = SyncResult()
    seen_keys: set[tuple[int, str, str]] = set()

    for r in remote_vms:
        key = (r.vmid, r.node, r.vm_type)
        seen_keys.add(key)
        existing = (
            db.query(VirtualMachine)
            .filter(
                VirtualMachine.proxmox_vmid == r.vmid,
                VirtualMachine.node == r.node,
                VirtualMachine.vm_type == r.vm_type,
                VirtualMachine.is_archived.is_(False),
            )
            .first()
        )
        if existing:
            existing.name = r.name
            existing.proxmox_status = r.status
            existing.cpu_cores = r.cpu_cores
            existing.memory_mb = r.memory_mb
            existing.disk_gb = r.disk_gb
            existing.proxmox_private_ip = r.private_ip
            if not existing.private_ip and r.private_ip:
                existing.private_ip = r.private_ip
            existing.last_seen_at = now
            result.updated += 1
        else:
            db.add(
                VirtualMachine(
                    proxmox_vmid=r.vmid,
                    node=r.node,
                    vm_type=r.vm_type,
                    name=r.name,
                    proxmox_status=r.status,
                    cpu_cores=r.cpu_cores,
                    memory_mb=r.memory_mb,
                    disk_gb=r.disk_gb,
                    proxmox_private_ip=r.private_ip,
                    private_ip=r.private_ip,
                    ownership_type="direct",
                    last_seen_at=now,
                )
            )
            result.imported += 1

    # Archive active VMs that no longer exist on Proxmox and release their public IPs
    active_vms = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.public_ip).joinedload(PublicIp.subnet))
        .filter(VirtualMachine.is_archived.is_(False))
        .all()
    )
    for vm in active_vms:
        if (vm.proxmox_vmid, vm.node, vm.vm_type) not in seen_keys:
            try:
                released = _release_vm_public_ip(
                    db, vm, remove_from_mikrotik=True, keep_archive_record=True
                )
                if released:
                    result.released_ips += 1
            except Exception as exc:
                result.errors.append(
                    f"IP {vm.public_ip.ip_address if vm.public_ip else ''} rilasciato solo su DB (errore MikroTik: {exc})"
                )
                _release_vm_public_ip(
                    db, vm, remove_from_mikrotik=False, keep_archive_record=True
                )
                result.released_ips += 1

            vm.is_archived = True
            vm.proxmox_status = "deleted"
            vm.archived_at = now
            vm.archive_reason = "Rimossa da Proxmox durante sincronizzazione"
            result.archived += 1

    db.commit()
    log_audit(
        db,
        "PROXMOX_SYNC",
        "virtual_machine",
        f"Sync completata: {result.imported} importate, {result.updated} aggiornate, {result.archived} archiviate, {result.released_ips} IP liberati.",
    )
    return result


@router.patch("/{vm_id}", response_model=VirtualMachineOut)
def update_vm(vm_id: int, payload: VirtualMachineUpdate, db: Session = Depends(get_db)):
    vm = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip))
        .filter(VirtualMachine.id == vm_id)
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM/LXC non trovata")

    if payload.ownership_type is not None:
        vm.ownership_type = payload.ownership_type
        if payload.ownership_type == "direct":
            vm.client_id = None

    if payload.client_id is not None:
        if vm.ownership_type == "client" or payload.ownership_type == "client":
            client = db.get(Client, payload.client_id)
            if not client:
                raise HTTPException(status_code=404, detail="Cliente non trovato in rubrica")
            vm.client_id = client.id

    if payload.service_type is not None:
        vm.service_type = payload.service_type.strip() or None

    if payload.private_ip is not None:
        ip_val = payload.private_ip.strip()
        if ip_val:
            try:
                ipaddress.IPv4Address(ip_val)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Indirizzo IP privato non valido: {ip_val}") from exc
            vm.private_ip = ip_val
        else:
            vm.private_ip = None

    if payload.notes is not None:
        vm.notes = payload.notes

    db.commit()
    db.refresh(vm)
    log_audit(db, "VM_UPDATE", "virtual_machine", f"Aggiornata {vm.name} (VMID {vm.proxmox_vmid})", str(vm.id))
    return _to_vm_out(vm)


def _validate_mikrotik_network(address_mode: str, mikrotik_network: str | None) -> str | None:
    if address_mode != "manual_network":
        return None
    val = (mikrotik_network or "").strip()
    if not val:
        raise HTTPException(
            status_code=400,
            detail="Specifica l'indirizzo IP di network manuale per MikroTik.",
        )
    try:
        ipaddress.IPv4Address(val)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Indirizzo IP network MikroTik non valido: {val}",
        ) from exc
    return val


@router.post("/{vm_id}/assign-ip", response_model=VirtualMachineOut)
def assign_public_ip(vm_id: int, payload: AssignPublicIpRequest, db: Session = Depends(get_db)):
    manual_net = (
        _validate_mikrotik_network(payload.mikrotik_address_mode, payload.mikrotik_network)
        if payload.apply_mikrotik
        else None
    )
    vm = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip).joinedload(PublicIp.subnet))
        .filter(VirtualMachine.id == vm_id)
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM/LXC non trovata")
    if vm.is_archived:
        raise HTTPException(status_code=400, detail="Impossibile assegnare un IP a una macchina archiviata")

    if not vm.private_ip:
        raise HTTPException(
            status_code=400,
            detail="Specifica prima l'indirizzo IP privato della VM/LXC (necessario per le regole netmap su MikroTik).",
        )

    target_ip = (
        db.query(PublicIp)
        .options(joinedload(PublicIp.subnet))
        .filter(PublicIp.id == payload.public_ip_id)
        .first()
    )
    if not target_ip:
        raise HTTPException(status_code=404, detail="Indirizzo IP pubblico non trovato")
    if target_ip.subnet and target_ip.subnet.prefix_length < 31:
        net = ipaddress.IPv4Network(target_ip.subnet.cidr, strict=False)
        if target_ip.ip_address in {str(net.network_address), str(net.broadcast_address)}:
            raise HTTPException(
                status_code=400,
                detail=f"L'IP {target_ip.ip_address} è un indirizzo di rete o broadcast e non è assegnabile.",
            )
    if target_ip.status != "available" or target_ip.assigned_vm_id is not None:
        raise HTTPException(status_code=400, detail=f"L'IP {target_ip.ip_address} non è disponibile")

    # Release existing IP if VM already has one
    if vm.public_ip and vm.public_ip.id != target_ip.id:
        try:
            _release_vm_public_ip(db, vm, remove_from_mikrotik=payload.apply_mikrotik)
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Errore rimozione vecchio IP su MikroTik: {exc}",
            ) from exc

    if payload.apply_mikrotik:
        cfg = get_runtime_settings(db)
        mt = MikrotikClient(cfg)
        try:
            mt_res = mt.configure_public_ip(
                public_ip=target_ip.ip_address,
                prefix_length=target_ip.subnet.prefix_length,
                network=target_ip.subnet.network,
                interface=target_ip.subnet.mikrotik_interface,
                private_ip=vm.private_ip,
                vm_name=vm.name,
                vmid=vm.proxmox_vmid,
                address_mode=payload.mikrotik_address_mode,
                manual_network=manual_net,
            )
            target_ip.mikrotik_address_id = mt_res.address_id
            target_ip.mikrotik_dstnat_id = mt_res.dstnat_id
            target_ip.mikrotik_srcnat_id = mt_res.srcnat_id
            target_ip.mikrotik_synced = True
            target_ip.mikrotik_error = None
        except Exception as exc:
            log_audit(
                db,
                "MIKROTIK_ASSIGN_IP",
                "public_ip",
                f"Errore configurazione MikroTik per {target_ip.ip_address} -> {vm.private_ip}: {exc}",
                str(target_ip.id),
                status="error",
            )
            raise HTTPException(status_code=502, detail=f"Errore configurazione MikroTik: {exc}") from exc
    else:
        target_ip.mikrotik_synced = False
        target_ip.mikrotik_error = "Configurazione MikroTik saltata su richiesta"

    target_ip.assigned_vm_id = vm.id
    target_ip.assigned_at = datetime.now(timezone.utc)
    target_ip.status = "assigned"

    db.commit()
    db.refresh(vm)
    log_audit(
        db,
        "ASSIGN_PUBLIC_IP",
        "virtual_machine",
        f"Assegnato IP {target_ip.ip_address} -> {vm.private_ip} ({vm.name}, MikroTik={payload.apply_mikrotik})",
        str(vm.id),
    )
    return _to_vm_out(vm)


@router.post("/{vm_id}/unassign-ip", response_model=VirtualMachineOut)
def unassign_public_ip(vm_id: int, payload: UnassignPublicIpRequest, db: Session = Depends(get_db)):
    vm = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip).joinedload(PublicIp.subnet))
        .filter(VirtualMachine.id == vm_id)
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM/LXC non trovata")
    if not vm.public_ip:
        raise HTTPException(status_code=400, detail="Questa VM/LXC non ha un IP pubblico assegnato")

    try:
        released = _release_vm_public_ip(db, vm, remove_from_mikrotik=payload.remove_from_mikrotik)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Errore rimozione regole MikroTik: {exc}") from exc

    db.commit()
    db.refresh(vm)
    log_audit(
        db,
        "UNASSIGN_PUBLIC_IP",
        "virtual_machine",
        f"Rilasciato IP {released} da {vm.name} (MikroTik={payload.remove_from_mikrotik})",
        str(vm.id),
    )
    return _to_vm_out(vm)


@router.post("/{vm_id}/change-ip", response_model=ChangeIpResult)
async def change_public_ip(vm_id: int, payload: ChangePublicIpRequest, db: Session = Depends(get_db)):
    vm = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip).joinedload(PublicIp.subnet))
        .filter(VirtualMachine.id == vm_id)
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM/LXC non trovata")
    if vm.is_archived:
        raise HTTPException(status_code=400, detail="Impossibile cambiare IP a una macchina archiviata")
    if not vm.private_ip:
        raise HTTPException(
            status_code=400,
            detail="Specifica prima l'indirizzo IP privato della VM/LXC.",
        )
    if not vm.public_ip:
        raise HTTPException(status_code=400, detail="Questa VM/LXC non ha un IP pubblico assegnato.")

    manual_net = (
        _validate_mikrotik_network(payload.mikrotik_address_mode, payload.mikrotik_network)
        if payload.apply_mikrotik
        else None
    )

    old_ip_str = vm.public_ip.ip_address
    if vm.public_ip.id == payload.new_public_ip_id:
        raise HTTPException(status_code=400, detail="Seleziona un indirizzo IP diverso da quello attuale.")

    new_ip = (
        db.query(PublicIp)
        .options(joinedload(PublicIp.subnet))
        .filter(PublicIp.id == payload.new_public_ip_id)
        .first()
    )
    if not new_ip:
        raise HTTPException(status_code=404, detail="Nuovo indirizzo IP pubblico non trovato")
    if new_ip.subnet and new_ip.subnet.prefix_length < 31:
        net = ipaddress.IPv4Network(new_ip.subnet.cidr, strict=False)
        if new_ip.ip_address in {str(net.network_address), str(net.broadcast_address)}:
            raise HTTPException(
                status_code=400,
                detail=f"L'IP {new_ip.ip_address} è un indirizzo di rete o broadcast e non è assegnabile.",
            )
    if new_ip.status != "available" or new_ip.assigned_vm_id is not None:
        raise HTTPException(status_code=400, detail=f"L'IP {new_ip.ip_address} non è disponibile")

    cfg = get_runtime_settings(db)
    warnings: list[str] = []

    if payload.apply_mikrotik:
        mt = MikrotikClient(cfg)
        try:
            _release_vm_public_ip(db, vm, remove_from_mikrotik=True)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Errore rimozione vecchio IP su MikroTik: {exc}") from exc

        try:
            mt_res = mt.configure_public_ip(
                public_ip=new_ip.ip_address,
                prefix_length=new_ip.subnet.prefix_length,
                network=new_ip.subnet.network,
                interface=new_ip.subnet.mikrotik_interface,
                private_ip=vm.private_ip,
                vm_name=vm.name,
                vmid=vm.proxmox_vmid,
                address_mode=payload.mikrotik_address_mode,
                manual_network=manual_net,
            )
            new_ip.mikrotik_address_id = mt_res.address_id
            new_ip.mikrotik_dstnat_id = mt_res.dstnat_id
            new_ip.mikrotik_srcnat_id = mt_res.srcnat_id
            new_ip.mikrotik_synced = True
            new_ip.mikrotik_error = None
        except Exception as exc:
            db.rollback()
            raise HTTPException(status_code=502, detail=f"Errore configurazione nuovo IP su MikroTik: {exc}") from exc
    else:
        _release_vm_public_ip(db, vm, remove_from_mikrotik=False)
        new_ip.mikrotik_synced = False
        new_ip.mikrotik_error = "Configurazione MikroTik saltata su richiesta"

    new_ip.assigned_vm_id = vm.id
    new_ip.assigned_at = datetime.now(timezone.utc)
    new_ip.status = "assigned"
    db.flush()

    batch: DnsChangeBatch | None = None
    if payload.update_cloudflare:
        cf_query = db.query(CloudflareDnsRecord).filter(CloudflareDnsRecord.content == old_ip_str)
        if payload.cloudflare_record_ids is not None:
            if not payload.cloudflare_record_ids:
                cf_records = []
            else:
                cf_records = cf_query.filter(CloudflareDnsRecord.record_id.in_(payload.cloudflare_record_ids)).all()
        else:
            cf_records = cf_query.all()

        if cf_records:
            cf = CloudflareClient(cfg)
            try:
                cf.validate_config()
            except ValueError as exc:
                warnings.append(f"Aggiornamento Cloudflare saltato: {exc}")
            else:
                batch = DnsChangeBatch(
                    vm_id=vm.id,
                    vm_name=vm.name,
                    old_ip=old_ip_str,
                    new_ip=new_ip.ip_address,
                    status="applied",
                )
                db.add(batch)
                db.flush()

                any_failed = False
                for rec in cf_records:
                    try:
                        await cf.update_dns_record_content(rec.zone_id, rec.record_id, new_ip.ip_address)
                        rec.content = new_ip.ip_address
                        db.add(
                            DnsChangeItem(
                                batch_id=batch.id,
                                zone_id=rec.zone_id,
                                zone_name=rec.zone_name,
                                record_id=rec.record_id,
                                record_name=rec.record_name,
                                record_type=rec.record_type,
                                old_content=old_ip_str,
                                new_content=new_ip.ip_address,
                                status="updated",
                            )
                        )
                    except Exception as exc:
                        any_failed = True
                        err_msg = str(exc)
                        warnings.append(f"{rec.record_name}: {err_msg}")
                        db.add(
                            DnsChangeItem(
                                batch_id=batch.id,
                                zone_id=rec.zone_id,
                                zone_name=rec.zone_name,
                                record_id=rec.record_id,
                                record_name=rec.record_name,
                                record_type=rec.record_type,
                                old_content=old_ip_str,
                                new_content=new_ip.ip_address,
                                status="failed",
                                error=err_msg,
                            )
                        )
                if any_failed:
                    batch.status = "partial"

    db.commit()
    db.refresh(vm)
    if batch:
        db.refresh(batch)

    log_audit(
        db,
        "CHANGE_PUBLIC_IP",
        "virtual_machine",
        f"Cambio IP per {vm.name}: {old_ip_str} -> {new_ip.ip_address} (MikroTik={payload.apply_mikrotik}, Cloudflare={bool(batch)})",
        str(vm.id),
        status="error" if warnings else "success",
    )
    return ChangeIpResult(vm=_to_vm_out(vm), dns_batch=batch, warnings=warnings)


@router.post("/{vm_id}/archive", response_model=VirtualMachineOut)
def archive_vm(vm_id: int, payload: ArchiveVmRequest, db: Session = Depends(get_db)):
    vm = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.client), joinedload(VirtualMachine.public_ip).joinedload(PublicIp.subnet))
        .filter(VirtualMachine.id == vm_id)
        .first()
    )
    if not vm:
        raise HTTPException(status_code=404, detail="VM/LXC non trovata")
    if vm.is_archived:
        raise HTTPException(status_code=400, detail="VM/LXC già archiviata")

    try:
        released = _release_vm_public_ip(
            db, vm, remove_from_mikrotik=payload.remove_from_mikrotik, keep_archive_record=True
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Errore rimozione regole MikroTik: {exc}") from exc

    vm.is_archived = True
    vm.archived_at = datetime.now(timezone.utc)
    vm.archive_reason = payload.reason
    db.commit()
    db.refresh(vm)
    log_audit(
        db,
        "ARCHIVE_VM",
        "virtual_machine",
        f"Archiviata {vm.name} (VMID {vm.proxmox_vmid}). IP rilasciato: {released or 'nessuno'}",
        str(vm.id),
    )
    return _to_vm_out(vm)
