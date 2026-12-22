from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fic_id: int
    name: str
    vat_number: str | None = None
    tax_code: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    country: str | None = None
    synced_at: datetime


class ServiceTypeBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = None


class ServiceTypeCreate(ServiceTypeBase):
    pass


class ServiceTypeOut(ServiceTypeBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_default: bool


class PublicIpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subnet_id: int
    ip_address: str
    status: str
    notes: str | None = None
    assigned_vm_id: int | None = None
    assigned_vm_name: str | None = None
    assigned_vm_vmid: int | None = None
    assigned_at: datetime | None = None
    mikrotik_address_id: str | None = None
    mikrotik_dstnat_id: str | None = None
    mikrotik_srcnat_id: str | None = None
    mikrotik_synced: bool
    mikrotik_error: str | None = None
    cloudflare_records: list["CloudflareDnsRecordOut"] = []


class PublicIpUpdate(BaseModel):
    status: Literal["available", "reserved"] | None = None
    notes: str | None = None


class IpSubnetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    cidr: str = Field(..., min_length=7, max_length=64)
    gateway: str | None = None
    mikrotik_interface: str = Field(default="ether1", min_length=1, max_length=64)
    exclude_network_broadcast: bool = True
    notes: str | None = None


class IpSubnetUpdate(BaseModel):
    name: str | None = None
    gateway: str | None = None
    mikrotik_interface: str | None = None
    notes: str | None = None


class IpSubnetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    cidr: str
    network: str
    prefix_length: int
    gateway: str | None = None
    mikrotik_interface: str
    notes: str | None = None
    created_at: datetime
    total_ips: int = 0
    available_ips: int = 0
    assigned_ips: int = 0
    reserved_ips: int = 0
    ips: list[PublicIpOut] = []


class VirtualMachineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    proxmox_vmid: int
    node: str
    vm_type: str
    name: str
    proxmox_status: str
    cpu_cores: int | None = None
    memory_mb: int | None = None
    disk_gb: float | None = None
    proxmox_private_ip: str | None = None
    private_ip: str | None = None
    ownership_type: str
    client_id: int | None = None
    client_name: str | None = None
    service_type: str | None = None
    notes: str | None = None
    is_archived: bool
    archived_at: datetime | None = None
    archive_reason: str | None = None
    archived_public_ip: str | None = None
    public_ip_id: int | None = None
    public_ip_address: str | None = None
    mikrotik_synced: bool | None = None
    mikrotik_error: str | None = None
    last_seen_at: datetime
    created_at: datetime
    updated_at: datetime


class VirtualMachineUpdate(BaseModel):
    ownership_type: Literal["direct", "client"] | None = None
    client_id: int | None = None
    service_type: str | None = None
    private_ip: str | None = None
    notes: str | None = None


class AssignPublicIpRequest(BaseModel):
    public_ip_id: int
    apply_mikrotik: bool = True
    mikrotik_address_mode: Literal["standard", "manual_network"] = "standard"
    mikrotik_network: str | None = None


class ChangePublicIpRequest(BaseModel):
    new_public_ip_id: int
    apply_mikrotik: bool = True
    mikrotik_address_mode: Literal["standard", "manual_network"] = "standard"
    mikrotik_network: str | None = None
    update_cloudflare: bool = False
    cloudflare_record_ids: list[str] | None = None


class UnassignPublicIpRequest(BaseModel):
    remove_from_mikrotik: bool = True


class ArchiveVmRequest(BaseModel):
    reason: str = "Archiviata manualmente"
    remove_from_mikrotik: bool = True


class IntegrationSettingsIn(BaseModel):
    proxmox_host: str = ""
    proxmox_token_id: str = ""
    proxmox_token_secret: str = ""
    proxmox_verify_ssl: bool = False

    fic_access_token: str = ""
    fic_company_id: str = ""

    cloudflare_api_token: str = ""

    mikrotik_host: str = ""
    mikrotik_port: int = 8728
    mikrotik_use_rest: bool = False
    mikrotik_rest_url: str = ""
    mikrotik_username: str = "admin"
    mikrotik_password: str = ""
    mikrotik_use_ssl: bool = False
    mikrotik_verify_ssl: bool = False
    mikrotik_default_interface: str = "ether1"


class IntegrationSettingsOut(IntegrationSettingsIn):
    pass


class SyncResult(BaseModel):
    imported: int = 0
    updated: int = 0
    archived: int = 0
    released_ips: int = 0
    errors: list[str] = []


class ClientSyncResult(BaseModel):
    imported: int = 0
    updated: int = 0
    total: int = 0


class ClientServiceItemOut(BaseModel):
    id: str | int
    title: str
    subtitle: str | None = None
    status: str | None = None
    active: bool = True
    meta: dict[str, str] = Field(default_factory=dict)


class ClientServiceSectionOut(BaseModel):
    key: str
    label: str
    icon: str
    count: int
    items: list[ClientServiceItemOut] = []


class ClientServicesSummaryOut(BaseModel):
    client: ClientOut
    total_services: int
    sections: list[ClientServiceSectionOut] = []


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    entity_type: str
    entity_id: str | None = None
    details: str
    status: str
    created_at: datetime


class DashboardStats(BaseModel):
    total_active_vms: int
    total_qemu: int
    total_lxc: int
    total_archived_vms: int
    direct_managed_vms: int
    client_managed_vms: int
    total_clients: int
    total_public_ips: int
    available_public_ips: int
    assigned_public_ips: int
    reserved_public_ips: int
    total_routers: int = 0
    mikrotik_routers: int = 0
    ubiquiti_routers: int = 0
    routers_with_changes: int = 0
    total_ispconfig_servers: int = 0


class CloudflareDnsRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    zone_id: str
    zone_name: str
    record_id: str
    record_name: str
    record_type: str
    content: str
    proxied: bool
    ttl: int
    synced_at: datetime


class DnsChangeItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    zone_id: str
    zone_name: str
    record_id: str
    record_name: str
    record_type: str
    old_content: str
    new_content: str
    status: str
    error: str | None = None


class DnsChangeBatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vm_id: int | None = None
    vm_name: str
    old_ip: str
    new_ip: str
    status: str
    rolled_back_at: datetime | None = None
    created_at: datetime
    items: list[DnsChangeItemOut] = []


class ChangeIpResult(BaseModel):
    vm: VirtualMachineOut
    dns_batch: DnsChangeBatchOut | None = None
    warnings: list[str] = []


class CloudflareSyncResult(BaseModel):
    zones_count: int = 0
    records_count: int = 0
    matched_public_ips: int = 0


RouterVendor = Literal["mikrotik", "ubiquiti"]
RouterProtocol = Literal["routeros_api", "routeros_rest", "unifi_api", "ssh", "manual"]


class CustomerRouterCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    vendor: RouterVendor = "mikrotik"
    model: str | None = Field(default=None, max_length=120)
    client_id: int | None = None
    location: str | None = Field(default=None, max_length=255)
    management_host: str = Field(default="", max_length=255)
    management_port: int = Field(default=8728, ge=1, le=65535)
    api_protocol: RouterProtocol = "routeros_api"
    use_ssl: bool = False
    verify_ssl: bool = False
    rest_url: str | None = Field(default=None, max_length=255)
    username: str | None = Field(default="admin", max_length=120)
    password: str | None = Field(default=None, max_length=255)
    wan_ip: str | None = Field(default=None, max_length=64)
    lan_subnet: str | None = Field(default=None, max_length=64)
    serial_number: str | None = Field(default=None, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=120)
    notes: str | None = None
    auto_check_enabled: bool = False
    check_interval_minutes: int = Field(default=60, ge=1, le=10080)
    auto_save_on_change: bool = False
    webhook_url: str | None = Field(default=None, max_length=500)


class CustomerRouterUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    vendor: RouterVendor | None = None
    model: str | None = Field(default=None, max_length=120)
    client_id: int | None = None
    location: str | None = Field(default=None, max_length=255)
    management_host: str | None = Field(default=None, max_length=255)
    management_port: int | None = Field(default=None, ge=1, le=65535)
    api_protocol: RouterProtocol | None = None
    use_ssl: bool | None = None
    verify_ssl: bool | None = None
    rest_url: str | None = Field(default=None, max_length=255)
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=255)
    wan_ip: str | None = Field(default=None, max_length=64)
    lan_subnet: str | None = Field(default=None, max_length=64)
    serial_number: str | None = Field(default=None, max_length=120)
    firmware_version: str | None = Field(default=None, max_length=120)
    notes: str | None = None
    auto_check_enabled: bool | None = None
    check_interval_minutes: int | None = Field(default=None, ge=1, le=10080)
    auto_save_on_change: bool | None = None
    webhook_url: str | None = Field(default=None, max_length=500)


class CustomerRouterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    vendor: str
    model: str | None = None
    client_id: int | None = None
    client_name: str | None = None
    location: str | None = None
    management_host: str
    management_port: int
    api_protocol: str
    use_ssl: bool
    verify_ssl: bool
    rest_url: str | None = None
    username: str | None = None
    has_password: bool = False
    wan_ip: str | None = None
    lan_subnet: str | None = None
    serial_number: str | None = None
    firmware_version: str | None = None
    notes: str | None = None
    auto_check_enabled: bool
    check_interval_minutes: int
    auto_save_on_change: bool
    webhook_url: str | None = None
    last_check_at: datetime | None = None
    last_backup_at: datetime | None = None
    last_check_status: str
    last_error: str | None = None
    has_unacknowledged_changes: bool
    latest_diff_summary: str | None = None
    latest_diff_text: str | None = None
    latest_live_hash: str | None = None
    backups_count: int = 0
    latest_backup_version: int | None = None
    created_at: datetime
    updated_at: datetime


class RouterConfigBackupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    router_id: int
    version: int
    source: str
    config_format: str
    config_hash: str
    local_file_path: str | None = None
    firmware_version: str | None = None
    identity: str | None = None
    notes: str | None = None
    created_at: datetime


class RouterConfigBackupDetailOut(RouterConfigBackupOut):
    config_text: str


