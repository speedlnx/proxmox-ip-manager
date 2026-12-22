from dataclasses import dataclass
from typing import Callable
from sqlalchemy.orm import Session, joinedload

from app.models import (
    CustomerRouter,
    IspConfigDatabase,
    IspConfigMailDomain,
    IspConfigMailbox,
    IspConfigPanelUser,
    IspConfigServer,
    IspConfigWebDomain,
    VirtualMachine,
)
from app.schemas.schemas import ClientServiceItemOut, ClientServiceSectionOut


@dataclass(frozen=True)
class ClientServiceProvider:
    """Extensible provider definition for a client-associated service section."""

    key: str
    label: str
    icon: str
    loader: Callable[[Session, int], list[ClientServiceItemOut]]


CLIENT_SERVICE_PROVIDERS: list[ClientServiceProvider] = []


def register_client_service_provider(
    key: str,
    label: str,
    icon: str,
) -> Callable[[Callable[[Session, int], list[ClientServiceItemOut]]], Callable[[Session, int], list[ClientServiceItemOut]]]:
    """Register a new service section provider for GET /api/clients/{client_id}/services."""

    def decorator(
        fn: Callable[[Session, int], list[ClientServiceItemOut]],
    ) -> Callable[[Session, int], list[ClientServiceItemOut]]:
        CLIENT_SERVICE_PROVIDERS.append(
            ClientServiceProvider(key=key, label=label, icon=icon, loader=fn)
        )
        return fn

    return decorator


def _isp_panel_client_map(db: Session) -> dict[tuple[int, int], int]:
    """Map (isp_server_id, sys_groupid) -> client_id for inherited ISPConfig ownership."""
    rows = (
        db.query(IspConfigPanelUser)
        .filter(
            IspConfigPanelUser.mapped_client_id.isnot(None),
            IspConfigPanelUser.sys_groupid.isnot(None),
        )
        .all()
    )
    return {
        (r.server_id, r.sys_groupid): r.mapped_client_id
        for r in rows
        if r.sys_groupid is not None and r.mapped_client_id is not None
    }


def _isp_server_names(db: Session) -> dict[int, str]:
    servers = db.query(IspConfigServer).options(joinedload(IspConfigServer.vm)).all()
    return {s.id: (s.vm.name if s.vm else f"Server #{s.id}") for s in servers}


def _load_vms_by_type(db: Session, client_id: int, vm_type: str) -> list[ClientServiceItemOut]:
    vms = (
        db.query(VirtualMachine)
        .options(joinedload(VirtualMachine.public_ip))
        .filter(
            VirtualMachine.client_id == client_id,
            VirtualMachine.vm_type == vm_type,
            VirtualMachine.is_archived.is_(False),
        )
        .order_by(VirtualMachine.name.asc())
        .all()
    )
    items: list[ClientServiceItemOut] = []
    for vm in vms:
        meta: dict[str, str] = {"VMID": str(vm.proxmox_vmid), "Nodo": vm.node}
        if vm.service_type:
            meta["Servizio"] = vm.service_type
        if vm.public_ip:
            meta["IP Pubblico"] = vm.public_ip.ip_address
        if vm.private_ip:
            meta["IP Privato"] = vm.private_ip
        subtitle_parts = [f"VMID {vm.proxmox_vmid}", vm.node]
        if vm.public_ip:
            subtitle_parts.append(vm.public_ip.ip_address)
        elif vm.private_ip:
            subtitle_parts.append(vm.private_ip)
        if vm.service_type:
            subtitle_parts.append(vm.service_type)
        items.append(
            ClientServiceItemOut(
                id=vm.id,
                title=vm.name,
                subtitle=" · ".join(subtitle_parts),
                status=vm.proxmox_status,
                active=vm.proxmox_status == "running",
                meta=meta,
            )
        )
    return items


