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
    routers: Mapped[list["CustomerRouter"]] = relationship("CustomerRouter", back_populates="client")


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
    ispconfig_server: Mapped["IspConfigServer | None"] = relationship(
        "IspConfigServer", back_populates="vm", uselist=False, cascade="all, delete-orphan"
    )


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


class CustomerRouter(Base):
    __tablename__ = "customer_routers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    vendor: Mapped[str] = mapped_column(String(32), index=True)  # "mikrotik" | "ubiquiti"
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)

    management_host: Mapped[str] = mapped_column(String(255), default="")
    management_port: Mapped[int] = mapped_column(Integer, default=8728)
    api_protocol: Mapped[str] = mapped_column(
        String(32), default="routeros_api"
    )  # routeros_api | routeros_rest | unifi_api | ssh | manual
    use_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    verify_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    rest_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password: Mapped[str | None] = mapped_column(String(255), nullable=True)

    wan_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lan_subnet: Mapped[str | None] = mapped_column(String(64), nullable=True)
    serial_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    firmware_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    auto_check_enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    check_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    auto_save_on_change: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_check_status: Mapped[str] = mapped_column(String(32), default="never")  # never | ok | changed | error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    has_unacknowledged_changes: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    latest_diff_summary: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latest_diff_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_live_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    latest_live_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    client: Mapped[Client | None] = relationship("Client", back_populates="routers")
    backups: Mapped[list["RouterConfigBackup"]] = relationship(
        "RouterConfigBackup",
        back_populates="router",
        cascade="all, delete-orphan",
        order_by="RouterConfigBackup.version.desc()",
    )
    change_events: Mapped[list["RouterChangeEvent"]] = relationship(
        "RouterChangeEvent",
        back_populates="router",
        cascade="all, delete-orphan",
        order_by="RouterChangeEvent.detected_at.desc()",
    )


class RouterConfigBackup(Base):
    __tablename__ = "router_config_backups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    router_id: Mapped[int] = mapped_column(ForeignKey("customer_routers.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), default="manual")  # initial | manual | scheduled | api_trigger | manual_upload
    config_format: Mapped[str] = mapped_column(String(64), default="routeros_api_snapshot")
    config_hash: Mapped[str] = mapped_column(String(64), index=True)
    config_text: Mapped[str] = mapped_column(Text)
    local_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    firmware_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    identity: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    router: Mapped[CustomerRouter] = relationship("CustomerRouter", back_populates="backups")


class RouterChangeEvent(Base):
    __tablename__ = "router_change_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    router_id: Mapped[int] = mapped_column(ForeignKey("customer_routers.id", ondelete="CASCADE"), index=True)
    previous_backup_id: Mapped[int | None] = mapped_column(
        ForeignKey("router_config_backups.id", ondelete="SET NULL"), nullable=True
    )
    new_backup_id: Mapped[int | None] = mapped_column(
        ForeignKey("router_config_backups.id", ondelete="SET NULL"), nullable=True
    )
    trigger_type: Mapped[str] = mapped_column(String(32), default="manual")  # manual | scheduled | api_trigger
    previous_hash: Mapped[str] = mapped_column(String(64))
    current_hash: Mapped[str] = mapped_column(String(64))
    added_lines: Mapped[int] = mapped_column(Integer, default=0)
    removed_lines: Mapped[int] = mapped_column(Integer, default=0)
    diff_text: Mapped[str] = mapped_column(Text)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    router: Mapped[CustomerRouter] = relationship("CustomerRouter", back_populates="change_events")


class IspConfigServer(Base):
    __tablename__ = "ispconfig_servers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vm_id: Mapped[int] = mapped_column(
        ForeignKey("virtual_machines.id", ondelete="CASCADE"), unique=True, index=True
    )
    api_url: Mapped[str] = mapped_column(String(255), default="")
    username: Mapped[str] = mapped_column(String(120), default="")
    password: Mapped[str] = mapped_column(String(255), default="")
    verify_ssl: Mapped[bool] = mapped_column(Boolean, default=False)
    ispconfig_server_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(String(32), default="never")  # never | ok | error
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    disk_stats_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    total_web_used_mb: Mapped[float] = mapped_column(Float, default=0.0)
    total_web_quota_mb: Mapped[float] = mapped_column(Float, default=0.0)
    total_db_used_mb: Mapped[float] = mapped_column(Float, default=0.0)
    total_db_quota_mb: Mapped[float] = mapped_column(Float, default=0.0)
    total_mail_used_mb: Mapped[float] = mapped_column(Float, default=0.0)
    total_mail_quota_mb: Mapped[float] = mapped_column(Float, default=0.0)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    vm: Mapped[VirtualMachine] = relationship("VirtualMachine", back_populates="ispconfig_server")
    panel_users: Mapped[list["IspConfigPanelUser"]] = relationship(
        "IspConfigPanelUser", back_populates="server", cascade="all, delete-orphan"
    )
    web_domains: Mapped[list["IspConfigWebDomain"]] = relationship(
        "IspConfigWebDomain", back_populates="server", cascade="all, delete-orphan"
    )
    ftp_users: Mapped[list["IspConfigFtpUser"]] = relationship(
        "IspConfigFtpUser", back_populates="server", cascade="all, delete-orphan"
    )
    shell_users: Mapped[list["IspConfigShellUser"]] = relationship(
        "IspConfigShellUser", back_populates="server", cascade="all, delete-orphan"
    )
    db_users: Mapped[list["IspConfigDbUser"]] = relationship(
        "IspConfigDbUser", back_populates="server", cascade="all, delete-orphan"
    )
    databases: Mapped[list["IspConfigDatabase"]] = relationship(
        "IspConfigDatabase", back_populates="server", cascade="all, delete-orphan"
    )
    mail_domains: Mapped[list["IspConfigMailDomain"]] = relationship(
        "IspConfigMailDomain", back_populates="server", cascade="all, delete-orphan"
    )
    mailboxes: Mapped[list["IspConfigMailbox"]] = relationship(
        "IspConfigMailbox", back_populates="server", cascade="all, delete-orphan"
    )
    mail_forwards: Mapped[list["IspConfigMailForward"]] = relationship(
        "IspConfigMailForward", back_populates="server", cascade="all, delete-orphan"
    )


