import ipaddress
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import CloudflareDnsRecord, IpSubnet, PublicIp
from app.schemas.schemas import (
    CloudflareDnsRecordOut,
    IpSubnetCreate,
    IpSubnetOut,
    IpSubnetUpdate,
    PublicIpOut,
    PublicIpUpdate,
)
from app.services.settings_service import log_audit

router = APIRouter(prefix="/api", tags=["IP Pools"])


def _to_ip_out(
    ip: PublicIp, cf_by_ip: dict[str, list[CloudflareDnsRecordOut]] | None = None
) -> PublicIpOut:
    return PublicIpOut(
        id=ip.id,
        subnet_id=ip.subnet_id,
        ip_address=ip.ip_address,
        status=ip.status,
        notes=ip.notes,
        assigned_vm_id=ip.assigned_vm_id,
        assigned_vm_name=ip.assigned_vm.name if ip.assigned_vm else None,
        assigned_vm_vmid=ip.assigned_vm.proxmox_vmid if ip.assigned_vm else None,
        assigned_at=ip.assigned_at,
        mikrotik_address_id=ip.mikrotik_address_id,
        mikrotik_dstnat_id=ip.mikrotik_dstnat_id,
        mikrotik_srcnat_id=ip.mikrotik_srcnat_id,
        mikrotik_synced=ip.mikrotik_synced,
        mikrotik_error=ip.mikrotik_error,
        cloudflare_records=(cf_by_ip or {}).get(ip.ip_address, []),
    )


def _to_subnet_out(
    subnet: IpSubnet, cf_by_ip: dict[str, list[CloudflareDnsRecordOut]] | None = None
) -> IpSubnetOut:
    ips_sorted = sorted(subnet.ips, key=lambda x: int(ipaddress.IPv4Address(x.ip_address)))
    total = len(ips_sorted)
    available = sum(1 for x in ips_sorted if x.status == "available")
    assigned = sum(1 for x in ips_sorted if x.status == "assigned")
    reserved = sum(1 for x in ips_sorted if x.status == "reserved")
    return IpSubnetOut(
        id=subnet.id,
        name=subnet.name,
        cidr=subnet.cidr,
        network=subnet.network,
        prefix_length=subnet.prefix_length,
        gateway=subnet.gateway,
        mikrotik_interface=subnet.mikrotik_interface,
        notes=subnet.notes,
        created_at=subnet.created_at,
        total_ips=total,
        available_ips=available,
        assigned_ips=assigned,
        reserved_ips=reserved,
        ips=[_to_ip_out(x, cf_by_ip) for x in ips_sorted],
    )


@router.get("/subnets", response_model=list[IpSubnetOut])
def list_subnets(db: Session = Depends(get_db)):
    subnets = (
        db.query(IpSubnet)
        .options(joinedload(IpSubnet.ips).joinedload(PublicIp.assigned_vm))
        .order_by(IpSubnet.id.asc())
        .all()
    )
    cf_records = (
        db.query(CloudflareDnsRecord)
        .order_by(CloudflareDnsRecord.zone_name.asc(), CloudflareDnsRecord.record_name.asc())
        .all()
    )
    cf_by_ip: dict[str, list[CloudflareDnsRecordOut]] = {}
    for rec in cf_records:
        cf_by_ip.setdefault(rec.content, []).append(CloudflareDnsRecordOut.model_validate(rec))
    return [_to_subnet_out(s, cf_by_ip) for s in subnets]


@router.post("/subnets", response_model=IpSubnetOut, status_code=201)
def create_subnet(payload: IpSubnetCreate, db: Session = Depends(get_db)):
    try:
        net = ipaddress.IPv4Network(payload.cidr.strip(), strict=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"CIDR non valido: {payload.cidr}") from exc

    if net.prefixlen < 22:
        raise HTTPException(
            status_code=400,
            detail="Subnet troppo grande (massimo /22 = 1022 host per classe).",
        )

    canonical_cidr = str(net)
    if db.query(IpSubnet).filter(IpSubnet.cidr == canonical_cidr).first():
        raise HTTPException(status_code=409, detail=f"La classe {canonical_cidr} esiste già.")

    gw_str = payload.gateway.strip() if payload.gateway else None
    if gw_str:
        try:
            ipaddress.IPv4Address(gw_str)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Gateway non valido: {gw_str}") from exc

    subnet = IpSubnet(
        name=payload.name.strip(),
        cidr=canonical_cidr,
        network=str(net.network_address),
        prefix_length=net.prefixlen,
        gateway=gw_str,
        mikrotik_interface=payload.mikrotik_interface.strip() or "ether1",
        notes=payload.notes,
    )
    db.add(subnet)
    db.flush()

    hosts = list(net.hosts()) if net.prefixlen < 31 else list(net)
    for addr in hosts:
        addr_str = str(addr)
        if db.query(PublicIp).filter(PublicIp.ip_address == addr_str).first():
            raise HTTPException(
                status_code=409,
                detail=f"L'indirizzo IP {addr_str} appartiene già a un'altra classe configurata.",
            )
        is_gw = gw_str is not None and addr_str == gw_str
        db.add(
            PublicIp(
                subnet_id=subnet.id,
                ip_address=addr_str,
                status="reserved" if is_gw else "available",
                notes="Gateway" if is_gw else None,
            )
        )

    db.commit()
    db.refresh(subnet)
    log_audit(
        db,
        "CREATE_SUBNET",
        "ip_subnet",
        f"Creata classe IP {canonical_cidr} ({len(hosts)} IP, interfaccia {subnet.mikrotik_interface})",
        str(subnet.id),
    )
    return _to_subnet_out(subnet)


