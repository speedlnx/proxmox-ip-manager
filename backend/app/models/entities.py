from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IntegrationSetting(Base):
    __tablename__ = "integration_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fic_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    vat_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tax_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(120), nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    vms: Mapped[list["VirtualMachine"]] = relationship("VirtualMachine", back_populates="client")


class ServiceType(Base):
    __tablename__ = "service_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class IpSubnet(Base):
    __tablename__ = "ip_subnets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    cidr: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    network: Mapped[str] = mapped_column(String(64))
    prefix_length: Mapped[int] = mapped_column(Integer)
    gateway: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mikrotik_interface: Mapped[str] = mapped_column(String(64), default="ether1")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    ips: Mapped[list["PublicIp"]] = relationship(
        "PublicIp", back_populates="subnet", cascade="all, delete-orphan"
    )


class VirtualMachine(Base):
    __tablename__ = "virtual_machines"
    __table_args__ = (
        UniqueConstraint("proxmox_vmid", "node", "vm_type", "archived_at", name="uq_vm_active_identity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proxmox_vmid: Mapped[int] = mapped_column(Integer, index=True)
    node: Mapped[str] = mapped_column(String(120), index=True)
    vm_type: Mapped[str] = mapped_column(String(16))  # "qemu" or "lxc"
    name: Mapped[str] = mapped_column(String(255), index=True)
    proxmox_status: Mapped[str] = mapped_column(String(32), default="unknown")

    cpu_cores: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)
    disk_gb: Mapped[float | None] = mapped_column(Float, nullable=True)

    proxmox_private_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    private_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    ownership_type: Mapped[str] = mapped_column(String(32), default="direct")  # "direct" | "client"
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), nullable=True)
    service_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archive_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    archived_public_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)

    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    client: Mapped[Client | None] = relationship("Client", back_populates="vms")
    public_ip: Mapped["PublicIp | None"] = relationship("PublicIp", back_populates="assigned_vm", uselist=False)


class PublicIp(Base):
    __tablename__ = "public_ips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subnet_id: Mapped[int] = mapped_column(ForeignKey("ip_subnets.id", ondelete="CASCADE"), index=True)
    ip_address: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="available", index=True)  # available | assigned | reserved
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    assigned_vm_id: Mapped[int | None] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    mikrotik_address_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mikrotik_dstnat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mikrotik_srcnat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mikrotik_synced: Mapped[bool] = mapped_column(Boolean, default=False)
    mikrotik_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    subnet: Mapped[IpSubnet] = relationship("IpSubnet", back_populates="ips")
    assigned_vm: Mapped[VirtualMachine | None] = relationship("VirtualMachine", back_populates="public_ip")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="success")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class CloudflareDnsRecord(Base):
    __tablename__ = "cloudflare_dns_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[str] = mapped_column(String(64), index=True)
    zone_name: Mapped[str] = mapped_column(String(255), index=True)
    record_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    record_name: Mapped[str] = mapped_column(String(255), index=True)
    record_type: Mapped[str] = mapped_column(String(16), default="A")
    content: Mapped[str] = mapped_column(String(255), index=True)
    proxied: Mapped[bool] = mapped_column(Boolean, default=False)
    ttl: Mapped[int] = mapped_column(Integer, default=1)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DnsChangeBatch(Base):
    __tablename__ = "dns_change_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vm_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    vm_name: Mapped[str] = mapped_column(String(255))
    old_ip: Mapped[str] = mapped_column(String(64))
    new_ip: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="applied")  # applied | partial | rolled_back
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    items: Mapped[list["DnsChangeItem"]] = relationship(
        "DnsChangeItem", back_populates="batch", cascade="all, delete-orphan"
    )


class DnsChangeItem(Base):
    __tablename__ = "dns_change_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("dns_change_batches.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[str] = mapped_column(String(64))
    zone_name: Mapped[str] = mapped_column(String(255))
    record_id: Mapped[str] = mapped_column(String(64))
    record_name: Mapped[str] = mapped_column(String(255))
    record_type: Mapped[str] = mapped_column(String(16), default="A")
    old_content: Mapped[str] = mapped_column(String(255))
    new_content: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="updated")  # updated | failed | rolled_back | rollback_failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch: Mapped[DnsChangeBatch] = relationship("DnsChangeBatch", back_populates="items")