class IspConfigPanelUser(Base):
    __tablename__ = "ispconfig_panel_users"
    __table_args__ = (UniqueConstraint("server_id", "isp_client_id", name="uq_isp_panel_user_server_cid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_client_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(120), default="")
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mapped_client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="panel_users")
    mapped_client: Mapped[Client | None] = relationship("Client")


class IspConfigWebDomain(Base):
    __tablename__ = "ispconfig_web_domains"
    __table_args__ = (UniqueConstraint("server_id", "isp_domain_id", name="uq_isp_web_domain_server_did"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_domain_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    domain_type: Mapped[str] = mapped_column(String(32), default="vhost")
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    php_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ssl_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    letsencrypt_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    hd_quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    used_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    traffic_quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mapped_client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="web_domains")
    mapped_client: Mapped[Client | None] = relationship("Client")


class IspConfigFtpUser(Base):
    __tablename__ = "ispconfig_ftp_users"
    __table_args__ = (UniqueConstraint("server_id", "isp_ftp_id", name="uq_isp_ftp_user_server_fid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_ftp_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    parent_domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_domain_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    username: Mapped[str] = mapped_column(String(120))
    directory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="ftp_users")


class IspConfigShellUser(Base):
    __tablename__ = "ispconfig_shell_users"
    __table_args__ = (UniqueConstraint("server_id", "isp_shell_id", name="uq_isp_shell_user_server_sid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_shell_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    parent_domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_domain_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    username: Mapped[str] = mapped_column(String(120))
    chroot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    directory: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="shell_users")


class IspConfigDbUser(Base):
    __tablename__ = "ispconfig_db_users"
    __table_args__ = (UniqueConstraint("server_id", "isp_db_user_id", name="uq_isp_db_user_server_uid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_db_user_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(120))

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="db_users")


class IspConfigDatabase(Base):
    __tablename__ = "ispconfig_databases"
    __table_args__ = (UniqueConstraint("server_id", "isp_database_id", name="uq_isp_db_server_dbid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_database_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    parent_domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_domain_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    database_name: Mapped[str] = mapped_column(String(120))
    database_user: Mapped[str | None] = mapped_column(String(120), nullable=True)
    database_type: Mapped[str] = mapped_column(String(32), default="mysql")
    quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    used_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    remote_access: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mapped_client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="databases")
    mapped_client: Mapped[Client | None] = relationship("Client")


class IspConfigMailDomain(Base):
    __tablename__ = "ispconfig_mail_domains"
    __table_args__ = (UniqueConstraint("server_id", "isp_mail_domain_id", name="uq_isp_mail_dom_server_mdid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_mail_domain_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    mapped_client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="mail_domains")
    mapped_client: Mapped[Client | None] = relationship("Client")


class IspConfigMailbox(Base):
    __tablename__ = "ispconfig_mailboxes"
    __table_args__ = (UniqueConstraint("server_id", "isp_mailuser_id", name="uq_isp_mailbox_server_muid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_mailuser_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quota_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    used_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    autoresponder: Mapped[bool] = mapped_column(Boolean, default=False)

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="mailboxes")


class IspConfigMailForward(Base):
    __tablename__ = "ispconfig_mail_forwards"
    __table_args__ = (
        UniqueConstraint("server_id", "isp_forwarding_id", "entry_type", name="uq_isp_mail_fwd_server_fid_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(ForeignKey("ispconfig_servers.id", ondelete="CASCADE"), index=True)
    isp_forwarding_id: Mapped[int] = mapped_column(Integer)
    sys_groupid: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    entry_type: Mapped[str] = mapped_column(String(32), default="forward")  # alias | forward | aliasdomain | catchall
    source: Mapped[str] = mapped_column(String(255), index=True)
    destination: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(255), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    server: Mapped[IspConfigServer] = relationship("IspConfigServer", back_populates="mail_forwards")