class ManualBackupCreate(BaseModel):
    config_text: str = Field(..., min_length=1)
    config_format: str = Field(default="manual_upload", max_length=64)
    notes: str | None = None


class RouterChangeEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    router_id: int
    previous_backup_id: int | None = None
    new_backup_id: int | None = None
    trigger_type: str
    previous_hash: str
    current_hash: str
    added_lines: int
    removed_lines: int
    diff_text: str
    acknowledged: bool
    acknowledged_at: datetime | None = None
    detected_at: datetime


class RouterCheckRequest(BaseModel):
    save_if_changed: bool | None = None


class RouterCheckResult(BaseModel):
    router: CustomerRouterOut
    status: Literal["initial_backup", "unchanged", "changed", "error"]
    changed: bool = False
    backup_created: RouterConfigBackupOut | None = None
    change_event: RouterChangeEventOut | None = None
    diff_summary: str | None = None
    diff_text: str | None = None
    error: str | None = None


class RouterBatchCheckResult(BaseModel):
    checked: int = 0
    unchanged: int = 0
    changed: int = 0
    initialized: int = 0
    errors: int = 0
    results: list[RouterCheckResult] = []


class RouterTriggerRequest(BaseModel):
    router_id: int | None = None
    client_id: int | None = None
    only_auto_enabled: bool = False
    save_if_changed: bool | None = None


class RouterDiffResult(BaseModel):
    from_label: str
    to_label: str
    changed: bool
    added_lines: int
    removed_lines: int
    summary: str
    diff_text: str


class IspConfigServerConfigIn(BaseModel):
    api_url: str = Field(..., min_length=5, max_length=255)
    username: str = Field(..., min_length=1, max_length=120)
    password: str | None = Field(default=None, max_length=255)
    verify_ssl: bool = False
    ispconfig_server_id: int | None = None
    notes: str | None = None


class IspConfigDiskPartitionOut(BaseModel):
    filesystem: str
    mountpoint: str
    total_mb: float = 0.0
    used_mb: float = 0.0
    available_mb: float = 0.0
    used_percent: float = 0.0


class IspConfigServerSummaryOut(BaseModel):
    vm_id: int
    vm_name: str
    proxmox_vmid: int
    node: str
    vm_type: str
    proxmox_status: str
    private_ip: str | None = None
    public_ip_address: str | None = None
    vm_client_id: int | None = None
    vm_client_name: str | None = None

    configured: bool = False
    server_db_id: int | None = None
    api_url: str = ""
    username: str = ""
    has_password: bool = False
    verify_ssl: bool = False
    ispconfig_server_id: int | None = None
    notes: str | None = None

    last_sync_at: datetime | None = None
    last_sync_status: str = "never"
    last_error: str | None = None

    panel_users_total: int = 0
    panel_users_active: int = 0
    web_domains_total: int = 0
    web_domains_active: int = 0
    ftp_users_total: int = 0
    ftp_users_active: int = 0
    shell_users_total: int = 0
    shell_users_active: int = 0
    db_users_total: int = 0
    databases_total: int = 0
    databases_active: int = 0
    mail_domains_total: int = 0
    mail_domains_active: int = 0
    mailboxes_total: int = 0
    mailboxes_active: int = 0
    mail_forwards_total: int = 0
    mail_forwards_active: int = 0

    total_web_used_mb: float = 0.0
    total_web_quota_mb: float = 0.0
    total_db_used_mb: float = 0.0
    total_db_quota_mb: float = 0.0
    total_mail_used_mb: float = 0.0
    total_mail_quota_mb: float = 0.0
    disk_partitions: list[IspConfigDiskPartitionOut] = []


class IspConfigPanelUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_client_id: int
    sys_groupid: int | None = None
    username: str
    company_name: str | None = None
    contact_name: str | None = None
    email: str | None = None
    active: bool
    mapped_client_id: int | None = None
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigWebDomainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_domain_id: int
    sys_groupid: int | None = None
    domain: str
    domain_type: str
    ip_address: str | None = None
    php_mode: str | None = None
    ssl_enabled: bool
    letsencrypt_enabled: bool
    hd_quota_mb: float | None = None
    used_mb: float | None = None
    traffic_quota_mb: float | None = None
    active: bool
    mapped_client_id: int | None = None
    effective_client_id: int | None = None
    effective_client_name: str | None = None
    is_direct_mapping: bool = False


class IspConfigFtpUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_ftp_id: int
    sys_groupid: int | None = None
    parent_domain_id: int | None = None
    parent_domain_name: str | None = None
    username: str
    directory: str | None = None
    quota_mb: float | None = None
    active: bool
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigShellUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_shell_id: int
    sys_groupid: int | None = None
    parent_domain_id: int | None = None
    parent_domain_name: str | None = None
    username: str
    chroot: str | None = None
    directory: str | None = None
    quota_mb: float | None = None
    active: bool
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigDbUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_db_user_id: int
    sys_groupid: int | None = None
    username: str
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigDatabaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_database_id: int
    sys_groupid: int | None = None
    parent_domain_id: int | None = None
    parent_domain_name: str | None = None
    database_name: str
    database_user: str | None = None
    database_type: str
    quota_mb: float | None = None
    used_mb: float | None = None
    remote_access: bool
    active: bool
    mapped_client_id: int | None = None
    effective_client_id: int | None = None
    effective_client_name: str | None = None
    is_direct_mapping: bool = False


class IspConfigMailDomainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_mail_domain_id: int
    sys_groupid: int | None = None
    domain: str
    active: bool
    mapped_client_id: int | None = None
    effective_client_id: int | None = None
    effective_client_name: str | None = None
    is_direct_mapping: bool = False


class IspConfigMailboxOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_mailuser_id: int
    sys_groupid: int | None = None
    email: str
    domain: str
    name: str | None = None
    quota_mb: float | None = None
    used_mb: float | None = None
    active: bool
    autoresponder: bool
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigMailForwardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    server_id: int
    isp_forwarding_id: int
    sys_groupid: int | None = None
    entry_type: str
    source: str
    destination: str
    domain: str
    active: bool
    effective_client_id: int | None = None
    effective_client_name: str | None = None


class IspConfigServerDetailOut(BaseModel):
    server: IspConfigServerSummaryOut
    panel_users: list[IspConfigPanelUserOut] = []
    web_domains: list[IspConfigWebDomainOut] = []
    ftp_users: list[IspConfigFtpUserOut] = []
    shell_users: list[IspConfigShellUserOut] = []
    db_users: list[IspConfigDbUserOut] = []
    databases: list[IspConfigDatabaseOut] = []
    mail_domains: list[IspConfigMailDomainOut] = []
    mailboxes: list[IspConfigMailboxOut] = []
    mail_forwards: list[IspConfigMailForwardOut] = []


class IspConfigSyncResult(BaseModel):
    vm_id: int
    vm_name: str
    panel_users: int = 0
    web_domains: int = 0
    ftp_users: int = 0
    shell_users: int = 0
    db_users: int = 0
    databases: int = 0
    mail_domains: int = 0
    mailboxes: int = 0
    mail_forwards: int = 0
    warnings: list[str] = []


class IspConfigClientMappingUpdate(BaseModel):
    client_id: int | None = None


class IspConfigClientServerBreakdownOut(BaseModel):
    vm_id: int
    vm_name: str
    public_ip_address: str | None = None
    private_ip: str | None = None
    panel_users_count: int = 0
    web_domains_count: int = 0
    ftp_users_count: int = 0
    shell_users_count: int = 0
    db_users_count: int = 0
    databases_count: int = 0
    mail_domains_count: int = 0
    mailboxes_count: int = 0
    mail_forwards_count: int = 0
    web_used_mb: float = 0.0
    web_quota_mb: float = 0.0
    db_used_mb: float = 0.0
    db_quota_mb: float = 0.0
    mail_used_mb: float = 0.0
    mail_quota_mb: float = 0.0
    panel_users: list[str] = []
    web_domains: list[str] = []
    ftp_users: list[str] = []
    shell_users: list[str] = []
    db_users: list[str] = []
    databases: list[str] = []
    mail_domains: list[str] = []
    mailboxes: list[str] = []
    mail_forwards: list[str] = []


class IspConfigClientSummaryOut(BaseModel):
    client_id: int | None = None
    client_name: str
    total_servers: int = 0
    total_panel_users: int = 0
    total_web_domains: int = 0
    total_ftp_users: int = 0
    total_shell_users: int = 0
    total_db_users: int = 0
    total_databases: int = 0
    total_mail_domains: int = 0
    total_mailboxes: int = 0
    total_mail_forwards: int = 0
    total_used_mb: float = 0.0
    total_quota_mb: float = 0.0
    servers: list[IspConfigClientServerBreakdownOut] = []
