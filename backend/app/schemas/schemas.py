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