@register_client_service_provider("vms", "VM (QEMU)", "server")
def _provide_vms(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    return _load_vms_by_type(db, client_id, "qemu")


@register_client_service_provider("lxc", "Container (LXC)", "box")
def _provide_lxc(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    return _load_vms_by_type(db, client_id, "lxc")


@register_client_service_provider("web_domains", "Siti Web", "globe")
def _provide_web_domains(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    panel_map = _isp_panel_client_map(db)
    srv_names = _isp_server_names(db)
    domains = (
        db.query(IspConfigWebDomain)
        .filter(IspConfigWebDomain.active.is_(True))
        .order_by(IspConfigWebDomain.domain.asc())
        .all()
    )
    items: list[ClientServiceItemOut] = []
    for w in domains:
        eff = w.mapped_client_id
        if eff is None and w.sys_groupid is not None:
            eff = panel_map.get((w.server_id, w.sys_groupid))
        if eff != client_id:
            continue
        ssl_label = "Let's Encrypt" if w.letsencrypt_enabled else ("SSL" if w.ssl_enabled else "No SSL")
        srv_name = srv_names.get(w.server_id, f"Server #{w.server_id}")
        items.append(
            ClientServiceItemOut(
                id=w.id,
                title=w.domain,
                subtitle=f"{srv_name} · {w.domain_type} · PHP {w.php_mode or '—'} · {ssl_label}",
                status="Attivo",
                active=True,
                meta={"Server": srv_name},
            )
        )
    return items


@register_client_service_provider("databases", "Database", "database")
def _provide_databases(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    panel_map = _isp_panel_client_map(db)
    srv_names = _isp_server_names(db)
    web_eff: dict[tuple[int, int], int] = {}
    for w in db.query(IspConfigWebDomain).all():
        eff = w.mapped_client_id
        if eff is None and w.sys_groupid is not None:
            eff = panel_map.get((w.server_id, w.sys_groupid))
        if eff is not None:
            web_eff[(w.server_id, w.isp_domain_id)] = eff

    dbs = (
        db.query(IspConfigDatabase)
        .filter(IspConfigDatabase.active.is_(True))
        .order_by(IspConfigDatabase.database_name.asc())
        .all()
    )
    items: list[ClientServiceItemOut] = []
    for d in dbs:
        eff = d.mapped_client_id
        if eff is None and d.parent_domain_id is not None:
            eff = web_eff.get((d.server_id, d.parent_domain_id))
        if eff is None and d.sys_groupid is not None:
            eff = panel_map.get((d.server_id, d.sys_groupid))
        if eff != client_id:
            continue
        srv_name = srv_names.get(d.server_id, f"Server #{d.server_id}")
        parts = [srv_name, d.database_type]
        if d.database_user:
            parts.append(f"Utente: {d.database_user}")
        if d.parent_domain_name:
            parts.append(d.parent_domain_name)
        items.append(
            ClientServiceItemOut(
                id=d.id,
                title=d.database_name,
                subtitle=" · ".join(parts),
                status="Attivo",
                active=True,
                meta={"Server": srv_name},
            )
        )
    return items


@register_client_service_provider("mailboxes", "Caselle di Posta", "mail")
def _provide_mailboxes(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    panel_map = _isp_panel_client_map(db)
    srv_names = _isp_server_names(db)
    mail_dom_eff: dict[tuple[int, str], int] = {}
    for md in db.query(IspConfigMailDomain).all():
        eff = md.mapped_client_id
        if eff is None and md.sys_groupid is not None:
            eff = panel_map.get((md.server_id, md.sys_groupid))
        if eff is not None:
            mail_dom_eff[(md.server_id, md.domain.lower())] = eff

    mboxes = (
        db.query(IspConfigMailbox)
        .filter(IspConfigMailbox.active.is_(True))
        .order_by(IspConfigMailbox.email.asc())
        .all()
    )
    items: list[ClientServiceItemOut] = []
    for m in mboxes:
        eff = mail_dom_eff.get((m.server_id, m.domain.lower()))
        if eff is None and m.sys_groupid is not None:
            eff = panel_map.get((m.server_id, m.sys_groupid))
        if eff != client_id:
            continue
        srv_name = srv_names.get(m.server_id, f"Server #{m.server_id}")
        parts = [srv_name]
        if m.name:
            parts.append(m.name)
        if m.quota_mb:
            parts.append(f"Quota {round(m.quota_mb)} MB")
        items.append(
            ClientServiceItemOut(
                id=m.id,
                title=m.email,
                subtitle=" · ".join(parts),
                status="Attiva",
                active=True,
                meta={"Server": srv_name},
            )
        )
    return items


@register_client_service_provider("routers", "Router", "router")
def _provide_routers(db: Session, client_id: int) -> list[ClientServiceItemOut]:
    routers = (
        db.query(CustomerRouter)
        .filter(CustomerRouter.client_id == client_id)
        .order_by(CustomerRouter.name.asc())
        .all()
    )
    items: list[ClientServiceItemOut] = []
    for r in routers:
        parts = [r.vendor.upper()]
        if r.model:
            parts.append(r.model)
        if r.wan_ip or r.management_host:
            parts.append(r.wan_ip or r.management_host)
        if r.firmware_version:
            parts.append(f"OS {r.firmware_version}")
        items.append(
            ClientServiceItemOut(
                id=r.id,
                title=r.name,
                subtitle=" · ".join(parts),
                status=r.last_check_status,
                active=r.last_check_status != "error",
            )
        )
    return items


def collect_client_services(db: Session, client_id: int) -> list[ClientServiceSectionOut]:
    sections: list[ClientServiceSectionOut] = []
    for provider in CLIENT_SERVICE_PROVIDERS:
        items = provider.loader(db, client_id)
        sections.append(
            ClientServiceSectionOut(
                key=provider.key,
                label=provider.label,
                icon=provider.icon,
                count=len(items),
                items=items,
            )
        )
    return sections