@router.patch("/subnets/{subnet_id}", response_model=IpSubnetOut)
def update_subnet(subnet_id: int, payload: IpSubnetUpdate, db: Session = Depends(get_db)):
    subnet = (
        db.query(IpSubnet)
        .options(joinedload(IpSubnet.ips).joinedload(PublicIp.assigned_vm))
        .filter(IpSubnet.id == subnet_id)
        .first()
    )
    if not subnet:
        raise HTTPException(status_code=404, detail="Classe IP non trovata")

    if payload.name is not None:
        subnet.name = payload.name.strip()
    if payload.gateway is not None:
        subnet.gateway = payload.gateway.strip() or None
    if payload.mikrotik_interface is not None:
        subnet.mikrotik_interface = payload.mikrotik_interface.strip() or "ether1"
    if payload.notes is not None:
        subnet.notes = payload.notes

    db.commit()
    db.refresh(subnet)
    return _to_subnet_out(subnet)


@router.delete("/subnets/{subnet_id}", status_code=204)
def delete_subnet(subnet_id: int, db: Session = Depends(get_db)):
    subnet = db.query(IpSubnet).options(joinedload(IpSubnet.ips)).filter(IpSubnet.id == subnet_id).first()
    if not subnet:
        raise HTTPException(status_code=404, detail="Classe IP non trovata")
    if any(ip.status == "assigned" or ip.assigned_vm_id is not None for ip in subnet.ips):
        raise HTTPException(
            status_code=400,
            detail="Impossibile eliminare la classe: alcuni IP sono attualmente assegnati a VM/LXC.",
        )
    cidr = subnet.cidr
    db.delete(subnet)
    db.commit()
    log_audit(db, "DELETE_SUBNET", "ip_subnet", f"Eliminata classe IP {cidr}", str(subnet_id))


def _is_network_or_broadcast(ip_obj: PublicIp) -> bool:
    if not ip_obj.subnet or ip_obj.subnet.prefix_length >= 31:
        return False
    net = ipaddress.IPv4Network(ip_obj.subnet.cidr, strict=False)
    return ip_obj.ip_address in {str(net.network_address), str(net.broadcast_address)}


@router.get("/ips/available", response_model=list[PublicIpOut])
def list_available_ips(db: Session = Depends(get_db)):
    ips = (
        db.query(PublicIp)
        .options(joinedload(PublicIp.subnet))
        .filter(PublicIp.status == "available", PublicIp.assigned_vm_id.is_(None))
        .all()
    )
    assignable = [x for x in ips if not _is_network_or_broadcast(x)]
    ips_sorted = sorted(assignable, key=lambda x: int(ipaddress.IPv4Address(x.ip_address)))
    return [_to_ip_out(x) for x in ips_sorted]


@router.patch("/ips/{ip_id}", response_model=PublicIpOut)
def update_public_ip(ip_id: int, payload: PublicIpUpdate, db: Session = Depends(get_db)):
    ip_obj = db.query(PublicIp).options(joinedload(PublicIp.assigned_vm)).filter(PublicIp.id == ip_id).first()
    if not ip_obj:
        raise HTTPException(status_code=404, detail="Indirizzo IP non trovato")
    if ip_obj.assigned_vm_id is not None:
        raise HTTPException(status_code=400, detail="Impossibile modificare lo stato di un IP assegnato a una VM.")

    if payload.status is not None:
        ip_obj.status = payload.status
    if payload.notes is not None:
        ip_obj.notes = payload.notes

    db.commit()
    db.refresh(ip_obj)
    return _to_ip_out(ip_obj)
